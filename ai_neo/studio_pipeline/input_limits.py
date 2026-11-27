"""Reviewable, request-specific input limits for Film Studio text work."""

import hashlib
import json

from ai_neo.errors import NotFound


DEFAULT_INPUT_BYTES = 79_000
MAX_INPUT_BYTES = 256_000


class InputReviewRequired(ValueError):
    """The model request was stopped locally before any network I/O."""


def input_fingerprint(system, prompt, model_id):
    return hashlib.sha256((model_id + '\0' + system + '\0' + prompt).encode('utf-8')).hexdigest()


def input_breakdown(job, skill, system, prompt):
    """Only byte counts are persisted; never store the prompt or skill in review rows."""
    packet = job.get('packet') or {}
    parts = {
        'system': len(system.encode('utf-8')),
        'department_skill': len(skill.encode('utf-8')),
        'brief': len((job.get('brief') or '').encode('utf-8')),
        'approved_inputs': sum(len((item.get('result_text') or '').encode('utf-8')) for item in packet.get('inputs', [])),
        'clarifications': len(json.dumps(packet.get('clarifications', []), ensure_ascii=False).encode('utf-8')),
        'output_repair': len(json.dumps(packet.get('output_repair', {}), ensure_ascii=False).encode('utf-8')),
        'other_prompt': 0,
    }
    # The packet may contain fields beyond these categories and JSON escaping adds bytes.
    parts['other_prompt'] = max(0, len(prompt.encode('utf-8')) - sum(value for key, value in parts.items() if key != 'system'))
    return parts


