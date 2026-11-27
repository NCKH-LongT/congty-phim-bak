"""Public Store integration for per-plan Film Studio synchronization."""

import json

from ai_neo.errors import NotFound
from .schema import SCHEMA, MEDIA_ROUTES
from .projects import FilmProjectsMixin
from .targets import FilmTargetsMixin
from .queue import FilmQueueMixin
from .results import FilmResultsMixin
from .budgets import FilmBudgetsMixin
from .retries import FilmRetryMixin
from .character_store import CharacterStoreMixin, SCHEMA as CHARACTER_SCHEMA
from .image_recovery import ImageRecoveryMixin, SCHEMA as IMAGE_RECOVERY_SCHEMA
from .catalog_store import CatalogStoreMixin, SCHEMA as CATALOG_SCHEMA
from .scenery_recovery import SceneryRecoveryMixin


class FilmSyncMixin(FilmTargetsMixin, FilmProjectsMixin, FilmQueueMixin, FilmResultsMixin, FilmBudgetsMixin, FilmRetryMixin, CharacterStoreMixin, ImageRecoveryMixin, CatalogStoreMixin, SceneryRecoveryMixin):
    @staticmethod
    def _film_assert_idle(connection, plan_id):
        if connection.execute("SELECT 1 FROM studio_film_operations WHERE plan_id=? AND (status IN ('running','polling','uncertain') OR status='waiting_review' AND remote_job_id<>'')", (plan_id,)).fetchone():
            raise ValueError('Film Studio đang xử lý hoặc có lượt chưa rõ kết quả. Chờ/đối soát trước khi sửa đầu vào.')

    def init_film_sync(self, connection, add_column):
        add_column('studio_plans', 'film_sync_enabled', 'INTEGER NOT NULL DEFAULT 0')
        add_column('studio_plans', 'film_project_id', "TEXT NOT NULL DEFAULT ''")
        add_column('studio_plans', 'film_project_name', "TEXT NOT NULL DEFAULT ''")
        connection.executescript(SCHEMA)
        connection.executescript(CHARACTER_SCHEMA)
        connection.executescript(IMAGE_RECOVERY_SCHEMA)
        connection.executescript(CATALOG_SCHEMA)
        add_column('model_connections', 'image_unit_cost', 'REAL')
        add_column('studio_film_operations', 'reserved_usd', 'REAL')
        add_column('studio_film_operations', 'actual_usd', 'REAL')
        add_column('studio_film_operations', 'cost_category', "TEXT NOT NULL DEFAULT ''")
        add_column('studio_film_operations', 'progress_json', "TEXT NOT NULL DEFAULT '{}'")
        add_column('studio_film_operations', 'request_sent', 'INTEGER NOT NULL DEFAULT 0')
        # Old approvals could fail while Film Studio migrated MIMG metadata. Recheck
        # each recorded approval once; the worker verifies the exact project/items
        # and local review again before accepting any remote state.
        rows = connection.execute("""SELECT id,progress_json FROM studio_film_operations
            WHERE kind='sync_review' AND status='error' AND error_text LIKE 'Mã/loại/file của ảnh % đã thay đổi.%'""").fetchall()
        for row in rows:
            try:
                progress = json.loads(row['progress_json'])
            except (ValueError, TypeError):
                continue
            if not isinstance(progress, dict) or progress.get('metadata_recheck_v1'):
                continue
            progress['metadata_recheck_v1'] = True
            connection.execute("""UPDATE studio_film_operations SET status='queued',next_at=0,error_text='',progress_json=?
                WHERE id=? AND status='error'""", (json.dumps(progress,ensure_ascii=False),row['id']))

    def _film_plan_changed(self, connection, plan_id):
        plan = connection.execute('SELECT * FROM studio_plans WHERE id=?', (plan_id,)).fetchone()
        if not plan['film_sync_enabled']:
            return
        payload = {k: plan[k] for k in ('title', 'brief', 'episode', 'shot_group', 'shot')}
        self._film_request_missing_project(connection, plan_id)
        self._film_enqueue(connection, plan, 'sync_plan', payload)

    def _film_output_ready(self, connection, job):
        plan = connection.execute('SELECT * FROM studio_plans WHERE id=?', (job['plan_id'],)).fetchone()
        if not plan['film_sync_enabled']:
            return
        run = connection.execute('''SELECT * FROM workflow_runs WHERE job_id=? AND input_revision=?
            AND review_decision IN ('approved','auto_passed') ORDER BY rowid DESC LIMIT 1''',
            (job['id'], job['input_revision'])).fetchone()
        if run:
            self._film_enqueue(connection, plan, 'sync_output',
                {'node': job['node_key'], 'content': run['result_text'], 'internal_review': run['review_decision'], 'review_sync': True},
                job=job, run_id=run['id'])
            if job['node_key'] in ('episode', 'shots', 'environment', 'package'):
                media = connection.execute("SELECT progress_json FROM studio_film_operations WHERE job_id=? AND revision=? AND kind='media'",
                                           (job['id'], job['input_revision'])).fetchone()
                self._film_enqueue(connection, plan, 'sync_review',
                    dict(node=job['node_key'],content=run['result_text'],internal_review=run['review_decision'],
                         episode=plan['episode'],media=json.loads(media[0]) if media else {}), job=job,run_id=run['id'])

    def _film_route_job(self, connection, job):
        """Route media before the generic text executor can spend tokens."""
        if not job['plan_id'] or job['node_key'] not in MEDIA_ROUTES:
            return False
        plan = connection.execute('SELECT * FROM studio_plans WHERE id=?', (job['plan_id'],)).fetchone()
        if not plan['film_sync_enabled']:
            return False
        self._film_request_missing_project(connection, plan['id'])
        packet, _ = self.studio_job_context(connection, job)
        packet['auto_media_review'] = bool(packet['review_mode'] == 'auto' and connection.execute(
            'SELECT 1 FROM studio_auto_media_review WHERE company_id=? AND project_id=?',
            (job['company_id'],plan['project_id'])).fetchone())
        payload = {'node': job['node_key'], 'route': MEDIA_ROUTES[job['node_key']], 'packet': packet,
                   'model_id': job['model_id'] if job['node_key'] == 'environment' else None}
        self._film_enqueue(connection, plan, 'media', payload, job=job)
        connection.execute("""UPDATE workflow_jobs SET status='waiting_tool',budget_block_reason='',
            error_text=?,updated_at=CURRENT_TIMESTAMP WHERE id=?""",
            ('Đã giao tuyến ' + MEDIA_ROUTES[job['node_key']] + '; quản lý theo dõi trong kế hoạch và Mailbox.', job['id']))
        self._sync_workflow_office(connection, job['id'])
        return True

    def enable_film_sync(self, owner_id, company_id, plan_id):
        from ai_neo.film_mcp.config import require_legacy_film
        require_legacy_film()
        with self.connect() as c:
            c.execute('BEGIN IMMEDIATE')
            self._owned(c, owner_id, company_id)
            plan = c.execute('SELECT cancelled_at FROM studio_plans WHERE id=? AND company_id=?', (plan_id, company_id)).fetchone()
            if not plan:
                raise NotFound
            if plan['cancelled_at']:
                raise ValueError('Kế hoạch đã hủy. Tạo kế hoạch mới để tiếp tục.')
            c.execute('UPDATE studio_plans SET film_sync_enabled=1 WHERE id=?', (plan_id,))
            self._film_plan_changed(c, plan_id)
            for job in c.execute("SELECT * FROM workflow_jobs WHERE plan_id=? AND status='done'", (plan_id,)).fetchall():
                self._film_output_ready(c, job)
            c.execute("""UPDATE workflow_jobs SET status='queued',error_text='' WHERE plan_id=?
                AND node_key IN ('characters','environment','package','takes','master')
                AND status IN ('waiting_model','waiting_tool')""", (plan_id,))
            # Retry only calls that never reached a write, or existing job polls.
            c.execute("""UPDATE studio_film_operations SET status='queued',next_at=0 WHERE plan_id=?
                AND status IN ('waiting_connection','waiting_capability','waiting_project','waiting_review')""", (plan_id,))
            # Approval replay reads the exact immutable candidate or uses an atomic
            # script revision guard; it never re-generates paid media.
            c.execute("""UPDATE studio_film_operations SET status='queued',next_at=0 WHERE plan_id=?
                AND kind='sync_review' AND status IN ('error','uncertain')""", (plan_id,))

    def film_operations(self, owner_id, company_id):
        with self.connect() as c:
            self._owned(c, owner_id, company_id)
            return c.execute('SELECT * FROM studio_film_operations WHERE company_id=? ORDER BY rowid DESC', (company_id,)).fetchall()

    def retry_film_review(self, owner_id, company_id, job_id, revision):
        with self.connect() as c:
            c.execute('BEGIN IMMEDIATE')
            self._owned(c,owner_id,company_id)
            job=c.execute('SELECT * FROM workflow_jobs WHERE id=? AND company_id=?',(job_id,company_id)).fetchone()
            if not job:
                raise NotFound
            if job['input_revision']!=revision or job['status']!='done':
                raise ValueError('Chỉ đồng bộ quyết định của đúng phiên bản đã duyệt. Tải lại công việc.')
            plan=c.execute('SELECT * FROM studio_plans WHERE id=?',(job['plan_id'],)).fetchone()
            if not plan or not plan['film_sync_enabled']:
                raise ValueError('Bật đồng bộ Film Studio trong kế hoạch trước.')
            self._film_output_ready(c,job)
            c.execute("""UPDATE studio_film_operations SET status='queued',next_at=0,error_text=''
                WHERE job_id=? AND revision=? AND kind='sync_review' AND status NOT IN ('running','succeeded','superseded','cancelled')""",(job_id,revision))
