"""Company-scoped ISO identity, revisions, and role slots.

Python owns all SQLite writes. The separate ISO service can later use a
scoped HTTP API without sharing the database file.
"""

import hashlib
import json

from uuid import uuid4
from ai_neo.errors import NotFound

ISO_KEY = "iso"
ISO_ROLE_KEY = "iso.workflow_manager"
ISO_AGENT_KEY = "liem_iso"

SCHEMA = """
CREATE UNIQUE INDEX IF NOT EXISTS departments_system_key
    ON departments(company_id, system_key) WHERE system_key <> '';
CREATE UNIQUE INDEX IF NOT EXISTS roles_system_key
    ON roles(company_id, system_key) WHERE system_key <> '';
CREATE UNIQUE INDEX IF NOT EXISTS agents_system_key
    ON agents(company_id, system_key) WHERE system_key <> '';

CREATE TABLE IF NOT EXISTS company_workflows (
    company_id TEXT PRIMARY KEY REFERENCES companies(id) ON DELETE CASCADE,
    workflow_id TEXT NOT NULL UNIQUE,
    execution_owner TEXT NOT NULL DEFAULT 'legacy'
        CHECK (execution_owner IN ('legacy', 'n8n')),
    active_revision_id TEXT,
    admission_state TEXT NOT NULL DEFAULT 'open'
        CHECK (admission_state IN ('open', 'draining', 'paused')),
    row_version INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS workflow_revisions (
    id TEXT PRIMARY KEY,
    company_id TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    workflow_id TEXT NOT NULL,
    revision_no INTEGER NOT NULL,
    base_revision_id TEXT,
    spec_json TEXT NOT NULL,
    spec_hash TEXT NOT NULL,
    prompt_snapshot TEXT NOT NULL DEFAULT '',
    state TEXT NOT NULL CHECK (state IN ('draft', 'approved')),
    created_by TEXT NOT NULL REFERENCES users(id),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (company_id, revision_no),
    UNIQUE (company_id, id),
    FOREIGN KEY (company_id, base_revision_id)
        REFERENCES workflow_revisions(company_id, id)
);
CREATE INDEX IF NOT EXISTS workflow_revisions_company
    ON workflow_revisions(company_id, revision_no DESC);
CREATE TABLE IF NOT EXISTS workflow_change_requests (
    id TEXT PRIMARY KEY,
    company_id TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    base_revision_id TEXT,
    draft_revision_id TEXT NOT NULL,
    actor_id TEXT NOT NULL REFERENCES users(id),
    state TEXT NOT NULL DEFAULT 'draft'
        CHECK (state IN ('draft', 'admin_review', 'approved', 'cancelled')),
    decision_reason TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (company_id, base_revision_id)
        REFERENCES workflow_revisions(company_id, id),
    FOREIGN KEY (company_id, draft_revision_id)
        REFERENCES workflow_revisions(company_id, id)
);
CREATE UNIQUE INDEX IF NOT EXISTS workflow_one_open_change
    ON workflow_change_requests(company_id)
    WHERE state IN ('draft', 'admin_review');
CREATE TABLE IF NOT EXISTS workflow_role_slots (
    id TEXT PRIMARY KEY,
    company_id TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    department_id TEXT NOT NULL,
    role_id TEXT NOT NULL REFERENCES roles(id),
    stable_role_key TEXT NOT NULL,
    fallback_slot_id TEXT,
    UNIQUE (company_id, stable_role_key),
    UNIQUE (company_id, role_id),
    UNIQUE (company_id, id),
    FOREIGN KEY (company_id, department_id)
        REFERENCES departments(company_id, id),
    FOREIGN KEY (company_id, fallback_slot_id)
        REFERENCES workflow_role_slots(company_id, id)
);
CREATE TABLE IF NOT EXISTS workflow_role_assignments (
    id TEXT PRIMARY KEY,
    company_id TEXT NOT NULL,
    role_slot_id TEXT NOT NULL,
    agent_id TEXT NOT NULL,
    effective_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    ended_at TEXT,
    FOREIGN KEY (company_id, role_slot_id)
        REFERENCES workflow_role_slots(company_id, id),
    FOREIGN KEY (company_id, agent_id)
        REFERENCES agents(company_id, id)
);
CREATE UNIQUE INDEX IF NOT EXISTS workflow_current_assignment
    ON workflow_role_assignments(role_slot_id) WHERE ended_at IS NULL;
"""


