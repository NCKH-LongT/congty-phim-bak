"""Provider formats, durable receipts and one-image retry budget/permission gates."""
import base64
import json
from pathlib import Path
import shutil
import unittest
from unittest.mock import patch

from ai_neo.workers.images import generate_png, GEMINI_IMAGE_MODEL
from ai_neo.workers.image_responses import ImageResponseError
from ai_neo.film_sync.worker import film_sync_once
from support.film_sync import FilmSyncCase, PNG


def reply(parts=None,reason='STOP'):
    return dict(responseId='provider-response-1',modelVersion=GEMINI_IMAGE_MODEL,
                candidates=[dict(finishReason=reason,content=dict(parts=parts if parts is not None else [dict(inlineData=dict(mimeType='image/png',data=PNG))]))],
                usageMetadata=dict(promptTokenCount=25,candidatesTokenCount=1120,totalTokenCount=1145))


class ImageFormatsTests(unittest.TestCase):
    model=dict(base_url='https://generativelanguage.googleapis.com/v1beta',model_name=GEMINI_IMAGE_MODEL,modality='image')

    @unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),'Docker test image includes FFmpeg')
    def test_real_jpeg_and_webp_converted_to_png_without_second_paid_call(self):
        for mime,kind in (('image/jpeg','jpeg'),('image/webp','webp')):
            fixture=Path(__file__).with_name('fixtures').joinpath('provider_'+kind+'.b64').read_text().strip()
            response=reply([dict(text='Ảnh đã tạo'),dict(inlineData=dict(mimeType=mime,data=fixture)),dict(thought=True,inlineData=dict(mimeType='image/png',data=PNG))])
            with self.subTest(mime=mime),patch('ai_neo.workers.transport.request_json',return_value=response) as api:
                image,usage=generate_png(self.model,'prompt','test-key')
                self.assertTrue(image.startswith(b'\x89PNG\r\n\x1a\n'))
                self.assertEqual(int.from_bytes(image[16:20],'big'),16)
                self.assertEqual(int.from_bytes(image[20:24],'big'),12)
                self.assertEqual(usage['total_tokens'],1145)
                api.assert_called_once()

    def test_snake_case_payload_and_multiple_final_images(self):
        response=reply([dict(inline_data=dict(mime_type='image/png',data=PNG))])
        with patch('ai_neo.workers.transport.request_json',return_value=response):
            self.assertEqual(generate_png(self.model,'prompt','key')[0],base64.b64decode(PNG))
        response=reply([dict(inlineData=dict(mimeType='image/png',data=PNG))]*2)
        with patch('ai_neo.workers.transport.request_json',return_value=response) as api,self.assertRaises(ImageResponseError) as raised:
            generate_png(self.model,'prompt','key')
        self.assertEqual(raised.exception.diagnostic['image_count'],2)
        api.assert_called_once()

    def test_diagnostics_for_filter_no_image_and_partial_output(self):
        for reason in ('NO_IMAGE','IMAGE_SAFETY','MAX_TOKENS'):
            with self.subTest(reason=reason),patch('ai_neo.workers.transport.request_json',return_value=reply([],reason)) as api:
                with self.assertRaises(ImageResponseError) as raised:
                    generate_png(self.model,'prompt','private-key')
                self.assertIn(reason,str(raised.exception))
                self.assertEqual(raised.exception.diagnostic['response_id'],'provider-response-1')
                self.assertEqual(raised.exception.usage['total_tokens'],1145)
                self.assertNotIn('private-key',str(raised.exception.diagnostic))
                api.assert_called_once()

    def test_invalid_mime_and_bytes_cannot_be_uploaded(self):
        for mime,data in (('image/svg+xml',base64.b64encode(b'<svg/>').decode()),('image/jpeg',PNG),('image/png','notbase64')):
            with self.subTest(mime=mime),patch('ai_neo.workers.transport.request_json',return_value=reply([dict(inlineData=dict(mimeType=mime,data=data))])):
                with self.assertRaises(ImageResponseError):
                    generate_png(self.model,'prompt','key')


