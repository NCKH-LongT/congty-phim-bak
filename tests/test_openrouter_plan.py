from unittest.mock import patch

from ai_neo.model_pricing import ROUTER_ENDPOINT, text_cost
from ai_neo.store import Store
from ai_neo.store.openrouter_plan import DAILY_MODEL, DIRECTOR_MODEL, TEXT_DEPARTMENTS, DEPARTMENT_MODELS, PLAN_MODELS
from support.http import CompanyCase


class OpenRouterPlanTests(CompanyCase):
    def setUp(self):
        super().setUp()
        _, _, self.root = self.owner.create_company('OpenRouter Studio', 'liem_movie_v1')
        self.company = self.root.rsplit('/', 1)[-1]
        self.store = self.server.store
        with self.store.connect() as c:
            self.owner_id = c.execute('SELECT owner_id FROM companies WHERE id=?', (self.company,)).fetchone()[0]
        self.owner.request(self.root + '/settings')

    def apply(self, **fields):
        return self.owner.post(self.root + '/models/openrouter-plan',
                               **dict(api_key='private-router-test-key', director=DIRECTOR_MODEL) | fields)

    def test_company_plan_preserves_images_limits_and_uses_own_key(self):
        image = self.store.add_model(self.owner_id, self.company, 'Ảnh riêng',
                                    'https://image.example.test', 'image', 'image', '', api_key='private-image-key')
        with self.store.connect() as c:
            c.execute("UPDATE departments SET model_id=? WHERE company_id=? AND name='Mỹ thuật'", (image, self.company))
        self.store.department_skills(self.owner_id, self.company)
        self.store.configure_skill_director(self.owner_id, self.company, '', '', False, False, .17)
        with patch('ai_neo.workers.transport.request_json') as api:
            status, html, _ = self.apply()
            api.assert_not_called()
        self.assertEqual(status, 200, html)
        self.assertIn('Phân bổ OpenRouter cho 6 phòng ban', html)
        self.assertNotIn('private-router-test-key', html)
        self.assertNotIn('private-image-key', html)
        models = self.store.models(self.owner_id, self.company)
        router = {m['model_name']: m for m in models if m['base_url'] == ROUTER_ENDPOINT}
        self.assertEqual(len(router), len(PLAN_MODELS))
        self.assertTrue(all(m['api_key'] == 'private-router-test-key' and m['secret_env'] == '' for m in router.values()))
        with self.store.connect() as c:
            assigned = dict(c.execute('SELECT name,model_id FROM departments WHERE company_id=?', (self.company,)))
            settings = dict(c.execute('SELECT * FROM skill_director_settings WHERE company_id=?', (self.company,)).fetchone())
            self.assertEqual(c.execute('PRAGMA foreign_key_check').fetchall(), [])
            mail = c.execute("SELECT body FROM office_mail WHERE company_id=? ORDER BY rowid DESC", (self.company,)).fetchone()[0]
        for department in TEXT_DEPARTMENTS:
            self.assertEqual(assigned[department], router[DEPARTMENT_MODELS[department]]['id'])
        self.assertEqual(assigned['Mỹ thuật'], image)
        self.assertEqual(settings['model_id'], router[DIRECTOR_MODEL]['id'])
        self.assertEqual((settings['daily_budget_usd'], settings['auto_improve'], settings['auto_apply']), (.17, 0, 0))
        self.assertNotIn('private-router-test-key', mail)
        # Reapply rotates only this company's package keys; manual prices remain intact.
        self.store.update_model_pricing(self.owner_id, self.company, router[DAILY_MODEL]['id'], .07, .29, True)
        self.assertEqual(self.apply(api_key='replacement-key', director='keep')[0], 200)
        again = self.store.models(self.owner_id, self.company)
        self.assertEqual({m['id'] for m in models}, {m['id'] for m in again})
        daily = next(m for m in again if m['id'] == router[DAILY_MODEL]['id'])
        self.assertEqual((daily['api_key'], daily['input_cost_per_million'], daily['output_cost_per_million']), ('replacement-key', .07, .29))
        self.assertEqual(daily['pricing_source'], 'manual')

    def test_ownership_csrf_and_validation_before_changes(self):
        outsider = self.visitor('other-router@example.test')
        self.assertEqual(outsider.post(self.root + '/models/openrouter-plan', api_key='other-key')[0], 404)
        self.assertEqual(self.apply(csrf='invalid')[0], 403)
        for fields in ({'api_key': 'bad\nkey'}, {'director': 'arbitrary/model'}):
            self.assertEqual(self.apply(**fields)[0], 400)
        self.assertEqual(len(self.store.models(self.owner_id, self.company)), 0)

    def test_failure_rolls_back_key_changes_and_all_assignments(self):
        original = self.store._set_department_model
        calls = []

        def fail_after_one(*args):
            calls.append(args[2])
            if len(calls) == 2:
                raise ValueError('Simulated failure')
            return original(*args)

        with patch.object(self.store, '_set_department_model', side_effect=fail_after_one):
            self.assertEqual(self.apply()[0], 400)
        self.assertEqual(len(self.store.models(self.owner_id, self.company)), 0)
        with self.store.connect() as c:
            self.assertFalse(c.execute('SELECT 1 FROM departments WHERE company_id=? AND model_id IS NOT NULL', (self.company,)).fetchone())

    def test_price_snapshots_survive_key_or_price_changes(self):
        self.assertEqual(self.apply()[0], 200)
        model = next(m for m in self.store.models(self.owner_id, self.company) if m['model_name'] == DAILY_MODEL)
        job = dict(model) | dict(company_id=self.company, model_id=model['id'], agent_id=None)
        self.store.update_model_pricing(self.owner_id, self.company, model['id'], 9, 10, True)
        self.store.record_usage(job, dict(prompt_tokens=40000, completion_tokens=1000))
        with self.store.connect() as c:
            receipt = c.execute('SELECT * FROM model_usage WHERE company_id=?', (self.company,)).fetchone()
        self.assertAlmostEqual(receipt['estimated_cost_usd'], .0044)
        self.assertEqual((receipt['input_cost_per_million'], receipt['output_cost_per_million']), (.10, .40))
        self.assertAlmostEqual(text_cost(job, 80000, 4096), .0096384)
        Store(self.store.path)  # Reference refresh must preserve the manual rate.
        after = next(m for m in self.store.models(self.owner_id, self.company) if m['id'] == model['id'])
        self.assertEqual(after['input_cost_per_million'], 9)

    def test_another_company_keeps_its_credentials_and_assignments(self):
        other = self.store.create_company(self.owner_id, 'Second studio', 'liem_movie_v1')
        other_model = self.store.add_model(self.owner_id, other, 'Private Qwen', ROUTER_ENDPOINT,
                                           DAILY_MODEL, 'text', '', api_key='second-company-key')
        with self.store.connect() as c:
            c.execute('UPDATE departments SET model_id=? WHERE company_id=?', (other_model, other))
        self.assertEqual(self.apply()[0], 200)
        second = self.store.models(self.owner_id, other)[0]
        self.assertEqual(second['api_key'], 'second-company-key')
        with self.store.connect() as c:
            self.assertEqual({r[0] for r in c.execute('SELECT model_id FROM departments WHERE company_id=?', (other,))}, {other_model})
