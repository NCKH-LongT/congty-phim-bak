from concurrent.futures import ThreadPoolExecutor
import json
from unittest.mock import patch

from ai_neo.store import Store
from ai_neo.workers.jobs import workflow_once
from ai_neo.workers.models import run_model
from ai_neo.model_limits import OutputTokenLimitError
from support.studio import StudioPipelineCase


class StudioTokenLimitTests(StudioPipelineCase):
    def setUp(self):
        super().setUp()
        self.cloud = self.store.add_model(self.owner, self.company, 'Gemini',
            'https://generativelanguage.googleapis.com/v1beta/openai', 'gemini-3.8-flash', 'text', '', api_key='test-key')
        self.assign_brief_model(self.cloud)
        with self.store.connect() as db:
            db.execute('UPDATE studio_plans SET max_attempts=10 WHERE id=?', (self.plan,))

    def truncated(self, *args, **kwargs):
        result = self.fake_api(*args, **kwargs)
        result['choices'][0]['finish_reason'] = 'length'
        result['usage'] = dict(prompt_tokens=100, completion_tokens=args[1]['max_tokens'])
        return result

    def test_manager_grants_then_retry_uses_new_budget_and_review_with_one_mail(self):
        with patch('ai_neo.workers.transport.request_json', side_effect=self.truncated):
            self.assertTrue(workflow_once(self.store))
        job = self.jobs()['brief']
        self.assertEqual(job['status'], 'queued')
        mail = self.store.office_mailbox(self.owner, self.company)[0]
        self.assertEqual(mail['sender'], 'Bình')
        self.assertEqual(mail['report']['granted_tokens'], 8192)
        self.assertIn('model có đầu ra lớn hơn', mail['body'])
        # The new request must reserve enough before reaching the mocked provider.
        def success(*args, **kwargs):
            self.assertEqual(args[1]['max_tokens'], 8192)
            q = self.store.studio_job_requests(self.owner, self.company, job['id'])[0]
            self.assertAlmostEqual(q['reserved_usd'], (80000 * .75 + 8192 * 3.75) / 1e6)
            self.assertEqual(q['output_tokens'], 8192)
            return self.fake_api(*args, **kwargs)
        with patch('ai_neo.workers.transport.request_json', side_effect=success) as api:
            self.assertTrue(workflow_once(self.store))
            self.assertFalse(workflow_once(self.store))
            api.assert_called_once()
        self.assertEqual(self.jobs()['brief']['status'], 'review')
        self.assertEqual(self.jobs()['story']['status'], 'blocked')
        self.assertEqual(self.store.model_usage_summary(self.owner, self.company)['total']['calls'], 2)
        reports = [m for m in self.store.office_mailbox(self.owner, self.company) if m['kind'] == 'request_recovery']
        self.assertEqual(len(reports), 1)
        self.assertEqual(reports[0]['report']['state'], 'token_recovered')

    def test_restart_and_concurrent_review_are_idempotent(self):
        job = self.store.claim_workflow_job()
        with patch('ai_neo.workers.transport.request_json', side_effect=self.truncated):
            with self.assertRaises(OutputTokenLimitError):
                run_model(self.store, job)
        self.store = Store(self.store.path)
        self.store.recover_running_jobs()
        with ThreadPoolExecutor(max_workers=2) as pool:
            result = list(pool.map(lambda _: self.store.studio_output_limit_reached(job), range(2)))
        self.assertEqual(sorted(result), [False, True])
        with self.store.connect() as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM studio_token_grants').fetchone()[0], 1)
        self.assertEqual(len(self.store.office_mailbox(self.owner, self.company)), 1)
        self.assertEqual(self.store.claim_workflow_job()['output_tokens'], 8192)

    def test_reviewed_legacy_grant_keeps_token_report_without_inventing_finish_reason(self):
        with patch('ai_neo.workers.transport.request_json', side_effect=self.truncated):
            workflow_once(self.store)
        job = self.jobs()['brief']
        # Older records did not persist provider finish_reason. A reviewed grant remains valid.
        with self.store.connect() as db:
            db.execute("UPDATE studio_requests SET finish_reason='' WHERE job_id=?", (job['id'],))
        from ai_neo.views.studio_requests import token_review_panel
        requests = self.store.studio_job_requests(self.owner, self.company, job['id'])
        self.assertIn('8,192', token_review_panel(self.company, requests, 1))
        with patch('ai_neo.workers.transport.request_json', side_effect=self.fake_api):
            workflow_once(self.store)
        report = next(m['report'] for m in self.store.office_mailbox(self.owner, self.company)
                      if m['kind'] == 'request_recovery')
        self.assertEqual(report['state'], 'token_recovered')
        self.assertEqual(report['granted_tokens'], 8192)

    def test_automatic_crash_recovery_uses_recorded_finish_reason(self):
        job = self.store.claim_workflow_job()
        with patch('ai_neo.workers.transport.request_json', side_effect=self.truncated):
            with self.assertRaises(OutputTokenLimitError):
                run_model(self.store, job)
        self.store.recover_running_jobs()
        self.assertEqual(self.store.claim_workflow_job()['output_tokens'], 8192)

    def test_caps_auto_increases_even_for_admin_and_model_change_resumes(self):
        with self.store.connect() as db:
            db.execute("UPDATE users SET role='admin' WHERE id=?", (self.owner,))
        with patch('ai_neo.workers.transport.request_json', side_effect=self.truncated) as api:
            for _ in range(4):
                self.assertTrue(workflow_once(self.store))
            self.assertFalse(workflow_once(self.store))
            self.assertEqual([call.args[1]['max_tokens'] for call in api.call_args_list], [4096, 8192, 16384, 32768])
        self.assertEqual(self.jobs()['brief']['budget_block_reason'], 'output_token_limit')
        self.assertEqual(self.store.office_mailbox(self.owner, self.company)[0]['report']['state'], 'token_limit')
        other = self.store.add_model(self.owner, self.company, 'New local', 'http://ollama:11434/v1', 'different', 'text', '')
        self.store.update_model_output_limits(self.owner, self.company, other, 16384, 32768)
        self.assign_brief_model(other)
        self.assertEqual(self.jobs()['brief']['status'], 'queued')
        new_job = self.store.claim_workflow_job()
        self.assertEqual((new_job['model_id'], new_job['output_tokens']), (other, 16384))

    def test_budget_and_attempt_limits_are_preserved(self):
        with patch('ai_neo.workers.transport.request_json', side_effect=self.truncated):
            workflow_once(self.store)
        # Enough for the old reservation, but not the increased output plus prior usage.
        with self.store.connect() as db:
            db.execute("UPDATE studio_plans SET budgets=json_set(budgets,'$.text',0.09) WHERE id=?", (self.plan,))
        with patch('ai_neo.workers.transport.request_json') as api:
            self.assertFalse(workflow_once(self.store))
            api.assert_not_called()
        self.assertEqual(self.jobs()['brief']['budget_block_reason'], 'budget_limit')
        self.assertEqual(self.store.office_mailbox(self.owner, self.company)[0]['report']['state'], 'token_blocked')
        with self.store.connect() as db:
            db.execute("UPDATE studio_plans SET budgets=json_set(budgets,'$.text',NULL),max_attempts=1 WHERE id=?", (self.plan,))
        self.store.retry_workflow_job(self.owner, self.company, self.jobs()['brief']['id'])
        self.assertIsNone(self.store.claim_workflow_job())
        self.assertEqual(self.jobs()['brief']['budget_block_reason'], 'attempt_limit')

    def test_stale_revision_and_uncertain_calls_cannot_get_grants(self):
        job = self.store.claim_workflow_job()
        self.store.studio_request_result(job, error='timeout')
        self.assertFalse(self.store.studio_output_limit_reached(job))
        with self.store.connect() as db:
            db.execute("UPDATE studio_requests SET status='succeeded',finish_reason='length' WHERE id=?", (job['request_id'],))
            db.execute('UPDATE workflow_jobs SET input_revision=input_revision+1 WHERE id=?', (job['id'],))
        self.assertFalse(self.store.studio_output_limit_reached(job))
        with self.store.connect() as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM studio_token_grants').fetchone()[0], 0)

    def test_long_complete_response_is_not_silently_cut_at_100000_characters(self):
        output = 'Đầy đủ nội dung. ' * 7000
        def long_response(*args, **kwargs):
            response = self.fake_api(*args, **kwargs)
            packet = json.loads(response['choices'][0]['message']['content'])
            packet['output'] = output
            response['choices'][0]['message']['content'] = json.dumps(packet, ensure_ascii=False)
            return response
        with patch('ai_neo.workers.transport.request_json', side_effect=long_response):
            workflow_once(self.store)
        job = self.jobs()['brief']
        self.assertEqual(job['status'], 'review')
        self.assertEqual(json.loads(job['result_text'])['output'], output)
        self.assertGreater(len(self.store.studio_job_requests(self.owner, self.company, job['id'])[0]['response_text']), 100000)

    def test_same_settings_never_restart_and_increased_ceiling_grants_before_retry(self):
        self.store.update_model_output_limits(self.owner, self.company, self.cloud, 4096, 4096)
        with patch('ai_neo.workers.transport.request_json', side_effect=self.truncated):
            workflow_once(self.store)
        self.assertEqual(self.jobs()['brief']['budget_block_reason'], 'output_token_limit')
        self.assign_brief_model(self.cloud)
        self.store.update_model_output_limits(self.owner, self.company, self.cloud, 4096, 4096)
        self.assertIsNone(self.store.claim_workflow_job())
        self.store.update_model_output_limits(self.owner, self.company, self.cloud, 4096, 8192)
        self.assertEqual(self.store.claim_workflow_job()['output_tokens'], 8192)
