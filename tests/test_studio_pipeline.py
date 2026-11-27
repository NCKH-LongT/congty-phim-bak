from ai_neo.store import Store
from ai_neo.store import NotFound
from support.studio import StudioPipelineCase


class StudioPipelineTests(StudioPipelineCase):
    def test_blueprint_exact_staff_prompts_and_idempotence(self):
        self.store.apply_studio_blueprint(self.owner, self.company)
        Store(self.store.path)
        staff = self.store.studio_dashboard(self.owner, self.company)['staff']
        self.assertEqual({row['name'] for row in staff}, {'An','Minh','Linh','Khôi','Vy','Sơn','Mai','Hải','Thảo','Nam','Quân','Liêm Phó Giám Đốc'})
        self.assertEqual(len(self.store.company_team(self.owner, self.company)[0]), 14)
        self.assertEqual(len(self.store.company(self.owner, self.company)[1]), 9)
        self.assertTrue(all(not row['prompt'] for row in staff))
        with self.store.connect() as db:
            archived=db.execute('SELECT content FROM agent_prompt_archive WHERE company_id=?',(self.company,)).fetchall()
        self.assertEqual(len(archived),11)
        self.assertTrue(all('Không bịa kết quả' in row['content'] for row in archived))
        self.assertEqual(len(self.jobs()), 11)

    def test_manual_revise_reject_and_stale_decisions(self):
        self.run_step()
        job = self.jobs()['brief']
        _, runs = self.store.workflow_job(self.owner, self.company, job['id'])
        first_run = runs[-1]['id']
        self.store.review_workflow_job(self.owner, self.company, job['id'], False, 'Thêm bối cảnh', expected_run=first_run)
        self.assertEqual(self.jobs()['brief']['input_revision'], 2)
        self.run_step()
        with self.assertRaises(ValueError):
            self.store.review_workflow_job(self.owner, self.company, job['id'], True, expected_run=first_run)
        self.store.review_workflow_job(self.owner, self.company, job['id'], False, 'Không chọn ý tưởng', decision='rejected')
        self.assertEqual(self.jobs()['brief']['status'], 'rejected')
        self.assertEqual(self.jobs()['story']['status'], 'blocked')
        with self.assertRaises(NotFound):
            self.store.retry_workflow_job(self.owner, self.company, job['id'])
        with self.store.connect() as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM coin_ledger WHERE kind="salary"').fetchone()[0], 0)
        self.assertFalse(self.run_step())

    def test_cancel_job_then_redo_stops_workers_and_retains_version_history(self):
        job = self.jobs()['brief']
        with self.assertRaises(ValueError):
            self.store.cancel_studio_job(self.owner, self.company, job['id'], 99)
        self.store.cancel_studio_job(self.owner, self.company, job['id'], job['input_revision'])
        self.assertEqual(self.jobs()['brief']['status'], 'cancelled')
        self.assertFalse(self.store.claim_workflow_job())
        self.store.revise_studio_job(self.owner, self.company, job['id'], 'Làm lại từ đầu')
        self.assertEqual(self.jobs()['brief']['input_revision'], 2)
        self.assertEqual(self.jobs()['brief']['status'], 'queued')

    def test_cancel_plan_cannot_reenable_sync_or_restart(self):
        self.store.cancel_studio_plan(self.owner, self.company, self.plan, 1)
        self.assertTrue(all(row['status'] == 'cancelled' for row in self.jobs().values()))
        self.assertFalse(self.store.claim_workflow_job())
        with self.assertRaises(ValueError):
            self.store.enable_film_sync(self.owner, self.company, self.plan)
        with self.assertRaises(ValueError):
            self.store.request_film_project(self.owner, self.company, self.plan)
        with self.assertRaises(ValueError):
            self.store.revise_studio_job(self.owner, self.company, self.jobs()['brief']['id'], 'Làm lại')

    def test_cancel_waits_for_active_or_unknown_provider_call(self):
        job = self.store.claim_workflow_job()
        with self.assertRaises(ValueError):
            self.store.cancel_studio_job(self.owner, self.company, job['id'], job['input_revision'])
        with self.assertRaises(ValueError):
            self.store.cancel_studio_plan(self.owner, self.company, self.plan, 1)

    def test_system_director_is_visible_and_cannot_be_dismissed_by_owner(self):
        with self.store.connect() as db:
            director = db.execute("SELECT id FROM agents WHERE company_id=? AND studio_key='studio_director'", (self.company,)).fetchone()[0]
            self.assertEqual(self.store._studio_manager(db, self.company), director)
        with self.assertRaises(NotFound):
            self.store.fire_agent(self.owner, self.company, director)
        Store(self.store.path)
        with self.store.connect() as db:
            records = db.execute("SELECT status FROM agents WHERE company_id=? AND studio_key='studio_director'", (self.company,)).fetchall()
        self.assertEqual([row['status'] for row in records], ['active'])

    def test_policy_specificity_and_frozen_running_review(self):
        self.store.set_studio_policy(self.owner, self.company, 'project-A', 'auto')
        self.store.set_studio_policy(self.owner, self.company, 'project-A', 'manual', '1')
        self.store.set_studio_policy(self.owner, self.company, 'project-A', 'auto', '1', 'A')
        self.store.set_studio_policy(self.owner, self.company, 'project-A', 'manual', '1', 'A', 'S1')
        job = self.store.claim_workflow_job()
        self.store.set_studio_policy(self.owner, self.company, 'project-A', 'auto', '1', 'A', 'S1')
        with self.assertRaises(ValueError):
            self.store.set_workflow_review_mode(self.owner, self.company, job['id'], 'auto')
        self.store.finish_workflow_job(job['id'], 'Đầu ra đủ')
        self.assertEqual(self.jobs()['brief']['status'], 'review')
        self.store.review_workflow_job(self.owner, self.company, job['id'], True)
        self.run_step()
        self.assertEqual(self.jobs()['story']['status'], 'done')
        _, runs = self.store.workflow_job(self.owner, self.company, self.jobs()['story']['id'])
        self.assertEqual(runs[-1]['review_decision'], 'auto_passed')

    def test_parallel_assets_stop_for_real_media_and_revise_only_descendants(self):
        self.store.set_studio_policy(self.owner, self.company, 'project-A', 'auto')
        for _ in range(6):
            self.run_step()
        jobs = self.jobs()
        self.assertEqual(jobs['characters']['status'], 'waiting_tool')
        self.assertEqual(jobs['environment']['status'], 'waiting_tool')
        self.assertEqual(jobs['package']['status'], 'blocked')
        untouched = jobs['environment']['input_revision']
        with self.assertRaises(ValueError):
            self.store.move_workflow_job(self.owner, self.company, jobs['package']['id'], jobs['takes']['step_id'])
        self.store.revise_studio_job(self.owner, self.company, jobs['characters']['id'], 'Sửa gương mặt')
        revised = self.jobs()
        self.assertEqual(revised['environment']['input_revision'], untouched)
        self.assertEqual(revised['characters']['input_revision'], 2)
        self.assertEqual(revised['package']['input_revision'], 2)
        self.assertEqual(revised['master']['input_revision'], 2)
        self.assertEqual(revised['shots']['input_revision'], 1)

    def test_external_evidence_always_waits_for_separate_manual_review(self):
        self.store.set_studio_policy(self.owner, self.company, 'project-A', 'auto')
        for _ in range(6): self.run_step()
        job = self.jobs()['characters']
        manifest = {'provider_job_id':'seedream-real-job', 'files':[{'url':'https://assets.test/C1.png', 'version':1, 'asset_id':'C1', 'kind':'png'}]}
        with self.assertRaises(ValueError):
            self.store.supply_studio_evidence(self.owner,self.company,job['id'],99,manifest)
        with self.assertRaises(ValueError):
            self.store.supply_studio_evidence(self.owner,self.company,job['id'],1,{'provider_job_id':'fake','files':[]})
        mixed = dict(manifest, files=manifest['files'] + [dict(manifest['files'][0],kind='glb',url='https://assets.test/C1.glb')])
        with self.assertRaisesRegex(ValueError, 'PNG'):
            self.store.supply_studio_evidence(self.owner,self.company,job['id'],1,mixed)
        self.store.supply_studio_evidence(self.owner,self.company,job['id'],1,manifest)
        self.assertEqual(self.jobs()['characters']['status'],'review')
        self.assertEqual(self.jobs()['characters']['review_snapshot'],'manual')
        self.assertEqual(self.jobs()['package']['status'],'blocked')

    def test_workflow_and_profile_survive_legacy_database_migration(self):
        # Rebuild CHECK constraints to mimic the pre-update schema, then migrate twice.
        with self.store.connect() as db:
            db.execute('PRAGMA writable_schema=ON')
            for table, old in [('workflow_jobs', "'queued','running','review','done','error','waiting_model'"),('tasks',"'doing','done'"),('task_outputs',"'queued','running','review','error'")]:
                import re
                sql = db.execute('SELECT sql FROM sqlite_master WHERE name=?',(table,)).fetchone()[0]
                sql = re.sub(r"CHECK\s*\(\s*status\s+IN\s*\([^)]*\)\s*\)",f'CHECK(status IN ({old}))',sql,flags=re.I)
                db.execute('UPDATE sqlite_master SET sql=? WHERE name=?',(sql,table))
            db.execute('PRAGMA writable_schema=OFF')
        migrated = Store(self.store.path)
        Store(self.store.path)
        with migrated.connect() as db:
            self.assertEqual(db.execute('PRAGMA foreign_key_check').fetchall(),[])
            self.assertEqual(db.execute('SELECT COUNT(*) FROM workflow_jobs').fetchone()[0],11)
            db.execute("UPDATE workflow_jobs SET status='rejected' WHERE id=?",(self.jobs()['brief']['id'],))

    def test_pages_escape_prompts_and_include_three_review_choices(self):
        from ai_neo import studio_views, views
        user = {'id':self.owner,'email':'owner@movie.test','role':'user'}
        company,_ = self.store.company(self.owner,self.company)
        html = studio_views.studio_page(user,self.store.companies(self.owner),company,self.store.studio_dashboard(self.owner,self.company),'token')
        self.assertIn('Kế hoạch',html)
        self.run_step()
        job,runs = self.store.workflow_job(self.owner,self.company,self.jobs()['brief']['id'])
        html = views.workflow_job_page(user,self.store.companies(self.owner),company,job,runs,None,'token')
        for value in ('/approve','/reject','/decline','Yêu cầu sửa','Từ chối và dừng'):
            self.assertIn(value,html)

    def test_edit_plan_rename_preserves_results_then_brief_versions_all_dependencies(self):
        self.run_step()
        before = self.jobs()['brief']
        self.store.edit_studio_plan(self.owner,self.company,self.plan,'Tên phim mới','Phim một phút','1','A','S1',1)
        renamed = self.jobs()['brief']
        self.assertEqual(renamed['result_text'],before['result_text'])
        self.assertEqual(renamed['input_revision'],1)
        self.assertEqual(renamed['status'],'review')
        with self.assertRaises(ValueError):
            self.store.edit_studio_plan(self.owner,self.company,self.plan,'Ghi đè cũ','Phim một phút','1','A','S1',1)
        with self.assertRaises(ValueError):
            self.store.edit_studio_plan(self.owner,self.company,self.plan,'Tên phim mới','Đổi nội dung','1','A','S1',2)
        self.store.edit_studio_plan(self.owner,self.company,self.plan,'Tên phim mới','Đổi nội dung','2','B','S3',2,True)
        jobs = self.jobs()
        self.assertEqual(len(jobs),11)
        self.assertTrue(all(j['brief']=='Đổi nội dung' and j['input_revision']==2 for j in jobs.values()))
        self.assertEqual(jobs['brief']['status'],'queued')
        self.assertTrue(all(j['status']=='blocked' for k,j in jobs.items() if k!='brief'))
        _,history=self.store.workflow_job(self.owner,self.company,before['id'])
        self.assertEqual(history[-1]['result_text'],before['result_text'])
        self.assertEqual(history[-1]['review_decision'],'superseded')
        stranger=self.store.register('no-edit@test.example','another long password')
        with self.assertRaises(NotFound):
            self.store.edit_studio_plan(stranger,self.company,self.plan,'Bad','Bad')

    def test_edit_brief_blocks_inflight_and_uncertain_provider_calls(self):
        self.store.claim_workflow_job()
        with self.assertRaises(ValueError):
            self.store.edit_studio_plan(self.owner,self.company,self.plan,'New','Changed',revision=1,restart=True)
        self.store.recover_running_jobs()
        with self.assertRaises(ValueError):
            self.store.edit_studio_plan(self.owner,self.company,self.plan,'New','Changed',revision=1,restart=True)
        self.assertEqual(self.jobs()['brief']['input_revision'],1)

    def test_company_workflow_cannot_mix_and_legacy_alias_creates_new_film_team(self):
        for alias in ('film_studio_v1','film_studio_v2'):
            cid=self.store.create_company(self.owner,'Film',alias)
            self.assertEqual(len(self.store.company_team(self.owner,cid)[0]),14)
            with self.assertRaises(ValueError): self.store.ensure_workflow(self.owner,cid)
        for callback in (
            lambda:self.store.add_workflow_step(self.owner,self.company,'Old','custom','',True),
            lambda:self.store.add_workflow_job(self.owner,self.company,'Old','brief'),
            lambda:self.store.create_episode(self.owner,self.company,'Old','brief'),
        ):
            with self.assertRaises(ValueError): callback()
        custom=self.store.create_company(self.owner,'Công ty thiết kế','empty')
        steps,_=self.store.workflow(self.owner,custom)
        self.assertEqual([s['name'] for s in steps],['Tiếp nhận','Thực hiện','Kiểm tra'])
        self.store.add_workflow_step(self.owner,custom,'Giao thiết kế','custom','',True)
        with self.assertRaises(ValueError): self.store.create_studio_plan(self.owner,custom,'Film','Brief')
        self.assertEqual(len(self.store.workflow(self.owner,custom)[0]),4)
        self.assertEqual(len(self.jobs()),11)

    def test_archive_legacy_team_preserves_history_and_reassigns_unfinished_tasks(self):
        from legacy_fixture import create_legacy_company
        cid=create_legacy_company(self.store,self.owner,'Old studio','film_studio_v2')
        old_staff=self.store.company_team(self.owner,cid)[0]
        self.store.ensure_workflow(self.owner,cid)
        old_job=self.store.add_workflow_job(self.owner,cid,'Old film','Old brief')
        task=self.store.add_task(self.owner,cid,old_staff[0]['id'],'Bàn giao việc còn dở')
        self.store.apply_studio_blueprint(self.owner,cid)
        plan=self.store.create_studio_plan(self.owner,cid,'New film','New brief')
        result=self.store.archive_legacy_studio(self.owner,cid)
        self.assertEqual(result['staff'],len(old_staff))
        self.assertEqual(result['jobs'],1)
        self.assertGreater(result['reassigned_tasks'],0)
        self.assertEqual(self.store.workflow_job(self.owner,cid,old_job)[0]['status'],'archived')
        with self.assertRaises(NotFound): self.store.retry_workflow_job(self.owner,cid,old_job)
        self.assertEqual(len(self.store.company_team(self.owner,cid)[0]),14)
        self.assertEqual(sum(len(roles) for _,roles in self.store.company(self.owner,cid)[1]),14)
        self.assertEqual(self.store.archive_legacy_studio(self.owner,cid),dict(staff=0,jobs=0,reassigned_tasks=0))
        Store(self.store.path)
        with self.store.connect() as db:
            self.assertEqual(db.execute('PRAGMA foreign_key_check').fetchall(),[])
            self.assertEqual(db.execute('SELECT COUNT(*) FROM agents WHERE company_id=?',(cid,)).fetchone()[0],14+len(old_staff))
            new_assignee=db.execute('SELECT agent_id FROM tasks WHERE id=?',(task,)).fetchone()[0]
            self.assertNotIn(new_assignee,{a['id'] for a in old_staff})
            self.assertEqual(db.execute('SELECT COUNT(*) FROM workflow_jobs WHERE plan_id=?',(plan,)).fetchone()[0],11)
