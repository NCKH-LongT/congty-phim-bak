import json
from concurrent.futures import ThreadPoolExecutor

from ai_neo.film_sync.worker import film_sync_once
from ai_neo.store import Store, NotFound
from support.film_sync import FilmSyncCase, TOOLS


class FilmPlanSyncTests(FilmSyncCase):
    def test_legacy_billing_preflight_waits_without_uncertain_paid_request(self):
        from unittest.mock import patch
        from ai_neo.billing.generation import BillingPreflightError
        self.initialize_project()
        job=self.ready_media('characters')
        def preflight(store,owner,company,name,args):
            if name=='film_generate_character_images':
                raise BillingPreflightError('Cần film_generate_image để giữ credit.')
            return self.remote(store,owner,company,name,args)
        with patch('ai_neo.film_mcp.call_tool',side_effect=preflight):
            film_sync_once(self.store)
        op=self.media_op(job)
        self.assertEqual(op['status'],'waiting_capability')
        self.assertEqual(op['request_sent'],0)
        self.assertIsNone(op['reserved_usd'])

    def test_project_bound_per_plan_and_rename_keeps_binding(self):
        remote = self.initialize_project()
        self.assertNotEqual(remote,'unrelated-company-project')
        self.store.edit_studio_plan(self.owner,self.company,self.plan,'Tên mới','Phim một phút','1','A','S1',1)
        film_sync_once(self.store)
        self.assertEqual(self.calls[-1][1]['projectId'],remote)
        self.assertEqual(self.calls[-1][1]['name'],'Tên mới')
        self.assertEqual(self.store.studio_dashboard(self.owner,self.company)['plans'][0]['film_project_name'],'Tên mới')
        self.assertEqual(sum(name=='film_create_project' for name,_ in self.calls),1)
        another = self.store.create_studio_plan(self.owner,self.company,'Phim khác','Brief',project_id='project-A')
        film_sync_once(self.store)
        plans = self.store.studio_dashboard(self.owner,self.company)['plans']
        self.assertNotEqual(next(p['film_project_id'] for p in plans if p['id']==another),remote)
        Store(self.store.path)


    def test_missing_tool_reports_manager_without_guessing_or_creating(self):
        self.advertised = [t for t in TOOLS if t['name']!='film_create_project']
        film_sync_once(self.store)
        self.assertFalse(self.calls)
        op = next(o for o in self.store.film_operations(self.owner,self.company) if o['kind']=='create_project')
        self.assertEqual(op['status'],'waiting_capability')
        self.assertIn('film_create_project',op['error_text'])
        self.assertEqual(self.store.office_mailbox(self.owner,self.company)[0]['sender'],'Bình')


    def test_timeout_never_creates_second_project_and_claim_is_atomic(self):
        with ThreadPoolExecutor(max_workers=2) as pool:
            claims = list(pool.map(lambda _:self.store.claim_film_operation(),range(2)))
        op = next(o for o in claims if o)
        self.assertEqual(sum(bool(o) for o in claims),1)
        self.store.finish_film_operation(op,'uncertain',error='timeout after send')
        self.store.enable_film_sync(self.owner,self.company,self.plan)
        film_sync_once(self.store)
        self.assertFalse(any(name=='film_create_project' for name,_ in self.calls))
        with self.assertRaises(ValueError):
            self.store.edit_studio_plan(self.owner,self.company,self.plan,'New','Changed','1','A','S1',1,True)


    def test_shots_preview_blocks_unresolved_and_import_keeps_base_revision(self):
        project = self.initialize_project()
        job = self.jobs()['shots']
        with self.store.connect() as c:
            plan=c.execute('SELECT * FROM studio_plans WHERE id=?',(self.plan,)).fetchone()
            self.store._film_enqueue(c,plan,'sync_output',{'node':'shots','content':json.dumps({'episodes':[{'number':1,'title':'Tập','scenes':[]}]}),'internal_review':'approved'},job=job)
        self.unresolved = ['C01.png']
        film_sync_once(self.store)
        self.assertFalse(any(n=='film_import_episodes' for n,_ in self.calls))
        self.unresolved = []
        with self.store.connect() as c:
            c.execute("UPDATE studio_film_operations SET next_at=0 WHERE kind='sync_output'")
        film_sync_once(self.store)
        name,args=self.calls[-1]
        self.assertEqual(name,'film_import_episodes')
        self.assertEqual(args['document']['projectId'],project)
        self.assertEqual(args['document']['baseRevision'],'a'*64)
        self.assertEqual(args['mode'],'merge')


    def test_other_owner_cannot_enable_or_read_plan_sync(self):
        other=self.store.register('stranger@sync.test','a long password')
        with self.assertRaises(NotFound):
            self.store.enable_film_sync(other,self.company,self.plan)
        with self.assertRaises(NotFound):
            self.store.film_operations(other,self.company)
        with self.assertRaises(NotFound):
            self.store.request_film_project(other,self.company,self.plan)


    def test_project_button_reuses_uncertain_creation_key_and_original_payload(self):
        op = self.store.claim_film_operation()
        self.store.finish_film_operation(op, 'uncertain', error='timeout after send')
        self.store.request_film_project(self.owner, self.company, self.plan)
        self.store.request_film_project(self.owner, self.company, self.plan)
        film_sync_once(self.store)
        creation = next(args for name,args in self.calls if name == 'film_create_project')
        self.assertEqual(creation['idempotencyKey'], op['id'])
        self.assertEqual(creation['sourcePlanId'], self.plan)
        self.assertEqual(creation['brief'], op['payload']['brief'])
        self.assertEqual(sum(o['kind'] == 'create_project' for o in self.store.film_operations(self.owner,self.company)), 1)
        self.assertTrue(self.store.studio_dashboard(self.owner,self.company)['plans'][0]['film_project_id'])


    def test_bound_project_button_reads_existing_project_without_recreating(self):
        project = self.initialize_project()
        self.calls.clear()
        self.store.request_film_project(self.owner, self.company, self.plan)
        film_sync_once(self.store)
        self.assertEqual(self.calls, [('film_get_project', {'projectId': project})])


    def test_employee_missing_project_queues_manager_creation_and_mail(self):
        with self.store.connect() as db:
            db.execute("DELETE FROM studio_film_operations WHERE kind='create_project'")
        film_sync_once(self.store)
        self.assertFalse(any(name == 'film_create_project' for name,_ in self.calls))
        self.assertTrue(any('Đã giao quản lý' in m['body'] for m in self.store.office_mailbox(self.owner,self.company)))
        film_sync_once(self.store)
        self.assertTrue(self.store.studio_dashboard(self.owner,self.company)['plans'][0]['film_project_id'])


    def test_episode_handoff_uses_film_script_artifact_kind(self):
        self.initialize_project()
        job = self.jobs()['episode']
        with self.store.connect() as db:
            plan = db.execute('SELECT * FROM studio_plans WHERE id=?', (self.plan,)).fetchone()
            self.store._film_enqueue(db,plan,'sync_output',dict(node='episode',content='Kịch bản',internal_review='approved'),job=job)
        film_sync_once(self.store)
        name,args = self.calls[-1]
        self.assertEqual((name,args['kind']), ('film_sync_plan_artifact','script'))


    def test_manager_retries_presend_project_failure_with_delay_but_not_forever(self):
        op = self.store.claim_film_operation()
        self.store.finish_film_operation(op, 'error', error='tools/list unavailable; no write sent')
        film_sync_once(self.store)
        current = next(o for o in self.store.film_operations(self.owner,self.company) if o['id'] == op['id'])
        self.assertEqual(current['status'], 'queued')
        self.assertGreater(current['next_at'], 0)
        self.assertFalse(any(name == 'film_create_project' for name,_ in self.calls))
        with self.store.connect() as db:
            db.execute("UPDATE studio_film_operations SET status='error',attempts=3 WHERE id=?", (op['id'],))
            self.store._film_request_missing_project(db, self.plan)
        current = next(o for o in self.store.film_operations(self.owner,self.company) if o['id'] == op['id'])
        self.assertEqual(current['status'], 'error')


    def test_old_manual_submit_cannot_send_internal_plan_id_to_company_project(self):
        from ai_neo import film_mcp
        self.run_step()
        job = self.jobs()['brief']
        run = self.store.workflow_job(self.owner,self.company,job['id'])[1][0]
        with self.assertRaisesRegex(film_mcp.FilmMCPError,'dự án riêng'):
            film_mcp.submit_run(self.store,self.owner,self.company,run)
        self.assertFalse(self.calls)


    def test_mapping_requires_approved_images_then_waits_for_local_review(self):
        self.initialize_project()
        job = self.ready_media('package')
        self.unresolved = ['C01.png']
        film_sync_once(self.store)
        self.assertFalse(any(n=='film_map_script_assets' for n,_ in self.calls))
        self.unresolved = []
        with self.store.connect() as c:
            c.execute('UPDATE studio_film_operations SET next_at=0 WHERE job_id=?',(job['id'],))
        film_sync_once(self.store)
        self.assertEqual(self.jobs()['package']['status'],'review')
        self.assertEqual(self.jobs()['takes']['status'],'blocked')
        self.assertEqual(next(args['expectedRevision'] for name,args in self.calls if name=='film_map_script_assets'),'a'*64)
        self.assertTrue(json.loads(self.media_op(job)['progress_json'])['review_document'])

    def test_future_auto_advances_verified_mapping_and_queues_review_sync(self):
        self.initialize_project()
        job=self.jobs()['package']
        self.store.set_future_project_review(self.owner,self.company,job['id'],1,'auto')
        self.ready_media('package')
        film_sync_once(self.store)
        self.assertEqual(self.jobs()['package']['status'],'done')
        self.assertEqual(self.jobs()['takes']['status'],'queued')
        self.assertTrue(any(op['kind']=='sync_review' and op['job_id']==job['id'] for op in self.store.film_operations(self.owner,self.company)))

    def test_mai_fills_shots_without_reference_hints_using_approved_catalog(self):
        from unittest.mock import patch
        self.initialize_project()
        job = self.ready_media('package')
        self.shots_without_images = 1
        with patch('ai_neo.film_sync.mapping.model_json', return_value={'shots':[{'shotId':'sh1','assetCodes':['C01']}]}) as model:
            film_sync_once(self.store)
        imported = [args for name,args in self.calls if name == 'film_import_episodes' and args.get('mode') == 'override']
        self.assertEqual(len(imported), 1)
        self.assertEqual(imported[0]['document']['episodes'][0]['scenes'][0]['shots'][0]['assets'],
                         [dict(logicalId='C01',versionId='approved-c01',role='character')])
        self.assertFalse(imported[0]['autoMapAssets'])
        self.assertEqual(self.jobs()['package']['status'], 'review')
        self.assertEqual(self.jobs()['takes']['status'], 'blocked')
        self.assertTrue(model.called)

    def test_mai_rejects_unapproved_asset_code_without_import(self):
        from unittest.mock import patch
        self.initialize_project()
        job = self.ready_media('package')
        self.shots_without_images = 1
        with patch('ai_neo.film_sync.mapping.model_json', return_value={'shots':[{'shotId':'sh1','assetCodes':['C99']}]}) :
            film_sync_once(self.store)
        self.assertFalse(any(name == 'film_import_episodes' and args.get('mode') == 'override' for name,args in self.calls))
        self.assertEqual(self.media_op(job)['status'], 'error')


    def test_expired_worker_reports_manager_and_cannot_continue_writes(self):
        op = self.store.claim_film_operation()
        with self.store.connect() as c:
            c.execute('UPDATE studio_film_operations SET next_at=0 WHERE id=?',(op['id'],))
        self.store.claim_film_operation()
        with self.assertRaisesRegex(ValueError,'mất quyền'):
            self.store.renew_film_claim(op)
        self.assertTrue(any('Worker bị gián đoạn' in m['body'] for m in self.store.office_mailbox(self.owner,self.company)))
