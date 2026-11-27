from unittest.mock import patch
from ai_neo.store import Store, NotFound
from ai_neo.model_registry.rollouts import apply_requested_rollouts
from ai_neo.store.openrouter_plan import DEPARTMENT_MODELS, PLAN_MODELS
from ai_neo.model_pricing import ROUTER_ENDPOINT
from ai_neo.workers.models import model_token
from support.http import CompanyCase


class ModelCatalogTests(CompanyCase):
    def setUp(self):
        super().setUp()
        self.admin,self.admin_id,self.owner_id=self.quota_admin()
        _,_,self.root=self.owner.create_company('Catalog studio','liem_movie_v1')
        self.company=self.root.rsplit('/',1)[-1]
        self.store=self.server.store
        self.item=next(i for i in self.store.model_catalog() if i['model_name']=='qwen/qwen3.7-flash')

    def test_admin_catalog_edit_persists_and_users_cannot_edit(self):
        fields=dict(self.item, image_unit_cost='', input_cost='.04', output_cost='.16',available='1',requires_key='1',pricing_confirmed='1')
        endpoint='/admin/models/'+self.item['id']
        self.assertEqual(self.owner.request('/admin/models')[0],404)
        self.assertEqual(self.owner.post(endpoint,**fields)[0],404)
        self.admin.request('/admin/models')
        self.assertEqual(self.admin.post(endpoint,**dict(fields,csrf='bad'))[0],403)
        self.assertEqual(self.admin.post(endpoint,**fields)[0],200)
        self.assertEqual(self.admin.post(endpoint,**fields)[0],400)  # stale version
        stored=next(i for i in Store(self.store.path).model_catalog() if i['id']==self.item['id'])
        self.assertEqual(stored['input_cost'],.04)
        self.assertEqual(stored['source'],'catalog_manual')
        self.assertNotIn('api_key',stored)

    def test_key_guide_is_shown_and_company_cannot_add_arbitrary_model(self):
        status,html,_=self.owner.request(self.root+'/settings')
        self.assertEqual(status,200)
        self.assertIn('https://openrouter.ai/settings/keys',html)
        self.assertIn('Hướng dẫn đăng ký và lấy API key',html)
        self.assertNotIn('id="model-form"',html)
        self.assertEqual(self.owner.post(self.root+'/models',name='Unapproved',
            base_url='https://example.com/v1',model_name='unknown',modality='text',api_key='own-key')[0],404)
        self.assertEqual(len(self.store.models(self.owner_id,self.company)),0)

    def test_admin_model_requires_safe_key_guide(self):
        fields=dict(self.item,version=self.item['version'],available='1',requires_key='1',
                    pricing_confirmed='1',image_unit_cost='')
        self.assertEqual(self.admin.post('/admin/models/'+self.item['id'],
            **dict(fields,key_url='javascript:alert(1)'))[0],400)
        self.assertEqual(self.admin.post('/admin/models/'+self.item['id'],
            **dict(fields,key_url='https://openrouter.ai/settings/keys'))[0],200)

    def test_company_installs_without_key_and_activates_only_with_its_own_key(self):
        endpoint=self.root+'/models/catalog/'+self.item['id']
        status,html,_=self.owner.post(endpoint)
        self.assertEqual(status,200)
        model=dict(self.store.models(self.owner_id,self.company)[0])
        self.assertEqual((model['api_key'],model['secret_env'],model['enabled']),('','',0))
        with patch.dict('os.environ',{'OPENROUTER_API_KEY':'admin-global-key'}):
            self.assertEqual(self.owner.post(endpoint,enabled='1')[0],400)
        with patch('ai_neo.workers.transport.request_json') as api:
            status,html,_=self.owner.post(endpoint,api_key='company-secret',enabled='1')
            api.assert_not_called()
        self.assertEqual(status,200);self.assertNotIn('company-secret',html)
        self.assertEqual(self.store.models(self.owner_id,self.company)[0]['enabled'],1)
        second=self.store.create_company(self.owner_id,'Second','liem_movie_v1')
        mid=self.store.install_catalog_model(self.owner_id,second,self.item['id'])
        self.assertEqual(self.store.models(self.owner_id,second)[0]['api_key'],'')
        outsider=self.visitor('catalog-outsider@test.local')
        self.assertEqual(outsider.post(endpoint,api_key='bad',enabled='1')[0],404)
        self.assertEqual(self.owner.post(self.root+'/models/'+mid+'/activation',enabled='1')[0],404)

    def test_removing_required_key_disables_model_and_legacy_user_env_is_not_inherited(self):
        mid=self.store.install_catalog_model(self.owner_id,self.company,self.item['id'],'own-key',True)
        self.store.update_model_credentials(self.owner_id,self.company,mid,'clear')
        self.assertEqual(self.store.models(self.owner_id,self.company)[0]['enabled'],0)
        with self.store.connect() as c:
            c.execute("UPDATE model_connections SET secret_env='OPENROUTER_API_KEY',enabled=1 WHERE id=?",(mid,))
        reopened=Store(self.store.path)
        row=reopened.models(self.owner_id,self.company)[0]
        self.assertEqual((row['secret_env'],row['api_key'],row['enabled']),('','',0))

    def test_disabled_assignment_never_claims_model_call_and_reenable_resumes(self):
        mid=self.store.install_catalog_model(self.owner_id,self.company,self.item['id'],'company-key',True)
        for d,_ in self.store.company(self.owner_id,self.company)[1]:
            self.store.set_department_model(self.owner_id,self.company,d['id'],mid)
        self.store.create_studio_plan(self.owner_id,self.company,'Film','Một phim ngắn')
        self.store.set_model_enabled(self.owner_id,self.company,mid,False)
        self.assertIsNone(self.store.claim_workflow_job())
        with self.assertRaises(RuntimeError):model_token(dict(self.store.models(self.owner_id,self.company)[0]))
        self.store.set_model_enabled(self.owner_id,self.company,mid,True)
        job=self.store.claim_workflow_job()
        self.assertEqual(job['model_id'],mid)
        # Already claimed requests retain the accepted model snapshot.
        self.store.set_model_enabled(self.owner_id,self.company,mid,False)
        self.assertEqual(model_token(job),'company-key')

    def test_prepare_plan_with_no_key_does_not_borrow_another_company_key(self):
        other=self.store.create_company(self.owner_id,'Another','liem_movie_v1')
        self.store.add_model(self.owner_id,other,'Free',ROUTER_ENDPOINT,'openrouter/free','text','',api_key='other-key')
        self.assertEqual(self.owner.post(self.root+'/models/openrouter-plan')[0],200)
        rows=self.store.models(self.owner_id,self.company)
        self.assertEqual(len(rows),len(PLAN_MODELS))
        self.assertTrue(all(not r['enabled'] and not r['api_key'] and not r['secret_env'] for r in rows))
        self.assertTrue(all(not d['model_id'] for d,_ in self.store.company(self.owner_id,self.company)[1]))

    def test_requested_deployment_assigns_six_rooms_once_and_keeps_other_company(self):
        self.store.add_model(self.owner_id,self.company,'Existing key',ROUTER_ENDPOINT,'openrouter/free','text','',api_key='own-key')
        wrong=self.store.add_model(self.owner_id,self.company,'Legacy image','https://generativelanguage.googleapis.com/v1beta','gemini-3.1-flash-lite-image','image','',api_key='image-key')
        right=self.store.add_model(self.owner_id,self.company,'Correct image','https://generativelanguage.googleapis.com/v1beta','gemini-3.1-flash-lite-image','image','',api_key='image-key')
        with self.store.connect() as c:
            c.execute("UPDATE model_connections SET model_name='gemini-3.1-flash-lite' WHERE id=?",(wrong,))
            c.execute("UPDATE departments SET model_id=? WHERE company_id=? AND name='Mỹ thuật'",(wrong,self.company))
        other=self.store.create_company(self.owner_id,'Untouched','liem_movie_v1')
        with patch('ai_neo.model_registry.rollouts.REQUESTED_COMPANY',self.company),patch('ai_neo.workers.transport.request_json') as api:
            apply_requested_rollouts(self.store)
            api.assert_not_called()
            with self.store.connect() as c:
                rows=c.execute('SELECT d.name,m.model_name,d.model_id FROM departments d JOIN model_connections m ON m.id=d.model_id WHERE d.company_id=?',(self.company,)).fetchall()
            self.assertEqual(len(rows),6)
            for r in rows:
                self.assertEqual(r['model_name'],DEPARTMENT_MODELS.get(r['name'],'gemini-3.1-flash-lite-image'))
            self.assertEqual(next(r['model_id'] for r in rows if r['name']=='Mỹ thuật'),right)
            dept=self.store.company(self.owner_id,self.company)[1][0][0]
            self.store.set_department_model(self.owner_id,self.company,dept['id'],'')
            apply_requested_rollouts(self.store)
            self.assertIsNone(self.store.company(self.owner_id,self.company)[1][0][0]['model_id'])
        self.assertEqual(len(self.store.models(self.owner_id,other)),0)

    def test_prompt_migration_keeps_roles_custom_text_history_and_pinned_skill(self):
        data=self.store.department_skills(self.owner_id,self.company)
        with self.store.connect() as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM agents WHERE company_id=? AND prompt<>''",(self.company,)).fetchone()[0],0)
            self.assertEqual(c.execute('SELECT COUNT(*) FROM agent_prompt_archive WHERE company_id=?',(self.company,)).fetchone()[0],11)
            agent=c.execute("SELECT id FROM agents WHERE company_id=? AND studio_key='An'",(self.company,)).fetchone()[0]
        art=next(d['content'] for d in data['departments'] if d['name']=='Mỹ thuật')
        self.assertEqual(art.count('Mở dự án, kịch bản và ảnh tham chiếu'),1)
        self.assertIn('Thiết kế và tạo ảnh nhân vật',art);self.assertIn('Bối cảnh và đạo cụ',art)
        job=dict(company_id=self.company,agent_id=agent,request_id='request-fixed')
        old=self.store.work_skill(job)
        custom='Luôn ghi riêng danh sách câu hỏi chưa được khách hàng trả lời.'
        with self.store.connect() as c:c.execute('UPDATE agents SET prompt=? WHERE id=?',(custom,agent))
        self.assertEqual(self.store.work_skill(job),old)
        fresh=self.store.work_skill(dict(job,request_id='request-next'))
        self.assertIn(custom,fresh)
        self.assertNotIn(custom,old)
        self.assertIn('Prompt gốc đã hợp nhất',self.owner.request(self.root+'/skills')[1])
