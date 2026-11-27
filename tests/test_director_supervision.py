import json
from uuid import uuid4
from unittest.mock import Mock
from ai_neo.agent_chat import respond_to_agent
from ai_neo.office_economy.supervision import supervision_intent
from support.studio import StudioPipelineCase


class DirectorSupervisionTests(StudioPipelineCase):
    def test_urgent_project_is_claimed_first_without_touching_other_projects(self):
        other = self.store.create_studio_plan(self.owner,self.company,'Phi thuyền','Phim mới','project-B',film_sync=False)
        with self.store.connect() as c:
            director = c.execute("SELECT id FROM agents WHERE company_id=? AND studio_key='studio_director'",(self.company,)).fetchone()[0]
            target = c.execute("SELECT id FROM workflow_jobs WHERE plan_id=? AND node_key='brief'",(other,)).fetchone()[0]
        result = respond_to_agent(self.store,self.owner,self.company,director,'Hối thúc nhân viên phim Phi thuyền',str(uuid4()))
        self.assertEqual(result['supervision']['urged'],1)
        self.assertEqual(self.store.claim_workflow_job()['id'],target)
        with self.store.connect() as c:
            self.assertEqual(c.execute('SELECT COUNT(*) FROM studio_urged_jobs').fetchone()[0],0)

    def test_director_delegates_review_reports_failure_and_is_idempotent(self):
        with self.store.connect() as c:
            director = c.execute("SELECT id FROM agents WHERE company_id=? AND studio_key='studio_director'", (self.company,)).fetchone()[0]
            job = c.execute("SELECT * FROM workflow_jobs WHERE plan_id=? AND node_key='characters'", (self.plan,)).fetchone()
            plan = c.execute('SELECT * FROM studio_plans WHERE id=?', (self.plan,)).fetchone()
            self.store._film_enqueue(c, plan, 'media', {'node':'characters','route':'seedream'}, job=job)
            op_id = c.execute("SELECT id FROM studio_film_operations WHERE job_id=? AND kind='media'", (job['id'],)).fetchone()[0]
            purchase_id = str(uuid4())
            c.execute('''INSERT INTO billing_image_purchases
                (id,user_id,company_id,project_id,request_key,request_hash,op_id,model,sale_usd,provider_usd,
                 exchange_vnd,credits,admin_exempt,price_revision,status,remote_job_id)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,'released',?)''',
                (purchase_id,self.owner,self.company,'remote-project','C03:4','hash',op_id,'seedream',19000,19000,25000,0,1,1,'image-c03'))
            progress = {'workflow':'characters_v2','entries':[
                {'code':'C01','name':'Một','state':'review','attempt':1},
                {'code':'C03','name':'Albert Einstein','state':'failed','attempt':4,
                 'purchase_id':purchase_id,'remote_job_id':'image-c03',
                 'prompt':'Minh họa nhân vật Einstein trong phim lượng tử.', 'history':[], 'feedback':[],
                 'error':'BytePlus HTTP 400: The request failed because the input text may be related to copyright restrictions Request id: test-receipt'}]}
            c.execute("UPDATE workflow_jobs SET status='waiting_tool' WHERE id=?", (job['id'],))
            c.execute("UPDATE studio_film_operations SET progress_json=?,status='waiting_review',next_at=123 WHERE job_id=?", (json.dumps(progress),job['id']))
        request_id = str(uuid4())
        question = 'Kiểm tra và hối thúc nhân viên trong phim Samurai'
        api = Mock(side_effect=AssertionError('director supervision must not depend on model'))
        result = respond_to_agent(self.store,self.owner,self.company,director,question,request_id,request=api)
        replay = respond_to_agent(self.store,self.owner,self.company,director,question,request_id,request=api)
        self.assertEqual(result,replay)
        self.assertEqual(len(result['supervision']['delegated']),2)
        self.assertIn('Phó giám đốc sửa prompt BytePlus',result['answer'])
        self.assertIn('C03',result['answer'])
        with self.store.connect() as c:
            policy = c.execute('SELECT * FROM studio_character_policy WHERE job_id=?', (job['id'],)).fetchone()
            op = c.execute('SELECT * FROM studio_film_operations WHERE job_id=?', (job['id'],)).fetchone()
            self.assertEqual(policy['reviewer'],'manager')
            self.assertEqual(policy['max_revisions'],0)
            self.assertEqual(op['next_at'],0)
            self.assertEqual(op['status'],'queued')
            updated = json.loads(op['progress_json'])
            self.assertEqual(updated['entries'][0],progress['entries'][0])
            self.assertEqual(updated['entries'][1]['state'],'repair_pending')
            self.assertEqual(updated['entries'][1]['error'],progress['entries'][1]['error'])
            self.assertEqual(c.execute("SELECT COUNT(*) FROM office_mail WHERE kind='director_workflow'").fetchone()[0],1)
        api.assert_not_called()

    def test_director_does_not_retry_uncertain_and_negative_is_not_an_action(self):
        self.assertFalse(supervision_intent('Đừng kiểm tra công việc nhân viên'))
        self.assertFalse(supervision_intent('Nếu kiểm tra workflow thì sao?'))
        with self.store.connect() as c:
            director = c.execute("SELECT id FROM agents WHERE company_id=? AND studio_key='studio_director'",(self.company,)).fetchone()[0]
            job = c.execute("SELECT * FROM workflow_jobs WHERE plan_id=? AND node_key='characters'",(self.plan,)).fetchone()
            plan = c.execute('SELECT * FROM studio_plans WHERE id=?',(self.plan,)).fetchone()
            self.store._film_enqueue(c,plan,'media',{'node':'characters'},job=job)
            c.execute("UPDATE workflow_jobs SET status='waiting_tool',error_text='Chưa rõ kết quả' WHERE id=?",(job['id'],))
            c.execute("UPDATE studio_film_operations SET status='uncertain',next_at=123 WHERE job_id=?",(job['id'],))
        result=respond_to_agent(self.store,self.owner,self.company,director,'Kiểm tra công việc nhân viên',str(uuid4()))
        self.assertIn('Chưa rõ kết quả',result['answer'])
        with self.store.connect() as c:
            self.assertEqual(tuple(c.execute('SELECT status,next_at FROM studio_film_operations WHERE job_id=?',(job['id'],)).fetchone()),('uncertain',123))

    def test_director_does_not_repair_failed_image_without_released_receipt(self):
        with self.store.connect() as c:
            director = c.execute("SELECT id FROM agents WHERE company_id=? AND studio_key='studio_director'",(self.company,)).fetchone()[0]
            job = c.execute("SELECT * FROM workflow_jobs WHERE plan_id=? AND node_key='characters'",(self.plan,)).fetchone()
            plan = c.execute('SELECT * FROM studio_plans WHERE id=?',(self.plan,)).fetchone()
            self.store._film_enqueue(c,plan,'media',{'node':'characters','route':'seedream'},job=job)
            progress = {'workflow':'characters_v2','entries':[{'code':'C03','name':'Nhân vật',
                'state':'failed','attempt':1,'remote_job_id':'unsettled','purchase_id':'missing',
                'error':'BytePlus HTTP 400: copyright restrictions'}]}
            c.execute("UPDATE workflow_jobs SET status='waiting_tool' WHERE id=?",(job['id'],))
            c.execute("UPDATE studio_film_operations SET status='waiting_review',progress_json=? WHERE job_id=?",
                      (json.dumps(progress),job['id']))
        result = respond_to_agent(self.store,self.owner,self.company,director,'Kiểm tra công việc nhân viên',str(uuid4()))
        self.assertIn('copyright restrictions',result['answer'])
        with self.store.connect() as c:
            op = c.execute("SELECT status,progress_json FROM studio_film_operations WHERE job_id=?",(job['id'],)).fetchone()
            self.assertEqual(op['status'],'waiting_review')
            self.assertEqual(json.loads(op['progress_json']),progress)

    def test_unknown_project_never_prioritizes_other_projects(self):
        with self.store.connect() as c:
            director = c.execute("SELECT id FROM agents WHERE company_id=? AND studio_key='studio_director'",(self.company,)).fetchone()[0]
        result = respond_to_agent(self.store,self.owner,self.company,director,'Hối thúc nhân viên phim Không Tồn Tại',str(uuid4()))
        self.assertIn('chưa xác định được dự án',result['answer'])
        with self.store.connect() as c:
            self.assertEqual(c.execute('SELECT COUNT(*) FROM studio_urged_jobs').fetchone()[0],0)
