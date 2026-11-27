from ai_neo.store import Store, NotFound
from ai_neo.model_pricing import GOOGLE_ENDPOINT, GOOGLE_SOURCE
from ai_neo.usage_billing import local_endpoint
from support.studio import StudioPipelineCase


class UsageBillingTests(StudioPipelineCase):
    def context(self, model_id):
        with self.store.connect() as db:
            model = dict(db.execute('SELECT * FROM model_connections WHERE id=?', (model_id,)).fetchone())
            agent = db.execute('SELECT a.id,r.department_id FROM agents a JOIN roles r ON r.id=a.role_id WHERE a.id=?',
                               (self.jobs()['brief']['agent_id'],)).fetchone()
        return model | dict(model_id=model_id, company_id=self.company, agent_id=agent['id'], department_id=agent['department_id'])

    def summary(self):
        return self.store.model_usage_summary(self.owner, self.company)

    def test_local_paid_free_unknown_and_missing_usage_have_separate_totals(self):
        paid = self.store.add_model(self.owner, self.company, 'Cheap', GOOGLE_ENDPOINT, 'gemini-2.5-flash-lite', 'text', '')
        free = self.store.add_model(self.owner, self.company, 'Free', 'https://openrouter.ai/api/v1', 'openrouter/free', 'text', '')
        unknown = self.store.add_model(self.owner, self.company, 'Unknown', 'https://api.test/v1', 'unknown', 'text', '')
        self.store.record_usage(self.context(self.model), dict(prompt_tokens=1000, completion_tokens=200), 'npc')
        self.store.record_usage(self.context(paid), dict(prompt_tokens=100, completion_tokens=30, total_tokens=180))
        self.store.record_usage(self.context(paid), {})
        self.store.record_usage(self.context(free), dict(prompt_tokens=20, completion_tokens=10, _model='routed/free-model'), 'chat')
        self.store.record_usage(self.context(unknown), dict(prompt_tokens=7, completion_tokens=3))
        result = self.summary()
        groups = result['billing']
        self.assertEqual(groups['local']['total']['tokens'], 1200)
        self.assertEqual(groups['paid']['total']['input_tokens'], 100)
        self.assertEqual(groups['paid']['total']['output_tokens'], 80)  # includes thinking
        self.assertEqual(groups['paid']['total']['unknown_calls'], 1)
        self.assertAlmostEqual(groups['paid']['total']['cost'], .000042)
        self.assertEqual(groups['free']['models'][0]['model_label'], 'routed/free-model')
        self.assertEqual(groups['unknown']['total']['tokens'], 10)
        for metric in ('calls', 'input_tokens', 'output_tokens', 'tokens', 'unknown_calls', 'cost'):
            self.assertAlmostEqual(sum(group['total'][metric] for group in groups.values()), result['total'][metric])
        for group in groups.values():
            for key in ('models', 'agents', 'departments'):
                self.assertEqual(sum(row['tokens'] for row in group[key]), group['total']['tokens'])

    def test_request_snapshot_survives_price_edit_rename_and_model_deletion(self):
        model = self.store.add_model(self.owner, self.company, 'Cheap', GOOGLE_ENDPOINT, 'gemini-3.1-flash-lite', 'text', '')
        snapshot = self.context(model)
        self.store.update_model_pricing(self.owner, self.company, model, 0, 0, True)
        self.store.record_usage(snapshot, dict(prompt_tokens=100, completion_tokens=100, _model='gemini-3.1-flash-lite-real'))
        self.store.record_usage(self.context(model), dict(prompt_tokens=10, completion_tokens=10))
        before = self.summary()
        with self.store.connect() as db:
            db.execute('DELETE FROM model_connections WHERE id=?', (model,))
        self.store = Store(self.store.path)
        after = self.summary()
        self.assertEqual(before, after)
        self.assertAlmostEqual(after['billing']['paid']['total']['cost'], .000175)
        self.assertEqual(after['billing']['free']['total']['tokens'], 20)
        self.assertEqual(after['billing']['paid']['models'][0]['model_label'], 'gemini-3.1-flash-lite-real')

    def test_zero_unconfirmed_is_unknown_and_paid_call_with_zero_tokens_stays_paid(self):
        model = self.store.add_model(self.owner, self.company, 'Unknown', 'https://api.test/v1', 'unknown', 'text', '')
        self.store.record_usage(self.context(model), dict(prompt_tokens=0, completion_tokens=0))
        self.store.update_model_pricing(self.owner, self.company, model, 1, 2, True)
        self.store.record_usage(self.context(model), {})
        result = self.summary()['billing']
        self.assertEqual(result['unknown']['total']['calls'], 1)
        self.assertEqual(result['paid']['total']['calls'], 1)
        self.assertEqual(result['free']['total']['calls'], 0)

    def test_legacy_rows_are_not_repriced_or_assumed_free(self):
        agent = self.context(self.model)
        with self.store.connect() as db:
            for name, source, provider, cost, model_id, base in (
                ('old-local', 'npc', '', 0, None, ''),
                ('old-local-url', 'workflow', '', 0, None, 'http://[::1]:11434/v1'),
                ('old-paid', 'workflow', '', .02, self.model, ''),
                ('old-unknown', 'workflow', '', 0, self.model, ''),
            ):
                db.execute('''INSERT INTO model_usage(id,company_id,agent_id,department_id,model_id,source,
                    prompt_tokens,completion_tokens,total_tokens,provider,estimated_cost_usd,base_url)
                    VALUES (?,?,?,?,?,?,10,5,15,?,?,?)''',
                    (name, self.company, agent['agent_id'], agent['department_id'], model_id, source, provider, cost, base))
        before = self.summary()
        self.store.update_model_pricing(self.owner, self.company, self.model, 999, 999, True)
        self.store = Store(self.store.path)
        self.assertEqual(self.summary(), before)
        self.assertEqual(before['billing']['local']['total']['tokens'], 30)
        self.assertEqual(before['billing']['paid']['total']['cost'], .02)
        self.assertEqual(before['billing']['unknown']['total']['calls'], 1)
        self.assertEqual(before['billing']['free']['total']['calls'], 0)
        self.assertEqual(before['total']['legacy_calls'], 4)

    def test_owner_isolation_and_local_host_detection(self):
        self.assertTrue(local_endpoint('http://[::1]:11434/v1'))
        self.assertTrue(local_endpoint('http://127.0.0.2:11434/v1'))
        self.assertFalse(local_endpoint('https://localhost.example/v1'))
        other = self.store.register('usage-outsider@test.example', 'a long test password')
        with self.assertRaises(NotFound):
            self.store.model_usage_summary(other, self.company)
        self.assertTrue(all(group['total']['calls'] == 0 for group in self.summary()['billing'].values()))

    def test_reference_prices_backfill_manual_values_preserved_and_date_only_does_not_queue(self):
        model = self.store.add_model(self.owner, self.company, 'Lite', GOOGLE_ENDPOINT, 'gemini-3.1-flash-lite',
                                    'text', '', 99, 99, api_key='test-key', use_reference_price=True)
        auto = self.context(model)
        self.assertEqual((auto['input_cost_per_million'], auto['output_cost_per_million']), (.25, 1.5))
        self.assertEqual(auto['pricing_source'], GOOGLE_SOURCE)
        self.assign_brief_model(model)
        with self.store.connect() as db:
            db.execute("UPDATE model_connections SET pricing_checked_at='2026-11-16' WHERE id=?", (model,))
            db.execute("UPDATE workflow_jobs SET status='blocked_budget',budget_block_reason='budget_limit' WHERE id=?", (self.jobs()['brief']['id'],))
        self.store = Store(self.store.path)
        self.assertEqual(self.jobs()['brief']['status'], 'blocked_budget')
        with self.store.connect() as db:
            db.execute("UPDATE model_connections SET input_cost_per_million=0,output_cost_per_million=0,pricing_confirmed=0,pricing_source='' WHERE id=?", (model,))
        self.store = Store(self.store.path)
        self.assertEqual(self.context(model)['output_cost_per_million'], 1.5)
        self.assertEqual(self.jobs()['brief']['status'], 'queued')
        self.store.update_model_pricing(self.owner, self.company, model, 0, 0, True)
        self.store = Store(self.store.path)
        self.assertEqual(self.context(model)['output_cost_per_million'], 0)

    def test_cheaper_gemini_runs_with_prefilled_budget_rates(self):
        for name in ('gemini-2.5-flash-lite', 'gemini-3.1-flash-lite'):
            model = self.store.add_model(self.owner, self.company, name, GOOGLE_ENDPOINT, name, 'text', '', api_key='test-key')
            self.assign_brief_model(model)
            job_id = self.jobs()['brief']['id']
            with self.store.connect() as db:
                db.execute("UPDATE workflow_jobs SET status='queued',input_revision=input_revision+1 WHERE id=?", (job_id,))
            self.assertTrue(self.run_step())
            self.assertEqual(self.jobs()['brief']['status'], 'review')
        self.assertEqual(self.summary()['billing']['paid']['total']['calls'], 2)
