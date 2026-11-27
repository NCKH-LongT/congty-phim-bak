import json
from unittest.mock import patch
from ai_neo.store import Store
from ai_neo.store import NotFound
from ai_neo.workers.jobs import workflow_once
from support.studio import StudioPipelineCase


class StudioBudgetsTests(StudioPipelineCase):
    def test_openrouter_plan_reserves_context_tier_before_call_and_records_usage(self):
        self.store.apply_openrouter_plan(self.owner, self.company, 'own-openrouter-key')
        # Explicitly select Qwen to exercise its context tiers independently of the recommended room mapping.
        qwen=next(m for m in self.store.models(self.owner,self.company) if m['model_name']=='qwen/qwen3.7-flash')
        dept=next(d for d,_ in self.store.company(self.owner,self.company)[1] if d['name']=='Sản xuất và Trao đổi')
        self.store.set_department_model(self.owner,self.company,dept['id'],qwen['id'])
        caps = dict(text=.008, image=None, video=None, post=None, reserve=None)
        self.store.update_studio_budget(self.owner, self.company, self.plan, caps, 2)
        with patch('ai_neo.workers.transport.request_json') as api:
            self.assertFalse(workflow_once(self.store))
            api.assert_not_called()
        self.assertEqual(self.jobs()['brief']['budget_block_reason'], 'budget_limit')
        self.store.update_studio_budget(self.owner, self.company, self.plan, caps | dict(text=.02), 2)

        def response(url, payload, token='', timeout=120):
            self.assertEqual(url, 'https://openrouter.ai/api/v1/chat/completions')
            self.assertEqual(payload['model'], 'qwen/qwen3.7-flash')
            self.assertEqual(token, 'own-openrouter-key')
            result = self.fake_api(url, payload, token, timeout)
            result['usage'] = dict(prompt_tokens=40000, completion_tokens=1000, total_tokens=41000)
            return result

        with patch('ai_neo.workers.transport.request_json', side_effect=response) as api:
            self.assertTrue(workflow_once(self.store))
            api.assert_called_once()
        self.assertEqual(self.jobs()['brief']['status'], 'review')
        request = self.store.studio_dashboard(self.owner, self.company)['requests'][0]
        self.assertAlmostEqual(request['reserved_usd'], .0096384)
        self.assertAlmostEqual(request['actual_usd'], .0044)
        with self.store.connect() as c:
            cost = c.execute('SELECT estimated_cost_usd FROM model_usage WHERE company_id=?', (self.company,)).fetchone()[0]
        self.assertAlmostEqual(cost, .0044)

    def test_openrouter_switch_leaves_active_request_and_review_states_intact(self):
        job = self.store.claim_workflow_job()
        self.assertEqual(job['model_id'], self.model)
        with self.store.connect() as c:
            c.execute("UPDATE workflow_jobs SET status='review' WHERE plan_id=? AND node_key='script'", (self.plan,))
        before = {key: row['status'] for key, row in self.jobs().items()}
        self.store.apply_openrouter_plan(self.owner, self.company, 'own-new-key')
        self.assertEqual({key: row['status'] for key, row in self.jobs().items()}, before)
        self.assertEqual(job['model_name'], 'tiny')
        self.assertEqual(job['api_key'], '')
        self.store.studio_request_result(job, usage=dict(prompt_tokens=40000, completion_tokens=1000))
        request = self.store.studio_dashboard(self.owner, self.company)['requests'][0]
        self.assertEqual(request['actual_usd'], 0)

    def test_qwen_preset_is_paid_and_cannot_run_with_zero_text_budget(self):
        model = self.store.add_model(self.owner, self.company, 'Qwen', 'https://openrouter.ai/api/v1',
                                     'qwen/qwen3-30b-a3b-instruct-2507', 'text', '', api_key='test-key', use_reference_price=True)
        self.assign_brief_model(model)
        self.store.update_studio_budget(self.owner, self.company, self.plan,
                                       dict(text=0, image=None, video=None, post=None, reserve=None), 2)
        with patch('ai_neo.workers.transport.request_json') as api:
            self.assertFalse(workflow_once(self.store))
            api.assert_not_called()
        self.assertEqual(self.jobs()['brief']['budget_block_reason'], 'budget_limit')

    def test_unknown_price_and_budget_hold_before_network(self):
        cloud = self.store.add_model(self.owner,self.company,'Paid','https://api.example.test/v1','paid','text','',1,2)
        self.store.update_studio_budget(self.owner,self.company,self.plan,dict.fromkeys(('text','image','video','post','reserve'),0),2)
        with self.store.connect() as db:
            db.execute('UPDATE departments SET model_id=? WHERE company_id=?', (cloud,self.company))
        with patch('ai_neo.workers.transport.request_json') as api:
            self.assertFalse(workflow_once(self.store)); api.assert_not_called()
        self.assertEqual(self.jobs()['brief']['status'],'blocked_budget')
        self.store.update_studio_budget(self.owner,self.company,self.plan,dict(text=1,image=0,video=0,post=0,reserve=0),2)
        self.run_step()
        self.assertEqual(self.jobs()['brief']['status'],'review')

    def test_missing_pricing_resumes_on_save_without_changing_budget(self):
        cloud = self.store.add_model(self.owner, self.company, 'Unknown', 'https://api.test/v1', 'paid', 'text', '')
        self.assign_brief_model(cloud)
        caps = dict(text=2.3, image=.64, video=4.8, post=2, reserve=1.95)
        self.store.update_studio_budget(self.owner, self.company, self.plan, caps, 1)
        with patch('ai_neo.workers.transport.request_json') as api:
            self.assertFalse(workflow_once(self.store))
            api.assert_not_called()
        job = self.jobs()['brief']
        self.assertEqual(job['budget_block_reason'], 'missing_pricing')
        self.assertIn('Cập nhật đơn giá', job['error_text'])
        self.store.update_model_pricing(self.owner, self.company, cloud, .3, 2.5, True)
        self.assertEqual(self.jobs()['brief']['status'], 'queued')
        self.assertEqual(self.jobs()['brief']['error_text'], '')
        with patch('ai_neo.workers.transport.request_json', side_effect=self.fake_api) as api:
            self.assertTrue(workflow_once(self.store))
            api.assert_called_once()
        self.assertEqual(self.jobs()['brief']['status'], 'review')
        dashboard = self.store.studio_dashboard(self.owner, self.company)
        self.assertEqual(json.loads(dashboard['plans'][0]['budgets']), caps)
        self.assertEqual(dashboard['plans'][0]['max_attempts'], 1)
        self.assertAlmostEqual(dashboard['requests'][0]['reserved_usd'], .03424)

    def test_switching_to_local_resumes_price_hold(self):
        cloud = self.store.add_model(self.owner, self.company, 'Unknown', 'https://api.test/v1', 'paid', 'text', '')
        self.assign_brief_model(cloud)
        self.assertFalse(self.run_step())
        self.assign_brief_model(self.model)
        self.assertEqual(self.jobs()['brief']['status'], 'queued')
        self.assertTrue(self.run_step())
        self.assertEqual(self.jobs()['brief']['status'], 'review')

    def test_reference_prices_backfill_and_resume_legacy_hold_idempotently(self):
        cloud = self.store.add_model(self.owner, self.company, 'Gemini',
            'https://generativelanguage.googleapis.com/v1beta/openai', 'gemini-3.5-flash-lite', 'text', '', api_key='test-key')
        self.assign_brief_model(cloud)
        with self.store.connect() as db:
            db.execute("UPDATE model_connections SET input_cost_per_million=0,output_cost_per_million=0,pricing_confirmed=0,pricing_source='',pricing_checked_at='' WHERE id=?", (cloud,))
            db.execute("UPDATE workflow_jobs SET status='blocked_budget',error_text='Cần khai báo đơn giá vào/ra để kiểm ngân sách trước khi gọi model ngoài.' WHERE id=?", (self.jobs()['brief']['id'],))
        self.store = Store(self.store.path)
        self.assertEqual(self.jobs()['brief']['status'], 'queued')
        model = next(m for m in self.store.models(self.owner, self.company) if m['id'] == cloud)
        self.assertEqual((model['input_cost_per_million'], model['output_cost_per_million']), (.3, 2.5))
        self.assertEqual(model['pricing_confirmed'], 1)
        self.assertTrue(self.run_step())
        self.store = Store(self.store.path)
        self.assertEqual(self.jobs()['brief']['status'], 'review')
        self.assertEqual(len(self.store.studio_dashboard(self.owner, self.company)['requests']), 1)
        with self.store.connect() as db:
            self.assertEqual(db.execute('PRAGMA foreign_key_check').fetchall(), [])

    def test_manual_rates_and_explicit_free_override_are_preserved(self):
        base = 'https://generativelanguage.googleapis.com/v1beta/openai'
        custom = self.store.add_model(self.owner, self.company, 'Custom', base, 'gemini-3.5-flash-lite', 'text', '', 1, 2)
        free = self.store.add_model(self.owner, self.company, 'Free account', base, 'gemini-3.8-flash', 'text', '')
        unknown = self.store.add_model(self.owner, self.company, 'Unconfirmed', base, 'gemini-3.8-flash', 'text', '')
        self.store.update_model_pricing(self.owner, self.company, free, 0, 0, True)
        self.store.update_model_pricing(self.owner, self.company, unknown, 0, 0, False)
        self.store = Store(self.store.path)
        models = {m['id']: m for m in self.store.models(self.owner, self.company)}
        self.assertEqual((models[custom]['input_cost_per_million'], models[custom]['output_cost_per_million']), (1, 2))
        for mid in (free, unknown):
            self.assertEqual(models[mid]['pricing_source'], 'manual')
            self.assertEqual(models[mid]['input_cost_per_million'] + models[mid]['output_cost_per_million'], 0)
        self.assertEqual(models[free]['pricing_confirmed'], 1)
        self.assertEqual(models[unknown]['pricing_confirmed'], 0)

    def test_price_changes_retry_and_model_switch_cannot_bypass_budget_or_attempts(self):
        cloud = self.store.add_model(self.owner, self.company, 'Paid', 'https://api.test/v1', 'paid', 'text', '', 1, 2)
        self.assign_brief_model(cloud)
        self.store.update_studio_budget(self.owner, self.company, self.plan,
            dict(text=0, image=None, video=None, post=None, reserve=None), 1)
        self.assertFalse(self.run_step())
        self.store.update_model_pricing(self.owner, self.company, cloud, .5, 1, True)
        with patch('ai_neo.workers.transport.request_json') as api:
            self.assertFalse(workflow_once(self.store))
            self.assertEqual(self.jobs()['brief']['budget_block_reason'], 'budget_limit')
            self.store.retry_workflow_job(self.owner, self.company, self.jobs()['brief']['id'])
            self.assertFalse(workflow_once(self.store))
            api.assert_not_called()
        # A local model fits the zero-dollar cap, but cannot bypass the one-attempt limit.
        self.assign_brief_model(self.model)
        self.assertTrue(self.run_step())
        job = self.jobs()['brief']
        with self.store.connect() as db:
            db.execute("UPDATE workflow_jobs SET status='error' WHERE id=?", (job['id'],))
        self.store.retry_workflow_job(self.owner, self.company, job['id'])
        with patch('ai_neo.workers.transport.request_json') as api:
            self.assertFalse(workflow_once(self.store))
            api.assert_not_called()
        self.assertEqual(self.jobs()['brief']['budget_block_reason'], 'attempt_limit')
        self.store.update_model_pricing(self.owner, self.company, self.model, 0, 0, True)
        self.assign_brief_model(cloud)
        self.assertEqual(self.jobs()['brief']['status'], 'blocked_budget')

    def test_confirmed_router_free_runs_under_zero_budget_and_uncertain_still_blocks(self):
        free = self.store.add_model(self.owner, self.company, 'Router free',
            'https://openrouter.ai/api/v1', 'openrouter/free', 'text', '', api_key='test-key')
        self.assign_brief_model(free)
        self.store.update_studio_budget(self.owner, self.company, self.plan,
            dict(text=0, image=None, video=None, post=None, reserve=None), 2)
        with patch('ai_neo.workers.transport.request_json', side_effect=TimeoutError('timeout')) as api:
            self.assertTrue(workflow_once(self.store))
            api.assert_called_once()
        self.store.retry_workflow_job(self.owner, self.company, self.jobs()['brief']['id'])
        self.assertFalse(self.run_step())
        self.assertEqual(self.jobs()['brief']['budget_block_reason'], 'uncertain')
        self.store.update_model_pricing(self.owner, self.company, free, 0, 0, True)
        self.assign_brief_model(self.model)
        self.assertEqual(self.jobs()['brief']['status'], 'blocked_budget')
        self.store.retry_workflow_job(self.owner, self.company, self.jobs()['brief']['id'])
        with patch('ai_neo.workers.transport.request_json') as api:
            self.assertFalse(workflow_once(self.store))
            api.assert_not_called()
        self.assertEqual(len(self.store.studio_dashboard(self.owner, self.company)['requests']), 1)

    def test_automatic_price_change_before_claim_and_reasoning_tokens_are_charged(self):
        from datetime import date
        from ai_neo.model_pricing import reference_pricing
        cloud = self.store.add_model(self.owner, self.company, 'Gemini',
            'https://generativelanguage.googleapis.com/v1beta/openai', 'gemini-3.8-flash', 'text', '', api_key='test-key')
        self.assign_brief_model(cloud)
        with self.store.connect() as db:
            db.execute('UPDATE model_connections SET input_cost_per_million=.75,output_cost_per_million=3.75 WHERE id=?', (cloud,))
        def next_year(*args):
            return reference_pricing(*args, today=date(2027, 1, 1))
        with patch('ai_neo.model_pricing.reference_pricing', side_effect=next_year):
            job = self.store.claim_workflow_job()
        self.assertEqual((job['input_cost_per_million'], job['output_cost_per_million']), (1.5, 7.5))
        self.store.studio_request_result(job, dict(prompt_tokens=10, completion_tokens=30, total_tokens=140))
        request = self.store.studio_dashboard(self.owner, self.company)['requests'][0]
        self.assertAlmostEqual(request['reserved_usd'], .15072)
        self.assertAlmostEqual(request['actual_usd'], .00099)

    def test_pricing_settings_show_source_warning_and_retry_action(self):
        from ai_neo import views
        cloud = self.store.add_model(self.owner, self.company, 'Unknown', 'https://api.test/v1', 'paid', 'text', '')
        self.assign_brief_model(cloud)
        self.assertFalse(self.run_step())
        models = {m['id']: m for m in self.store.models(self.owner, self.company)}
        self.assertIn('Chưa có đơn giá', views.model_pricing_note(models[cloud]))
        self.assertIn('Model nội bộ', views.model_pricing_note(models[self.model]))
        free = self.store.add_model(self.owner, self.company, 'Free', 'https://openrouter.ai/api/v1', 'openrouter/free', 'text', '')
        model = next(m for m in self.store.models(self.owner, self.company) if m['id'] == free)
        self.assertIn('https://openrouter.ai/openrouter/free', views.model_pricing_note(model))
        user = dict(id=self.owner, email='owner@movie.test', role='user')
        company, _ = self.store.company(self.owner, self.company)
        job, runs = self.store.workflow_job(self.owner, self.company, self.jobs()['brief']['id'])
        html = views.workflow_job_page(user, self.store.companies(self.owner), company, job, runs, None, 'token')
        self.assertIn(f"/workflow/jobs/{job['id']}/retry", html)
        stranger = self.store.register('stranger@movie.test', 'another long password')
        with self.assertRaises(NotFound):
            self.store.update_model_pricing(stranger, self.company, cloud, 0, 0, True)
        self.assertEqual(self.jobs()['brief']['status'], 'blocked_budget')

    def test_project_budget_shared_between_shots_and_free_model_can_be_confirmed(self):
        cloud=self.store.add_model(self.owner,self.company,'Free route','https://api.test/v1','free','text','')
        with self.store.connect() as db: db.execute('UPDATE departments SET model_id=? WHERE company_id=?',(cloud,self.company))
        self.assertFalse(self.run_step())
        self.store.update_model_pricing(self.owner,self.company,cloud,0,0,True)
        self.store.update_studio_budget(self.owner,self.company,self.plan,dict(text=1,image=0,video=0,post=0,reserve=0),2)
        other=self.store.create_studio_plan(self.owner,self.company,'Shot khác','Brief','project-A','1','A','S2')
        plans=self.store.studio_dashboard(self.owner,self.company)['plans']
        self.assertTrue(all(json.loads(p['budgets'])['text']==1 for p in plans))
        self.run_step()
        self.assertEqual(self.jobs()['brief']['status'],'review')
        self.store.update_studio_budget(self.owner,self.company,other,dict.fromkeys(('text','image','video','post','reserve'),0),2)
        self.assertTrue(all(json.loads(p['budgets'])['text']==0 for p in self.store.studio_dashboard(self.owner,self.company)['plans']))

    def test_nullable_budgets_zero_is_distinct_and_cloud_still_needs_known_price(self):
        from ai_neo.studio_pipeline import normalize_budgets, CATEGORIES
        self.assertEqual(normalize_budgets(dict.fromkeys(CATEGORIES,'')),dict.fromkeys(CATEGORIES))
        for bad in (-1, float('nan'), float('inf'),10001):
            with self.assertRaises(ValueError): normalize_budgets(dict.fromkeys(CATEGORIES,bad))
        cloud=self.store.add_model(self.owner,self.company,'Paid','https://api.example.test/v1','paid','text','',1,2)
        with self.store.connect() as db: db.execute('UPDATE departments SET model_id=? WHERE company_id=?',(cloud,self.company))
        self.store.update_studio_budget(self.owner,self.company,self.plan,dict.fromkeys(CATEGORIES,0),2)
        with patch('ai_neo.workers.transport.request_json') as api:
            self.assertFalse(workflow_once(self.store)); api.assert_not_called()
        caps=dict.fromkeys(CATEGORIES,None)
        caps['reserve']=0  # reserve does not become an accidental total budget cap
        self.store.update_studio_budget(self.owner,self.company,self.plan,caps,2)
        self.run_step()
        self.assertEqual(self.jobs()['brief']['status'],'review')
        self.assertEqual(self.store.studio_budget_estimate(self.owner,self.company)['unknown'],[])
        self.assertAlmostEqual(self.store.studio_budget_estimate(self.owner,self.company)['text_per_attempt'],11*(.08+.008192),places=6)
