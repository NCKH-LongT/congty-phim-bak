"""Versioned department playbooks and durable, budgeted director requests."""

SCHEMA = '''
CREATE TABLE IF NOT EXISTS department_skills (
    department_id TEXT PRIMARY KEY REFERENCES departments(id) ON DELETE CASCADE,
    company_id TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    version INTEGER NOT NULL DEFAULT 1,
    content TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS department_skill_versions (
    department_id TEXT NOT NULL REFERENCES department_skills(department_id) ON DELETE CASCADE,
    version INTEGER NOT NULL,
    content TEXT NOT NULL,
    author TEXT NOT NULL,
    reason TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY(department_id,version)
);
CREATE TABLE IF NOT EXISTS agent_skills (
    agent_id TEXT PRIMARY KEY REFERENCES agents(id) ON DELETE CASCADE,
    company_id TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    department_id TEXT NOT NULL REFERENCES departments(id) ON DELETE CASCADE,
    version INTEGER NOT NULL DEFAULT 1,
    content TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS agent_skill_versions (
    agent_id TEXT NOT NULL REFERENCES agent_skills(agent_id) ON DELETE CASCADE,
    version INTEGER NOT NULL, content TEXT NOT NULL, author TEXT NOT NULL,
    reason TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY(agent_id,version)
);
CREATE TABLE IF NOT EXISTS skill_director_settings (
    company_id TEXT PRIMARY KEY REFERENCES companies(id) ON DELETE CASCADE,
    agent_id TEXT REFERENCES agents(id) ON DELETE SET NULL,
    model_id TEXT REFERENCES model_connections(id) ON DELETE SET NULL,
    auto_improve INTEGER NOT NULL DEFAULT 0,
    auto_apply INTEGER NOT NULL DEFAULT 0,
    daily_budget_usd REAL NOT NULL DEFAULT 0.5
);
CREATE TABLE IF NOT EXISTS skill_improvements (
    id TEXT PRIMARY KEY,
    company_id TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    department_id TEXT NOT NULL REFERENCES department_skills(department_id) ON DELETE CASCADE,
    target_agent_id TEXT NOT NULL DEFAULT '',
    base_version INTEGER NOT NULL,
    instruction TEXT NOT NULL,
    evidence TEXT NOT NULL,
    evidence_hash TEXT NOT NULL DEFAULT '',
    automatic INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'queued',
    agent_id TEXT REFERENCES agents(id) ON DELETE SET NULL,
    model_id TEXT REFERENCES model_connections(id) ON DELETE SET NULL,
    model_name TEXT NOT NULL DEFAULT '',
    proposed_content TEXT NOT NULL DEFAULT '',
    summary TEXT NOT NULL DEFAULT '',
    error_text TEXT NOT NULL DEFAULT '',
    response_text TEXT NOT NULL DEFAULT '',
    provider_id TEXT NOT NULL DEFAULT '',
    reserved_usd REAL NOT NULL DEFAULT 0,
    actual_usd REAL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    started_at TEXT,
    finished_at TEXT
);
CREATE INDEX IF NOT EXISTS skill_requests_queue ON skill_improvements(status,created_at);
CREATE UNIQUE INDEX IF NOT EXISTS skill_requests_pending ON skill_improvements(department_id)
    WHERE status IN ('queued','running','received','draft','conflict');
CREATE UNIQUE INDEX IF NOT EXISTS skill_requests_evidence ON skill_improvements(department_id,evidence_hash)
    WHERE automatic=1;
CREATE TABLE IF NOT EXISTS skill_executions (
    id TEXT PRIMARY KEY,
    company_id TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    department_id TEXT NOT NULL REFERENCES department_skills(department_id) ON DELETE CASCADE,
    version INTEGER NOT NULL,
    work_id TEXT NOT NULL,
    source_work_id TEXT NOT NULL,
    purpose TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(company_id,work_id,purpose)
);
'''
