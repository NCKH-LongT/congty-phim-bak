"""Attempt limits and durable requests for an administrator to increase them."""

from ai_neo.errors import NotFound
import json
from ai_neo.studio_pipeline.contracts import uid


SELF_SERVICE_ATTEMPTS = 10
MAX_REQUESTED_ATTEMPTS = 1_000_000


def unlimited_attempts(connection, company_id):
    """Read the actual company owner's role, including in background workers."""
    return connection.execute('''SELECT 1 FROM companies c JOIN users u ON u.id=c.owner_id
        WHERE c.id=? AND u.role='admin' AND u.is_active=1''', (company_id,)).fetchone() is not None


def attempt_number(value):
    if isinstance(value, bool) or not str(value).isdigit() or not 1 <= int(value) <= MAX_REQUESTED_ATTEMPTS:
        raise ValueError('Số lượt phải là số nguyên dương, tối đa 1.000.000.')
    return int(value)


class StudioAttemptsMixin:
    def _attempt_plan(self, connection, owner_id, company_id, plan_id):
        self._owned(connection, owner_id, company_id)
        self._require_workflow(connection, company_id, 'film')
        plan = connection.execute('SELECT * FROM studio_plans WHERE id=? AND company_id=?',
                                  (plan_id, company_id)).fetchone()
        if not plan:
            raise NotFound
        return plan

    def studio_attempt_policy(self, owner_id, company_id, job_id):
        with self.connect() as connection:
            self._owned(connection, owner_id, company_id)
            job = connection.execute('SELECT * FROM workflow_jobs WHERE id=? AND company_id=?',
                                     (job_id, company_id)).fetchone()
            if not job:
                raise NotFound
            if not job['plan_id']:
                return None
            plan = self._attempt_plan(connection, owner_id, company_id, job['plan_id'])
            used = connection.execute("SELECT COUNT(*) FROM studio_requests WHERE job_id=? AND revision=? AND status<>'not_sent'",
                                      (job_id, job['input_revision'])).fetchone()[0]
            scope = 'work'
            media = connection.execute("SELECT progress_json FROM studio_film_operations WHERE job_id=? AND revision=? AND kind='media'", (job_id,job['input_revision'])).fetchone()
            progress = json.loads(media[0]) if media else {}
            if progress.get('workflow') == 'characters_v2':
                scope = 'character'
                used = max((len({v['remote_job_id'] for v in [e,*e.get('history',[])] if v.get('remote_job_id')})
                            + int(e['state']=='submitting') for e in progress.get('entries',[])), default=0)
            elif job['node_key']=='environment' and progress.get('entries'):
                scope = 'image'
                used = max(len(e.get('history',[]))+int(e.get('state')!='pending') for e in progress['entries'])
            request = connection.execute('''SELECT * FROM studio_attempt_requests WHERE plan_id=?
                ORDER BY rowid DESC LIMIT 1''', (plan['id'],)).fetchone()
            return dict(unlimited=unlimited_attempts(connection, company_id), used=used, scope=scope,
                        limit=plan['max_attempts'],
                        request=dict(request) if request else None)

    def increase_studio_attempts(self, owner_id, company_id, plan_id, limit):
        limit = attempt_number(limit)
        with self.connect() as connection:
            connection.execute('BEGIN IMMEDIATE')
            plan = self._attempt_plan(connection, owner_id, company_id, plan_id)
            if unlimited_attempts(connection, company_id):
                raise ValueError('Admin đã được thử lại không giới hạn.')
            if not plan['max_attempts'] < limit <= SELF_SERVICE_ATTEMPTS:
                raise ValueError('Bạn tự tăng được tối đa 10 lượt. Muốn thêm, hãy gửi yêu cầu cho admin.')
            connection.execute('UPDATE studio_plans SET max_attempts=? WHERE id=?', (limit, plan_id))
            # Changing a limit never queues work or makes a paid call by itself.

    def request_studio_attempts(self, owner_id, company_id, plan_id, limit, reason=''):
        limit = attempt_number(limit)
        reason = reason.strip()
        if len(reason) > 2000:
            raise ValueError('Lý do tối đa 2.000 ký tự.')
        with self.connect() as connection:
            connection.execute('BEGIN IMMEDIATE')
            plan = self._attempt_plan(connection, owner_id, company_id, plan_id)
            if unlimited_attempts(connection, company_id):
                raise ValueError('Admin đã được thử lại không giới hạn.')
            if limit <= plan['max_attempts']:
                raise ValueError('Tổng lượt đề nghị phải lớn hơn hạn mức hiện tại.')
            if connection.execute("SELECT 1 FROM studio_attempt_requests WHERE plan_id=? AND status='pending'", (plan_id,)).fetchone():
                raise ValueError('Kế hoạch này đã có yêu cầu đang chờ admin duyệt.')
            request_id = uid()
            connection.execute('''INSERT INTO studio_attempt_requests
                (id,plan_id,requested_by,requested_limit,reason) VALUES (?,?,?,?,?)''',
                (request_id, plan_id, owner_id, limit, reason))
        return request_id

    def admin_studio_attempt_requests(self, admin_id):
        with self.connect() as connection:
            self._require_admin(connection, admin_id)
            return connection.execute('''SELECT r.*,p.title,p.max_attempts,c.name AS company_name,u.email
                FROM studio_attempt_requests r JOIN studio_plans p ON p.id=r.plan_id
                JOIN companies c ON c.id=p.company_id JOIN users u ON u.id=r.requested_by
                WHERE r.status='pending' OR r.id IN (SELECT id FROM studio_attempt_requests
                    WHERE status<>'pending' ORDER BY decided_at DESC,rowid DESC LIMIT 50)
                ORDER BY (r.status='pending') DESC,r.rowid DESC''').fetchall()

    def decide_studio_attempt_request(self, admin_id, request_id, decision, limit=None, note=''):
        if decision not in ('approved', 'rejected'):
            raise ValueError('Hãy chọn duyệt hoặc từ chối.')
        note = note.strip()
        if len(note) > 2000:
            raise ValueError('Ghi chú tối đa 2.000 ký tự.')
        with self.connect() as connection:
            connection.execute('BEGIN IMMEDIATE')
            self._require_admin(connection, admin_id)
            request = connection.execute('''SELECT r.*,p.max_attempts,c.owner_id FROM studio_attempt_requests r
                JOIN studio_plans p ON p.id=r.plan_id JOIN companies c ON c.id=p.company_id WHERE r.id=?''',
                (request_id,)).fetchone()
            if not request:
                raise NotFound
            if request['status'] != 'pending':
                raise ValueError('Yêu cầu này đã được xử lý. Hãy tải lại trang.')
            if request['owner_id'] != request['requested_by']:
                raise ValueError('Chủ công ty đã thay đổi. Cần gửi yêu cầu mới.')
            granted = None
            if decision == 'approved':
                granted = attempt_number(limit)
                if granted < request['requested_limit'] or granted < request['max_attempts']:
                    raise ValueError('Số lượt cấp phải ít nhất bằng đề nghị và hạn mức hiện tại.')
                connection.execute('UPDATE studio_plans SET max_attempts=? WHERE id=?', (granted, request['plan_id']))
            connection.execute('''UPDATE studio_attempt_requests SET status=?,granted_limit=?,decided_by=?,
                decision_note=?,decided_at=CURRENT_TIMESTAMP WHERE id=?''',
                (decision, granted, admin_id, note, request_id))
