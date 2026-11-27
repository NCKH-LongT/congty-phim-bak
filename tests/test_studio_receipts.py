from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from ai_neo.workers.jobs import workflow_once
from support.studio import StudioPipelineCase


class StudioReceiptTests(StudioPipelineCase):
    def test_crash_after_usage_insert_rolls_back_both_response_and_usage(self):
        record = self.store._record_usage

        def crash(connection, job, usage, source='workflow'):
            record(connection, job, usage, source)
            raise KeyboardInterrupt('Simulated worker shutdown before commit')

        with patch('ai_neo.workers.transport.request_json', side_effect=self.fake_api) as api:
            with patch.object(self.store, '_record_usage', side_effect=crash):
                with self.assertRaises(KeyboardInterrupt):
                    workflow_once(self.store)
            api.assert_called_once()
        request = self.store.studio_dashboard(self.owner, self.company)['requests'][0]
        self.assertEqual(request['status'], 'running')
        self.assertEqual(request['response_text'], '')
        self.assertEqual(self.store.model_usage_summary(self.owner, self.company)['total']['calls'], 0)
        self.store.recover_running_jobs()
        self.assertEqual(self.store.studio_dashboard(self.owner, self.company)['requests'][0]['status'], 'uncertain')

    def test_concurrent_duplicate_receipts_do_not_double_count_or_overwrite_success(self):
        job = self.store.claim_workflow_job()

        def save(_):
            self.store.studio_request_result(job, dict(prompt_tokens=10, completion_tokens=30, _model='resolved-model'),
                                            provider_job_id='provider-test', response_text='Saved response')

        with ThreadPoolExecutor(max_workers=2) as pool:
            list(pool.map(save, range(2)))
        self.store.studio_request_result(job, error='Late error after saving the response')
        request = self.store.studio_dashboard(self.owner, self.company)['requests'][0]
        self.assertEqual(request['status'], 'succeeded')
        self.assertEqual(request['provider_job_id'], 'provider-test')
        self.assertEqual(request['response_text'], 'Saved response')
        report = self.store.model_usage_summary(self.owner, self.company)
        self.assertEqual(report['total']['calls'], 1)
        self.assertEqual(report['total']['tokens'], 40)
        self.assertEqual(report['models'][0]['model_label'], 'resolved-model')
        self.store.recover_running_jobs()
        self.assertEqual(self.store.studio_dashboard(self.owner, self.company)['requests'][0]['status'], 'succeeded')

    def test_provider_omitting_usage_is_not_reported_as_confirmed_zero_cost(self):
        def api(*args, **kwargs):
            response = self.fake_api(*args, **kwargs)
            del response['usage']
            return response

        with patch('ai_neo.workers.transport.request_json', side_effect=api):
            self.assertTrue(workflow_once(self.store))
        request = self.store.studio_dashboard(self.owner, self.company)['requests'][0]
        self.assertEqual(request['status'], 'succeeded')
        self.assertTrue(request['response_text'])
        self.assertIsNone(request['actual_usd'])
        report = self.store.model_usage_summary(self.owner, self.company)
        self.assertEqual(report['total']['calls'], 1)
        self.assertEqual(report['total']['unknown_calls'], 1)
