"""Shopkeeper decisions, menus, queues and visit settlement."""

import json
import math
import time
from uuid import uuid4
from ai_neo.office_economy import MENU
from ai_neo.office_economy import VENDOR_NAMES
from ai_neo.office_economy import VENDOR_PERSONAS
from ai_neo.social_world.common import RNG
from ai_neo.social_world.reviews import make_review, receipt_view


class ShopsMixin:
    @staticmethod
    def _ensure_businesses(connection, company_id, now):
        # Scene polling needs menu prices too. Once initialized, keep these
        # reads free of write locks while background workers update the world.
        ready = connection.execute('''SELECT
            (SELECT COUNT(*) FROM office_businesses WHERE company_id=?) AS shops,
            (SELECT COUNT(*) FROM office_menu WHERE company_id=?) AS items,
            (SELECT name FROM office_menu WHERE company_id=? AND slot=4) AS game''',
            (company_id, company_id, company_id)).fetchone()
        if ready['shops'] == 4 and ready['items'] >= len(MENU) and ready['game'] != 'Vé trò chơi':
            return
        for place in range(4):
            connection.execute('INSERT OR IGNORE INTO office_businesses(company_id,place,service_seconds) VALUES (?,?,?)',
                               (company_id,place,(16,24,20,12)[place]))
        for slot,item in enumerate(MENU):
            connection.execute('INSERT OR IGNORE INTO office_menu VALUES (?,?,?,?,?,?,?,?)',
                (company_id,slot,item['place'],item['name'],item['price'],item['hunger'],item['mood'],now))
        connection.execute("UPDATE office_menu SET name='Vé xe điện đụng' WHERE company_id=? AND slot=4 AND name='Vé trò chơi'", (company_id,))

    def _menu(self, connection, company_id, now):
        self._ensure_businesses(connection,company_id,now)
        return [dict(row) for row in connection.execute('''SELECT m.*,b.quality,b.service_seconds,
            CASE WHEN b.promo_until>? THEN b.discount ELSE 0 END AS discount,
            MAX(1,m.price-CASE WHEN b.promo_until>? THEN b.discount ELSE 0 END) AS sale_price
            FROM office_menu m JOIN office_businesses b ON b.company_id=m.company_id AND b.place=m.place
            WHERE m.company_id=? ORDER BY m.slot''',(now,now,company_id))]

    def office_menu(self, owner_id, company_id):
        with self.connect() as connection:
            self._owned(connection, owner_id, company_id)
            return self._menu(connection, company_id, int(time.time()))

    def _pick_menu(self, connection, row, wallet, now, food=True, extra=0):
        self._profile(connection,row['id'])
        traits=self._traits(connection,row['id'])
        choices=[item for item in self._menu(connection,row['company_id'],now)
                 if (item['place']!=3 if food else item['place']==3)
                 and max(1,item['sale_price']-min(wallet['level']-1,3)) <= wallet['balance']+extra]
        if not choices: return None
        recent=connection.execute('SELECT item_name FROM office_receipts WHERE agent_id=? ORDER BY created_at DESC LIMIT 1',(row['id'],)).fetchone()
        weights=[]
        for item in choices:
            score=1+item['hunger']*(wallet['hunger']/100)/10 + item['mood']*(100-wallet['spirit'])/200
            score += 3 if item['place']==traits['favorite_place'] else 0
            score += item['discount']/2
            score -= item['sale_price']*traits['frugality']/500
            if recent and recent[0]==item['name']: score *= max(.15,1-traits['curiosity']/100)
            rating=connection.execute('SELECT AVG(rating) FROM office_receipts WHERE agent_id=? AND place=?',(row['id'],item['place'])).fetchone()[0]
            if rating is not None: score += (rating-3)*1.5
            weights.append(max(.15,score))
        return RNG.choices(choices,weights=weights,k=1)[0]['slot']

    def business_candidate(self, now=None):
        from ai_neo.resource_limits import resource_gate
        now=int(time.time()) if now is None else now
        with self.connect() as connection:
            connection.execute('BEGIN IMMEDIATE')
            row=connection.execute(f"SELECT * FROM office_businesses b WHERE next_review<=? AND {resource_gate('b.company_id', job=False)} AND EXISTS(SELECT 1 FROM agents a WHERE a.company_id=b.company_id AND a.status='active') ORDER BY next_review,company_id,place LIMIT 1",(now,)).fetchone()
            if not row: return None
            lease=str(uuid4())
            connection.execute('UPDATE office_businesses SET next_review=?,lease=? WHERE company_id=? AND place=?',(now+600,lease,row['company_id'],row['place']))
            # Only acknowledge the exact feedback read by this decision. New
            # purchases can finish while the local model is thinking.
            receipts=[receipt_view(r) for r in connection.execute('''SELECT r.*,v.lines_json
                FROM office_receipts r JOIN office_visits v ON v.id=r.visit_id
                WHERE r.company_id=? AND r.place=? AND r.reviewed_at=0
                ORDER BY r.created_at,r.rowid LIMIT 20''',(row['company_id'],row['place']))]
            history=[dict(r) for r in connection.execute('SELECT action,reason FROM business_decisions WHERE company_id=? AND place=? ORDER BY created_at DESC LIMIT 3',(row['company_id'],row['place']))]
            menu=[m for m in self._menu(connection,row['company_id'],now) if m['place']==row['place']]
            customers=connection.execute('SELECT COUNT(*) FROM office_receipts WHERE company_id=? AND place=? AND created_at>=?',
                                         (row['company_id'],row['place'],now-86400)).fetchone()[0]
            return dict(row)|{'lease':lease,'receipts':receipts,'history':history,'menu':menu,'name':VENDOR_NAMES[row['place']],
                             'personality':VENDOR_PERSONAS[row['place']],'customers_last_day':customers}

    def apply_business_decision(self, candidate, decision, source='local_model', now=None):
        now=int(time.time()) if now is None else now
        action=decision.get('action','hold');reason=str(decision.get('reason','')).strip()[:500]
        if action not in ('discount','new_item','improve','hold') or not reason: raise ValueError('Quyết định quán chưa hợp lệ.')
        with self.connect() as connection:
            connection.execute('BEGIN IMMEDIATE')
            row=connection.execute('SELECT * FROM office_businesses WHERE company_id=? AND place=? AND lease=?',
                (candidate['company_id'],candidate['place'],candidate['lease'])).fetchone()
            if not row: return False
            cid,place=row['company_id'],row['place']
            effect='Chưa thay đổi giá, thực đơn hay phục vụ.'
            if action=='discount':
                # Fixed, visible price cut, never a fabricated claim of a promotion.
                connection.execute('UPDATE office_businesses SET discount=2,promo_until=? WHERE company_id=? AND place=?',(now+7200,cid,place))
                effect='Đã giảm 2 xu mỗi món trong 2 giờ.'
            elif action=='improve' and row['balance']>=6:
                self._business_coin(connection,cid,place,'improvement',-6,'Cải thiện nguyên liệu và phục vụ',now)
                connection.execute('UPDATE office_businesses SET quality=MIN(95,quality+5),service_seconds=MAX(6,service_seconds-3) WHERE company_id=? AND place=?',(cid,place))
                effect=f"Đã đầu tư 6 xu: chất lượng {row['quality']} → {min(95,row['quality']+5)}/100; phục vụ {row['service_seconds']} → {max(6,row['service_seconds']-3)} giây/lượt."
            elif action=='new_item' and row['balance']>=8:
                name=str(decision.get('name','')).strip();price=int(decision.get('price',10));hunger=int(decision.get('hunger',20));mood=int(decision.get('mood',16))
                if not 3<=len(name)<=70 or not 3<=price<=30 or not 0<=hunger<=55 or not 2<=mood<=25:
                    raise ValueError('Món mới cần tên 3–70 ký tự, giá 3–30 xu, no 0–55, tinh thần 2–25.')
                count=connection.execute('SELECT COUNT(*) FROM office_menu WHERE company_id=? AND place=?',(cid,place)).fetchone()[0]
                duplicate=connection.execute('SELECT 1 FROM office_menu WHERE company_id=? AND place=? AND lower(name)=lower(?)',(cid,place,name)).fetchone()
                retired = None
                if count>=12 and not duplicate:
                    retired=connection.execute('''SELECT m.slot,m.name FROM office_menu m
                        WHERE m.company_id=? AND m.place=? AND m.slot>=? AND NOT EXISTS (
                            SELECT 1 FROM office_visits v WHERE v.company_id=m.company_id
                            AND v.item_index=m.slot AND v.status='traveling')
                        ORDER BY m.created_at,m.slot LIMIT 1''', (cid,place,len(MENU))).fetchone()
                if duplicate or (count>=12 and not retired):
                    action='hold';reason='Giữ thực đơn hiện tại; món trùng tên hoặc món cũ đang phục vụ khách.'
                else:
                    self._business_coin(connection,cid,place,'recipe',-8,'Thử món/trò mới: '+name,now)
                    if retired:
                        connection.execute('''UPDATE office_menu SET name=?,price=?,hunger=?,mood=?,created_at=?
                            WHERE company_id=? AND slot=?''',
                            (name,price,0 if place==3 else hunger,mood,now,cid,retired['slot']))
                        effect=f'Đã đầu tư 8 xu thay {retired["name"]} bằng {name}, giá {price} xu.'
                    else:
                        slot=connection.execute('SELECT COALESCE(MAX(slot),-1)+1 FROM office_menu WHERE company_id=?',(cid,)).fetchone()[0]
                        connection.execute('INSERT INTO office_menu VALUES (?,?,?,?,?,?,?,?)',(cid,slot,place,name,price,0 if place==3 else hunger,mood,now))
                        effect=f'Đã đầu tư 8 xu mở {name}, giá {price} xu.'
            elif action in ('improve','new_item'):
                action='hold';effect='Chưa đủ vốn để thực hiện góp ý; giữ tiền để phục vụ khách.'
            reason=effect+' '+reason
            for receipt in candidate.get('receipts', []):
                connection.execute('''UPDATE office_receipts SET reviewed_at=?,business_response=?
                    WHERE visit_id=? AND company_id=? AND place=? AND reviewed_at=0''',
                    (now,reason,receipt['visit_id'],cid,place))
            # Drain a backlog in bounded batches; regular decisions remain six
            # hours apart so the same complaint does not repeatedly spend funds.
            pending=connection.execute('SELECT 1 FROM office_receipts WHERE company_id=? AND place=? AND reviewed_at=0 LIMIT 1',(cid,place)).fetchone()
            connection.execute('UPDATE office_businesses SET decision=?,next_review=?,lease=\'\' WHERE company_id=? AND place=?',
                               (reason[:1000],now+(600 if pending else 21600),cid,place))
            connection.execute('INSERT INTO business_decisions VALUES (?,?,?,?,?,?,?)',
                (str(uuid4()),cid,place,action,reason,source,now))
        return True

    def _quote_item(self, connection, company_id, slot, wallet, now):
        item=next((m for m in self._menu(connection,company_id,now) if m['slot']==slot),None)
        if not item: raise ValueError('Món không thuộc thực đơn của công ty.')
        return item | {'charged_price':max(1,item['sale_price']-min(wallet['level']-1,3))}

    @staticmethod
    def _visit_lines(connection, visit, row, first, reply, now, phase=''):
        turn=visit['id']+phase
        lines=[]
        for kind,speaker,name,target,line in (
            ('agent',row['id'],row['name'],VENDOR_NAMES[visit['place']],first),
            ('vendor',str(visit['place']),VENDOR_NAMES[visit['place']],row['name'],reply)):
            value=dict(turn_id=turn,speaker_kind=kind,speaker_id=speaker,speaker_name=name,target_name=target,text=line[:180],created_at=now)
            connection.execute('INSERT INTO office_dialogues(id,company_id,turn_id,speaker_kind,speaker_id,speaker_name,target_name,text,created_at) VALUES (?,?,?,?,?,?,?,?,?)',
                (str(uuid4()),row['company_id'],turn,kind,speaker,name,target,line[:180],now))
            lines.append(value)
        return lines

    def _queue_service(self, connection, visit, row, item, now):
        if visit['arrived_at']:
            return json.loads(visit['lines_json']) if now<visit['service_due_at'] else None
        self._ensure_businesses(connection,row['company_id'],now)
        self._profile(connection,row['id'])
        traits=self._traits(connection,row['id'])
        shop=connection.execute('SELECT * FROM office_businesses WHERE company_id=? AND place=?',(row['company_id'],visit['place'])).fetchone()
        due=max(now,shop['ready_at'])+shop['service_seconds']
        connection.execute('UPDATE office_businesses SET ready_at=? WHERE company_id=? AND place=?',(due,row['company_id'],visit['place']))
        name=item['name'].lower()
        choices=[f"Cho mình {name} nhé.",f"Còn {name} không? Mình lấy một phần nhé."]
        if traits['curiosity']>=55: choices.extend([f"Mình thử {name} hôm nay nhé.",f"Mình đang muốn đổi chút không khí, chọn {name} xem sao."])
        if traits['frugality']>=65: choices.append(f"Mình chọn {name}, vừa túi tiền hôm nay.")
        if item.get('discount'): choices.append(f"{name.capitalize()} đang giảm giá à? Cho mình một phần nhé.")
        first=RNG.choice(choices)
        reply=RNG.choice([
            f"Được nhé, mình ghi rồi. Khoảng {due-now} giây, giá {item['charged_price']} xu bạn nhé.",
            f"Có bạn ơi. Đợi mình khoảng {due-now} giây nhé, phần này {item['charged_price']} xu.",
            f"Ừ, mình chuẩn bị ngay khi tới lượt. Khoảng {due-now} giây nữa, {item['charged_price']} xu nhé."])
        if visit['kind'] == 'play':
            first=RNG.choice(['Cho mình một lượt xe điện đụng nhé!', 'Còn xe trống không? Mình muốn chạy vài vòng.', 'Hôm nay mình thử lái xe, cho mình xếp hàng nhé.'])
            reply=f"Có nhé! Vé {item['charged_price']} xu, mỗi lượt 60 giây. Tới lượt có xe trống mình sẽ gọi bạn."

        lines=self._visit_lines(connection,visit,row,first,reply,now,':queue')
        connection.execute("UPDATE office_visits SET arrived_at=?,service_due_at=?,lines_json=? WHERE id=?",(now,due,json.dumps(lines,ensure_ascii=False),visit['id']))
        connection.execute("UPDATE agents SET npc_activity=?,npc_speech='' WHERE id=?",(f"Đang đợi {item['name']} tại quầy",row['id']))
        return lines

    def _pay_shop_visit(self, connection, visit, row, item, now):
        cid,place=row['company_id'],visit['place']
        price=item['charged_price']
        self._coin(connection,cid,row['id'],visit['kind'],-price,item['name'])
        self._business_coin(connection,cid,place,'sale',price,item['name'],now,visit['id'])
        operating=max(1,math.ceil(price*.35))
        self._business_coin(connection,cid,place,'operating',-operating,'Nguyên liệu / vận hành: '+item['name'],now,visit['id'])

    def _settle_shop(self, connection, visit, row, wallet, item, now, *, paid=False):
        cid,place=row['company_id'],visit['place']
        price=item['charged_price']
        if not paid:
            self._pay_shop_visit(connection,visit,row,item,now)
        shop=connection.execute('SELECT quality FROM office_businesses WHERE company_id=? AND place=?',(cid,place)).fetchone()
        quality=max(15,min(100,shop['quality']+RNG.randint(-18,12)))
        wait=max(0,visit['service_due_at']-visit['arrived_at'])
        profile=self._profile(connection,row['id']);traits=self._traits(connection,row['id'])
        patience=20+traits['patience']
        rating=max(1,min(5,round(quality/20)-(1 if wait>patience else 0)))
        uplift=item['mood'] if rating>=4 else max(1,item['mood']//3) if rating==3 else -12
        recent=[dict(r) for r in connection.execute(
            'SELECT item_name,review_text,vendor_reply FROM office_receipts WHERE agent_id=? ORDER BY created_at DESC,rowid DESC LIMIT 8',
            (row['id'],))]
        review_wallet=dict(wallet)
        if paid:
            review_wallet['balance'] += price  # Ride tickets were charged when boarding.
        recent_lines=[r[0] for r in connection.execute('''SELECT review_text FROM office_receipts
            WHERE company_id=? ORDER BY created_at DESC,rowid DESC LIMIT 12''',(cid,))]
        review=make_review(item,review_wallet,traits,profile,quality,wait,rating,uplift,recent,recent_lines=recent_lines)
        connection.execute('UPDATE agent_finances SET hunger=MAX(0,hunger-?),spirit=MAX(0,MIN(100,spirit+?)) WHERE agent_id=?',(item['hunger'],uplift,row['id']))
        connection.execute('''INSERT INTO office_receipts
            (visit_id,company_id,agent_id,place,item_name,price,quality,wait_seconds,rating,complaint,created_at,
             review_text,vendor_reply,feedback_json) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
            (visit['id'],cid,row['id'],place,item['name'],price,quality,wait,rating,review['complaint'],now,
             review['review_text'],review['vendor_reply'],review['feedback_json']))
        # Bring the next review forward without invalidating an in-flight lease.
        connection.execute("""UPDATE office_businesses SET next_review=MIN(next_review,?)
            WHERE company_id=? AND place=? AND lease=''""", (now+600,cid,place))
        return review['bubble'],review['vendor_reply']
