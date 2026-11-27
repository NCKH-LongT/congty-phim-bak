"""Waiting work and urgent needs must agree between simulation, scene and chat."""

import json
import time
from unittest.mock import patch

from ai_neo.store import Store
from support.studio import StudioPipelineCase
from support.http import CompanyCase


class OfficePresenceTests(StudioPipelineCase):
    def prepare_wallet(self, hunger=80, balance=0):
        self.now = int(time.time())
        self.agent = self.jobs()['brief']['agent_id']
        with self.store.connect() as db:
            for row in db.execute('SELECT id FROM agents WHERE company_id=?', (self.company,)).fetchall():
                self.store._wallet(db, row['id'], self.company)
            db.execute('UPDATE agent_finances SET needs_updated_at=?,next_leisure_at=?', (self.now, self.now + 9999))
            db.execute('UPDATE agent_finances SET hunger=?,next_leisure_at=0 WHERE agent_id=?', (hunger, self.agent))
            if balance:
                self.store._coin(db, self.company, self.agent, 'salary', balance, 'Tiền thử nghiệm')

    def person(self):
        return next(a for a in self.store.company_team(self.owner, self.company)[0] if a['id'] == self.agent)

    def test_waiting_review_can_borrow_eat_and_comment_without_approving_work(self):
        self.run_step()
        self.prepare_wallet()
        with self.store.connect() as db:
            self.assertTrue(self.store._busy(db, self.agent))
            self.assertFalse(self.store._presence_busy(db, self.agent))
        self.store.economy_cycle(self.now)
        wallet = self.store.office_finances(self.owner, self.company)[self.agent]
        self.assertEqual(wallet['visit']['kind'], 'loan')
        self.assertFalse(self.person()['busy'])
        self.assertEqual(self.person()['npc_place'], 4)
        self.assertEqual(self.person()['work']['status'], 'review')
        with patch('ai_neo.office_economy.visits.time.time', return_value=self.now + 1):
            lines = self.store.arrive_office_place(self.owner, self.company, self.agent, 4, wallet['visit']['id'])['lines']
        self.assertEqual([line['speaker_kind'] for line in lines], ['agent', 'vendor'])
        wallet = self.store.office_finances(self.owner, self.company)[self.agent]
        visit = wallet['visit']
        self.assertEqual(visit['kind'], 'food')
        with patch('ai_neo.office_economy.visits.time.time', return_value=self.now + 2):
            order = self.store.arrive_office_place(self.owner, self.company, self.agent, visit['place'], visit['id'])['lines']
        self.assertEqual(len(order), 2)
        self.store.economy_cycle(self.now + 100)
        wallet = self.store.office_finances(self.owner, self.company)[self.agent]
        self.assertLess(wallet['hunger'], 80)
        self.assertEqual(wallet['completed'], 0)
        self.assertEqual(self.jobs()['brief']['status'], 'review')
        self.assertEqual(self.jobs()['story']['status'], 'blocked')
        with self.store.connect() as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM office_receipts WHERE agent_id=?', (self.agent,)).fetchone()[0], 1)
            self.assertEqual(db.execute('SELECT COUNT(*) FROM office_dialogues WHERE turn_id=?', (visit['id'],)).fetchone()[0], 2)
        self.assertEqual(self.store.world_dashboard(self.owner, self.company)['cash']['difference'], 0)

    def test_critical_hunger_takes_a_break_without_cancelling_running_job(self):
        self.prepare_wallet()
        with self.store.connect() as db:
            db.execute("UPDATE workflow_jobs SET status='running' WHERE id=?", (self.jobs()['brief']['id'],))
            self.store._sync_work_activity(db, self.agent)
        self.store.economy_cycle(self.now)
        visit = self.store.office_finances(self.owner, self.company)[self.agent]['visit']
        self.assertEqual(visit['kind'], 'loan')
        with self.store.connect() as db:
            self.store._sync_work_activity(db, self.agent)
        self.assertEqual(self.jobs()['brief']['status'], 'running')
        self.assertEqual(self.person()['npc_place'], 4)
        self.assertFalse(self.person()['busy'])

    def test_free_social_visit_does_not_need_salary_and_survives_late_model_reply(self):
        self.prepare_wallet(hunger=20)
        with self.store.connect() as db:
            db.execute("UPDATE workflow_jobs SET status='waiting_tool' WHERE id=?", (self.jobs()['brief']['id'],))
        with patch('ai_neo.social_world.RNG.random', return_value=0), patch('ai_neo.social_world.RNG.choice', return_value=2):
            self.store.economy_cycle(self.now)
        self.assertEqual(self.person()['npc_place'], 2)
        self.store.update_npc(self.agent, '', 'Cũ', 'Nghỉ một lát.', None, idle=True)
        self.assertEqual(self.person()['npc_place'], 2)
        wallet = self.store.office_finances(self.owner, self.company)[self.agent]
        self.assertEqual((wallet['balance'], wallet['debt'], wallet['completed']), (0, 0, 0))
        self.assertIsNone(wallet['visit'])  # Looking/chatting is not a purchase.
        self.assertIn('Ghé quán', self.store.chat_context(self.owner, self.company, self.agent)['activity'])
        with self.store.connect() as db:
            cooldown = db.execute('SELECT next_social_at FROM agent_finances WHERE agent_id=?', (self.agent,)).fetchone()[0]
        self.assertGreaterEqual(cooldown, self.now + 300)

    def test_entertainment_does_not_require_completed_work_but_keeps_meal_money(self):
        self.prepare_wallet(hunger=20, balance=40)
        with self.store.connect() as db:
            db.execute("UPDATE workflow_jobs SET status='blocked' WHERE agent_id=?", (self.agent,))
            db.execute('UPDATE agent_finances SET spirit=95 WHERE agent_id=?', (self.agent,))
        with patch('ai_neo.social_world.RNG.random', return_value=0):
            self.store.economy_cycle(self.now)
        wallet = self.store.office_finances(self.owner, self.company)[self.agent]
        self.assertEqual(wallet['visit']['kind'], 'play')
        self.assertEqual(wallet['completed'], 0)
        with self.store.connect() as db:
            item = json.loads(db.execute('SELECT item_snapshot FROM office_visits WHERE id=?', (wallet['visit']['id'],)).fetchone()[0])
        self.assertGreaterEqual(wallet['balance'] - item['charged_price'], 12)


