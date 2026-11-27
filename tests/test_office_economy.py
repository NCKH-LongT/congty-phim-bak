from pathlib import Path
from datetime import datetime
from tempfile import TemporaryDirectory
from zoneinfo import ZoneInfo
import json
import os
import time
import unittest
from unittest.mock import patch

from ai_neo.store import NotFound, Store
from ai_neo.workers.dialogues import conversation_once, _dialogue_stiff
from ai_neo.workers.social_chat import run_social_chat
from ai_neo.workers.jobs import work_once


class OfficeEconomyTests(unittest.TestCase):
    def setUp(self):
        self.folder = TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.store = Store(Path(self.folder.name) / "office.db")
        self.owner = self.store.register("owner@office.test", "a long test password")
        self.company = self.store.create_company(self.owner, "Văn phòng", "empty")
        department = self.store.add_department(self.owner, self.company, "Nội dung", "Viết ý tưởng")
        self.store.add_role(self.owner, self.company, department, "Biên kịch", "Viết nội dung rõ ràng")
        with self.store.connect() as connection:
            role = connection.execute("SELECT id FROM roles WHERE department_id=?", (department,)).fetchone()[0]
        self.agent = self.store.add_agent(self.owner, self.company, role, "NEO An", 0)
        model = self.store.add_model(self.owner, self.company, "Text", "http://127.0.0.1:1/v1", "test", "text", "")
        self.store.set_department_model(self.owner, self.company, department, model)

    def test_tenure_uses_database_origin_and_read_mail_deletion_keeps_task(self):
        from uuid import uuid4
        with self.store.connect() as connection:
            connection.execute("UPDATE database_meta SET value=datetime('now','-95 days') WHERE key='created_at'")
            connection.execute("UPDATE agents SET created_at=CURRENT_TIMESTAMP WHERE id=?", (self.agent,))
            task_id = str(uuid4())
            connection.execute("INSERT INTO tasks(id,company_id,agent_id,title,brief) VALUES (?,?,?,?,?)",
                               (task_id,self.company,self.agent,'Kiểm tra thư','Nội dung'))
            mail_id = self.store._mail(connection,self.company,self.agent,'work','Đã giao việc','Nội dung',task_id=task_id)
        self.assertGreaterEqual(self.store.office_finances(self.owner,self.company)[self.agent]['tenure_days'],94)
        with self.assertRaises(ValueError):
            self.store.delete_read_office_mail(self.owner,self.company,mail_id)
        stranger=self.store.register('stranger-mail@test.local','a long test password')
        with self.assertRaises(NotFound):
            self.store.delete_read_office_mail(stranger,self.company,mail_id)
        self.store.mark_office_mail_read(self.owner,self.company,mail_id)
        self.store.delete_read_office_mail(self.owner,self.company,mail_id)
        with self.store.connect() as connection:
            self.assertIsNone(connection.execute('SELECT 1 FROM office_mail WHERE id=?',(mail_id,)).fetchone())
            self.assertIsNotNone(connection.execute('SELECT 1 FROM tasks WHERE id=?',(task_id,)).fetchone())

    def test_task_draft_review_salary_and_promotion_once(self):
        tasks = []
        for number in range(5):
            task_id = self.store.add_task(self.owner, self.company, self.agent, f"Viết cảnh {number}")
            tasks.append(task_id)
            with patch("ai_neo.workers.transport.request_json", return_value={
                "choices": [{"message": {"content": f"Bản nháp cảnh {number}"}}],
                "usage": {"prompt_tokens": 10, "completion_tokens": 10},
            }):
                self.assertTrue(work_once(self.store))
            _, rows = self.store.company_team(self.owner, self.company)
            self.assertEqual(next(row for row in rows if row["id"] == task_id)["output_status"], "review")
            self.store.complete_task(self.owner, self.company, task_id, rating=5)
        wallet = self.store.office_finances(self.owner, self.company)[self.agent]
        self.assertEqual((wallet["balance"], wallet["debt"], wallet["level"], wallet["salary"]), (150, 0, 2, 40))
        self.assertEqual(wallet["earned"], 150)
        with self.assertRaises(NotFound):
            self.store.complete_task(self.owner, self.company, tasks[0], rating=5)
        self.assertEqual(self.store.office_finances(self.owner, self.company)[self.agent]["balance"], 150)
        mails = self.store.office_mailbox(self.owner, self.company)
        self.assertTrue(any(mail["kind"] == "promotion" for mail in mails))
        self.assertEqual(sum(mail["kind"] == "work" for mail in mails), 5)
        receipts = [mail for mail in mails if mail['kind'] == 'work']
        self.assertEqual({mail['task_id'] for mail in receipts}, set(tasks))
        self.assertTrue(all(mail['task_status'] == 'done' for mail in receipts))
        # Older receipts retain their read status and salary while gaining a result link.
        with self.store.connect() as connection:
            connection.execute("UPDATE office_mail SET task_id=NULL,is_read=1 WHERE kind='work'")
        self.store.repair_completed_work_mail()
        self.store.repair_completed_work_mail()
        receipts = [mail for mail in self.store.office_mailbox(self.owner, self.company) if mail['kind'] == 'work']
        self.assertEqual({mail['task_id'] for mail in receipts}, set(tasks))
        self.assertTrue(all(mail['is_read'] == 1 for mail in receipts))
        self.assertEqual(self.store.office_finances(self.owner, self.company)[self.agent]['earned'], 150)

    def test_missing_text_model_waits_and_resumes_after_assignment(self):
        with self.store.connect() as db:
            department_id = db.execute('''SELECT r.department_id FROM agents a JOIN roles r ON r.id=a.role_id
                                          WHERE a.id=?''', (self.agent,)).fetchone()[0]
        model_id = self.store.models(self.owner, self.company)[0]['id']
        self.store.set_department_model(self.owner, self.company, department_id, '')
        task = self.store.add_task(self.owner, self.company, self.agent, 'Viết brief')
        self.assertIsNone(self.store.claim_office_task())
        self.assertEqual(self.store.office_task_detail(self.owner, self.company, task)['output_status'], 'waiting_model')
        self.store.set_department_model(self.owner, self.company, department_id, model_id)
        self.assertEqual(self.store.office_task_detail(self.owner, self.company, task)['output_status'], 'queued')
        self.assertEqual(self.store.claim_office_task()['task_id'], task)

    def test_real_work_overrides_leisure_and_late_idle_model_response(self):
        with self.store.connect() as connection:
            connection.execute("UPDATE agents SET npc_activity='Đang thư giãn tại quán trà sữa',npc_place=0 WHERE id=?", (self.agent,))
            connection.execute("INSERT INTO office_visits(id,company_id,agent_id,place,kind,due_at) VALUES ('visit',?,?,0,'food',?)",
                               (self.company, self.agent, int(time.time()) + 150))
        task = self.store.add_task(self.owner, self.company, self.agent, 'Kịch bản samurai 1 phút')
        self.store.update_npc(self.agent, 'Tỉ mỉ', 'Đang thư giãn', 'Trà ngon quá', 0, idle=True)
        def current():
            return next(a for a in self.store.company_team(self.owner, self.company)[0] if a['id'] == self.agent)
        self.assertEqual(current()['work']['status'], 'queued')
        self.assertIn('chờ xử lý', current()['npc_activity'])
        self.assertIsNone(current()['npc_place'])
        self.assertEqual(current()['npc_speech'], '')
        with self.store.connect() as connection:
            self.assertEqual(connection.execute("SELECT status FROM office_visits WHERE id='visit'").fetchone()[0], 'cancelled')
        self.store.claim_office_task()
        self.assertEqual(current()['work']['status'], 'running')
        self.store.finish_office_task(task, 'Cảnh 1: Trận chiến cuối cùng. Hết phim.')
        self.assertEqual(current()['work']['status'], 'review')
        self.assertIn('chờ bạn duyệt', self.store.chat_context(self.owner, self.company, self.agent)['activity'])
        self.assertEqual(self.store.office_finances(self.owner, self.company)[self.agent]['earned'], 0)
        with self.assertRaises(ValueError):
            self.store.retry_office_task(self.owner, self.company, task)
        self.store.complete_task(self.owner, self.company, task)
        self.assertIsNone(current()['work'])
        self.assertEqual(self.store.agent_office_tasks(self.owner, self.company, self.agent)[0]['status'], 'done')

    def test_legacy_draft_mail_is_repaired_once_without_running_or_paying(self):
        task = self.store.add_task(self.owner, self.company, self.agent, 'Samurai')
        content = 'Bản kịch bản đầy đủ. ' * 300
        with self.store.connect() as connection:
            connection.execute("UPDATE task_outputs SET status='review',result_text=? WHERE task_id=?", (content, task))
            mail_id = self.store._mail(connection, self.company, self.agent, 'draft', 'Bản nháp cần duyệt: Samurai', 'Hãy mở mục Công việc.')
            connection.execute('UPDATE office_mail SET is_read=1 WHERE id=?', (mail_id,))
        self.store.repair_office_task_mail()
        mail = next(m for m in self.store.office_mailbox(self.owner, self.company) if m['id'] == mail_id)
        self.assertEqual(mail['task_id'], task)
        self.assertEqual(mail['task_status'], 'review')
        self.assertIn('Bản kịch bản đầy đủ.', mail['body'])
        self.assertEqual(mail['is_read'], 0)
        self.assertEqual(self.store.agent_office_tasks(self.owner, self.company, self.agent)[0]['result'], content)
        self.store.mark_office_mail_read(self.owner, self.company, mail_id)
        self.store.repair_office_task_mail()
        mails = self.store.office_mailbox(self.owner, self.company)
        self.assertEqual(len(mails), 1)
        self.assertEqual(mails[0]['is_read'], 1)
        self.assertEqual(self.store.office_finances(self.owner, self.company)[self.agent]['earned'], 0)

    def test_missing_model_and_provider_error_report_to_mail_and_retry_once(self):
        with self.store.connect() as connection:
            connection.execute('UPDATE departments SET model_id=NULL WHERE company_id=?', (self.company,))
        task = self.store.add_task(self.owner, self.company, self.agent, 'Viết kịch bản')
        self.assertIsNone(self.store.claim_office_task())
        mail = self.store.office_mailbox(self.owner, self.company)[0]
        self.assertEqual((mail['kind'], mail['task_id'], mail['task_status']), ('task_error', task, 'waiting_model'))
        with self.assertRaises(ValueError):
            self.store.retry_office_task(self.owner, self.company, task)
        with self.store.connect() as connection:
            department_id = connection.execute('''SELECT r.department_id FROM agents a JOIN roles r ON r.id=a.role_id
                WHERE a.id=?''', (self.agent,)).fetchone()[0]
        self.store.set_department_model(self.owner, self.company, department_id,
                                        self.store.models(self.owner, self.company)[0]['id'])
        self.assertEqual(self.store.claim_office_task()['task_id'], task)
        self.store.finish_office_task(task, '', 'HTTP 429')
        self.assertEqual(len(self.store.office_mailbox(self.owner, self.company)), 1)
        self.store.retry_office_task(self.owner, self.company, task)
        self.store.finish_office_task(task, 'Bản nháp hoàn chỉnh')
        mail = self.store.office_mailbox(self.owner, self.company)[0]
        self.assertEqual((mail['kind'], mail['task_status']), ('draft', 'review'))

    def test_truncated_output_is_retried_and_never_submitted_as_complete(self):
        partial = {'choices': [{'finish_reason': 'length', 'message': {'content': 'Đoạn bị cắt'}}],
                   'usage': {'prompt_tokens': 4, 'completion_tokens': 8}}
        final = {'choices': [{'finish_reason': 'stop', 'message': {'content': 'Kịch bản đầy đủ. Hết.'}}]}
        task = self.store.add_task(self.owner, self.company, self.agent, 'Samurai')
        with patch('ai_neo.workers.transport.request_json', side_effect=[partial, final]) as model:
            self.assertTrue(work_once(self.store))
        self.assertEqual([call.args[1]['max_tokens'] for call in model.call_args_list], [4096, 8192])
        result = self.store.agent_office_tasks(self.owner, self.company, self.agent)[0]
        self.assertEqual((result['status'], result['result']), ('review', 'Kịch bản đầy đủ. Hết.'))
        self.store.complete_task(self.owner, self.company, task)
        task = self.store.add_task(self.owner, self.company, self.agent, 'Quá dài')
        with patch('ai_neo.workers.transport.request_json', return_value=partial) as model:
            self.assertTrue(work_once(self.store))
        self.assertEqual(model.call_count, 2)
        result = self.store.agent_office_tasks(self.owner, self.company, self.agent)[0]
        self.assertEqual(result['status'], 'error')
        self.assertIn('bị cắt', result['error'])
        self.assertEqual(result['result'], '')
        with self.assertRaises(ValueError):
            self.store.complete_task(self.owner, self.company, task)

    def test_idle_loan_food_repayment_and_owner_scoping(self):
        with self.store.connect() as connection:
            connection.execute("INSERT INTO agent_finances(agent_id,company_id,hunger) VALUES (?,?,70)",
                               (self.agent, self.company))
            for row in connection.execute("SELECT id FROM agents WHERE company_id=? AND id!=?",
                                          (self.company, self.agent)).fetchall():
                connection.execute("INSERT INTO agent_finances(agent_id,company_id,next_leisure_at) VALUES (?,?,?)",
                                   (row["id"], self.company, 2_000_000_000))
        now = 1_800_000_000
        self.assertTrue(self.store.economy_cycle(now))
        wallet = self.store.office_finances(self.owner, self.company)[self.agent]
        self.assertEqual((wallet["balance"], wallet["debt"]), (0, 0))
        bank_visit = wallet['visit']['id']
        with patch('ai_neo.office_economy.visits.time.time', return_value=now + 30):
            lines = self.store.arrive_office_place(self.owner, self.company, self.agent, 4, bank_visit)['lines']
            again = self.store.arrive_office_place(self.owner, self.company, self.agent, 4, bank_visit)['lines']
        self.assertEqual(lines, again)
        self.assertEqual([line['speaker_kind'] for line in lines], ['agent', 'vendor'])
        wallet = self.store.office_finances(self.owner, self.company)[self.agent]
        self.assertEqual((wallet["balance"], wallet["debt"]), (20, 20))
        self.assertEqual(wallet['visit']['kind'], 'food')
        self.store.update_npc(self.agent, 'vui', 'Đi chơi', 'Muốn chơi quá', 3, idle=True)
        with self.store.connect() as connection:
            self.assertEqual(connection.execute("SELECT npc_place FROM agents WHERE id=?", (self.agent,)).fetchone()[0], wallet['visit']['place'])
            item=json.loads(connection.execute('SELECT item_snapshot FROM office_visits WHERE id=?',(wallet['visit']['id'],)).fetchone()[0])
        # An offline arrival queues service first; only completion consumes coins and hunger.
        self.assertTrue(self.store.economy_cycle(now + 181))
        self.assertEqual(self.store.office_finances(self.owner,self.company)[self.agent]['balance'],20)
        self.assertTrue(self.store.economy_cycle(now + 240))
        wallet = self.store.office_finances(self.owner, self.company)[self.agent]
        self.assertEqual((wallet["balance"], wallet["debt"], wallet["hunger"]), (20-item['charged_price'], 20, 82-item['hunger']))
        task_id = self.store.add_task(self.owner, self.company, self.agent, "Viết cảnh trả nợ")
        self.store.finish_office_task(task_id, "Đã viết bản nháp")
        self.store.complete_task(self.owner, self.company, task_id, rating=4)
        wallet = self.store.office_finances(self.owner, self.company)[self.agent]
        self.assertEqual((wallet["balance"], wallet["debt"]), (43-item['charged_price'], 13))
        stranger = self.store.register("other@office.test", "a long test password")
        with self.assertRaises(NotFound):
            self.store.office_mailbox(stranger, self.company)
        with self.assertRaises(NotFound):
            self.store.chat_context(stranger, self.company, self.agent)

    def test_credit_limit_and_busy_employee_do_not_borrow(self):
        now = int(time.time())
        with self.store.connect() as connection:
            connection.execute("INSERT INTO agent_finances(agent_id,company_id,hunger,debt) VALUES (?,?,80,60)", (self.agent, self.company))
        while self.store.economy_cycle(now):
            pass
        wallet = self.store.office_finances(self.owner, self.company)[self.agent]
        self.assertIsNone(wallet['visit'])
        self.assertEqual((wallet['balance'], wallet['debt']), (0, 60))
        with self.store.connect() as connection:
            connection.execute('UPDATE agent_finances SET debt=0,next_leisure_at=0 WHERE agent_id=?', (self.agent,))
        self.store.economy_cycle(now + 1)
        visit = self.store.office_finances(self.owner, self.company)[self.agent]['visit']
        self.assertEqual(visit['kind'], 'loan')
        # Ordinary work interrupts a break; critical hunger is covered separately.
        with self.store.connect() as connection:
            connection.execute('UPDATE agent_finances SET hunger=60 WHERE agent_id=?', (self.agent,))
        self.store.add_task(self.owner, self.company, self.agent, 'Viết kịch bản')
        result = self.store.arrive_office_place(self.owner, self.company, self.agent, 4, visit['id'])
        self.assertEqual(result['lines'], [])
        wallet = self.store.office_finances(self.owner, self.company)[self.agent]
        self.assertEqual((wallet['balance'], wallet['debt']), (0, 0))
        self.assertIsNone(wallet['visit'])

    def test_visible_office_waits_for_arrival_then_offline_resumes(self):
        now = int(time.time())
        with self.store.connect() as connection:
            for row in connection.execute('SELECT id FROM agents WHERE company_id=?', (self.company,)).fetchall():
                connection.execute('INSERT INTO agent_finances(agent_id,company_id,hunger,next_leisure_at,needs_updated_at) VALUES (?,?,70,?,?)',
                                   (row['id'], self.company, 0 if row['id'] == self.agent else now + 10000, now))
        self.store.economy_cycle(now)
        with patch('ai_neo.office_economy.visits.time.time', return_value=now + 150):
            self.store.office_presence(self.owner, self.company)
        self.assertFalse(self.store.economy_cycle(now + 151))
        self.assertEqual(self.store.office_finances(self.owner, self.company)[self.agent]['balance'], 0)
        self.assertTrue(self.store.economy_cycle(now + 186))
        wallet = self.store.office_finances(self.owner, self.company)[self.agent]
        self.assertEqual((wallet['balance'], wallet['debt'], wallet['visit']['kind']), (20, 20, 'food'))

    def test_arrival_greets_vendor_and_is_scoped_to_owner(self):
        with self.store.connect() as connection:
            connection.execute('UPDATE agents SET npc_place=2 WHERE id=?', (self.agent,))
        result = self.store.arrive_office_place(self.owner, self.company, self.agent, 2)
        self.assertEqual([line['speaker_kind'] for line in result['lines']], ['agent', 'vendor'])
        self.assertEqual(result['lines'][1]['speaker_id'], '2')
        self.assertEqual(result['lines'], self.store.arrive_office_place(self.owner, self.company, self.agent, 2)['lines'])
        self.assertEqual(self.store.arrive_office_place(self.owner, self.company, self.agent, 0)['lines'], [])
        stranger = self.store.register('arrival-stranger@test.example', 'a long test password')
        with self.assertRaises(NotFound):
            self.store.arrive_office_place(stranger, self.company, self.agent, 2)

    def test_chat_history_and_director_mail(self):
        self.store.save_agent_chat(self.owner, self.company, self.agent, "Chào bạn", "Xin chào khách hàng")
        context = self.store.chat_context(self.owner, self.company, self.agent)
        self.assertEqual(context["history"][0]["answer"], "Xin chào khách hàng")
        self.store.director_audit()
        self.store.director_audit()
        self.assertEqual(sum(mail["kind"] == "director" for mail in self.store.office_mailbox(self.owner, self.company)), 1)

    def test_director_report_uses_vietnam_day_for_utc_timestamps(self):
        with patch('ai_neo.office_economy.director.datetime') as clock:
            clock.now.return_value = datetime(2026, 11, 17, 0, 5, tzinfo=ZoneInfo('Asia/Ho_Chi_Minh'))
            self.store.director_audit()
            with self.store.connect() as db:
                db.execute("UPDATE office_mail SET created_at='2026-11-16 17:05:00' WHERE kind='director'")
            self.store.director_audit()
            self.assertEqual(sum(m['kind'] == 'director' for m in self.store.office_mailbox(self.owner, self.company)), 1)
            clock.now.return_value = datetime(2026, 11, 18, 0, 5, tzinfo=ZoneInfo('Asia/Ho_Chi_Minh'))
            self.store.director_audit()
            self.assertEqual(sum(m['kind'] == 'director' for m in self.store.office_mailbox(self.owner, self.company)), 2)

    def test_social_model_stays_local_even_with_external_connection(self):
        with patch.dict(os.environ, {"NEO_SOCIAL_PROVIDER": "openrouter_free"}):
            context = self.store.chat_context(self.owner, self.company, self.agent)
            self.assertEqual(context["social_transport"], "ollama")
            self.assertIsNone(context["model_id"])
            self.store.add_model(self.owner, self.company, "Free", "https://openrouter.ai/api/v1",
                                 "openrouter/free", "text", "", api_key="test-free-key")
            context = self.store.chat_context(self.owner, self.company, self.agent)
            self.assertEqual(context["social_transport"], "ollama")
            self.assertIsNone(context["model_id"])
            self.assertEqual(context["model_name"], "qwen3:1.7b")
            self.assertEqual(self.store.social_model_for_company(self.owner, self.company)["provider"],
                             "Ollama nội bộ")
            with patch("ai_neo.workers.transport.request_json", return_value={
                "message": {"content": "Xin chào!"}, "prompt_eval_count": 5, "eval_count": 3,
            }) as call:
                self.assertEqual(run_social_chat(self.store, context, [
                    {"role": "user", "content": "Chào"}], source="chat"), "Xin chào!")
            self.assertEqual(call.call_args.args[0], "http://ollama:11434/api/chat")
            self.assertNotIn("test-free-key", str(call.call_args))
            with self.store.connect() as connection:
                usage = connection.execute("SELECT model_id,estimated_cost_usd FROM model_usage WHERE source='chat'").fetchone()
            self.assertEqual(tuple(usage), (None, 0))

    def test_mail_reply_creates_agent_task_and_returns_draft_in_same_thread(self):
        with self.store.connect() as connection:
            mail_id = self.store._mail(connection, self.company, self.agent, "idle", "Xin việc mới",
                                       "Tôi đang rảnh và muốn viết kịch bản.")
        task_id = self.store.reply_office_mail(self.owner, self.company, mail_id,
                                                "Viết cảnh mở đầu trong quán trà sữa.")
        with patch("ai_neo.workers.transport.request_json", return_value={
            "choices": [{"message": {"content": "Cảnh mở đầu: nhân vật bước vào quán."}}],
            "usage": {"prompt_tokens": 12, "completion_tokens": 9},
        }) as model:
            self.assertTrue(work_once(self.store))
        prompt = model.call_args.args[1]["messages"][1]["content"]
        self.assertIn("Viết cảnh mở đầu trong quán trà sữa", prompt)
        self.assertIn("Tôi đang rảnh", prompt)
        mail = next(item for item in self.store.office_mailbox(self.owner, self.company) if item["id"] == mail_id)
        self.assertEqual([reply["kind"] for reply in mail["replies"]], ["owner_reply", "draft"])
        self.assertEqual(mail["replies"][1]["body"], "Cảnh mở đầu: nhân vật bước vào quán.")
        self.assertEqual(mail["replies"][0]["task_status"], "review")
        self.store.mark_office_mail_read(self.owner, self.company, mail_id)
        mail = next(item for item in self.store.office_mailbox(self.owner, self.company) if item["id"] == mail_id)
        self.assertTrue(mail["is_read"] and all(reply["is_read"] for reply in mail["replies"]))
        self.store.complete_task(self.owner, self.company, task_id)
        stranger = self.store.register("mail-stranger@office.test", "a long test password")
        with self.assertRaises(NotFound):
            self.store.reply_office_mail(stranger, self.company, mail_id, "Làm việc khác")

    def test_director_mail_has_chart_data(self):
        self.store.director_audit()
        report = next(mail["report"] for mail in self.store.office_mailbox(self.owner, self.company)
                      if mail["kind"] == "director")
        self.assertGreaterEqual(report["totals"]["staff"], 1)
        self.assertEqual(report["departments"][0]["name"], "Nội dung")
        self.assertEqual(report["top_agents"][0]["level"], 1)
        with self.store.connect() as connection:
            connection.execute("UPDATE office_mail SET report_json='',body='Báo cáo cũ' WHERE kind='director'")
        self.store.director_audit()
        updated = next(mail for mail in self.store.office_mailbox(self.owner, self.company)
                       if mail["kind"] == "director")
        self.assertEqual(updated["report"]["totals"]["staff"], report["totals"]["staff"])
        self.assertNotIn("Báo cáo cũ", updated["body"])

    def test_local_vendor_dialogue_is_visible_and_does_not_change_wallet(self):
        with self.store.connect() as connection:
            connection.execute("UPDATE agents SET npc_place=0 WHERE id=?", (self.agent,))
        before = self.store.office_finances(self.owner, self.company)[self.agent]
        with patch("ai_neo.workers.transport.request_json", return_value={
            "response": json.dumps({"employee_line": "Cho tôi xem thực đơn trà sữa nhé.",
                                    "reply_line": "Hôm nay có trà đào và trà sữa trân châu."}),
            "prompt_eval_count": 22, "eval_count": 17,
        }) as model:
            self.assertTrue(conversation_once(self.store))
        self.assertIn("ollama", model.call_args.args[0])
        self.assertFalse(conversation_once(self.store))
        dialogue = self.store.recent_office_dialogues(self.owner, self.company)
        self.assertEqual([line["speaker_kind"] for line in dialogue], ["agent", "vendor"])
        self.assertEqual(dialogue[1]["speaker_name"], "Chủ quán trà sữa")
        self.assertEqual(dialogue[0]["turn_id"], dialogue[1]["turn_id"])
        with self.store.connect() as connection:
            self.assertEqual(connection.execute("SELECT npc_speech FROM agents WHERE id=?",
                                                (self.agent,)).fetchone()[0], "")
        after = self.store.office_finances(self.owner, self.company)[self.agent]
        self.assertEqual((before["balance"], before["debt"]), (after["balance"], after["debt"]))
        stranger = self.store.register("dialogue-visitor@office.test", "a long test password")
        with self.assertRaises(NotFound):
            self.store.recent_office_dialogues(stranger, self.company)

    def test_stilted_vendor_greeting_is_rewritten_in_character(self):
        with self.store.connect() as connection:
            connection.execute("UPDATE agents SET npc_place=2,npc_personality='Trầm tính, mê điện ảnh' WHERE id=?",
                               (self.agent,))
        bad = {"response": json.dumps({"employee_line": "Xin chào bạn quán hủ tiếu, có việc gì không?",
                                        "reply_line": "Hủ tiếu 11 xu."})}
        good = {"response": json.dumps({"employee_line": "Cho mình thêm chút hành nhé, hôm nay quay cảnh đêm lạnh quá.",
                                         "reply_line": "Ừ, tôi để thêm hành. Cảnh đêm chắc vất vả lắm?"})}
        with patch("ai_neo.workers.transport.request_json", side_effect=[bad, good]) as model:
            self.assertTrue(conversation_once(self.store))
        self.assertEqual(model.call_count, 2)
        prompt = model.call_args_list[0].args[1]["prompt"]
        self.assertIn("Trầm tính, mê điện ảnh", prompt)
        self.assertIn("điềm đạm, ít lời", prompt)
        self.assertIn("Chỉ khi khách hỏi món hoặc giá", prompt)
        lines = self.store.recent_office_dialogues(self.owner, self.company)
        self.assertEqual(lines[0]["text"], "Cho mình thêm chút hành nhé, hôm nay quay cảnh đêm lạnh quá.")
        self.assertEqual(lines[1]["text"], "Ừ, tôi để thêm hành. Cảnh đêm chắc vất vả lắm?")

    def test_repeated_stilted_output_uses_natural_vendor_fallback(self):
        with self.store.connect() as connection:
            connection.execute("UPDATE agents SET npc_place=2 WHERE id=?", (self.agent,))
        bad = {"response": json.dumps({"employee_line": "Xin chào bạn quán hủ tiếu, có việc gì không?",
                                        "reply_line": "Hủ tiếu 11 xu."})}
        with patch("ai_neo.workers.transport.request_json", return_value=bad) as model:
            self.assertTrue(conversation_once(self.store))
        self.assertEqual(model.call_count, 2)
        lines = self.store.recent_office_dialogues(self.owner, self.company)
        self.assertEqual(len(lines), 2)
        self.assertEqual(len(lines), 2)
        self.assertFalse(_dialogue_stiff(lines[0]["text"], lines[1]["text"]))
        self.assertNotIn("xu", lines[1]["text"].lower())

    def test_vendor_speaking_like_the_customer_uses_fallback(self):
        with self.store.connect() as connection:
            connection.execute("UPDATE agents SET npc_place=2 WHERE id=?", (self.agent,))
        confused = {"response": json.dumps({
            "employee_line": "Mình đang ở quán hủ tiếu, có ai muốn thử món mới không?",
            "reply_line": "Không, mình đang đói, muốn thử xem có vừa miệng không?",
        })}
        with patch("ai_neo.workers.transport.request_json", return_value=confused):
            self.assertTrue(conversation_once(self.store))
        lines = self.store.recent_office_dialogues(self.owner, self.company)
        self.assertEqual(len(lines), 2)
        self.assertFalse(_dialogue_stiff(lines[0]["text"], lines[1]["text"]))
        self.assertNotIn("mình đang đói", lines[1]["text"].lower())

    def test_model_narration_is_not_shown_as_conversation(self):
        with self.store.connect() as connection:
            connection.execute("UPDATE agents SET npc_place=2 WHERE id=?", (self.agent,))
        narration = {"response": json.dumps({
            "employee_line": "NEO An đứng bên quầy, nhìn khách rồi im lặng một lúc.",
            "reply_line": "Một người bước vào cửa hàng rồi hỏi chủ quán về món ăn.",
        })}
        with patch("ai_neo.workers.transport.request_json", return_value=narration):
            self.assertTrue(conversation_once(self.store))
        lines = self.store.recent_office_dialogues(self.owner, self.company)
        self.assertEqual(len(lines), 2)
        self.assertFalse(_dialogue_stiff(lines[0]["text"], lines[1]["text"]))
        self.assertNotIn("một người", lines[1]["text"].lower())

    def test_employee_dialogue_and_profile_fields(self):
        with self.store.connect() as connection:
            role_id = connection.execute("SELECT role_id FROM agents WHERE id=?", (self.agent,)).fetchone()[0]
            connection.execute("INSERT INTO office_dialogue_state(company_id,next_at,turn_count) VALUES (?,0,1)",
                               (self.company,))
            connection.execute("UPDATE agents SET npc_plan='Viết cảnh mới',npc_wish='Đạo diễn phim' WHERE id=?",
                               (self.agent,))
        self.store.add_agent(self.owner, self.company, role_id, "NEO Bình", 1)
        with patch("ai_neo.workers.transport.request_json", return_value={
            "response": json.dumps({"employee_line": "Cảnh mở đầu nên nhanh hơn.",
                                    "reply_line": "Tôi sẽ kiểm tra nhịp dựng."}),
        }):
            self.assertTrue(conversation_once(self.store))
        dialogue = self.store.recent_office_dialogues(self.owner, self.company)
        self.assertEqual([line["speaker_kind"] for line in dialogue], ["agent", "agent"])
        agents, _ = self.store.company_team(self.owner, self.company)
        row = next(agent for agent in agents if agent["id"] == self.agent)
        self.assertEqual((row["npc_plan"], row["npc_wish"]), ("Viết cảnh mới", "Đạo diễn phim"))
        self.assertEqual(row["role_responsibilities"], "Viết nội dung rõ ràng")
        wallet = self.store.office_finances(self.owner, self.company)[self.agent]
        self.assertIn("health", wallet)
        self.assertEqual(wallet["earned"], 0)


if __name__ == "__main__":
    unittest.main()
