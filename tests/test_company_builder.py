"""A custom company is provisioned only from its owner's reviewed ISO blueprint."""

import json
from unittest.mock import patch

from ai_neo.agent_chat import respond_to_agent
from ai_neo.iso.company_builder import validate_blueprint
from support.http import CompanyCase


def blueprint():
    return {
        'goal':'Tư vấn và giao báo cáo nghiên cứu thị trường cho khách hàng doanh nghiệp.',
        'departments':[
            {'key':'sales','name':'Tư vấn khách hàng',
             'responsibilities':'Tiếp nhận mục tiêu và làm rõ phạm vi báo cáo của khách.',
             'skill':'Hỏi mục tiêu, hạn nộp và tiêu chí thành công. Ghi giả định, xác nhận phạm vi, kiểm tra dữ liệu rồi bàn giao brief có mã.',
             'roles':[{'key':'intake','title':'Chuyên viên tiếp nhận',
                       'responsibilities':'Hỏi yêu cầu, ghi brief và chuyển cho nhóm nghiên cứu.',
                       'agent_name':'An','agent_skill':'Bạn là An, tiếp nhận khách hàng. Hỏi rõ mục tiêu, ghi nguồn và thời hạn, kiểm tra brief trước khi giao nghiên cứu.'}]},
            {'key':'research','name':'Nghiên cứu',
             'responsibilities':'Phân tích nguồn và viết báo cáo có trích dẫn.',
             'skill':'Kiểm tra độ tin cậy dữ liệu, phân tích theo mục tiêu, ghi nguồn và giới hạn, tự rà soát trước khi bàn giao báo cáo.',
             'roles':[{'key':'analyst','title':'Chuyên viên phân tích',
                       'responsibilities':'Phân tích dữ liệu và viết bản nháp báo cáo.',
                       'agent_name':'Bình','agent_skill':'Bạn là Bình, phân tích dữ liệu có dẫn nguồn. Kiểm tra mẫu, nêu giới hạn, viết kết luận và bàn giao bản nháp.'}]},
        ],
        'steps':[
            {'key':'report','name':'Viết báo cáo','role_key':'analyst','kind':'custom',
             'depends_on':['brief'],'review':True,'input':'Brief đã chốt và dữ liệu nguồn',
             'output':'Báo cáo nháp có nguồn và giới hạn','connector_key':'crm'},
            {'key':'brief','name':'Chốt brief','role_key':'intake','kind':'custom',
             'depends_on':[],'review':True,'input':'Yêu cầu ban đầu của khách',
             'output':'Brief có mục tiêu và thời hạn','connector_key':None},
        ],
        'connectors':[{'key':'crm','name':'CRM khách hàng','kind':'oauth',
                       'purpose':'Đọc dữ liệu khách hàng đã cho phép để viết báo cáo.',
                       'needed_from_user':'Admin cần xác nhận tenant, scope đọc và cấp OAuth trong n8n.'}],
    }


