"""Company-scoped n8n workflow bindings and read-only integration tokens."""

import re
import secrets
import hashlib
import json
import time
from uuid import UUID, uuid4
from ai_neo.errors import NotFound


class N8nBindingsMixin:
    @staticmethod
    def init_n8n(connection):
        connection.execute('''CREATE TABLE IF NOT EXISTS n8n_workflow_bindings (
            id TEXT PRIMARY KEY, company_id TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
            workflow_id TEXT NOT NULL, title TEXT NOT NULL,
            agent_id TEXT NOT NULL REFERENCES agents(id), revision INTEGER NOT NULL DEFAULT 1,
            status TEXT NOT NULL DEFAULT 'draft' CHECK(status='draft'),
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(company_id, workflow_id))''')
        connection.execute('CREATE UNIQUE INDEX IF NOT EXISTS n8n_binding_one_company ON n8n_workflow_bindings(workflow_id)')
        connection.execute('''CREATE TABLE IF NOT EXISTS n8n_workflow_checks (
            binding_id TEXT PRIMARY KEY REFERENCES n8n_workflow_bindings(id) ON DELETE CASCADE,
            workflow_name TEXT NOT NULL, active INTEGER NOT NULL, checked_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)''')
        columns = {row[1] for row in connection.execute('PRAGMA table_info(n8n_workflow_bindings)')}
        for name, definition in (
            ('managed', 'INTEGER NOT NULL DEFAULT 0'),
            ('template_version', "TEXT NOT NULL DEFAULT ''"),
            ('credential_id', "TEXT NOT NULL DEFAULT ''"),
            ('run_credential_id', "TEXT NOT NULL DEFAULT ''"),
            ('webhook_path', "TEXT NOT NULL DEFAULT ''"),
            ('role_slot_id', 'TEXT'),
        ):
            if name not in columns:
                connection.execute(f'ALTER TABLE n8n_workflow_bindings ADD COLUMN {name} {definition}')
        connection.execute('CREATE UNIQUE INDEX IF NOT EXISTS n8n_one_managed_company ON n8n_workflow_bindings(company_id) WHERE managed=1')
        connection.execute('''UPDATE n8n_workflow_bindings SET role_slot_id=(
            SELECT s.id FROM workflow_role_slots s JOIN agents a ON a.role_id=s.role_id
            WHERE a.id=n8n_workflow_bindings.agent_id AND s.company_id=n8n_workflow_bindings.company_id
            LIMIT 1) WHERE role_slot_id IS NULL''')
        connection.executescript('''
            CREATE TRIGGER IF NOT EXISTS n8n_binding_slot_insert
            AFTER INSERT ON n8n_workflow_bindings BEGIN
                UPDATE n8n_workflow_bindings SET role_slot_id=(
                    SELECT s.id FROM workflow_role_slots s JOIN agents a ON a.role_id=s.role_id
                    WHERE a.id=NEW.agent_id AND s.company_id=NEW.company_id LIMIT 1)
                WHERE id=NEW.id;
            END;
            CREATE TRIGGER IF NOT EXISTS n8n_binding_slot_agent_change
            AFTER UPDATE OF agent_id ON n8n_workflow_bindings BEGIN
                UPDATE n8n_workflow_bindings SET role_slot_id=(
                    SELECT s.id FROM workflow_role_slots s JOIN agents a ON a.role_id=s.role_id
                    WHERE a.id=NEW.agent_id AND s.company_id=NEW.company_id LIMIT 1)
                WHERE id=NEW.id;
            END;
        ''')
        connection.execute('''CREATE TABLE IF NOT EXISTS n8n_company_tokens (
            company_id TEXT PRIMARY KEY REFERENCES companies(id) ON DELETE CASCADE,
            owner_id TEXT NOT NULL REFERENCES users(id),
            token_hash TEXT NOT NULL UNIQUE,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)''')
        connection.execute('''CREATE TABLE IF NOT EXISTS n8n_workflow_runs (
            id TEXT PRIMARY KEY, binding_id TEXT REFERENCES n8n_workflow_bindings(id) ON DELETE SET NULL,
            company_id TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
            workflow_id TEXT NOT NULL, owner_id TEXT NOT NULL REFERENCES users(id), status TEXT NOT NULL,
            job_count INTEGER NOT NULL DEFAULT 0, result_sha256 TEXT NOT NULL DEFAULT '',
            error_text TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            finished_at TEXT)''')
        run_columns = {row[1] for row in connection.execute('PRAGMA table_info(n8n_workflow_runs)')}
        if 'director_report' not in run_columns:
            connection.execute("ALTER TABLE n8n_workflow_runs ADD COLUMN director_report TEXT NOT NULL DEFAULT ''")

    def n8n_mcp_user(self, token):
        from ai_neo.store.common import token_digest
        if not token or len(token) > 128:
            return None
        with self.connect() as connection:
            return connection.execute('''SELECT t.owner_id AS id,t.company_id FROM n8n_company_tokens t
                JOIN companies c ON c.id=t.company_id AND c.owner_id=t.owner_id
                JOIN users u ON u.id=t.owner_id AND u.is_active=1
                WHERE t.token_hash=?''', (token_digest(token),)).fetchone()

    def admin_n8n_companies(self, admin_id):
        with self.connect() as connection:
            self._require_admin(connection, admin_id)
            return connection.execute('''SELECT c.id,c.name,u.email,b.workflow_id,b.template_version
                FROM companies c JOIN users u ON u.id=c.owner_id AND u.is_active=1
                LEFT JOIN n8n_workflow_bindings b ON b.company_id=c.id AND b.managed=1
                ORDER BY u.email,c.name,c.id''').fetchall()

    def admin_n8n_company(self, admin_id, company_id):
        with self.connect() as connection:
            self._require_admin(connection, admin_id)
            company = connection.execute('''SELECT c.*,u.email AS owner_email FROM companies c
                JOIN users u ON u.id=c.owner_id AND u.is_active=1 WHERE c.id=?''', (company_id,)).fetchone()
            if company is None:
                raise NotFound
            agents = connection.execute("""SELECT a.id,a.name,r.title AS role_title FROM agents a
                JOIN roles r ON r.id=a.role_id WHERE a.company_id=? AND a.status='active'
                AND a.system_key IN ('', 'liem_iso')
                ORDER BY CASE WHEN a.system_key='liem_iso' THEN 1 ELSE 0 END, a.name""",
                                        (company_id,)).fetchall()
            binding = connection.execute('SELECT * FROM n8n_workflow_bindings WHERE company_id=? AND managed=1',
                                         (company_id,)).fetchone()
            return company, agents, binding

    def provision_n8n_company(self, admin_id, company_id, agent_id):
        from ai_neo.store.common import token_digest
        from ai_neo.n8n.client import (fetch_workflow_data, create_credential, create_header_credential,
                                       create_workflow, delete_resource, run_header_value)
        from ai_neo.n8n.template import MASTER_ID, clone_master
        token = secrets.token_urlsafe(32)
        digest = token_digest(token)
        run_key = run_header_value(company_id)
        webhook_path = secrets.token_hex(16)
        with self.connect() as connection:
            connection.execute('BEGIN IMMEDIATE')
            self._require_admin(connection, admin_id)
            company = connection.execute('''SELECT c.*,u.email AS owner_email FROM companies c
                JOIN users u ON u.id=c.owner_id AND u.is_active=1 WHERE c.id=?''', (company_id,)).fetchone()
            if company is None:
                raise NotFound
            if not connection.execute("SELECT 1 FROM agents WHERE id=? AND company_id=? AND status='active'", (agent_id,company_id)).fetchone():
                raise ValueError('Chọn nhân sự đang hoạt động trong công ty.')
            if connection.execute('SELECT 1 FROM n8n_company_tokens WHERE company_id=?', (company_id,)).fetchone():
                raise ValueError('Công ty đã có workflow n8n hoặc đang được cấp; hãy kiểm tra trước.')
            connection.execute('INSERT INTO n8n_company_tokens(company_id,owner_id,token_hash) VALUES(?,?,?)',
                               (company_id,company['owner_id'],digest))
        credential_id = run_credential_id = workflow_id = ''
        try:
            master = fetch_workflow_data(MASTER_ID)
            credential_name = 'Liêm Studio · ' + company_id
            credential_id = create_credential(credential_name, token)
            run_credential_id = create_header_credential('Liêm Studio run · ' + company_id,
                                                          'X-Liem-Run-Key', run_key)
            workflow, version = clone_master(master, company, credential_id, run_credential_id, webhook_path)
            workflow_id = create_workflow(workflow)
            with self.connect() as connection:
                connection.execute('BEGIN IMMEDIATE')
                self._require_admin(connection, admin_id)
                if not connection.execute('SELECT 1 FROM n8n_company_tokens WHERE company_id=? AND token_hash=?',
                                          (company_id,digest)).fetchone():
                    raise ValueError('Yêu cầu cấp workflow đã thay đổi.')
                binding_id = str(uuid4())
                connection.execute('''INSERT INTO n8n_workflow_bindings
                    (id,company_id,workflow_id,title,agent_id,managed,template_version,credential_id,
                     run_credential_id,webhook_path)
                    VALUES(?,?,?,?,?,1,?,?,?,?)''', (binding_id,company_id,workflow_id,workflow['name'],agent_id,
                                                     version,credential_id,run_credential_id,webhook_path))
                connection.execute('''INSERT INTO n8n_workflow_checks(binding_id,workflow_name,active)
                    VALUES(?,?,0)''', (binding_id,workflow['name']))
            return workflow_id
        except Exception:
            with self.connect() as connection:
                connection.execute('DELETE FROM n8n_company_tokens WHERE company_id=? AND token_hash=?', (company_id,digest))
            for kind, resource_id in (('workflows',workflow_id), ('credentials',credential_id),
                                      ('credentials',run_credential_id)):
                if resource_id:
                    try:
                        delete_resource(kind, resource_id)
                    except ValueError:
                        pass
            raise

    def revoke_n8n_company(self, admin_id, company_id):
        from ai_neo.n8n.client import delete_resource, unpublish_workflow
        with self.connect() as connection:
            connection.execute('BEGIN IMMEDIATE')
            self._require_admin(connection, admin_id)
            binding = connection.execute('SELECT * FROM n8n_workflow_bindings WHERE company_id=? AND managed=1',
                                         (company_id,)).fetchone()
            if binding is None:
                raise NotFound
            workflow_id, credential_id = binding['workflow_id'], binding['credential_id']
            run_credential_id = binding['run_credential_id']
            connection.execute('DELETE FROM n8n_company_tokens WHERE company_id=?', (company_id,))
            connection.execute('DELETE FROM n8n_workflow_bindings WHERE id=?', (binding['id'],))
        failures = []
        try:
            unpublish_workflow(workflow_id)
        except ValueError:
            failures.append('unpublish')
        for kind, resource_id in (('workflows',workflow_id), ('credentials',credential_id),
                                  ('credentials',run_credential_id)):
            if resource_id:
                try:
                    delete_resource(kind, resource_id)
                except ValueError:
                    failures.append(kind)
        if failures:
            raise ValueError('Đã thu hồi token MCP; cần xóa tài nguyên n8n còn sót bằng tài khoản quản trị.')

    def n8n_bindings(self, owner_id, company_id):
        with self.connect() as connection:
            self._owned(connection, owner_id, company_id)
            return connection.execute('''SELECT b.*,a.name AS agent_name,a.status AS agent_status,
                n.workflow_name,n.active AS workflow_active,n.checked_at,
                r.status AS run_status,r.job_count,r.error_text AS run_error,r.created_at AS run_at,
                EXISTS(SELECT 1 FROM agents d WHERE d.company_id=b.company_id AND d.status='active'
                    AND d.studio_key='studio_director') AS director_available
                FROM n8n_workflow_bindings b JOIN agents a ON a.id=b.agent_id
                LEFT JOIN n8n_workflow_checks n ON n.binding_id=b.id
                LEFT JOIN n8n_workflow_runs r ON r.id=(SELECT id FROM n8n_workflow_runs
                    WHERE binding_id=b.id ORDER BY created_at DESC,rowid DESC LIMIT 1)
                WHERE b.company_id=? ORDER BY b.created_at,b.id''', (company_id,)).fetchall()

    def n8n_company_runs(self, owner_id, company_id):
        with self.connect() as connection:
            self._owned(connection, owner_id, company_id)
            return connection.execute('''SELECT id,workflow_id,status,job_count,error_text,director_report,created_at
                FROM n8n_workflow_runs WHERE company_id=? ORDER BY created_at DESC,rowid DESC LIMIT 20''',
                (company_id,)).fetchall()

    def run_n8n_director(self, owner_id, company_id, binding_id, request_id):
        """Let the deputy act only after this company's n8n inspection succeeds."""
        from ai_neo.office_economy.supervision import supervise
        self.run_n8n_binding(owner_id, company_id, binding_id, request_id)
        with self.connect() as connection:
            connection.execute('BEGIN IMMEDIATE')
            self._owned(connection, owner_id, company_id)
            run = connection.execute('''SELECT status,director_report FROM n8n_workflow_runs
                WHERE id=? AND company_id=? AND binding_id=?''', (request_id, company_id, binding_id)).fetchone()
            if not run or run['status'] != 'success':
                raise ValueError('n8n chưa kiểm tra thành công; phó giám đốc chưa được giao hành động.')
            if run['director_report']:
                return json.loads(run['director_report'])
            director = connection.execute('''SELECT a.id FROM agents a WHERE a.company_id=?
                AND a.status='active' AND a.studio_key='studio_director' LIMIT 1''', (company_id,)).fetchone()
            if not director:
                raise ValueError('Công ty chưa có phó giám đốc đang hoạt động.')
            report = supervise(self, connection, company_id, director['id'],
                               'kiểm tra hối thúc workflow nhân viên')
            connection.execute('UPDATE n8n_workflow_runs SET director_report=? WHERE id=?',
                               (json.dumps(report, ensure_ascii=False), request_id))
            return report

    def publish_n8n_company(self, admin_id, company_id):
        from ai_neo.n8n.client import publish_workflow, unpublish_workflow, trigger_workflow
        with self.connect() as connection:
            self._require_admin(connection, admin_id)
            binding = connection.execute('SELECT * FROM n8n_workflow_bindings WHERE company_id=? AND managed=1',
                                         (company_id,)).fetchone()
            if binding is None:
                raise NotFound
            workflow_id = binding['workflow_id']
            webhook_path = binding['webhook_path']
        result = publish_workflow(workflow_id)
        if not result.get('activeVersionId') and not result.get('active'):
            raise ValueError('n8n chưa xác nhận workflow đã được bật.')
        ready = False
        for attempt in range(3):
            try:
                check = trigger_workflow(webhook_path, company_id)
                structured = check['result'].get('structuredContent')
                jobs = structured.get('result') if isinstance(structured, dict) else None
                if not check['result'].get('isError') and isinstance(jobs, list):
                    ready = True
                    break
            except ValueError:
                pass
            if attempt < 2:
                time.sleep(0.5)
        if not ready:
            try:
                unpublish_workflow(workflow_id)
            except ValueError:
                pass
            raise ValueError('n8n chưa gọi được MCP Liêm Studio; hãy kiểm tra mạng và credential rồi bật lại.')
        with self.connect() as connection:
            connection.execute('''UPDATE n8n_workflow_checks SET active=1,checked_at=CURRENT_TIMESTAMP
                WHERE binding_id=(SELECT id FROM n8n_workflow_bindings WHERE company_id=? AND workflow_id=? AND managed=1)''',
                (company_id,workflow_id))

    def run_n8n_binding(self, owner_id, company_id, binding_id, request_id):
        from ai_neo.n8n.client import trigger_workflow
        try:
            valid_id = str(UUID(request_id, version=4)) == request_id
        except (ValueError, AttributeError):
            valid_id = False
        if not valid_id:
            raise ValueError('Mã yêu cầu chạy chưa hợp lệ.')
        with self.connect() as connection:
            connection.execute('BEGIN IMMEDIATE')
            self._owned(connection, owner_id, company_id)
            binding = connection.execute('''SELECT b.*,n.active AS workflow_active FROM n8n_workflow_bindings b
                JOIN n8n_workflow_checks n ON n.binding_id=b.id
                JOIN n8n_company_tokens t ON t.company_id=b.company_id AND t.owner_id=?
                JOIN agents a ON a.id=b.agent_id AND a.status='active'
                WHERE b.id=? AND b.company_id=? AND b.managed=1''', (owner_id,binding_id,company_id)).fetchone()
            if binding is None:
                raise NotFound
            if not binding['workflow_active']:
                raise ValueError('Workflow chưa được admin bật.')
            if connection.execute('SELECT 1 FROM n8n_workflow_runs WHERE id=?', (request_id,)).fetchone():
                return request_id
            connection.execute("""INSERT INTO n8n_workflow_runs
                (id,binding_id,company_id,workflow_id,owner_id,status) VALUES(?,?,?,?,?,'pending')""",
                (request_id,binding_id,company_id,binding['workflow_id'],owner_id))
            path = binding['webhook_path']
        try:
            result = trigger_workflow(path, company_id)
        except ValueError as error:
            count, digest = 0, ''
            status, error_text = 'uncertain', str(error)
        else:
            payload = result['result']
            structured = payload.get('structuredContent')
            jobs = structured.get('result') if isinstance(structured, dict) else None
            digest = hashlib.sha256(json.dumps(result,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
            if payload.get('isError'):
                status, count, error_text = 'failed', 0, 'MCP trả lỗi khi đọc công việc; admin cần kiểm tra lần chạy.'
            elif not isinstance(jobs, list):
                status, count, error_text = 'failed', 0, 'n8n chưa trả danh sách công việc hợp lệ.'
            else:
                status, count, error_text = 'success', len(jobs), ''
        with self.connect() as connection:
            connection.execute('''UPDATE n8n_workflow_runs SET status=?,job_count=?,result_sha256=?,
                error_text=?,finished_at=CURRENT_TIMESTAMP WHERE id=? AND status='pending' AND owner_id=?''',
                (status,count,digest,error_text,request_id,owner_id))
        return request_id

    def verify_n8n_binding(self, owner_id, company_id, binding_id, revision):
        from ai_neo.n8n.client import fetch_workflow
        with self.connect() as connection:
            self._owned(connection, owner_id, company_id)
            binding = connection.execute('SELECT * FROM n8n_workflow_bindings WHERE id=? AND company_id=?',
                                         (binding_id,company_id)).fetchone()
            if not binding:
                raise NotFound
            if binding['revision'] != revision:
                raise ValueError('Liên kết đã đổi; tải lại trang.')
            workflow_id = binding['workflow_id']
        workflow = fetch_workflow(workflow_id)
        with self.connect() as connection:
            connection.execute('BEGIN IMMEDIATE')
            self._owned(connection, owner_id, company_id)
            binding = connection.execute('SELECT * FROM n8n_workflow_bindings WHERE id=? AND company_id=?',
                                         (binding_id,company_id)).fetchone()
            if not binding or binding['revision'] != revision or binding['workflow_id'] != workflow_id:
                raise ValueError('Liên kết đã đổi trong lúc kiểm tra; tải lại trang.')
            connection.execute('''INSERT INTO n8n_workflow_checks(binding_id,workflow_name,active)
                VALUES(?,?,?) ON CONFLICT(binding_id) DO UPDATE SET workflow_name=excluded.workflow_name,
                active=excluded.active,checked_at=CURRENT_TIMESTAMP''',
                (binding_id,workflow['name'],int(workflow['active'])))

    def save_n8n_binding(self, owner_id, company_id, workflow_id, title, agent_id):
        workflow_id, title = workflow_id.strip(), title.strip()
        if not re.fullmatch(r'[A-Za-z0-9_-]{1,100}', workflow_id) or not 1 <= len(title) <= 180:
            raise ValueError('Mã workflow hoặc tên chưa hợp lệ.')
        with self.connect() as connection:
            connection.execute('BEGIN IMMEDIATE')
            self._owned(connection, owner_id, company_id)
            if not connection.execute("SELECT 1 FROM agents WHERE id=? AND company_id=? AND status='active'", (agent_id, company_id)).fetchone():
                raise ValueError('Chọn nhân sự đang hoạt động trong công ty.')
            if connection.execute('SELECT 1 FROM n8n_workflow_bindings WHERE workflow_id=?', (workflow_id,)).fetchone():
                raise ValueError('Mã workflow đã được gán; hãy chọn mã khác.')
            binding_id = str(uuid4())
            connection.execute('''INSERT INTO n8n_workflow_bindings(id,company_id,workflow_id,title,agent_id)
                VALUES (?,?,?,?,?)''', (binding_id, company_id, workflow_id, title, agent_id))
            return binding_id

    def remove_n8n_binding(self, owner_id, company_id, binding_id, revision):
        with self.connect() as connection:
            connection.execute('BEGIN IMMEDIATE')
            self._owned(connection, owner_id, company_id)
            row = connection.execute('SELECT revision,managed FROM n8n_workflow_bindings WHERE id=? AND company_id=?',
                                     (binding_id,company_id)).fetchone()
            if not row:
                raise NotFound
            if row['revision'] != revision:
                raise ValueError('Liên kết đã đổi; tải lại trang.')
            if row['managed']:
                raise ValueError('Bản sao do admin cấp cần thu hồi qua quản trị n8n.')
            connection.execute('DELETE FROM n8n_workflow_bindings WHERE id=? AND company_id=?', (binding_id,company_id))
