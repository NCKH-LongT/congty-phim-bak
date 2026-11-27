import json
from unittest.mock import patch
from ai_neo.store import NotFound
from ai_neo.workers.jobs import workflow_once
from support.studio import StudioPipelineCase


class StudioRequestsTests(StudioPipelineCase):
    def test_invalid_json_retains_response_and_cost_with_only_one_repair_attempt(self):
        from ai_neo import views
        cloud = self.store.add_model(self.owner, self.company, 'Gemini',
            'https://generativelanguage.googleapis.com/v1beta/openai', 'gemini-3.5-flash-lite', 'text', '', api_key='test-key')
        self.assign_brief_model(cloud)
        original = '{"output": "<script>alert(1)</script>",}'
        def invalid_api(url, payload, token='', timeout=120):
            # Exercise the actual outgoing provider contract and a malformed reply.
            self.assertEqual(payload['response_format']['type'], 'json_schema')
            schema = payload['response_format']['json_schema']['schema']
            self.assertIn('input_revision', schema['required'])
            self.assertEqual(schema['properties']['status']['enum'], ['draft'])
            response = self.fake_api(url, payload)
            response['choices'][0]['message']['content'] = original
            return response
        with patch('ai_neo.workers.transport.request_json', side_effect=invalid_api) as api:
            self.assertTrue(workflow_once(self.store))
            self.assertTrue(workflow_once(self.store))
            self.assertFalse(workflow_once(self.store))
            self.assertEqual(api.call_count, 2)
        job, runs = self.store.workflow_job(self.owner, self.company, self.jobs()['brief']['id'])
        self.assertEqual(job['status'], 'error')
        self.assertIn('Model trả JSON không hợp lệ', job['error_text'])
        self.assertEqual(job['provider_response'], original)
        self.assertEqual(runs, [])
        self.assertEqual(self.jobs()['story']['status'], 'blocked')
        request = self.store.studio_dashboard(self.owner, self.company)['requests'][0]
        self.assertEqual(request['status'], 'succeeded')
        self.assertGreater(request['actual_usd'], 0)
        self.assertEqual(request['response_text'], original)
        user = dict(id=self.owner, email='owner@movie.test', role='user')
        company, _ = self.store.company(self.owner, self.company)
        html = views.workflow_job_page(user, self.store.companies(self.owner), company, job, runs, None, 'token')
        self.assertIn('Phản hồi model', html)
        self.assertIn('&lt;script&gt;alert(1)&lt;/script&gt;', html)
        self.assertNotIn('<script>alert(1)</script>', html)
        self.assertNotIn('Duyệt và chuyển bước tiếp', html)

    def test_structured_output_still_rejects_wrong_revision(self):
        cloud = self.store.add_model(self.owner, self.company, 'Gemini',
            'https://generativelanguage.googleapis.com/v1beta/openai', 'gemini-3.5-flash-lite', 'text', '', api_key='test-key')
        self.assign_brief_model(cloud)
        def stale_api(url, payload, token='', timeout=120):
            response = self.fake_api(url, payload)
            packet = json.loads(response['choices'][0]['message']['content'])
            packet['input_revision'] = 999
            response['choices'][0]['message']['content'] = json.dumps(packet)
            return response
        with patch('ai_neo.workers.transport.request_json', side_effect=stale_api):
            self.assertTrue(workflow_once(self.store))
            self.assertEqual(self.jobs()['brief']['status'], 'queued')
            self.assertTrue(workflow_once(self.store))
        self.assertEqual(self.jobs()['brief']['status'], 'error')
        self.assertEqual(self.jobs()['story']['status'], 'blocked')

    def test_timeout_recovery_keeps_request_and_prevents_blind_retry(self):
        with patch('ai_neo.workers.transport.request_json',side_effect=TimeoutError('timeout')):
            workflow_once(self.store)
        job = self.jobs()['brief']
        self.store.retry_workflow_job(self.owner,self.company,job['id'])
        with patch('ai_neo.workers.transport.request_json') as api:
            self.assertFalse(workflow_once(self.store)); api.assert_not_called()
        requests = self.store.studio_dashboard(self.owner,self.company)['requests']
        self.assertEqual(len(requests),1)
        self.assertEqual(requests[0]['status'],'uncertain')
        self.store.reconcile_studio_request(self.owner,self.company,requests[0]['id'],'provider-confirmed-failure',0)
        self.assertEqual(self.jobs()['brief']['status'], 'error')
        self.assertEqual(self.jobs()['brief']['budget_block_reason'], '')
        with patch('ai_neo.workers.transport.request_json') as api:
            self.assertFalse(workflow_once(self.store)); api.assert_not_called()
        self.store.update_studio_budget(self.owner,self.company,self.plan,dict.fromkeys(('text','image','video','post','reserve'),0),2)
        self.store.retry_workflow_job(self.owner, self.company, job['id'])
        self.run_step()
        requests = self.store.studio_dashboard(self.owner,self.company)['requests']
        self.assertEqual(len({r['request_key'] for r in requests}),2)

    def test_usage_counts_local_cloud_failed_validation_and_keeps_model_snapshot(self):
        self.run_step()
        job = self.jobs()['brief']
        with self.store.connect() as db:
            agent = db.execute('SELECT a.id,r.department_id FROM agents a JOIN roles r ON r.id=a.role_id WHERE a.id=?',(job['agent_id'],)).fetchone()
        self.store.record_usage(dict(company_id=self.company,agent_id=agent['id'],department_id=agent['department_id'],model_id=None,
                                    model_name='qwen-local',base_url='http://ollama:11434'),dict(prompt_tokens=5,completion_tokens=3),'npc')
        self.store.record_usage(dict(company_id=self.company,agent_id=agent['id'],department_id=agent['department_id'],model_id=None,
                                    model_name='cloud',base_url='https://api.provider.test'),{},'chat')
        with self.store.connect() as db: db.execute('UPDATE model_connections SET model_name="renamed" WHERE id=?',(self.model,))
        report = self.store.model_usage_summary(self.owner,self.company)
        self.assertEqual(report['total']['tokens'],48)
        self.assertEqual(report['total']['calls'],3)
        self.assertEqual(report['total']['unknown_calls'],1)
        self.assertEqual(sum(row['tokens'] for row in report['models']),48)
        self.assertEqual(sum(row['tokens'] for row in report['agents']),48)
        self.assertEqual(sum(row['tokens'] for row in report['departments']),48)
        self.assertIn('tiny',{row['model_label'] for row in report['models']})
        other = self.store.register('other@movie.test','another long password')
        with self.assertRaises(NotFound): self.store.model_usage_summary(other,self.company)
        with self.assertRaises(NotFound): self.store.studio_dashboard(other,self.company)

    def test_two_workers_claim_independent_departments_without_duplicate_jobs(self):
        self.store.set_studio_policy(self.owner,self.company,'project-A','auto')
        self.run_step(); self.run_step()
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=2) as pool:
            claimed=list(pool.map(lambda _:self.store.claim_workflow_job(),range(2)))
        self.assertEqual(len({job['id'] for job in claimed}),2)
        self.assertEqual({job['node_key'] for job in claimed},{'episode','characters'})
        self.store.recover_running_jobs()
        self.assertEqual(self.jobs()['episode']['status'],'error')
        self.assertEqual(self.jobs()['characters']['status'],'error')
