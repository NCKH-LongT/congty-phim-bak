"""Explicit, budgeted retry of one failed image while retaining prior exposure."""

import hashlib
import json
import math
from datetime import datetime, timezone
from ai_neo.errors import NotFound
from ai_neo.studio_pipeline.attempts import unlimited_attempts
from .protocol import FilmWait


def fingerprint(progress_json):
    return hashlib.sha256(progress_json.encode()).hexdigest()


def blocked_content(entry):
    details=entry.get('diagnostic') or {}
    reasons=[details.get('block_reason','')]+details.get('finish_reasons',[])
    return any('SAFETY' in r or 'PROHIBITED' in r or r in ('BLOCKLIST','RECITATION','IMAGE_RECITATION') for r in reasons)


class SceneryRecoveryMixin:
    def scenery_work(self,owner,company,job_id):
        with self.connect() as c:
            self._owned(c,owner,company)
            row=c.execute("""SELECT o.* FROM studio_film_operations o JOIN workflow_jobs j ON j.id=o.job_id
                WHERE j.id=? AND j.company_id=? AND j.node_key='environment' AND o.kind='media'
                AND o.revision=j.input_revision""",(job_id,company)).fetchone()
            if not row or json.loads(row['payload']).get('route')!='department_image':
                return None
            progress=json.loads(row['progress_json'])
            return dict(id=row['id'],status=row['status'],revision=row['revision'],digest=fingerprint(row['progress_json']),
                        progress=progress,reserved_usd=row['reserved_usd'],error=row['error_text'])

    def retry_scenery_image(self,owner,company,job_id,revision,code,digest,accept_cost):
        if not accept_cost:
            raise ValueError('Xác nhận giữ dự phòng chi phí lượt cũ và thêm ngân sách lượt mới trước khi tạo lại.')
        with self.connect() as c:
            c.execute('BEGIN IMMEDIATE')
            self._owned(c,owner,company)
            row=c.execute("""SELECT o.*,j.status AS job_status,p.max_attempts,p.film_sync_enabled
                FROM studio_film_operations o JOIN workflow_jobs j ON j.id=o.job_id JOIN studio_plans p ON p.id=o.plan_id
                WHERE j.id=? AND j.company_id=? AND j.node_key='environment' AND o.kind='media'
                AND o.revision=j.input_revision AND o.revision=?""",(job_id,company,revision)).fetchone()
            if not row:
                raise NotFound
            if (row['status'] not in ('uncertain','waiting_review','error') or row['job_status']!='waiting_tool'
                    or not row['film_sync_enabled'] or row['remote_job_id'] or row['actual_usd'] is not None
                    or fingerprint(row['progress_json'])!=digest or json.loads(row['payload']).get('route')!='department_image'):
                raise ValueError('Lượt ảnh đang chạy hoặc đã thay đổi. Mở lại kết quả trước khi tạo lại.')
            progress=json.loads(row['progress_json'])
            entry=next((e for e in progress.get('entries',[]) if e.get('code')==code),None)
            if not entry or entry.get('asset_id') or entry.get('state') not in ('generating','response_error'):
                raise ValueError('Chỉ tạo lại đúng ảnh lỗi chưa có file; các ảnh khác được giữ nguyên.')
            if blocked_content(entry):
                raise ValueError('Nhà cung cấp đã chặn nội dung. Sửa prompt/đầu vào và duyệt phiên bản mới; không gọi lặp prompt bị chặn.')
            attempt=len(entry.get('history',[]))+1
            if attempt>=row['max_attempts'] and not unlimited_attempts(c,company):
                raise ValueError('Đã hết lượt tạo ảnh cho phiên bản này. Xin thêm lượt hoặc tăng hạn mức trong kế hoạch.')
            extra=progress.get('image_unit_cost')
            if type(extra) not in (int,float) or not math.isfinite(extra) or extra<0 or row['reserved_usd'] is None:
                raise ValueError('Chưa có dự toán hợp lệ để giữ chi phí của cả hai lượt ảnh.')
            reserve=row['reserved_usd']+extra
            try:
                self._reserve_film_media(c,dict(row),'image',reserve,extend=True)
            except FilmWait as error:
                raise ValueError(str(error)) from error
            history=entry.setdefault('history',[])
            history.append({k:v for k,v in entry.items() if k!='history'} | dict(
                decision='retry_with_prior_reserve',decided_by=owner,at=datetime.now(timezone.utc).isoformat(),
                retained_estimate_usd=extra,previous_error=row['error_text'][:2000]))
            for key in ('response_file','response_sha256','diagnostic','error'):
                entry.pop(key,None)
            entry['state']='pending'
            progress['estimatedCostUsd']=reserve
            c.execute("""UPDATE studio_film_operations SET status='queued',progress_json=?,error_text='',next_at=0,
                         updated_at=CURRENT_TIMESTAMP WHERE id=?""",(json.dumps(progress,ensure_ascii=False),row['id']))
            message=f'Đã nhận yêu cầu tạo lại {code}; giữ dự phòng lượt cũ và cộng ${extra:g} cho lượt mới. Tổng dự phòng bộ ảnh ${reserve:g}; đây chưa phải phí đã xác minh.'
            c.execute('UPDATE workflow_jobs SET error_text=?,updated_at=CURRENT_TIMESTAMP WHERE id=?',(message,job_id))
            self._mail(c,company,self._studio_manager(c,company),'request_recovery','Quản lý theo dõi lượt tạo lại ảnh',message,job_id=job_id)
            self._sync_workflow_office(c,job_id)
