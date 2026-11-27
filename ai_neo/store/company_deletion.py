"""Remove one tenant and its owned n8n resources while retaining admin audit metadata."""

import json
import hashlib
import shutil
import sqlite3
import time
from contextlib import closing
from uuid import UUID

from ai_neo.errors import NotFound


class CompanyHasActiveWork(ValueError):
    def __init__(self, company, work, changed=False):
        self.company = dict(company)
        self.work = work
        self.fingerprint = hashlib.sha256(json.dumps(work, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
        self.changed = changed
        super().__init__('Công ty còn công việc đang chạy; cần xem danh sách và xác nhận xóa.')


def _active_work(db, root, company_id):
    """Describe active and unreconciled work without exposing prompts or credentials."""
    checks = (
        ('Công việc workflow', "SELECT id,title AS label,status FROM workflow_jobs WHERE company_id=? AND status='running'", (company_id,)),
        ('Worker nền', "SELECT id,kind AS label,'running' AS status FROM background_worker_slots WHERE company_id=? AND expires_at>?", (company_id, int(time.time()))),
        ('Dựng video', "SELECT id,'Video' AS label,status FROM video_takes WHERE company_id=? AND status='rendering'", (company_id,)),
        ('Việc nhân sự', "SELECT t.id,t.title AS label,o.status FROM task_outputs o JOIN tasks t ON t.id=o.task_id WHERE t.company_id=? AND o.status='running'", (company_id,)),
        ('Phần shot', "SELECT p.shot_id || ':' || p.kind AS id,'Shot ' || s.number || ' · ' || p.kind AS label,p.status FROM shot_parts p JOIN shots s ON s.id=p.shot_id WHERE s.company_id=? AND p.status='running'", (company_id,)),
        ('Xuất video', "SELECT id,'Xuất timeline' AS label,status FROM timeline_exports WHERE company_id=? AND status='rendering'", (company_id,)),
        ('Cải tiến skill', "SELECT id,'Cải tiến skill' AS label,status FROM skill_improvements WHERE company_id=? AND status='running'", (company_id,)),
        ('Chat nhân sự', "SELECT c.request_id AS id,a.name AS label,c.status FROM agent_chat_requests c JOIN agents a ON a.id=c.agent_id WHERE c.company_id=? AND c.status IN ('pending','queued')", (company_id,)),
        ('Đồng bộ phim', "SELECT id,kind AS label,status FROM studio_film_operations WHERE company_id=? AND status IN ('running','polling','uncertain')", (company_id,)),
        ('Yêu cầu model', "SELECT r.id,j.title AS label,r.status FROM studio_requests r JOIN workflow_jobs j ON j.id=r.job_id WHERE j.company_id=? AND r.status IN ('running','uncertain')", (company_id,)),
        ('Credit phim đang giữ', "SELECT request_id AS id,step_key AS label,status FROM direct_film_charges WHERE company_id=? AND status='held'", (company_id,)),
        ('Credit ảnh đang giữ', "SELECT id,model AS label,status FROM billing_image_purchases WHERE company_id=? AND status IN ('held','sending','submitted','uncertain')", (company_id,)),
        ('Phát hành workflow', "SELECT revision_id AS id,'Revision ISO' AS label,phase AS status FROM iso_releases WHERE company_id=? AND phase IN ('queued','deploying','uncertain','reconciling')", (company_id,)),
        ('Sự kiện workflow', "SELECT e.id,'Sự kiện ISO' AS label,e.state AS status FROM iso_events e JOIN iso_releases r ON r.revision_id=e.revision_id WHERE r.company_id=? AND e.state='sending'", (company_id,)),
        ('Workflow custom', "SELECT id,'Lượt custom' AS label,state AS status FROM custom_workflow_runs WHERE company_id=? AND state IN ('dispatching','uncertain')", (company_id,)),
        ('Phát hành custom', "SELECT build_id AS id,'Workflow custom' AS label,state AS status FROM custom_workflow_releases WHERE company_id=? AND state IN ('preparing','uncertain')", (company_id,)),
        ('Workflow hệ thống', "SELECT company_id AS id,'Phát hành workflow hệ thống' AS label,state AS status FROM system_workflow_provisions WHERE company_id=? AND state IN ('provisioning','uncertain')", (company_id,)),
    )
    result = []
    for kind, query, params in checks:
        result.extend({'kind': kind, 'id': str(row['id']), 'label': str(row['label'] or ''), 'status': str(row['status'])}
                      for row in db.execute(query, params))
    for revision in db.execute('SELECT revision_id FROM workflow_vaults WHERE company_id=?', (company_id,)):
        vault_path = root / 'workflows' / company_id / revision['revision_id'] / 'workflow.sqlite3'
        if not vault_path.is_file():
            continue
        try:
            with closing(sqlite3.connect(vault_path.as_uri() + '?mode=ro', uri=True)) as vault:
                existing = {row[0] for row in vault.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                vault_checks = (
                    ('provider_requests', "SELECT id,step_key,state FROM provider_requests WHERE state IN ('sent','queued','running','uncertain')", 'Model phim'),
                    ('steps', "SELECT run_id,step_key,state FROM steps WHERE state IN ('running','uncertain')", 'Bước phim'),
                    ('transcription_jobs', "SELECT id,'Chuyển lời nói',state FROM transcription_jobs WHERE state='running'", 'Phụ đề'),
                    ('events', "SELECT id,'Sự kiện phim',state FROM events WHERE state='sending'", 'Sự kiện phim'),
                    ('film_questions', "SELECT id,'Câu hỏi phim',status FROM film_questions WHERE status IN ('running','uncertain')", 'Câu hỏi phim'),
                )
                for table, query, kind in vault_checks:
                    if table in existing:
                        result.extend({'kind': kind, 'id': str(row[0]), 'label': str(row[1]), 'status': str(row[2])}
                                      for row in vault.execute(query))
        except sqlite3.DatabaseError:
            result.append({'kind': 'Kho phim', 'id': revision['revision_id'], 'label': 'Không đọc được kho workflow', 'status': 'unknown'})
    return sorted(result, key=lambda row: (row['kind'], row['id'], row['status'], row['label']))


def _remove_remote(kind, resource_id, *, iso=False):
    from ai_neo.n8n import client

    missing = 'Không tìm thấy workflow hoặc credential trong n8n.'
    if kind == 'workflows':
        try:
            remote = client.fetch_workflow_data(resource_id, iso=iso)
        except ValueError as error:
            if str(error) == missing:
                return
            raise
        if remote.get('active') or remote.get('activeVersionId'):
            client.unpublish_workflow(resource_id, iso=iso)
    try:
        client.delete_resource(kind, resource_id, iso=iso)
    except ValueError as error:
        # A retry after partial cleanup must be able to finish the local delete.
        if str(error) != missing:
            raise


class CompanyDeletionMixin:
    def deleted_company_holds(self, admin_id):
        with self.connect() as db:
            self._require_admin(db, admin_id)
            return [dict(row) for row in db.execute('''SELECT * FROM deleted_company_pending_holds
                WHERE status='pending' ORDER BY created_at,id''')]

    def settle_deleted_company_hold(self, admin_id, hold_id, charged, reason):
        if not isinstance(charged, str) or not charged.isascii() or not charged.isdigit() or len(charged) > 16:
            raise ValueError('Số credit cần thu phải là số nguyên không âm.')
        if not isinstance(reason, str) or not 10 <= len(reason.strip()) <= 1000:
            raise ValueError('Ghi rõ bằng chứng đối soát từ 10 đến 1.000 ký tự.')
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            self._require_admin(db, admin_id)
            hold = db.execute("SELECT * FROM deleted_company_pending_holds WHERE id=? AND status='pending'", (hold_id,)).fetchone()
            if not hold or int(charged) > hold['credits']:
                raise ValueError('Khoản giữ không còn chờ hoặc số credit vượt khoản giữ.')
            amount = int(charged)
            self._credit_event(db, hold['user_id'], 'deleted-company-settle:' + hold_id, -amount, -hold['credits'],
                               'Đối soát công ty đã xóa · ' + reason.strip()[:200])
            db.execute("UPDATE deleted_company_pending_holds SET status='settled',resolution=?,settled_at=CURRENT_TIMESTAMP WHERE id=?",
                       (json.dumps({'actor': admin_id, 'charged': amount, 'reason': reason.strip()}, ensure_ascii=False), hold_id))
            db.execute('''INSERT INTO deleted_company_logs(company_ref,owner_ref,company_name,event,detail)
                VALUES(?,?,?,'company.hold_settled',?)''',
                (hold['company_ref'], hold['user_id'], hold['company_name'], f"{hold_id} · thu {amount}/{hold['credits']} credit"))

    def deleted_company_logs(self, admin_id, company_ref='', before=0, limit=100):
        with self.connect() as db:
            self._require_admin(db, admin_id)
            return db.execute('''SELECT id,company_ref,owner_ref,company_name,event,detail,created_at
                FROM deleted_company_logs
                WHERE (?='' OR company_ref=?) AND (?=0 OR id<?)
                ORDER BY id DESC LIMIT ?''',
                (company_ref, company_ref, before, before, min(max(int(limit), 1), 1000))).fetchall()

    def delete_company(self, actor_id, company_id, confirmation, *, confirm_active=''):
        try:
            if str(UUID(company_id)) != company_id:
                raise ValueError
        except (TypeError, ValueError, AttributeError):
            raise NotFound from None
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            company = db.execute('SELECT id,owner_id,name FROM companies WHERE id=?', (company_id,)).fetchone()
            actor = db.execute('SELECT role FROM users WHERE id=? AND is_active=1', (actor_id,)).fetchone()
            if not company or not actor or (actor_id != company['owner_id'] and actor['role'] != 'admin'):
                raise NotFound
            if confirmation != company['name']:
                raise ValueError('Nhập đúng tên công ty để xác nhận xóa.')
            work = _active_work(db, self.path.parent, company_id)
            if work:
                pending = CompanyHasActiveWork(company, work, changed=bool(confirm_active))
                if not confirm_active or confirm_active != pending.fingerprint:
                    raise pending

            managed = db.execute('''SELECT workflow_id,credential_id,run_credential_id
                FROM n8n_workflow_bindings WHERE company_id=? AND managed=1''', (company_id,)).fetchall()
            releases = db.execute('''SELECT revision_id,remote_id,credential_id
                FROM iso_releases WHERE company_id=?''', (company_id,)).fetchall()
            callbacks = db.execute('''SELECT c.remote_id FROM iso_callback_credentials c
                JOIN iso_releases r ON r.revision_id=c.revision_id WHERE r.company_id=?''',
                (company_id,)).fetchall()
            custom = db.execute('''SELECT workflow_id,callback_credential_id,run_credential_id
                FROM custom_workflow_releases WHERE company_id=?''', (company_id,)).fetchall()
            system = db.execute('''SELECT workflow_id,credential_id
                FROM system_workflow_provisions WHERE company_id=?''', (company_id,)).fetchall()
            db_asset_ids = [row[0] for row in db.execute(
                'SELECT id FROM character_assets WHERE company_id=?', (company_id,))]
            resources = {}
            for row in managed:
                for kind, value in (('workflows', row['workflow_id']),
                                    ('credentials', row['credential_id']),
                                    ('credentials', row['run_credential_id'])):
                    if value:
                        resources[(kind, value)] = False
            for row in releases:
                for kind, value in (('workflows', row['remote_id']),
                                    ('credentials', row['credential_id'])):
                    if value:
                        resources[(kind, value)] = True
            for row in callbacks:
                if row['remote_id']:
                    resources[('credentials', row['remote_id'])] = True
            for row in custom:
                for kind,value in (('workflows',row['workflow_id']),
                                   ('credentials',row['callback_credential_id']),
                                   ('credentials',row['run_credential_id'])):
                    if value:
                        resources[(kind,value)] = True
            for row in system:
                for kind,value in (('workflows',row['workflow_id']),('credentials',row['credential_id'])):
                    if value:
                        resources[(kind,value)] = False
            for (kind, resource_id), iso in sorted(resources.items(), key=lambda item: item[0][0] != 'workflows'):
                _remove_remote(kind, resource_id, iso=iso)

            name = company['name']
            owner_ref = company['owner_id']
            summary = {}
            tables = [row[0] for row in db.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
            tenant_tables = [table for table in tables if 'company_id' in
                             {column[1] for column in db.execute('PRAGMA table_info("' + table.replace('"', '""') + '")')}]
            for table in tenant_tables:
                quoted = '"' + table.replace('"', '""') + '"'
                count = db.execute(f'SELECT COUNT(*) FROM {quoted} WHERE company_id=?', (company_id,)).fetchone()[0]
                if count:
                    summary[table] = count

            def log(event, detail, created_at=None):
                db.execute('''INSERT INTO deleted_company_logs
                    (company_ref,owner_ref,company_name,event,detail,created_at)
                    VALUES(?,?,?,?,?,COALESCE(?,CURRENT_TIMESTAMP))''',
                    (company_id, owner_ref, name, event, detail, created_at))

            # Keep accounting evidence independently of the company being removed.
            # An in-flight provider may still charge after local deletion; the hold
            # stays in the user's account until an admin reconciles it.
            for row in db.execute("SELECT * FROM direct_film_charges WHERE company_id=? AND status='held'", (company_id,)).fetchall():
                details = {'request_id': row['request_id'], 'revision_id': row['revision_id'],
                           'run_id': row['run_id'], 'step_key': row['step_key'], 'reserved_usd': row['reserved_usd']}
                vault_path = self.path.parent / 'workflows' / company_id / row['revision_id'] / 'workflow.sqlite3'
                if vault_path.is_file():
                    try:
                        with closing(sqlite3.connect(vault_path.as_uri() + '?mode=ro', uri=True)) as vault:
                            receipt = vault.execute('SELECT provider,model,provider_job_id,state FROM provider_requests WHERE id=?',
                                                    (row['request_id'],)).fetchone()
                            if receipt:
                                details.update(dict(zip(('provider', 'model', 'provider_job_id', 'state'), receipt)))
                    except sqlite3.DatabaseError:
                        details['vault'] = 'unreadable'
                hold_id = 'direct:' + row['request_id']
                db.execute('''INSERT OR IGNORE INTO deleted_company_pending_holds
                    (id,user_id,company_ref,company_name,kind,credits,details) VALUES(?,?,?,?,?,?,?)''',
                    (hold_id, row['user_id'], company_id, name, 'direct_film', row['credits'], json.dumps(details, ensure_ascii=False)))
                log('company.pending_hold', f"{hold_id} · {row['credits']} credit cần đối soát")
            for row in db.execute("SELECT * FROM billing_image_purchases WHERE company_id=? AND status IN ('held','sending','submitted','uncertain')", (company_id,)).fetchall():
                details = {key: row[key] for key in ('id','project_id','model','remote_job_id','status')}
                hold_id = 'image:' + row['id']
                db.execute('''INSERT OR IGNORE INTO deleted_company_pending_holds
                    (id,user_id,company_ref,company_name,kind,credits,details) VALUES(?,?,?,?,?,?,?)''',
                    (hold_id, row['user_id'], company_id, name, 'image', row['credits'], json.dumps(details, ensure_ascii=False)))
                log('company.pending_hold', f"{hold_id} · {row['credits']} credit cần đối soát")

            for row in db.execute('SELECT action,created_at FROM iso_audit WHERE company_id=? ORDER BY id',
                                  (company_id,)).fetchall():
                log('iso.' + row['action'], '', row['created_at'])
            for row in db.execute('''SELECT action,decision,code,created_at FROM guardrail_events
                WHERE company_id=? ORDER BY created_at''', (company_id,)).fetchall():
                log('guardrail.' + row['action'], row['decision'] + ':' + row['code'], row['created_at'])
            for row in db.execute('''SELECT status,job_count,created_at FROM n8n_workflow_runs
                WHERE company_id=? ORDER BY created_at''', (company_id,)).fetchall():
                log('n8n.run', row['status'] + ' · ' + str(row['job_count']) + ' việc', row['created_at'])
            db.execute('''INSERT INTO deleted_company_logs
                (company_ref,owner_ref,company_name,event,detail,created_at)
                SELECT ?,?,?,'work.'||source||'.'||event,agent_name||' · '||status,created_at
                FROM agent_work_events WHERE company_id=? ORDER BY id''',
                (company_id, owner_ref, name, company_id))
            log('company.deleted', json.dumps({'actor_id': actor_id, 'rows': summary, 'n8n_resources': len(resources),
                                               'active_work': len(work)},
                                             ensure_ascii=False, sort_keys=True))

            db.execute('PRAGMA defer_foreign_keys=ON')
            for table in tenant_tables:
                quoted = '"' + table.replace('"', '""') + '"'
                db.execute(f'DELETE FROM {quoted} WHERE company_id=?', (company_id,))
            db.execute('DELETE FROM companies WHERE id=?', (company_id,))

        # Only fixed directories or UUID-derived filenames are removed.
        try:
            for folder in (self.path.parent / 'workflows' / company_id,
                           self.path.parent / 'artifacts' / company_id,
                           self.path.parent / 'videos' / company_id,
                           self.path.parent / 'exports' / company_id):
                if folder.is_symlink():
                    folder.unlink()
                elif folder.is_dir():
                    shutil.rmtree(folder)
            for asset_id in db_asset_ids:
                (self.path.parent / 'character-assets' / (asset_id + '.glb')).unlink(missing_ok=True)
        except OSError:
            with self.connect() as db:
                db.execute('''INSERT INTO deleted_company_logs
                    (company_ref,owner_ref,company_name,event,detail)
                    VALUES(?,?,?,?,?)''', (company_id, owner_ref, name, 'company.cleanup_failed',
                                           'Kiểm tra thư mục workflows, artifacts, videos, exports và character-assets.'))
            raise ValueError('Đã xóa công ty khỏi dữ liệu; admin cần dọn file còn sót theo nhật ký.') from None
