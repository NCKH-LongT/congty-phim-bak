"""Shop visits, loans and the office economy clock."""

from datetime import date, datetime
from zoneinfo import ZoneInfo
import json
import time
from uuid import uuid4
from ai_neo.office_economy.common import VENDOR_NAMES


class VisitsMixin:
    def _plan_visit(self, connection, row, kind, item_index, amount, now):
        visit_id = str(uuid4())
        wallet=self._wallet(connection,row['id'],row['company_id'])
        item=self._quote_item(connection,row['company_id'],item_index,wallet,now) if kind!='loan' else {}
        place = 4 if kind == 'loan' else item['place']
        activity = 'Đang tới ngân hàng vay xu mua bữa ăn' if kind == 'loan' else f"Đang tới quán mua {item['name']}"
        if kind == 'play':
            activity = 'Đang tới quầy vé xe điện đụng'
        connection.execute(
            'INSERT INTO office_visits(id,company_id,agent_id,place,kind,item_index,amount,due_at,item_snapshot) VALUES (?,?,?,?,?,?,?,?,?)',
            (visit_id, row['company_id'], row['id'], place, kind, item_index, amount, now + 150,json.dumps(item,ensure_ascii=False)))
        connection.execute("UPDATE agents SET npc_place=?,npc_activity=?,npc_speech='',npc_plan=? WHERE id=?",
                           (place, activity, activity, row['id']))
        connection.execute('UPDATE agent_finances SET next_leisure_at=? WHERE agent_id=?', (now + 150, row['id']))
        return visit_id

    def _finish_visit(self, connection, visit, now):
        """Settle a visit once, either on browser arrival or the offline deadline."""
        if visit['status'] != 'traveling':
            return json.loads(visit['lines_json'])
        row = connection.execute('SELECT * FROM agents WHERE id=?', (visit['agent_id'],)).fetchone()
        if not row or row['status'] != 'active' or self._presence_busy(connection, row['id'], now):
            self._cancel_bumper_car(connection, visit['agent_id'])
            connection.execute("UPDATE office_visits SET status='cancelled' WHERE id=?", (visit['id'],))
            return []
        wallet = self._wallet(connection, row['id'], row['company_id'])
        next_food = None
        if visit['kind'] == 'loan':
            tenure = max(0, (datetime.fromtimestamp(now, ZoneInfo('Asia/Ho_Chi_Minh')).date() - date.fromisoformat(row['created_at'][:10])).days)
            limit = wallet['salary'] * (2 + min(tenure // 30, 3))
            amount = min(visit['amount'], max(0, limit - wallet['debt']))
            if amount:
                self._coin(connection, row['company_id'], row['id'], 'loan', amount, 'Vay ngân hàng để mua bữa ăn')
                connection.execute("UPDATE agent_finances SET debt=debt+?,last_interest_day=CASE WHEN last_interest_day='' THEN ? ELSE last_interest_day END WHERE agent_id=?",
                                   (amount, datetime.fromtimestamp(now, ZoneInfo('Asia/Ho_Chi_Minh')).date().isoformat(), row['id']))
                self._mail(connection, row['company_id'], row['id'], 'loan', f"{row['name']} vay ngân hàng",
                           f"Đã vay {amount} xu để ăn. Dư nợ {wallet['debt'] + amount}/{limit} xu; lãi 0,6% mỗi 30 ngày. Tự trả 25% lương mỗi việc.")
                from ai_neo.social_world import RNG
                first = RNG.choice(['Mình đang thiếu tiền ăn, muốn vay một ít rồi trả dần từ lương.',
                                    'Bạn xem giúp mình còn vay được bao nhiêu nhé, mình cần mua bữa ăn.',
                                    'Mình cần xoay ít xu cho bữa này. Khi nhận lương sẽ trích trả nợ.'])
                reply = f"Được nhé, bạn nhận {amount} xu. Khi có lương, một phần sẽ tự trả nợ."
                next_food = self._pick_menu(connection,row,wallet,now,extra=amount)
            else:
                first, reply = 'Mình cần vay ít xu để ăn, bạn xem giúp được không?', 'Hạn mức đã hết rồi bạn ạ. Mình cần trả bớt nợ trước nhé.'
        else:
            item = json.loads(visit['item_snapshot']) or self._quote_item(connection,row['company_id'],visit['item_index'],wallet,now)
            if visit['kind'] == 'play':
                return self._advance_bumper_visit(connection,visit,row,wallet,item,now)
            price = item['charged_price']
            if wallet['balance'] >= price:
                waiting=self._queue_service(connection,visit,row,item,now)
                if waiting is not None: return waiting
                first,reply=self._settle_shop(connection,visit,row,wallet,item,now)
                activity = f"Đang ăn {item['name']}" if visit['kind'] == 'food' else 'Đang chơi và nhảy múa'
                connection.execute("UPDATE agents SET npc_activity=?,npc_speech='' WHERE id=?", (activity, row['id']))
            else:
                first, reply = 'Mình xem lại túi tiền một chút nhé.', 'Không sao bạn ạ, khi nào đủ xu quay lại cũng được.'
        lines = [dict(turn_id=visit['id'], speaker_kind=kind, speaker_id=speaker_id,
                      speaker_name=name, target_name=target, text=text, created_at=now)
                 for kind, speaker_id, name, target, text in (
                     ('agent', row['id'], row['name'], VENDOR_NAMES[visit['place']], first),
                     ('vendor', str(visit['place']), VENDOR_NAMES[visit['place']], row['name'], reply))]
        for line in lines:
            connection.execute('INSERT INTO office_dialogues(id,company_id,turn_id,speaker_kind,speaker_id,speaker_name,target_name,text,created_at) VALUES (?,?,?,?,?,?,?,?,?)',
                               (str(uuid4()), row['company_id'], visit['id'], line['speaker_kind'], line['speaker_id'], line['speaker_name'], line['target_name'], line['text'], now))
        connection.execute("UPDATE office_visits SET status='completed',lines_json=?,due_at=? WHERE id=?",
                           (json.dumps(lines, ensure_ascii=False), now, visit['id']))
        connection.execute('UPDATE agent_finances SET next_leisure_at=? WHERE agent_id=?', (now + 120, row['id']))
        # Preserve eating/playing long enough for the visual sequence, even when a model reply arrives late.
        connection.execute('UPDATE agents SET npc_next_at=MAX(npc_next_at,?) WHERE id=?', (now + 45, row['id']))
        if next_food is not None:
            self._plan_visit(connection, row, 'food', next_food, 0, now)
        self._refresh_mood(connection, row['id'])
        return lines

    def arrive_office_place(self, owner_id, company_id, agent_id, place, visit_id=''):
        from ai_neo.store import NotFound
        now = int(time.time())
        with self.connect() as connection:
            connection.execute('BEGIN IMMEDIATE')
            self._owned(connection, owner_id, company_id)
            row = connection.execute("SELECT * FROM agents WHERE id=? AND company_id=? AND status='active'", (agent_id, company_id)).fetchone()
            if not row or place not in range(5):
                raise NotFound
            if visit_id:
                self._tick_bumper_cars(connection,now)
                visit = connection.execute('SELECT * FROM office_visits WHERE id=? AND agent_id=? AND company_id=? AND place=?',
                                           (visit_id, agent_id, company_id, place)).fetchone()
                if not visit:
                    raise NotFound
                return {'lines': self._finish_visit(connection, visit, now)}
            if row['npc_place'] != place or self._presence_busy(connection, agent_id, now):
                return {'lines': []}
            if connection.execute("SELECT 1 FROM office_visits WHERE agent_id=? AND status='traveling'", (agent_id,)).fetchone():
                return {'lines': []}
            # Reuse the local model's most recent exchange for this shop, if available.
            previous = connection.execute("""SELECT d.turn_id FROM office_dialogues d
                JOIN office_dialogues v ON v.turn_id=d.turn_id AND v.speaker_kind='vendor'
                WHERE d.company_id=? AND d.speaker_kind='agent' AND d.speaker_id=?
                AND v.speaker_id=? AND d.created_at>=? ORDER BY d.created_at DESC LIMIT 1""",
                (company_id, agent_id, str(place), now - 300)).fetchone()
            if previous:
                lines = [dict(line) for line in connection.execute('SELECT * FROM office_dialogues WHERE turn_id=? ORDER BY rowid', (previous['turn_id'],))]
                return {'lines': lines}
        # Natural fallback gives an immediate two-person greeting while Ollama is busy.
        from ai_neo.workers.dialogues import _dialogue_fallback
        candidate = {'company_id': company_id, 'agent': dict(row), 'partner': None,
                     'vendor_index': place, 'vendor_name': VENDOR_NAMES[place], 'turn': now // 60}
        candidate['social'] = self.social_context(agent_id,vendor_index=place,now=now)
        first, reply = _dialogue_fallback(candidate)
        if not self.save_office_dialogue(candidate, first, reply, now):
            return {'lines': []}
        with self.connect() as connection:
            turn = connection.execute("SELECT turn_id FROM office_dialogues WHERE company_id=? AND speaker_id=? ORDER BY rowid DESC LIMIT 1",
                                      (company_id, agent_id)).fetchone()
            lines = [dict(line) for line in connection.execute('SELECT * FROM office_dialogues WHERE turn_id=? ORDER BY rowid', (turn['turn_id'],))]
        return {'lines': lines}

    def office_presence(self, owner_id, company_id):
        with self.connect() as connection:
            self._owned(connection, owner_id, company_id)
            connection.execute('INSERT INTO office_presence(company_id,seen_at) VALUES (?,?) '
                               'ON CONFLICT(company_id) DO UPDATE SET seen_at=excluded.seen_at',
                               (company_id, int(time.time())))

    def economy_cycle(self, now=None):
        """Advance needs or a visit; hunger has its own clock, independent of model latency."""
        now = int(time.time()) if now is None else now
        today = datetime.fromtimestamp(now, ZoneInfo('Asia/Ho_Chi_Minh')).date().isoformat()
        with self.connect() as connection:
            connection.execute('BEGIN IMMEDIATE')
            self._tick_bumper_cars(connection,now)
            visit = connection.execute("""SELECT v.* FROM office_visits v WHERE v.status='traveling'
                AND NOT EXISTS(SELECT 1 FROM office_bumper_rides r WHERE r.visit_id=v.id AND r.status='active')
                AND ((v.arrived_at>0 AND v.service_due_at<=?) OR (v.arrived_at=0 AND v.due_at<=?
                AND NOT EXISTS(SELECT 1 FROM office_presence p WHERE p.company_id=v.company_id AND p.seen_at>?)))
                ORDER BY v.due_at,v.arrived_at,v.rowid LIMIT 1""", (now, now, now - 35)).fetchone()
            if visit:
                self._finish_visit(connection, visit, now)
                return True
            row = connection.execute("""SELECT a.* FROM agents a LEFT JOIN agent_finances f ON f.agent_id=a.id
                WHERE a.status='active' AND (COALESCE(f.next_leisure_at,0)<=? OR COALESCE(f.needs_updated_at,0)=0)
                AND NOT EXISTS(SELECT 1 FROM office_visits v WHERE v.agent_id=a.id AND v.status='traveling')
                ORDER BY COALESCE(f.next_leisure_at,0),a.rowid LIMIT 1""", (now,)).fetchone()
            if not row:
                return False
            agent_id, company_id = row['id'], row['company_id']
            wallet = self._wallet(connection, agent_id, company_id)
            hunger = wallet['hunger']
            if not wallet['needs_updated_at'] or now - wallet['needs_updated_at'] >= 7200:
                hunger = min(100, hunger + 12)
                strain=2+(5 if hunger>=80 else 0)+(3 if wallet['debt']>wallet['salary']*2 else 0)
                connection.execute('UPDATE agent_finances SET hunger=?,needs_updated_at=?,spirit=MAX(0,spirit-?) WHERE agent_id=?', (hunger, now, strain, agent_id))
            debt = self._accrue_coin_interest(connection, wallet, company_id, agent_id, today)
            connection.execute('UPDATE agent_finances SET next_leisure_at=? WHERE agent_id=?', (now + 60, agent_id))
            self._refresh_mood(connection, agent_id)
            if self._presence_busy(connection, agent_id, now):
                return True
            if not self._busy(connection, agent_id) and wallet['last_idle_mail_day'] != today:
                self._mail(connection, company_id, agent_id, 'idle', f"{row['name']} đang tìm việc",
                           'Tôi đang rảnh và cần việc phù hợp để kiếm xu ăn uống, trả nợ. Nhờ bạn hoặc phòng ban khác giao việc giúp tôi.')
                connection.execute('UPDATE agent_finances SET last_idle_mail_day=? WHERE agent_id=?', (today, agent_id))
            # A finished break ends after its dwell time; no endless eating activity at the shop.
            connection.execute("UPDATE agents SET npc_place=NULL,npc_activity='Đang nghỉ tại bàn, sẵn sàng nhận việc',npc_speech='' WHERE id=? AND npc_place IS NOT NULL",(agent_id,))
            if hunger >= 45:
                item_index=self._pick_menu(connection,row,wallet,now)
                if item_index is not None:
                    self._plan_visit(connection, row, 'food', item_index, 0, now)
                else:
                    tenure = max(0, (date.fromisoformat(today) - date.fromisoformat(row['created_at'][:10])).days)
                    limit = wallet['salary'] * (2 + min(tenure // 30, 3))
                    borrow = min(20, max(0, limit - debt))
                    if self._pick_menu(connection,row,wallet,now,extra=borrow) is not None:
                        self._plan_visit(connection, row, 'loan', None, borrow, now)
                    else:
                        connection.execute("UPDATE agents SET npc_activity='Đang tìm việc vì hết hạn mức vay',npc_plan='Nhận việc để có lương, trả nợ và mua bữa ăn' WHERE id=?", (agent_id,))
            else:
                self._idle_break(connection, row, wallet, now)
            connection.execute("DELETE FROM office_visits WHERE status!='traveling' AND due_at<? AND NOT EXISTS(SELECT 1 FROM office_receipts r WHERE r.visit_id=office_visits.id)", (now - 86400,))
            return True
