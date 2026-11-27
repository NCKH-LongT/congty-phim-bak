"""Project workflow notifications and durable, revision-aware office handoffs."""

import json
from uuid import uuid4


class OfficeWorkflowMixin:
    def _sync_workflow_office(self, connection, job_id):
        job = connection.execute('SELECT * FROM workflow_jobs WHERE id=?', (job_id,)).fetchone()
        if not job:
            return
        run = connection.execute('''SELECT * FROM workflow_runs WHERE job_id=? AND step_id=?
            AND input_revision=? ORDER BY rowid DESC LIMIT 1''',
            (job_id, job['step_id'], job['input_revision'])).fetchone()
        if job['status'] == 'review' and run and run['review_decision'] == 'pending':
            if not connection.execute("SELECT 1 FROM office_mail WHERE run_id=? AND kind='draft'", (run['id'],)).fetchone():
                text = run['result_text']
                try:
                    packet = json.loads(text)
                    if isinstance(packet, dict) and isinstance(packet.get('output'), str):
                        text = packet['output']
                except (ValueError, TypeError):
                    pass
                self._mail(connection, job['company_id'], run['agent_id'], 'draft',
                           f"Cần duyệt: {job['title']}",
                           f"Đã hoàn thành bản nháp phiên bản {run['input_revision']}, đang chờ bạn duyệt. "
                           "Mở công việc để xem đầy đủ, duyệt hoặc yêu cầu sửa.\n\n" + text[:3000],
                           job_id=job_id, run_id=run['id'])
        self._sync_work_activity(connection, job['agent_id'])

    def _record_workflow_handoff(self, connection, source, target):
        run = connection.execute('''SELECT id,agent_id,created_at FROM workflow_runs
            WHERE job_id=? AND input_revision=? AND review_decision IN ('approved','auto_passed')
            ORDER BY rowid DESC LIMIT 1''', (source['id'], source['input_revision'])).fetchone()
        if not run or not run['agent_id'] or not target['agent_id'] or run['agent_id'] == target['agent_id']:
            return
        connection.execute('''INSERT OR IGNORE INTO office_workflow_handoffs
            (id,company_id,run_id,target_job_id,target_revision,source_agent_id,target_agent_id)
            VALUES (?,?,?,?,?,?,?)''', (str(uuid4()), source['company_id'], run['id'], target['id'],
            target['input_revision'], run['agent_id'], target['agent_id']))

    def _sync_studio_office(self, connection, plan_id):
        jobs = connection.execute('SELECT * FROM workflow_jobs WHERE plan_id=?', (plan_id,)).fetchall()
        for job in jobs:
            if job['status'] not in ('blocked', 'done', 'rejected', 'archived', 'cancelled'):
                self._sync_workflow_office(connection, job['id'])
            if job['status'] in ('blocked', 'rejected', 'archived', 'cancelled'):
                continue
            parents = connection.execute('''SELECT p.* FROM studio_dependencies d
                JOIN workflow_jobs p ON p.id=d.requires_id WHERE d.job_id=?''', (job['id'],)).fetchall()
            if parents and all(parent['status'] == 'done' for parent in parents):
                for parent in parents:
                    self._record_workflow_handoff(connection, parent, job)

    def repair_workflow_office(self):
        """Restore missing notifications/events without rerunning or approving a model call."""
        with self.connect() as connection:
            connection.execute('BEGIN IMMEDIATE')
            for plan in connection.execute('SELECT id FROM studio_plans').fetchall():
                self._sync_studio_office(connection, plan['id'])
            for job in connection.execute("SELECT id FROM workflow_jobs WHERE plan_id IS NULL AND status='review'").fetchall():
                self._sync_workflow_office(connection, job['id'])

    def office_workflow_handoffs(self, owner_id, company_id):
        with self.connect() as connection:
            self._owned(connection, owner_id, company_id)
            return [dict(row) for row in connection.execute('''SELECT h.id,h.source_agent_id,h.target_agent_id,
                h.target_job_id,h.target_revision,h.created_at,a.name AS source_name,b.name AS target_name,
                j.title,s.name AS step_name,j.status
                FROM office_workflow_handoffs h
                JOIN workflow_runs r ON r.id=h.run_id JOIN workflow_jobs p ON p.id=r.job_id
                JOIN workflow_jobs j ON j.id=h.target_job_id JOIN workflow_steps s ON s.id=j.step_id
                JOIN agents a ON a.id=h.source_agent_id JOIN agents b ON b.id=h.target_agent_id
                WHERE h.company_id=? AND r.review_decision IN ('approved','auto_passed')
                AND r.input_revision=p.input_revision AND h.target_revision=j.input_revision
                AND j.status NOT IN ('blocked','rejected','archived','cancelled')
                AND a.status='active' AND b.status='active'
                ORDER BY h.rowid DESC LIMIT 100''', (company_id,)).fetchall()][::-1]
