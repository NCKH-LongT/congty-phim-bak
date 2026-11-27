"""Studio schema, company blueprint and workflow isolation."""

from ai_neo.studio_pipeline.contracts import BLUEPRINT, NODES, SCHEMA, uid
from ai_neo.studio_pipeline.attempt_schema import SCHEMA as ATTEMPT_SCHEMA


class StudioSetupMixin:
    def ensure_studio_manager(self, connection, company_id):
        """Create the deputy for film companies once, respecting a dismissed employee."""
        legacy_director = connection.execute("""SELECT id FROM agents WHERE company_id=?
            AND studio_key='studio_director' AND system_key='' AND status='active'""",
            (company_id,)).fetchone()
        if legacy_director:
            return legacy_director['id']
        system_deputy = connection.execute("""SELECT id FROM agents WHERE company_id=?
            AND system_key='liem_deputy' AND status='active'""", (company_id,)).fetchone()
        if system_deputy:
            connection.execute("UPDATE agents SET studio_key='studio_director' WHERE id=? AND studio_key<> 'studio_director'",
                               (system_deputy['id'],))
            self._wallet(connection, system_deputy['id'], company_id)
            return system_deputy['id']
        existing = connection.execute('''SELECT a.id FROM agents a JOIN roles r ON r.id=a.role_id
            WHERE a.company_id=? AND (a.studio_key='studio_director' OR
                (a.status='active' AND r.title='Phó giám đốc cải tiến')) LIMIT 1''', (company_id,)).fetchone()
        if existing:
            return existing['id']
        department = connection.execute('''SELECT d.id FROM agents a JOIN roles r ON r.id=a.role_id
            JOIN departments d ON d.id=r.department_id WHERE a.company_id=? AND a.studio_key='An' LIMIT 1''',
            (company_id,)).fetchone()
        if not department:
            return None
        role = connection.execute("SELECT id FROM roles WHERE company_id=? AND department_id=? AND title='Phó giám đốc cải tiến'",
                                  (company_id, department['id'])).fetchone()
        role_id = role['id'] if role else uid()
        if not role:
            connection.execute('''INSERT INTO roles(id,company_id,department_id,title,responsibilities,position)
                VALUES (?,?,?,?,?,?)''', (role_id, company_id, department['id'], 'Phó giám đốc cải tiến',
                'Theo dõi công việc, báo cáo vướng mắc, phối hợp nhân sự và đề xuất cải tiến skill.', 99))
        else:
            connection.execute('UPDATE roles SET archived=0 WHERE id=?', (role_id,))
        agent_id = uid()
        name = 'Bình (phó giám đốc)' if connection.execute("SELECT 1 FROM agents WHERE company_id=? AND name='Bình' AND status='active'", (company_id,)).fetchone() else 'Bình'
        connection.execute('''INSERT INTO agents(id,company_id,role_id,name,appearance,prompt,studio_key)
            VALUES (?,?,?,?,?,?,?)''', (agent_id, company_id, role_id, name, 0, '', 'studio_director'))
        self._wallet(connection, agent_id, company_id)
        return agent_id

    def init_studio(self, connection, add_column):
        for table, name, definition in (
            ('companies', 'studio_profile', "TEXT NOT NULL DEFAULT ''"),
            ('agents', 'studio_key', "TEXT NOT NULL DEFAULT ''"),
            ('workflow_steps', 'studio_key', "TEXT NOT NULL DEFAULT ''"),
            ('workflow_jobs', 'plan_id', 'TEXT REFERENCES studio_plans(id)'),
            ('workflow_jobs', 'node_key', "TEXT NOT NULL DEFAULT ''"),
            ('workflow_jobs', 'input_revision', 'INTEGER NOT NULL DEFAULT 1'),
            ('workflow_runs', 'input_revision', 'INTEGER NOT NULL DEFAULT 1'),
            ('roles', 'archived', 'INTEGER NOT NULL DEFAULT 0'),
        ):
            add_column(table, name, definition)
        connection.executescript(SCHEMA)
        connection.executescript(ATTEMPT_SCHEMA)
        connection.execute('''CREATE TABLE IF NOT EXISTS studio_input_reviews (
            job_id TEXT NOT NULL REFERENCES workflow_jobs(id) ON DELETE CASCADE,
            revision INTEGER NOT NULL, model_id TEXT NOT NULL, fingerprint TEXT NOT NULL,
            request_id TEXT NOT NULL REFERENCES studio_requests(id) ON DELETE CASCADE,
            required_bytes INTEGER NOT NULL, approved_bytes INTEGER,
            breakdown TEXT NOT NULL, status TEXT NOT NULL CHECK(status IN ('pending','approved','rejected')),
            decided_by TEXT REFERENCES users(id), decision_note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, decided_at TEXT,
            PRIMARY KEY(job_id,revision))''')
        from .output_repair import SCHEMA as OUTPUT_REPAIR_SCHEMA
        connection.executescript(OUTPUT_REPAIR_SCHEMA)
        add_column('studio_plans', 'revision', 'INTEGER NOT NULL DEFAULT 1')
        add_column('studio_plans', 'cancelled_at', "TEXT NOT NULL DEFAULT ''")
        add_column('studio_plans', 'frozen_at', "TEXT NOT NULL DEFAULT ''")
        add_column('studio_requests', 'response_text', "TEXT NOT NULL DEFAULT ''")
        add_column('studio_requests', 'purpose', "TEXT NOT NULL DEFAULT 'work'")
        for name in ('failure_kind', 'recovery_state', 'retry_at', 'recovery_mail_id'):
            add_column('studio_requests', name, "TEXT NOT NULL DEFAULT ''")
        for name in ('finish_reason', 'model_id'):
            add_column('studio_requests', name, "TEXT NOT NULL DEFAULT ''")
        add_column('studio_requests', 'output_tokens', 'INTEGER NOT NULL DEFAULT 4096')
        add_column('model_connections', 'output_token_limit', 'INTEGER NOT NULL DEFAULT 4096')
        add_column('model_connections', 'auto_output_token_limit', 'INTEGER NOT NULL DEFAULT 32768')
        connection.execute('''CREATE TABLE IF NOT EXISTS studio_token_grants (
            request_id TEXT PRIMARY KEY REFERENCES studio_requests(id) ON DELETE CASCADE,
            job_id TEXT NOT NULL REFERENCES workflow_jobs(id) ON DELETE CASCADE,
            revision INTEGER NOT NULL, model_id TEXT NOT NULL,
            from_tokens INTEGER NOT NULL, to_tokens INTEGER NOT NULL,
            manager_agent_id TEXT REFERENCES agents(id) ON DELETE SET NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)''')
        connection.execute('CREATE INDEX IF NOT EXISTS studio_token_grants_job ON studio_token_grants(job_id,revision,model_id)')
        connection.execute('CREATE INDEX IF NOT EXISTS studio_recovery_pending ON studio_requests(recovery_state,retry_at)')

    def require_workflow(self, owner_id, company_id, kind):
        with self.connect() as connection:
            self._owned(connection, owner_id, company_id)
            self._require_workflow(connection, company_id, kind)

    @staticmethod
    def _require_workflow(connection, company_id, kind):
        company = connection.execute('SELECT studio_profile FROM companies WHERE id=?', (company_id,)).fetchone()
        actual = 'film' if company and company['studio_profile'] else 'custom'
        if actual != kind:
            raise ValueError('Công ty phim dùng kế hoạch Liêm Movie.' if actual == 'film' else
                             'Công ty lĩnh vực khác dùng workflow custom.')

    def archive_legacy_studio(self, owner_id, company_id):
        """Explicit upgrade: preserve history, remove old team from the active office."""
        with self.connect() as connection:
            connection.execute('BEGIN IMMEDIATE')
            self._owned(connection, owner_id, company_id)
            self._require_workflow(connection, company_id, 'film')
            if connection.execute("SELECT 1 FROM workflow_jobs WHERE company_id=? AND plan_id IS NULL AND status='running'", (company_id,)).fetchone() or connection.execute("""SELECT 1 FROM task_outputs o JOIN tasks t ON t.id=o.task_id
                JOIN agents a ON a.id=t.agent_id WHERE a.company_id=? AND a.studio_key='' AND o.status='running'""", (company_id,)).fetchone():
                raise ValueError('Chờ công việc cũ đang chạy hoàn tất trước khi lưu trữ đội cũ.')
            # Unfinished direct assignments go to the new specialist in the same department.
            pending = connection.execute("""SELECT t.id,r.department_id FROM tasks t JOIN agents a ON a.id=t.agent_id
                JOIN roles r ON r.id=a.role_id WHERE t.company_id=? AND a.studio_key='' AND t.status='doing'""", (company_id,)).fetchall()
            for task in pending:
                replacement = connection.execute("""SELECT a.id FROM agents a JOIN roles r ON r.id=a.role_id
                    WHERE a.company_id=? AND r.department_id=? AND a.studio_key<>'' AND a.status='active'
                    ORDER BY r.position,a.rowid LIMIT 1""", (company_id, task['department_id'])).fetchone()
                if not replacement:
                    raise ValueError('Cần người nhận bàn giao trong phòng ban trước khi dọn nhân sự.')
                connection.execute('UPDATE tasks SET agent_id=? WHERE id=?', (replacement['id'], task['id']))
            jobs = connection.execute("""UPDATE workflow_jobs SET status='archived',
                error_text='Workflow cũ đã lưu trữ khi chuyển sang Liêm Movie. Kết quả và lịch sử vẫn được giữ.',updated_at=CURRENT_TIMESTAMP
                WHERE company_id=? AND plan_id IS NULL AND status<>'archived'""", (company_id,)).rowcount
            people = connection.execute("""UPDATE agents SET status='fired',npc_place=NULL,npc_speech='',npc_activity='Đã lưu trữ'
                WHERE company_id=? AND studio_key='' AND system_key='' AND status='active'""", (company_id,)).rowcount
            connection.execute("""UPDATE roles SET archived=1 WHERE company_id=? AND id NOT IN
                (SELECT role_id FROM agents WHERE company_id=? AND (studio_key<>'' OR system_key<>'') AND status='active')""", (company_id, company_id))
            self.ensure_studio_manager(connection, company_id)
            return {'staff': people, 'jobs': jobs, 'reassigned_tasks': len(pending)}

    def apply_studio_blueprint(self, owner_id, company_id):
        """Idempotent. Keep existing people, projects and history on upgrades."""
        with self.connect() as connection:
            connection.execute('BEGIN IMMEDIATE')
            self._owned(connection, owner_id, company_id)
            if connection.execute('SELECT studio_profile FROM companies WHERE id=?', (company_id,)).fetchone()[0]:
                return
            names = list(dict.fromkeys(item['department'] for item in BLUEPRINT['staff']))
            old = connection.execute("SELECT * FROM departments WHERE company_id=? AND system_key='' ORDER BY position,rowid", (company_id,)).fetchall()
            if len(old) not in (0, 6):
                raise ValueError('Hãy chuyển công ty sang sáu phòng trước khi áp dụng đội Liêm Movie.')
            dept_ids = {}
            # Temporary names avoid unique collisions when two existing rooms swap names.
            for room in old:
                connection.execute('UPDATE departments SET name=? WHERE id=?', ('studio-migration-' + room['id'], room['id']))
            for index, name in enumerate(names):
                dept_id = old[index]['id'] if old else uid()
                dept_ids[name] = dept_id
                if old:
                    connection.execute('UPDATE departments SET name=? WHERE id=?', (name, dept_id))
                else:
                    connection.execute('INSERT INTO departments(id,company_id,name,responsibilities,position) VALUES (?,?,?,?,?)',
                                       (dept_id, company_id, name, name, index))
            for index, spec in enumerate(BLUEPRINT['staff']):
                role = connection.execute('SELECT id FROM roles WHERE department_id=? AND title=?',
                                          (dept_ids[spec['department']], spec['role'])).fetchone()
                role_id = role['id'] if role else uid()
                if not role:
                    connection.execute('INSERT INTO roles (id,company_id,department_id,title,responsibilities,position) VALUES (?,?,?,?,?,?)',
                                       (role_id, company_id, dept_ids[spec['department']], spec['role'], spec['competencies'], index))
                agent_id = uid()
                connection.execute('INSERT INTO agents(id,company_id,role_id,name,appearance,prompt,studio_key) VALUES (?,?,?,?,?,?,?)',
                                   (agent_id, company_id, role_id, spec['name'], index % 8, spec['prompt'], spec['name']))
                self._wallet(connection, agent_id, company_id)
                node = next(node for node in NODES if node[2] == spec['name'])
                connection.execute('INSERT INTO workflow_steps(id,company_id,name,kind,role_id,review_required,position,studio_key) VALUES (?,?,?,?,?,?,?,?)',
                                   (uid(), company_id, node[1], 'custom', role_id, int(node[3] == 'manual'), 100 + index, node[0]))
            connection.execute("UPDATE companies SET studio_profile='liem_movie_v1',template='film_studio_v1',organization_variant='six_room' WHERE id=?", (company_id,))
            self.ensure_studio_manager(connection, company_id)
            self.ensure_iso_company(connection, company_id)

    def studio_dashboard(self, owner_id, company_id):
        with self.connect() as connection:
            self._owned(connection, owner_id, company_id)
            staff = connection.execute('''SELECT a.id,a.name,a.prompt,a.status,a.studio_key,r.title,d.name AS department,m.name AS model
                FROM agents a JOIN roles r ON r.id=a.role_id JOIN departments d ON d.id=r.department_id
                LEFT JOIN model_connections m ON m.id=d.model_id
                WHERE a.company_id=? AND a.studio_key<>'' AND a.status='active' ORDER BY d.position,r.position''', (company_id,)).fetchall()
            plans = connection.execute('SELECT * FROM studio_plans WHERE company_id=? ORDER BY rowid DESC', (company_id,)).fetchall()
            jobs = connection.execute('''SELECT j.*,a.name AS agent_name,s.name AS step_name,
                EXISTS(SELECT 1 FROM studio_requests q WHERE q.job_id=j.id AND q.status='uncertain') AS has_uncertain_request FROM workflow_jobs j
                JOIN workflow_steps s ON s.id=j.step_id LEFT JOIN agents a ON a.id=j.agent_id
                WHERE j.company_id=? AND j.plan_id IS NOT NULL ORDER BY s.position,j.rowid''', (company_id,)).fetchall()
            policies = connection.execute('SELECT * FROM studio_review_policies WHERE company_id=?', (company_id,)).fetchall()
            requests = connection.execute('''SELECT q.*,j.title FROM studio_requests q JOIN workflow_jobs j ON j.id=q.job_id
                WHERE j.company_id=? ORDER BY q.rowid DESC LIMIT 50''', (company_id,)).fetchall()
            archive = connection.execute("SELECT id,title FROM workflow_jobs WHERE company_id=? AND status='archived' ORDER BY rowid DESC", (company_id,)).fetchall()
            archive_tasks = connection.execute('''SELECT t.id,t.title FROM tasks t JOIN agents a ON a.id=t.agent_id
                WHERE t.company_id=? AND a.status='fired' ORDER BY t.rowid DESC''', (company_id,)).fetchall()
        return {'film_operations': self.film_operations(owner_id, company_id), 'archive_tasks': archive_tasks, 'staff': staff, 'plans': plans, 'jobs': jobs, 'policies': policies, 'requests': requests,
                'archive': archive, 'estimate': self.studio_budget_estimate(owner_id, company_id)}
