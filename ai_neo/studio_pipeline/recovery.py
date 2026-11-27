"""Durable recovery for proven pre-send DNS failures, with bounded backoff."""

from .recovery_mail import StudioRecoveryMailMixin
from ai_neo.model_limits import TRUNCATED_REASONS


RETRY_DELAYS = (30, 120, 300)


class StudioRecoveryMixin(StudioRecoveryMailMixin):
    def studio_request_not_sent(self, job, error):
        with self.connect() as connection:
            connection.execute('BEGIN IMMEDIATE')
            request = connection.execute("SELECT * FROM studio_requests WHERE id=? AND job_id=? AND status='running'",
                                         (job['request_id'], job['id'])).fetchone()
            if request:
                self._schedule_studio_recovery(connection, request, error)

    def _schedule_studio_recovery(self, connection, request, error):
        """Caller must prove the request never left the client, before entering here."""
        connection.execute("""UPDATE studio_requests SET status='not_sent',failure_kind='dns',actual_usd=0,
            error_text=? WHERE id=?""", (error[:1000], request['id']))
        connection.execute("""UPDATE studio_requests SET recovery_state='closed',retry_at=''
            WHERE job_id=? AND revision=? AND recovery_state='retrying'""", (request['job_id'], request['revision']))
        failures = connection.execute("SELECT COUNT(*) FROM studio_requests WHERE job_id=? AND revision=? AND status='not_sent' AND failure_kind='dns'",
                                      (request['job_id'], request['revision'])).fetchone()[0]
        scheduled = failures <= len(RETRY_DELAYS)
        state = 'scheduled' if scheduled else 'stopped'
        if scheduled:
            connection.execute("UPDATE studio_requests SET retry_at=datetime('now',?) WHERE id=?",
                               (f'+{RETRY_DELAYS[failures - 1]} seconds', request['id']))
        connection.execute("""UPDATE workflow_jobs SET status='error',budget_block_reason=?,error_text=?,updated_at=CURRENT_TIMESTAMP
            WHERE id=? AND input_revision=? AND status IN ('running','error','blocked_budget')""",
            ('network_retry' if scheduled else 'network_unavailable',
             'Lỗi DNS trước khi gửi yêu cầu. Đã hoàn ngân sách giữ chỗ; hệ thống đang chờ tự thử lại.' if scheduled else
             'DNS vẫn lỗi sau 3 lần tự thử lại. Kiểm tra kết nối Docker rồi bấm Chạy lại. Lỗi DNS không trừ lượt model.',
             request['job_id'], request['revision']))
        self._recovery_report(connection, request['id'], state)
        self._sync_workflow_office(connection, request['job_id'])

    def _recover_studio_requests(self, connection):
        """Called inside the atomic job claim; no network I/O or separate scheduler lease."""
        # Restart/timeouts stay uncertain: notify the manager without fabricating evidence.
        for request in connection.execute("SELECT id FROM studio_requests WHERE status='uncertain' AND recovery_state='' LIMIT 20").fetchall():
            self._recovery_report(connection, request['id'], 'needs_review')
        pending = connection.execute("""SELECT q.*,j.status AS job_status,j.input_revision,j.budget_block_reason,
            (q.retry_at<=CURRENT_TIMESTAMP) AS due FROM studio_requests q JOIN workflow_jobs j ON j.id=q.job_id
            WHERE q.status='not_sent' AND q.recovery_state='scheduled'""").fetchall()
        for request in pending:
            superseded = connection.execute('SELECT 1 FROM studio_requests WHERE job_id=? AND revision=? AND attempt>?',
                                            (request['job_id'], request['revision'], request['attempt'])).fetchone()
            if (request['revision'] != request['input_revision'] or request['job_status'] != 'error'
                    or request['budget_block_reason'] != 'network_retry' or superseded):
                connection.execute("UPDATE studio_requests SET retry_at='' WHERE id=?", (request['id'],))
                self._recovery_report(connection, request['id'], 'cancelled')
                continue
            if not request['due']:
                continue
            # Uncertain evidence from any earlier revision must still block a paid resend.
            if connection.execute("SELECT 1 FROM studio_requests WHERE job_id=? AND status IN ('uncertain','running')",
                                  (request['job_id'],)).fetchone():
                continue
            connection.execute("""UPDATE workflow_jobs SET status='queued',budget_block_reason='',error_text='',
                updated_at=CURRENT_TIMESTAMP WHERE id=?""", (request['job_id'],))
            connection.execute("UPDATE studio_requests SET retry_at='' WHERE id=?", (request['id'],))
            self._recovery_report(connection, request['id'], 'retrying')
            self._sync_workflow_office(connection, request['job_id'])

    def _finish_studio_recovery(self, connection, job, *, succeeded):
        previous = connection.execute("""SELECT id,finish_reason,recovery_state FROM studio_requests WHERE job_id=? AND revision=?
            AND recovery_state IN ('retrying','output_error','token_approved','token_blocked','token_model_changed','token_limit')""",
            (job['id'], job['input_revision'])).fetchall()
        for request in previous:
            if succeeded:
                token_review = request['recovery_state'].startswith('token_') or request['finish_reason'] in TRUNCATED_REASONS
                self._recovery_report(connection, request['id'], 'token_recovered' if token_review else 'recovered')
            else:
                connection.execute("UPDATE studio_requests SET recovery_state='closed' WHERE id=?", (request['id'],))

    def _report_studio_output_error(self, connection, job_id):
        request = connection.execute("""SELECT q.id FROM studio_requests q JOIN workflow_jobs j ON j.id=q.job_id
            WHERE j.id=? AND q.revision=j.input_revision AND q.recovery_state IN ('recovered','token_recovered')
            ORDER BY q.attempt DESC LIMIT 1""", (job_id,)).fetchone()
        if request:
            self._recovery_report(connection, request['id'], 'output_error')
