"""Custom workflow definitions and job assignment."""

import json

from ai_neo.store.common import new_id, NotFound


class WorkflowDefinitionsMixin:
    def ensure_workflow(self, owner_id, company_id):
        defaults = (
            ("Kịch bản", "script", "Biên kịch"),
            ("Ảnh nhân vật", "character", "Thiết kế hình ảnh"),
            ("Bối cảnh", "background", "Họa sĩ storyboard"),
            ("Đạo cụ", "prop", "Quản lý tài sản"),
        )
        with self.connect() as connection:
            self._owned(connection, owner_id, company_id)
            self._require_workflow(connection, company_id, "custom")
            if connection.execute("SELECT template FROM companies WHERE id=?", (company_id,)).fetchone()[0] == 'empty':
                defaults = (("Tiếp nhận", "custom", ""), ("Thực hiện", "custom", ""), ("Kiểm tra", "custom", ""))
            if connection.execute(
                "SELECT 1 FROM workflow_steps WHERE company_id = ? AND studio_key='' LIMIT 1", (company_id,)
            ).fetchone():
                return
            for position, (name, kind, role_title) in enumerate(defaults):
                role = connection.execute(
                    "SELECT id FROM roles WHERE company_id = ? AND title = ? LIMIT 1",
                    (company_id, role_title),
                ).fetchone()
                connection.execute(
                    """INSERT INTO workflow_steps
                       (id, company_id, name, kind, role_id, review_required, position)
                       VALUES (?, ?, ?, ?, ?, 1, ?)""",
                    (new_id(), company_id, name, kind, role["id"] if role else None, position),
                )

    def workflow(self, owner_id, company_id):
        self.ensure_workflow(owner_id, company_id)
        with self.connect() as connection:
            steps = connection.execute(
                """SELECT s.*, r.title AS role_title FROM workflow_steps s
                   LEFT JOIN roles r ON r.id = s.role_id
                   WHERE s.company_id = ? AND s.studio_key='' ORDER BY s.position, s.rowid""",
                (company_id,),
            ).fetchall()
            jobs = connection.execute(
                """SELECT j.*, s.name AS step_name, s.kind AS step_kind,
                          a.name AS agent_name FROM workflow_jobs j
                   JOIN workflow_steps s ON s.id = j.step_id
                   LEFT JOIN agents a ON a.id = j.agent_id
                   WHERE j.company_id = ? AND j.plan_id IS NULL ORDER BY j.created_at DESC, j.rowid DESC""",
                (company_id,),
            ).fetchall()
        return steps, jobs

    @staticmethod
    def _agent_for_step(connection, company_id, step_id):
        step = connection.execute(
            "SELECT role_id FROM workflow_steps WHERE id = ? AND company_id = ?",
            (step_id, company_id),
        ).fetchone()
        if step is None:
            raise NotFound
        if not step["role_id"]:
            return None
        agent = connection.execute(
            """SELECT id FROM agents WHERE company_id = ? AND role_id = ? AND status = 'active'
               ORDER BY created_at, rowid LIMIT 1""",
            (company_id, step["role_id"]),
        ).fetchone()
        return agent["id"] if agent else None

    def add_workflow_step(self, owner_id, company_id, name, kind, role_id, review_required):
        step_id = new_id()
        with self.connect() as connection:
            self._owned(connection, owner_id, company_id)
            self._require_workflow(connection, company_id, "custom")
            if role_id and connection.execute(
                "SELECT 1 FROM roles WHERE id = ? AND company_id = ? AND archived=0 AND system_key=''", (role_id, company_id)
            ).fetchone() is None:
                raise NotFound
            position = connection.execute(
                "SELECT COALESCE(MAX(position)+1,0) FROM workflow_steps WHERE company_id = ?",
                (company_id,),
            ).fetchone()[0]
            connection.execute(
                """INSERT INTO workflow_steps
                   (id, company_id, name, kind, role_id, review_required, position)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (step_id, company_id, name, kind, role_id or None, int(review_required), position),
            )
        return step_id

    def update_workflow_step(self, owner_id, company_id, step_id, role_id, review_required):
        with self.connect() as connection:
            self._owned(connection, owner_id, company_id)
            self._require_workflow(connection, company_id, "custom")
            if role_id and connection.execute(
                "SELECT 1 FROM roles WHERE id = ? AND company_id = ? AND archived=0 AND system_key=''", (role_id, company_id)
            ).fetchone() is None:
                raise NotFound
            cursor = connection.execute(
                """UPDATE workflow_steps SET role_id = ?, review_required = ?
                   WHERE id = ? AND company_id = ?""",
                (role_id or None, int(review_required), step_id, company_id),
            )
            if cursor.rowcount != 1:
                raise NotFound
            for job in connection.execute(
                """SELECT id FROM workflow_jobs WHERE company_id = ? AND step_id = ?
                   AND status IN ('queued','waiting_model')""", (company_id, step_id)
            ).fetchall():
                agent_id = self._agent_for_step(connection, company_id, step_id)
                connection.execute(
                    "UPDATE workflow_jobs SET agent_id = ?, status = ? WHERE id = ?",
                    (agent_id, "queued" if agent_id else "waiting_model", job["id"]),
                )

    def reorder_workflow_steps(self, owner_id, company_id, ids):
        with self.connect() as connection:
            self._owned(connection, owner_id, company_id)
            self._require_workflow(connection, company_id, "custom")
            existing = {row["id"] for row in connection.execute(
                "SELECT id FROM workflow_steps WHERE company_id = ? AND studio_key=''", (company_id,)
            )}
            if set(ids) != existing or len(ids) != len(existing):
                raise NotFound
            for position, step_id in enumerate(ids):
                connection.execute(
                    "UPDATE workflow_steps SET position = ? WHERE id = ? AND company_id = ?",
                    (position, step_id, company_id),
                )

    def add_workflow_job(self, owner_id, company_id, title, brief, project_id="", review_enabled=True):
        self.check_guardrail(owner_id, company_id, 'workflow_job', title + '\n' + brief)
        job_id = new_id()
        with self.connect() as connection:
            self._owned(connection, owner_id, company_id)
            self._require_workflow(connection, company_id, "custom")
            built = connection.execute("""SELECT spec_json FROM iso_company_builds
                WHERE company_id=? AND state='applied' ORDER BY rowid DESC LIMIT 1""",(company_id,)).fetchone()
            if built:
                spec = json.loads(built["spec_json"])
                steps = spec["steps"]
                linear = all(step["depends_on"] == ([] if index == 0 else [steps[index-1]["key"]])
                             for index,step in enumerate(steps))
                if spec["connectors"] or not linear:
                    raise ValueError("Đề án cần connector hoặc nhánh song song; chờ workflow n8n tổng quát được kiểm thử và phát hành.")
            step = connection.execute(
                "SELECT id FROM workflow_steps WHERE company_id = ? AND studio_key='' ORDER BY position LIMIT 1",
                (company_id,),
            ).fetchone()
            if step is None:
                raise NotFound
            agent_id = self._agent_for_step(connection, company_id, step["id"])
            connection.execute(
                """INSERT INTO workflow_jobs
                   (id, company_id, title, brief, project_id, review_enabled, step_id, agent_id, status)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (job_id, company_id, title, brief, project_id, int(review_enabled), step["id"], agent_id,
                 "queued" if agent_id else "waiting_model"),
            )
        return job_id

    def move_workflow_job(self, owner_id, company_id, job_id, step_id):
        with self.connect() as connection:
            self._owned(connection, owner_id, company_id)
            self._require_workflow(connection, company_id, "custom")
            agent_id = self._agent_for_step(connection, company_id, step_id)
            cursor = connection.execute(
                """UPDATE workflow_jobs SET step_id = ?, agent_id = ?, status = ?,
                   result_text = '', error_text = '', discord_notified = 0,
                   updated_at = CURRENT_TIMESTAMP WHERE id = ? AND company_id = ?
                   AND status NOT IN ('running','review','rejected','done') AND plan_id IS NULL""",
                (step_id, agent_id, "queued" if agent_id else "waiting_model", job_id, company_id),
            )
            if cursor.rowcount != 1:
                raise NotFound

    @staticmethod
    def _writable_workflow_job(connection, company_id, job_id):
        row = connection.execute("""SELECT j.plan_id,j.status,c.studio_profile FROM workflow_jobs j
            JOIN companies c ON c.id=j.company_id WHERE j.id=? AND j.company_id=?""", (job_id,company_id)).fetchone()
        if not row or row['status'] == 'archived':
            raise NotFound
        if bool(row['plan_id']) != bool(row['studio_profile']):
            raise ValueError('Workflow này không thuộc quy trình hiện tại của công ty. Chỉ xem lịch sử.')