class CompanyBuilderTests(CompanyCase):
    def test_iso_discovers_film_tools_only_on_request_without_credentials(self):
        from ai_neo.film_mcp.config import FilmMCPError
        _, _, path = self.owner.create_company('MCP ISO', 'empty')
        company = path.rsplit('/', 1)[-1]
        store = self.server.store
        owner = store.check_credentials('owner@example.com', 'a long test password')
        with store.connect() as db:
            room = db.execute("SELECT id FROM departments WHERE company_id=? AND system_key='iso'", (company,)).fetchone()[0]
            db.execute('''INSERT INTO film_connections(company_id,client_id,access_token,project_id,expires_at)
                VALUES(?,?,?,?,?)''', (company, 'client', 'private-token-value', 'project', 9999999999))
        model = store.add_model(owner, company, 'ISO local', 'http://ollama:11434/v1', 'local-text', 'text', '')
        store.set_department_model(owner, company, room, model)
        iso = store.iso_agent_id(owner, company)
        response = json.dumps({'intent':'answer', 'reply':'Tôi sẽ giải thích.', 'options':[]})
        with patch('ai_neo.film_mcp.config.legacy_film_enabled', return_value=True), \
             patch('ai_neo.workers.social_chat.run_iso_chat', return_value=response) as model_call, \
             patch('ai_neo.film_mcp.client.list_tools', return_value=[{'name':'film_find_projects', 'description':'Tìm phim'}]) as discover:
            respond_to_agent(store, owner, company, iso, 'Xin chào', 'mcp-not-requested')
            discover.assert_not_called()
            respond_to_agent(store, owner, company, iso, 'Cho tôi danh sách công cụ Film Studio', 'mcp-requested-001')
            discover.assert_called_once_with(store, owner, company)
            context = model_call.call_args.args[2][1]['content']
            self.assertIn('film_find_projects', context)
            self.assertNotIn('private-token-value', context)
            discover.side_effect = FilmMCPError('secret diagnostic')
            respond_to_agent(store, owner, company, iso, 'Cho tôi danh sách công cụ MCP Film', 'mcp-failed-00001')
            context = model_call.call_args.args[2][1]['content']
            self.assertIn('Không đọc được danh sách MCP', context)
            self.assertNotIn('secret diagnostic', context)
        with patch('ai_neo.workers.social_chat.run_iso_chat', return_value=response) as model_call, \
             patch('ai_neo.film_mcp.client.list_tools') as discover:
            respond_to_agent(store, owner, company, iso, 'Cho tôi danh sách công cụ MCP Film', 'mcp-retired-0001')
            discover.assert_not_called()
            self.assertIn('đã ngừng hoạt động', model_call.call_args.args[2][1]['content'])

    def test_iso_skill_draft_requires_named_target_and_owner_approval(self):
        _, _, path = self.owner.create_company('Skill ISO', 'empty')
        company = path.rsplit('/', 1)[-1]
        store = self.server.store
        owner = store.check_credentials('owner@example.com', 'a long test password')
        plan_id = store.propose_company_build(owner, company, 'skill-plan-001', blueprint())
        store.decide_company_build(owner, company, plan_id, store.company_builds(owner, company)[0]['spec_hash'], 'apply')
        skills = store.department_skills(owner, company)
        person = skills['agent_skills'][0]
        with store.connect() as db:
            room = db.execute("SELECT id FROM departments WHERE company_id=? AND system_key='iso'", (company,)).fetchone()[0]
        model = store.add_model(owner, company, 'ISO local', 'http://ollama:11434/v1', 'local-text', 'text', '')
        store.set_department_model(owner, company, room, model)
        iso = store.iso_agent_id(owner, company)
        improved = person['content'] + '\n\n## Kiểm tra thực tế\nĐối chiếu đầu ra với dữ liệu và yêu cầu đã duyệt.'
        payload = {'intent':'propose_skill', 'reply':'Đã cập nhật', 'options':[],
                   'skill_proposal': {'kind':'agent', 'id':person['agent_id'], 'base_version':person['version'],
                                      'content':improved, 'summary':'Bổ sung kiểm tra dữ liệu trước khi bàn giao.'}}
        with patch('ai_neo.workers.social_chat.run_iso_chat', return_value=json.dumps(payload)) as model_call:
            hypothetical = respond_to_agent(store, owner, company, iso,
                f"Nếu cải tiến skill của {person['name']} thì sao?", 'skill-iso-hypothetical')
            self.assertIn('Hãy nêu rõ', hypothetical['answer'])
            result = respond_to_agent(store, owner, company, iso,
                f"Hãy cải tiến skill của {person['name']} để kiểm tra dữ liệu", 'skill-iso-draft-01')
            self.assertIn('đề xuất skill', result['answer'].lower())
            context = model_call.call_args.args[2][1]['content']
            catalog = json.loads(context.split(': ', 1)[1])['skills']
            self.assertEqual(next(item for item in catalog if item['id'] == person['agent_id'])['content'], person['content'])
        with store.connect() as db:
            proposal = db.execute("SELECT * FROM skill_improvements WHERE company_id=? AND target_agent_id=?", (company, person['agent_id'])).fetchone()
            self.assertIsNotNone(proposal)
            self.assertEqual(proposal['status'], 'draft')
            self.assertEqual(db.execute('SELECT content FROM agent_skills WHERE agent_id=?', (person['agent_id'],)).fetchone()[0], person['content'])
        from ai_neo.iso.skill_proposals import save, skill_context
        question = f"Hãy cải tiến skill của {person['name']} để kiểm tra dữ liệu"
        _, selected = skill_context(store, owner, company, question)
        self.assertEqual(save(store, owner, company, 'skill-iso-draft-01', question, payload['skill_proposal'], selected), proposal['id'])
        invalid = dict(payload['skill_proposal'], id='foreign-agent')
        with self.assertRaises(ValueError):
            save(store, owner, company, 'skill-iso-invalid-01', question, invalid, selected)
        store.decide_skill_improvement(owner, company, proposal['id'], True)
        with store.connect() as db:
            self.assertEqual(db.execute('SELECT content FROM agent_skills WHERE agent_id=?', (person['agent_id'],)).fetchone()[0], improved)

    def test_iso_assigns_only_explicit_requests_to_company_employees(self):
        _, _, path = self.owner.create_company('Điều phối', 'empty')
        company = path.rsplit('/', 1)[-1]
        store = self.server.store
        owner = store.check_credentials('owner@example.com', 'a long test password')
        plan_id = store.propose_company_build(owner, company, 'assignment-plan', blueprint())
        store.decide_company_build(owner, company, plan_id, store.company_builds(owner, company)[0]['spec_hash'], 'apply')
        with store.connect() as db:
            employee = db.execute("SELECT id FROM agents WHERE company_id=? AND system_key='' LIMIT 1", (company,)).fetchone()[0]
            room = db.execute("SELECT id FROM departments WHERE company_id=? AND system_key='iso'", (company,)).fetchone()[0]
            personal = db.execute('SELECT content FROM agent_skills WHERE agent_id=?', (employee,)).fetchone()[0]
        self.assertIn('## Cách thực hiện', personal)
        model = store.add_model(owner, company, 'ISO local', 'http://ollama:11434/v1', 'local-text', 'text', '')
        store.set_department_model(owner, company, room, model)
        iso = store.iso_agent_id(owner, company)
        payload = {'intent': 'assign_tasks', 'reply': 'Đã giao', 'options': [],
                   'tasks': [{'agent_id': employee, 'title': 'Báo cáo', 'brief': 'Soạn báo cáo thị trường.'}]}
        with patch('ai_neo.workers.social_chat.run_iso_chat', return_value=json.dumps(payload)) as model_call:
            result = respond_to_agent(store, owner, company, iso, 'Hãy giao cho nhân viên viết báo cáo', 'assign-iso-001')
            self.assertEqual(len(result['actions']), 1)
            context = model_call.call_args.args[2][1]['content']
            self.assertIn(employee, context)
            result = respond_to_agent(store, owner, company, iso, 'Nếu giao việc này thì sao?', 'assign-iso-002')
            self.assertEqual(result['actions'], [])
            payload['tasks'][0]['agent_id'] = iso
            model_call.return_value = json.dumps(payload)
            result = respond_to_agent(store, owner, company, iso, 'Hãy giao việc này', 'assign-iso-003')
            self.assertEqual(result['actions'], [])
        with store.connect() as db:
            self.assertEqual(db.execute('SELECT count(*) FROM tasks WHERE company_id=?', (company,)).fetchone()[0], 1)
        status, page, _ = self.owner.request(path + '/settings')
        self.assertEqual(status, 200)
        self.assertIn('person-settings', page)

    def test_three_admin_owned_rooms_and_unconfigured_employee_chat(self):
        _, _, path = self.owner.create_company('Công ty mới', 'empty')
        company = path.rsplit('/', 1)[-1]
        store = self.server.store
        owner = store.check_credentials('owner@example.com', 'a long test password')
        with store.connect() as db:
            rooms = {row['system_key'] for row in db.execute(
                "SELECT system_key FROM departments WHERE company_id=? AND system_key<>''", (company,))}
            self.assertEqual(rooms, {'iso', 'it', 'deputy'})
            admin = db.execute("SELECT id FROM users WHERE role='admin'").fetchone()[0]
        self.assertEqual({item['key'] for item in store.system_skills(admin)}, {'iso', 'it', 'deputy'})
        plan_id = store.propose_company_build(owner, company, 'ready-check', blueprint())
        plan = store.company_builds(owner, company)[0]
        store.decide_company_build(owner, company, plan_id, plan['spec_hash'], 'apply')
        with store.connect() as db:
            employee = db.execute("SELECT id FROM agents WHERE company_id=? AND system_key='' LIMIT 1", (company,)).fetchone()[0]
        with patch('ai_neo.agent_chat.run_social_chat') as model:
            answer = respond_to_agent(store, owner, company, employee, 'Hãy viết báo cáo', 'missing-model')
        model.assert_not_called()
        self.assertIn('chưa có model văn bản', answer['answer'])
        iso_agent = store.iso_agent_id(owner, company)
        with patch('ai_neo.agent_chat.run_social_chat') as model:
            iso_reply = respond_to_agent(store, owner, company, iso_agent, 'Hãy xây công ty này', 'missing-iso-model')
        model.assert_not_called()
        self.assertIn('Phòng ISO chưa có model', iso_reply['answer'])

    def test_employee_asks_another_room_before_owner(self):
        _, _, path = self.owner.create_company('Công ty phối hợp', 'empty')
        company = path.rsplit('/', 1)[-1]
        store = self.server.store
        owner = store.check_credentials('owner@example.com', 'a long test password')
        plan_id = store.propose_company_build(owner, company, 'internal-questions', blueprint())
        store.decide_company_build(owner, company, plan_id, store.company_builds(owner, company)[0]['spec_hash'], 'apply')
        with store.connect() as db:
            source = db.execute('''SELECT a.id FROM agents a JOIN roles r ON r.id=a.role_id
                JOIN departments d ON d.id=r.department_id WHERE a.company_id=? AND d.name='Tư vấn khách hàng' ''',
                (company,)).fetchone()[0]
            target = db.execute("SELECT id FROM departments WHERE company_id=? AND name='Nghiên cứu'", (company,)).fetchone()[0]
            db.execute("INSERT INTO tasks(id,company_id,agent_id,title,brief) VALUES ('parent-brief',?,?,?,?)",
                       (company, source, 'Chốt brief', 'Khách cần báo cáo thị trường.'))
            db.execute("INSERT INTO task_outputs(task_id,status) VALUES ('parent-brief','running')")
        model = store.add_model(owner, company, 'Nghiên cứu local', 'http://ollama:11434/v1', 'local-text', 'text', '')
        store.set_department_model(owner, company, target, model)
        store.finish_office_task('parent-brief', json.dumps({'type':'clarify','department_id':target,
            'question':'Phòng nghiên cứu có dữ liệu thị trường nào đã được kiểm chứng?'}))
        with store.connect() as db:
            link = db.execute("SELECT child_task_id FROM office_internal_questions WHERE parent_task_id='parent-brief'").fetchone()
            self.assertIsNotNone(link)
            self.assertEqual(db.execute("SELECT status FROM task_outputs WHERE task_id='parent-brief'").fetchone()[0], 'waiting_internal')
        store.finish_office_task(link[0], 'Có báo cáo khảo sát quý 3 đã được kiểm chứng.')
        with store.connect() as db:
            self.assertEqual(db.execute("SELECT status FROM task_outputs WHERE task_id='parent-brief'").fetchone()[0], 'queued')
            self.assertIn('quý 3', db.execute("SELECT brief FROM tasks WHERE id='parent-brief'").fetchone()[0])
            self.assertFalse(db.execute("SELECT 1 FROM office_mail WHERE task_id='parent-brief' AND kind='internal_clarification'").fetchone())

    def test_unresolved_internal_question_reaches_owner_once(self):
        _, _, path = self.owner.create_company('Công ty thiếu dữ liệu', 'empty')
        company = path.rsplit('/', 1)[-1]
        store = self.server.store
        owner = store.check_credentials('owner@example.com', 'a long test password')
        plan_id = store.propose_company_build(owner, company, 'unresolved', blueprint())
        store.decide_company_build(owner, company, plan_id, store.company_builds(owner, company)[0]['spec_hash'], 'apply')
        with store.connect() as db:
            employee = db.execute("SELECT id FROM agents WHERE company_id=? AND system_key='' LIMIT 1", (company,)).fetchone()[0]
            db.execute("INSERT INTO tasks(id,company_id,agent_id,title,brief) VALUES ('parent-unresolved',?,?,?,?)",
                       (company,employee,'Xác định nguồn','Thiếu dữ liệu đáng tin.'))
            db.execute("INSERT INTO task_outputs(task_id,status) VALUES ('parent-unresolved','running')")
        store.finish_office_task('parent-unresolved', json.dumps({'type':'clarify', 'department_id':'outside-company',
            'question':'Khách có nguồn dữ liệu đã được cấp quyền hay không?',
            'options':['Dùng dữ liệu công khai có trích nguồn.', 'Tôi sẽ gửi bộ dữ liệu đã cấp quyền.']}))
        with store.connect() as db:
            self.assertEqual(db.execute("SELECT status FROM task_outputs WHERE task_id='parent-unresolved'").fetchone()[0], 'waiting_input')
            mail = db.execute("SELECT id FROM office_mail WHERE task_id='parent-unresolved' AND kind='internal_clarification'").fetchone()[0]
        selected = next(item for item in store.office_mailbox(owner,company) if item['id'] == mail)
        self.assertEqual(len(selected['options']),2)
        self.assertIn('Dùng dữ liệu công khai',selected['options'][0])
        store.reply_office_mail(owner,company,mail,'Chưa có nguồn; dùng dữ liệu công khai và ghi giới hạn.')
        with store.connect() as db:
            self.assertEqual(db.execute("SELECT status FROM task_outputs WHERE task_id='parent-unresolved'").fetchone()[0], 'queued')
            self.assertIn('dữ liệu công khai',db.execute("SELECT brief FROM tasks WHERE id='parent-unresolved'").fetchone()[0])

    def test_chat_proposes_then_owner_applies_without_secret_or_remote_call(self):
        _, _, path = self.owner.create_company('Công ty tư vấn','empty')
        company = path.rsplit('/',1)[-1]
        store = self.server.store
        owner = store.check_credentials('owner@example.com','a long test password')
        store.workflow(owner,company)  # Existing placeholder columns are replaceable.
        agent = store.iso_agent_id(owner,company)
        model = store.add_model(owner,company,'ISO local','http://ollama:11434/v1','local-text','text','')
        with store.connect() as db:
            iso_room = db.execute("SELECT id FROM departments WHERE company_id=? AND system_key='iso'", (company,)).fetchone()[0]
        store.set_department_model(owner,company,iso_room,model)
        response = json.dumps({'intent':'propose_company','reply':'Tôi đã soạn đề án.',
            'options':['Xem đề án','Bổ sung mục tiêu'], 'blueprint':blueprint()},ensure_ascii=False)
        with patch('ai_neo.workers.social_chat.run_iso_chat',return_value=response):
            result = respond_to_agent(store,owner,company,agent,'Soạn đề án công ty tư vấn', 'company-build-request')
        self.assertIn('Đã lưu đề án',result['answer'])
        plans = store.company_builds(owner,company)
        self.assertEqual(len(plans),1)
        self.assertEqual(plans[0]['state'],'draft')
        self.assertEqual([step['key'] for step in plans[0]['spec']['steps']],['brief','report'])
        self.assertIn('## Kiểm tra chất lượng', plans[0]['spec']['departments'][0]['skill'])
        self.assertIn('## Xử lý thiếu thông tin', plans[0]['spec']['departments'][0]['skill'])
        self.assertNotIn('api_key',plans[0]['spec_json'])
        self.assertIn('CRM khách hàng',store.office_mailbox(owner,company)[0]['body'])
        with store.connect() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM departments WHERE company_id=? AND system_key=''",(company,)).fetchone()[0],0)
            self.assertEqual(db.execute("SELECT execution_owner FROM company_workflows WHERE company_id=?",(company,)).fetchone()[0],'legacy')
        status,page,_ = self.owner.request(path+'/iso')
        self.assertEqual(status,200)
        self.assertIn('Đề án công ty custom',page)
        self.assertIn('CRM khách hàng',page)
        action = path+'/iso/company-builds/'+plans[0]['id']+'/apply'
        self.assertEqual(self.visitor('outsider-build@example.test').post(action,hash=plans[0]['spec_hash'])[0],404)
        self.assertEqual(self.owner.post(action,hash='stale')[0],400)
        self.assertEqual(self.owner.post(action,hash=plans[0]['spec_hash'])[0],200)
        with store.connect() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM departments WHERE company_id=? AND system_key=''",(company,)).fetchone()[0],2)
            self.assertEqual(db.execute("SELECT count(*) FROM agents WHERE company_id=? AND system_key=''",(company,)).fetchone()[0],2)
            self.assertEqual(db.execute("SELECT count(*) FROM recruitment_requests WHERE company_id=? AND status='hired'",(company,)).fetchone()[0],2)
            self.assertEqual(db.execute("""SELECT count(*) FROM department_skills s JOIN departments d ON d.id=s.department_id
                WHERE s.company_id=? AND d.system_key=''""",(company,)).fetchone()[0],2)
            self.assertEqual([row[0] for row in db.execute("SELECT name FROM workflow_steps WHERE company_id=? ORDER BY position",(company,))],['Chốt brief','Viết báo cáo'])
            self.assertEqual(db.execute('''SELECT count(*) FROM workflow_role_assignments x
                JOIN workflow_role_slots s ON s.id=x.role_slot_id
                WHERE x.company_id=? AND x.ended_at IS NULL AND s.stable_role_key LIKE 'role:%' ''',
                (company,)).fetchone()[0],2)
        self.assertEqual(store.company_builds(owner,company)[0]['state'],'applied')
        self.assertIn('gán model',store.office_mailbox(owner,company)[0]['body'].lower())
        with self.assertRaisesRegex(ValueError,'chờ workflow n8n'):
            store.add_workflow_job(owner,company,'Báo cáo thử','Brief khách hàng')
        self.assertEqual(self.owner.post(action,hash=plans[0]['spec_hash'])[0],400)

    def test_invalid_blueprint_cannot_change_company(self):
        spec = blueprint()
        spec['steps'][1]['depends_on'] = ['report']
        with self.assertRaisesRegex(ValueError,'chu trình'):
            validate_blueprint(spec)
        spec = blueprint()
        spec['steps'][0]['depends_on'] = [{}]
        with self.assertRaises(ValueError):
            validate_blueprint(spec)
        spec = blueprint()
        spec['connectors'][0]['api_key'] = 'must-not-be-saved'
        with self.assertRaises(ValueError):
            validate_blueprint(spec)
        spec = blueprint()
        spec['connectors'][0]['needed_from_user'] = 'API key: very-secret-test-value'
        with self.assertRaisesRegex(ValueError,'credential'):
            validate_blueprint(spec)

    def test_existing_manual_room_blocks_blueprint_apply(self):
        _, _, path = self.owner.create_company('Công ty thủ công','empty')
        company = path.rsplit('/',1)[-1]
        store = self.server.store
        owner = store.check_credentials('owner@example.com','a long test password')
        plan_id = store.propose_company_build(owner,company,'manual-proposal',blueprint())
        self.assertEqual(store.propose_company_build(owner,company,'manual-proposal',blueprint()),plan_id)
        store.add_department(owner,company,'Phòng đang dùng','Chăm sóc khách hàng hiện hữu')
        plan = store.company_builds(owner,company)[0]
        with self.assertRaisesRegex(ValueError,'không ghi đè'):
            store.decide_company_build(owner,company,plan_id,plan['spec_hash'],'apply')
        with store.connect() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM departments WHERE company_id=? AND system_key=''",(company,)).fetchone()[0],1)
        self.assertEqual(store.company_builds(owner,company)[0]['state'],'draft')

    def test_linear_company_without_connector_uses_existing_local_workflow(self):
        _, _, path = self.owner.create_company('Công ty tuyến tính','empty')
        company = path.rsplit('/',1)[-1]
        store = self.server.store
        owner = store.check_credentials('owner@example.com','a long test password')
        spec = blueprint()
        spec['connectors'] = []
        spec['steps'][0]['connector_key'] = None
        plan_id = store.propose_company_build(owner,company,'linear-plan',spec)
        plan = store.company_builds(owner,company)[0]
        store.decide_company_build(owner,company,plan_id,plan['spec_hash'],'apply')
        job = store.add_workflow_job(owner,company,'Báo cáo thử','Yêu cầu phân tích thị trường')
        with store.connect() as db:
            self.assertEqual(db.execute('SELECT status FROM workflow_jobs WHERE id=?',(job,)).fetchone()[0],'queued')
