"""Manager selection of an image model before any generation has been sent."""

import json
import math
from uuid import uuid4

from ai_neo.workers.images import (
    GEMINI_IMAGE_MODEL, GEMINI_IMAGE_RESERVE, is_google_image_endpoint, validate_image_model,
)
from ai_neo.workers.models import model_token
from .protocol import FilmWait


SCHEMA = '''
CREATE TABLE IF NOT EXISTS studio_image_model_switches (
 op_id TEXT PRIMARY KEY REFERENCES studio_film_operations(id) ON DELETE CASCADE,
 source_model_id TEXT, target_model_id TEXT NOT NULL REFERENCES model_connections(id),
 source_model_name TEXT NOT NULL, target_model_name TEXT NOT NULL,
 manager_agent_id TEXT, reason TEXT NOT NULL, image_unit_cost REAL NOT NULL,
 created_connection INTEGER NOT NULL, mail_id TEXT NOT NULL,
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
'''


def usable_image(model):
    """Check local configuration only; this never probes a paid API."""
    try:
        validate_image_model(model)
        token = model_token(model)
        if is_google_image_endpoint(model['base_url']) and not token:
            return False
        cost = model.get('image_unit_cost')
        return (cost is not None and math.isfinite(cost) and 0 <= cost <= 10000
                and (not is_google_image_endpoint(model['base_url']) or cost > 0))
    except (ValueError, RuntimeError):
        return False


def default_gemini_connection(c, company, source):
    """Keep the text connection intact; reuse its own official Google credential."""
    if not source or not is_google_image_endpoint(source['base_url']):
        return None
    candidate = dict(source, modality='image', model_name=GEMINI_IMAGE_MODEL,
                     image_unit_cost=GEMINI_IMAGE_RESERVE)
    # Also validates the source URL before copying a credential to Google's API.
    if not usable_image(candidate):
        return None
    model_id = str(uuid4())
    c.execute('''INSERT INTO model_connections
        (id,company_id,name,base_url,model_name,modality,api_key,secret_env,image_unit_cost)
        VALUES(?,?,?,?,?,'image',?,?,?)''',
        (model_id,company,'Gemini tạo ảnh · quản lý thiết lập',
         'https://generativelanguage.googleapis.com/v1beta',GEMINI_IMAGE_MODEL,
         source['api_key'],source['secret_env'],GEMINI_IMAGE_RESERVE))
    return dict(c.execute('SELECT * FROM model_connections WHERE id=?', (model_id,)).fetchone())


