import json
from ai_neo.workers.chat import chat_once
import os
from unittest.mock import patch
from urllib.parse import urlencode
from support.http import CompanyCase


class HttpOfficeTests(CompanyCase):
    def test_cancel_and_restart_direct_work_from_detail(self):
        _, _, root = self.owner.create_company('Hủy việc văn phòng')
        company = root.rsplit('/',1)[1]
        store = self.server.store
        owner = store.check_credentials('owner@example.com', 'a long test password')
        agent = store.agents_all(owner, company)[0]['id']
        task = store.add_task(owner, company, agent, 'Báo cáo cần hủy')
        detail = root + '/tasks/' + task
        status, html, _ = self.owner.request(detail)
        self.assertEqual(status, 200)
        self.assertIn('Hủy công việc', html)
        self.assertEqual(self.owner.post(detail + '/cancel', csrf='bad')[0], 403)
        self.assertEqual(self.owner.post(detail + '/cancel')[0], 200)
        self.assertIn('Làm lại công việc', self.owner.request(detail)[1])
        self.assertEqual(self.owner.post(detail + '/retry')[0], 200)
        self.assertEqual(store.office_task_detail(owner, company, task)['output_status'], 'queued')

    def test_bumper_car_routes_enforce_ownership_and_csrf(self):
        _, _, path = self.owner.create_company('Sân xe', 'liem_movie_v1')
        cid = path.split('/')[-1]
        store = self.server.store
        scene = json.loads(self.owner.request(path+'/scene.json')[1])
        agent = scene['agents'][0]['id']
        self.assertEqual(scene['bumper_cars']['capacity'],4)
        with store.connect() as db:
            store._wallet(db,agent,cid)
            store._coin(db,cid,agent,'salary',30,'Lương test')
        endpoint=path+'/bumper-cars/invite'
        self.assertEqual(self.owner.request(endpoint,{'agent_id':agent})[0],403)
        other=self.visitor('bumper-other@example.test')
        self.assertEqual(other.post(endpoint,agent_id=agent)[0],404)
        self.assertEqual(other.post(path+'/bumper-cars/leave',agent_id=agent)[0],404)
        response=self.owner.post(endpoint,agent_id=agent)
        self.assertEqual(response[0],200)
        visit=json.loads(response[1])['visit_id']
        self.assertEqual(json.loads(self.owner.post(endpoint,agent_id=agent)[1])['visit_id'],visit)
        self.assertEqual(self.owner.post(path+'/bumper-cars/leave',agent_id=agent)[0],200)
        self.assertEqual(json.loads(self.owner.request(path+'/scene.json')[1])['bumper_cars']['rides'],[])
        for file in ('bumper-cars.js','bumper-physics.js'):
            self.assertEqual(self.owner.request('/static/'+file)[0],200)

    def test_society_schedule_routes_are_owned_and_require_csrf(self):
        _, html, path = self.owner.create_company('Xã hội thử nghiệm')
        self.assertIn('office-schedule-form', html)
        data = json.loads(self.owner.request(path+'/world.json')[1])
        self.assertEqual(data['cash']['difference'], 0)
        self.assertEqual(len(data['shops']), 4)
        self.assertNotIn('lease', json.dumps(data))
        fields = dict(title='Báo cáo định kỳ', kind='finance', cadence='interval', interval_minutes='30')
        self.assertEqual(self.owner.request(path+'/schedules/save', fields)[0], 403)
        response = self.owner.post(path+'/schedules/save', **fields)
        self.assertEqual(response[0], 200)
        schedule_id = json.loads(response[1])['id']
        self.assertEqual(self.owner.post(path+'/schedules/save', **(fields | {'id':schedule_id, 'title':'Báo cáo mới'}))[0], 200)
        self.assertEqual(self.owner.post(path+'/schedules/toggle', id=schedule_id, enabled='0')[0], 200)
        data = json.loads(self.owner.request(path+'/world.json')[1])
        saved = next(row for row in data['schedules'] if row['id']==schedule_id)
        self.assertEqual((saved['title'], saved['enabled']), ('Báo cáo mới', 0))
        self.assertEqual(self.owner.post(path+'/schedules/save', **(fields | {'interval_minutes':'-1'}))[0], 400)
        stranger = self.visitor('society-stranger@example.com')
        self.assertEqual(stranger.request(path+'/world.json')[0], 404)
        self.assertEqual(stranger.post(path+'/schedules/toggle', id=schedule_id, enabled='1')[0], 404)
        self.assertEqual(stranger.post(path+'/schedules/save', **fields)[0], 404)
        self.assertEqual(self.owner.request('/static/society.js')[0], 200)

    def test_agent_work_results_are_live_owner_scoped_and_approve_in_popup(self):
        from urllib.request import Request
        _, _, path = self.owner.create_company('Theo dõi công việc')
        company = path.rsplit('/', 1)[-1]
        with self.server.store.connect() as connection:
            owner_id = connection.execute('SELECT owner_id FROM companies WHERE id=?', (company,)).fetchone()[0]
            agent = connection.execute("SELECT id FROM agents WHERE company_id=? AND system_key='' LIMIT 1", (company,)).fetchone()[0]
        response = self.owner.post(f'{path}/agents/{agent}/tasks', title='Viết samurai 1 phút')
        self.assertEqual(response[0], 200)
        task = json.loads(response[1])['task_id']
        self.server.store.finish_office_task(task, '<script>Không chạy HTML</script>\nKịch bản đầy đủ.')
        status, body, _ = self.owner.request(f'{path}/agents/{agent}/tasks.json')
        self.assertEqual(status, 200)
        self.assertIn('Kịch bản đầy đủ.', json.loads(body)['tasks'][0]['result'])
        scene = json.loads(self.owner.request(f'{path}/scene.json')[1])
        person = next(a for a in scene['agents'] if a['id'] == agent)
        self.assertEqual(person['work']['status'], 'review')
        self.assertIn('chờ bạn duyệt', person['activity'])
        self.assertIsNone(person['place'])
        self.assertNotIn('api_key', body)
        stranger = self.visitor('result-stranger@example.com')
        self.assertEqual(stranger.request(f'{path}/agents/{agent}/tasks.json')[0], 404)
        self.assertEqual(stranger.post(f'{path}/tasks/{task}/complete')[0], 404)
        _, _, other = self.owner.create_company('Công ty khác', 'empty')
        self.assertEqual(self.owner.request(f'{other}/agents/{agent}/tasks.json')[0], 404)
        request = Request(self.base + f'{path}/tasks/{task}/complete',
                          urlencode({'csrf': self.owner.csrf, 'rating': '5'}).encode(),
                          headers={'Accept': 'application/json'})
        with self.owner.opener.open(request, timeout=5) as result:
            self.assertEqual(json.load(result), {'ok': True})
        self.assertEqual(self.server.store.office_finances(owner_id, company)[agent]['earned'], 30)
        tasks = json.loads(self.owner.request(f'{path}/agents/{agent}/tasks.json')[1])['tasks']
        self.assertEqual(next(item for item in tasks if item['id'] == task)['status'], 'done')

    def test_neo_team_tasks_and_private_scene(self):
        _, html, company = self.owner.create_company("NEO Studio")
        self.assertRegex(html, r'<b\b[^>]*data-office-count="staff"[^>]*>13</b>\s+nhân sự')
        self.assertIn("Quán trà sữa", html)
        status, payload, _ = self.owner.request(company + "/scene.json")
        self.assertEqual(status, 200)
        scene = json.loads(payload)
        self.assertEqual(len(scene["departments"]), 7)
        self.assertEqual(len(scene["agents"]), 13)
        self.assertEqual(sum(bool(agent["task"]) for agent in scene["agents"]), 0)
        agent_id = scene["agents"][1]["id"]
        self.assertIsNone(scene["agents"][1]["task"])

        _, html, _ = self.owner.post(company + "/tasks", title="Dựng cảnh thử", agent_id=agent_id)
        self.assertIn("Dựng cảnh thử", html)
        scene = json.loads(self.owner.request(company + "/scene.json")[1])
        self.assertEqual(scene["agents"][1]["task"], "Dựng cảnh thử")
        with self.server.store.connect() as connection:
            task_id = connection.execute("SELECT id FROM tasks WHERE title='Dựng cảnh thử'").fetchone()[0]
        self.server.store.finish_office_task(task_id, "Bản nháp cảnh thử")
        self.owner.post(f"{company}/tasks/{task_id}/complete")
        scene = json.loads(self.owner.request(company + "/scene.json")[1])
        self.assertIsNone(scene["agents"][1]["task"])

        visitor = self.visitor("scene-visitor@example.com")
        self.assertEqual(visitor.request(company + "/scene.json")[0], 404)
        self.assertEqual(visitor.post(company + "/tasks", title="X", agent_id=agent_id)[0], 404)

    def test_agent_popup_chat_task_and_mailbox_are_private(self):
        _, html, company = self.owner.create_company("Studio trò chuyện")
        self.assertIn('id="office-agent-dialog"', html)
        self.assertIn('id="agent-profile-health-bar"', html)
        self.assertIn('id="agent-profile-wish"', html)
        self.assertIn('data-office-tab="mail"', html)
        self.assertIn("Liem Coin", html)
        self.assertIn('id="office-fullscreen"', html)
        stage = html[html.index('id="neo-office"'):html.index('</section>\n<div class="office-data-grid">')]
        self.assertIn('id="office-dock"', stage)
        self.assertIn('id="office-agent-dialog"', stage)
        company_id = company.rsplit("/", 1)[-1]
        owner_id = self.server.store.check_credentials("owner@example.com", "a long test password")
        agents, _ = self.server.store.company_team(owner_id, company_id)
        agent = agents[0]
        scene = json.loads(self.owner.request(company + "/scene.json")[1])
        visible_agent = next(item for item in scene["agents"] if item["id"] == agent["id"])
        self.assertIn("competencies", visible_agent)
        self.assertIn("plan", visible_agent)
        self.assertIn("wish", visible_agent)
        self.assertIn("health", visible_agent["wallet"])
        self.assertIn("earned", visible_agent["wallet"])
        self.assertEqual(len(scene["vendors"]), 5)
        self.assertEqual(scene["social_model"]["provider"], "Ollama nội bộ")
        model = self.server.store.add_model(owner_id, company_id, "Text", "http://127.0.0.1:1/v1", "test", "text", "")
        self.server.store.set_department_model(owner_id, company_id, agent["department_id"], model)
        path = f"{company}/agents/{agent['id']}"
        with patch("ai_neo.workers.transport.request_json", return_value={
            "message": {"content": "Chào khách hàng, tôi sẽ xem brief."},
            "prompt_eval_count": 8, "eval_count": 9,
        }):
            status, body, _ = self.owner.post(path + "/chat", message="Bạn làm gì?")
            self.assertEqual(status, 202)
            self.assertTrue(chat_once(self.server.store))
            status, body, _ = self.owner.request(path + '/chat/requests/' + json.loads(body)['request_id'] + '.json')
        self.assertEqual(status, 200)
        self.assertIn("Chào khách hàng", json.loads(body)["answer"])
        history = json.loads(self.owner.request(path + "/chat.json")[1])["history"]
        self.assertEqual(history[0]["question"], "Bạn làm gì?")
        status, body, _ = self.owner.post(path + "/tasks", title="Viết một cảnh mở đầu")
        self.assertEqual(status, 200)
        task_id = json.loads(body)["task_id"]
        self.server.store.finish_office_task(task_id, "Cảnh mở đầu đã viết")
        mails = json.loads(self.owner.request(company + "/mailbox.json")[1])["mails"]
        self.assertTrue(any(mail["kind"] == "draft" for mail in mails))
        draft_mail = next(mail for mail in mails if mail["kind"] == "draft")
        status, body, _ = self.owner.post(f"{company}/mailbox/{draft_mail['id']}/reply",
                                          body="Bổ sung lời thoại cho cảnh mở đầu")
        self.assertEqual(status, 200)
        reply_task = json.loads(body)["task_id"]
        mails = json.loads(self.owner.request(company + "/mailbox.json")[1])["mails"]
        thread = next(mail for mail in mails if mail["id"] == draft_mail["id"])
        self.assertEqual(thread["replies"][0]["body"], "Bổ sung lời thoại cho cảnh mở đầu")
        self.assertEqual(thread["replies"][0]["task_id"], reply_task)
        self.assertEqual(self.owner.post(f"{company}/tasks/{task_id}/complete", rating="5")[0], 200)
        self.assertEqual(self.server.store.office_finances(owner_id, company_id)[agent["id"]]["balance"], 30)
        visitor = self.visitor("mail-visitor@example.com")
        self.assertEqual(visitor.request(company + "/mailbox.json")[0], 404)
        self.assertEqual(visitor.request(path + "/chat.json")[0], 404)
        self.assertEqual(visitor.post(f"{company}/mailbox/{draft_mail['id']}/reply", body="Không hợp lệ")[0], 404)

    def test_chat_uses_local_model_despite_gemini_assignment_and_retries_cutoff(self):
        _, _, company = self.owner.create_company("Studio Gemini")
        company_id = company.rsplit("/", 1)[-1]
        owner_id = self.server.store.check_credentials("owner@example.com", "a long test password")
        agents, _ = self.server.store.company_team(owner_id, company_id)
        agent = agents[0]
        model = self.server.store.add_model(owner_id, company_id, "Gemini",
            "https://generativelanguage.googleapis.com/v1beta/openai", "gemini-3.8-flash", "text", "", api_key='test-key')
        self.server.store.set_department_model(owner_id, company_id, agent["department_id"], model)
        path = f"{company}/agents/{agent['id']}/chat"
        clipped = {"message": {"content": 'Tôi là "'}, "done_reason": "length",
                   "prompt_eval_count": 174, "eval_count": 18}
        complete = {"message": {"content": "Tôi dùng qwen3:1.7b để trò chuyện."},
                    "done_reason": "stop", "prompt_eval_count": 174, "eval_count": 45}
        with patch.dict(os.environ, {"NEO_SOCIAL_PROVIDER": "local"}):
            with patch("ai_neo.workers.transport.request_json", side_effect=[clipped, complete]) as call:
                status, body, _ = self.owner.post(path, message="Bạn là model nào?")
                self.assertEqual(status, 202)
                self.assertTrue(chat_once(self.server.store))
                status, body, _ = self.owner.request(path + '/requests/' + json.loads(body)['request_id'] + '.json')
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["answer"], complete["message"]["content"])
        self.assertEqual([item.args[1]["options"]["num_predict"] for item in call.call_args_list], [768, 1536])
        self.assertTrue(all(item.args[0].endswith("/api/chat") for item in call.call_args_list))
        self.assertTrue(all(item.args[1]["think"] is False for item in call.call_args_list))
        self.assertEqual(call.call_args_list[0].args[1]["model"], "qwen3:1.7b")
        history = json.loads(self.owner.request(path + ".json")[1])["history"]
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0]["answer"], complete["message"]["content"])
        with self.server.store.connect() as connection:
            usage = connection.execute("SELECT completion_tokens,total_tokens,model_id,estimated_cost_usd FROM model_usage WHERE source='chat' ORDER BY rowid").fetchall()
        self.assertEqual([(row[0], row[1], row[2], row[3]) for row in usage],
                         [(18, 192, None, 0), (45, 219, None, 0)])
        with patch.dict(os.environ, {"NEO_SOCIAL_PROVIDER": "local"}):
            with patch("ai_neo.workers.transport.request_json", side_effect=[clipped, clipped]):
                status, body, _ = self.owner.post(path, message="Giải thích thêm")
                self.assertEqual(status, 202)
                self.assertTrue(chat_once(self.server.store))
                status, body, _ = self.owner.request(path + '/requests/' + json.loads(body)['request_id'] + '.json')
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)['status'], 'error')
        self.assertIn("chưa trả lời đầy đủ", json.loads(body)["error"])
        self.assertEqual(len(json.loads(self.owner.request(path + ".json")[1])["history"]), 1)

    def test_office_result_has_revise_and_final_rejection(self):
        _,_,root=self.owner.create_company('Liêm Movie','liem_movie_v1')
        company=root.rsplit('/',1)[1]
        owner=self.server.store.check_credentials('owner@example.com','a long test password')
        agent=self.server.store.company_team(owner,company)[0][0]
        task=self.server.store.add_task(owner,company,agent['id'],'Bản nháp để sửa')
        self.server.store.finish_office_task(task,'Bản thứ nhất')
        path=root+'/tasks/'+task
        self.assertEqual(self.owner.post(path+'/revise',feedback='Thêm câu kết')[0],200)
        self.server.store.finish_office_task(task,'Bản thứ hai có câu kết')
        self.assertEqual(self.owner.post(path+'/reject',feedback='Dừng ý tưởng này')[0],200)
        self.assertEqual(self.server.store.agent_office_tasks(owner,company,agent['id'])[0]['status'],'rejected')
        with self.server.store.connect() as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM task_review_history WHERE task_id=?',(task,)).fetchone()[0],2)
        self.assertNotEqual(self.owner.post(path+'/retry')[0],200)

    def test_archived_employee_result_link_remains_owner_readable(self):
        _,_,root=self.owner.create_company('Lưu hồ sơ','liem_movie_v1')
        owner=self.server.store.check_credentials('owner@example.com','a long test password')
        company=root.rsplit('/',1)[-1]
        agent=self.server.store.company_team(owner,company)[0][0]
        task=self.server.store.add_task(owner,company,agent['id'],'Kết quả cũ')
        self.server.store.finish_office_task(task,'Nội dung cần giữ <script>không chạy</script>')
        with self.server.store.connect() as db:
            db.execute("UPDATE agents SET status='fired' WHERE id=?",(agent['id'],))
        status,html,_=self.owner.request(root+'/tasks/'+task)
        self.assertEqual(status,200)
        self.assertIn('Nội dung cần giữ',html)
        self.assertNotIn('<script>không chạy',html)
        self.assertIn('Nhân sự đã được lưu trữ',html)
        stranger=self.visitor('archive-stranger@example.com')
        self.assertEqual(stranger.request(root+'/tasks/'+task)[0],404)