class EmployeeProfileHTTPTests(CompanyCase):
    def test_rename_and_random_profile_preserve_identity_history_and_access_rules(self):
        _, _, path = self.owner.create_company('Hồ sơ', 'liem_movie_v1')
        cid = path.rsplit('/', 1)[-1]
        store = self.server.store
        with store.connect() as db:
            owner = db.execute('SELECT owner_id FROM companies WHERE id=?', (cid,)).fetchone()[0]
        agent = store.company_team(owner, cid)[0][0]['id']
        endpoint = path + '/agents/' + agent
        store.save_agent_chat(owner, cid, agent, 'Nhớ dự án A', 'Đã ghi nhớ.')
        profile = store.employee_memory(owner, cid, agent)['profile']
        fields = {key: profile[key] for key in ('personality', 'interests', 'speaking_style', 'wish')}
        self.assertEqual(self.owner.request(endpoint + '/profile', fields | {'name': 'Châu'})[0], 403)
        self.assertEqual(self.owner.post(endpoint + '/profile', **fields, name='Châu')[0], 200)
        self.assertEqual(self.owner.post(endpoint + '/profile', **fields, name='bad\x00name')[0], 400)
        self.assertEqual(self.owner.post(endpoint + '/profile', profile_action='randomize')[0], 200)
        memory = json.loads(self.owner.request(endpoint + '/memory.json')[1])
        self.assertEqual(memory['profile']['name'], 'Châu')
        self.assertTrue(all(0 <= value <= 100 for value in memory['profile']['traits'].values()))
        self.assertEqual(len(store.chat_history(owner, cid, agent)['history']), 1)
        self.assertTrue(any(event['kind'] == 'profile' for event in memory['events']))
        persisted = Store(store.path).employee_memory(owner, cid, agent)['profile']
        self.assertEqual(persisted, memory['profile'])
        scene = json.loads(self.owner.request(path + '/scene.json')[1])
        self.assertEqual(next(a for a in scene['agents'] if a['id'] == agent)['name'], 'Châu')
        self.assertIn('busy', scene['agents'][0])
        stranger = self.visitor('profile-outsider@example.test')
        self.assertEqual(stranger.post(endpoint + '/profile', profile_action='randomize')[0], 404)
