"""SQLite lifecycle, schema upgrades and legacy data repairs."""

from contextlib import contextmanager
import os
from pathlib import Path
import sqlite3
from ai_neo.bumper_cars import SCHEMA as BUMPER_SCHEMA
from ai_neo.direct_film.billing import SCHEMA as DIRECT_FILM_BILLING_SCHEMA
from ai_neo.migrations import extend_statuses
from ai_neo.store.common import SCHEMA, next_real_name


class DatabaseMixin:
    def __init__(self, path):
        os.umask(0o077)
        self.path = Path(path).resolve()
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        with self.connect() as connection:
            connection.execute("PRAGMA journal_mode = WAL")
            connection.executescript(SCHEMA.read_text(encoding="utf-8"))
            # New databases record their origin immediately. For preexisting
            # databases, the earliest surviving company timestamp is the best
            # stable historical anchor available after a file copy/migration.
            connection.execute('''INSERT OR IGNORE INTO database_meta(key,value)
                SELECT 'created_at',COALESCE(MIN(created_at),CURRENT_TIMESTAMP) FROM companies''')
            def add_column(table, name, definition):
                columns = {row["name"] for row in connection.execute(f"PRAGMA table_info({table})")}
                if name not in columns:
                    connection.execute(f"ALTER TABLE {table} ADD COLUMN {name} {definition}")
            add_column("users", "role", "TEXT NOT NULL DEFAULT 'user'")
            add_column("users", "is_active", "INTEGER NOT NULL DEFAULT 1")
            add_column("sessions", "n8n_editor_verified_until", "INTEGER NOT NULL DEFAULT 0")
            add_column("companies", "organization_variant", "TEXT NOT NULL DEFAULT 'eight_room'")
            for table in ("departments", "agents"):
                columns = {row["name"] for row in connection.execute(f"PRAGMA table_info({table})")}
                if "model_id" not in columns:
                    connection.execute(f"ALTER TABLE {table} ADD COLUMN model_id TEXT")
            add_column("agents", "prompt", "TEXT NOT NULL DEFAULT ''")
            add_column("agents", "status", "TEXT NOT NULL DEFAULT 'active'")
            add_column("agents", "character_asset_id", "TEXT")
            add_column("character_assets", "animation_names", "TEXT NOT NULL DEFAULT '[]'")
            add_column("character_assets", "animation_map", "TEXT NOT NULL DEFAULT '{}'")
            add_column("agent_finances", "needs_updated_at", "INTEGER NOT NULL DEFAULT 0")
            for name, definition in (("npc_personality", "TEXT NOT NULL DEFAULT ''"),
                                     ("npc_activity", "TEXT NOT NULL DEFAULT ''"),
                                     ("npc_speech", "TEXT NOT NULL DEFAULT ''"),
                                     ("npc_plan", "TEXT NOT NULL DEFAULT ''"),
                                     ("npc_wish", "TEXT NOT NULL DEFAULT ''"),
                                     ("npc_updated_at", "INTEGER NOT NULL DEFAULT 0"),
                                     ("npc_place", "INTEGER"),
                                     ("npc_next_at", "INTEGER NOT NULL DEFAULT 0")):
                add_column("agents", name, definition)
            add_column("model_connections", "pricing_confirmed", "INTEGER NOT NULL DEFAULT 0")
            add_column("model_connections", "pricing_source", "TEXT NOT NULL DEFAULT ''")
            add_column("model_connections", "pricing_checked_at", "TEXT NOT NULL DEFAULT ''")
            add_column("workflow_jobs", "budget_block_reason", "TEXT NOT NULL DEFAULT ''")
            add_column("model_connections", "api_key", "TEXT NOT NULL DEFAULT ''")
            add_column("model_connections", "input_cost_per_million", "REAL NOT NULL DEFAULT 0")
            add_column("model_connections", "output_cost_per_million", "REAL NOT NULL DEFAULT 0")
            add_column("workflow_runs", "external_status", "TEXT NOT NULL DEFAULT ''")
            add_column("workflow_jobs", "review_enabled", "INTEGER NOT NULL DEFAULT 1")
            add_column("discord_settings", "configured_at", "TEXT NOT NULL DEFAULT ''")
            connection.execute("UPDATE discord_settings SET configured_at = CURRENT_TIMESTAMP WHERE configured_at = ''")
            add_column("insight_reports", "discord_notified", "INTEGER NOT NULL DEFAULT 0")
            add_column("mcp_approvals", "discord_notified", "INTEGER NOT NULL DEFAULT 0")
            add_column("video_takes", "image_manifest", "TEXT NOT NULL DEFAULT ''")
            add_column("episodes", "budget_limit_usd", "REAL NOT NULL DEFAULT 0")
            add_column("episodes", "budget_approved", "INTEGER NOT NULL DEFAULT 0")
            add_column("shots", "discord_notified", "INTEGER NOT NULL DEFAULT 0")
            add_column("model_usage", "shot_id", "TEXT")
            for name, definition in (("model_name", "TEXT NOT NULL DEFAULT ''"),
                                     ("provider", "TEXT NOT NULL DEFAULT ''"),
                                     ("base_url", "TEXT NOT NULL DEFAULT ''"),
                                     ("usage_reported", "INTEGER NOT NULL DEFAULT 1"),
                                     ("job_id", "TEXT")):
                add_column("model_usage", name, definition)
            self.init_usage(add_column)
            add_column("workflow_jobs", "review_override", "TEXT NOT NULL DEFAULT 'inherit'")
            add_column("workflow_jobs", "review_snapshot", "TEXT NOT NULL DEFAULT ''")
            new_review_audit = "review_decision" not in {row["name"] for row in connection.execute("PRAGMA table_info(workflow_runs)")}
            add_column("workflow_runs", "review_decision", "TEXT NOT NULL DEFAULT 'pending'")
            add_column("workflow_runs", "review_mode", "TEXT NOT NULL DEFAULT 'manual'")
            add_column("workflow_runs", "feedback", "TEXT NOT NULL DEFAULT ''")
            add_column("tasks", "brief", "TEXT NOT NULL DEFAULT ''")
            add_column("office_mail", "parent_id", "TEXT REFERENCES office_mail(id) ON DELETE CASCADE")
            add_column("office_mail", "recipient_agent_id", "TEXT REFERENCES agents(id) ON DELETE SET NULL")
            add_column("office_mail", "task_id", "TEXT REFERENCES tasks(id) ON DELETE SET NULL")
            add_column("office_mail", "job_id", "TEXT REFERENCES workflow_jobs(id) ON DELETE SET NULL")
            add_column("office_mail", "run_id", "TEXT REFERENCES workflow_runs(id) ON DELETE SET NULL")
            add_column("office_mail", "report_json", "TEXT NOT NULL DEFAULT ''")
            add_column("office_mail", "options_json", "TEXT NOT NULL DEFAULT '[]'")
            connection.execute("CREATE INDEX IF NOT EXISTS office_mail_thread ON office_mail(parent_id,created_at)")
            if new_review_audit:
                connection.execute("UPDATE workflow_runs SET review_decision='legacy',review_mode='legacy'")
                connection.execute("UPDATE workflow_runs SET review_decision='approved',review_mode='manual' WHERE id IN (SELECT run_id FROM office_mail WHERE kind='work' AND run_id IS NOT NULL)")
                connection.execute("""UPDATE workflow_runs SET review_decision='pending',review_mode='manual'
                    WHERE id IN (SELECT (SELECT id FROM workflow_runs r WHERE r.job_id=j.id AND r.step_id=j.step_id ORDER BY r.rowid DESC LIMIT 1)
                                 FROM workflow_jobs j WHERE j.status='review')""")
            self.init_studio(connection, add_column)
            self.init_iso(connection, add_column)
            self.init_governance(connection)
            from ai_neo.iso.company_builder import SCHEMA as COMPANY_BUILDER_SCHEMA
            connection.executescript(COMPANY_BUILDER_SCHEMA)
            from ai_neo.iso.custom_runner import SCHEMA as CUSTOM_RUNNER_SCHEMA
            connection.executescript(CUSTOM_RUNNER_SCHEMA)
            from ai_neo.iso.system_workflow import SCHEMA as SYSTEM_WORKFLOW_SCHEMA
            connection.executescript(SYSTEM_WORKFLOW_SCHEMA)
            connection.execute("""CREATE TABLE IF NOT EXISTS workflow_vaults (
                company_id TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
                revision_id TEXT PRIMARY KEY, relative_path TEXT NOT NULL UNIQUE,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)""")
            for company in connection.execute('SELECT id FROM companies').fetchall():
                self.ensure_iso_company(connection, company['id'])
            self.init_film_sync(connection, add_column)
            self.init_film_model_profiles(connection)
            from ai_neo.film_mcp.config import legacy_film_enabled
            if not legacy_film_enabled():
                # Preserve every receipt and result. Disable outbound work for
                # historical plans before the worker starts after deployment.
                connection.execute("""UPDATE studio_plans SET frozen_at=CURRENT_TIMESTAMP,
                    film_sync_enabled=0 WHERE frozen_at='' AND cancelled_at=''""")
            self.init_billing(connection)
            connection.executescript(DIRECT_FILM_BILLING_SCHEMA)
            add_column('direct_film_charges','charged_credits','INTEGER')
            add_column('direct_film_charges','actual_usd','REAL')
            add_column('direct_film_charges','credit_rate','INTEGER')
            extend_statuses(connection, 'workflow_jobs', ('rejected', 'blocked', 'blocked_budget', 'waiting_tool', 'archived', 'waiting_input', 'cancelled'))
            extend_statuses(connection, 'tasks', ('rejected', 'cancelled'))
            extend_statuses(connection, 'task_outputs', ('rejected', 'cancelled', 'waiting_model', 'waiting_internal', 'waiting_input', 'planned'))
            connection.execute("""UPDATE task_outputs SET status='waiting_model'
                WHERE status='error' AND error_text='Phòng ban cần model văn bản để làm việc này'""")
            self.init_memory(connection, add_column)
            from ai_neo.office_economy.internal import SCHEMA as INTERNAL_QUESTIONS_SCHEMA
            connection.executescript(INTERNAL_QUESTIONS_SCHEMA)
            self.init_social_world(connection, add_column)
            connection.executescript(BUMPER_SCHEMA)
            self.init_department_skills(connection)
            self.init_n8n(connection)
            connection.executescript((Path(__file__).resolve().parents[1] / "iso/schema.sql").read_text(encoding="utf-8"))
            self.init_owner_coins(connection)
            from ai_neo.model_registry.schema import initialize
            initialize(connection,add_column)
            connection.execute("""UPDATE task_outputs SET status='queued',error_text=''
                WHERE status='waiting_model' AND task_id IN (
                    SELECT t.id FROM tasks t JOIN agents a ON a.id=t.agent_id
                    JOIN roles r ON r.id=a.role_id JOIN departments d ON d.id=r.department_id
                    JOIN model_connections m ON m.id=d.model_id AND m.company_id=t.company_id
                    WHERE t.status='doing' AND m.enabled=1 AND m.modality='text')""")
            self.init_resource_limits(connection, add_column)
            self.init_observability(connection)
            self.init_film_refresh(add_column)
            self.init_live(connection)
        self.path.chmod(0o600)
        self.bootstrap_admin()
        self.bootstrap_admin_discord_webhook()
        with self.connect() as connection:
            connection.execute('BEGIN IMMEDIATE')
            for company in connection.execute("SELECT id FROM companies WHERE studio_profile<>''").fetchall():
                self.ensure_studio_manager(connection, company['id'])
        with self.connect() as connection:
            studio_ids = [row["id"] for row in connection.execute(
                "SELECT id FROM companies WHERE template = 'film_studio_v1' AND studio_profile=''")]
        for company_id in studio_ids:
            self.ensure_management_agents(company_id)
        self._migrate_generated_names()
        self._consolidate_department_models()
        self.repair_office_task_mail()
        self.repair_completed_work_mail()
        self.repair_studio_questions()
        self.repair_workflow_office()
        from ai_neo.model_registry.rollouts import apply_requested_rollouts
        apply_requested_rollouts(self)
        with self.connect() as connection:
            connection.execute('BEGIN IMMEDIATE')
            self._refresh_model_pricing(connection)

    @contextmanager
    def connect(self):
        connection = sqlite3.connect(self.path, timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    def _consolidate_department_models(self):
        """Move legacy agent overrides to empty departments, then use one model per room."""
        with self.connect() as connection:
            for department in connection.execute(
                "SELECT id,company_id FROM departments WHERE model_id IS NULL",
            ).fetchall():
                first = connection.execute(
                    """SELECT a.model_id,COUNT(*) AS staff_count FROM agents a JOIN roles r ON r.id=a.role_id
                       WHERE r.department_id=? AND a.model_id IS NOT NULL AND a.status='active'
                       GROUP BY a.model_id ORDER BY staff_count DESC,MIN(a.rowid) LIMIT 1""", (department["id"],),
                ).fetchone()
                if first:
                    connection.execute("UPDATE departments SET model_id=? WHERE id=?",
                                       (first["model_id"], department["id"]))
            connection.execute("UPDATE agents SET model_id=NULL WHERE model_id IS NOT NULL")

    def _migrate_generated_names(self):
        """Replace only old generated brand/role labels; preserve names entered by users."""
        with self.connect() as connection:
            for company in connection.execute("SELECT id FROM companies").fetchall():
                company_id = company["id"]
                agents = connection.execute(
                    "SELECT id,name FROM agents WHERE company_id=? ORDER BY rowid", (company_id,),
                ).fetchall()
                used = {row["name"] for row in agents
                        if not row["name"].startswith(("Liêm's ", "NEO "))}
                for agent in agents:
                    old_name = agent["name"]
                    if not old_name.startswith(("Liêm's ", "NEO ")):
                        continue
                    name = next_real_name(used)
                    connection.execute("UPDATE agents SET name=? WHERE id=?", (name, agent["id"]))
                    connection.execute(
                        "UPDATE office_dialogues SET speaker_name=? WHERE company_id=? AND speaker_kind='agent' AND speaker_id=?",
                        (name, company_id, agent["id"]),
                    )
                    connection.execute(
                        "UPDATE office_dialogues SET target_name=? WHERE company_id=? AND target_name=?",
                        (name, company_id, old_name),
                    )
