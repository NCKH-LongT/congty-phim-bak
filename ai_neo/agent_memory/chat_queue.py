"""Durable chat receipts: HTTP enqueues; bounded workers perform inference."""

import json
import re
import time
from uuid import uuid4
from .common import ChatBusy
from ai_neo.errors import NotFound
from ai_neo.resource_limits import resource_gate


CHAT_LEASE_SECONDS = 240
QUEUE_WAIT_SECONDS = 600
INTERRUPTED = 'Lượt trả lời bị gián đoạn hoặc quá hạn. Nội dung vẫn được lưu; bạn có thể thử lại cùng tin nhắn.'
NO_WORKER = 'Tin nhắn đã chờ quá lâu. Kiểm tra dịch vụ worker và hạn mức tài khoản, rồi thử lại.'


def chat_error(error):
    """Public diagnostics contain no provider response body or credentials."""
    text = str(error).lower()
    if isinstance(error, TimeoutError) or 'timed out' in text or 'timeout' in text:
        return 'Model trò chuyện phản hồi quá chậm. Kiểm tra tải Ollama/model miễn phí rồi thử lại.'
    if 'http 404' in text or 'model' in text and 'not found' in text:
        return 'Không tìm thấy model trò chuyện. Kiểm tra NEO_NPC_MODEL và model đã tải trong Ollama.'
    if 'http 429' in text:
        return 'Dịch vụ model đang giới hạn lượt gọi. Hãy đợi rồi thử lại.'
    if isinstance(error, OSError) or 'không kết nối' in text:
        return 'Không liên hệ được model trò chuyện. Kiểm tra kết nối Ollama hoặc model miễn phí.'
    if 'giới hạn token' in text:
        return 'Model chưa trả lời đầy đủ sau hai lần thử. Hãy gửi câu hỏi ngắn hơn hoặc đổi model trò chuyện.'
    return 'Chưa tạo được câu trả lời hợp lệ. Tin nhắn đã lưu; kiểm tra model trò chuyện và thử lại.'


def request_payload(row):
    now = time.time()
    state, error = row['status'], row['error_text']
    if state == 'pending' and row['updated_at'] < now - CHAT_LEASE_SECONDS:
        state, error = 'error', INTERRUPTED
    if state == 'queued' and row['queued_at'] < now - QUEUE_WAIT_SECONDS:
        state, error = 'error', NO_WORKER
    result = dict(status=state, request_id=row['request_id'], error=error,
                  updated_at=row['updated_at'], retry_after=2)
    if state == 'complete':
        result.update(json.loads(row['response_json']))
    return result


class ChatQueueMixin:
    @staticmethod
    def _validate_chat_request(request_id):
        if not re.fullmatch(r'[A-Za-z0-9_-]{8,80}', request_id):
            raise ValueError('Mã lượt chat không hợp lệ.')

    def enqueue_chat(self, owner, company, agent, request_id, question):
        self.check_guardrail(owner, company, 'chat_input', question)
        self._validate_chat_request(request_id)
        if not isinstance(question, str) or not question.strip() or len(question) > 2000:
            raise ValueError('Tin nhắn phải có nội dung và tối đa 2000 ký tự.')
        key, now = (company, agent, owner, request_id), int(time.time())
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            self._owned(db, owner, company)
            self._chat_agent(db, company, agent)
            row = db.execute('''SELECT * FROM agent_chat_requests
                WHERE company_id=? AND agent_id=? AND user_id=? AND request_id=?''', key).fetchone()
            if row:
                if row['question'] != question:
                    raise ValueError('Mã lượt chat đã dùng cho nội dung khác.')
                result = request_payload(row)
                if result['status'] != 'error':
                    return result
            active = db.execute('''SELECT 1 FROM agent_chat_requests WHERE company_id=? AND agent_id=? AND user_id=?
                AND ((status='pending' AND updated_at>?) OR (status='queued' AND queued_at>?))''',
                (*key[:3], now - CHAT_LEASE_SECONDS, now - QUEUE_WAIT_SECONDS)).fetchone()
            if active:
                raise ChatBusy('Nhân viên đang trả lời một lượt chat. Hãy đợi rồi gửi lại.')
            db.execute('''INSERT INTO agent_chat_requests
                (company_id,agent_id,user_id,request_id,question,status,lease,updated_at,queued_at,next_at,error_text)
                VALUES (?,?,?,?,?,'queued','',?,?,0,'') ON CONFLICT(company_id,agent_id,user_id,request_id)
                DO UPDATE SET status='queued',lease='',updated_at=excluded.updated_at,
                queued_at=excluded.queued_at,next_at=0,error_text='' ''', (*key, question, now, now))
            row = db.execute('''SELECT * FROM agent_chat_requests
                WHERE company_id=? AND agent_id=? AND user_id=? AND request_id=?''', key).fetchone()
            return request_payload(row)

    def chat_request(self, owner, company, agent, request_id):
        self._validate_chat_request(request_id)
        with self.connect() as db:
            self._owned(db, owner, company)
            self._chat_agent(db, company, agent)
            row = db.execute('''SELECT * FROM agent_chat_requests
                WHERE company_id=? AND agent_id=? AND user_id=? AND request_id=?''', (company, agent, owner, request_id)).fetchone()
            if row is None:
                raise NotFound
            return request_payload(row)

    def claim_chat(self):
        now = int(time.time())
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            db.execute("UPDATE agent_chat_requests SET status='error',error_text=? WHERE status='pending' AND updated_at<?",
                       (INTERRUPTED, now - CHAT_LEASE_SECONDS))
            db.execute("UPDATE agent_chat_requests SET status='error',error_text=? WHERE status='queued' AND queued_at<?",
                       (NO_WORKER, now - QUEUE_WAIT_SECONDS))
            row = db.execute(f'''SELECT q.* FROM agent_chat_requests q
                JOIN companies c ON c.id=q.company_id AND c.owner_id=q.user_id
                JOIN agents a ON a.id=q.agent_id AND a.company_id=q.company_id AND a.status='active'
                WHERE q.status='queued' AND q.next_at<=? AND {resource_gate('q.company_id', job=False)}
                ORDER BY q.queued_at,q.rowid LIMIT 1''', (now,)).fetchone()
            if not row:
                return None
            lease = str(uuid4())
            db.execute('''UPDATE agent_chat_requests SET status='pending',lease=?,updated_at=?,error_text=''
                WHERE company_id=? AND agent_id=? AND user_id=? AND request_id=?''',
                (lease, now, row['company_id'], row['agent_id'], row['user_id'], row['request_id']))
            return dict(row) | dict(status='pending', lease=lease, updated_at=now)

    def defer_chat(self, owner, company, agent, request_id, lease):
        # Another worker may acquire the last quota slot after the queue claim.
        with self.connect() as db:
            db.execute('''UPDATE agent_chat_requests SET status='queued',next_at=?,lease=''
                WHERE company_id=? AND agent_id=? AND user_id=? AND request_id=? AND lease=? AND status='pending' ''',
                (int(time.time()) + 5, company, agent, owner, request_id, lease))
