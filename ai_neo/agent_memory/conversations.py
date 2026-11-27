"""Conversation context, idempotent chat leases and task assignment."""

import json
import re
import time
from uuid import uuid4
from .common import ChatBusy, normalized
from .chat_queue import CHAT_LEASE_SECONDS, QUEUE_WAIT_SECONDS, request_payload, chat_error


class ConversationsMixin:
    @staticmethod
    def _chat_agent(connection, company_id, agent_id):
        from ai_neo.errors import NotFound
        if not connection.execute("SELECT 1 FROM agents WHERE id=? AND company_id=? AND status='active'", (agent_id,company_id)).fetchone():
            raise NotFound

    @staticmethod
    def _work_agent(connection, company_id, agent_id):
        ConversationsMixin._chat_agent(connection, company_id, agent_id)
        row = connection.execute('SELECT system_key FROM agents WHERE id=? AND company_id=?', (agent_id, company_id)).fetchone()
        if row['system_key']:
            raise ValueError('Nhân sự ISO/IT dùng luồng hệ thống và tư vấn; hãy giao công việc nghiệp vụ cho nhân viên chuyên môn.')

    def chat_history(self, owner_id, company_id, agent_id, before=None):
        with self.connect() as connection:
            self._owned(connection, owner_id, company_id)
            self._chat_agent(connection, company_id, agent_id)
            rows = [dict(r) for r in connection.execute('''SELECT rowid AS cursor,id,question,answer,created_at,actions_json
                FROM agent_chats WHERE company_id=? AND agent_id=? AND user_id=? AND rowid<?
                ORDER BY rowid DESC LIMIT 31''', (company_id,agent_id,owner_id,before or 9223372036854775807))]
            more = len(rows) > 30
            rows = rows[:30][::-1]
            for row in rows:
                row.update(json.loads(row.pop('actions_json')))
            pending = [dict(request_payload(r), question=r['question']) for r in connection.execute('''SELECT * FROM agent_chat_requests
                WHERE company_id=? AND agent_id=? AND user_id=? AND status<>'complete' ORDER BY updated_at DESC''',
                (company_id,agent_id,owner_id))]
            return {'history': rows, 'before': rows[0]['cursor'] if more else None, 'pending': pending}

    def conversation_memory(self, owner_id, company_id, agent_id, question):
        """Retrieve exact earlier user statements, never LLM-invented summaries."""
        with self.connect() as connection:
            self._owned(connection, owner_id, company_id)
            self._chat_agent(connection, company_id, agent_id)
            rows = [dict(r) for r in connection.execute('''SELECT rowid,id,question,answer,actions_json,created_at FROM agent_chats
                WHERE company_id=? AND agent_id=? AND user_id=? ORDER BY rowid''', (company_id,agent_id,owner_id))]
            roster = [dict(r) for r in connection.execute('''SELECT a.id,a.name,r.title AS role,d.name AS department
                FROM agents a JOIN roles r ON r.id=a.role_id JOIN departments d ON d.id=r.department_id
                WHERE a.company_id=? AND a.status='active' ORDER BY a.studio_key='',a.rowid''', (company_id,))]
            unanswered = [dict(r) for r in connection.execute('''SELECT question,datetime(updated_at,'unixepoch') AS at
                FROM agent_chat_requests WHERE company_id=? AND agent_id=? AND user_id=? AND status='error'
                AND question<>? ORDER BY updated_at DESC LIMIT 6''', (company_id,agent_id,owner_id,question))][::-1]
        words = set(re.findall(r'\w{3,}', normalized(question)))
        def score(row):
            text = normalized(row['question'])
            overlap = len(words & set(re.findall(r'\w{3,}', text)))
            important = bool(re.search(r'\b(ten|phut|nhan vat|yeu cau|toi muon|toi thich|phong cach|khong dung|luu y)\b', text))
            return overlap * 5 + important * 3
        older = rows[:-12]
        chosen = sorted(older, key=lambda r: (score(r),r['rowid']), reverse=True)[:12]
        if older and older[0] not in chosen:
            chosen.append(older[0])
        chosen.sort(key=lambda r:r['rowid'])
        return {'history': rows[-12:], 'earlier': sorted([{'question':r['question'],'at':r['created_at']} for r in chosen] + unanswered, key=lambda r:r['at']),
                'roster': roster}

    def begin_chat(self, owner_id, company_id, agent_id, request_id, question):
        self.check_guardrail(owner_id, company_id, 'chat_input', question)
        if not re.fullmatch(r'[A-Za-z0-9_-]{8,80}', request_id):
            raise ValueError('Mã lượt chat không hợp lệ.')
        key = (company_id,agent_id,owner_id,request_id)
        now, lease = int(time.time()), str(uuid4())
        with self.connect() as connection:
            connection.execute('BEGIN IMMEDIATE')
            self._owned(connection, owner_id, company_id)
            self._chat_agent(connection, company_id, agent_id)
            old = connection.execute('SELECT * FROM agent_chat_requests WHERE company_id=? AND agent_id=? AND user_id=? AND request_id=?',key).fetchone()
            if old and old['question'] != question:
                raise ValueError('Mã lượt chat đã dùng cho nội dung khác.')
            if old and old['status'] == 'complete':
                return None, json.loads(old['response_json'])
            if connection.execute("""SELECT 1 FROM agent_chat_requests WHERE company_id=? AND agent_id=? AND user_id=?
                AND ((status='pending' AND updated_at>?) OR (status='queued' AND queued_at>?))""",
                (*key[:3],now-CHAT_LEASE_SECONDS,now-QUEUE_WAIT_SECONDS)).fetchone():
                raise ChatBusy('Nhân viên đang trả lời một lượt chat. Hãy đợi rồi gửi lại.')
            connection.execute('''INSERT INTO agent_chat_requests(company_id,agent_id,user_id,request_id,question,status,lease,updated_at)
                VALUES (?,?,?,?,?,'pending',?,?) ON CONFLICT(company_id,agent_id,user_id,request_id)
                DO UPDATE SET status='pending',lease=excluded.lease,updated_at=excluded.updated_at,error_text='' ''', (*key,question,lease,now))
        return lease, None

    def fail_chat(self, owner_id, company_id, agent_id, request_id, lease, error=None):
        with self.connect() as connection:
            connection.execute("UPDATE agent_chat_requests SET status='error',error_text=? WHERE company_id=? AND agent_id=? AND user_id=? AND request_id=? AND lease=? AND status='pending'",
                               (chat_error(error),company_id,agent_id,owner_id,request_id,lease))

    def finish_chat(self, owner_id, company_id, agent_id, request_id, lease, answer, assignments, proposals, brief_context, *, schedules=(), review=None, cancellation=None, supervision=False, suggestions=()):
        """The message, enqueue operations and retry receipt commit together."""
        self.check_guardrail(owner_id, company_id, 'agent_actions',
                             {'assignments': assignments, 'proposals': proposals, 'schedules': schedules})
        with self.connect() as connection:
            connection.execute('BEGIN IMMEDIATE')
            self._owned(connection, owner_id, company_id)
            self._chat_agent(connection, company_id, agent_id)
            key = (company_id,agent_id,owner_id,request_id)
            request = connection.execute('SELECT * FROM agent_chat_requests WHERE company_id=? AND agent_id=? AND user_id=? AND request_id=?', key).fetchone()
            if not request or request['lease'] != lease or request['status'] != 'pending' or request['updated_at'] < time.time()-CHAT_LEASE_SECONDS:
                raise ChatBusy('Lượt chat này đã được xử lý hoặc thay thế. Hãy tải lại lịch sử.')
            actions, previous = [], None
            for item in assignments:
                self._work_agent(connection, company_id, item['agent_id'])
                task_id = str(uuid4())
                brief = f"Yêu cầu giao việc qua chat: {request['question']}\n\nNgữ cảnh người dùng đã cung cấp:\n{brief_context}\n\nPhần việc: {item['brief']}\nGửi bản nháp để người dùng duyệt."
                connection.execute('INSERT INTO tasks(id,company_id,agent_id,title,brief) VALUES (?,?,?,?,?)',
                                   (task_id,company_id,item['agent_id'],item['title'],brief))
                connection.execute('INSERT INTO task_outputs(task_id) VALUES (?)', (task_id,))
                if previous:
                    connection.execute('INSERT INTO office_task_dependencies VALUES (?,?)', (task_id,previous))
                previous = task_id
                self._sync_work_activity(connection,item['agent_id'])
                target = connection.execute('SELECT name FROM agents WHERE id=?', (item['agent_id'],)).fetchone()[0]
                actions.append({'task_id':task_id,'agent_id':item['agent_id'],'name':target,'title':item['title'],
                                'url':f'/companies/{company_id}?agent={item["agent_id"]}&task={task_id}'})
            saved_schedules = []
            if schedules:
                from ai_neo.agent_chat import valid_schedules
                from ai_neo.social_world.common import next_occurrence
                roster = [dict(id=row[0]) for row in connection.execute(
                    "SELECT id FROM agents WHERE company_id=? AND status='active' AND system_key=''", (company_id,))]
                for item in valid_schedules(list(schedules), roster):
                    schedule_id = str(uuid4())
                    next_run = next_occurrence(item['cadence'], item['interval_minutes'], item['local_time'], int(time.time()))
                    connection.execute('''INSERT INTO office_schedules
                        (id,company_id,title,brief,kind,agent_id,cadence,interval_minutes,local_time,next_run)
                        VALUES (?,?,?,?,'work',?,?,?,?,?)''',
                        (schedule_id, company_id, item['title'], item['brief'], item['agent_id'],
                         item['cadence'], item['interval_minutes'], item['local_time'], next_run))
                    saved_schedules.append({'id': schedule_id, 'title': item['title'], 'agent_id': item['agent_id'],
                                            'local_time': item['local_time'], 'cadence': item['cadence']})
            saved_review = None
            if review:
                if not isinstance(review, dict) or set(review) != {'job_id','revision','criteria','max_revisions'}:
                    raise ValueError('Yêu cầu giao quản lý duyệt không hợp lệ.')
                self._configure_character_review(connection, company_id, review['job_id'], review['revision'],
                                                 'manager', review['criteria'], review['max_revisions'])
                saved_review = {'job_id': review['job_id'], 'revision': review['revision'],
                                'url': f'/companies/{company_id}/workflow/jobs/{review["job_id"]}'}
            saved_cancel = None
            if cancellation:
                if not isinstance(cancellation, dict) or set(cancellation) != {'kind','id','revision'}:
                    raise ValueError('Yêu cầu hủy không hợp lệ.')
                if cancellation['kind'] == 'plan':
                    self.cancel_studio_plan(owner_id, company_id, cancellation['id'], cancellation['revision'], connection=connection)
                elif cancellation['kind'] == 'job':
                    self.cancel_studio_job(owner_id, company_id, cancellation['id'], cancellation['revision'], connection=connection)
                else:
                    raise ValueError('Loại yêu cầu hủy không hợp lệ.')
                saved_cancel = cancellation
            if actions:
                answer = 'Tôi đã tạo công việc từ nội dung mình trao đổi:\n' + '\n'.join(f"• {a['name']}: {a['title']}" for a in actions)
                answer += '\nBản nháp sẽ gửi về Mailbox để bạn duyệt.'
                if len(actions)>1:
                    answer += ' Việc sau chỉ bắt đầu khi bạn duyệt kết quả việc trước.'
            if saved_schedules:
                answer = 'Đã lưu lịch công việc: ' + '; '.join(
                    f"{item['title']} ({'mỗi ngày lúc ' + item['local_time'] if item['cadence'] == 'daily' else 'theo khoảng lặp'} giờ Việt Nam)"
                    for item in saved_schedules) + '. Kết quả từng lượt vẫn gửi về để bạn duyệt.'
            if saved_review:
                answer = ('Đã giao quản lý AI kiểm và duyệt ảnh nhân vật cho công việc này theo tiêu chí đã lưu. '
                          'Nếu ảnh không đọc được hoặc chưa đạt tiêu chí, công việc sẽ chuyển về để bạn xem.')
            if saved_cancel:
                answer = ('Đã hủy kế hoạch trong Liêm Studio; kết quả và lịch sử trước đó vẫn được giữ.'
                          if saved_cancel['kind'] == 'plan' else
                          'Đã hủy công việc trong Liêm Studio. Bạn có thể tạo phiên bản mới để làm lại.')
            saved_supervision = None
            if supervision:
                from ai_neo.office_economy.supervision import supervise
                saved_supervision = supervise(self, connection, company_id, agent_id, request['question'])
                answer = saved_supervision['answer']
            result = {'answer':answer, 'actions':actions, 'proposals':proposals, 'suggestions':list(suggestions),
                      'schedules':saved_schedules, 'review':saved_review, 'cancellation':saved_cancel, 'supervision':saved_supervision, 'request_id':request_id}
            connection.execute('INSERT INTO agent_chats(id,company_id,agent_id,user_id,question,answer,actions_json) VALUES (?,?,?,?,?,?,?)',
                (str(uuid4()),company_id,agent_id,owner_id,request['question'],answer,
                 json.dumps({'actions':actions,'proposals':proposals,'suggestions':list(suggestions),'schedules':saved_schedules,'review':saved_review,'cancellation':saved_cancel,'supervision':saved_supervision},ensure_ascii=False)))
            connection.execute("UPDATE agent_chat_requests SET status='complete',response_json=?,updated_at=? WHERE company_id=? AND agent_id=? AND user_id=? AND request_id=? AND lease=?",
                               (json.dumps(result,ensure_ascii=False),int(time.time()),*key,lease))
            connection.execute('UPDATE agents SET npc_speech=?,npc_updated_at=? WHERE id=?', (answer[:240],int(time.time()),agent_id))
            return result
