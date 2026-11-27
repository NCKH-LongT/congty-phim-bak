import base64
import json
import unittest
from unittest.mock import patch

from ai_neo.workers.images import generate_png, validate_image_model, GEMINI_IMAGE_MODEL
from ai_neo.workers.transport import RequestNotSent
from ai_neo.film_sync.worker import film_sync_once
from support.film_sync import FilmSyncCase, PNG


def gemini_response():
    return {'candidates': [{'content': {'parts': [{'inlineData': {'mimeType': 'image/png', 'data': PNG}}]}}],
            'usageMetadata': {'promptTokenCount': 25, 'candidatesTokenCount': 1120, 'totalTokenCount': 1145}}


class GeminiImageAdapterTests(unittest.TestCase):
    model = dict(base_url='https://generativelanguage.googleapis.com/v1beta/openai',
                 model_name=GEMINI_IMAGE_MODEL, modality='image')

    def test_native_endpoint_key_header_and_png_usage(self):
        with patch('ai_neo.workers.transport.request_json', return_value=gemini_response()) as call:
            content, usage = generate_png(self.model, 'Bối cảnh núi tuyết', 'private-key')
        args, kwargs = call.call_args
        self.assertEqual(args[0], 'https://generativelanguage.googleapis.com/v1beta/models/' + GEMINI_IMAGE_MODEL + ':generateContent')
        self.assertNotIn('private-key', args[0])
        self.assertEqual(kwargs['headers'], {'x-goog-api-key': 'private-key'})
        self.assertEqual(args[1]['generationConfig']['imageConfig'], {'imageSize': '1K'})
        self.assertEqual(args[1]['generationConfig']['responseModalities'], ['TEXT', 'IMAGE'])
        self.assertEqual(content, base64.b64decode(PNG))
        self.assertEqual(usage['prompt_tokens'], 25)
        self.assertEqual(usage['completion_tokens'], 1120)

    def test_text_model_and_missing_key_fail_without_provider_call(self):
        with patch('ai_neo.workers.transport.request_json') as call:
            with self.assertRaisesRegex(ValueError, 'không phải model Gemini tạo ảnh'):
                generate_png(self.model | {'model_name': 'gemini-3.1-flash-lite'}, 'prompt', 'key')
            with self.assertRaisesRegex(ValueError, 'Thiếu API key'):
                generate_png(self.model, 'prompt', '')
            call.assert_not_called()

    def test_blocked_or_non_png_reply_is_not_retried(self):
        for response in ({'promptFeedback': {'blockReason': 'SAFETY'}},
                         {'candidates': [{'content': {'parts': [{'text': 'Không có ảnh'}]}}]},
                         {'candidates': [{'content': {'parts': [{'inlineData': {'mimeType': 'image/png', 'data': 'bm90IGEgcG5n'}}]}}]}):
            with self.subTest(response=response), patch('ai_neo.workers.transport.request_json', return_value=response) as call:
                with self.assertRaises(ValueError):
                    generate_png(self.model, 'prompt', 'key')
                self.assertEqual(call.call_count, 1)


