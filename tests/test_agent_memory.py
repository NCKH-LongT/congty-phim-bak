from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from uuid import uuid4
import json
import unittest
from unittest.mock import Mock, patch

from ai_neo.store import Store, NotFound
from ai_neo.agent_memory import ChatBusy
from ai_neo.agent_chat import respond_to_agent
from ai_neo.workers.npc import npc_once
from ai_neo.workers.chat import chat_once
from ai_neo.server import create_server
from support.http import Browser


class AgentMemoryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = Store(Path(self.tmp.name) / 'test.db')
        self.owner = self.store.register('owner@memory.test', 'a long test password')
        self.company = self.store.create_company(self.owner, 'Test', 'empty')
        self.department = self.store.add_department(self.owner, self.company, 'Kịch bản', 'Viết nội dung')
        self.store.add_role(self.owner, self.company, self.department, 'Biên kịch', 'Viết cảnh')
        with self.store.connect() as db:
            role = db.execute('SELECT id FROM roles WHERE department_id=?', (self.department,)).fetchone()[0]
        self.agent = self.store.add_agent(self.owner, self.company, role, 'Minh', 0)
        self.partner = self.store.add_agent(self.owner, self.company, role, 'Linh', 1)
        model = self.store.add_model(self.owner,self.company,'Work','http://127.0.0.1:1/v1','work-text','text','')
        self.store.set_department_model(self.owner,self.company,self.department,model)

    def response(self, intent='chat', tasks=None, reply='Tôi nhớ rồi.'):
        return {'message': {'content':json.dumps({'reply':reply,'intent':intent,'tasks':tasks or []},ensure_ascii=False)},
                'prompt_eval_count':15,'eval_count':12}

    def task(self, agent=None, title='Kịch bản samurai'):
        return {'agent_id':agent or self.agent,'title':title,'brief':'Phim 1 phút, tên nhân vật Akira, không máu me.'}

    def chat(self, question, response=None, request_id=None):
        api = Mock(return_value=response or self.response())
        result = respond_to_agent(self.store,self.owner,self.company,self.agent,question,request_id or str(uuid4()),request=api)
        return result, api

    def test_history_survives_restart_paginates_and_recalls_older_constraints(self):
        self.store.save_agent_chat(self.owner,self.company,self.agent,'Tên nhân vật là Akira. Phim dài 1 phút, không máu me.','Đã nhớ.')
        for i in range(39):
            self.store.save_agent_chat(self.owner,self.company,self.agent,f'Trao đổi thêm số {i}',f'Phản hồi {i}')
        self.store = Store(self.store.path)
        page = self.store.chat_history(self.owner,self.company,self.agent)
        self.assertEqual(len(page['history']),30)
        older = self.store.chat_history(self.owner,self.company,self.agent,page['before'])
        self.assertEqual(len(older['history']),10)
        self.assertIsNone(older['before'])
        self.assertIn('Akira',older['history'][0]['question'])
        result, api = self.chat('Nhân vật tên gì và phim dài bao lâu?')
        prompt = json.dumps(api.call_args.args[1]['messages'],ensure_ascii=False)
        self.assertIn('Akira',prompt)
        self.assertIn('không máu me',prompt)
        self.assertEqual(api.call_args.args[0],'http://ollama:11434/api/chat')
        self.assertIn('format',api.call_args.args[1])
        self.assertFalse(result['actions'])

    def test_chat_enqueues_work_with_full_brief_once_and_uses_department_model(self):
        self.chat('Ý tưởng là cuộc chiến cuối cùng của Akira, dài 1 phút và không máu me.')
        request_id = str(uuid4())
        response = self.response('assign',[self.task()])
        first, api = self.chat('Viết giúp tôi kịch bản theo ý tưởng trên',response,request_id)
        replay, second_api = self.chat('Viết giúp tôi kịch bản theo ý tưởng trên',response,request_id)
        self.assertEqual(first,replay)
        second_api.assert_not_called()
        self.assertEqual(len(first['actions']),1)
        job = self.store.claim_office_task()
        self.assertIn('Akira',job['brief'])
        self.assertIn('không máu me',job['brief'])
        self.assertEqual(job['model_name'],'work-text')
        self.assertFalse(self.store.claim_office_task())
        history = self.store.chat_history(self.owner,self.company,self.agent)['history']
        self.assertEqual(history[-1]['actions'],first['actions'])
        self.assertEqual(self.store.office_finances(self.owner,self.company)[self.agent]['earned'],0)

    def test_related_department_waits_for_approval_and_receives_real_output(self):
        department = self.store.add_department(self.owner,self.company,'Mỹ thuật','Tạo thiết kế')
        self.store.add_role(self.owner,self.company,department,'Họa sĩ','Thiết kế nhân vật')
        with self.store.connect() as db:
            role = db.execute('SELECT id FROM roles WHERE department_id=?',(department,)).fetchone()[0]
            db.execute('UPDATE agents SET role_id=? WHERE id=?',(role,self.partner))
            model = db.execute('SELECT model_id FROM departments WHERE id=?',(self.department,)).fetchone()[0]
        self.store.set_department_model(self.owner,self.company,department,model)
        result, _ = self.chat('Hãy viết kịch bản rồi giao phòng mỹ thuật thiết kế nhân vật',self.response('assign',[self.task(),self.task(self.partner,'Thiết kế nhân vật')]))
        self.assertEqual(len(result['actions']),2)
        first = self.store.claim_office_task()
        self.assertFalse(self.store.claim_office_task())
        second = self.store.agent_office_tasks(self.owner,self.company,self.partner)[0]
        self.assertEqual(second['waiting_for'],'Kịch bản samurai')
        self.store.finish_office_task(first['task_id'],'AKIRA mặc áo xanh trong cảnh 1.')
        self.assertFalse(self.store.claim_office_task())
        self.store.complete_task(self.owner,self.company,first['task_id'])
        job = self.store.claim_office_task()
        self.assertEqual(job['agent_id'],self.partner)
        self.assertIn('AKIRA mặc áo xanh',job['brief'])

    def test_questions_negations_hypotheticals_never_create_work_even_if_model_suggests_it(self):
        for question in ['Bạn làm gì?', 'Hôm nay bạn thế nào?', 'Đừng tạo công việc nhé', 'Tôi không muốn làm phim này',
                         'Nếu làm phim thì sẽ cần bao nhiêu người?', 'Bạn có thể viết kịch bản không?']:
            with self.subTest(question=question):
                result, _ = self.chat(question,self.response('assign',[self.task()]))
                self.assertFalse(result['actions'])
        with self.store.connect() as db:
            self.assertEqual(db.execute('SELECT count(*) FROM tasks').fetchone()[0],0)

    def test_confirmation_is_grounded_in_saved_proposal_not_small_talk(self):
        proposal = self.response('proposal',[self.task()], 'Mình có thể viết bản kịch bản 1 phút cho Akira. Bạn muốn bắt đầu chứ?')
        result, _ = self.chat('Cảnh mở đầu có thể làm thế nào?',proposal)
        self.assertFalse(result['actions'])
        result, _ = self.chat('Làm đi')
        self.assertEqual(len(result['actions']),1)
        self.chat('Trà sữa ngon nhỉ')
        result, _ = self.chat('Ok')
        self.assertFalse(result['actions'])

    def test_explicit_request_works_when_small_model_mislabels_valid_tasks_as_chat(self):
        result,_ = self.chat('Viết giúp tôi kịch bản theo ý tưởng đã trao đổi',self.response('chat',[self.task()]))
        self.assertEqual(len(result['actions']),1)

    def test_daily_chat_request_creates_one_durable_schedule(self):
        request_id = str(uuid4())
        response = self.response('schedule')
        content = json.loads(response['message']['content'])
        content['schedules'] = [dict(agent_id=self.agent, title='Báo cáo ý tưởng sáng',
                                     brief='Mỗi sáng viết ba logline cho phim mới.', cadence='daily',
                                     local_time='09:00', interval_minutes=1440)]
        response['message']['content'] = json.dumps(content, ensure_ascii=False)
        first, api = self.chat('Tôi muốn mỗi ngày làm báo cáo ý tưởng cho tôi', response, request_id)
        again, _ = self.chat('Tôi muốn mỗi ngày làm báo cáo ý tưởng cho tôi', response, request_id)
        self.assertEqual(first, again)
        self.assertEqual(len(first['schedules']), 1)
        self.assertEqual(first['actions'], [])
        messages = api.call_args.args[1]['messages']
        self.assertIn('Lịch công việc định kỳ', messages[1]['content'])
        self.assertEqual(messages[1]['role'], 'user')
        with self.store.connect() as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM office_schedules WHERE company_id=? AND kind=\'work\'',
                                        (self.company,)).fetchone()[0], 1)
            self.assertEqual(db.execute('SELECT COUNT(*) FROM tasks WHERE company_id=?', (self.company,)).fetchone()[0], 0)
        hypothetical, _ = self.chat('Nếu mỗi ngày làm báo cáo thì sao?', response)
        self.assertEqual(hypothetical['schedules'], [])

    def test_manager_auto_review_request_does_not_skip_review_or_create_task(self):
        result, _ = self.chat('Tôi muốn quản lý tự duyệt tự động phim này', self.response('assign', [self.task()]))
        self.assertEqual(result['actions'], [])
        self.assertEqual(result['schedules'], [])

    def test_chat_cancel_plan_requires_explicit_request_and_replays_once(self):
        company = self.store.create_company(self.owner, 'Film cancel', 'liem_movie_v1')
        plan = self.store.create_studio_plan(self.owner, company, 'Kenji', 'Phim samurai', film_sync=False)
        with self.store.connect() as db:
            manager = db.execute("SELECT id FROM agents WHERE company_id=? AND studio_key='studio_director'", (company,)).fetchone()[0]
        content = {'reply':'Tôi sẽ hủy.','intent':'cancel','tasks':[],'schedules':[],
                   'cancel':{'kind':'plan','id':plan}}
        response = {'message':{'content':json.dumps(content,ensure_ascii=False)},'prompt_eval_count':10,'eval_count':10}
        key = str(uuid4())
        first = respond_to_agent(self.store,self.owner,company,manager,'Hủy kế hoạch Kenji',key,request=Mock(return_value=response))
        again = respond_to_agent(self.store,self.owner,company,manager,'Hủy kế hoạch Kenji',key,request=Mock(side_effect=AssertionError('duplicate')))
        self.assertEqual(first, again)
        self.assertEqual(first['cancellation']['id'], plan)
        with self.store.connect() as db:
            self.assertTrue(db.execute('SELECT cancelled_at FROM studio_plans WHERE id=?',(plan,)).fetchone()[0])
        other = self.store.create_studio_plan(self.owner,company,'Mira','Phim khác',film_sync=False)
        content['cancel']['id'] = other
        response['message']['content'] = json.dumps(content,ensure_ascii=False)
        wrong_name = respond_to_agent(self.store,self.owner,company,manager,'Hủy kế hoạch Yuji',str(uuid4()),request=Mock(return_value=response))
        self.assertIsNone(wrong_name['cancellation'])
        denied = respond_to_agent(self.store,self.owner,company,manager,'Đừng hủy kế hoạch Mira',str(uuid4()),request=Mock(return_value=response))
        self.assertIsNone(denied['cancellation'])
        with self.store.connect() as db:
            self.assertFalse(db.execute('SELECT cancelled_at FROM studio_plans WHERE id=?',(other,)).fetchone()[0])

    def test_cancel_and_redo_direct_task_preserves_draft_and_refuses_running(self):
        task = self.store.add_task(self.owner, self.company, self.agent, 'Việc cần làm')
        running = self.store.claim_office_task()
        with self.assertRaises(ValueError):
            self.store.cancel_office_task(self.owner, self.company, task)
        self.store.finish_office_task(running['task_id'], 'Bản nháp cần giữ')
        self.store.cancel_office_task(self.owner, self.company, task)
        self.assertEqual(self.store.office_task_detail(self.owner, self.company, task)['status'], 'cancelled')
        self.assertFalse(self.store.claim_office_task())
        self.store.retry_office_task(self.owner, self.company, task)
        with self.store.connect() as db:
            self.assertEqual(db.execute('SELECT result_text FROM task_review_history WHERE task_id=?', (task,)).fetchone()[0], 'Bản nháp cần giữ')
        self.assertEqual(self.store.claim_office_task()['task_id'], task)

    def test_chat_delegates_character_image_review_once_to_selected_film_job(self):
        film_company = self.store.create_company(self.owner, 'Film', 'liem_movie_v1')
        plan_id = self.store.create_studio_plan(self.owner, film_company, 'Kenji', 'Phim samurai', film_sync=False)
        with self.store.connect() as db:
            job = dict(db.execute("SELECT id,input_revision FROM workflow_jobs WHERE plan_id=? AND node_key='characters'", (plan_id,)).fetchone())
            film_agent = db.execute("SELECT id FROM agents WHERE company_id=? AND status='active' LIMIT 1", (film_company,)).fetchone()[0]
            film_department = db.execute('''SELECT r.department_id FROM agents a JOIN roles r ON r.id=a.role_id
                WHERE a.id=?''', (film_agent,)).fetchone()[0]
        model = self.store.add_model(self.owner,film_company,'Film chat','http://127.0.0.1:1/v1','film-text','text','')
        self.store.set_department_model(self.owner,film_company,film_department,model)
        content = {'reply':'Tôi sẽ giao quản lý kiểm ảnh.','intent':'review','tasks':[],'schedules':[],
                   'review':{'job_id':job['id'],'criteria':'Đúng áo giáp đỏ, không watermark.', 'max_revisions':1}}
        response = {'message':{'content':json.dumps(content,ensure_ascii=False)},'prompt_eval_count':15,'eval_count':12}
        request_id = str(uuid4())
        question = 'Giao quản lý tự duyệt ảnh nhân vật phim Kenji theo tiêu chí áo giáp đỏ'
        first = respond_to_agent(self.store,self.owner,film_company,film_agent,question,request_id,request=Mock(return_value=response))
        again = respond_to_agent(self.store,self.owner,film_company,film_agent,question,request_id,request=Mock(side_effect=AssertionError('called twice')))
        self.assertEqual(first, again)
        self.assertEqual(first['review']['job_id'], job['id'])
        with self.store.connect() as db:
            policy = db.execute('SELECT reviewer,criteria,max_revisions FROM studio_character_policy WHERE job_id=?', (job['id'],)).fetchone()
            self.assertEqual(tuple(policy), ('manager','Đúng áo giáp đỏ, không watermark.',1))
            self.assertEqual(db.execute('SELECT COUNT(*) FROM tasks WHERE company_id=?', (film_company,)).fetchone()[0], 0)
        self.store.create_studio_plan(self.owner, film_company, 'Mira', 'Phim khác', film_sync=False)
        vague = respond_to_agent(self.store,self.owner,film_company,film_agent,
                                 'Giao quản lý duyệt ảnh nhân vật phim này',str(uuid4()),request=Mock(return_value=response))
        self.assertIsNone(vague['review'])
        self.assertIn('tên phim', vague['answer'])

    def test_concurrent_requests_failure_retry_and_stale_lease(self):
        request_id = str(uuid4())
        lease, _ = self.store.begin_chat(self.owner,self.company,self.agent,request_id,'Xin chào')
        with self.assertRaises(ChatBusy):
            self.store.begin_chat(self.owner,self.company,self.agent,str(uuid4()),'Bạn ổn không')
        self.store.fail_chat(self.owner,self.company,self.agent,request_id,lease)
        history = self.store.chat_history(self.owner,self.company,self.agent)
        self.assertEqual(history['pending'][0]['question'],'Xin chào')
        new_lease, _ = self.store.begin_chat(self.owner,self.company,self.agent,request_id,'Xin chào')
        with self.assertRaises(ChatBusy):
            self.store.finish_chat(self.owner,self.company,self.agent,request_id,lease,'Late',[],[],'')
        self.store.finish_chat(self.owner,self.company,self.agent,request_id,new_lease,'Chào bạn',[],[],'')
        self.assertFalse(self.store.chat_history(self.owner,self.company,self.agent)['pending'])

    def test_model_failure_keeps_user_message_and_retry_does_not_duplicate(self):
        request_id = str(uuid4())
        with self.assertRaises(RuntimeError):
            respond_to_agent(self.store,self.owner,self.company,self.agent,'Xin chào',request_id,request=Mock(side_effect=RuntimeError('offline')))
        self.assertEqual(self.store.chat_history(self.owner,self.company,self.agent)['pending'][0]['status'],'error')
        self.chat('Xin chào',request_id=request_id)
        self.assertEqual(len(self.store.chat_history(self.owner,self.company,self.agent)['history']),1)

    def test_owner_scope_active_targets_and_atomic_rollback(self):
        other = self.store.register('other@memory.test','a long test password')
        for operation in [lambda:self.store.employee_memory(other,self.company,self.agent),
                          lambda:self.store.chat_history(other,self.company,self.agent),
                          lambda:self.store.conversation_memory(other,self.company,self.agent,'Xin chào')]:
            with self.assertRaises(NotFound): operation()
        request_id = str(uuid4())
        lease,_ = self.store.begin_chat(self.owner,self.company,self.agent,request_id,'Viết giúp tôi')
        with self.assertRaises(NotFound):
            self.store.finish_chat(self.owner,self.company,self.agent,request_id,lease,'',[self.task(),self.task(str(uuid4()))],[],'')
        with self.store.connect() as db:
            self.assertEqual(db.execute('SELECT count(*) FROM tasks').fetchone()[0],0)
            db.execute("UPDATE agents SET status='fired' WHERE id=?",(self.partner,))
        with self.assertRaises(ValueError): self.chat('Viết cho tôi',self.response('assign',[self.task(self.partner)]))

    def test_persistent_profile_and_diary_records_real_events_with_vietnam_day(self):
        values = {'personality':'Kiên nhẫn','interests':'Chơi cờ; nhạc jazz','speaking_style':'Nhẹ nhàng, xưng mình','wish':'Mua đàn piano'}
        self.store.update_employee_profile(self.owner,self.company,self.agent,values)
        self.store.update_npc(self.agent,'Tính cách bịa','Đang ngồi','Mình muốn tập đàn.',None,wish='Bịa mong ước',idle=True)
        self.store.update_npc(self.agent,'Khác nữa','Đang ngồi','Câu thứ hai',None,idle=True)
        task = self.store.add_task(self.owner,self.company,self.agent,'Kịch bản sáng nay')
        self.store.claim_office_task()
        self.store.finish_office_task(task,'Bản nháp đã có')
        self.store.complete_task(self.owner,self.company,task)
        today = self.store.employee_memory(self.owner,self.company,self.agent)
        kinds = [e['kind'] for e in today['events']]
        self.assertEqual(kinds.count('thought'),1)
        self.assertTrue({'assigned','running','review','approved','finance'} <= set(kinds))
        Store(self.store.path)
        again = self.store.employee_memory(self.owner,self.company,self.agent)
        self.assertEqual(len(again['events']),len(today['events']))
        self.assertEqual({k:again['profile'][k] for k in values},values)
        with self.store.connect() as db:
            for event, date in [('before','2026-01-01 16:59:59'),('after','2026-01-01 17:00:00')]:
                db.execute('INSERT INTO agent_journal VALUES (?,?,?,?,?,?)',(event,self.company,self.agent,'chat',event,date))
        self.assertEqual([e['detail'] for e in self.store.employee_memory(self.owner,self.company,self.agent,'2026-01-02')['events']],['after'])

    def test_idle_model_gets_profile_and_journal_and_can_remain_silent(self):
        self.store.update_employee_profile(self.owner,self.company,self.agent,{'personality':'Điềm tĩnh','interests':'Chơi cờ','speaking_style':'Xưng mình','wish':'Thắng giải cờ'})
        result = {'personality':'Khác','activity':'Đang nghỉ','speech':'','plan':'Tập cờ','wish':'Khác','place':None}
        with self.store.connect() as db:
            db.execute('UPDATE agents SET npc_next_at=9999999999 WHERE id<>?',(self.agent,))
        with patch('ai_neo.workers.transport.request_json',return_value={'response':json.dumps(result)}) as api:
            self.assertTrue(npc_once(self.store))
        self.assertIn('Chơi cờ',api.call_args.args[1]['prompt'])
        self.assertIn('không bịa',api.call_args.args[1]['prompt'].lower())
        profile = self.store.daily_context(self.agent)['profile']
        self.assertEqual(profile['personality'],'Điềm tĩnh')
        self.assertEqual(profile['wish'],'Thắng giải cờ')


