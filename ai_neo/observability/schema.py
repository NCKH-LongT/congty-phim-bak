"""Append work transitions in the same transaction as the underlying work."""


def init_observability(db):
    db.executescript('''
        CREATE TABLE IF NOT EXISTS film_connection_health (
            company_id TEXT PRIMARY KEY REFERENCES companies(id) ON DELETE CASCADE,
            endpoint TEXT NOT NULL, state TEXT NOT NULL, checked_at INTEGER NOT NULL,
            verified_at INTEGER NOT NULL DEFAULT 0, check_after INTEGER NOT NULL DEFAULT 0);
        CREATE TABLE IF NOT EXISTS agent_work_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            company_id TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
            agent_id TEXT, agent_name TEXT NOT NULL, source TEXT NOT NULL,
            target_id TEXT NOT NULL, job_id TEXT, task_id TEXT, plan_id TEXT,
            title TEXT NOT NULL, status TEXT NOT NULL, detail TEXT NOT NULL DEFAULT '',
            event TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
        CREATE INDEX IF NOT EXISTS work_events_company_time
            ON agent_work_events(company_id,created_at DESC,id DESC);
        CREATE INDEX IF NOT EXISTS work_events_agent_time
            ON agent_work_events(company_id,agent_id,created_at DESC);
        CREATE INDEX IF NOT EXISTS work_events_target_latest
            ON agent_work_events(company_id,source,target_id,id DESC);
        CREATE INDEX IF NOT EXISTS film_operations_company_status
            ON studio_film_operations(company_id,status);
    ''')
    # Capture worker/API transitions atomically, without copying result bodies
    # or prompts. Diagnostics are redacted before reaching the UI.
    sources = (
        ('skill_improvements', 'skill',
         ('NEW.company_id', 'NEW.agent_id', 'NEW.id', 'NULL', 'NULL', 'NULL',
          "'Cải tiến skill · '||(SELECT name FROM departments WHERE id=NEW.department_id)", 'NEW.status', 'NEW.error_text'),
         "NEW.status<>OLD.status"),
        ('workflow_jobs', 'workflow',
         ('NEW.company_id', 'NEW.agent_id', 'NEW.id', 'NEW.id', 'NULL', 'NEW.plan_id', 'NEW.title', 'NEW.status', 'NEW.error_text'),
         "NEW.status<>OLD.status OR NEW.agent_id IS NOT OLD.agent_id OR NEW.error_text<>OLD.error_text OR NEW.input_revision<>OLD.input_revision"),
        ('tasks', 'task',
         ('NEW.company_id', 'NEW.agent_id', 'NEW.id', 'NULL', 'NEW.id', 'NULL', 'NEW.title', 'NEW.status', "''"),
         "NEW.status<>OLD.status OR NEW.agent_id IS NOT OLD.agent_id"),
        ('task_outputs', 'task',
         ('t.company_id', 't.agent_id', 'NEW.task_id', 'NULL', 'NEW.task_id', 'NULL', 't.title', 'NEW.status', 'NEW.error_text'),
         "NEW.status<>OLD.status OR NEW.error_text<>OLD.error_text"),
        ('studio_film_operations', 'film',
         ('NEW.company_id', 'j.agent_id', 'NEW.id', 'NEW.job_id', 'NULL', 'NEW.plan_id',
          "COALESCE(j.title,p.title)||' · '||NEW.kind", 'NEW.status', 'NEW.error_text'),
         "NEW.status<>OLD.status OR NEW.error_text<>OLD.error_text"),
    )
    for table, source, fields, changed in sources:
        company, agent, target, job, task, plan, title, status, detail = fields
        joins = (' FROM tasks t WHERE t.id=NEW.task_id' if table == 'task_outputs' else
                 ' FROM studio_plans p LEFT JOIN workflow_jobs j ON j.id=NEW.job_id WHERE p.id=NEW.plan_id'
                 if table == 'studio_film_operations' else '')
        columns = 'company_id,agent_id,agent_name,source,target_id,job_id,task_id,plan_id,title,status,detail,event'
        values = f"{company},{agent},COALESCE((SELECT name FROM agents WHERE id={agent}),'Hệ thống'),'{source}',{target},{job},{task},{plan},{title},{status},{detail}"
        for action, condition, event in (('INSERT', '', 'created'), ('UPDATE', f'WHEN {changed}', 'changed')):
            db.executescript(f'''
                CREATE TRIGGER IF NOT EXISTS work_log_{table}_{action.lower()}
                AFTER {action} ON {table} {condition} BEGIN
                    INSERT INTO agent_work_events({columns}) SELECT {values},'{event}'{joins};
                END;
            ''')
    # One-time snapshots of existing work, explicitly marked as such. Do not
    # manufacture a transition history or replay it at every server startup.
    db.execute('CREATE TABLE IF NOT EXISTS work_log_migrations (name TEXT PRIMARY KEY)')
    db.execute('BEGIN IMMEDIATE')
    if not db.execute("SELECT 1 FROM work_log_migrations WHERE name='initial'").fetchone():
        db.execute('''
            INSERT INTO agent_work_events(company_id,agent_id,agent_name,source,target_id,job_id,plan_id,title,status,detail,event,created_at)
            SELECT j.company_id,j.agent_id,COALESCE(a.name,'Hệ thống'),'workflow',j.id,j.id,j.plan_id,j.title,j.status,
                j.error_text,'snapshot',j.updated_at FROM workflow_jobs j LEFT JOIN agents a ON a.id=j.agent_id''')
        db.execute('''
            INSERT INTO agent_work_events(company_id,agent_id,agent_name,source,target_id,task_id,title,status,detail,event,created_at)
            SELECT t.company_id,t.agent_id,a.name,'task',t.id,t.id,t.title,
                CASE WHEN t.status='doing' THEN COALESCE(o.status,'doing') ELSE t.status END,
                COALESCE(o.error_text,''),'snapshot',COALESCE(o.updated_at,t.created_at)
                FROM tasks t JOIN agents a ON a.id=t.agent_id LEFT JOIN task_outputs o ON o.task_id=t.id''')
        db.execute('''
            INSERT INTO agent_work_events(company_id,agent_id,agent_name,source,target_id,job_id,plan_id,title,status,detail,event,created_at)
            SELECT f.company_id,j.agent_id,COALESCE(a.name,'Hệ thống'),'film',f.id,f.job_id,f.plan_id,
                COALESCE(j.title,p.title)||' · '||f.kind,f.status,f.error_text,'snapshot',f.updated_at
                FROM studio_film_operations f JOIN studio_plans p ON p.id=f.plan_id
                LEFT JOIN workflow_jobs j ON j.id=f.job_id LEFT JOIN agents a ON a.id=j.agent_id''')
        db.execute("INSERT INTO work_log_migrations VALUES ('initial')")
