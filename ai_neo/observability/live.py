"""Small company revision counters shared by web and all worker containers."""


def init_live(db):
    db.execute('''CREATE TABLE IF NOT EXISTS company_live_revisions (
        company_id TEXT PRIMARY KEY REFERENCES companies(id) ON DELETE CASCADE,
        revision INTEGER NOT NULL DEFAULT 0)''')
    sources = {
        'workflow_jobs': '{row}.company_id',
        'tasks': '{row}.company_id',
        'task_outputs': '(SELECT company_id FROM tasks WHERE id={row}.task_id)',
        'character_assets': '{row}.company_id',
        'office_schedules': '{row}.company_id',
        'studio_plans': '{row}.company_id',
        'studio_film_operations': '{row}.company_id',
        'studio_review_policies': '{row}.company_id',
        'film_connections': '{row}.company_id',
        'film_connection_health': '{row}.company_id',
        'agent_work_events': '{row}.company_id',
        'office_mail': '{row}.company_id',
        'studio_requests': '(SELECT company_id FROM workflow_jobs WHERE id={row}.job_id)',
        'workflow_runs': '(SELECT company_id FROM workflow_jobs WHERE id={row}.job_id)',
        'studio_character_policy': '(SELECT company_id FROM workflow_jobs WHERE id={row}.job_id)',
        'studio_character_feedback': '(SELECT company_id FROM workflow_jobs WHERE id={row}.job_id)',
        'billing_image_purchases': '{row}.company_id',
        'department_skills': '{row}.company_id',
        'skill_improvements': '{row}.company_id',
        'skill_director_settings': '{row}.company_id',
    }
    for table, expression in sources.items():
        for action in ('INSERT', 'UPDATE', 'DELETE'):
            company = expression.format(row='OLD' if action == 'DELETE' else 'NEW')
            # SELECT guards parent deletion/cascades; counters contain no task text or tokens.
            db.execute(f'''CREATE TRIGGER IF NOT EXISTS live_{table}_{action.lower()}
                AFTER {action} ON {table} BEGIN
                INSERT INTO company_live_revisions(company_id,revision)
                SELECT id,1 FROM companies WHERE id={company}
                ON CONFLICT(company_id) DO UPDATE SET revision=revision+1;
                END''')


class LiveMixin:
    def company_live_revision(self, owner, company):
        with self.connect() as db:
            self._owned(db, owner, company)
            row = db.execute('SELECT revision FROM company_live_revisions WHERE company_id=?', (company,)).fetchone()
            return row[0] if row else 0
