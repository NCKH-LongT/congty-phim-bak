"""Persist catalog drafts and owner/manager decisions independently of PNG jobs."""

import json
from ai_neo.errors import NotFound


SCHEMA = '''
CREATE TABLE IF NOT EXISTS studio_catalog_drafts (
 op_id TEXT PRIMARY KEY REFERENCES studio_film_operations(id) ON DELETE CASCADE,
 document TEXT NOT NULL, digest TEXT NOT NULL, entries_json TEXT NOT NULL,
 remote_job_id TEXT NOT NULL DEFAULT '', state TEXT NOT NULL DEFAULT 'prepared',
 reviewer TEXT NOT NULL DEFAULT 'inherit', decision_actor TEXT NOT NULL DEFAULT '',
 feedback TEXT NOT NULL DEFAULT '', qc_json TEXT NOT NULL DEFAULT '{}',
 mail_id TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
'''


class CatalogStoreMixin:
    def catalog_work(self, owner, company, job_id):
        with self.connect() as c:
            self._owned(c, owner, company)
            return c.execute('''SELECT d.*,o.revision FROM studio_catalog_drafts d
                JOIN studio_film_operations o ON o.id=d.op_id JOIN workflow_jobs j ON j.id=o.job_id
                WHERE j.id=? AND j.company_id=? AND o.revision=j.input_revision''', (job_id, company)).fetchone()

    def decide_catalog(self, owner, company, job_id, revision, digest, decision, feedback=''):
        if decision not in ('approve', 'manager', 'reject') or len(feedback) > 2000:
            raise ValueError('Quyết định danh mục không hợp lệ.')
        with self.connect() as c:
            c.execute('BEGIN IMMEDIATE')
            self._owned(c, owner, company)
            row = c.execute('''SELECT d.*,o.status,o.revision,j.input_revision,j.status AS job_status
                FROM studio_catalog_drafts d JOIN studio_film_operations o ON o.id=d.op_id
                JOIN workflow_jobs j ON j.id=o.job_id WHERE j.id=? AND j.company_id=? AND o.revision=?''',
                (job_id,company,revision)).fetchone()
            if not row:
                raise NotFound
            if (row['revision'] != row['input_revision'] or row['digest'] != digest
                    or row['status'] not in ('queued','waiting_review','waiting_capability','waiting_connection','error')
                    or row['job_status'] != 'waiting_tool' or row['state'] not in ('prepared','review','needs_user')):
                raise ValueError('Danh mục đang xử lý hoặc phiên bản đã thay đổi. Tải lại trước khi duyệt.')
            if decision == 'reject' and not feedback.strip():
                raise ValueError('Ghi lý do từ chối; quản lý sẽ giữ lại để sửa đầu vào.')
            state = 'approving' if decision == 'approve' else 'rejected' if decision == 'reject' else 'review'
            reviewer = 'manager' if decision == 'manager' else 'user'
            c.execute('UPDATE studio_catalog_drafts SET state=?,reviewer=?,decision_actor=?,feedback=? WHERE op_id=?',
                      (state,reviewer,'user:'+owner,feedback,row['op_id']))
            c.execute("UPDATE studio_film_operations SET status='queued',next_at=0,error_text='' WHERE id=?", (row['op_id'],))
            self._mail(c, company, self._studio_manager(c, company), 'request_recovery',
                       'Đã nhận quyết định danh mục bối cảnh/đạo cụ',
                       f'Quyết định: {decision}. {feedback}', job_id=job_id)

    def catalog_report(self, op, message):
        with self.connect() as c:
            row = c.execute('SELECT mail_id FROM studio_catalog_drafts WHERE op_id=?', (op['id'],)).fetchone()
            report = dict(type='film_sync',state='catalog',label='Danh mục bối cảnh / đạo cụ',plan_id=op['plan_id'])
            if row and row['mail_id']:
                c.execute('UPDATE office_mail SET body=?,report_json=?,is_read=0 WHERE id=? AND body<>?',
                          (message,json.dumps(report,ensure_ascii=False),row['mail_id'],message))
            elif row:
                mail = self._mail(c, op['company_id'], self._studio_manager(c, op['company_id']), 'request_recovery',
                                  'Quản lý xử lý danh mục bối cảnh / đạo cụ',message,report=report,job_id=op['job_id'])
                c.execute('UPDATE studio_catalog_drafts SET mail_id=? WHERE op_id=?', (mail,op['id']))
