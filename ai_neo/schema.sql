CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    email TEXT NOT NULL COLLATE NOCASE UNIQUE,
    password_salt BLOB NOT NULL,
    password_digest BLOB NOT NULL,
    role TEXT NOT NULL DEFAULT 'user' CHECK (role IN ('admin','user')),
    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0,1))
);

CREATE TABLE IF NOT EXISTS database_meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sessions (
    token_digest BLOB PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    expires_at INTEGER NOT NULL,
    n8n_editor_verified_until INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS sessions_expiry ON sessions(expires_at);

CREATE TABLE IF NOT EXISTS turnstile_redemptions (
    token_digest BLOB PRIMARY KEY,
    expires_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS turnstile_redemptions_expiry ON turnstile_redemptions(expires_at);

CREATE TABLE IF NOT EXISTS companies (
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    template TEXT NOT NULL CHECK (template IN ('film_studio_v1', 'empty')),
    organization_variant TEXT NOT NULL DEFAULT 'eight_room',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS companies_owner ON companies(owner_id, created_at DESC);

CREATE TABLE IF NOT EXISTS deleted_company_logs (
    id INTEGER PRIMARY KEY,
    company_ref TEXT NOT NULL,
    owner_ref TEXT NOT NULL,
    company_name TEXT NOT NULL,
    event TEXT NOT NULL,
    detail TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS deleted_company_logs_company ON deleted_company_logs(company_ref, id);
CREATE TABLE IF NOT EXISTS deleted_company_pending_holds (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id),
    company_ref TEXT NOT NULL,
    company_name TEXT NOT NULL,
    kind TEXT NOT NULL,
    credits INTEGER NOT NULL,
    details TEXT NOT NULL DEFAULT '{}',
    status TEXT NOT NULL DEFAULT 'pending',
    resolution TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    settled_at TEXT
);

CREATE TABLE IF NOT EXISTS office_layouts (
    company_id TEXT PRIMARY KEY REFERENCES companies(id) ON DELETE CASCADE,
    draft_json TEXT NOT NULL,
    published_json TEXT NOT NULL DEFAULT '',
    revision INTEGER NOT NULL DEFAULT 0,
    published_revision INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS office_layout_history (
    id TEXT PRIMARY KEY,
    company_id TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    revision INTEGER NOT NULL,
    layout_json TEXT NOT NULL,
    published_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS office_layout_history_company ON office_layout_history(company_id, revision DESC);

CREATE TABLE IF NOT EXISTS episodes (
    id TEXT PRIMARY KEY,
    company_id TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    number INTEGER NOT NULL,
    title TEXT NOT NULL,
    brief TEXT NOT NULL,
    budget_limit_usd REAL NOT NULL DEFAULT 0,
    budget_approved INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(company_id, number)
);
CREATE TABLE IF NOT EXISTS shots (
    id TEXT PRIMARY KEY,
    company_id TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    episode_id TEXT NOT NULL REFERENCES episodes(id) ON DELETE CASCADE,
    number INTEGER NOT NULL,
    brief TEXT NOT NULL,
    target_duration REAL NOT NULL,
    aspect_ratio TEXT NOT NULL,
    revision INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'draft' CHECK(status IN ('draft','review','approved')),
    approved_revision INTEGER NOT NULL DEFAULT 0,
    discord_notified INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(episode_id, number)
);
CREATE INDEX IF NOT EXISTS shots_company ON shots(company_id, episode_id, number);
CREATE TABLE IF NOT EXISTS shot_parts (
    shot_id TEXT NOT NULL REFERENCES shots(id) ON DELETE CASCADE,
    kind TEXT NOT NULL CHECK(kind IN ('scene','cast','dialogue','camera','sound','lead')),
    revision INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL CHECK(status IN ('queued','running','waiting_model','blocked_budget','blocked','done','review','error')),
    result_text TEXT NOT NULL DEFAULT '',
    error_text TEXT NOT NULL DEFAULT '',
    agent_id TEXT REFERENCES agents(id) ON DELETE SET NULL,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY(shot_id,kind)
);
CREATE TABLE IF NOT EXISTS shot_part_versions (
    id TEXT PRIMARY KEY,
    shot_id TEXT NOT NULL REFERENCES shots(id) ON DELETE CASCADE,
    kind TEXT NOT NULL,
    revision INTEGER NOT NULL,
    result_text TEXT NOT NULL,
    agent_id TEXT REFERENCES agents(id) ON DELETE SET NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(shot_id,kind,revision)
);
CREATE INDEX IF NOT EXISTS shot_part_versions_shot ON shot_part_versions(shot_id,kind,revision DESC);

CREATE TABLE IF NOT EXISTS asset_versions (
    id TEXT PRIMARY KEY,
    company_id TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    job_id TEXT NOT NULL REFERENCES workflow_jobs(id) ON DELETE CASCADE,
    kind TEXT NOT NULL CHECK(kind IN ('character','background','prop')),
    version INTEGER NOT NULL,
    file_name TEXT NOT NULL DEFAULT '',
    source_url TEXT NOT NULL DEFAULT '',
    sha256 TEXT NOT NULL DEFAULT '',
    prompt TEXT NOT NULL,
    model_name TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(job_id,kind,version)
);
CREATE INDEX IF NOT EXISTS asset_versions_company ON asset_versions(company_id,created_at DESC);
CREATE TABLE IF NOT EXISTS shot_asset_refs (
    shot_id TEXT NOT NULL REFERENCES shots(id) ON DELETE CASCADE,
    asset_id TEXT NOT NULL REFERENCES asset_versions(id) ON DELETE CASCADE,
    PRIMARY KEY(shot_id,asset_id)
);

CREATE TABLE IF NOT EXISTS shot_take_links (
    shot_id TEXT PRIMARY KEY REFERENCES shots(id) ON DELETE CASCADE,
    take_id TEXT NOT NULL REFERENCES video_takes(id),
    shot_revision INTEGER NOT NULL,
    linked_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS shot_editing (
    shot_id TEXT PRIMARY KEY REFERENCES shots(id) ON DELETE CASCADE,
    subtitle_text TEXT NOT NULL DEFAULT '',
    music_cue TEXT NOT NULL DEFAULT '',
    sfx_cue TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS timeline_exports (
    id TEXT PRIMARY KEY,
    company_id TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    episode_id TEXT NOT NULL REFERENCES episodes(id) ON DELETE CASCADE,
    revision INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'queued' CHECK(status IN ('queued','rendering','review','approved','error')),
    manifest_json TEXT NOT NULL,
    file_name TEXT NOT NULL DEFAULT '',
    srt_name TEXT NOT NULL DEFAULT '',
    cue_name TEXT NOT NULL DEFAULT '',
    actual_duration REAL NOT NULL DEFAULT 0,
    error_text TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(episode_id,revision)
);
CREATE INDEX IF NOT EXISTS timeline_exports_company ON timeline_exports(company_id,episode_id,revision DESC);

CREATE TABLE IF NOT EXISTS departments (
    id TEXT PRIMARY KEY,
    company_id TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    name TEXT NOT NULL COLLATE NOCASE,
    responsibilities TEXT NOT NULL,
    position INTEGER NOT NULL,
    system_key TEXT NOT NULL DEFAULT '',
    UNIQUE (company_id, name),
    UNIQUE (company_id, id)
);

CREATE TABLE IF NOT EXISTS roles (
    id TEXT PRIMARY KEY,
    company_id TEXT NOT NULL,
    department_id TEXT NOT NULL,
    title TEXT NOT NULL COLLATE NOCASE,
    responsibilities TEXT NOT NULL,
    position INTEGER NOT NULL,
    system_key TEXT NOT NULL DEFAULT '',
    UNIQUE (department_id, title),
    FOREIGN KEY (company_id, department_id)
        REFERENCES departments(company_id, id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS agents (
    id TEXT PRIMARY KEY,
    company_id TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    role_id TEXT NOT NULL REFERENCES roles(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    appearance INTEGER NOT NULL DEFAULT 0 CHECK (appearance BETWEEN 0 AND 7),
    character_asset_id TEXT,
    prompt TEXT NOT NULL DEFAULT '',
    system_key TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active','fired')),
    npc_personality TEXT NOT NULL DEFAULT '',
    npc_activity TEXT NOT NULL DEFAULT '',
    npc_speech TEXT NOT NULL DEFAULT '',
    npc_plan TEXT NOT NULL DEFAULT '',
    npc_wish TEXT NOT NULL DEFAULT '',
    npc_updated_at INTEGER NOT NULL DEFAULT 0,
    npc_place INTEGER,
    npc_next_at INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (company_id, id)
);
CREATE INDEX IF NOT EXISTS agents_company ON agents(company_id, role_id);

CREATE TABLE IF NOT EXISTS character_assets (
    id TEXT PRIMARY KEY,
    company_id TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    size INTEGER NOT NULL,
    animation_names TEXT NOT NULL DEFAULT '[]',
    animation_map TEXT NOT NULL DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS office_visits (
    id TEXT PRIMARY KEY,
    company_id TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    agent_id TEXT NOT NULL REFERENCES agents(id) ON DELETE CASCADE,
    place INTEGER NOT NULL,
    kind TEXT NOT NULL,
    item_index INTEGER,
    amount INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'traveling',
    due_at INTEGER NOT NULL,
    lines_json TEXT NOT NULL DEFAULT '[]'
);
CREATE UNIQUE INDEX IF NOT EXISTS office_visit_active ON office_visits(agent_id) WHERE status='traveling';

CREATE TABLE IF NOT EXISTS office_presence (
    company_id TEXT PRIMARY KEY REFERENCES companies(id) ON DELETE CASCADE,
    seen_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS tasks (
    id TEXT PRIMARY KEY,
    company_id TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    agent_id TEXT NOT NULL,
    title TEXT NOT NULL,
    brief TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'doing' CHECK (status IN ('doing', 'done', 'rejected', 'cancelled')),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    completed_at TEXT,
    FOREIGN KEY (company_id, agent_id)
        REFERENCES agents(company_id, id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS tasks_company ON tasks(company_id, status, created_at DESC);

CREATE TABLE IF NOT EXISTS agent_finances (
    agent_id TEXT PRIMARY KEY REFERENCES agents(id) ON DELETE CASCADE,
    company_id TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    balance INTEGER NOT NULL DEFAULT 0 CHECK(balance >= 0),
    debt INTEGER NOT NULL DEFAULT 0 CHECK(debt >= 0),
    salary INTEGER NOT NULL DEFAULT 30,
    level INTEGER NOT NULL DEFAULT 1,
    completed INTEGER NOT NULL DEFAULT 0,
    rating_total INTEGER NOT NULL DEFAULT 0,
    rating_count INTEGER NOT NULL DEFAULT 0,
    hunger INTEGER NOT NULL DEFAULT 35 CHECK(hunger BETWEEN 0 AND 100),
    mood TEXT NOT NULL DEFAULT 'bình thường',
    next_leisure_at INTEGER NOT NULL DEFAULT 0,
    needs_updated_at INTEGER NOT NULL DEFAULT 0,
    last_interest_day TEXT NOT NULL DEFAULT '',
    last_idle_mail_day TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS agent_finances_company ON agent_finances(company_id);

CREATE TABLE IF NOT EXISTS system_wage_clocks (
    agent_id TEXT PRIMARY KEY REFERENCES agents(id) ON DELETE CASCADE,
    company_id TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    paid_through_minute INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS system_wage_clocks_due ON system_wage_clocks(paid_through_minute);

CREATE TABLE IF NOT EXISTS coin_ledger (
    id TEXT PRIMARY KEY,
    company_id TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    agent_id TEXT NOT NULL REFERENCES agents(id) ON DELETE CASCADE,
    kind TEXT NOT NULL,
    amount INTEGER NOT NULL,
    balance_after INTEGER NOT NULL,
    note TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS coin_ledger_agent ON coin_ledger(agent_id,created_at DESC);

CREATE TABLE IF NOT EXISTS office_dialogue_state (
    company_id TEXT PRIMARY KEY REFERENCES companies(id) ON DELETE CASCADE,
    next_at INTEGER NOT NULL DEFAULT 0,
    turn_count INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS office_dialogues (
    id TEXT PRIMARY KEY,
    company_id TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    turn_id TEXT NOT NULL,
    speaker_kind TEXT NOT NULL CHECK(speaker_kind IN ('agent','vendor')),
    speaker_id TEXT NOT NULL,
    speaker_name TEXT NOT NULL,
    target_name TEXT NOT NULL,
    text TEXT NOT NULL,
    created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS office_dialogues_recent ON office_dialogues(company_id,created_at DESC);

CREATE TABLE IF NOT EXISTS office_mail (
    id TEXT PRIMARY KEY,
    company_id TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    sender_agent_id TEXT REFERENCES agents(id) ON DELETE SET NULL,
    kind TEXT NOT NULL,
    subject TEXT NOT NULL,
    body TEXT NOT NULL,
    parent_id TEXT REFERENCES office_mail(id) ON DELETE CASCADE,
    recipient_agent_id TEXT REFERENCES agents(id) ON DELETE SET NULL,
    task_id TEXT REFERENCES tasks(id) ON DELETE SET NULL,
    job_id TEXT REFERENCES workflow_jobs(id) ON DELETE SET NULL,
    run_id TEXT REFERENCES workflow_runs(id) ON DELETE SET NULL,
    report_json TEXT NOT NULL DEFAULT '',
    options_json TEXT NOT NULL DEFAULT '[]',
    is_read INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS office_mail_company ON office_mail(company_id,is_read,created_at DESC);
CREATE INDEX IF NOT EXISTS office_mail_thread_unread ON office_mail(company_id,parent_id,is_read);

CREATE TABLE IF NOT EXISTS agent_chats (
    id TEXT PRIMARY KEY,
    company_id TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    agent_id TEXT NOT NULL REFERENCES agents(id) ON DELETE CASCADE,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    question TEXT NOT NULL,
    answer TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS agent_chats_agent ON agent_chats(agent_id,created_at DESC);

CREATE TABLE IF NOT EXISTS task_outputs (
    task_id TEXT PRIMARY KEY REFERENCES tasks(id) ON DELETE CASCADE,
    status TEXT NOT NULL DEFAULT 'queued' CHECK(status IN ('queued','running','review','error','waiting_model','rejected','cancelled')),
    result_text TEXT NOT NULL DEFAULT '',
    error_text TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS model_connections (
    id TEXT PRIMARY KEY,
    company_id TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    base_url TEXT NOT NULL,
    model_name TEXT NOT NULL,
    modality TEXT NOT NULL CHECK (modality IN ('text', 'image')),
    secret_env TEXT NOT NULL DEFAULT '',
    api_key TEXT NOT NULL DEFAULT '',
    input_cost_per_million REAL NOT NULL DEFAULT 0,
    output_cost_per_million REAL NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS model_connections_company ON model_connections(company_id);

CREATE TABLE IF NOT EXISTS workflow_steps (
    id TEXT PRIMARY KEY,
    company_id TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('script', 'character', 'background', 'prop', 'custom')),
    role_id TEXT REFERENCES roles(id) ON DELETE SET NULL,
    review_required INTEGER NOT NULL DEFAULT 1 CHECK (review_required IN (0, 1)),
    position INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS workflow_steps_company ON workflow_steps(company_id, position);

CREATE TABLE IF NOT EXISTS workflow_jobs (
    id TEXT PRIMARY KEY,
    company_id TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    brief TEXT NOT NULL,
    project_id TEXT NOT NULL DEFAULT '',
    review_enabled INTEGER NOT NULL DEFAULT 1 CHECK (review_enabled IN (0, 1)),
    step_id TEXT NOT NULL REFERENCES workflow_steps(id),
    agent_id TEXT REFERENCES agents(id) ON DELETE SET NULL,
    status TEXT NOT NULL DEFAULT 'queued' CHECK (status IN ('queued','running','review','done','error','waiting_model','rejected','blocked','blocked_budget','waiting_tool','waiting_input','cancelled')),
    result_text TEXT NOT NULL DEFAULT '',
    error_text TEXT NOT NULL DEFAULT '',
    discord_notified INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS workflow_jobs_company ON workflow_jobs(company_id, step_id, status);

CREATE TABLE IF NOT EXISTS workflow_runs (
    id TEXT PRIMARY KEY,
    job_id TEXT NOT NULL REFERENCES workflow_jobs(id) ON DELETE CASCADE,
    step_id TEXT NOT NULL REFERENCES workflow_steps(id),
    agent_id TEXT REFERENCES agents(id) ON DELETE SET NULL,
    result_text TEXT NOT NULL,
    external_status TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS film_connections (
    company_id TEXT PRIMARY KEY REFERENCES companies(id) ON DELETE CASCADE,
    client_id TEXT NOT NULL,
    access_token TEXT NOT NULL,
    refresh_token TEXT NOT NULL DEFAULT '',
    expires_at INTEGER NOT NULL,
    project_id TEXT NOT NULL DEFAULT '',
    connected_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS film_oauth_pending (
    state TEXT PRIMARY KEY,
    company_id TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    owner_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    verifier TEXT NOT NULL,
    client_id TEXT NOT NULL,
    redirect_uri TEXT NOT NULL,
    expires_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS film_srt_exports (
    company_id TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    project_id TEXT NOT NULL,
    take_id TEXT NOT NULL,
    job_id TEXT NOT NULL,
    srt TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (company_id, job_id)
);
CREATE TABLE IF NOT EXISTS film_srt_shot_links (
    shot_id TEXT PRIMARY KEY REFERENCES shots(id) ON DELETE CASCADE,
    company_id TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    job_id TEXT NOT NULL,
    FOREIGN KEY (company_id, job_id) REFERENCES film_srt_exports(company_id, job_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS mcp_credentials (
    user_id TEXT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    token_hash BLOB NOT NULL,
    passcode_salt BLOB NOT NULL,
    passcode_hash BLOB NOT NULL,
    failed_attempts INTEGER NOT NULL DEFAULT 0,
    locked_until INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS mcp_approvals (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    company_id TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    kind TEXT NOT NULL CHECK (kind IN ('script_approve','video_render','take_approve')),
    target_id TEXT NOT NULL,
    snapshot TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','approved','rejected')),
    result_text TEXT NOT NULL DEFAULT '',
    created_at INTEGER NOT NULL,
    decided_at INTEGER,
    discord_notified INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS mcp_approvals_user ON mcp_approvals(user_id,status,created_at DESC);

CREATE TABLE IF NOT EXISTS video_takes (
    id TEXT PRIMARY KEY,
    company_id TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    job_id TEXT NOT NULL REFERENCES workflow_jobs(id) ON DELETE CASCADE,
    status TEXT NOT NULL DEFAULT 'queued' CHECK (status IN ('queued','rendering','review','approved','rejected','error')),
    file_name TEXT NOT NULL DEFAULT '',
    error_text TEXT NOT NULL DEFAULT '',
    image_manifest TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS video_takes_job ON video_takes(job_id,created_at DESC);

CREATE TABLE IF NOT EXISTS recruitment_requests (
    id TEXT PRIMARY KEY,
    company_id TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    role_id TEXT NOT NULL REFERENCES roles(id),
    source_agent_id TEXT REFERENCES agents(id) ON DELETE SET NULL,
    name TEXT NOT NULL,
    appearance INTEGER NOT NULL DEFAULT 0,
    problem TEXT NOT NULL,
    goal TEXT NOT NULL,
    proposed_prompt TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'draft' CHECK (status IN ('draft','hired')),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS recruitment_company ON recruitment_requests(company_id, status);

CREATE TABLE IF NOT EXISTS model_usage (
    id TEXT PRIMARY KEY,
    company_id TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    agent_id TEXT REFERENCES agents(id) ON DELETE SET NULL,
    department_id TEXT REFERENCES departments(id) ON DELETE SET NULL,
    model_id TEXT REFERENCES model_connections(id) ON DELETE SET NULL,
    source TEXT NOT NULL,
    prompt_tokens INTEGER NOT NULL DEFAULT 0,
    completion_tokens INTEGER NOT NULL DEFAULT 0,
    total_tokens INTEGER NOT NULL DEFAULT 0,
    estimated_cost_usd REAL NOT NULL DEFAULT 0,
    shot_id TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS model_usage_company ON model_usage(company_id, created_at);
CREATE INDEX IF NOT EXISTS model_usage_time ON model_usage(created_at);

CREATE TABLE IF NOT EXISTS insight_reports (
    id TEXT PRIMARY KEY,
    company_id TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    agent_id TEXT REFERENCES agents(id) ON DELETE SET NULL,
    kind TEXT NOT NULL CHECK (kind IN ('director','manager','token')),
    department_id TEXT REFERENCES departments(id) ON DELETE SET NULL,
    report_day TEXT NOT NULL,
    body TEXT NOT NULL,
    discord_notified INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(company_id, kind, department_id, report_day)
);

CREATE TABLE IF NOT EXISTS discord_settings (
    user_id TEXT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    webhook_url TEXT NOT NULL DEFAULT '',
    bot_token TEXT NOT NULL DEFAULT '',
    channel_id TEXT NOT NULL DEFAULT '',
    owner_discord_id TEXT NOT NULL DEFAULT '',
    last_message_id TEXT NOT NULL DEFAULT '',
    configured_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS discord_conversations (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    agent_id TEXT REFERENCES agents(id) ON DELETE SET NULL,
    question TEXT NOT NULL,
    answer TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS task_review_history (
 id TEXT PRIMARY KEY, task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
 result_text TEXT NOT NULL, decision TEXT NOT NULL, feedback TEXT NOT NULL DEFAULT '',
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS office_workflow_handoffs (
 id TEXT PRIMARY KEY,
 company_id TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
 run_id TEXT NOT NULL REFERENCES workflow_runs(id) ON DELETE CASCADE,
 target_job_id TEXT NOT NULL REFERENCES workflow_jobs(id) ON DELETE CASCADE,
 target_revision INTEGER NOT NULL,
 source_agent_id TEXT NOT NULL REFERENCES agents(id) ON DELETE CASCADE,
 target_agent_id TEXT NOT NULL REFERENCES agents(id) ON DELETE CASCADE,
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 UNIQUE(run_id,target_job_id,target_revision)
);
CREATE INDEX IF NOT EXISTS office_handoffs_company ON office_workflow_handoffs(company_id);