class IsoStoreMixin:
    def iso_agent_id(self, owner_id, company_id):
        with self.connect() as connection:
            self._owned(connection, owner_id, company_id)
            row = connection.execute(
                "SELECT id FROM agents WHERE company_id=? AND system_key=? AND status='active'",
                (company_id, ISO_AGENT_KEY),
            ).fetchone()
            if row is None:
                raise NotFound
            return row['id']

    @staticmethod
    def init_iso(connection, add_column):
        for table in ("departments", "roles", "agents"):
            add_column(table, "system_key", "TEXT NOT NULL DEFAULT ''")
        connection.executescript(SCHEMA)

    @staticmethod
    def ensure_iso_company(connection, company_id):
        """Idempotent provisioning; never claim a user-created ISO room."""
        department = connection.execute(
            "SELECT id FROM departments WHERE company_id=? AND system_key=?",
            (company_id, ISO_KEY),
        ).fetchone()
        if department is None:
            name = "Phòng ISO"
            if connection.execute(
                "SELECT 1 FROM departments WHERE company_id=? AND name=?", (company_id, name)
            ).fetchone():
                name = "Phòng ISO (hệ thống)"
            suffix = 2
            while connection.execute(
                "SELECT 1 FROM departments WHERE company_id=? AND name=?", (company_id, name)
            ).fetchone():
                name = f"Phòng ISO (hệ thống {suffix})"
                suffix += 1
            department_id = str(uuid4())
            connection.execute(
                """INSERT INTO departments(id,company_id,name,responsibilities,position,system_key)
                   VALUES (?,?,?,?,9999,?)""",
                (department_id, company_id, name,
                 "Thiết kế, kiểm soát và bảo trì quy trình công ty.", ISO_KEY),
            )
        else:
            department_id = department["id"]
            connection.execute("UPDATE departments SET position=9999 WHERE id=? AND position<>9999", (department_id,))
        role = connection.execute(
            "SELECT id FROM roles WHERE company_id=? AND system_key=?",
            (company_id, ISO_ROLE_KEY),
        ).fetchone()
        if role is None:
            role_id = str(uuid4())
            connection.execute(
                """INSERT INTO roles(id,company_id,department_id,title,responsibilities,position,system_key)
                   VALUES (?,?,?,?,?,0,?)""",
                (role_id, company_id, department_id, "Quản lý quy trình ISO",
                 "Tiếp nhận thay đổi, lập bản nháp và trình chủ công ty duyệt.", ISO_ROLE_KEY),
            )
        else:
            role_id = role["id"]
        agent = connection.execute(
            "SELECT id FROM agents WHERE company_id=? AND system_key=?",
            (company_id, ISO_AGENT_KEY),
        ).fetchone()
        if agent is None:
            agent_id = str(uuid4())
            connection.execute(
                """INSERT INTO agents(id,company_id,role_id,name,appearance,prompt,system_key)
                   VALUES (?,?,?,?,0,?,?)""",
                (agent_id, company_id, role_id, "Liêm ISO", "", ISO_AGENT_KEY),
            )
        else:
            agent_id = agent["id"]
        connection.execute(
            """INSERT OR IGNORE INTO company_workflows(company_id,workflow_id)
               VALUES (?,?)""", (company_id, str(uuid4())),
        )
        connection.execute(
            """INSERT OR IGNORE INTO workflow_role_slots
               (id,company_id,department_id,role_id,stable_role_key)
               VALUES (?,?,?,?,?)""",
            (str(uuid4()), company_id, department_id, role_id, ISO_ROLE_KEY),
        )
        from ai_neo.guardrails.store import GovernanceMixin
        from ai_neo.guardrails.deputy import ensure_deputy_company
        GovernanceMixin.ensure_it_company(connection, company_id)
        ensure_deputy_company(connection, company_id)
        from ai_neo.office_economy.system_wages import ensure_system_wage_clocks
        ensure_system_wage_clocks(connection, company_id)
        IsoStoreMixin.sync_iso_role_slots(connection, company_id)
        for system_key in (ISO_ROLE_KEY, 'it.guardrail_manager', 'deputy.skill_director'):
            row = connection.execute('''SELECT r.id AS role_id,r.department_id,a.id AS agent_id
                FROM roles r JOIN agents a ON a.role_id=r.id AND a.company_id=r.company_id
                WHERE r.company_id=? AND r.system_key=? AND a.status='active' LIMIT 1''',
                (company_id, system_key)).fetchone()
            if not row:
                continue
            connection.execute('''INSERT OR IGNORE INTO workflow_role_slots
                (id,company_id,department_id,role_id,stable_role_key) VALUES (?,?,?,?,?)''',
                (str(uuid4()),company_id,row['department_id'],row['role_id'],system_key))
            slot = connection.execute('SELECT id FROM workflow_role_slots WHERE company_id=? AND stable_role_key=?',
                                      (company_id,system_key)).fetchone()
            connection.execute('''INSERT INTO workflow_role_assignments
                (id,company_id,role_slot_id,agent_id)
                SELECT ?,?,?,? WHERE NOT EXISTS (
                    SELECT 1 FROM workflow_role_assignments WHERE role_slot_id=? AND ended_at IS NULL)''',
                (str(uuid4()),company_id,slot['id'],row['agent_id'],slot['id']))
        return agent_id

    @staticmethod
    def sync_iso_role_slots(connection, company_id):
        """Keep stable role IDs and current assignments outside n8n graphs."""
        roles = connection.execute(
            "SELECT id,department_id FROM roles WHERE company_id=? AND system_key='' AND archived=0",
            (company_id,),
        ).fetchall()
        for role in roles:
            stable_key = "role:" + role["id"]
            connection.execute(
                """INSERT OR IGNORE INTO workflow_role_slots
                   (id,company_id,department_id,role_id,stable_role_key)
                   VALUES (?,?,?,?,?)""",
                (str(uuid4()), company_id, role["department_id"], role["id"], stable_key),
            )
            slot = connection.execute(
                "SELECT id FROM workflow_role_slots WHERE company_id=? AND role_id=?",
                (company_id, role["id"]),
            ).fetchone()
            connection.execute(
                "UPDATE workflow_role_slots SET department_id=? WHERE id=? AND department_id<>?",
                (role["department_id"], slot["id"], role["department_id"]),
            )
            current = connection.execute(
                """SELECT x.id,x.agent_id,a.status,a.role_id FROM workflow_role_assignments x
                   JOIN agents a ON a.id=x.agent_id
                   WHERE x.role_slot_id=? AND x.ended_at IS NULL""", (slot["id"],)
            ).fetchone()
            if current and current["status"] == "active" and current["role_id"] == role["id"]:
                continue
            if current:
                connection.execute(
                    "UPDATE workflow_role_assignments SET ended_at=CURRENT_TIMESTAMP WHERE id=?",
                    (current["id"],),
                )
            candidates = connection.execute(
                """SELECT id FROM agents WHERE company_id=? AND role_id=?
                   AND status='active' AND system_key='' ORDER BY rowid LIMIT 2""",
                (company_id, role["id"]),
            ).fetchall()
            if len(candidates) == 1:
                connection.execute(
                    """INSERT INTO workflow_role_assignments(id,company_id,role_slot_id,agent_id)
                       VALUES (?,?,?,?)""",
                    (str(uuid4()), company_id, slot["id"], candidates[0]["id"]),
                )
                if connection.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='iso_waiting'").fetchone():
                    from .runtime import emit_assignment_change
                    emit_assignment_change(connection, company_id, slot['id'])

    def iso_workflow_context(self, owner_id, company_id):
        with self.connect() as connection:
            self._owned(connection, owner_id, company_id)
            workflow = connection.execute(
                """SELECT w.*, EXISTS(SELECT 1 FROM iso_pilots p WHERE p.company_id=w.company_id) AS pilot_enabled
                   FROM company_workflows w WHERE w.company_id=?""", (company_id,)
            ).fetchone()
            revisions = connection.execute(
                """SELECT r.*,c.state AS change_state FROM workflow_revisions r LEFT JOIN workflow_change_requests c
                    ON c.draft_revision_id=r.id WHERE r.company_id=? ORDER BY revision_no DESC""",
                (company_id,),
            ).fetchall()
            slots = connection.execute(
                """SELECT s.*, d.name AS department_name, r.title AS role_title,
                          a.id AS assignee_id, a.name AS assignee_name
                   FROM workflow_role_slots s
                   JOIN departments d ON d.id=s.department_id
                   JOIN roles r ON r.id=s.role_id
                   LEFT JOIN workflow_role_assignments x
                     ON x.role_slot_id=s.id AND x.ended_at IS NULL
                   LEFT JOIN agents a ON a.id=x.agent_id
                   WHERE s.company_id=? ORDER BY d.position,r.position""",
                (company_id,),
            ).fetchall()
            return workflow, revisions, slots

    def iso_create_draft(self, owner_id, company_id, spec, prompt_snapshot):
        if not isinstance(spec, dict) or not isinstance(spec.get("steps"), list):
            raise ValueError("Đặc tả quy trình cần danh sách bước.")
        if len(spec["steps"]) > 100 or len(prompt_snapshot) > 12000:
            raise ValueError("Đặc tả hoặc tóm tắt quy trình vượt giới hạn.")
        encoded = json.dumps(spec, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        if len(encoded.encode("utf-8")) > 256000:
            raise ValueError("Đặc tả quy trình vượt giới hạn 256 KB.")
        with self.connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            self._owned(connection, owner_id, company_id)
            workflow = connection.execute(
                "SELECT workflow_id,active_revision_id FROM company_workflows WHERE company_id=?",
                (company_id,),
            ).fetchone()
            if workflow is None:
                raise NotFound
            if connection.execute(
                """SELECT 1 FROM workflow_change_requests WHERE company_id=?
                   AND state IN ('draft','admin_review')""", (company_id,),
            ).fetchone():
                raise ValueError("Công ty đã có một đề xuất quy trình đang xử lý.")
            revision_no = connection.execute(
                "SELECT COALESCE(MAX(revision_no),0)+1 FROM workflow_revisions WHERE company_id=?",
                (company_id,),
            ).fetchone()[0]
            revision_id, request_id = str(uuid4()), str(uuid4())
            connection.execute(
                """INSERT INTO workflow_revisions
                   (id,company_id,workflow_id,revision_no,base_revision_id,spec_json,spec_hash,
                    prompt_snapshot,state,created_by)
                   VALUES (?,?,?,?,?,?,?,?,?,?)""",
                (revision_id, company_id, workflow["workflow_id"], revision_no,
                 workflow["active_revision_id"], encoded,
                 hashlib.sha256(encoded.encode("utf-8")).hexdigest(),
                 prompt_snapshot, "draft", owner_id),
            )
            connection.execute(
                """INSERT INTO workflow_change_requests
                   (id,company_id,base_revision_id,draft_revision_id,actor_id)
                   VALUES (?,?,?,?,?)""",
                (request_id, company_id, workflow["active_revision_id"], revision_id, owner_id),
            )
            return request_id
