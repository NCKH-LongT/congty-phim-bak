"""Repair saved handoffs without extra tokens, or queue one bounded model retry."""

import json

from .contracts import NODE_MAP
from .handoff import normalize_handoff, parse_handoff
from .questions import remove_answered_questions


SCHEMA = '''CREATE TABLE IF NOT EXISTS studio_output_repairs (
 request_id TEXT PRIMARY KEY REFERENCES studio_requests(id) ON DELETE CASCADE,
 job_id TEXT NOT NULL REFERENCES workflow_jobs(id) ON DELETE CASCADE,
 revision INTEGER NOT NULL, state TEXT NOT NULL, detail TEXT NOT NULL,
 corrected_text TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);'''


class StudioOutputRepairMixin:
    def accept_studio_output(self, job, result):
        with self.connect() as c:
            names = [r[0] for r in c.execute('''SELECT DISTINCT a.name FROM studio_dependencies d
                JOIN workflow_jobs j ON j.id=d.job_id JOIN agents a ON a.id=j.agent_id
                WHERE d.requires_id=? ORDER BY a.name''', (job['id'],))]
        try:
            corrected, changes = normalize_handoff(result, job, ', '.join(names) or 'Người dùng')
        except ValueError as error:
            self._repair_output_failed(job, str(error))
            return
        corrected_packet, removed = remove_answered_questions(json.loads(corrected),
            job.get('packet', {}).get('user_guidance', []))
        if removed:
            if not corrected_packet['missing'] and corrected_packet.get('next_recipient') == 'Người dùng':
                corrected_packet['next_recipient'] = ', '.join(names) or 'Quản lý duyệt'
            corrected = json.dumps(corrected_packet, ensure_ascii=False)
            changes.append(f'{removed} câu hỏi đã được trả lời')
        packet = parse_handoff(corrected, job)
        if changes:
            self._record_output_repair(job, 'normalized', 'Đã bổ sung/chuẩn hóa: ' + ', '.join(changes), corrected)
        if NODE_MAP[job['node_key']][5] != 'text':
            self.finish_studio_preparation(job, corrected)
        elif packet['missing']:
            self.wait_for_studio_input(job, corrected)
        else:
            self.finish_workflow_job(job['id'], corrected)
        with self.connect() as c:
            previous = c.execute("SELECT request_id FROM studio_output_repairs WHERE job_id=? AND revision=? AND state IN ('retry_queued','retry_blocked')",
                                 (job['id'], job['input_revision'])).fetchall()
            for row in previous:
                c.execute("UPDATE studio_output_repairs SET state='recovered' WHERE request_id=?", (row[0],))
                self._output_repair_mail(c, job, 'Nhân viên đã sửa phiếu bàn giao',
                                         'Đầu ra đã hợp lệ. Kết quả tiếp tục theo chế độ duyệt của công việc.')

    def _output_repair_mail(self, c, job, title, detail):
        manager = self._studio_manager(c, job['company_id'])
        self._mail(c, job['company_id'], manager, 'request_recovery', f"{title}: {job['title']}"[:160],
                   detail, report=dict(type='output_repair', label=title, job_id=job['id']), job_id=job['id'])

    def _record_output_repair(self, job, state, detail, corrected=''):
        with self.connect() as c:
            c.execute('BEGIN IMMEDIATE')
            saved = c.execute('''INSERT OR IGNORE INTO studio_output_repairs
                (request_id,job_id,revision,state,detail,corrected_text) VALUES (?,?,?,?,?,?)''',
                (job['request_id'], job['id'], job['input_revision'], state, detail, corrected))
            if saved.rowcount:
                self._output_repair_mail(c, job, 'Nhân viên tự sửa phiếu bàn giao',
                    detail + '. Dùng dữ liệu công việc đã có, không gọi thêm model; giữ nguyên phản hồi gốc và chi phí.')

    def _repair_output_failed(self, job, error):
        with self.connect() as c:
            c.execute('BEGIN IMMEDIATE')
            current = c.execute("SELECT * FROM workflow_jobs WHERE id=? AND input_revision=? AND status='running'",
                                (job['id'], job['input_revision'])).fetchone()
            request = c.execute('SELECT * FROM studio_requests WHERE id=? AND status=\'succeeded\'',
                                (job['request_id'],)).fetchone()
            if not current or not request:
                return
            if c.execute('SELECT 1 FROM studio_output_repairs WHERE request_id=?', (job['request_id'],)).fetchone():
                return
            attempted = c.execute("SELECT 1 FROM studio_output_repairs WHERE job_id=? AND revision=? AND state IN ('retry_queued','retry_blocked','recovered','needs_manager')",
                                  (job['id'], job['input_revision'])).fetchone()
            uncertain = c.execute("SELECT 1 FROM studio_requests WHERE job_id=? AND status='uncertain'", (job['id'],)).fetchone()
            retry = not attempted and not uncertain
            state = 'retry_queued' if retry else 'needs_manager'
            c.execute('''INSERT INTO studio_output_repairs(request_id,job_id,revision,state,detail)
                         VALUES(?,?,?,?,?)''', (job['request_id'], job['id'], job['input_revision'], state, error))
            detail = ('Nhân viên đang tự sửa phiếu bàn giao một lần. Lượt mới vẫn kiểm tra ngân sách, số lần thử và tài nguyên. '
                      if retry else 'Nhân viên chưa sửa được phiếu sau lần tự sửa. Đã chuyển quản lý kiểm tra; không lặp gọi model. ')
            c.execute('''UPDATE workflow_jobs SET status=?,error_text=?,budget_block_reason=?,updated_at=CURRENT_TIMESTAMP WHERE id=?''',
                      ('queued' if retry else 'error', detail + error, '' if retry else 'output_repair', job['id']))
            self._output_repair_mail(c, job, 'Đang tự sửa phiếu' if retry else 'Quản lý cần kiểm tra phiếu', detail + error)
            self._sync_workflow_office(c, job['id'])

    def recover_studio_output_once(self):
        """Recover an existing failed handoff once, using its recorded response."""
        with self.connect() as c:
            c.execute('BEGIN IMMEDIATE')
            row = c.execute('''SELECT j.*,q.id AS request_id,q.response_text FROM workflow_jobs j
                JOIN studio_requests q ON q.job_id=j.id AND q.revision=j.input_revision
                JOIN companies company ON company.id=j.company_id JOIN users u ON u.id=company.owner_id
                WHERE j.status='error' AND j.plan_id IS NOT NULL AND u.is_active=1 AND q.status='succeeded'
                AND q.finish_reason NOT IN ('length','max_tokens','max_output_tokens','incomplete','content_filter')
                AND (j.error_text LIKE 'Phiếu đầu ra thiếu%' OR j.error_text LIKE 'Model trả JSON không hợp lệ%'
                     OR j.error_text LIKE 'Worker khởi động lại;%')
                AND NOT EXISTS(SELECT 1 FROM studio_output_repairs r WHERE r.request_id=q.id AND r.state<>'normalized')
                AND NOT EXISTS(SELECT 1 FROM studio_requests newer WHERE newer.job_id=j.id AND newer.attempt>q.attempt AND newer.revision=q.revision)
                AND NOT EXISTS(SELECT 1 FROM studio_requests unsafe WHERE unsafe.job_id=j.id AND unsafe.status IN ('running','uncertain'))
                LIMIT 1''').fetchone()
            if not row:
                return False
            job = dict(row)
            c.execute("UPDATE workflow_jobs SET status='running',updated_at=CURRENT_TIMESTAMP WHERE id=?", (job['id'],))
        self.accept_studio_output(job, job['response_text'])
        return True

    def output_repair_context(self, connection, job):
        row = connection.execute('''SELECT r.detail,q.response_text FROM studio_output_repairs r
            JOIN studio_requests q ON q.id=r.request_id
            WHERE r.job_id=? AND r.revision=? AND r.state IN ('retry_queued','retry_blocked') ORDER BY q.attempt DESC LIMIT 1''',
            (job['id'], job['input_revision'])).fetchone()
        return dict(error=row['detail'], previous_response=row['response_text'][:20000]) if row else None

    def _report_output_repair_gate(self, connection, job, reason):
        changed = connection.execute("""UPDATE studio_output_repairs SET state='retry_blocked'
            WHERE job_id=? AND revision=? AND state='retry_queued'""", (job['id'], job['input_revision']))
        if changed.rowcount:
            self._output_repair_mail(connection, job, 'Lượt tự sửa đang chờ hạn mức', reason)