class GeminiSceneryTests(FilmSyncCase):
    def gemini_job(self):
        job = self.prepare_scenery()
        with self.store.connect() as c:
            model = c.execute("SELECT id FROM model_connections WHERE model_name='image-model'").fetchone()[0]
            c.execute('UPDATE model_connections SET base_url=?,model_name=? WHERE id=?',
                      ('https://generativelanguage.googleapis.com/v1beta/openai', GEMINI_IMAGE_MODEL, model))
        return job, model

    def test_son_generates_gemini_png_for_b_and_p_uploads_and_records_paid_usage(self):
        job, model = self.gemini_job()
        with patch('ai_neo.workers.transport.request_json', return_value=gemini_response()) as call:
            film_sync_once(self.store)
        self.assertEqual(call.call_count, 2)
        self.assertTrue(all(c.args[0].endswith(':generateContent') for c in call.call_args_list))
        self.assertTrue(all(c.kwargs['headers']['x-goog-api-key'] == 'image-private-key' for c in call.call_args_list))
        self.assertEqual(self.jobs()['environment']['status'], 'review')
        self.assertEqual(len(self.store.asset_versions(self.owner, self.company, job['id'])), 2)
        self.assertFalse(any(name == 'film_generate_character_images' for name, _ in self.calls))
        with self.store.connect() as c:
            usage = c.execute("SELECT * FROM model_usage WHERE source='film_image'").fetchall()
        self.assertEqual(len(usage), 2)
        self.assertTrue(all(r['billing_kind'] == 'paid' and r['agent_id'] == job['agent_id'] for r in usage))
        self.assertAlmostEqual(sum(r['estimated_cost_usd'] for r in usage), .08)
        self.assertNotIn('image-private-key', self.media_op(job)['progress_json'])

    def test_manager_corrects_text_image_mismatch_without_changing_department_model(self):
        job, model = self.gemini_job()
        with self.store.connect() as c:
            c.execute("UPDATE model_connections SET model_name='gemini-3.1-flash-lite',image_unit_cost=NULL WHERE id=?", (model,))
        with patch('ai_neo.workers.transport.request_json', return_value=gemini_response()) as call:
            film_sync_once(self.store)
        self.assertEqual(call.call_count, 2)
        self.assertTrue(all(GEMINI_IMAGE_MODEL + ':generateContent' in item.args[0] for item in call.call_args_list))
        self.assertTrue(all(item.kwargs['headers']['x-goog-api-key'] == 'image-private-key' for item in call.call_args_list))
        op = self.media_op(job)
        self.assertEqual(op['status'], 'succeeded')
        self.assertEqual(self.jobs()['environment']['status'], 'review')
        with self.store.connect() as c:
            row = c.execute('SELECT * FROM model_connections WHERE id=?', (model,)).fetchone()
            self.assertEqual(row['api_key'], 'image-private-key')
            self.assertEqual(row['model_name'], 'gemini-3.1-flash-lite')
            switch = c.execute('SELECT * FROM studio_image_model_switches WHERE op_id=?', (op['id'],)).fetchone()
            self.assertEqual(switch['created_connection'], 1)
            self.assertNotEqual(switch['target_model_id'], model)
            self.assertEqual(json.loads(op['progress_json'])['model_id'], switch['target_model_id'])
            mail = c.execute('SELECT * FROM office_mail WHERE id=?', (switch['mail_id'],)).fetchone()
            self.assertEqual(mail['sender_agent_id'], self.store._studio_manager(c, self.company))
            self.assertEqual(mail['job_id'], job['id'])
            self.assertEqual(json.loads(mail['report_json'])['type'], 'image_model_recovery')
            self.assertNotIn('image-private-key', mail['body'] + mail['report_json'])
            self.assertIn('không phải model Gemini tạo ảnh', mail['body'])
            self.assertEqual(c.execute("SELECT COUNT(*) FROM agent_work_events WHERE event='model_changed'").fetchone()[0], 1)
            self.assertEqual(c.execute('SELECT COUNT(*) FROM departments WHERE model_id=?', (model,)).fetchone()[0], 1)

    def test_manager_prefers_existing_company_image_model_and_its_key(self):
        job, model = self.gemini_job()
        target = self.store.add_model(self.owner, self.company, 'Ảnh riêng',
            'https://generativelanguage.googleapis.com/v1beta', GEMINI_IMAGE_MODEL, 'image', '', api_key='own-image-key')
        with self.store.connect() as c:
            c.execute("UPDATE model_connections SET model_name='gemini-3.1-flash-lite',modality='text' WHERE id=?", (model,))
        with patch('ai_neo.workers.transport.request_json', return_value=gemini_response()) as call:
            film_sync_once(self.store)
        self.assertEqual(self.jobs()['environment']['status'], 'review')
        self.assertTrue(all(item.kwargs['headers']['x-goog-api-key'] == 'own-image-key' for item in call.call_args_list))
        with self.store.connect() as c:
            switch = c.execute('SELECT * FROM studio_image_model_switches').fetchone()
        self.assertEqual(switch['created_connection'], 0)
        self.assertEqual(switch['target_model_id'], target)

    def test_no_key_never_borrows_another_company_credential(self):
        job, model = self.gemini_job()
        outsider = self.store.register('other-image@test.example', 'test long password')
        other_company = self.store.create_company(outsider, 'Other', 'liem_movie_v1')
        self.store.add_model(outsider, other_company, 'Ảnh không thuộc công ty',
            'https://generativelanguage.googleapis.com/v1beta', GEMINI_IMAGE_MODEL, 'image', '', api_key='other-key')
        with self.store.connect() as c:
            c.execute("UPDATE model_connections SET model_name='gemini-3.1-flash-lite',api_key='',secret_env='' WHERE id=?", (model,))
        with patch('ai_neo.workers.transport.request_json') as call:
            film_sync_once(self.store)
            self.store.retry_workflow_job(self.owner, self.company, job['id'])
            film_sync_once(self.store)
            call.assert_not_called()
        op = self.media_op(job)
        self.assertEqual(op['status'], 'waiting_review')
        self.assertIn('chưa tìm được model ảnh', op['error_text'])
        with self.store.connect() as c:
            self.assertEqual(c.execute('SELECT COUNT(*) FROM studio_image_model_switches').fetchone()[0], 0)
            self.assertEqual(c.execute('SELECT COUNT(*) FROM office_mail WHERE id=?', (op['mail_id'],)).fetchone()[0], 1)

    def test_recovery_keeps_budget_limit_and_survives_restart_without_repeat_report(self):
        from ai_neo.store import Store
        job, model = self.gemini_job()
        with self.store.connect() as c:
            c.execute("UPDATE model_connections SET model_name='gemini-3.1-flash-lite' WHERE id=?", (model,))
            budgets = json.loads(c.execute('SELECT budgets FROM studio_plans WHERE id=?', (self.plan,)).fetchone()[0])
            budgets['image'] = .01
            c.execute('UPDATE studio_plans SET budgets=? WHERE id=?', (json.dumps(budgets), self.plan))
        with patch('ai_neo.workers.transport.request_json') as call:
            film_sync_once(self.store)
            call.assert_not_called()
        op = self.media_op(job)
        self.assertEqual(op['status'], 'waiting_review')
        self.assertIn('Ngân sách', op['error_text'])
        self.assertEqual(op['progress_json'], '{}')
        self.assertIsNone(op['reserved_usd'])
        self.store = Store(self.store.path)
        with self.store.connect() as c:
            budgets['image'] = .2
            c.execute('UPDATE studio_plans SET budgets=? WHERE id=?', (json.dumps(budgets), self.plan))
        self.store.retry_workflow_job(self.owner, self.company, job['id'])
        with patch('ai_neo.workers.transport.request_json', return_value=gemini_response()) as call:
            film_sync_once(self.store)
        self.assertEqual(call.call_count, 2)
        self.assertEqual(self.jobs()['environment']['status'], 'review')
        with self.store.connect() as c:
            self.assertEqual(c.execute('SELECT COUNT(*) FROM studio_image_model_switches').fetchone()[0], 1)
            self.assertEqual(c.execute("SELECT COUNT(*) FROM agent_work_events WHERE event='model_changed'").fetchone()[0], 1)

    def test_started_batch_does_not_switch_even_when_valid_replacement_exists(self):
        job, model = self.gemini_job()
        with patch('ai_neo.workers.transport.request_json', side_effect=RequestNotSent('DNS unavailable')):
            film_sync_once(self.store)
        self.assertEqual(self.media_op(job)['status'], 'waiting_connection')
        self.store.add_model(self.owner, self.company, 'Replacement',
            'https://generativelanguage.googleapis.com/v1beta', GEMINI_IMAGE_MODEL, 'image', '', api_key='new-key')
        with self.store.connect() as c:
            c.execute("UPDATE model_connections SET model_name='gemini-3.1-flash-lite' WHERE id=?", (model,))
        self.store.retry_workflow_job(self.owner, self.company, job['id'])
        with patch('ai_neo.workers.transport.request_json') as call:
            film_sync_once(self.store)
            call.assert_not_called()
        self.assertIn('Model phòng đã đổi', self.media_op(job)['error_text'])
        with self.store.connect() as c:
            self.assertEqual(c.execute('SELECT COUNT(*) FROM studio_image_model_switches').fetchone()[0], 0)

    def test_stale_claim_cannot_change_model_or_send_report(self):
        job, model = self.gemini_job()
        with self.store.connect() as c:
            c.execute("UPDATE model_connections SET model_name='gemini-3.1-flash-lite' WHERE id=?", (model,))
        op = self.store.claim_film_operation()
        with self.assertRaisesRegex(ValueError, 'quyền xử lý'):
            self.store.scenery_model(dict(op, claim_token='expired'))
        with self.store.connect() as c:
            self.assertEqual(c.execute('SELECT COUNT(*) FROM studio_image_model_switches').fetchone()[0], 0)

    def test_timeout_blocks_paid_replay_but_unsent_dns_can_resume(self):
        job, model = self.gemini_job()
        with patch('ai_neo.workers.transport.request_json', side_effect=RequestNotSent('DNS unavailable')):
            film_sync_once(self.store)
        self.assertEqual(self.media_op(job)['status'], 'waiting_connection')
        self.store.retry_workflow_job(self.owner, self.company, job['id'])
        with patch('ai_neo.workers.transport.request_json', side_effect=TimeoutError('lost response')):
            film_sync_once(self.store)
        op = self.media_op(job)
        self.assertEqual(op['status'], 'uncertain')
        self.assertEqual(json.loads(op['progress_json'])['entries'][0]['state'], 'generating')
        with self.assertRaisesRegex(ValueError, 'đối soát'):
            self.store.retry_workflow_job(self.owner, self.company, job['id'])
        with self.assertRaisesRegex(ValueError, 'đối soát'):
            self.store.configure_gemini_image(self.owner, self.company, model, '.05')

    def test_known_remote_job_retry_only_reads_existing_receipt(self):
        self.initialize_project()
        job = self.ready_media('characters')
        film_sync_once(self.store)
        op = self.media_op(job)
        with self.store.connect() as c:
            c.execute("UPDATE studio_film_operations SET status='error' WHERE id=?", (op['id'],))
        self.store.retry_workflow_job(self.owner, self.company, job['id'])
        updated = self.media_op(job)
        self.assertEqual((updated['id'], updated['remote_job_id'], updated['reserved_usd']),
                         (op['id'], op['remote_job_id'], op['reserved_usd']))
        self.assertEqual(updated['status'], 'polling')
        film_sync_once(self.store)
        self.assertEqual(sum(name == 'film_generate_character_images' for name, _ in self.calls), 1)
        self.assertEqual(self.calls[-1][0], 'film_get_generation_job')
