from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from ai_neo.store import NotFound, Store
from ai_neo.workers.jobs import workflow_once
from support.studio import StudioPipelineCase


class StudioAttemptsTests(StudioPipelineCase):
    def set_limit(self, limit=1):
        self.store.update_studio_budget(self.owner, self.company, self.plan,
                                       dict.fromkeys(('text', 'image', 'video', 'post', 'reserve')), limit)

    def promote_owner(self):
        with self.store.connect() as db:
            db.execute("UPDATE users SET role='admin' WHERE id=?", (self.owner,))

    def admin(self):
        with self.store.connect() as db:
            return db.execute("SELECT id FROM users WHERE role='admin' AND is_active=1 LIMIT 1").fetchone()[0]

    def exhaust(self):
        self.set_limit()
        job = self.store.claim_workflow_job()
        self.store.studio_request_result(job, dict(prompt_tokens=10, completion_tokens=20), response_text='bad JSON')
        self.store.fail_workflow_job(job['id'], 'Invalid JSON')
        self.store.retry_workflow_job(self.owner, self.company, job['id'])
        self.assertIsNone(self.store.claim_workflow_job())
        self.assertEqual(self.jobs()['brief']['budget_block_reason'], 'attempt_limit')
        return job['id']

    def test_admin_has_no_attempt_cap_and_downgrade_restores_limit(self):
        self.set_limit()
        self.promote_owner()
        for attempt in range(1, 13):
            job = self.store.claim_workflow_job()
            self.assertIsNotNone(job)
            self.store.studio_request_result(job, dict(prompt_tokens=10, completion_tokens=20))
            self.store.fail_workflow_job(job['id'], 'Invalid JSON')
            policy = self.store.studio_attempt_policy(self.owner, self.company, job['id'])
            self.assertTrue(policy['unlimited'])
            self.assertEqual(policy['used'], attempt)
            self.store.retry_workflow_job(self.owner, self.company, job['id'])
        with self.store.connect() as db:
            db.execute("UPDATE users SET role='user' WHERE id=?", (self.owner,))
        with patch('ai_neo.workers.transport.request_json') as api:
            self.assertFalse(workflow_once(self.store))
            api.assert_not_called()
        self.assertEqual(self.jobs()['brief']['budget_block_reason'], 'attempt_limit')
        self.assertFalse(self.store.studio_attempt_policy(self.owner, self.company, job['id'])['unlimited'])

    def test_existing_admin_hold_can_retry_without_modifying_history(self):
        job_id = self.exhaust()
        self.promote_owner()
        self.store = Store(self.store.path)
        self.assertEqual(self.jobs()['brief']['status'], 'blocked_budget')
        self.store.retry_workflow_job(self.owner, self.company, job_id)
        self.assertTrue(self.run_step())
        dashboard = self.store.studio_dashboard(self.owner, self.company)
        self.assertEqual(dashboard['plans'][0]['max_attempts'], 1)
        self.assertEqual(len(dashboard['requests']), 2)
        self.assertEqual(self.jobs()['brief']['status'], 'review')

    def test_admin_still_requires_pricing_budget_and_reconciliation(self):
        job_id = self.exhaust()
        self.promote_owner()
        cloud = self.store.add_model(self.owner, self.company, 'Paid', 'https://api.test/v1', 'paid', 'text', '')
        self.assign_brief_model(cloud)
        self.store.retry_workflow_job(self.owner, self.company, job_id)
        self.assertFalse(self.run_step())
        self.assertEqual(self.jobs()['brief']['budget_block_reason'], 'missing_pricing')
        self.store.update_model_pricing(self.owner, self.company, cloud, 1, 2, True)
        self.store.update_studio_budget(self.owner, self.company, self.plan,
            dict(text=0, image=None, video=None, post=None, reserve=None), 1)
        self.assertFalse(self.run_step())
        self.assertEqual(self.jobs()['brief']['budget_block_reason'], 'budget_limit')
        self.set_limit()
        with patch('ai_neo.workers.transport.request_json', side_effect=TimeoutError('timeout')):
            self.assertTrue(workflow_once(self.store))
        self.store.retry_workflow_job(self.owner, self.company, job_id)
        with patch('ai_neo.workers.transport.request_json') as api:
            self.assertFalse(workflow_once(self.store))
            api.assert_not_called()
        self.assertEqual(self.jobs()['brief']['budget_block_reason'], 'uncertain')

    def test_user_can_increase_without_queuing_or_changing_budget(self):
        job_id = self.exhaust()
        before = self.store.studio_dashboard(self.owner, self.company)
        self.store.increase_studio_attempts(self.owner, self.company, self.plan, 3)
        self.assertEqual(self.jobs()['brief']['status'], 'blocked_budget')
        policy = self.store.studio_attempt_policy(self.owner, self.company, job_id)
        self.assertEqual((policy['used'], policy['limit'], policy['unlimited']), (1, 3, False))
        after = self.store.studio_dashboard(self.owner, self.company)
        self.assertEqual(before['plans'][0]['budgets'], after['plans'][0]['budgets'])
        self.assertEqual([dict(r) for r in before['requests']], [dict(r) for r in after['requests']])
        for limit in (0, -1, 3, 11, 1.5, True, 'nan', ''):
            with self.subTest(limit=limit), self.assertRaises(ValueError):
                self.store.increase_studio_attempts(self.owner, self.company, self.plan, limit)
        self.store.retry_workflow_job(self.owner, self.company, job_id)
        self.assertTrue(self.run_step())

    def test_approval_is_durable_scoped_and_does_not_restart_paid_work(self):
        job_id = self.exhaust()
        other = self.store.create_studio_plan(self.owner, self.company, 'Another', 'Brief', 'project-A')
        request = self.store.request_studio_attempts(self.owner, self.company, self.plan, 15, 'Need more')
        with self.assertRaises(ValueError):
            self.store.request_studio_attempts(self.owner, self.company, self.plan, 20)
        with self.assertRaises(NotFound):
            self.store.decide_studio_attempt_request(self.owner, request, 'approved', 15)
        with self.assertRaises(ValueError):
            self.store.decide_studio_attempt_request(self.admin(), request, 'approved', 14)
        self.store.decide_studio_attempt_request(self.admin(), request, 'approved', 16, 'Granted')
        self.store = Store(self.store.path)
        policy = self.store.studio_attempt_policy(self.owner, self.company, job_id)
        self.assertEqual(policy['limit'], 16)
        self.assertEqual(policy['request']['status'], 'approved')
        self.assertEqual(policy['request']['decision_note'], 'Granted')
        self.assertEqual(self.jobs()['brief']['status'], 'blocked_budget')
        self.assertEqual(policy['used'], 1)
        with self.store.connect() as db:
            self.assertEqual(db.execute('SELECT max_attempts FROM studio_plans WHERE id=?', (other,)).fetchone()[0], 2)
            self.assertFalse(db.execute('PRAGMA foreign_key_check').fetchall())
        with self.assertRaises(ValueError):
            self.store.decide_studio_attempt_request(self.admin(), request, 'approved', 17)
        # Saving a budget can retain a granted limit above the old ten-attempt cap.
        caps = dict.fromkeys(('text', 'image', 'video', 'post', 'reserve'))
        self.store.update_studio_budget(self.owner, self.company, self.plan, caps, 16)
        with self.assertRaises(ValueError):
            self.store.update_studio_budget(self.owner, self.company, self.plan, caps, 17)

    def test_ownership_rejection_and_concurrent_duplicate_requests(self):
        outsider = self.store.register('outsider@example.test', 'a long test password')
        job_id = self.jobs()['brief']['id']
        for operation in (
            lambda: self.store.studio_attempt_policy(outsider, self.company, job_id),
            lambda: self.store.increase_studio_attempts(outsider, self.company, self.plan, 3),
            lambda: self.store.request_studio_attempts(outsider, self.company, self.plan, 12),
            lambda: self.store.admin_studio_attempt_requests(self.owner),
        ):
            with self.assertRaises(NotFound):
                operation()
        def submit(_):
            try:
                return self.store.request_studio_attempts(self.owner, self.company, self.plan, 12)
            except ValueError:
                return None
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(submit, range(2)))
        self.assertEqual(sum(value is not None for value in results), 1)
        request = next(value for value in results if value)
        self.store.decide_studio_attempt_request(self.admin(), request, 'rejected', note='Check output first')
        policy = self.store.studio_attempt_policy(self.owner, self.company, job_id)
        self.assertEqual(policy['request']['status'], 'rejected')
        self.assertEqual(policy['limit'], 2)
        self.store.request_studio_attempts(self.owner, self.company, self.plan, 13)
        self.assertEqual(len(self.store.admin_studio_attempt_requests(self.admin())), 2)
