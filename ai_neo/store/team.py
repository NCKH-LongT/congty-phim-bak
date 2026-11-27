"""Staff, department model assignment and task creation."""

from ai_neo.store.common import next_real_name, DEMO_TASKS, new_id, NotFound


class TeamMixin:
    def seed_agents(self, owner_id, company_id):
        """Add a named employee for each role, once per owned company."""
        with self.connect() as connection:
            company = connection.execute(
                "SELECT id FROM companies WHERE id = ? AND owner_id = ?",
                (company_id, owner_id),
            ).fetchone()
            if company is None:
                raise NotFound
            roles = connection.execute(
                """SELECT r.id FROM roles r JOIN departments d ON d.id = r.department_id
                   LEFT JOIN agents a ON a.role_id = r.id
                   WHERE r.company_id = ? AND a.id IS NULL ORDER BY d.position, r.position""",
                (company_id,),
            ).fetchall()
            used = {row["name"] for row in connection.execute(
                "SELECT name FROM agents WHERE company_id=?", (company_id,),
            )}
            connection.executemany(
                "INSERT INTO agents (id, company_id, role_id, name, appearance) VALUES (?, ?, ?, ?, ?)",
                ((new_id(), company_id, role["id"], next_real_name(used), index % 8)
                 for index, role in enumerate(roles)),
            )
        return len(roles)

    def seed_demo_tasks(self, owner_id, company_id):
        """Give one clearly labelled example task to each seeded department."""
        with self.connect() as connection:
            if connection.execute(
                "SELECT 1 FROM companies WHERE id = ? AND owner_id = ?", (company_id, owner_id)
            ).fetchone() is None:
                raise NotFound
            if connection.execute(
                "SELECT 1 FROM tasks WHERE company_id = ? LIMIT 1", (company_id,)
            ).fetchone():
                return 0
            rows = connection.execute(
                """SELECT d.position, MIN(a.rowid) AS agent_rowid
                   FROM departments d JOIN roles r ON r.department_id = d.id
                   JOIN agents a ON a.role_id = r.id
                   WHERE d.company_id = ? AND d.system_key='' GROUP BY d.id ORDER BY d.position""",
                (company_id,),
            ).fetchall()
            for row in rows:
                agent = connection.execute(
                    "SELECT id FROM agents WHERE rowid = ?", (row["agent_rowid"],)
                ).fetchone()
                title = DEMO_TASKS[row["position"] % len(DEMO_TASKS)]
                connection.execute(
                    "INSERT INTO tasks (id, company_id, agent_id, title) VALUES (?, ?, ?, ?)",
                    (new_id(), company_id, agent["id"], title),
                )
        return len(rows)

    def company_team(self, owner_id, company_id):
        with self.connect() as connection:
            if connection.execute(
                "SELECT 1 FROM companies WHERE id = ? AND owner_id = ?", (company_id, owner_id)
            ).fetchone() is None:
                raise NotFound
            agents = connection.execute(
                """SELECT a.*, r.title AS role_title, r.responsibilities AS role_responsibilities,
                          m.name AS model_display, d.id AS department_id,
                          d.name AS department_name, d.position AS department_position,
                          d.model_id AS department_model_id,
                          COALESCE(
                            (SELECT j.title || ' · ' || s.name FROM workflow_jobs j
                             JOIN workflow_steps s ON s.id = j.step_id
                             WHERE j.agent_id = a.id AND j.status IN ('queued','running')
                             ORDER BY j.updated_at DESC, j.rowid DESC LIMIT 1),
                            (SELECT t.title FROM tasks t WHERE t.agent_id = a.id AND t.status = 'doing'
                             ORDER BY t.created_at DESC, t.rowid DESC LIMIT 1)) AS active_task
                   FROM agents a JOIN roles r ON r.id = a.role_id
                   JOIN departments d ON d.id = r.department_id
                   LEFT JOIN model_connections m ON m.id=d.model_id
                   WHERE a.company_id = ? AND a.status = 'active'
                   ORDER BY d.position, r.position, a.created_at, a.id""",
                (company_id,),
            ).fetchall()
            tasks = connection.execute(
                """SELECT t.*, a.name AS agent_name, r.title AS role_title,
                          o.status AS output_status,o.result_text,o.error_text AS output_error
                   FROM tasks t JOIN agents a ON a.id = t.agent_id
                   JOIN roles r ON r.id = a.role_id
                   LEFT JOIN task_outputs o ON o.task_id=t.id
                   WHERE t.company_id = ? ORDER BY (t.status = 'done'), t.created_at DESC, t.rowid DESC""",
                (company_id,),
            ).fetchall()
            agents = [dict(agent) for agent in agents]
            for agent in agents:
                work = self._agent_work(connection, agent['id'])
                agent['work'] = work
                agent['busy'] = self._presence_busy(connection, agent['id'])
                if work:
                    agent['active_task'] = work['title']
                    if agent['busy'] or agent['npc_place'] is None:
                        agent['npc_activity'] = work['activity']
                    if agent['busy']:
                        agent['npc_place'] = None
        film_activity = self.direct_film_activity(owner_id,company_id)
        for agent in agents:
            work = film_activity.get(agent['id'])
            if work and (not agent['work'] or agent['work'].get('status')!='running'):
                agent['work'] = work
                agent['busy'] = True
                agent['active_task'] = work['title']
                agent['npc_activity'] = work['activity']
                agent['npc_place'] = None
        return agents, tasks

    def add_agent(self, owner_id, company_id, role_id, name, appearance):
        self.check_guardrail(owner_id, company_id, 'create_agent', name)
        agent_id = new_id()
        with self.connect() as connection:
            cursor = connection.execute(
                """INSERT INTO agents (id, company_id, role_id, name, appearance)
                   SELECT ?, c.id, r.id, ?, ? FROM companies c
                   JOIN roles r ON r.company_id = c.id
                   WHERE c.id = ? AND c.owner_id = ? AND r.id = ? AND r.archived=0 AND r.system_key=''""",
                (agent_id, name, appearance, company_id, owner_id, role_id),
            )
            if cursor.rowcount != 1:
                raise NotFound
            connection.execute(
                """UPDATE workflow_jobs SET agent_id = ?, status = 'queued'
                   WHERE company_id = ? AND status = 'waiting_model' AND agent_id IS NULL
                   AND step_id IN (SELECT id FROM workflow_steps WHERE company_id = ? AND role_id = ?)""",
                (agent_id, company_id, company_id, role_id),
            )
            self.sync_iso_role_slots(connection, company_id)
        return agent_id

    def add_task(self, owner_id, company_id, agent_id, title):
        self.check_guardrail(owner_id, company_id, 'create_task', title)
        task_id = new_id()
        with self.connect() as connection:
            cursor = connection.execute(
                """INSERT INTO tasks (id, company_id, agent_id, title)
                   SELECT ?, c.id, a.id, ? FROM companies c
                   JOIN agents a ON a.company_id = c.id
                   WHERE c.id = ? AND c.owner_id = ? AND a.id = ? AND a.status = 'active' AND a.system_key=''""",
                (task_id, title, company_id, owner_id, agent_id),
            )
            if cursor.rowcount != 1:
                raise NotFound
            connection.execute("INSERT INTO task_outputs(task_id) VALUES (?)", (task_id,))
            self._sync_work_activity(connection, agent_id)
        return task_id

    def complete_task(self, owner_id, company_id, task_id, rating=4):
        if rating not in (1, 2, 3, 4, 5):
            raise ValueError("Đánh giá phải từ 1 đến 5 sao")
        with self.connect() as connection:
            connection.execute('BEGIN IMMEDIATE')
            self._owned(connection, owner_id, company_id)
            task = connection.execute("SELECT agent_id,title FROM tasks WHERE id=? AND company_id=?", (task_id, company_id)).fetchone()
            output = connection.execute("SELECT status FROM task_outputs WHERE task_id=?", (task_id,)).fetchone()
            if output and output["status"] != "review":
                raise ValueError("Cần chờ bản nháp để kiểm duyệt trước khi trả lương")
            cursor = connection.execute(
                """UPDATE tasks SET status = 'done', completed_at = CURRENT_TIMESTAMP
                   WHERE id = ? AND company_id = ? AND status = 'doing'
                   AND EXISTS (SELECT 1 FROM companies c WHERE c.id = tasks.company_id AND c.owner_id = ?)""",
                (task_id, company_id, owner_id),
            )
            if cursor.rowcount != 1:
                raise NotFound
            self._pay_agent(connection, company_id, task["agent_id"], rating, task["title"], task_id=task_id)
            self._sync_work_activity(connection, task['agent_id'])

    def set_department_model(self, owner_id, company_id, department_id, model_id):
        with self.connect() as connection:
            connection.execute('BEGIN IMMEDIATE')
            self._owned(connection, owner_id, company_id)
            self._set_department_model(connection, company_id, department_id, model_id)

    def _set_department_model(self, connection, company_id, department_id, model_id):
        """Reuse assignment/resume rules inside an already-authorized transaction."""
        previous = connection.execute('SELECT model_id,system_key FROM departments WHERE id=? AND company_id=?',
                                      (department_id, company_id)).fetchone()
        if previous is None:
            raise NotFound
        modality = None
        if model_id:
            model = connection.execute('''SELECT m.*,c.requires_key AS catalog_requires_key FROM model_connections m
                LEFT JOIN model_catalog c ON c.id=m.catalog_id WHERE m.id=? AND m.company_id=? AND m.enabled=1''',
                (model_id, company_id)).fetchone()
            if model is None:
                raise NotFound
            modality = model['modality']
            if previous['system_key'] in ('iso', 'it') and modality != 'text':
                raise ValueError('Phòng ISO/IT chỉ nhận model văn bản. Hãy chọn model text.')
            from ai_neo.model_connection import connection_info
            info = connection_info(model)
            if info['credential'] == 'missing':
                raise ValueError('Model thiếu API key. Bổ sung key hoặc chọn model khác.')
            if info['model_mismatch']:
                raise ValueError('Model ID không phù hợp endpoint. Chọn lại model theo nhà cung cấp.')
        cursor = connection.execute(
            "UPDATE departments SET model_id = ? WHERE id = ? AND company_id = ?",
            (model_id or None, department_id, company_id),
        )
        if cursor.rowcount != 1:
            raise NotFound
        connection.execute(
            "UPDATE agents SET model_id=NULL WHERE role_id IN (SELECT id FROM roles WHERE department_id=?)",
            (department_id,),
        )
        connection.execute(
            """UPDATE workflow_jobs SET status = 'queued' WHERE company_id = ?
               AND status = 'waiting_model' AND agent_id IN
               (SELECT a.id FROM agents a JOIN roles r ON r.id = a.role_id
                WHERE r.department_id = ?)""",
            (company_id, department_id),
        )
        if modality == 'text':
            connection.execute("""UPDATE task_outputs SET status='queued',error_text='',updated_at=CURRENT_TIMESTAMP
                WHERE status='waiting_model' AND task_id IN (
                    SELECT t.id FROM tasks t JOIN agents a ON a.id=t.agent_id
                    JOIN roles r ON r.id=a.role_id
                    WHERE t.company_id=? AND t.status='doing' AND r.department_id=?)""",
                (company_id, department_id))
        if model_id:
            self._resume_pricing_jobs(connection, company_id, model_id)
        if model_id and previous and previous['model_id'] != model_id:
            connection.execute("""UPDATE workflow_jobs SET status='queued',budget_block_reason='',error_text=''
                WHERE company_id=? AND status='error' AND budget_block_reason='output_token_limit'
                AND agent_id IN (SELECT a.id FROM agents a JOIN roles r ON r.id=a.role_id WHERE r.department_id=?)""",
                (company_id, department_id))
        connection.execute("""UPDATE shot_parts SET status='queued' WHERE status='waiting_model'
                              AND shot_id IN (SELECT id FROM shots WHERE company_id=?)""", (company_id,))

    def update_agent(self, owner_id, company_id, agent_id, role_id, model_id=None, prompt=None):
        if prompt is not None:
            self.check_guardrail(owner_id, company_id, 'agent_prompt', prompt)
        if model_id:
            raise ValueError("Model AI được gán theo phòng ban; hãy đổi model tại cấu hình phòng ban.")
        with self.connect() as connection:
            self._owned(connection, owner_id, company_id)
            if connection.execute(
                "SELECT 1 FROM roles WHERE id = ? AND company_id = ? AND archived=0 AND system_key=''", (role_id, company_id)
            ).fetchone() is None:
                raise NotFound
            if connection.execute(
                "SELECT 1 FROM agents WHERE id=? AND company_id=? AND system_key<>''",
                (agent_id, company_id),
            ).fetchone():
                raise NotFound
            cursor = connection.execute(
                """UPDATE agents SET role_id = ?, model_id = NULL, prompt = COALESCE(?, prompt),
                   npc_personality = CASE WHEN role_id != ? THEN '' ELSE npc_personality END,
                   npc_plan = CASE WHEN role_id != ? THEN '' ELSE npc_plan END,
                   npc_wish = CASE WHEN role_id != ? THEN '' ELSE npc_wish END,
                   npc_next_at = CASE WHEN role_id != ? THEN 0 ELSE npc_next_at END
                   WHERE id = ? AND company_id = ? AND status = 'active'""",
                (role_id, prompt, role_id, role_id, role_id, role_id, agent_id, company_id),
            )
            if cursor.rowcount != 1:
                raise NotFound
            connection.execute(
                """UPDATE workflow_jobs SET status = 'queued' WHERE company_id = ?
                   AND agent_id = ? AND status = 'waiting_model'""",
                (company_id, agent_id),
            )
            for job in connection.execute(
                """SELECT j.id, j.step_id FROM workflow_jobs j JOIN workflow_steps s ON s.id = j.step_id
                   WHERE j.company_id = ? AND j.agent_id = ? AND j.status IN ('queued','waiting_model')
                   AND s.role_id != ? AND NOT EXISTS(SELECT 1 FROM iso_plan_runs i WHERE i.plan_id=j.plan_id)""",
                (company_id, agent_id, role_id),
            ).fetchall():
                replacement = self._agent_for_step(connection, company_id, job["step_id"])
                connection.execute(
                    "UPDATE workflow_jobs SET agent_id = ?, status = ? WHERE id = ?",
                    (replacement, "queued" if replacement else "waiting_model", job["id"]),
                )
            connection.execute(
                """UPDATE workflow_jobs SET agent_id = ?, status = 'queued'
                   WHERE company_id = ? AND status = 'waiting_model' AND agent_id IS NULL
                   AND step_id IN (SELECT id FROM workflow_steps WHERE company_id = ? AND role_id = ?)""",
                (agent_id, company_id, company_id, role_id),
            )
            self.sync_iso_role_slots(connection, company_id)
