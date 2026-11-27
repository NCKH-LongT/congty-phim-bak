import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from ai_neo.model_connection import connection_info
from ai_neo.studio_pipeline.contracts import handoff_response_format
from ai_neo.workers.models import model_token
from ai_neo.workers.jobs import workflow_once
from ai_neo.workers.transport import RequestRejected, request_json
from support.http import CompanyCase
from legacy_fixture import legacy_film_fixture


class ModelConnectionTests(unittest.TestCase):
    def test_http_rejection_has_actionable_message_without_token(self):
        with patch('ai_neo.workers.transport.build_opener') as opener:
            opener.return_value.open.side_effect = HTTPError('https://openrouter.ai/api/v1',401,'Unauthorized',{},None)
            with self.assertRaises(RequestRejected) as caught:
                request_json('https://openrouter.ai/api/v1/chat/completions',{},'private-test-token')
        self.assertIn('API key không hợp lệ',str(caught.exception))
        self.assertNotIn('private-test-token',str(caught.exception))

    def test_openrouter_and_direct_model_ids_and_keys(self):
        router = dict(base_url='https://openrouter.ai/api/v1', model_name='anthropic/claude-haiku-5.5',api_key='key')
        self.assertEqual(connection_info(router)['provider'], 'OpenRouter')
        self.assertEqual(model_token(router),'key')
        direct = dict(router, base_url='https://api.anthropic.com/v1')
        self.assertTrue(connection_info(direct)['model_mismatch'])
        with self.assertRaisesRegex(RuntimeError, 'không phù hợp endpoint'): model_token(direct)
        with self.assertRaisesRegex(RuntimeError, 'Thiếu API key OpenRouter'):
            model_token(dict(router,api_key=''))
        self.assertEqual(handoff_response_format('https://api.anthropic.com/v1')['type'],'json_schema')
        self.assertEqual(handoff_response_format(router['base_url'])['type'],'json_object')


class ModelWarningHTTPTests(CompanyCase):
    def setUp(self):
        legacy_film_fixture(self)
        super().setUp()

    def test_explicit_provider_rejection_allows_switch_without_uncertain_hold(self):
        _, _, root = self.owner.create_company('Model rejected', 'liem_movie_v1')
        cid = root.rsplit('/',1)[1]
        store = self.server.store
        owner = store.check_credentials('owner@example.com', 'a long test password')
        model = store.add_model(owner,cid,'Qwen','https://openrouter.ai/api/v1',
                                'qwen/qwen3-30b-a3b-instruct-2507','text','',api_key='bad-key',use_reference_price=True)
        alternate = store.add_model(owner,cid,'Local','http://ollama:11434/v1','qwen3:1.7b','text','')
        departments = store.company(owner,cid)[1]
        for department, _ in departments:
            store.set_department_model(owner,cid,department['id'],model)
        plan = store.create_studio_plan(owner,cid,'Film','Nội dung')
        with patch('ai_neo.workers.transport.request_json',side_effect=RequestRejected(401,'openrouter.ai')):
            self.assertTrue(workflow_once(store))
        with store.connect() as db:
            job = db.execute("SELECT id,status,error_text FROM workflow_jobs WHERE plan_id=? AND node_key='brief'",(plan,)).fetchone()
            request = db.execute('SELECT status,actual_usd FROM studio_requests WHERE job_id=?',(job['id'],)).fetchone()
            self.assertEqual(job['status'],'waiting_model')
            self.assertIn('API key không hợp lệ',job['error_text'])
            self.assertEqual(tuple(request),('rejected',0))
        department_id = next(d['id'] for d,_ in departments if d['name']=='Sản xuất và Trao đổi')
        store.set_department_model(owner,cid,department_id,alternate)
        with store.connect() as db:
            self.assertEqual(db.execute('SELECT status FROM workflow_jobs WHERE id=?',(job['id'],)).fetchone()[0],'queued')

    def test_missing_key_is_visible_and_worker_does_not_reserve_a_request(self):
        _, _, root = self.owner.create_company('Model warning', 'liem_movie_v1')
        cid = root.rsplit('/',1)[1]
        store = self.server.store
        owner = store.check_credentials('owner@example.com', 'a long test password')
        model = store.add_model(owner,cid,'Qwen OpenRouter','https://openrouter.ai/api/v1',
                                'qwen/qwen3-30b-a3b-instruct-2507','text','')
        plan = store.create_studio_plan(owner,cid,'Film','Nội dung')
        with store.connect() as db:
            db.execute('UPDATE departments SET model_id=? WHERE company_id=?',(model,cid))
        status, html, _ = self.owner.request(root+'/settings')
        self.assertEqual(status,200)
        self.assertIn('Thiếu API key',html)
        self.assertIn('OpenRouter',html)
        with patch('ai_neo.workers.transport.request_json') as api:
            self.assertIsNone(store.claim_workflow_job())
            api.assert_not_called()
        with store.connect() as db:
            job = db.execute("SELECT id,status,error_text FROM workflow_jobs WHERE plan_id=? AND node_key='brief'",(plan,)).fetchone()
            self.assertEqual(job['status'],'waiting_model')
            self.assertIn('Thiếu API key OpenRouter',job['error_text'])
            self.assertEqual(db.execute('SELECT COUNT(*) FROM studio_requests WHERE job_id=?',(job['id'],)).fetchone()[0],0)
