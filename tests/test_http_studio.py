import json
from support.http import CompanyCase
from legacy_fixture import legacy_film_fixture


class HttpStudioTests(CompanyCase):
    """Historical plan/review regressions, separate from the retired HTTP contract."""

    def setUp(self):
        legacy_film_fixture(self, http=True)
        super().setUp()

    def test_cancel_job_and_plan_http_require_owner_and_current_revision(self):
        _, _, root = self.owner.create_company('Hủy kế hoạch', 'liem_movie_v1')
        company = root.rsplit('/', 1)[1]
        store = self.server.store
        owner = store.check_credentials('owner@example.com', 'a long test password')
        plan = store.create_studio_plan(owner, company, 'Phim', 'Một phút', film_sync=False)
        with store.connect() as db:
            job = db.execute("SELECT * FROM workflow_jobs WHERE plan_id=? AND node_key='brief'", (plan,)).fetchone()
        route = root + '/workflow/jobs/' + job['id'] + '/studio/cancel'
        visitor = self.visitor('cancel-outsider@movie.test')
        self.assertEqual(visitor.post(route, revision='1')[0], 404)
        self.assertEqual(self.owner.post(route, revision='2')[0], 400)
        self.assertEqual(self.owner.post(route, revision='1', csrf='bad')[0], 403)
        self.assertEqual(self.owner.post(route, revision='1')[0], 200)
        self.assertEqual(store.workflow_job(owner, company, job['id'])[0]['status'], 'cancelled')
        self.assertEqual(self.owner.post(root + '/studio/cancel', plan_id=plan, revision='1')[0], 200)
        self.assertEqual(self.owner.post(root + '/studio/cancel', plan_id=plan, revision='1')[0], 400)
    def test_input_review_requires_owner_or_admin_and_current_fingerprint(self):
        from unittest.mock import patch
        from ai_neo.workers.jobs import workflow_once
        _, _, root = self.owner.create_company('Đầu vào lớn', 'liem_movie_v1')
        company = root.rsplit('/', 1)[1]
        store = self.server.store
        owner = store.check_credentials('owner@example.com', 'a long test password')
        plan = store.create_studio_plan(owner, company, 'Phim', 'Một phút', film_sync=False)
        model = store.add_model(owner, company, 'Local', 'http://ollama:11434/v1', 'tiny', 'text', '')
        for dept, _ in store.company(owner, company)[1]:
            store.set_department_model(owner, company, dept['id'], model)
        with store.connect() as db:
            job = db.execute("SELECT id FROM workflow_jobs WHERE plan_id=? AND node_key='brief'", (plan,)).fetchone()
            db.execute('UPDATE workflow_jobs SET brief=? WHERE id=?', ('x' * 82_000, job['id']))
        with patch('ai_neo.workers.transport.request_json') as api:
            workflow_once(store)
            api.assert_not_called()
        path = root + '/workflow/jobs/' + job['id']
        status, html, _ = self.owner.request(path)
        self.assertEqual(status, 200)
        self.assertIn('Kiểm tra đầu vào', html)
        self.assertNotIn('do lỗi DNS', html)
        review = store.studio_input_review(owner, company, job['id'])
        fields = dict(revision='1', fingerprint=review['fingerprint'], decision='approved')
        self.assertEqual(self.owner.post(path + '/studio/input-review', **(fields | {'csrf':'bad'}))[0], 403)
        self.assertEqual(self.owner.post(path + '/studio/input-review', **(fields | {'fingerprint':'wrong'}))[0], 400)
        outsider = self.visitor('outside-input@movie.test')
        self.assertEqual(outsider.post(path + '/studio/input-review', **fields)[0], 404)
        admin = self.visitor('admin-input@movie.test')
        admin_id = store.check_credentials('admin-input@movie.test', 'a long test password')
        with store.connect() as db:
            db.execute("UPDATE users SET role='admin' WHERE id=?", (admin_id,))
        status, admin_html, _ = admin.request('/admin/users')
        self.assertEqual(status, 200)
        self.assertIn('Yêu cầu mở rộng đầu vào', admin_html)
        admin_path = '/admin/studio-input-reviews/' + job['id'] + '/decide'
        self.assertEqual(admin.post(admin_path, company_id=company, **(fields | {'csrf':'bad'}))[0], 403)
        status, html, _ = admin.post(admin_path, company_id=company, **fields)
        self.assertEqual(status, 200, html[:1200])
        self.assertEqual(store.workflow_job(owner, company, job['id'])[0]['status'], 'queued')
        self.assertEqual(self.owner.post(path + '/studio/input-review', **fields)[0], 400)

    def test_review_sync_button_and_retry_require_owner_csrf_and_current_revision(self):
        from uuid import uuid4
        from unittest.mock import patch
        _,_,root=self.owner.create_company('Duyệt một lần','liem_movie_v1')
        cid=root.rsplit('/',1)[1]
        owner=self.server.store.check_credentials('owner@example.com','a long test password')
        store=self.server.store
        plan=store.create_studio_plan(owner,cid,'Samurai','Một phút',episode='1')
        with store.connect() as db:
            job=db.execute("SELECT * FROM workflow_jobs WHERE plan_id=? AND node_key='episode'",(plan,)).fetchone()
            db.execute("UPDATE workflow_jobs SET status='review',result_text='Kịch bản đã xem' WHERE id=?",(job['id'],))
            run=str(uuid4())
            db.execute("""INSERT INTO workflow_runs(id,job_id,step_id,agent_id,result_text,input_revision,review_decision)
                VALUES(?,?,?,?,?,1,'pending')""",(run,job['id'],job['step_id'],job['agent_id'],'Kịch bản đã xem'))
        path=f"{root}/workflow/jobs/{job['id']}"
        with patch('ai_neo.film_mcp.call_tool') as remote:
            self.assertEqual(self.owner.post(path+'/approve',run_id=run)[0],200)
            status,html,_=self.owner.request(path+'?office_popup=1')
            self.assertEqual(status,200)
            self.assertIn('Đồng bộ duyệt Film Studio',html)
            self.assertIn('Đồng bộ duyệt sang Film Studio',html)
            self.assertEqual(self.owner.post(path+'/studio/sync-review',revision='1',csrf='bad')[0],403)
            self.assertEqual(self.owner.post(path+'/studio/sync-review',revision='2')[0],400)
            self.assertEqual(self.owner.post(path+'/studio/sync-review',revision='1')[0],200)
            remote.assert_not_called()
        other=self.visitor('other-sync@user.test')
        self.assertEqual(other.post(path+'/studio/sync-review',revision='1')[0],404)

    def test_liem_movie_plan_routes_reviews_policy_and_private_usage(self):
        status, _, root = self.owner.create_company('Liêm Movie', 'liem_movie_v1')
        self.assertEqual(status,200)
        company = root.rsplit('/',1)[1]
        page = root + '/studio'
        self.assertEqual(self.owner.request(page)[0],200)
        status, html, _ = self.owner.post(page+'/plans',title='Phim thử',brief='Brief samurai một phút',project_id='project-film',
            episode='1',shot_group='A',shot='S1',text='0',image='0',video='0',post='0',reserve='0',max_attempts='2')
        self.assertEqual(status,200)
        self.assertIn('Phim thử',html)
        self.assertIn('Tạo / liên kết lại dự án', html)
        owner = self.server.store.check_credentials('owner@example.com','a long test password')
        data = self.server.store.studio_dashboard(owner,company)
        plan_id = data['plans'][0]['id']
        self.assertEqual(self.owner.post(page+'/film-project', plan_id=plan_id)[0], 200)
        self.assertEqual(self.owner.post(page+'/film-project', plan_id=plan_id, csrf='invalid')[0], 403)
        job = next(j for j in data['jobs'] if j['node_key']=='brief')
        model = self.server.store.add_model(owner,company,'Local','http://ollama:11434/v1','tiny','text','')
        department = self.server.store.company(owner,company)[1][0][0]
        self.server.store.set_department_model(owner,company,department['id'],model)
        self.assertEqual(self.owner.post(page+'/policy',project_id='project-film',mode='manual',episode='1',shot_group='A',shot='S1')[0],200)
        self.assertEqual(self.server.store.claim_workflow_job()['id'],job['id'])
        self.server.store.finish_workflow_job(job['id'],'Bản nháp chờ duyệt')
        path = root+'/workflow/jobs/'+job['id']
        status,html,_ = self.owner.request(path)
        self.assertEqual(status,200)
        self.assertIn('Từ chối và dừng',html)
        _,runs = self.server.store.workflow_job(owner,company,job['id'])
        self.assertEqual(self.owner.post(path+'/decline',run_id=runs[-1]['id'],feedback='Chưa phù hợp')[0],200)
        self.assertEqual(self.server.store.workflow_job(owner,company,job['id'])[0]['status'],'rejected')
        self.assertEqual(self.owner.post(root+'/models/'+model+'/pricing',input_cost='0',output_cost='0',confirmed='1')[0],200)
        self.assertEqual(self.owner.request(root+'/insights')[0],200)
        outsider=self.visitor('outside@movie.test')
        self.assertEqual(outsider.request(page)[0],404)
        self.assertEqual(outsider.post(page+'/film-project',plan_id=plan_id)[0],404)
        self.assertEqual(outsider.post(page+'/policy',project_id='project-film',mode='auto')[0],404)
        self.assertEqual(outsider.request(root+'/insights')[0],404)

    def test_plan_edit_blank_limits_and_single_workflow_http(self):
        _, _, root = self.owner.create_company('Phim mới', 'liem_movie_v1')
        self.assertEqual(self.owner.request(root+'/workflow')[2], self.base+root+'/studio')
        self.assertEqual(self.owner.post(root+'/workflow/jobs',title='Không tạo lặp',brief='Brief')[0],400)
        self.assertEqual(self.owner.post(root+'/workflow/steps',name='Sai luồng',kind='custom')[0],400)
        status,html,_=self.owner.post(root+'/studio/plans',title='Tên ban đầu',brief='Kịch bản gốc',
                                    text='',image='',video='',post='',reserve='',max_attempts='2')
        self.assertEqual(status,200)
        self.assertIn('Sửa kế hoạch / tên phim',html)
        self.assertIn('Gợi ý kinh phí',html)
        self.assertEqual(self.owner.request('/static/studio.js')[0],200)
        company=root.rsplit('/',1)[-1]
        with self.server.store.connect() as db:
            plan=db.execute('SELECT * FROM studio_plans WHERE company_id=?',(company,)).fetchone()
        self.assertTrue(all(v is None for v in json.loads(plan['budgets']).values()))
        status,html,_=self.owner.post(root+'/studio/edit',plan_id=plan['id'],revision='1',
                                    title='Tên phim đã sửa',brief='Kịch bản sửa',episode='T1')
        self.assertEqual(status,200)
        self.assertIn('Tên phim đã sửa',html)
        with self.server.store.connect() as db:
            rows=db.execute('SELECT title,brief,input_revision FROM workflow_jobs WHERE plan_id=?',(plan['id'],)).fetchall()
        self.assertEqual(len(rows),11)
        self.assertTrue(all('Tên phim đã sửa' in r['title'] and r['input_revision']==2 for r in rows))
        self.assertEqual(self.owner.post(root+'/studio/edit',plan_id=plan['id'],revision='1',title='Stale',brief='Old')[0],400)
        _,html,custom=self.owner.create_company('Thiết kế sản phẩm','empty')
        self.assertIn('Workflow custom',html)
        self.assertNotIn('Kế hoạch phim · Liêm Movie',html)
        self.assertEqual(self.owner.request(custom+'/studio')[2],self.base+custom+'/workflow')
        self.assertEqual(self.owner.post(custom+'/studio/setup')[0],400)
        self.assertEqual(self.owner.post(custom+'/studio/plans',title='Wrong',brief='Wrong',max_attempts='2')[0],400)
        status,html,_=self.owner.post(custom+'/workflow/steps',name='Gửi thiết kế',kind='custom')
        self.assertEqual(status,200)
        self.assertIn('Gửi thiết kế',html)
