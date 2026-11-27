"""Recruitment and staff lifecycle."""

from ai_neo.store.common import next_real_name, new_id, NotFound


class ManagementMixin:
    def ensure_management_agents(self, company_id):
        """Give each film department a manager, and the studio two advisory agents."""
        with self.connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            if connection.execute("SELECT 1 FROM companies WHERE id=? AND studio_profile<>''", (company_id,)).fetchone():
                return
            departments = connection.execute(
                "SELECT id, name FROM departments WHERE company_id = ? AND system_key='' ORDER BY position", (company_id,)
            ).fetchall()
            if not departments:
                return
            used = {row["name"] for row in connection.execute(
                "SELECT name FROM agents WHERE company_id=?", (company_id,),
            )}
            specs = [(d["id"], "Quản lý phòng ban",
                      "Theo dõi công việc, năng lực và lỗi của nhân viên; đề xuất cải tiến và báo cáo chủ công ty.")
                     for d in departments]
            specs += [(departments[0]["id"], "Phó giám đốc cải tiến",
                       "Phân tích chi phí, số token và các điểm nghẽn; đề xuất cách giảm chi phí cho chủ công ty."),
                      (departments[0]["id"], "Chuyên viên thống kê token",
                       "Theo dõi mức tiêu hao token, chi phí theo nhân sự và phòng ban; báo cáo số liệu chính xác.")]
            for index, (department_id, title, duties) in enumerate(specs):
                role = connection.execute(
                    "SELECT id FROM roles WHERE department_id = ? AND title = ?",
                    (department_id, title),
                ).fetchone()
                if role is None:
                    role_id = new_id()
                    position = connection.execute(
                        "SELECT COALESCE(MAX(position)+1,0) FROM roles WHERE department_id = ?",
                        (department_id,),
                    ).fetchone()[0]
                    connection.execute(
                        "INSERT INTO roles (id,company_id,department_id,title,responsibilities,position) VALUES (?, ?, ?, ?, ?, ?)",
                        (role_id, company_id, department_id, title, duties, position),
                    )
                else:
                    role_id = role["id"]
                if connection.execute(
                    "SELECT 1 FROM agents WHERE company_id = ? AND role_id = ?",
                    (company_id, role_id),
                ).fetchone() is None:
                    connection.execute(
                        """INSERT INTO agents (id, company_id, role_id, name, appearance, prompt)
                           VALUES (?, ?, ?, ?, ?, ?)""",
                        (new_id(), company_id, role_id, next_real_name(used), index % 8, duties),
                    )

    def fire_agent(self, owner_id, company_id, agent_id):
        with self.connect() as connection:
            connection.execute('BEGIN IMMEDIATE')
            self._owned(connection, owner_id, company_id)
            agent = connection.execute(
                "SELECT id FROM agents WHERE id = ? AND company_id = ? AND status = 'active' AND system_key=''",
                (agent_id, company_id),
            ).fetchone()
            if agent is None:
                raise NotFound
            for task in connection.execute("SELECT id FROM tasks WHERE agent_id=? AND status='doing'", (agent_id,)).fetchall():
                self._refund_hire(connection, task['id'])
            connection.execute("UPDATE agents SET status = 'fired' WHERE id = ?", (agent_id,))
            connection.execute(
                "UPDATE tasks SET status = 'done', completed_at = CURRENT_TIMESTAMP WHERE agent_id = ? AND status = 'doing'",
                (agent_id,),
            )
            jobs = connection.execute(
                """SELECT id, step_id FROM workflow_jobs WHERE agent_id = ? AND status IN ('queued','running','waiting_model')
                AND NOT EXISTS(SELECT 1 FROM iso_plan_runs i WHERE i.plan_id=workflow_jobs.plan_id)""",
                (agent_id,),
            ).fetchall()
            for job in jobs:
                replacement = self._agent_for_step(connection, company_id, job["step_id"])
                connection.execute(
                    """UPDATE workflow_jobs SET agent_id = ?, status = ?, error_text = ?,
                       updated_at = CURRENT_TIMESTAMP WHERE id = ?""",
                    (replacement, "queued" if replacement else "waiting_model",
                     "Nhân sự cũ đã nghỉ; đang chờ người thay thế." if not replacement else "", job["id"]),
                )
            for job in connection.execute(
                """SELECT id, step_id FROM workflow_jobs WHERE agent_id = ? AND status = 'review'
                AND NOT EXISTS(SELECT 1 FROM iso_plan_runs i WHERE i.plan_id=workflow_jobs.plan_id)""",
                (agent_id,),
            ).fetchall():
                replacement = self._agent_for_step(connection, company_id, job["step_id"])
                connection.execute("UPDATE workflow_jobs SET agent_id = ? WHERE id = ?", (replacement, job["id"]))
            connection.execute("""UPDATE workflow_jobs SET agent_id=NULL,status='blocked',input_revision=input_revision+1
                WHERE agent_id=? AND status IN ('queued','waiting_model') AND plan_id IN(SELECT plan_id FROM iso_plan_runs)
                AND NOT EXISTS(SELECT 1 FROM studio_requests r WHERE r.job_id=workflow_jobs.id
                    AND r.revision=workflow_jobs.input_revision AND r.status IN ('running','uncertain'))""",(agent_id,))
            self.sync_iso_role_slots(connection, company_id)

    def agents_all(self, owner_id, company_id):
        with self.connect() as connection:
            self._owned(connection, owner_id, company_id)
            return connection.execute(
                """SELECT a.*, r.title AS role_title, d.name AS department_name
                   FROM agents a JOIN roles r ON r.id = a.role_id
                   JOIN departments d ON d.id = r.department_id
                   WHERE a.company_id = ? ORDER BY d.position, r.position, a.rowid""",
                (company_id,),
            ).fetchall()

    def create_recruitment(self, owner_id, company_id, role_id, name, appearance, problem, goal,
                           source_agent_id=""):
        self.check_guardrail(owner_id, company_id, 'recruitment', [name, problem, goal])
        with self.connect() as connection:
            self._owned(connection, owner_id, company_id)
            role = connection.execute(
                "SELECT title, responsibilities FROM roles WHERE id = ? AND company_id = ? AND archived=0 AND system_key=''",
                (role_id, company_id),
            ).fetchone()
            if role is None:
                raise NotFound
            if source_agent_id and connection.execute(
                "SELECT 1 FROM agents WHERE id = ? AND company_id = ?", (source_agent_id, company_id)
            ).fetchone() is None:
                raise NotFound
            prompt = (f"Bạn là {role['title']}. Trách nhiệm: {role['responsibilities']}\n"
                      f"Vấn đề cần tránh: {problem}\nMục tiêu: {goal}\n"
                      "Hãy làm đúng trách nhiệm, ghi rõ giả định và bàn giao kết quả để chủ công ty kiểm duyệt.")
            request_id = new_id()
            connection.execute(
                """INSERT INTO recruitment_requests
                   (id, company_id, role_id, source_agent_id, name, appearance, problem, goal, proposed_prompt)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (request_id, company_id, role_id, source_agent_id or None, name, appearance, problem, goal, prompt),
            )
            return request_id

    def recruitments(self, owner_id, company_id):
        with self.connect() as connection:
            self._owned(connection, owner_id, company_id)
            return connection.execute(
                """SELECT q.*, r.title AS role_title FROM recruitment_requests q
                   JOIN roles r ON r.id = q.role_id WHERE q.company_id = ? AND r.archived=0
                   ORDER BY q.created_at DESC, q.rowid DESC""", (company_id,)
            ).fetchall()

    def update_recruitment(self, owner_id, company_id, request_id, prompt):
        self.check_guardrail(owner_id, company_id, 'recruitment_prompt', prompt)
        with self.connect() as connection:
            self._owned(connection, owner_id, company_id)
            if connection.execute(
                """UPDATE recruitment_requests SET proposed_prompt = ? WHERE id = ?
                   AND company_id = ? AND status = 'draft'""",
                (prompt, request_id, company_id),
            ).rowcount != 1:
                raise NotFound

    def hire_recruitment(self, owner_id, company_id, request_id):
        with self.connect() as connection:
            self._owned(connection, owner_id, company_id)
            request = connection.execute(
                "SELECT * FROM recruitment_requests WHERE id = ? AND company_id = ? AND status = 'draft' AND role_id IN (SELECT id FROM roles WHERE archived=0)",
                (request_id, company_id),
            ).fetchone()
            if request is None:
                raise NotFound
            result = self.guardrail_in_transaction(connection, company_id, 'hire_agent',
                                                    request['proposed_prompt'], owner_id)
            if result['decision'] == 'blocked':
                raise ValueError('Liêm IT: ' + result['message'])
            agent_id = new_id()
            connection.execute(
                """INSERT INTO agents (id, company_id, role_id, name, appearance, prompt)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (agent_id, company_id, request["role_id"], request["name"], request["appearance"],
                 request["proposed_prompt"]),
            )
            connection.execute("UPDATE recruitment_requests SET status = 'hired' WHERE id = ?", (request_id,))
            connection.execute(
                """UPDATE workflow_jobs SET agent_id = ?, status = 'queued', error_text = ''
                   WHERE company_id = ? AND status = 'waiting_model' AND agent_id IS NULL
                   AND step_id IN (SELECT id FROM workflow_steps WHERE company_id = ? AND role_id = ?)""",
                (agent_id, company_id, company_id, request["role_id"]),
            )
            self.sync_iso_role_slots(connection, company_id)
