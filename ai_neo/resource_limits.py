"""Account quotas shared by every company and worker using the same database."""
from contextlib import contextmanager
import sqlite3
import threading
import time
from uuid import uuid4

DEFAULT_WORKERS = 4
DEFAULT_JOBS = 2
LEASE_SECONDS = 180


class ResourceLimitError(RuntimeError):
    pass


def validate_limits(workers, jobs):
    def number(value):
        if isinstance(value, bool) or not str(value).isascii() or not str(value).isdigit():
            raise ValueError('Hạn mức phải là số nguyên từ 0 đến 256.')
        result = int(value)
        if not 0 <= result <= 256:
            raise ValueError('Hạn mức phải là số nguyên từ 0 đến 256.')
        return result
    workers, jobs = number(workers), number(jobs)
    if jobs > workers:
        raise ValueError('Số job đồng thời không được lớn hơn số worker.')
    return workers, jobs


def resource_gate(company_expression, *, job=True):
    """Only pass SQL identifiers from code, never request input.

    Evaluate inside the same BEGIN IMMEDIATE transaction that claims a job.
    Filter before LIMIT so a saturated account cannot block other accounts.
    """
    job_condition = 'AND quota_u.active_jobs < quota_u.job_limit' if job else ''
    return f'''EXISTS (SELECT 1 FROM companies quota_c
        JOIN user_resource_usage quota_u ON quota_u.id=quota_c.owner_id
        WHERE quota_c.id={company_expression} AND quota_u.is_active=1
        AND (quota_u.role='admin' OR
             (quota_u.active_workers < quota_u.worker_limit {job_condition})))'''


class ResourceLimitsMixin:
    def init_resource_limits(self, connection, add_column):
        add_column('users', 'worker_limit', f'INTEGER NOT NULL DEFAULT {DEFAULT_WORKERS}')
        add_column('users', 'job_limit', f'INTEGER NOT NULL DEFAULT {DEFAULT_JOBS}')
        existing = connection.execute("SELECT sql FROM sqlite_master WHERE type='view' AND name='active_resource_jobs'").fetchone()
        if existing and 'skill_improvements' not in existing[0]:
            connection.execute('DROP VIEW IF EXISTS user_resource_usage')
            connection.execute('DROP VIEW active_resource_jobs')
        connection.executescript('''
            CREATE TABLE IF NOT EXISTS background_worker_slots (
                id TEXT PRIMARY KEY,
                company_id TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
                kind TEXT NOT NULL,
                expires_at INTEGER NOT NULL
            );
            CREATE INDEX IF NOT EXISTS background_slots_company
                ON background_worker_slots(company_id, expires_at);
            CREATE INDEX IF NOT EXISTS running_workflows ON workflow_jobs(company_id) WHERE status='running';
            CREATE INDEX IF NOT EXISTS running_task_outputs ON task_outputs(task_id) WHERE status='running';
            CREATE INDEX IF NOT EXISTS running_shot_parts ON shot_parts(shot_id) WHERE status='running';
            CREATE INDEX IF NOT EXISTS rendering_takes ON video_takes(company_id) WHERE status='rendering';
            CREATE INDEX IF NOT EXISTS rendering_timelines ON timeline_exports(company_id) WHERE status='rendering';
            CREATE VIEW IF NOT EXISTS active_resource_jobs AS
                SELECT company_id FROM workflow_jobs WHERE status='running'
                UNION ALL
                SELECT t.company_id FROM task_outputs o JOIN tasks t ON t.id=o.task_id WHERE o.status='running'
                UNION ALL
                SELECT s.company_id FROM shot_parts p JOIN shots s ON s.id=p.shot_id WHERE p.status='running'
                UNION ALL
                SELECT company_id FROM video_takes WHERE status='rendering'
                UNION ALL
                SELECT company_id FROM timeline_exports WHERE status='rendering'
                UNION ALL
                SELECT company_id FROM studio_film_operations WHERE kind='media'
                    AND (status='running' OR remote_job_id<>'' AND status IN ('polling','waiting_review'))
                UNION ALL
                SELECT company_id FROM skill_improvements WHERE status='running';
            CREATE VIEW IF NOT EXISTS user_resource_usage AS
                SELECT usage.*, usage.active_jobs + usage.background_workers AS active_workers FROM (
                    SELECT u.id,u.email,u.role,u.is_active,u.worker_limit,u.job_limit,
                        (SELECT COUNT(*) FROM companies c WHERE c.owner_id=u.id) AS company_count,
                        (SELECT COUNT(*) FROM active_resource_jobs a JOIN companies c ON c.id=a.company_id
                         WHERE c.owner_id=u.id) AS active_jobs,
                        (SELECT COUNT(*) FROM background_worker_slots s JOIN companies c ON c.id=s.company_id
                         WHERE c.owner_id=u.id AND s.expires_at>CAST(strftime('%s','now') AS INTEGER)) AS background_workers
                    FROM users u
                ) usage;
        ''')

    def user_resources(self, user_id):
        from .store import NotFound
        with self.connect() as connection:
            row = connection.execute('SELECT * FROM user_resource_usage WHERE id=?', (user_id,)).fetchone()
            if not row:
                raise NotFound
            return dict(row)

    def update_user_resources(self, admin_id, user_id, workers, jobs):
        with self.connect() as connection:
            connection.execute('BEGIN IMMEDIATE')
            self._require_admin(connection, admin_id)
            self._set_user_resources(connection, user_id, workers, jobs)

    @staticmethod
    def _set_user_resources(connection, user_id, workers, jobs):
        from .store import NotFound
        row = connection.execute('SELECT worker_limit,job_limit FROM users WHERE id=?', (user_id,)).fetchone()
        if not row:
            raise NotFound
        workers, jobs = validate_limits(row['worker_limit'] if workers is None else workers,
                                       row['job_limit'] if jobs is None else jobs)
        connection.execute('UPDATE users SET worker_limit=?,job_limit=? WHERE id=?', (workers, jobs, user_id))

    def acquire_background_worker(self, company_id, kind):
        now = int(time.time())
        with self.connect() as connection:
            connection.execute('BEGIN IMMEDIATE')
            connection.execute('DELETE FROM background_worker_slots WHERE expires_at<=?', (now,))
            eligible = connection.execute(f'SELECT 1 FROM companies c WHERE c.id=? AND {resource_gate("c.id", job=False)}',
                                          (company_id,)).fetchone()
            if not eligible:
                return None
            lease = str(uuid4())
            connection.execute('INSERT INTO background_worker_slots VALUES (?,?,?,?)',
                               (lease, company_id, kind[:40], now + LEASE_SECONDS))
            return lease

    def release_background_worker(self, lease):
        with self.connect() as connection:
            connection.execute('DELETE FROM background_worker_slots WHERE id=?', (lease,))

    @contextmanager
    def background_worker(self, company_id, kind):
        lease = self.acquire_background_worker(company_id, kind)
        if not lease:
            yield False
            return
        stopping = threading.Event()
        def renew():
            while not stopping.wait(30):
                try:
                    with self.connect() as connection:
                        connection.execute('UPDATE background_worker_slots SET expires_at=? WHERE id=?',
                                           (int(time.time()) + LEASE_SECONDS, lease))
                except sqlite3.Error:
                    # Transient DB contention; retain the existing lease and retry.
                    continue
        thread = threading.Thread(target=renew, daemon=True, name='resource-slot')
        thread.start()
        try:
            yield True
        finally:
            stopping.set()
            thread.join(timeout=11)
            self.release_background_worker(lease)
