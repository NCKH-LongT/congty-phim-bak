"""Retry preflight failures or resume receipts without repeating image generation."""

import json


class FilmRetryMixin:
    def _retry_film_job(self, c, company_id, job_id):
        job = c.execute('SELECT * FROM workflow_jobs WHERE id=? AND company_id=?', (job_id, company_id)).fetchone()
        if not job or not job['plan_id']:
            return False
        op = c.execute("SELECT * FROM studio_film_operations WHERE job_id=? AND revision=? AND kind='media'",
                       (job_id, job['input_revision'])).fetchone()
        if not op:
            return False
        character_review = job['status'] == 'review' and json.loads(op['progress_json']).get('workflow') == 'characters_v2'
        if job['status'] not in ('waiting_tool', 'error', 'waiting_model', 'blocked_budget') and not character_review:
            raise ValueError('Công việc đang chạy, đã xong hoặc đang chờ duyệt. Không tạo lại lượt media này.')
        if op['status'] in ('running', 'succeeded', 'superseded', 'cancelled'):
            raise ValueError('Lượt media đang chạy hoặc đã kết thúc; hãy theo dõi kết quả hiện tại.')
        plan = c.execute('SELECT film_sync_enabled FROM studio_plans WHERE id=?', (job['plan_id'],)).fetchone()
        if not plan['film_sync_enabled']:
            raise ValueError('Bật đồng bộ Film Studio trong kế hoạch trước khi tiếp tục.')
        progress = json.loads(op['progress_json'])
        entries = progress.get('entries') or []
        from .characters import resumable_characters
        resumable = (json.loads(op['payload']).get('route') == 'department_image' and bool(entries)
                     and all(e.get('state') == 'pending' and not e.get('asset_id')
                             or e.get('state') == 'generated' and e.get('asset_id')
                             or e.get('state') in ('response_received','response_error') and e.get('response_file') for e in entries))
        if resumable:
            for entry in entries:
                if entry.get('state')=='response_error':
                    entry['state']='response_received'
            c.execute('UPDATE studio_film_operations SET progress_json=? WHERE id=?',(json.dumps(progress,ensure_ascii=False),op['id']))
        resumable = resumable or resumable_characters(progress)
        if op['remote_job_id']:
            status = 'polling'  # Read the existing provider job, never submit another.
            message = 'Đang kiểm tra kết quả của lượt Film Studio đã gửi.'
        elif (op['request_sent'] or op['status'] == 'uncertain' or progress) and not resumable:
            raise ValueError('Lượt trước đã gửi hoặc chưa rõ kết quả. Cần đối soát trước khi tạo ảnh lại để tránh tính phí trùng.')
        else:
            status = 'queued'
            message = ('Tiếp tục bộ ảnh từ tiến độ đã lưu; ảnh đã tạo sẽ được dùng lại.' if resumable else
                       'Đã yêu cầu làm lại; worker sẽ kiểm tra model, đầu vào, duyệt và ngân sách trước khi gọi công cụ.')
        c.execute("UPDATE studio_film_operations SET status=?,next_at=0,error_text='',updated_at=CURRENT_TIMESTAMP WHERE id=?",
                  (status, op['id']))
        c.execute("UPDATE workflow_jobs SET status='waiting_tool',error_text=?,updated_at=CURRENT_TIMESTAMP WHERE id=?",
                  (message, job_id))
        self._sync_workflow_office(c, job_id)
        return True
