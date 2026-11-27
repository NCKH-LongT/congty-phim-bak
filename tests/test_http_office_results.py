import hashlib
import json
from unittest.mock import patch
from support.http import CompanyCase


class OfficeResultsHTTPTests(CompanyCase):
    def setUp(self):
        super().setUp()
        _,_,self.root=self.owner.create_company('Kết quả phòng ban','liem_movie_v1')
        self.company=self.root.rsplit('/',1)[-1]
        self.store=self.server.store
        with self.store.connect() as c:
            self.uid=c.execute('SELECT owner_id FROM companies WHERE id=?',(self.company,)).fetchone()[0]
        self.plan=self.store.create_studio_plan(self.uid,self.company,'Samurai','Phim 1 phút',film_sync=False)
        self.jobs={j['node_key']:j for j in self.store.studio_dashboard(self.uid,self.company)['jobs']}
        self.job=self.jobs['environment']
        self.detail=self.root+'/workflow/jobs/'+self.job['id']

    def test_department_listing_is_owned_and_contains_workflow_and_office_tasks(self):
        task=self.store.add_task(self.uid,self.company,self.job['agent_id'],'Việc văn phòng')
        self.store.finish_office_task(task,'Kết quả <script>alert(1)</script>')
        status,body,_=self.owner.request(self.root+'/office-results.json')
        self.assertEqual(status,200)
        rows=json.loads(body)['jobs']
        self.assertTrue(any(r['id']==task and r['kind']=='task' and r['department_id'] for r in rows))
        project_row=next(r for r in rows if r['id']==self.job['id'] and r['kind']=='workflow')
        self.assertEqual(project_row['project_id'],self.plan)
        self.assertEqual(project_row['project_name'],'Samurai')
        self.assertEqual(next(r for r in rows if r['id']==task)['project_id'],'')
        agent_rows=self.store.agent_workflow_tasks(self.uid,self.company,self.job['agent_id'])
        self.assertEqual(next(r for r in agent_rows if r['id']==self.job['id'])['project_id'],self.plan)
        stranger=self.visitor('office-results-stranger@test.test')
        self.assertEqual(stranger.request(self.root+'/office-results.json')[0],404)
        self.assertEqual(stranger.request(self.detail+'?office_popup=1')[0],404)
        status,html,_=self.owner.request(self.root+'/tasks/'+task+'?office_popup=1')
        self.assertEqual(status,200)
        self.assertIn('data-office-job-detail="'+task+'"',html)
        self.assertIn('&lt;script&gt;',html)
        self.assertNotIn('<html',html)
        self.assertIn(hashlib.sha256('Kết quả <script>alert(1)</script>'.encode()).hexdigest(),html)
        self.assertIn('/revise',html)

    def test_workflow_fragment_has_png_preview_and_normal_review_controls(self):
        with self.store.connect() as c:
            c.execute("UPDATE workflow_jobs SET status='review',result_text=? WHERE id=?",(
                'Bàn giao từ nguồn ngoài\n'+json.dumps(dict(files=[dict(url='https://media.test/B01.png',kind='png',asset_id='B01',version=1)])),self.job['id']))
        status,html,_=self.owner.request(self.detail+'?office_popup=1')
        self.assertEqual(status,200)
        self.assertIn('data-office-job-detail="'+self.job['id']+'"',html)
        self.assertIn('src="https://media.test/B01.png"',html)
        self.assertIn('/approve',html)
        self.assertNotIn('<html',html)
        self.assertIn('<html',self.owner.request(self.detail)[1])
        status,office,_=self.owner.request(self.root)
        self.assertEqual(status,200)
        self.assertIn('id="office-results-dialog"',office)
        self.assertIn('data-results-projects role="tablist"',office)
        self.assertIn('data-open-work-results="agent"',office)
        for asset in ('/static/office/work-results.js','/static/styles/office-results.css','/static/studio-answers.js'):
            self.assertEqual(self.owner.request(asset)[0],200)

    def test_future_project_auto_review_does_not_approve_current_result(self):
        other=self.store.create_studio_plan(self.uid,self.company,'Phim khác','Một phim khác',film_sync=False)
        with self.store.connect() as c:
            c.execute("UPDATE workflow_jobs SET status='review',result_text='Đang chờ' WHERE id=?",(self.job['id'],))
        endpoint=self.detail+'/studio/future-review'
        fields=dict(revision='1',mode='auto')
        self.assertEqual(self.owner.request(endpoint,fields)[0],403)
        self.assertEqual(self.visitor('future-review-stranger@test.test').post(endpoint,**fields)[0],404)
        self.assertEqual(self.owner.post(endpoint,**(fields|dict(revision='2')))[0],400)
        self.assertEqual(self.owner.post(endpoint,**fields)[0],200)
        with self.store.connect() as c:
            current=c.execute('SELECT * FROM workflow_jobs WHERE id=?',(self.job['id'],)).fetchone()
            future=c.execute("SELECT * FROM workflow_jobs WHERE plan_id=? AND node_key='story'",(self.plan,)).fetchone()
            unrelated=c.execute("SELECT * FROM workflow_jobs WHERE plan_id=? AND node_key='story'",(other,)).fetchone()
            self.assertEqual(current['status'],'review')
            self.assertEqual(self.store._workflow_review_mode(c,future),'auto')
            self.assertEqual(self.store._workflow_review_mode(c,unrelated),'manual')
        self.assertIn('Tự duyệt các lần sau',self.owner.request(self.detail)[1])
        self.assertEqual(self.owner.post(endpoint,revision='1',mode='manual')[0],200)
        with self.store.connect() as c:
            future=c.execute("SELECT * FROM workflow_jobs WHERE plan_id=? AND node_key='story'",(self.plan,)).fetchone()
            self.assertEqual(self.store._workflow_review_mode(c,future),'manual')

    def test_catalog_decision_is_scoped_csrf_protected_versioned_and_only_queued(self):
        document='B01 | Núi <script>'
        digest=hashlib.sha256(document.encode()).hexdigest()
        with self.store.connect() as c:
            plan=c.execute('SELECT * FROM studio_plans WHERE id=?',(self.plan,)).fetchone()
            self.store._film_enqueue(c,plan,'media',dict(route='department_image'),job=self.job)
            op=c.execute("SELECT id FROM studio_film_operations WHERE job_id=? AND kind='media'",(self.job['id'],)).fetchone()[0]
            c.execute("UPDATE studio_film_operations SET status='waiting_review' WHERE id=?",(op,))
            c.execute("UPDATE workflow_jobs SET status='waiting_tool' WHERE id=?",(self.job['id'],))
            c.execute("INSERT INTO studio_catalog_drafts(op_id,document,digest,entries_json,state) VALUES(?,?,?,'[]','review')",(op,document,digest))
        status,html,_=self.owner.request(self.detail+'?office_popup=1')
        self.assertEqual(status,200)
        self.assertIn('Duyệt danh mục B/P',html)
        self.assertIn('&lt;script&gt;',html)
        endpoint=self.detail+'/catalog/decision'
        fields=dict(revision='1',digest=digest,decision='approve')
        self.assertEqual(self.owner.request(endpoint,fields)[0],403)
        self.assertEqual(self.visitor('catalog-stranger@test.test').post(endpoint,**fields)[0],404)
        self.assertEqual(self.owner.post(endpoint,**(fields|dict(digest='outdated')))[0],400)
        self.assertEqual(self.owner.post(endpoint,**(fields|dict(revision='2')))[0],404)
        with patch('ai_neo.film_mcp.call_tool') as remote,patch('ai_neo.workers.transport.request_json') as model:
            self.assertEqual(self.owner.post(endpoint,**fields)[0],200)
            remote.assert_not_called();model.assert_not_called()
        draft=self.store.catalog_work(self.uid,self.company,self.job['id'])
        self.assertEqual((draft['state'],draft['reviewer']),('approving','user'))
        self.assertEqual(self.owner.post(endpoint,**fields)[0],400)

    def test_retry_failed_scenery_requires_csrf_owner_exact_snapshot_and_cost_consent(self):
        with self.store.connect() as c:
            plan=c.execute('SELECT * FROM studio_plans WHERE id=?',(self.plan,)).fetchone()
            self.store._film_enqueue(c,plan,'media',dict(route='department_image'),job=self.job)
            progress=dict(entries=[dict(code='B01',state='generating',prompt='Núi')],image_unit_cost=.05,estimatedCostUsd=.05)
            c.execute("UPDATE studio_plans SET film_sync_enabled=1 WHERE id=?",(self.plan,))
            c.execute("UPDATE studio_film_operations SET status='uncertain',progress_json=?,reserved_usd=.05,cost_category='image' WHERE job_id=?",(json.dumps(progress),self.job['id']))
            c.execute("UPDATE workflow_jobs SET status='waiting_tool' WHERE id=?",(self.job['id'],))
        work=self.store.scenery_work(self.uid,self.company,self.job['id'])
        fields=dict(revision='1',digest=work['digest'],code='B01',accept_cost='1')
        endpoint=self.detail+'/scenery/retry'
        status,html,_=self.owner.request(self.detail+'?office_popup=1')
        self.assertEqual(status,200)
        self.assertIn('Tạo lại B01',html)
        self.assertIn('tổng bộ ảnh $0.1',html)
        self.assertEqual(self.owner.request(endpoint,fields)[0],403)
        self.assertEqual(self.visitor('scenery-stranger@test.test').post(endpoint,**fields)[0],404)
        self.assertEqual(self.owner.post(endpoint,**(fields|dict(accept_cost='')))[0],400)
        self.assertEqual(self.owner.post(endpoint,**(fields|dict(digest='stale')))[0],400)
        self.assertEqual(self.owner.post(endpoint,**(fields|dict(revision='2')))[0],404)
        with patch('ai_neo.workers.transport.request_json') as model:
            self.assertEqual(self.owner.post(endpoint,**fields)[0],200)
            model.assert_not_called()
        self.assertEqual(self.owner.post(endpoint,**fields)[0],400)
        self.assertEqual(self.store.scenery_work(self.uid,self.company,self.job['id'])['reserved_usd'],.1)