class ImageRecoveryMixin:
    def scenery_model(self, op):
        with self.connect() as c:
            c.execute('BEGIN IMMEDIATE')
            current = c.execute('''SELECT o.* FROM studio_film_operations o
                JOIN workflow_jobs j ON j.id=o.job_id
                WHERE o.id=? AND o.company_id=? AND o.claim_token=? AND o.status='running'
                AND o.kind='media' AND j.node_key='environment' AND j.company_id=o.company_id
                AND o.revision=j.input_revision AND j.status='waiting_tool' ''',
                (op['id'],op['company_id'],op['claim_token'])).fetchone()
            if not current or json.loads(current['payload']).get('route') != 'department_image':
                raise ValueError('Lượt tạo ảnh không còn quyền xử lý; chưa đổi model.')
            assignment = c.execute('''SELECT d.model_id,a.id AS agent_id,d.id AS department_id
                FROM workflow_jobs j JOIN agents a ON a.id=j.agent_id
                JOIN roles r ON r.id=a.role_id JOIN departments d ON d.id=r.department_id
                WHERE j.id=? AND a.company_id=? AND d.company_id=?''',
                (current['job_id'],op['company_id'],op['company_id'])).fetchone()
            if not assignment:
                raise FilmWait('Cần nhân viên và phòng ban hợp lệ để quản lý phân model ảnh.', 'waiting_review')
            switch = c.execute('SELECT * FROM studio_image_model_switches WHERE op_id=?', (op['id'],)).fetchone()
            model_id = switch['target_model_id'] if switch else assignment['model_id']
            row = c.execute('''SELECT m.*,mc.requires_key AS catalog_requires_key FROM model_connections m
                LEFT JOIN model_catalog mc ON mc.id=m.catalog_id WHERE m.id=? AND m.company_id=?''',
                            (model_id,op['company_id'])).fetchone()
            model = dict(row) if row else None
            if model and not model['enabled']:
                raise FilmWait('Model ảnh đã tắt. Kích hoạt lại trong Model & nhân sự để tiếp tục.', 'waiting_review')
            # A saved batch is pinned. Never switch a sent/uncertain call to another model.
            started = (json.loads(current['progress_json']) or current['request_sent'] or current['remote_job_id']
                       or current['reserved_usd'] is not None or op['status'] == 'uncertain')
            if switch or started:
                return dict(model, agent_id=assignment['agent_id'], department_id=assignment['department_id']) if model else None
            try:
                if not model:
                    raise ValueError('Chưa gán model tạo ảnh cho phòng Mỹ thuật.')
                validate_image_model(model)
            except ValueError as error:
                reason = str(error)
            else:
                return dict(model, agent_id=assignment['agent_id'], department_id=assignment['department_id'])

            manager = self._studio_manager(c, op['company_id'])
            if not manager:
                raise FilmWait(reason + ' Cần quản lý đang hoạt động để phân model thay thế.', 'waiting_review')
            candidates = [dict(r) for r in c.execute('''SELECT * FROM model_connections
                WHERE company_id=? AND enabled=1 AND modality='image'
                ORDER BY CASE WHEN model_name=? THEN 0 ELSE 1 END,image_unit_cost,rowid''',
                (op['company_id'],GEMINI_IMAGE_MODEL))]
            target = next((item for item in candidates if usable_image(item)), None)
            created = target is None
            if target is None:
                target = default_gemini_connection(c, op['company_id'], model)
            if target is None:
                raise FilmWait(reason + ' Quản lý chưa tìm được model ảnh có key và đơn giá trong công ty. '
                               'Bổ sung tại Model & nhân sự; hệ thống sẽ kiểm tra lại.', 'waiting_review')
            source_name = model['model_name'] if model else 'Chưa cấu hình'
            label = 'Quản lý đã chuyển model cho công việc ảnh'
            body = (f'{reason}\nTôi đã chọn {target["model_name"]} thay cho {source_name} để tạo bối cảnh/đạo cụ. '
                    f'Mức dự trù: ${target["image_unit_cost"]:g}/ảnh. '
                    + ('Đã tạo kết nối ảnh riêng từ API key Google của chính công ty. ' if created else '')
                    + 'Model văn bản của phòng ban được giữ nguyên. Công việc tự tiếp tục sau khi kiểm tra '
                    'đầu vào và ngân sách; tôi không tăng hạn mức. Ảnh vẫn chờ duyệt theo quy trình.')
            report = dict(type='image_model_recovery',label=label,source_model=source_name,
                          model=target['model_name'],image_unit_cost=target['image_unit_cost'])
            mail = self._mail(c, op['company_id'], manager, 'request_recovery', label,
                              body, report=report, job_id=current['job_id'])
            c.execute('''INSERT INTO studio_image_model_switches
                (op_id,source_model_id,target_model_id,source_model_name,target_model_name,
                 manager_agent_id,reason,image_unit_cost,created_connection,mail_id)
                VALUES(?,?,?,?,?,?,?,?,?,?)''',
                (op['id'],model['id'] if model else None,target['id'],source_name,target['model_name'],
                 manager,reason,target['image_unit_cost'],int(created),mail))
            c.execute('''INSERT INTO agent_work_events
                (company_id,agent_id,agent_name,source,target_id,job_id,plan_id,title,status,detail,event)
                VALUES(?,?,(SELECT name FROM agents WHERE id=?),'film',?,?,?,?,'running',?,'model_changed')''',
                (op['company_id'],manager,manager,op['id'],current['job_id'],current['plan_id'],label,body))
            c.execute("UPDATE workflow_jobs SET error_text='',updated_at=CURRENT_TIMESTAMP WHERE id=?", (current['job_id'],))
            return dict(target, agent_id=assignment['agent_id'], department_id=assignment['department_id'])
