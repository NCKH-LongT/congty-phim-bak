"""Workflow handoffs, review policies and retries."""

from ai_neo.store.common import NotFound


class WorkflowReviewsMixin:
    def review_workflow_job(self, owner_id, company_id, job_id, approve, feedback="", rating=4, decision=None, expected_run=''):
        if rating not in (1, 2, 3, 4, 5):
            raise ValueError("Đánh giá phải từ 1 đến 5 sao")
        with self.connect() as connection:
            connection.execute('BEGIN IMMEDIATE')
            self._owned(connection, owner_id, company_id)
            self._writable_workflow_job(connection, company_id, job_id)
            job = connection.execute(
                "SELECT * FROM workflow_jobs WHERE id = ? AND company_id = ? AND status = 'review'",
                (job_id, company_id),
            ).fetchone()
            if job is None:
                raise NotFound
            if job['node_key'] == 'characters':
                import json
                media = connection.execute("SELECT progress_json,status FROM studio_film_operations WHERE job_id=? AND revision=? AND kind='media'", (job_id,job['input_revision'])).fetchone()
                if media and media['status']!='succeeded' and json.loads(media[0]).get('workflow') == 'characters_v2':
                    raise ValueError('Duyệt từng ảnh trong khung Ảnh nhân vật để đồng bộ đúng phiên bản sang Film Studio.')
            decision = decision or ('approved' if approve else 'changes_requested')
            if decision not in ('approved', 'changes_requested', 'rejected'):
                raise ValueError('Quyết định duyệt không hợp lệ')
            run = connection.execute('SELECT id FROM workflow_runs WHERE job_id=? AND step_id=? AND input_revision=? ORDER BY rowid DESC LIMIT 1',
                                     (job_id, job['step_id'], job['input_revision'])).fetchone()
            if expected_run and (not run or run['id'] != expected_run):
                raise ValueError('Bản kết quả đã thay đổi. Hãy tải lại trước khi quyết định.')
            if run:
                connection.execute('UPDATE workflow_runs SET review_decision=?,feedback=? WHERE id=?',
                                   (decision, feedback[:2000], run['id']))
            pinned = job['plan_id'] and connection.execute(
                "SELECT 1 FROM iso_plan_runs WHERE plan_id=?", (job['plan_id'],)).fetchone()
            if pinned and not expected_run:
                raise ValueError('Tải lại kết quả để duyệt đúng phiên bản.')
            if decision == 'rejected' or (pinned and decision == 'changes_requested'):
                if pinned and feedback.strip():
                    from ai_neo.studio_pipeline.contracts import uid
                    connection.execute("""INSERT INTO studio_user_directives(id,plan_id,job_id,plan_revision,input_revision,kind,text)
                        SELECT ?,id,?,revision,?,'changes_requested',? FROM studio_plans WHERE id=?""",
                        (uid(),job_id,job['input_revision']+1,feedback.strip()[:4000],job['plan_id']))
                connection.execute("UPDATE workflow_jobs SET status='rejected',error_text=?,updated_at=CURRENT_TIMESTAMP WHERE id=?",
                                   (feedback or 'Người dùng từ chối kết quả; công việc đã dừng.', job_id))
                if job['plan_id']:
                    connection.execute('''WITH RECURSIVE downstream(id) AS (
                        SELECT job_id FROM studio_dependencies WHERE requires_id=? UNION
                        SELECT d.job_id FROM studio_dependencies d JOIN downstream n ON d.requires_id=n.id
                    ) UPDATE workflow_jobs SET error_text='Bước đầu vào đã bị từ chối; nhánh này dừng tại đây.'
                      WHERE id IN (SELECT id FROM downstream) AND status='blocked' ''', (job_id,))
                self._sync_workflow_office(connection, job_id)
                return
            if decision == 'approved':
                step = connection.execute("SELECT name FROM workflow_steps WHERE id=?", (job["step_id"],)).fetchone()
                self._pay_agent(connection, company_id, job["agent_id"], rating, step["name"], job_id=job_id)
                self._advance(connection, job)
            else:
                if job['plan_id']:
                    connection.execute("UPDATE workflow_jobs SET input_revision=input_revision+1,review_snapshot='',result_text='' WHERE id=?", (job_id,))
                    if feedback.strip():
                        from ai_neo.studio_pipeline.contracts import uid
                        plan_revision = connection.execute('SELECT revision FROM studio_plans WHERE id=?', (job['plan_id'],)).fetchone()[0]
                        connection.execute('''INSERT INTO studio_user_directives
                            (id,plan_id,job_id,plan_revision,input_revision,kind,text)
                            VALUES (?,?,?,?,?,'changes_requested',?)''',
                            (uid(), job['plan_id'], job_id, plan_revision, job['input_revision'] + 1, feedback.strip()[:4000]))
                replacement = job['agent_id'] if job['plan_id'] else self._agent_for_step(connection, company_id, job["step_id"])
                connection.execute(
                    """UPDATE workflow_jobs SET status = ?, agent_id = ?, error_text = ?,
                       discord_notified = 0, updated_at = CURRENT_TIMESTAMP WHERE id = ?""",
                    ("queued" if replacement else "waiting_model", replacement,
                     feedback or "Vui lòng làm lại theo góp ý của người duyệt.", job_id),
                )
            self._sync_workflow_office(connection, job_id)

    def _advance(self, connection, job):
        if job["plan_id"]:
            self.advance_studio(connection, job)
            return
        current = connection.execute(
            "SELECT position FROM workflow_steps WHERE id = ?", (job["step_id"],)
        ).fetchone()
        next_step = connection.execute(
            """SELECT id FROM workflow_steps WHERE company_id = ? AND position > ? AND studio_key=''
               ORDER BY position LIMIT 1""",
            (job["company_id"], current["position"]),
        ).fetchone()
        if next_step is None:
            connection.execute(
                "UPDATE workflow_jobs SET status = 'done', updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                (job["id"],),
            )
            self._sync_work_activity(connection, job['agent_id'])
            return
        agent_id = self._agent_for_step(connection, job["company_id"], next_step["id"])
        connection.execute(
            """UPDATE workflow_jobs SET step_id = ?, agent_id = ?, status = ?,
               result_text = '', error_text = '', discord_notified = 0,
               updated_at = CURRENT_TIMESTAMP WHERE id = ?""",
            (next_step["id"], agent_id, "queued" if agent_id else "waiting_model", job["id"]),
        )
        target = connection.execute('SELECT * FROM workflow_jobs WHERE id=?', (job['id'],)).fetchone()
        self._record_workflow_handoff(connection, job, target)
        self._sync_work_activity(connection, job['agent_id'])

    def workflow_job(self, owner_id, company_id, job_id):
        with self.connect() as connection:
            self._owned(connection, owner_id, company_id)
            job = connection.execute(
                """SELECT j.*, s.name AS step_name, s.kind AS step_kind,
                          a.name AS agent_name,
                          (SELECT revision_id FROM iso_plan_runs WHERE plan_id=j.plan_id) AS iso_revision_id,
                          (SELECT film_sync_enabled FROM studio_plans p WHERE p.id=j.plan_id) AS film_sync_enabled,
                          COALESCE((SELECT rp.mode FROM studio_plans p JOIN studio_review_policies rp
                            ON rp.company_id=p.company_id AND rp.project_id=p.project_id
                            AND rp.episode='' AND rp.shot_group='' AND rp.shot=''
                            WHERE p.id=j.plan_id LIMIT 1),'inherit') AS project_review_mode,
                          EXISTS(SELECT 1 FROM studio_plans p JOIN studio_auto_media_review a
                            ON a.company_id=p.company_id AND a.project_id=p.project_id WHERE p.id=j.plan_id) AS project_auto_media,
                          (SELECT o.status FROM studio_film_operations o WHERE o.job_id=j.id AND o.revision=j.input_revision
                           AND o.kind='sync_review' ORDER BY o.rowid DESC LIMIT 1) AS film_review_status,
                          (SELECT o.error_text FROM studio_film_operations o WHERE o.job_id=j.id AND o.revision=j.input_revision
                           AND o.kind='sync_review' ORDER BY o.rowid DESC LIMIT 1) AS film_review_error,
                          (SELECT q.response_text FROM studio_requests q WHERE q.job_id=j.id
                           AND q.revision=j.input_revision ORDER BY q.attempt DESC LIMIT 1) AS provider_response
                   FROM workflow_jobs j
                   JOIN workflow_steps s ON s.id = j.step_id
                   LEFT JOIN agents a ON a.id = j.agent_id
                   WHERE j.id = ? AND j.company_id = ?""",
                (job_id, company_id),
            ).fetchone()
            if job is None:
                raise NotFound
            runs = connection.execute(
                """SELECT wr.*, ws.name AS step_name, ws.kind AS step_kind, a.name AS agent_name
                   FROM workflow_runs wr JOIN workflow_steps ws ON ws.id = wr.step_id
                   LEFT JOIN agents a ON a.id = wr.agent_id
                   WHERE wr.job_id = ? ORDER BY wr.created_at, wr.rowid""",
                (job_id,),
            ).fetchall()
        return job, runs

    def _workflow_review_mode(self, connection, job):
        from ai_neo.iso.runtime import owner_review
        if owner_review(connection, job):
            return 'manual'
        if job['review_override'] in ('manual', 'auto'):
            return job['review_override']
        if job['plan_id']:
            return self.studio_review_mode(connection, job)
        step = connection.execute('SELECT review_required FROM workflow_steps WHERE id=?', (job['step_id'],)).fetchone()
        return 'manual' if job['review_enabled'] and step['review_required'] else 'auto'

    def set_workflow_review_mode(self, owner_id, company_id, job_id, mode):
        if mode not in ('inherit', 'manual', 'auto'):
            raise ValueError('Chế độ duyệt không hợp lệ')
        with self.connect() as connection:
            self._owned(connection, owner_id, company_id)
            self._writable_workflow_job(connection, company_id, job_id)
            job = connection.execute('SELECT status FROM workflow_jobs WHERE id=? AND company_id=?', (job_id, company_id)).fetchone()
            if not job:
                raise NotFound
            if job['status'] in ('running', 'review', 'waiting_input', 'done', 'rejected', 'archived', 'cancelled'):
                raise ValueError('Chỉ đổi chế độ trước khi bước bắt đầu. Bản đang chờ duyệt cần quyết định riêng.')
            connection.execute('UPDATE workflow_jobs SET review_override=? WHERE id=?', (mode, job_id))

    def fail_workflow_job(self, job_id, message):
        with self.connect() as connection:
            cursor = connection.execute(
                """UPDATE workflow_jobs SET status = 'error', error_text = ?,
                   updated_at = CURRENT_TIMESTAMP WHERE id = ? AND status = 'running'""",
                (message[:1000], job_id),
            )
            if cursor.rowcount:
                self._report_studio_output_error(connection, job_id)
            self._sync_workflow_office(connection, job_id)

    def retry_workflow_job(self, owner_id, company_id, job_id):
        with self.connect() as connection:
            connection.execute('BEGIN IMMEDIATE')
            self._owned(connection, owner_id, company_id)
            self._writable_workflow_job(connection, company_id, job_id)
            state = connection.execute('SELECT budget_block_reason FROM workflow_jobs WHERE id=?', (job_id,)).fetchone()
            if state and state['budget_block_reason'] in ('input_review', 'input_rejected'):
                raise ValueError('Đầu vào đang chờ quyết định hoặc đã bị từ chối. Xem khung Kiểm tra đầu vào.')
            if self._retry_film_job(connection, company_id, job_id):
                return
            if connection.execute("""SELECT 1 FROM studio_requests q JOIN workflow_jobs j ON j.id=q.job_id
                WHERE j.id=? AND q.revision=j.input_revision AND q.recovery_state='scheduled'""", (job_id,)).fetchone():
                raise ValueError('Hệ thống đã lên lịch tự thử lại. Theo dõi giám sát tự động và Mailbox.')
            cursor = connection.execute(
                """UPDATE workflow_jobs SET status = 'queued', error_text = '', budget_block_reason = '',
                   updated_at = CURRENT_TIMESTAMP WHERE id = ? AND company_id = ?
                   AND status IN ('error','waiting_model','blocked_budget','waiting_tool') AND agent_id IS NOT NULL""",
                (job_id, company_id),
            )
            if cursor.rowcount != 1:
                raise NotFound
            self._sync_workflow_office(connection, job_id)

    def unsent_reviews(self):
        with self.connect() as connection:
            return connection.execute(
                """SELECT j.id, j.company_id, j.title, j.result_text, j.status, s.name AS step_name,
                          c.owner_id, ds.webhook_url
                   FROM workflow_jobs j JOIN workflow_steps s ON s.id = j.step_id
                   JOIN companies c ON c.id = j.company_id
                   JOIN discord_settings ds ON ds.user_id = c.owner_id
                   WHERE j.status IN ('review','waiting_input') AND j.discord_notified = 0
                     AND ds.webhook_url != ''
                   ORDER BY j.updated_at LIMIT 10"""
            ).fetchall()

    def mark_discord_notified(self, job_id):
        with self.connect() as connection:
            connection.execute(
                "UPDATE workflow_jobs SET discord_notified = 1 WHERE id = ? AND status IN ('review','waiting_input')",
                (job_id,),
            )
