from ai_neo.model_pricing import GOOGLE_ENDPOINT, GOOGLE_SOURCE, QWEN_SOURCE
from ai_neo.store import Store
from support.http import CompanyCase


class UsageHTTPTests(CompanyCase):
    def test_qwen_preset_saves_paid_connection_and_preserves_manual_price(self):
        _, _, root = self.owner.create_company('Qwen skills', 'liem_movie_v1')
        company = root.rsplit('/', 1)[-1]
        store = self.server.store
        with store.connect() as db:
            owner = db.execute('SELECT owner_id FROM companies WHERE id=?', (company,)).fetchone()[0]
            original_assignments = db.execute('SELECT id,model_id FROM departments WHERE company_id=? ORDER BY id', (company,)).fetchall()
        status, html, _ = self.owner.request(root + '/settings')
        self.assertEqual(status, 200)

        preset=next(i for i in store.model_catalog() if i['model_name']=='qwen/qwen3-30b-a3b-instruct-2507')
        endpoint=root+'/models/catalog/'+preset['id']
        self.assertIn(endpoint,html)
        self.assertIn('Gợi ý model theo phòng ban',html)
        self.assertIn('Qwen3 30B A3B chỉ nhận văn bản',html)
        fields=dict(api_key='qwen-private-test-key',enabled='1')
        status,html,_=self.owner.post(endpoint,**fields)
        self.assertEqual(status, 200)
        self.assertNotIn(fields['api_key'], html)
        model = store.models(owner, company)[0]
        self.assertEqual(model['pricing_source'], QWEN_SOURCE)
        self.assertEqual((model['input_cost_per_million'], model['output_cost_per_million']), (.10, .30))
        self.assertEqual(model['pricing_confirmed'], 1)
        self.assertEqual(model['api_key'], fields['api_key'])
        with store.connect() as db:
            self.assertEqual(db.execute('SELECT id,model_id FROM departments WHERE company_id=? ORDER BY id', (company,)).fetchall(), original_assignments)
        store.record_usage(dict(company_id=company, agent_id=None, department_id=None,
                                model_id=model['id'], base_url=model['base_url']),
                           dict(prompt_tokens=1000, completion_tokens=300))
        status, html, _ = self.owner.request(root + '/insights')
        self.assertEqual(status, 200)
        self.assertIn('$0.000190', html)
        self.assertEqual(self.owner.post(root + '/models/' + model['id'] + '/pricing',
                                        input_cost='.09', output_cost='.3', confirmed='1')[0], 200)
        reopened = Store(store.path)
        result = reopened.models(owner, company)[0]
        self.assertEqual(result['pricing_source'], 'manual')
        self.assertEqual(result['input_cost_per_million'], .09)

    def test_catalog_prices_save_and_reports_separate_usage_sources(self):
        _, _, root = self.owner.create_company('Pricing UI', 'liem_movie_v1')
        company = root.rsplit('/', 1)[-1]
        store = self.server.store
        with store.connect() as db:
            owner = db.execute('SELECT owner_id FROM companies WHERE id=?', (company,)).fetchone()[0]
        status, html, _ = self.owner.request(root + '/settings')
        self.assertEqual(status, 200)
        self.assertIn('<code>gemini-2.5-flash-lite</code>', html)
        self.assertIn('$0.1 / $0.4 mỗi 1M token vào/ra', html)
        self.assertIn('07/05/2027', html)
        self.assertNotIn('data-model-name="gemini-2.0-flash-lite"', html)
        gemini=next(i for i in store.model_catalog() if i['model_name']=='gemini-2.5-flash-lite')
        self.assertEqual(self.owner.post(root + '/models/catalog/' + gemini['id'],
            api_key='company-gemini-test-key', enabled='1')[0], 200)
        model = store.models(owner, company)[0]
        self.assertEqual(model['pricing_source'], GOOGLE_SOURCE)
        self.assertEqual(model['output_cost_per_million'], .4)
        base = dict(company_id=company, agent_id=None, department_id=None)
        store.record_usage(base | dict(model_id=model['id'], base_url=GOOGLE_ENDPOINT), dict(prompt_tokens=1000, completion_tokens=300))
        store.record_usage(base | dict(model_id=None, base_url='http://ollama:11434', model_name='qwen-local'),
                           dict(prompt_tokens=9000, completion_tokens=1000), 'npc')
        store.record_usage(base | dict(model_id=None, base_url='https://api.test', model_name='<script>bad</script>'),
                           dict(prompt_tokens=7, completion_tokens=3))
        status, html, _ = self.owner.request(root + '/insights')
        self.assertEqual(status, 200)
        self.assertIn('id="usage-local"', html)
        self.assertIn('id="usage-paid"', html)
        self.assertIn('id="usage-unknown"', html)
        self.assertIn('$0.000220', html)
        self.assertIn('9,000', html)
        self.assertIn('&lt;script&gt;bad&lt;/script&gt;', html)
        stranger = self.visitor('pricing-outsider@test.example')
        self.assertEqual(stranger.request(root + '/insights')[0], 404)
        self.assertEqual(stranger.post(root + '/models', name='Unauthorized', base_url=GOOGLE_ENDPOINT,
            model_name='gemini-3.1-flash-lite', modality='text')[0], 404)

    def test_explicit_custom_price_is_not_overwritten_by_reference_price(self):
        _, _, root = self.owner.create_company('Custom prices', 'liem_movie_v1')
        item=next(i for i in self.server.store.model_catalog() if i['model_name']=='gemini-3.1-flash-lite')
        self.assertEqual(self.owner.post(root + '/models/catalog/' + item['id'],
            api_key='company-gemini-test-key', enabled='1')[0], 200)
        with self.server.store.connect() as db:
            model = db.execute('SELECT * FROM model_connections WHERE company_id=?', (root.rsplit('/', 1)[-1],)).fetchone()
        self.assertEqual(self.owner.post(root + '/models/' + model['id'] + '/pricing',
            input_cost='0.05', output_cost='0.2', confirmed='1')[0], 200)
        with self.server.store.connect() as db:
            model = db.execute('SELECT * FROM model_connections WHERE id=?', (model['id'],)).fetchone()
        self.assertEqual((model['input_cost_per_million'], model['output_cost_per_million']), (.05, .2))
