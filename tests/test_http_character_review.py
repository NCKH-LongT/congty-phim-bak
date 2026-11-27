import json
from unittest.mock import patch
from support.http import CompanyCase


class CharacterReviewHTTPTests(CompanyCase):
    def setUp(self):
        super().setUp()
        _,_,self.root=self.owner.create_company('Ảnh nhân vật','liem_movie_v1')
        self.company=self.root.rsplit('/',1)[-1]
        self.store=self.server.store
        with self.store.connect() as c:
            self.uid=c.execute('SELECT owner_id FROM companies WHERE id=?',(self.company,)).fetchone()[0]
        plan_id=self.store.create_studio_plan(self.uid,self.company,'Kenji','Một samurai',film_sync=False)
        with self.store.connect() as c:
            c.execute("UPDATE studio_plans SET film_sync_enabled=1,film_project_id='remote-project' WHERE id=?",(plan_id,))
            plan=c.execute('SELECT * FROM studio_plans WHERE id=?',(plan_id,)).fetchone()
            self.job=dict(c.execute("SELECT * FROM workflow_jobs WHERE plan_id=? AND node_key='characters'",(plan_id,)).fetchone())
            self.store._film_enqueue(c,plan,'media',dict(node='characters',route='seedream'),job=self.job)
            progress=dict(workflow='characters_v2',entries=[dict(code='C01',name='Kenji <script>',prompt='Áo giáp đỏ',
                attempt=1,state='review',remote_job_id='candidate-1',preview_url='https://media.test/kenji.png',feedback=[],history=[])])
            c.execute("UPDATE studio_film_operations SET progress_json=?,status='waiting_review' WHERE job_id=?",(json.dumps(progress),self.job['id']))
            c.execute("UPDATE workflow_jobs SET status='waiting_tool' WHERE id=?",(self.job['id'],))
        self.detail=self.root+'/workflow/jobs/'+self.job['id']

    def test_preview_policy_feedback_authorization_and_no_inline_provider_calls(self):
        status,html,_=self.owner.request(self.detail)
        self.assertEqual(status,200)
        self.assertIn('src="https://media.test/kenji.png"',html)
        self.assertIn('Kenji &lt;script&gt;',html)
        self.assertIn('Ủy quyền quản lý kiểm ảnh và duyệt',html)
        self.assertIn('Chốt ảnh và tiếp tục',html)
        endpoint=self.detail+'/studio/character-review'
        decision=dict(revision='1',code='C01',candidate_id='candidate-1',decision='changes',feedback='Áo giáp đen')
        self.assertEqual(self.owner.request(endpoint,decision)[0],403)
        stranger=self.visitor('stranger-images@test.test')
        self.assertEqual(stranger.post(endpoint,**decision)[0],404)
        self.assertEqual(self.owner.post(endpoint,**(decision|{'revision':'2'}))[0],400)
        self.assertEqual(self.owner.post(endpoint,**(decision|{'candidate_id':'old'}))[0],400)
        with patch('ai_neo.film_mcp.call_tool') as remote, patch('ai_neo.workers.transport.request_json') as model:
            status,html,_=self.owner.post(self.detail+'/studio/character-policy',revision='1',reviewer='manager',criteria='Đúng áo giáp',max_revisions='1')
            self.assertEqual(status,200)
            status,html,_=self.owner.post(endpoint,**decision)
            self.assertEqual(status,200)
            self.assertIn('Áo giáp đen',html)
            remote.assert_not_called(); model.assert_not_called()
        data=self.store.character_work(self.uid,self.company,self.job['id'])
        self.assertEqual(data['policy']['reviewer'],'manager')
        self.assertEqual(data['progress']['entries'][0]['state'],'changes')
        self.assertEqual(data['history'][0]['candidate_id'],'candidate-1')
        self.assertEqual(self.owner.post(endpoint,**decision)[0],400)

    def test_busy_worker_blocks_policy_or_stale_approval(self):
        with self.store.connect() as c:
            c.execute("UPDATE studio_film_operations SET status='running' WHERE job_id=?",(self.job['id'],))
        status,_,_=self.owner.post(self.detail+'/studio/character-policy',revision='1',reviewer='manager',criteria='Đúng áo giáp',max_revisions='1')
        self.assertEqual(status,400)
        status,_,_=self.owner.post(self.detail+'/studio/character-review',revision='1',code='C01',candidate_id='candidate-1',decision='approve')
        self.assertEqual(status,400)

    def test_provider_rejection_visible_and_does_not_suggest_same_prompt(self):
        with self.store.connect() as c:
            row = c.execute('SELECT progress_json FROM studio_film_operations WHERE job_id=?',(self.job['id'],)).fetchone()
            progress = json.loads(row[0])
            progress['entries'][0].update(state='failed',error='BytePlus copyright restrictions <script>')
            c.execute('UPDATE studio_film_operations SET progress_json=? WHERE job_id=?',(json.dumps(progress),self.job['id']))
        status, html, _ = self.owner.request(self.detail)
        self.assertEqual(status,200)
        self.assertIn('copyright restrictions &lt;script&gt;',html)
        self.assertIn('kiểm tra quyền sử dụng',html)
        self.assertNotIn('Thử tạo lại ảnh theo prompt đã chốt.',html)

    def test_generic_approval_cannot_bypass_remote_image_review(self):
        with self.store.connect() as c:
            c.execute("UPDATE workflow_jobs SET status='review' WHERE id=?",(self.job['id'],))
        status,html,_=self.owner.request(self.detail)
        self.assertEqual(status,200)
        self.assertNotIn('Duyệt và chuyển bước tiếp',html)
        status,html,_=self.owner.post(self.detail+'/approve')
        self.assertEqual(status,400)
        self.assertIn('Duyệt từng ảnh',html)
        self.assertEqual(self.store.workflow_job(self.uid,self.company,self.job['id'])[0]['status'],'review')
