"""Explicit correction of an existing Gemini image connection, retaining its key."""

import math
from ai_neo.errors import NotFound
from ai_neo.workers.images import GEMINI_IMAGE_MODEL, is_google_image_endpoint, validate_image_model


class ImageModelsMixin:
    def configure_gemini_image(self, owner, company, model_id, price):
        price = float(price)
        if not math.isfinite(price) or not 0 < price <= 10000:
            raise ValueError('Gemini tạo ảnh có phí. Nhập mức dự trù USD/ảnh lớn hơn 0.')
        with self.connect() as c:
            c.execute('BEGIN IMMEDIATE')
            self._owned(c, owner, company)
            row = c.execute("SELECT * FROM model_connections WHERE id=? AND company_id=? AND modality='image'",
                            (model_id, company)).fetchone()
            if not row:
                raise NotFound
            if not is_google_image_endpoint(row['base_url']):
                raise ValueError('Chức năng này chỉ dùng cho kết nối Google Gemini trực tiếp.')
            validate_image_model(dict(row) | {'model_name': GEMINI_IMAGE_MODEL})
            if c.execute('''SELECT 1 FROM studio_film_operations o JOIN workflow_jobs j ON j.id=o.job_id
                    JOIN agents a ON a.id=j.agent_id JOIN roles r ON r.id=a.role_id
                    JOIN departments d ON d.id=r.department_id WHERE d.model_id=? AND o.kind='media'
                    AND j.node_key='environment' AND o.status NOT IN ('succeeded','superseded')
                    AND (o.status IN ('running','polling','uncertain') OR o.progress_json<>'{}' OR o.request_sent=1)''',
                         (model_id,)).fetchone():
                raise ValueError('Bộ ảnh đã bắt đầu hoặc chưa rõ kết quả. Hoàn tất/đối soát lượt cũ trước khi đổi model.')
            c.execute('''UPDATE model_connections SET name='Gemini 3.1 Flash Lite Image · tạo ảnh',
                model_name=?,image_unit_cost=?,input_cost_per_million=0,output_cost_per_million=0,
                pricing_confirmed=0,pricing_source='',pricing_checked_at='' WHERE id=?''',
                      (GEMINI_IMAGE_MODEL, price, model_id))