class StudioInputLimitsMixin:
    def studio_input_limit(self, job, fingerprint):
        with self.connect() as connection:
            row = connection.execute('''SELECT approved_bytes FROM studio_input_reviews
                WHERE job_id=? AND revision=? AND model_id=? AND fingerprint=? AND status='approved' ''',
                (job['id'], job['input_revision'], job['model_id'], fingerprint)).fetchone()
        return min(MAX_INPUT_BYTES, row['approved_bytes']) if row else DEFAULT_INPUT_BYTES

    def studio_input_review_required(self, job, size, fingerprint, breakdown):
        """Release reservation, stop retries and request a bounded decision atomically."""
        with self.connect() as connection:
            connection.execute('BEGIN IMMEDIATE')
            request = connection.execute("SELECT id FROM studio_requests WHERE id=? AND job_id=? AND status='running'",
                                         (job['request_id'], job['id'])).fetchone()
            if not request:
                return
            connection.execute('''UPDATE studio_requests SET status='not_sent',actual_usd=0,
                failure_kind='input_limit',recovery_state='closed',retry_at='',error_text=? WHERE id=?''',
                (f'Gói đầu vào {size:,} byte vượt trần {DEFAULT_INPUT_BYTES:,} byte; chưa gọi model.', job['request_id']))
            status = 'pending' if size <= MAX_INPUT_BYTES else 'rejected'
            connection.execute('''INSERT INTO studio_input_reviews
                (job_id,revision,model_id,fingerprint,request_id,required_bytes,breakdown,status)
                VALUES (?,?,?,?,?,?,?,?) ON CONFLICT(job_id,revision) DO UPDATE SET
                model_id=excluded.model_id,fingerprint=excluded.fingerprint,request_id=excluded.request_id,
                required_bytes=excluded.required_bytes,breakdown=excluded.breakdown,status=excluded.status,
                approved_bytes=NULL,decided_by=NULL,decision_note='',decided_at=NULL''',
                (job['id'], job['input_revision'], job['model_id'], fingerprint, job['request_id'],
                 size, json.dumps(breakdown, ensure_ascii=False), status))
            message = (f'Đầu vào {size:,} byte vượt trần {DEFAULT_INPUT_BYTES:,} byte. '
                       + ('Chờ quản lý duyệt mở rộng trong trần an toàn.' if status == 'pending' else
                          f'Vượt trần cứng {MAX_INPUT_BYTES:,} byte; cần rút gọn đầu vào.'))
            connection.execute('''UPDATE workflow_jobs SET status='blocked_budget',budget_block_reason=?,
                error_text=?,updated_at=CURRENT_TIMESTAMP WHERE id=? AND input_revision=?''',
                ('input_review' if status == 'pending' else 'input_rejected',
                 message, job['id'], job['input_revision']))
            manager = self._studio_manager(connection, job['company_id'])
            if manager:
                self._mail(connection, job['company_id'], manager, 'request_recovery',
                           'Kiểm tra giới hạn đầu vào: ' + job['title'][:100],
                           message + ' Mở công việc để xem thống kê từng phần; chủ studio hoặc admin quyết định.',
                           job_id=job['id'])
            self._sync_workflow_office(connection, job['id'])

    def studio_input_review(self, owner_id, company_id, job_id):
        with self.connect() as connection:
            self._owned(connection, owner_id, company_id)
            row = connection.execute('''SELECT r.* FROM studio_input_reviews r JOIN workflow_jobs j ON j.id=r.job_id
                WHERE r.job_id=? AND j.company_id=? AND r.revision=j.input_revision''',
                (job_id, company_id)).fetchone()
            return dict(row) if row else None

    def admin_studio_input_reviews(self, admin_id):
        with self.connect() as connection:
            self._require_admin(connection, admin_id)
            return connection.execute('''SELECT r.*,j.title,j.company_id,c.name AS company_name,
                m.model_name
                FROM studio_input_reviews r JOIN workflow_jobs j ON j.id=r.job_id
                JOIN companies c ON c.id=j.company_id
                LEFT JOIN model_connections m ON m.id=r.model_id
                WHERE r.status='pending' AND r.revision=j.input_revision
                ORDER BY r.rowid DESC''').fetchall()

    def decide_studio_input_review(self, owner_id, company_id, job_id, revision, fingerprint, decision, note=''):
        """Only the company owner or an active admin decides via an authenticated route."""
        if decision not in ('approved', 'rejected') or len(note) > 2000:
            raise ValueError('Quyết định hoặc ghi chú chưa hợp lệ.')
        with self.connect() as connection:
            connection.execute('BEGIN IMMEDIATE')
            row = connection.execute('''SELECT r.*,j.status AS job_status,j.input_revision,c.owner_id
                FROM studio_input_reviews r JOIN workflow_jobs j ON j.id=r.job_id
                JOIN companies c ON c.id=j.company_id WHERE r.job_id=? AND j.company_id=?''',
                (job_id, company_id)).fetchone()
            if not row:
                raise NotFound
            if row['owner_id'] != owner_id:
                self._require_admin(connection, owner_id)
            if (row['status'] != 'pending' or row['revision'] != revision or
                    row['input_revision'] != revision or row['fingerprint'] != fingerprint or
                    row['job_status'] != 'blocked_budget'):
                raise ValueError('Yêu cầu đã thay đổi; tải lại công việc trước khi quyết định.')
            if decision == 'approved' and row['required_bytes'] > MAX_INPUT_BYTES:
                raise ValueError('Đầu vào vượt trần cứng; cần rút gọn.')
            connection.execute('''UPDATE studio_input_reviews SET status=?,approved_bytes=?,decided_by=?,
                decision_note=?,decided_at=CURRENT_TIMESTAMP WHERE job_id=? AND revision=?''',
                (decision, row['required_bytes'] if decision == 'approved' else None,
                 owner_id, note.strip(), job_id, revision))
            connection.execute('''UPDATE workflow_jobs SET status=?,budget_block_reason=?,error_text=?,
                updated_at=CURRENT_TIMESTAMP WHERE id=?''',
                ('queued' if decision == 'approved' else 'blocked_budget',
                 '' if decision == 'approved' else 'input_rejected',
                 '' if decision == 'approved' else 'Quản lý không duyệt mở rộng. Rút gọn đầu vào hoặc tạo phiên bản mới.', job_id))
            self._sync_workflow_office(connection, job_id)