class ImageReceiptTests(FilmSyncCase):
    def setUp(self):
        super().setUp()
        self.job=self.prepare_scenery()
        with self.store.connect() as c:
            c.execute("UPDATE model_connections SET base_url='https://generativelanguage.googleapis.com/v1beta',model_name=? WHERE model_name='image-model'",(GEMINI_IMAGE_MODEL,))

    def work(self):
        return self.store.scenery_work(self.owner,self.company,self.job['id'])

    def fail_old(self):
        with patch('ai_neo.workers.transport.request_json',side_effect=TimeoutError('old response unavailable')):
            film_sync_once(self.store)
        self.assertEqual(self.work()['status'],'uncertain')

    def retry_image(self,work=None,accept=True):
        w=work or self.work()
        self.store.retry_scenery_image(self.owner,self.company,self.job['id'],w['revision'],'B01',w['digest'],accept)

    def test_response_and_usage_saved_even_when_gemini_returns_no_image(self):
        with patch('ai_neo.workers.transport.request_json',return_value=reply([],reason='NO_IMAGE')) as api:
            film_sync_once(self.store)
            work=self.work();entry=work['progress']['entries'][0]
            self.assertEqual((work['status'],entry['state']),('waiting_review','response_error'))
            self.assertEqual(entry['diagnostic']['finish_reasons'],['NO_IMAGE'])
            self.assertTrue(entry['response_file'].endswith('.json'))
            self.store.retry_workflow_job(self.owner,self.company,self.job['id'])
            film_sync_once(self.store)
            api.assert_called_once()  # retry only decodes the same response
        with self.store.connect() as c:
            usage=c.execute("SELECT total_tokens,estimated_cost_usd FROM model_usage WHERE source='film_image'").fetchall()
        self.assertEqual([(r[0],r[1]) for r in usage],[(1145,.04)])

    def test_null_json_response_is_a_saved_failure_and_never_replayed(self):
        with patch('ai_neo.workers.transport.request_json',return_value=None) as api:
            film_sync_once(self.store)
            self.assertEqual(self.work()['status'],'waiting_review')
            self.store.retry_workflow_job(self.owner,self.company,self.job['id'])
            film_sync_once(self.store)
            api.assert_called_once()
        self.assertEqual(self.work()['status'],'waiting_review')

    def test_local_conversion_failure_resumes_saved_bytes_no_duplicate_usage(self):
        with patch('ai_neo.workers.transport.request_json',return_value=reply()) as api:
            with patch('ai_neo.workers.image_responses.normalize_png',side_effect=ValueError('convert unavailable')):
                film_sync_once(self.store)
            self.assertEqual(api.call_count,1)
            self.store.retry_workflow_job(self.owner,self.company,self.job['id'])
            film_sync_once(self.store)
            self.assertEqual(api.call_count,2)  # B01 saved, P01 new
        self.assertEqual(self.work()['status'],'succeeded')
        with self.store.connect() as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM model_usage WHERE source='film_image'").fetchone()[0],2)

    def test_worker_crash_after_saved_response_resumes_without_replaying(self):
        with patch('ai_neo.workers.transport.request_json',return_value=reply()) as api:
            with patch('ai_neo.workers.image_responses.normalize_png',side_effect=KeyboardInterrupt),self.assertRaises(KeyboardInterrupt):
                film_sync_once(self.store)
            with self.store.connect() as c:
                c.execute('UPDATE studio_film_operations SET next_at=0 WHERE job_id=?',(self.job['id'],))
            film_sync_once(self.store)
            self.assertEqual(api.call_count,2)
        self.assertEqual(self.work()['status'],'succeeded')

    def test_explicit_retry_retains_old_reserve_and_only_retries_failed_image(self):
        self.fail_old(); old=self.work()
        self.assertAlmostEqual(old['reserved_usd'],.08)
        with self.assertRaises(ValueError):
            self.retry_image(accept=False)
        self.retry_image(old)
        new=self.work()
        self.assertAlmostEqual(new['reserved_usd'],.12)
        self.assertIsNone(self.media_op(self.job)['actual_usd'])
        self.assertEqual(len(new['progress']['entries'][0]['history']),1)
        self.assertEqual(new['progress']['entries'][1]['state'],'pending')
        with self.assertRaises(ValueError):
            self.retry_image(old)
        with patch('ai_neo.workers.transport.request_json',return_value=reply()) as api:
            film_sync_once(self.store)
            self.assertEqual(api.call_count,2)
        self.assertEqual(self.work()['status'],'succeeded')
        self.assertAlmostEqual(self.work()['reserved_usd'],.12)

    def test_budget_and_user_attempt_limit_cannot_be_bypassed(self):
        self.fail_old()
        with self.store.connect() as c:
            c.execute("UPDATE studio_plans SET budgets=json_set(budgets,'$.image',.08) WHERE id=?",(self.plan,))
        with self.assertRaisesRegex(ValueError,'Ngân sách'):
            self.retry_image()
        self.assertAlmostEqual(self.work()['reserved_usd'],.08)
        with self.store.connect() as c:
            c.execute("UPDATE studio_plans SET budgets=json_set(budgets,'$.image',1),max_attempts=1 WHERE id=?",(self.plan,))
            c.execute("UPDATE users SET role='user' WHERE id=?",(self.owner,))
        with self.assertRaisesRegex(ValueError,'hết lượt'):
            self.retry_image()
        with self.store.connect() as c:
            c.execute("UPDATE users SET role='admin' WHERE id=?",(self.owner,))
        self.retry_image()
        self.assertEqual(self.work()['status'],'queued')

    def test_content_block_is_not_retried_with_same_prompt(self):
        with patch('ai_neo.workers.transport.request_json',return_value=reply([],reason='IMAGE_SAFETY')) as api:
            film_sync_once(self.store)
            with self.assertRaisesRegex(ValueError,'chặn nội dung'):
                self.retry_image()
            api.assert_called_once()

    def test_saved_receipt_cannot_be_replaced_or_read_from_other_job(self):
        with patch('ai_neo.workers.transport.request_json',return_value=reply([],reason='NO_IMAGE')):
            film_sync_once(self.store)
        work=self.work();entry=work['progress']['entries'][0]
        path=self.store.artifact(self.owner,self.company,entry['response_file'])
        path.write_text('{}')
        self.store.retry_workflow_job(self.owner,self.company,self.job['id'])
        with patch('ai_neo.workers.transport.request_json') as api:
            film_sync_once(self.store)
            api.assert_not_called()
        self.assertIn('đã thay đổi',self.work()['error'])
