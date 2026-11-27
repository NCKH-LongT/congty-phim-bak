from uuid import uuid4
import unittest
import test_social_world


class OwnerCoinsTests(unittest.TestCase):
    setUp = test_social_world.SocietyTests.setUp
    def reward(self, count, source='workflow'):
        self.store.record_usage({'company_id': self.cid}, {'total_tokens': count}, source)

    def hire(self, amount=3, request_id=None):
        request_id = request_id or str(uuid4())
        task = self.store.hire_with_coins(self.owner,self.cid,self.agent,'Viết cảnh','Tiếng Anh',amount,request_id)
        return task, request_id

    def test_rewards_use_reported_tokens_and_carry_remainder(self):
        self.reward(600)
        self.store.record_usage({'company_id': self.cid}, {}, 'workflow')
        self.store.record_usage({'company_id': self.cid}, {}, 'film_image')
        self.reward(600)
        self.reward(9000, 'film_image')
        self.assertEqual(self.store.owner_coin_summary(self.owner), dict(balance=10,remainder=200,earned=10,held=0))
        with self.store.connect() as db:
            self.assertEqual(db.execute('SELECT SUM(tokens) FROM owner_coin_ledger').fetchone()[0], 10200)

    def test_hire_hold_idempotent_approve_and_cancel_retry(self):
        self.reward(10000)
        task, request = self.hire()
        self.assertEqual(self.store.hire_with_coins(self.owner,self.cid,self.agent,'Viết cảnh','Tiếng Anh',3,request), task)
        with self.assertRaises(ValueError):
            self.store.hire_with_coins(self.owner,self.cid,self.agent,'Việc khác','Tiếng Anh',3,request)
        self.assertEqual(self.store.owner_coin_summary(self.owner)['held'], 3)
        self.store.cancel_office_task(self.owner,self.cid,task)
        self.assertEqual(self.store.owner_coin_summary(self.owner)['balance'], 10)
        self.store.retry_office_task(self.owner,self.cid,task)
        with self.store.connect() as db:
            db.execute("UPDATE task_outputs SET status='review',result_text='Bản nháp' WHERE task_id=?", (task,))
        self.store.complete_task(self.owner,self.cid,task)
        wallet = self.store.owner_coin_summary(self.owner)
        self.assertEqual((wallet['balance'],wallet['held']), (7,0))
        with self.store.connect() as db:
            self.assertEqual(db.execute('SELECT balance FROM agent_finances WHERE agent_id=?',(self.agent,)).fetchone()[0],3)
            self.assertEqual(db.execute('SELECT status FROM owner_coin_hires WHERE task_id=?',(task,)).fetchone()[0],'paid')

    def test_rejection_and_fire_refund(self):
        self.reward(10000)
        task, _ = self.hire()
        with self.store.connect() as db:
            db.execute("UPDATE task_outputs SET status='review' WHERE task_id=?", (task,))
        self.store.review_office_task(self.owner,self.cid,task,'rejected')
        self.assertEqual(self.store.owner_coin_summary(self.owner)['balance'],10)
        task, _ = self.hire()
        self.store.fire_agent(self.owner,self.cid,self.agent)
        self.assertEqual(self.store.owner_coin_summary(self.owner)['balance'],10)
        with self.store.connect() as db:
            self.store._refund_hire(db,task)
        self.assertEqual(self.store.owner_coin_summary(self.owner)['balance'],10)
