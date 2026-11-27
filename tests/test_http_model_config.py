from unittest.mock import patch

from ai_neo.workers.models import model_token
from support.http import CompanyCase


class ModelConfigHTTPTests(CompanyCase):
    def test_correct_legacy_gemini_image_model_keeps_key_and_requires_owner_csrf(self):
        from ai_neo.workers.images import GEMINI_IMAGE_MODEL
        store, owner, company, root, model, second = self.fixture()
        with store.connect() as db:
            db.execute("UPDATE model_connections SET modality='image',model_name='gemini-3.1-flash-lite' WHERE id=?", (model,))
        endpoint = root + '/models/' + model + '/gemini-image'
        _, html, _ = self.owner.request(root + '/settings')
        self.assertIn('Dùng Gemini tạo ảnh', html)
        self.assertNotIn('old-private-key-fixture', html)
        self.assertEqual(self.owner.request(endpoint, dict(image_price='.05'))[0], 403)
        stranger = self.visitor('other-image@model.test')
        self.assertEqual(stranger.post(endpoint, image_price='.05')[0], 404)
        for price in ('0', '-1', 'nan', 'inf'):
            self.assertEqual(self.owner.post(endpoint, image_price=price)[0], 400)
        status, html, _ = self.owner.post(endpoint, image_price='.05')
        self.assertEqual(status, 200)
        self.assertNotIn('old-private-key-fixture', html)
        models = {r['id']: r for r in store.models(owner, company)}
        self.assertEqual(models[model]['api_key'], 'old-private-key-fixture')
        self.assertEqual(models[model]['model_name'], GEMINI_IMAGE_MODEL)
        self.assertEqual(models[model]['image_unit_cost'], .05)
        self.assertEqual(models[second]['model_name'], 'tiny')

    def fixture(self):
        _, _, root = self.owner.create_company('Config models', 'liem_movie_v1')
        store = self.server.store
        company = root.rsplit('/', 1)[-1]
        with store.connect() as db:
            owner = db.execute("SELECT id FROM users WHERE email='owner@example.com'").fetchone()[0]
        model = store.add_model(owner, company, 'Gemini test', 'https://generativelanguage.googleapis.com/v1beta/openai',
                                'gemini-3.8-flash', 'text', 'OLD_API_KEY', api_key='old-private-key-fixture')
        second = store.add_model(owner, company, 'Other key', 'http://ollama:11434/v1', 'tiny', 'text', '', api_key='second-private-key-fixture')
        return store, owner, company, root, model, second

    def test_rotate_one_key_without_exposing_it_and_apply_to_next_work(self):
        store, owner, company, root, model, second = self.fixture()
        endpoint = root + '/models/' + model + '/credentials'
        _, page, _ = self.owner.request(root + '/settings')
        self.assertIn('Cập nhật API key', page)
        self.assertNotIn('old-private-key-fixture', page)
        self.assertNotIn('second-private-key-fixture', page)
        fields = dict(action='replace', api_key='new-private-key-fixture')
        self.assertEqual(self.owner.request(endpoint, fields)[0], 403)
        outsider = self.visitor('outsider@model.test')
        self.assertEqual(outsider.post(endpoint, **fields)[0], 404)
        status, page, _ = self.owner.post(endpoint, **fields)
        self.assertEqual(status, 200)
        self.assertNotIn(fields['api_key'], page)
        models = {row['id']: row for row in store.models(owner, company)}
        self.assertEqual(models[model]['api_key'], fields['api_key'])
        self.assertEqual(models[model]['secret_env'], '')
        self.assertEqual(models[second]['api_key'], 'second-private-key-fixture')
        store.create_studio_plan(owner, company, 'Test', 'Test key snapshots')
        for department, _ in store.company(owner, company)[1]:
            store.set_department_model(owner, company, department['id'], model)
        job = store.claim_workflow_job()
        self.assertEqual(model_token(job), fields['api_key'])
        for invalid in ('', 'x' * 513, 'key\nInjected: bad', 'key\x00bad'):
            status, html, _ = self.owner.post(endpoint, action='replace', api_key=invalid)
            self.assertEqual(status, 400)
            self.assertNotIn(fields['api_key'], html)
        self.assertEqual(store.models(owner, company)[0]['api_key'], fields['api_key'])
        self.assertEqual(self.owner.post(endpoint, action='environment', secret_env='NEW_API_KEY')[0], 404)
        self.assertEqual(store.models(owner, company)[0]['api_key'], fields['api_key'])
        # Only an admin owner may opt into server environment credentials.
        with store.connect() as db:
            db.execute("UPDATE users SET role='admin' WHERE id=?", (owner,))
        self.assertEqual(self.owner.post(endpoint, action='environment', secret_env='NEW_API_KEY')[0], 200)
        connection = dict(store.models(owner, company)[0])
        self.assertEqual(connection['api_key'], '')
        with patch.dict('os.environ', {'NEW_API_KEY': 'env-key-fixture'}):
            self.assertEqual(model_token(connection), 'env-key-fixture')
        self.assertEqual(self.owner.post(endpoint, action='clear')[0], 200)
        self.assertEqual(store.models(owner, company)[0]['secret_env'], '')

    def test_token_config_validation_ownership_and_secret_preservation(self):
        store, owner, company, root, model, second = self.fixture()
        endpoint = root + '/models/' + model + '/output-limits'
        fields = dict(output_tokens='8192', auto_tokens='32768')
        self.assertEqual(self.owner.request(endpoint, fields)[0], 403)
        visitor = self.visitor('outsider-limits@model.test')
        self.assertEqual(visitor.post(endpoint, **fields)[0], 404)
        self.assertEqual(self.owner.post(endpoint, **fields)[0], 200)
        result = store.models(owner, company)[0]
        self.assertEqual((result['output_token_limit'], result['auto_output_token_limit']), (8192, 32768))
        self.assertEqual(result['api_key'], 'old-private-key-fixture')
        for normal, ceiling in (('nan', '8192'), ('1023', '4096'), ('4096', '2048'), ('4096', '999999999'), ('4096.0', '8192')):
            self.assertEqual(self.owner.post(endpoint, output_tokens=normal, auto_tokens=ceiling)[0], 400)
        self.assertEqual(store.models(owner, company)[1]['output_token_limit'], 4096)
