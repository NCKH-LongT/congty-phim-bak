"""Manager approval of bounded output increases after proven truncation."""

from ai_neo.model_limits import TRUNCATED_REASONS


MAX_AUTO_GRANTS = 3


class StudioTokenLimitsMixin:
    @staticmethod
    def _studio_output_tokens(connection, job):
        granted = connection.execute('''SELECT MAX(to_tokens) FROM studio_token_grants
            WHERE job_id=? AND revision=? AND model_id=?''',
            (job['id'], job['input_revision'], job['model_id'])).fetchone()[0] or 0
        return min(job['auto_output_token_limit'], max(job['output_token_limit'], granted))

    def studio_output_limit_reached(self, job):
        with self.connect() as connection:
            connection.execute('BEGIN IMMEDIATE')
            return self._approve_output_increase(connection, job['request_id'])

    def _approve_output_increase(self, connection, request_id):
        request = connection.execute('''SELECT q.*,j.company_id,j.status AS job_status,j.input_revision,
            d.model_id AS current_model,m.output_token_limit,m.auto_output_token_limit FROM studio_requests q
            JOIN workflow_jobs j ON j.id=q.job_id JOIN agents a ON a.id=j.agent_id
            JOIN roles r ON r.id=a.role_id JOIN departments d ON d.id=r.department_id
            LEFT JOIN model_connections m ON m.id=d.model_id WHERE q.id=?''', (request_id,)).fetchone()
        if (not request or request['status'] != 'succeeded' or request['finish_reason'] not in TRUNCATED_REASONS
                or request['revision'] != request['input_revision'] or request['job_status'] not in ('running', 'error')
                or request['recovery_state'].startswith('token_')):
            return False
        if connection.execute('SELECT 1 FROM studio_requests WHERE job_id=? AND revision=? AND attempt>?',
                              (request['job_id'], request['revision'], request['attempt'])).fetchone():
            return False
        # Never bypass a genuinely uncertain call, including earlier revisions.
        if connection.execute("SELECT 1 FROM studio_requests WHERE job_id=? AND status='uncertain'", (request['job_id'],)).fetchone():
            return False
        connection.execute("""UPDATE workflow_jobs SET status='error',error_text='Model chạm giới hạn token; quản lý đang kiểm tra.',
            updated_at=CURRENT_TIMESTAMP WHERE id=?""", (request['job_id'],))
        if request['current_model'] != request['model_id']:
            # The owner changed the department model while the request was in flight.
            self._queue_token_retry(connection, request['job_id'])
            self._recovery_report(connection, request_id, 'token_model_changed')
            self._sync_workflow_office(connection, request['job_id'])
            return True
        grants = connection.execute('SELECT COUNT(*) FROM studio_token_grants WHERE job_id=? AND revision=?',
                                    (request['job_id'], request['revision'])).fetchone()[0]
        previous = request['output_tokens']
        ceiling = request['auto_output_token_limit'] or previous
        target = min(ceiling, max(request['output_token_limit'] or previous, previous * 2))
        if target <= previous or grants >= MAX_AUTO_GRANTS:
            connection.execute("""UPDATE workflow_jobs SET budget_block_reason='output_token_limit',
                error_text='Đã tới trần tự nâng token. Đổi model phòng ban hoặc chia nhỏ đầu việc để tiếp tục.' WHERE id=?""", (request['job_id'],))
            self._recovery_report(connection, request_id, 'token_limit')
        else:
            manager = self._studio_manager(connection, request['company_id'])
            connection.execute('''INSERT INTO studio_token_grants
                (request_id,job_id,revision,model_id,from_tokens,to_tokens,manager_agent_id)
                VALUES (?,?,?,?,?,?,?)''', (request_id, request['job_id'], request['revision'],
                request['model_id'], previous, target, manager))
            self._queue_token_retry(connection, request['job_id'])
            self._recovery_report(connection, request_id, 'token_approved')
        self._sync_workflow_office(connection, request['job_id'])
        return True

    @staticmethod
    def _queue_token_retry(connection, job_id):
        connection.execute("""UPDATE workflow_jobs SET status='queued',budget_block_reason='',error_text='',
            updated_at=CURRENT_TIMESTAMP WHERE id=?""", (job_id,))

    def _recover_token_reviews(self, connection):
        # A process can die after persisting a response but before approving the increase.
        # Only complete, recorded provider responses qualify; unknown calls never do.
        for request in connection.execute("""SELECT q.id FROM studio_requests q JOIN workflow_jobs j ON j.id=q.job_id
            WHERE j.status='error' AND q.status='succeeded' AND q.revision=j.input_revision
            AND q.finish_reason IN ('length','max_tokens','max_output_tokens')
            AND q.recovery_state NOT LIKE 'token_%'
            AND NOT EXISTS(SELECT 1 FROM studio_requests newer WHERE newer.job_id=q.job_id
                AND newer.revision=q.revision AND newer.attempt>q.attempt) LIMIT 20""").fetchall():
            self._approve_output_increase(connection, request['id'])

    def _report_token_gate(self, connection, job_id):
        request = connection.execute("""SELECT q.id FROM studio_requests q JOIN workflow_jobs j ON j.id=q.job_id
            WHERE q.job_id=? AND q.revision=j.input_revision AND q.recovery_state='token_approved'
            ORDER BY q.attempt DESC LIMIT 1""", (job_id,)).fetchone()
        if request:
            self._recovery_report(connection, request['id'], 'token_blocked')

    def _resume_token_jobs(self, connection, company_id, model_id, normal, ceiling):
        """Saving unchanged limits must not restart a paid call at the same failed size."""
        requests = connection.execute("""SELECT q.* FROM studio_requests q JOIN workflow_jobs j ON j.id=q.job_id
            JOIN agents a ON a.id=j.agent_id JOIN roles r ON r.id=a.role_id JOIN departments d ON d.id=r.department_id
            WHERE j.company_id=? AND d.model_id=? AND q.model_id=d.model_id AND j.status='error'
            AND j.budget_block_reason='output_token_limit' AND q.revision=j.input_revision
            AND q.status='succeeded' AND q.recovery_state='token_limit'
            AND NOT EXISTS(SELECT 1 FROM studio_requests n WHERE n.job_id=q.job_id AND n.revision=q.revision AND n.attempt>q.attempt)""",
            (company_id, model_id)).fetchall()
        for request in requests:
            if normal > request['output_tokens']:
                self._queue_token_retry(connection, request['job_id'])
                self._recovery_report(connection, request['id'], 'token_model_changed')
                self._sync_workflow_office(connection, request['job_id'])
            elif ceiling > request['output_tokens']:
                # Reconsider this ungranted request; the approval function still enforces the 3-grant limit.
                connection.execute("UPDATE studio_requests SET recovery_state='' WHERE id=?", (request['id'],))
                self._approve_output_increase(connection, request['id'])
