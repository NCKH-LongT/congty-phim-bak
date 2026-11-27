from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from ai_neo.store import Store, NotFound
from ai_neo.social_world import next_occurrence, VN, repeats
from ai_neo.workers.business import business_once
from ai_neo.workers.dialogues import conversation_once, _dialogue_stiff


class SocietyTests(unittest.TestCase):
    def setUp(self):
        self.tmp=TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.db=Path(self.tmp.name)/'society.sqlite3'; self.store=Store(self.db)
        self.owner=self.store.register('society@example.test','a long test password')
        self.cid=self.store.create_company(self.owner,'Xã hội nhỏ','empty')
        self.department=self.store.add_department(self.owner,self.cid,'Nội dung','Đề xuất ý tưởng')
        self.store.add_role(self.owner,self.cid,self.department,'Biên kịch','Viết kịch bản')
        with self.store.connect() as db:
            role=db.execute('SELECT id FROM roles WHERE department_id=?',(self.department,)).fetchone()[0]
        self.agent=self.store.add_agent(self.owner,self.cid,role,'An',0)
        self.other=self.store.add_agent(self.owner,self.cid,role,'Mai',1)
        model=self.store.add_model(self.owner,self.cid,'Test','http://127.0.0.1:1/v1','test','text','')
        self.store.set_department_model(self.owner,self.cid,self.department,model)
        self.now=1_800_000_000
        with self.store.connect() as db:
            db.execute('UPDATE office_schedules SET enabled=0')
            for agent in (self.agent,self.other):
                self.store._wallet(db,agent,self.cid)
                db.execute('UPDATE agent_finances SET needs_updated_at=?,next_leisure_at=? WHERE agent_id=?',(self.now,self.now+5000,agent))

    def test_full_menu_rotates_custom_item_without_changing_active_visit(self):
        with self.store.connect() as db:
            self.store._ensure_businesses(db,self.cid,self.now)
            db.execute('UPDATE office_businesses SET balance=100,next_review=? WHERE company_id=? AND place=0',
                       (self.now,self.cid))
            db.execute('UPDATE office_businesses SET next_review=? WHERE company_id=? AND place<>0',
                       (self.now+10000,self.cid))
            count=db.execute('SELECT COUNT(*) FROM office_menu WHERE company_id=? AND place=0',(self.cid,)).fetchone()[0]
            first_slot=None
            for index in range(12-count):
                slot=100+index
                if first_slot is None:first_slot=slot
                db.execute('INSERT INTO office_menu VALUES (?,?,?,?,?,?,?,?)',
                           (self.cid,slot,0,f'Trà thử {index}',9,15,10,self.now+index))
            db.execute('''INSERT INTO office_visits(id,company_id,agent_id,place,kind,item_index,due_at)
                VALUES ('active-menu-test',?,?,0,'food',?,?)''',
                (self.cid,self.agent,first_slot,self.now+100))
        candidate=self.store.business_candidate(self.now)
        self.assertTrue(self.store.apply_business_decision(candidate,{
            'action':'new_item','name':'Trà táo quế mới','price':10,'hunger':15,'mood':12,
            'reason':'Khách muốn đổi vị trà'},now=self.now+1))
        menu=self.store.office_menu(self.owner,self.cid)
        self.assertEqual(len([item for item in menu if item['place']==0]),12)
        self.assertTrue(any(item['slot']==first_slot and item['name']=='Trà thử 0' for item in menu))
        self.assertTrue(any(item['name']=='Trà táo quế mới' for item in menu))

    def fund(self, agent, amount=100):
        with self.store.connect() as db: self.store._coin(db,self.cid,agent,'salary',amount,'Lương kiểm thử')

    def test_coin_ecosystem_shows_only_owned_company_balances(self):
        self.fund(self.agent, 100)
        outsider = self.store.register('other-economy@example.test', 'another long password')
        other_company = self.store.create_company(outsider, 'Công ty khác', 'empty')
        mine = self.store.coin_ecosystem(self.owner, self.now)
        self.assertEqual([item['id'] for item in mine], [self.cid])
        self.assertEqual(mine[0]['cash']['salary'], 100)
        self.assertIsNone(mine[0]['price_change'])
        self.assertNotIn(other_company, [item['id'] for item in mine])

    def test_coin_interest_policy_is_scoped_and_interest_is_audited_once(self):
        self.store.set_coin_interest(self.owner, self.cid, 125)
        with self.store.connect() as db:
            db.execute("UPDATE agent_finances SET debt=1000,last_interest_day='2026-01-01' WHERE agent_id=?", (self.agent,))
            wallet = self.store._wallet(db, self.agent, self.cid)
            self.assertEqual(self.store._accrue_coin_interest(db, wallet, self.cid, self.agent, '2026-01-31'), 1012)
            wallet = self.store._wallet(db, self.agent, self.cid)
            self.assertEqual(self.store._accrue_coin_interest(db, wallet, self.cid, self.agent, '2026-01-31'), 1012)
            self.assertEqual(db.execute('SELECT COUNT(*) FROM coin_interest_events WHERE company_id=?', (self.cid,)).fetchone()[0], 1)
        self.assertEqual(self.store.coin_ecosystem(self.owner)[0]['interest_total'], 12)
        with self.assertRaises(ValueError):
            self.store.set_coin_interest(self.owner, self.cid, 1001)

    def test_changing_rate_first_settles_overdue_interest_at_old_rate(self):
        today = datetime.now(VN).date()
        with self.store.connect() as db:
            db.execute('UPDATE agent_finances SET debt=1000,last_interest_day=? WHERE agent_id=?',
                       ((today-timedelta(days=30)).isoformat(), self.agent))
        self.store.set_coin_interest(self.owner, self.cid, 125)
        with self.store.connect() as db:
            event = db.execute('SELECT amount,interest_bps FROM coin_interest_events WHERE agent_id=?', (self.agent,)).fetchone()
            self.assertEqual(tuple(event), (6, 60))
            self.assertEqual(db.execute('SELECT debt FROM agent_finances WHERE agent_id=?', (self.agent,)).fetchone()[0], 1006)
            self.assertEqual(self.store._coin_interest_rate(db, self.cid), 125)

    def visit(self, agent, slot=2, at=None):
        at=self.now if at is None else at
        with self.store.connect() as db:
            row=db.execute('SELECT * FROM agents WHERE id=?',(agent,)).fetchone()
            vid=self.store._plan_visit(db,row,'food' if slot!=4 else 'play',slot,0,at)
        return vid

    def arrive(self,agent,vid,at):
        with self.store.connect() as db: place=db.execute('SELECT place FROM office_visits WHERE id=?',(vid,)).fetchone()[0]
        with patch('ai_neo.office_economy.visits.time.time',return_value=at):
            return self.store.arrive_office_place(self.owner,self.cid,agent,place,vid)['lines']

    def test_queue_completion_once_and_cash_conservation(self):
        self.fund(self.agent); self.fund(self.other)
        a=self.visit(self.agent); b=self.visit(self.other)
        first=self.arrive(self.agent,a,self.now); self.arrive(self.other,b,self.now)
        self.assertEqual(first,self.arrive(self.agent,a,self.now+1))
        self.assertEqual(self.store.world_dashboard(self.owner,self.cid)['cash']['purchases'],0)
        with self.store.connect() as db:
            v=dict(db.execute('SELECT * FROM office_visits WHERE id=?',(b,)).fetchone())
            self.assertEqual(v['service_due_at']-v['arrived_at'],48)
            # Shop queue completes even while the browser is present.
            db.execute('INSERT INTO office_presence VALUES (?,?)',(self.cid,self.now+24))
        self.store.economy_cycle(self.now+24); self.store.economy_cycle(self.now+48)
        self.arrive(self.agent,a,self.now+60)
        data=self.store.world_dashboard(self.owner,self.cid)
        self.assertEqual(len(data['receipts']),2)
        self.assertEqual(data['cash']['issued'],200)
        self.assertEqual(data['cash']['employee_wallets'],176)
        self.assertEqual(data['cash']['shop_wallets'],14)
        self.assertEqual(data['cash']['returned'],10)
        self.assertEqual(data['cash']['difference'],0)
        # Archived wallets remain in total circulation.
        with self.store.connect() as db: db.execute("UPDATE agents SET status='fired' WHERE id=?",(self.other,))
        self.assertEqual(self.store.world_dashboard(self.owner,self.cid)['cash']['archived_wallets'],88)
        self.assertEqual(self.store.world_dashboard(self.owner,self.cid)['cash']['difference'],0)

    def test_promo_quote_survives_expiry_and_business_replay(self):
        self.fund(self.agent)
        candidate=self.store.business_candidate(self.now)
        self.assertEqual(candidate['place'],0)
        self.assertTrue(self.store.apply_business_decision(candidate,{'action':'discount','reason':'Thử thu hút khách'},now=self.now))
        self.assertFalse(self.store.apply_business_decision(candidate,{'action':'improve','reason':'Lặp'},now=self.now))
        vid=self.visit(self.agent,slot=0,at=self.now+7100)
        self.arrive(self.agent,vid,self.now+7300);self.arrive(self.agent,vid,self.now+7350)
        data=self.store.world_dashboard(self.owner,self.cid,now=self.now+7350)
        self.assertEqual(data['receipts'][0]['price'],6)
        self.assertEqual(data['menu'][0]['sale_price'],8)
        self.assertEqual(data['cash']['difference'],0)

    def test_feedback_improvement_and_recipe_use_real_capital(self):
        self.fund(self.agent)
        with self.store.connect() as db:
            db.execute('UPDATE office_businesses SET quality=20,service_seconds=130 WHERE company_id=? AND place=1',(self.cid,))
        vid=self.visit(self.agent);self.arrive(self.agent,vid,self.now);self.arrive(self.agent,vid,self.now+150)
        data=self.store.world_dashboard(self.owner,self.cid)
        self.assertEqual(data['receipts'][0]['complaint'],'Phục vụ chậm')
        self.assertLess(self.store.office_finances(self.owner,self.cid)[self.agent]['spirit'],60)
        with self.store.connect() as db:
            db.execute('UPDATE office_businesses SET next_review=? WHERE place<>1',(self.now+9000,))
        candidate=self.store.business_candidate(self.now+151)
        with patch('ai_neo.workers.transport.request_json',side_effect=RuntimeError('offline')):
            # Restore the claimed lease deadline so worker can claim same shop.
            with self.store.connect() as db: db.execute('UPDATE office_businesses SET next_review=0 WHERE place=1')
            self.assertTrue(business_once(self.store))
        data=self.store.world_dashboard(self.owner,self.cid)
        shop=next(s for s in data['shops'] if s['place']==1)
        self.assertEqual((shop['balance'],shop['quality'],shop['service_seconds']),(1,25,127))
        self.assertEqual(data['cash']['difference'],0)
        # A shop cannot invent funds or spend beyond its balance.
        with self.store.connect() as db: db.execute('UPDATE office_businesses SET next_review=0 WHERE place=1')
        candidate=self.store.business_candidate(self.now+500)
        self.store.apply_business_decision(candidate,{'action':'new_item','name':'Bún nấm','price':15,'hunger':40,'mood':20,'reason':'Đổi món'},now=self.now+500)
        self.assertEqual(len(self.store.world_dashboard(self.owner,self.cid)['menu']),5)
        # A profitable shop can fund a recipe, whose actual menu affects later purchases.
        vid=self.visit(self.agent,at=self.now+700);self.arrive(self.agent,vid,self.now+700);self.arrive(self.agent,vid,self.now+900)
        with self.store.connect() as db: db.execute('UPDATE office_businesses SET next_review=0 WHERE place=1')
        candidate=self.store.business_candidate(self.now+901)
        self.store.apply_business_decision(candidate,{'action':'new_item','name':'Bún nấm','price':15,'hunger':40,'mood':20,'reason':'Đổi món'},now=self.now+901)
        data=self.store.world_dashboard(self.owner,self.cid)
        self.assertEqual(len(data['menu']),6);self.assertEqual(data['cash']['difference'],0)
        self.assertEqual(data['menu'][-1]['name'],'Bún nấm')

    def schedule(self,**values):
        return self.store.save_schedule(self.owner,self.cid,dict(title='Ý tưởng buổi sáng',brief='Đề xuất ba logline',kind='work',agent_id=self.agent,cadence='interval',interval_minutes='15')|values,now=self.now)

    def test_schedule_concurrent_restart_busy_no_auto_salary(self):
        sid=self.schedule()
        with ThreadPoolExecutor(max_workers=2) as pool:
            results=list(pool.map(lambda _:self.store.scheduled_work_once(self.now+900),range(2)))
        self.assertEqual(sum(results),1)
        data=self.store.world_dashboard(self.owner,self.cid)
        self.assertEqual(len(data['runs']),1);self.assertEqual(data['runs'][0]['status'],'queued')
        self.assertEqual(data['cash']['salary'],0)
        self.store=Store(self.db)
        self.assertFalse(self.store.scheduled_work_once(self.now+900))
        self.assertTrue(self.store.scheduled_work_once(self.now+9000))
        data=self.store.world_dashboard(self.owner,self.cid)
        self.assertEqual(data['runs'][0]['status'],'skipped')
        self.assertEqual(next(s for s in data['schedules'] if s['id']==sid)['next_run'],self.now+9900)
        self.assertEqual(len(self.store.agent_office_tasks(self.owner,self.cid,self.agent)),1)
        self.store.toggle_schedule(self.owner,self.cid,sid,False,now=self.now+9000)
        self.assertFalse(self.store.scheduled_work_once(self.now+20000))
        self.store.toggle_schedule(self.owner,self.cid,sid,True,now=self.now+20000)
        self.assertFalse(self.store.scheduled_work_once(self.now+20000))

    def test_schedule_finance_and_validation(self):
        sid=self.schedule(kind='finance',agent_id='')
        self.store.scheduled_work_once(self.now+900)
        self.assertEqual(self.store.office_mailbox(self.owner,self.cid)[0]['report']['type'],'economy')
        with self.assertRaises(ValueError): self.schedule(interval_minutes='0')
        with self.assertRaises(ValueError): self.schedule(local_time='24:00')
        stranger=self.store.register('stranger@test.local','a long test password')
        with self.assertRaises(NotFound): self.store.world_dashboard(stranger,self.cid)
        with self.assertRaises(NotFound): self.store.toggle_schedule(stranger,self.cid,sid,False)
        with self.assertRaises(NotFound): self.schedule(id='missing-id')
        now=int(datetime(2026,11,16,9,1,tzinfo=VN).timestamp())
        nxt=datetime.fromtimestamp(next_occurrence('daily',60,'09:00',now),VN)
        self.assertEqual((nxt.day,nxt.hour),(17,9))
        self.store.ensure_world_defaults();self.store.ensure_world_defaults()
        with self.store.connect() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM office_schedules WHERE builtin_key='daily-finance'").fetchone()[0],1)

    def test_traits_context_repetition_and_local_only(self):
        profile={'personality':'Trầm tính','interests':'vẽ tranh','speaking_style':'nhẹ nhàng','wish':'trồng vườn',
                 'sociability':'20','curiosity':'88','frugality':'90','patience':'15','favorite_place':'2'}
        self.store.update_employee_profile(self.owner,self.cid,self.agent,profile)
        context=self.store.social_context(self.agent,self.other,2,self.now)
        self.assertEqual(context['traits']['curiosity'],88)
        self.assertEqual(context['profile']['interests'],'vẽ tranh')
        self.assertEqual(context['needs']['balance'],0)
        self.assertNotEqual(context['seed'],self.store.social_context(self.agent,now=self.now)['seed'])
        with self.assertRaises(ValueError): self.store.update_employee_profile(self.owner,self.cid,self.agent,profile|{'patience':'200'})
        with self.store.connect() as db: db.execute('UPDATE agents SET npc_place=2 WHERE id=?',(self.agent,))
        candidate=self.store.conversation_candidate()
        first='Mình muốn vẽ một góc vườn yên tĩnh vào cuối tuần.';reply='Bạn có thể thử phác màu lá trước để chọn bố cục nhé.'
        self.assertTrue(self.store.save_office_dialogue(candidate,first,reply))
        self.assertFalse(self.store.save_office_dialogue(candidate,first,reply))
        self.assertTrue(repeats(first+'!', [first]))
        with self.store.connect() as db: db.execute('UPDATE office_dialogue_state SET next_at=0')
        with patch('ai_neo.workers.transport.request_json',return_value={'response':json.dumps({'employee_line':first,'reply_line':reply})}) as model:
            conversation_once(self.store)
        self.assertEqual(model.call_count,2)
        self.assertTrue(all('/api/generate' in call.args[0] for call in model.call_args_list))
        self.assertNotEqual(model.call_args_list[0].args[1]['options']['seed'],model.call_args_list[1].args[1]['options']['seed'])
        with self.store.connect() as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM office_dialogues WHERE text=?',(first,)).fetchone()[0],1)
        # Migration can run twice and preserves balances/constraints.
        Store(self.db);Store(self.db)
        with self.store.connect() as db: self.assertEqual(list(db.execute('PRAGMA foreign_key_check')),[])

    def test_model_stage_directions_rejected_for_peers_and_short_reply_allowed(self):
        peer={'agent':{'name':'An'},'partner':{'name':'Lan'}}
        self.assertTrue(_dialogue_stiff('Nguyễn Minh Anh bước vào quán nhỏ, nhìn chăm chú qua cửa sổ.',
                                      'Lan ngồi xuống chiếc ghế gần đó và cười nhẹ.',peer))
        vendor={'agent':{'name':'An'},'partner':None}
        self.assertFalse(_dialogue_stiff('Mình đang phân vân giữa trà đào và trà sữa, bạn gợi ý nhé.',
                                       'Bạn thích vị chua nhẹ không?',vendor))
        self.assertFalse(_dialogue_stiff('Mình muốn ngồi yên một chút, lát nữa mình nói chuyện tiếp nhé.',
                                       'Ừ, được chứ.',peer))

    def test_legacy_spend_is_not_fabricated_merchant_revenue(self):
        self.fund(self.agent,30)
        with self.store.connect() as db: self.store._coin(db,self.cid,self.agent,'food',-12,'Bữa cũ trước cập nhật')
        data=self.store.world_dashboard(self.owner,self.cid)['cash']
        self.assertEqual((data['issued'],data['employee_wallets'],data['returned'],data['shop_wallets'],data['difference']),(30,18,12,0,0))

    def review_traits(self, agent, **overrides):
        with self.store.connect() as db:
            self.store._profile(db,agent)
            traits=dict(sociability=30,curiosity=30,frugality=30,patience=90,favorite_place=1)|overrides
            db.execute('UPDATE agent_profiles SET traits_json=? WHERE agent_id=?',(json.dumps(traits),agent))

    def only_review_shop(self, place):
        with self.store.connect() as db:
            db.execute('UPDATE office_businesses SET next_review=? WHERE company_id=?',(self.now+999999,self.cid))
            db.execute('UPDATE office_businesses SET next_review=0 WHERE company_id=? AND place=?',(self.cid,place))

    def test_positive_review_is_persisted_with_reply_without_model_call(self):
        self.fund(self.agent);self.review_traits(self.agent)
        with self.store.connect() as db:
            db.execute('UPDATE agent_finances SET hunger=80,spirit=30 WHERE agent_id=?',(self.agent,))
        vid=self.visit(self.agent,slot=3)
        with patch('ai_neo.workers.transport.request_json') as model, patch('ai_neo.social_world.shops.RNG.randint',return_value=0):
            self.arrive(self.agent,vid,self.now)
            lines=self.arrive(self.agent,vid,self.now+60)
            model.assert_not_called()
        data=self.store.world_dashboard(self.owner,self.cid)
        receipt=data['receipts'][0]
        self.assertEqual(receipt['complaint'],'')
        self.assertEqual(receipt['issues'],[])
        self.assertIn('11 xu',receipt['review_text'])
        self.assertIn('20 giây',receipt['review_text'])
        self.assertIn('hủ tiếu',receipt['review_text'].lower())
        self.assertIn(lines[0]['text'],receipt['review_text'])
        self.assertEqual(lines[1]['text'],receipt['vendor_reply'])
        self.assertEqual(receipt['reviewed_at'],0)
        self.store=Store(self.db)
        self.assertEqual(self.arrive(self.agent,vid,self.now+70),lines)
        self.assertEqual(self.store.world_dashboard(self.owner,self.cid)['receipts'],data['receipts'])
        self.assertEqual(data['cash']['difference'],0)

    def test_merchant_reads_specific_feedback_and_only_acknowledges_claimed_receipts(self):
        for agent in (self.agent,self.other):
            self.fund(agent);self.review_traits(agent,patience=10)
        with self.store.connect() as db:
            db.execute('UPDATE office_businesses SET quality=25,service_seconds=90 WHERE company_id=? AND place=1',(self.cid,))
        first=self.visit(self.agent)
        self.arrive(self.agent,first,self.now);self.arrive(self.agent,first,self.now+100)
        self.only_review_shop(1)
        candidate=self.store.business_candidate(self.now+101)
        self.assertEqual(candidate['receipts'][0]['issues'],['wait','quality'])
        self.assertIn('90 giây',candidate['receipts'][0]['review_text'])
        # A second review arrives while the first candidate is outside the DB.
        second=self.visit(self.other,at=self.now+110)
        self.arrive(self.other,second,self.now+110);self.arrive(self.other,second,self.now+220)
        self.assertTrue(self.store.apply_business_decision(candidate,{'action':'improve','reason':'Khách đợi 90 giây và góp ý nước dùng.'},now=self.now+221))
        self.assertFalse(self.store.apply_business_decision(candidate,{'action':'improve','reason':'Không được chi lần hai.'},now=self.now+222))
        receipts={r['visit_id']:r for r in self.store.world_dashboard(self.owner,self.cid)['receipts']}
        self.assertIn('90 → 87',receipts[first]['business_response'])
        self.assertEqual(receipts[second]['reviewed_at'],0)
        self.assertEqual(receipts[second]['business_response'],'')
        self.only_review_shop(1)
        following=self.store.business_candidate(self.now+223)
        self.assertEqual([r['visit_id'] for r in following['receipts']],[second])
        context=self.store.social_context(self.agent,vendor_index=1,now=self.now+224)
        self.assertEqual(context['previous_visits'][0]['business_response'],receipts[first]['business_response'])
        self.assertEqual(self.store.world_dashboard(self.owner,self.cid)['cash']['difference'],0)

    def test_value_feedback_drives_real_discount_and_local_model_sees_review(self):
        self.fund(self.agent);self.review_traits(self.agent,frugality=100)
        vid=self.visit(self.agent)
        with patch('ai_neo.social_world.shops.RNG.randint',return_value=0):
            self.arrive(self.agent,vid,self.now);self.arrive(self.agent,vid,self.now+60)
        self.only_review_shop(1)
        with patch('ai_neo.workers.transport.request_json',side_effect=RuntimeError('offline')) as model:
            self.assertTrue(business_once(self.store))
        self.assertEqual(model.call_count,1)
        self.assertIn('/api/generate',model.call_args.args[0])
        prompt=model.call_args.args[1]['prompt']
        data=self.store.world_dashboard(self.owner,self.cid,now=self.now)
        receipt=data['receipts'][0]
        self.assertEqual(receipt['issues'],['value'])
        self.assertIn('12 xu',receipt['review_text'])
        self.assertIn('review_text',prompt)
        self.assertIn('value',prompt)
        self.assertIn('Đã giảm 2 xu',receipt['business_response'])
        self.assertEqual(next(s for s in data['shops'] if s['place']==1)['discount'],2)
        self.assertEqual(data['cash']['difference'],0)

    def test_insufficient_capital_is_not_reported_as_completed_improvement(self):
        self.fund(self.agent);self.review_traits(self.agent)
        with self.store.connect() as db:
            db.execute('UPDATE office_businesses SET quality=20 WHERE company_id=? AND place=0',(self.cid,))
        vid=self.visit(self.agent,slot=1)
        self.arrive(self.agent,vid,self.now);self.arrive(self.agent,vid,self.now+60)
        self.only_review_shop(0)
        with patch('ai_neo.workers.transport.request_json',side_effect=RuntimeError('offline')):
            self.assertTrue(business_once(self.store))
        data=self.store.world_dashboard(self.owner,self.cid)
        self.assertIn('Chưa đủ vốn',data['receipts'][0]['business_response'])
        self.assertNotIn('Đã đầu tư',data['receipts'][0]['business_response'])
        self.assertEqual(data['shops'][0]['quality'],20)
        self.assertEqual(data['cash']['difference'],0)

    def test_legacy_receipt_recovers_saved_conversation_without_inventing_review(self):
        self.fund(self.agent)
        vid=self.visit(self.agent)
        self.arrive(self.agent,vid,self.now);lines=self.arrive(self.agent,vid,self.now+60)
        with self.store.connect() as db:
            db.execute("UPDATE office_receipts SET review_text='',vendor_reply='',feedback_json='{}' WHERE visit_id=?",(vid,))
        Store(self.db);Store(self.db)
        receipt=self.store.world_dashboard(self.owner,self.cid)['receipts'][0]
        self.assertEqual(receipt['review_text'],lines[0]['text'])
        self.assertEqual(receipt['vendor_reply'],lines[1]['text'])
        with self.store.connect() as db:
            db.execute("UPDATE office_visits SET lines_json='[]' WHERE id=?",(vid,))
        self.assertEqual(self.store.world_dashboard(self.owner,self.cid)['receipts'][0]['review_text'],'')
