from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from ai_neo.store import Store
from ai_neo.workers.jobs import workflow_once
from ai_neo.workers.transport import RequestNotSent
from ai_neo.views.studio_requests import recovery_panel, uncertain_request_panel
from support.studio import StudioPipelineCase


DNS_ERROR = 'Không kết nối được API: [Errno -5] No address associated with hostname'


class StudioRecoveryTests(StudioPipelineCase):
    def setUp(self):
        super().setUp()
        cloud = self.store.add_model(self.owner, self.company, 'Gemini',
            'https://generativelanguage.googleapis.com/v1beta/openai', 'gemini-3.8-flash', 'text', '', api_key='test-key')
        self.assign_brief_model(cloud)
        with self.store.connect() as db:
            db.execute('UPDATE studio_plans SET max_attempts=1 WHERE id=?', (self.plan,))

    def fail_dns(self):
        with patch('ai_neo.workers.transport.request_json', side_effect=RequestNotSent(DNS_ERROR)) as api:
            self.assertTrue(workflow_once(self.store))
            api.assert_called_once()
        return self.store.studio_dashboard(self.owner, self.company)['requests'][0]

    def due(self):
        with self.store.connect() as db:
            db.execute("UPDATE studio_requests SET retry_at='2000-01-01 00:00:00' WHERE recovery_state='scheduled'")

    def test_dns_refunds_reservation_no_attempt_usage_or_receipt_and_reports_once(self):
        request = self.fail_dns()
        self.assertEqual((request['status'], request['actual_usd'], request['failure_kind']), ('not_sent', 0, 'dns'))
        self.assertGreater(request['reserved_usd'], 0)
        self.assertEqual(self.store.studio_attempt_policy(self.owner, self.company, request['job_id'])['used'], 0)
        self.assertEqual(self.store.model_usage_summary(self.owner, self.company)['total']['calls'], 0)
        self.assertNotIn('provider_job_id', recovery_panel([request], 1))
        self.assertEqual(uncertain_request_panel(self.company, [request], 'csrf'), '')
        self.assertIn('giờ Việt Nam', recovery_panel([request], 1))
        with self.assertRaises(ValueError):
            self.store.retry_workflow_job(self.owner, self.company, request['job_id'])
        with patch('ai_neo.workers.transport.request_json') as api:
            for _ in range(3):
                self.assertFalse(workflow_once(self.store))
            api.assert_not_called()
        mails = self.store.office_mailbox(self.owner, self.company)
        self.assertEqual(len(mails), 1)
        self.assertEqual(mails[0]['sender'], 'Bình')
        self.assertEqual(mails[0]['report']['state'], 'scheduled')
        self.assertEqual(mails[0]['job_id'], request['job_id'])
        with self.assertRaises(ValueError):
            self.store.reply_office_mail(self.owner, self.company, mails[0]['id'], 'Chạy lại')

    def test_local_validation_refund_is_not_reported_as_dns(self):
        dns = dict(self.fail_dns())
        validation = dict(dns, attempt=dns['attempt'] + 1, failure_kind='validation',
                          recovery_state='closed', reserved_usd=0.009229)
        self.assertEqual(recovery_panel([dns, validation], dns['revision']), '')

    def test_restart_concurrent_workers_retry_once_and_follow_normal_review(self):
        request = self.fail_dns()
        self.due()
        self.store = Store(self.store.path)
        self.store.recover_running_jobs()
        with patch('ai_neo.workers.transport.request_json', side_effect=self.fake_api) as api:
            with ThreadPoolExecutor(max_workers=2) as pool:
                result = list(pool.map(lambda _: workflow_once(self.store), range(2)))
            self.assertEqual(sorted(result), [False, True])
            api.assert_called_once()
        requests = self.store.studio_job_requests(self.owner, self.company, request['job_id'])
        self.assertEqual([row['attempt'] for row in requests], [2, 1])
        self.assertEqual(len({row['request_key'] for row in requests}), 2)
        self.assertEqual(requests[1]['recovery_state'], 'recovered')
        self.assertEqual(self.jobs()['brief']['status'], 'review')
        self.assertEqual(self.jobs()['story']['status'], 'blocked')
        self.assertEqual(self.store.studio_attempt_policy(self.owner, self.company, request['job_id'])['used'], 1)
        reports = [mail for mail in self.store.office_mailbox(self.owner, self.company) if mail['kind'] == 'request_recovery']
        self.assertEqual(len(reports), 1)
        self.assertEqual(reports[0]['report']['state'], 'recovered')

    def test_backoff_bounded_even_for_admin_and_manual_retry_can_resume(self):
        with self.store.connect() as db:
            db.execute("UPDATE users SET role='admin' WHERE id=?", (self.owner,))
        for index, delay in enumerate((30, 120, 300, None)):
            request = self.fail_dns()
            with self.store.connect() as db:
                seconds = db.execute("SELECT strftime('%s',retry_at)-strftime('%s','now') FROM studio_requests WHERE id=?", (request['id'],)).fetchone()[0]
            if delay:
                self.assertTrue(delay - 2 <= seconds <= delay)
            else:
                self.assertIsNone(seconds)
                self.assertEqual(request['recovery_state'], 'stopped')
            self.due()
        with patch('ai_neo.workers.transport.request_json') as api:
            self.assertFalse(workflow_once(self.store))
            api.assert_not_called()
        self.assertEqual(len(self.store.office_mailbox(self.owner, self.company)), 1)
        self.store.retry_workflow_job(self.owner, self.company, request['job_id'])
        self.run_step()
        reports = [mail for mail in self.store.office_mailbox(self.owner, self.company) if mail['kind'] == 'request_recovery']
        self.assertEqual(reports[0]['report']['state'], 'recovered')

    def test_retry_obeys_budget_and_account_resource_limits(self):
        request = self.fail_dns()
        self.due()
        with self.store.connect() as db:
            db.execute('UPDATE users SET job_limit=0 WHERE id=?', (self.owner,))
        with patch('ai_neo.workers.transport.request_json') as api:
            self.assertFalse(workflow_once(self.store))
            api.assert_not_called()
        with self.store.connect() as db:
            db.execute('UPDATE users SET job_limit=2 WHERE id=?', (self.owner,))
            db.execute("UPDATE studio_plans SET budgets=json_set(budgets,'$.text',0) WHERE id=?", (self.plan,))
        with patch('ai_neo.workers.transport.request_json') as api:
            self.assertFalse(workflow_once(self.store))
            api.assert_not_called()
        self.assertEqual(self.jobs()['brief']['budget_block_reason'], 'budget_limit')
        self.assertEqual(len(self.store.studio_job_requests(self.owner, self.company, request['job_id'])), 1)

    def test_received_but_truncated_response_updates_supervisor_without_another_paid_retry(self):
        request = self.fail_dns()
        with self.store.connect() as db:
            db.execute('UPDATE model_connections SET auto_output_token_limit=output_token_limit')
        self.due()
        def truncated(*args, **kwargs):
            response = self.fake_api(*args, **kwargs)
            response['choices'][0]['finish_reason'] = 'length'
            return response
        with patch('ai_neo.workers.transport.request_json', side_effect=truncated) as api:
            self.assertTrue(workflow_once(self.store))
            self.assertFalse(workflow_once(self.store))
            api.assert_called_once()
        self.assertEqual(self.jobs()['brief']['status'], 'error')
        self.assertEqual(self.store.studio_job_requests(self.owner, self.company, request['job_id'])[0]['status'], 'succeeded')
        report = self.store.office_mailbox(self.owner, self.company)[0]
        self.assertEqual(report['report']['state'], 'token_limit')
        self.assertIn('trần token', report['body'])

    def test_stale_revision_or_archived_job_cancels_timer(self):
        for change in ("input_revision=input_revision+1", "status='archived'"):
            with self.subTest(change=change):
                request = self.fail_dns()
                self.due()
                with self.store.connect() as db:
                    db.execute(f'UPDATE workflow_jobs SET {change} WHERE id=?', (request['job_id'],))
                with patch('ai_neo.workers.transport.request_json') as api:
                    self.assertFalse(workflow_once(self.store))
                    api.assert_not_called()
                row = self.store.studio_job_requests(self.owner, self.company, request['job_id'])[0]
                self.assertEqual(row['recovery_state'], 'cancelled')
                with self.store.connect() as db:
                    db.execute("UPDATE workflow_jobs SET status='queued' WHERE id=?", (request['job_id'],))

    def test_ambiguous_timeout_or_legacy_error_never_auto_refunds(self):
        for error in (TimeoutError('Read timed out'), RuntimeError(DNS_ERROR)):
            with self.subTest(error=error):
                with patch('ai_neo.workers.transport.request_json', side_effect=error):
                    self.assertTrue(workflow_once(self.store))
                request = self.store.studio_dashboard(self.owner, self.company)['requests'][0]
                self.assertEqual(request['status'], 'uncertain')
                self.assertIsNone(request['actual_usd'])
                self.assertEqual(request['recovery_state'], 'needs_review')
                self.due()
                with patch('ai_neo.workers.transport.request_json') as api:
                    self.assertFalse(workflow_once(self.store))
                    api.assert_not_called()
                with self.store.connect() as db:
                    db.execute("UPDATE workflow_jobs SET status='queued',input_revision=input_revision+1 WHERE id=?", (request['job_id'],))
                    db.execute("UPDATE studio_requests SET status='reconciled',actual_usd=0 WHERE id=?", (request['id'],))
