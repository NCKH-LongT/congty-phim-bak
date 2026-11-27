CREATE TABLE IF NOT EXISTS iso_pilots (
 company_id TEXT PRIMARY KEY REFERENCES companies(id) ON DELETE CASCADE,
 enabled_by TEXT NOT NULL REFERENCES users(id), enabled_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS iso_releases (
 revision_id TEXT PRIMARY KEY REFERENCES workflow_revisions(id) ON DELETE CASCADE,
 company_id TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
 base_epoch INTEGER NOT NULL, phase TEXT NOT NULL,
 approved_hash TEXT, approved_by TEXT REFERENCES users(id), compiler TEXT NOT NULL,
 credential_id TEXT, remote_id TEXT UNIQUE, compiled_hash TEXT, remote_version TEXT,
 started INTEGER, error TEXT NOT NULL DEFAULT '', smoke_id TEXT,
 request_key TEXT, UNIQUE(company_id,request_key)
);
CREATE UNIQUE INDEX IF NOT EXISTS iso_one_deploy ON iso_releases(company_id)
 WHERE phase IN ('queued','deploying','uncertain','reconciling');
CREATE TABLE IF NOT EXISTS iso_callback_credentials (
 revision_id TEXT PRIMARY KEY REFERENCES iso_releases(revision_id) ON DELETE CASCADE, remote_id TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS iso_editor_imports (
 revision_id TEXT PRIMARY KEY REFERENCES iso_releases(revision_id) ON DELETE CASCADE,
 observed_hash TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS iso_audit (
 id INTEGER PRIMARY KEY, company_id TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
 revision_id TEXT, actor TEXT NOT NULL, action TEXT NOT NULL, detail TEXT NOT NULL,
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS iso_plan_runs (
 plan_id TEXT PRIMARY KEY REFERENCES studio_plans(id) ON DELETE CASCADE,
 revision_id TEXT NOT NULL REFERENCES iso_releases(revision_id)
);
CREATE TABLE IF NOT EXISTS iso_events (
 id TEXT PRIMARY KEY, revision_id TEXT NOT NULL REFERENCES iso_releases(revision_id) ON DELETE CASCADE,
 plan_id TEXT REFERENCES iso_plan_runs(plan_id) ON DELETE CASCADE, kind TEXT NOT NULL,
 step_key TEXT, attempt INTEGER, payload_ref TEXT, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 state TEXT NOT NULL DEFAULT 'pending', available INTEGER NOT NULL DEFAULT 0, tries INTEGER NOT NULL DEFAULT 0,
 execution_id TEXT, receipt TEXT, error TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS iso_events_due ON iso_events(state,available);
CREATE TABLE IF NOT EXISTS iso_commands (
 plan_id TEXT NOT NULL REFERENCES iso_plan_runs(plan_id) ON DELETE CASCADE,
 step_key TEXT NOT NULL, attempt INTEGER NOT NULL, agent_id TEXT NOT NULL REFERENCES agents(id),
 job_id TEXT NOT NULL REFERENCES workflow_jobs(id) ON DELETE CASCADE,
 PRIMARY KEY(plan_id,step_key,attempt)
);
CREATE TABLE IF NOT EXISTS iso_waiting (
 plan_id TEXT NOT NULL REFERENCES iso_plan_runs(plan_id) ON DELETE CASCADE,
 step_key TEXT NOT NULL, role_slot_id TEXT NOT NULL REFERENCES workflow_role_slots(id),
 PRIMARY KEY(plan_id,step_key)
);
CREATE TABLE IF NOT EXISTS iso_reworks (
 plan_id TEXT NOT NULL, step_key TEXT NOT NULL, attempt INTEGER NOT NULL,
 PRIMARY KEY(plan_id,step_key,attempt),
 FOREIGN KEY(plan_id,step_key,attempt) REFERENCES iso_commands(plan_id,step_key,attempt) ON DELETE CASCADE
);
CREATE TRIGGER IF NOT EXISTS iso_job_transition AFTER UPDATE OF status,input_revision ON workflow_jobs
WHEN (OLD.status<>NEW.status OR OLD.input_revision<>NEW.input_revision)
 AND NEW.status IN ('blocked','done','error','rejected','cancelled','review','queued')
 AND EXISTS (SELECT 1 FROM iso_plan_runs WHERE plan_id=NEW.plan_id)
BEGIN
 INSERT INTO iso_events(id,revision_id,plan_id,kind,step_key,attempt,payload_ref)
 SELECT lower(hex(randomblob(16))),revision_id,NEW.plan_id,'step.'||NEW.status,NEW.node_key,NEW.input_revision,NEW.id
 FROM iso_plan_runs WHERE plan_id=NEW.plan_id;
 UPDATE workflow_jobs SET status='blocked',agent_id=NULL WHERE id=NEW.id AND NEW.status='queued'
 AND NOT EXISTS (SELECT 1 FROM iso_commands WHERE plan_id=NEW.plan_id AND step_key=NEW.node_key AND attempt=NEW.input_revision);
END;