class AgentChatHTTPTests(unittest.TestCase):
    def test_chat_actions_history_profile_and_private_memory_routes(self):
        with TemporaryDirectory() as tmp:
            app = create_server('127.0.0.1',0,Path(tmp)/'http.db')
            owner = app.store.register('owner@http.test','a long test password')
            app.store.register('other@http.test','a long test password')
            company = app.store.create_company(owner,'Studio','film_studio_v2')
            agent = app.store.company_team(owner,company)[0][0]['id']
            Thread(target=app.serve_forever,daemon=True).start()
            try:
                browser = Browser(f'http://127.0.0.1:{app.server_port}')
                browser.login('owner@http.test'); browser.request('/')
                path = f'/companies/{company}/agents/{agent}'
                baseline = app.store.employee_memory(owner,company,agent)['counts']['assigned']
                with patch('ai_neo.workers.transport.request_json',return_value={'message':{'content':json.dumps({'intent':'assign','reply':'Được','tasks':[{'agent_id':agent,'title':'Samurai 1 phút','brief':'Viết kịch bản samurai.'}]})}}) as api:
                    fields = {'message':'Viết giúp tôi kịch bản samurai 1 phút','request_id':str(uuid4())}
                    status, body, _ = browser.post(path+'/chat',**fields)
                    self.assertEqual(status,202,body)
                    api.assert_not_called()
                    self.assertTrue(chat_once(app.store))
                    result = json.loads(browser.request(path+'/chat/requests/'+fields['request_id']+'.json')[1])
                    self.assertEqual(result['status'],'complete')
                    again = json.loads(browser.post(path+'/chat',**fields)[1])
                    self.assertEqual(result,again)
                    self.assertEqual(api.call_count,1)
                self.assertEqual(len(json.loads(browser.request(path+'/chat.json')[1])['history']),1)
                memory = json.loads(browser.request(path+'/memory.json')[1])
                self.assertEqual(memory['counts']['assigned'],baseline+1)
                status, body, _ = browser.post(path+'/profile',personality='Vui vẻ',interests='Chơi cờ',speaking_style='Thân thiện',wish='Có ngày nghỉ')
                self.assertEqual(status,200,body)
                self.assertEqual(json.loads(browser.request(path+'/memory.json')[1])['profile']['interests'],'Chơi cờ')
                self.assertEqual(browser.request(path+'/chat.json?before=bad')[0],400)
                stranger = Browser(browser.base); stranger.login('other@http.test'); stranger.request('/')
                self.assertEqual(stranger.request(path+'/memory.json')[0],404)
                self.assertEqual(stranger.request(path+'/chat.json')[0],404)
                self.assertEqual(stranger.post(path+'/profile',personality='bad')[0],404)
            finally:
                app.shutdown();app.server_close()
