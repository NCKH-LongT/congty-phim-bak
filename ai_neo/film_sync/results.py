"""Commit synchronization receipts, project bindings and manager reports."""

import json
import math
import time
from uuid import uuid4
from .schema import LABELS


class FilmResultsMixin:
    def finish_film_operation(self, op, status, result=None, error='', *, project=None, remote_job_id=''):
        with self.connect() as c:
            c.execute('BEGIN IMMEDIATE')
            c.execute('DELETE FROM background_worker_slots WHERE id=?', (op['claim_token'],))
            row = c.execute("SELECT * FROM studio_film_operations WHERE id=? AND claim_token=? AND status='running'",
                            (op['id'], op['claim_token'])).fetchone()
            if not row:
                return
            actual = (result or {}).get('actualCostUsd')
            if type(actual) in (int, float) and math.isfinite(actual) and actual >= 0:
                c.execute('UPDATE studio_film_operations SET actual_usd=? WHERE id=?', (actual, op['id']))
            if project:
                plan = c.execute('SELECT film_project_id FROM studio_plans WHERE id=?', (op['plan_id'],)).fetchone()
                if plan[0] and plan[0] != project['projectId']:
                    raise ValueError('Kế hoạch đã gắn dự án khác; không đổi project tự động.')
                c.execute('UPDATE studio_plans SET film_project_id=?,film_project_name=? WHERE id=?',
                          (project['projectId'], project.get('name', op['title']), op['plan_id']))
                c.execute("UPDATE studio_film_operations SET next_at=0 WHERE plan_id=? AND status='waiting_project'", (op['plan_id'],))
            delay = 30 if status == 'polling' else 300
            c.execute('''UPDATE studio_film_operations SET status=?,result_json=?,error_text=?,remote_job_id=?,next_at=?,
                updated_at=CURRENT_TIMESTAMP WHERE id=?''', (status, json.dumps(result, ensure_ascii=False) if result is not None else row['result_json'],
                error[:2000], remote_job_id or row['remote_job_id'], int(time.time()) + delay, op['id']))
            if status == 'succeeded' and op['kind'] in ('sync_output', 'sync_review'):
                c.execute("UPDATE studio_film_operations SET next_at=0 WHERE plan_id=? AND status='waiting_project'", (op['plan_id'],))
            if status not in ('queued','polling','superseded') or status == 'polling' and error:
                self._film_report(c, op, row, status, error)
            if op['job_id'] and op['kind'] == 'media' and status != 'succeeded':
                c.execute("""UPDATE workflow_jobs SET error_text=?,updated_at=CURRENT_TIMESTAMP
                    WHERE id=? AND input_revision=? AND status='waiting_tool'""", (error or LABELS[status], op['job_id'], op['revision']))
                self._sync_workflow_office(c, op['job_id'])

    def _film_report(self, c, op, old, status, error):
        subject = f"Film Studio · {LABELS[status]}: {op['title']}"[:160]
        body = error or ('Film Studio đã xác nhận quyết định duyệt từ Liêm Studio. Không cần duyệt lại trên website Film Studio.'
                        if op['kind']=='sync_review' and status=='succeeded' else 'Film Studio đã xác nhận thao tác. Bản nháp/media vẫn theo quy trình kiểm duyệt.')
        report = json.dumps(dict(type='film_sync',state=status,label=LABELS[status],plan_id=op['plan_id']),ensure_ascii=False)
        if old['mail_id']:
            previous = c.execute('SELECT subject,body FROM office_mail WHERE id=?', (old['mail_id'],)).fetchone()
            if previous and (previous['subject'], previous['body']) != (subject, body):
                c.execute('UPDATE office_mail SET subject=?,body=?,report_json=?,is_read=0 WHERE id=?', (subject, body, report, old['mail_id']))
        else:
            manager = self._studio_manager(c, op['company_id'])
            mail = self._mail(c, op['company_id'], manager, 'request_recovery', subject, body,
                              report=json.loads(report), job_id=op['job_id'])
            c.execute('UPDATE studio_film_operations SET mail_id=? WHERE id=?', (mail, op['id']))

    def finish_film_mapping(self, op, result):
        # Mapping a working draft is not approval of a Film Studio script.
        # The video endpoint must separately check the current approved script and pinned assets.
        with self.connect() as c:
            c.execute('BEGIN IMMEDIATE')
            job = c.execute("SELECT * FROM workflow_jobs WHERE id=? AND input_revision=? AND status='waiting_tool'",
                            (op['job_id'], op['revision'])).fetchone()
            if not job:
                raise ValueError('Phiên bản ánh xạ đã thay đổi.')
            current = c.execute("SELECT payload FROM studio_film_operations WHERE id=? AND claim_token=? AND status='running'",
                                (op['id'],op['claim_token'])).fetchone()
            if not current:
                raise ValueError('Lượt ánh xạ đã mất quyền xử lý.')
            from ai_neo.iso.runtime import owner_review
            automatic = json.loads(current['payload']).get('packet', {}).get('auto_media_review') is True and not owner_review(c,job)
            text = ('Đã gắn ảnh đã duyệt vào bản làm việc Film Studio. ' +
                    ('Đã tự duyệt ánh xạ; quyết định đang được đồng bộ sang Film Studio.\n' if automatic else
                     'Duyệt tại đây sẽ đồng bộ duyệt kịch bản sang Film Studio trước khi tạo video.\n') +
                    json.dumps(result, ensure_ascii=False))
            c.execute('''INSERT INTO workflow_runs(id,job_id,step_id,agent_id,result_text,review_mode,review_decision,input_revision)
                VALUES(?,?,?,?,?,?,?,?)''', (str(uuid4()),job['id'],job['step_id'],job['agent_id'],text,
                  'auto' if automatic else 'manual','auto_passed' if automatic else 'pending',op['revision']))
            c.execute("UPDATE workflow_jobs SET status='review',review_snapshot=?,result_text=?,error_text='',discord_notified=0 WHERE id=?",
                      ('auto' if automatic else 'manual',text,job['id']))
            if automatic:
                self._pay_agent(c,job['company_id'],job['agent_id'],4,'Tự duyệt ánh xạ đã kiểm tra',job_id=job['id'])
                self._advance(c,job)
            self._sync_workflow_office(c, job['id'])
