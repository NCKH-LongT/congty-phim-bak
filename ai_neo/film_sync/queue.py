"""Durable outbox enqueueing, atomic claims and lease renewal."""

import json
import time
from uuid import uuid4
from ai_neo.resource_limits import resource_gate


class FilmQueueMixin:
    @staticmethod
    def _film_enqueue(connection, plan, kind, payload, *, job=None, run_id=None):
        revision = job['input_revision'] if job else plan['revision']
        key = f"{plan['id']}:{kind}:{run_id or (job['id'] if job else '')}:{revision if kind != 'create_project' else 0}"
        connection.execute('''INSERT OR IGNORE INTO studio_film_operations
            (id,company_id,plan_id,job_id,run_id,kind,revision,operation_key,payload)
            VALUES (?,?,?,?,?,?,?,?,?)''', (str(uuid4()), plan['company_id'], plan['id'],
            job['id'] if job else None, run_id, kind, revision, key, json.dumps(payload, ensure_ascii=False)))

    def claim_film_operation(self):
        now = int(time.time())
        with self.connect() as c:
            c.execute('BEGIN IMMEDIATE')
            # A worker crash must never silently repeat a paid or non-idempotent write.
            expired = c.execute("""SELECT o.*,p.title FROM studio_film_operations o
                JOIN studio_plans p ON p.id=o.plan_id WHERE o.status='running' AND o.next_at<?""", (now,)).fetchall()
            for old in expired:
                if old['kind'] == 'sync_review':
                    c.execute("UPDATE studio_film_operations SET status='queued',next_at=0 WHERE id=?", (old['id'],))
                    c.execute('DELETE FROM background_worker_slots WHERE id=?', (old['claim_token'],))
                    continue
                progress = json.loads(old['progress_json'])
                payload = json.loads(old['payload'])
                from .characters import resumable_characters
                catalog_pending = (payload.get('route') == 'department_image' and not progress
                    and c.execute('SELECT 1 FROM studio_catalog_drafts WHERE op_id=?', (old['id'],)).fetchone()
                    and not c.execute("SELECT 1 FROM studio_requests WHERE job_id=? AND revision=? AND status IN ('running','uncertain')",
                                      (old['job_id'],old['revision'])).fetchone())
                if (old['kind'] == 'media' and (catalog_pending or resumable_characters(progress) or payload.get('route') == 'department_image'
                        and progress.get('entries') and all(e.get('state') in ('pending', 'generated', 'response_received') for e in progress['entries']))):
                    # Only upload saved bytes / start items explicitly still pending.
                    c.execute("UPDATE studio_film_operations SET status='queued',next_at=0 WHERE id=?", (old['id'],))
                    c.execute('DELETE FROM background_worker_slots WHERE id=?', (old['claim_token'],))
                    continue
                message = 'Worker bị gián đoạn; cần kiểm tra kết quả Film Studio trước khi gửi lại.'
                c.execute("UPDATE studio_film_operations SET status='uncertain',error_text=? WHERE id=?", (message, old['id']))
                c.execute('DELETE FROM background_worker_slots WHERE id=?', (old['claim_token'],))
                self._film_report(c, old, old, 'uncertain', message)
            row = c.execute(f'''SELECT o.*,p.film_project_id,p.film_project_name,p.title,p.budgets,p.revision AS plan_revision,c.owner_id
                FROM studio_film_operations o JOIN studio_plans p ON p.id=o.plan_id JOIN companies c ON c.id=o.company_id
                WHERE p.film_sync_enabled=1 AND o.status IN ('queued','polling','waiting_connection','waiting_capability','waiting_project','waiting_review')
                AND o.next_at<=? AND EXISTS(SELECT 1 FROM users u WHERE u.id=c.owner_id AND u.is_active=1)
                AND (o.status<>'waiting_connection' OR EXISTS(SELECT 1 FROM film_connections fc
                    WHERE fc.company_id=o.company_id AND fc.auth_error='' AND fc.access_token<>''))
                AND (o.remote_job_id<>'' OR o.kind='sync_review' AND {resource_gate('o.company_id', job=False)} OR {resource_gate('o.company_id')})
                AND NOT EXISTS(SELECT 1 FROM studio_film_operations busy WHERE busy.plan_id=o.plan_id AND busy.status='running')
                AND (o.kind<>'sync_review' OR EXISTS (SELECT 1 FROM studio_film_operations artifact
                    WHERE artifact.job_id=o.job_id AND artifact.run_id=o.run_id AND artifact.kind='sync_output' AND artifact.status='succeeded'))
                ORDER BY CASE WHEN o.kind='create_project' THEN 0 ELSE 1 END,o.rowid LIMIT 1''', (now,)).fetchone()
            if not row:
                return None
            job = c.execute('SELECT * FROM workflow_jobs WHERE id=?', (row['job_id'],)).fetchone() if row['job_id'] else None
            if (job and (job['input_revision'] != row['revision'] or job['status'] in ('rejected','archived','cancelled'))
                    or row['kind'] == 'sync_plan' and row['revision'] != row['plan_revision']):
                c.execute("UPDATE studio_film_operations SET status='superseded' WHERE id=?", (row['id'],))
                return None
            claim = str(uuid4())
            c.execute("""UPDATE studio_film_operations SET status='running',claim_token=?,next_at=?,attempts=attempts+1,
                updated_at=CURRENT_TIMESTAMP WHERE id=?""", (claim, now + 600, row['id']))
            # Occupy a background worker slot in the same transaction as the claim.
            if row['kind'] != 'media':
                c.execute('INSERT INTO background_worker_slots VALUES (?,?,?,?)', (claim, row['company_id'], 'film_sync', now + 600))
            return dict(row) | {'claim_token': claim, 'payload': json.loads(row['payload'])}

    def renew_film_claim(self, op):
        with self.connect() as c:
            until = int(time.time()) + 600
            updated = c.execute("UPDATE studio_film_operations SET next_at=? WHERE id=? AND claim_token=? AND status='running'",
                                (until, op['id'], op['claim_token']))
            if updated.rowcount != 1:
                raise ValueError('Lượt đồng bộ đã mất quyền xử lý; cần kiểm tra trước khi tiếp tục.')
            c.execute('UPDATE background_worker_slots SET expires_at=? WHERE id=?', (until, op['claim_token']))
