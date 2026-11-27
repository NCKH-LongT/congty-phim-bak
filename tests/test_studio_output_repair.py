import json
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from ai_neo.store import Store
from ai_neo.workers.jobs import workflow_once
from support.studio import StudioPipelineCase


class StudioOutputRepairTests(StudioPipelineCase):
    def response(self, packet):
        return dict(id='receipt-test', choices=[dict(message=dict(content=json.dumps(packet, ensure_ascii=False)),
                    finish_reason='stop')], usage=dict(prompt_tokens=10, completion_tokens=5, total_tokens=15))

    def test_fill_envelope_once_preserves_raw_usage_and_manual_review(self):
        reply = self.response({'output': 'Kịch bản samurai đã hoàn chỉnh.'})
        with patch('ai_neo.workers.transport.request_json', return_value=reply) as api:
            self.assertTrue(workflow_once(self.store))
            self.assertFalse(workflow_once(self.store))
            api.assert_called_once()
        job = self.jobs()['brief']
        self.assertEqual(job['status'], 'review')
        packet = json.loads(job['result_text'])
        self.assertEqual((packet['task_id'], packet['project_id'], packet['input_revision']),
                         (job['id'], 'project-A', 1))
        self.assertEqual(packet['next_recipient'], 'Minh')
        self.assertEqual(self.jobs()['story']['status'], 'blocked')
        request = self.store.studio_dashboard(self.owner, self.company)['requests'][0]
        self.assertEqual(request['response_text'], reply['choices'][0]['message']['content'])
        self.assertEqual(self.store.model_usage_summary(self.owner, self.company)['total']['tokens'], 15)
        mails = self.store.office_mailbox(self.owner, self.company)
        self.assertTrue(any('tự sửa phiếu' in m['subject'] and m['sender'] == 'Bình' for m in mails))

    def test_omitted_missing_keeps_questions_and_waits_for_user(self):
        with patch('ai_neo.workers.transport.request_json', return_value=self.response({
            'output': 'Chọn phong cách cho phim.', 'input_revision': '1',
            'questions': [{'question': 'Chọn phong cách?', 'options': ['Sử thi', 'Tối giản']}]})):
            workflow_once(self.store)
        job = self.jobs()['brief']
        self.assertEqual(job['status'], 'waiting_input')
        self.assertEqual(json.loads(job['result_text'])['missing'], ['Chọn phong cách?'])
        self.assertEqual(self.jobs()['story']['status'], 'blocked')

    def test_model_repairs_invalid_json_using_original_response_and_context(self):
        original = '{"output": "Câu chuyện cũ chưa kết thúc"'
        def repair(url, payload, token='', timeout=120):
            prompt = payload['messages'][-1]['content']
            self.assertIn('lượt tự sửa phiếu', prompt)
            packet = json.loads(prompt.split('Phiếu bàn giao đúng phiên bản: ')[1].split('\nTrả JSON')[0])
            self.assertEqual(packet['output_repair']['previous_response'], original)
            return self.fake_api(url, payload)
        bad = self.response({})
        bad['choices'][0]['message']['content'] = original
        with patch('ai_neo.workers.transport.request_json', return_value=bad):
            workflow_once(self.store)
        with patch('ai_neo.workers.transport.request_json', side_effect=repair) as api:
            workflow_once(self.store)
            self.assertFalse(workflow_once(self.store))
            api.assert_called_once()
        self.assertEqual(self.jobs()['brief']['status'], 'review')
        self.assertEqual(len(self.store.studio_dashboard(self.owner, self.company)['requests']), 2)
        with self.store.connect() as db:
            self.assertEqual(db.execute('SELECT state FROM studio_output_repairs').fetchone()[0], 'recovered')
        self.assertEqual(self.store.model_usage_summary(self.owner, self.company)['total']['tokens'], 55)

    def test_retry_respects_user_attempt_limit_then_resumes_after_grant(self):
        with self.store.connect() as db:
            db.execute("UPDATE users SET role='user' WHERE id=?", (self.owner,))
            db.execute('UPDATE studio_plans SET max_attempts=1 WHERE id=?', (self.plan,))
        with patch('ai_neo.workers.transport.request_json', return_value=self.response({'output': ''})) as api:
            workflow_once(self.store)
            self.assertFalse(workflow_once(self.store))
            api.assert_called_once()
        self.assertEqual(self.jobs()['brief']['budget_block_reason'], 'attempt_limit')
        self.assertTrue(any('Lượt tự sửa đang chờ' in m['subject'] for m in self.store.office_mailbox(self.owner, self.company)))
        with self.store.connect() as db:
            db.execute('UPDATE studio_plans SET max_attempts=2 WHERE id=?', (self.plan,))
            db.execute("UPDATE workflow_jobs SET status='queued' WHERE id=?", (self.jobs()['brief']['id'],))
        self.run_step()
        self.assertEqual(self.jobs()['brief']['status'], 'review')

    def test_existing_error_recovered_once_by_two_workers_without_model_call(self):
        job = self.store.claim_workflow_job()
        raw = json.dumps({'output': 'Kết quả đã lưu ở phiên bản cũ.'})
        self.store.studio_request_result(job, dict(prompt_tokens=10,completion_tokens=5), response_text=raw,finish_reason='stop')
        self.store.fail_workflow_job(job['id'], 'Phiếu đầu ra thiếu nội dung/phạm vi/phiên bản/người nhận; chưa bàn giao.')
        Store(self.store.path)
        with patch('ai_neo.workers.transport.request_json') as api, ThreadPoolExecutor(max_workers=2) as workers:
            results = list(workers.map(lambda _: self.store.recover_studio_output_once(), range(2)))
            self.assertEqual(sum(results), 1)
            api.assert_not_called()
        saved, runs = self.store.workflow_job(self.owner, self.company, job['id'])
        self.assertEqual(saved['status'], 'review')
        self.assertEqual(len(runs), 1)
        self.assertEqual(len(self.store.studio_dashboard(self.owner, self.company)['requests']), 1)

    def test_never_recover_uncertain_provider_call(self):
        job = self.store.claim_workflow_job()
        self.store.studio_request_result(job, error='timeout')
        self.store.fail_workflow_job(job['id'], 'Phiếu đầu ra thiếu nội dung/phạm vi/phiên bản/người nhận; chưa bàn giao.')
        self.assertFalse(self.store.recover_studio_output_once())
        self.assertEqual(self.jobs()['brief']['status'], 'error')
