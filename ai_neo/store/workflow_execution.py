"""Atomic workflow claims, completions and recovery."""

from ai_neo.resource_limits import resource_gate
from ai_neo.store.common import new_id, NotFound


class WorkflowExecutionMixin:
    def claim_workflow_job(self):
        with self.connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            self._recover_studio_requests(connection)
            self._recover_token_reviews(connection)
            self._refresh_model_pricing(connection)
            job = connection.execute(
                f"""SELECT j.*, s.kind AS step_kind, s.name AS step_name,
                          r.title AS role_title, r.responsibilities AS role_instructions,
                          d.id AS department_id, d.name AS department_name, a.prompt AS agent_prompt,
                          m.id AS model_id, m.base_url, m.model_name, m.modality, m.secret_env, m.api_key,
                          m.input_cost_per_million, m.output_cost_per_million, m.pricing_confirmed,m.pricing_source,m.pricing_checked_at,
                          m.output_token_limit,m.auto_output_token_limit,mc.requires_key AS catalog_requires_key
                   FROM workflow_jobs j JOIN workflow_steps s ON s.id = j.step_id
                   LEFT JOIN agents a ON a.id = j.agent_id
                   LEFT JOIN roles r ON r.id = a.role_id
                   LEFT JOIN departments d ON d.id = r.department_id
                   LEFT JOIN model_connections m ON m.id = d.model_id AND m.enabled=1
                   LEFT JOIN model_catalog mc ON mc.id=m.catalog_id
                   WHERE j.status = 'queued'
                   AND (j.plan_id IS NULL OR EXISTS (SELECT 1 FROM studio_plans p
                       WHERE p.id=j.plan_id AND p.frozen_at=''))
                   AND NOT EXISTS (SELECT 1 FROM studio_requests pending WHERE pending.job_id=j.id
                       AND pending.revision=j.input_revision AND pending.recovery_state='scheduled')
                   AND {resource_gate('j.company_id')}
                   AND ((j.plan_id IS NOT NULL AND EXISTS (SELECT 1 FROM companies c WHERE c.id=j.company_id AND c.studio_profile<>''))
                        OR (j.plan_id IS NULL AND EXISTS (SELECT 1 FROM companies c WHERE c.id=j.company_id AND c.studio_profile='')))
                   AND (a.status = 'active' OR a.id IS NULL)
                   AND NOT EXISTS (SELECT 1 FROM workflow_jobs busy WHERE busy.agent_id=j.agent_id AND busy.status='running')
                   AND NOT EXISTS (SELECT 1 FROM studio_dependencies dep JOIN workflow_jobs parent ON parent.id=dep.requires_id
                       WHERE dep.job_id=j.id AND parent.status<>'done')
                   ORDER BY EXISTS(SELECT 1 FROM studio_urged_jobs u WHERE u.job_id=j.id
                       AND u.revision=j.input_revision AND u.requested_at>CAST(strftime('%s','now') AS INTEGER)-300) DESC,
                       j.created_at, j.rowid LIMIT 1"""
            ).fetchone()
            if job is None:
                return None
            job = dict(job)
            connection.execute('DELETE FROM studio_urged_jobs WHERE job_id=?', (job['id'],))
            if job['agent_id'] and self._film_route_job(connection, job):
                return None
            if job['plan_id'] and job['node_key'] in ('characters', 'environment', 'takes', 'edit', 'music', 'master'):
                from ai_neo.film_mcp.config import legacy_film_enabled
                if not legacy_film_enabled():
                    connection.execute("UPDATE workflow_jobs SET status='waiting_model',error_text=? WHERE id=?",
                        ('Chờ pipeline model phim trực tiếp và model cho bước này.', job['id']))
                    self._sync_workflow_office(connection, job['id'])
                    return None
            if not job["agent_id"] or not job["model_id"]:
                connection.execute(
                    "UPDATE workflow_jobs SET status = 'waiting_model', error_text = ? WHERE id = ?",
                    ("Chưa gán nhân sự hoặc model cho bước này.", job["id"]),
                )
                self._sync_workflow_office(connection, job['id'])
                return None
            expected = "text" if job["step_kind"] in ("script", "custom") else "image"
            if job["modality"] != expected:
                connection.execute(
                    "UPDATE workflow_jobs SET status = 'waiting_model', error_text = ? WHERE id = ?",
                    (f"Bước này cần model {expected}.", job["id"]),
                )
                self._sync_workflow_office(connection, job['id'])
                return None
            from ai_neo.workers.models import model_token
            try:
                model_token(job)
            except (ValueError, RuntimeError) as error:
                connection.execute("UPDATE workflow_jobs SET status='waiting_model',error_text=? WHERE id=?", (str(error),job['id']))
                self._sync_workflow_office(connection, job['id'])
                return None
            request_id = None
            job['output_tokens'] = job['output_token_limit']
            if job['plan_id']:
                job['output_tokens'] = self._studio_output_tokens(connection, job)
                request_id = self.reserve_studio_request(connection, job)
                if not request_id:
                    self._sync_workflow_office(connection, job['id'])
                    return None
            connection.execute(
                "UPDATE workflow_jobs SET status = 'running', review_snapshot=?, error_text = '', updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                (self._workflow_review_mode(connection, job), job["id"]),
            )
            self._sync_workflow_office(connection, job['id'])
            previous = connection.execute(
                """SELECT wr.result_text, s.name AS step_name FROM workflow_runs wr
                   JOIN workflow_steps s ON s.id = wr.step_id
                   WHERE wr.job_id = ? ORDER BY wr.created_at DESC, wr.rowid DESC LIMIT 4""",
                (job["id"],),
            ).fetchall()
            extra = {}
            if job['plan_id']:
                packet, previous = self.studio_job_context(connection, job)
                extra = {'request_id': request_id, 'packet': packet}
        return dict(job) | {"previous": [dict(row) for row in previous]} | extra

    def finish_workflow_job(self, job_id, result_text):
        if not isinstance(result_text, str) or not result_text.strip():
            raise ValueError('Đầu ra trống; không thể tự động duyệt hay bàn giao.')
        with self.connect() as connection:
            connection.execute('BEGIN IMMEDIATE')
            job = connection.execute(
                "SELECT * FROM workflow_jobs WHERE id = ? AND status = 'running'", (job_id,)
            ).fetchone()
            if job is None:
                return False
            mode = job['review_snapshot'] or self._workflow_review_mode(connection, job)
            connection.execute(
                """INSERT INTO workflow_runs (id, job_id, step_id, agent_id, result_text,review_mode,review_decision,input_revision)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (new_id(), job_id, job["step_id"], job["agent_id"], result_text, mode,
                 'auto_passed' if mode == 'auto' else 'pending', job['input_revision']),
            )
            connection.execute(
                """UPDATE workflow_jobs SET result_text = ?, status = 'review',
                   error_text = '', discord_notified = 0, updated_at = CURRENT_TIMESTAMP
                   WHERE id = ?""",
                (result_text, job_id),
            )
            if mode == 'auto':
                if job['plan_id']:
                    self._pay_agent(connection, job['company_id'], job['agent_id'], 4, 'Tự động kiểm tra đầu ra', job_id=job_id)
                self._advance(connection, job)
            self._sync_workflow_office(connection, job_id)
            return mode == 'manual'

    def recover_running_jobs(self):
        with self.connect() as connection:
            connection.execute("UPDATE studio_requests SET status='uncertain',error_text='Worker khởi động lại; cần đối soát' WHERE status='running'")
            connection.execute("UPDATE workflow_jobs SET status='error',error_text='Worker khởi động lại; đối soát lượt gọi trước khi thử lại.' WHERE status='running' AND plan_id IS NOT NULL")
            connection.execute(
                """UPDATE workflow_jobs SET status = 'queued',
                   error_text = 'Worker đã khởi động lại; đang chạy lại bước này.'
                   WHERE status = 'running'"""
            )
            connection.execute("""UPDATE shot_parts SET status='queued',
                               error_text='Worker khởi động lại; đang chạy lại phiếu này.'
                               WHERE status='running'""")
            connection.execute("UPDATE task_outputs SET status='queued' WHERE status='running'")

    def workflow_run(self, owner_id, company_id, job_id, run_id):
        with self.connect() as connection:
            self._owned(connection, owner_id, company_id)
            row = connection.execute(
                """SELECT wr.*, j.project_id, j.company_id, s.kind
                   FROM workflow_runs wr JOIN workflow_jobs j ON j.id = wr.job_id
                   JOIN workflow_steps s ON s.id = wr.step_id
                   WHERE wr.id = ? AND wr.job_id = ? AND j.company_id = ?""",
                (run_id, job_id, company_id),
            ).fetchone()
            if row is None:
                raise NotFound
            return row

    def mark_run_submitted(self, owner_id, company_id, job_id, run_id, status):
        self.workflow_run(owner_id, company_id, job_id, run_id)
        with self.connect() as connection:
            connection.execute(
                "UPDATE workflow_runs SET external_status = ? WHERE id = ?",
                (status[:1000], run_id),
            )
