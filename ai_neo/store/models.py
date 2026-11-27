"""Model connections, prices and recorded API usage."""

from ai_neo.store.common import new_id, NotFound
from ai_neo.store.usage import UsageMixin
from ai_neo.store.image_models import ImageModelsMixin
from ai_neo.store.openrouter_plan import OpenRouterPlanMixin


from ai_neo.model_registry import ModelRegistryMixin


class ModelsMixin(UsageMixin, ImageModelsMixin, OpenRouterPlanMixin, ModelRegistryMixin):
    def update_image_price(self, owner_id, company_id, model_id, price):
        import math
        price = float(price)
        if not math.isfinite(price) or not 0 <= price <= 10000:
            raise ValueError('Đơn giá mỗi ảnh phải từ 0 đến 10.000 USD.')
        with self.connect() as c:
            self._owned(c, owner_id, company_id)
            if c.execute("UPDATE model_connections SET image_unit_cost=? WHERE id=? AND company_id=? AND modality='image'",
                         (price, model_id, company_id)).rowcount != 1:
                raise NotFound

    def update_model_credentials(self, owner_id, company_id, model_id, action, api_key='', secret_env=''):
        import re
        from ai_neo.model_secrets import validate_model_secret
        api_key, secret_env = api_key.strip(), secret_env.strip()
        if action == 'replace':
            if not api_key or len(api_key) > 512 or any(ord(char) < 32 or ord(char) == 127 for char in api_key):
                raise ValueError('API key chưa hợp lệ. Key hiện tại vẫn được giữ nguyên.')
            secret_env = ''
        elif action == 'environment':
            if len(secret_env) > 80 or not re.fullmatch(r'[A-Z][A-Z0-9_]*', secret_env):
                raise ValueError('Tên biến môi trường chứa API key chưa hợp lệ.')
            validate_model_secret(secret_env)
            api_key = ''
        elif action == 'clear':
            api_key, secret_env = '', ''
        else:
            raise ValueError('Chọn cách cập nhật API key.')
        with self.connect() as connection:
            self._owned(connection, owner_id, company_id)
            if action == 'environment':
                self._require_admin(connection,owner_id)
            if connection.execute('UPDATE model_connections SET api_key=?,secret_env=? WHERE id=? AND company_id=?',
                                  (api_key, secret_env, model_id, company_id)).rowcount != 1:
                raise NotFound
            if action == 'clear':
                connection.execute('''UPDATE model_connections SET enabled=0 WHERE id=? AND catalog_id IN
                    (SELECT id FROM model_catalog WHERE requires_key=1)''',(model_id,))

    def update_model_output_limits(self, owner_id, company_id, model_id, normal, ceiling):
        from ai_neo.model_limits import validate_output_limits
        normal, ceiling = validate_output_limits(normal, ceiling)
        with self.connect() as connection:
            connection.execute('BEGIN IMMEDIATE')
            self._owned(connection, owner_id, company_id)
            if connection.execute('UPDATE model_connections SET output_token_limit=?,auto_output_token_limit=? WHERE id=? AND company_id=?',
                                  (normal, ceiling, model_id, company_id)).rowcount != 1:
                raise NotFound
            self._resume_token_jobs(connection, company_id, model_id, normal, ceiling)

    def models(self, owner_id, company_id):
        with self.connect() as connection:
            self._owned(connection, owner_id, company_id)
            return connection.execute(
                """SELECT m.*,c.requires_key AS catalog_requires_key FROM model_connections m
                   LEFT JOIN model_catalog c ON c.id=m.catalog_id WHERE m.company_id = ? ORDER BY m.created_at,m.rowid""",
                (company_id,),
            ).fetchall()

    def add_model(self, owner_id, company_id, name, base_url, model_name, modality, secret_env,
                  input_cost=0, output_cost=0, api_key="", use_reference_price=False):
        from ai_neo.model_secrets import validate_model_secret
        if not api_key:
            validate_model_secret(secret_env)
        from ai_neo.model_pricing import reference_pricing
        from ai_neo.workers.images import validate_image_model, is_google_image_endpoint, GEMINI_IMAGE_MODEL, GEMINI_IMAGE_RESERVE
        if modality == 'image':
            validate_image_model(dict(base_url=base_url, model_name=model_name, modality=modality))
        price = reference_pricing(base_url, model_name, modality) if use_reference_price else None
        if price:
            input_cost, output_cost = price['input_cost'], price['output_cost']
        model_id = new_id()
        with self.connect() as connection:
            self._owned(connection, owner_id, company_id)
            if secret_env and not api_key:
                self._require_admin(connection,owner_id)
            connection.execute(
                """INSERT INTO model_connections
                   (id, company_id, name, base_url, model_name, modality, secret_env, api_key,
                    input_cost_per_million, output_cost_per_million)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (model_id, company_id, name, base_url, model_name, modality, secret_env, api_key, input_cost, output_cost),
            )
            if price:
                connection.execute('''UPDATE model_connections SET pricing_source=?,pricing_checked_at=?,
                    pricing_confirmed=1 WHERE id=?''', (price['source'], price['checked_at'], model_id))
            self._refresh_model_pricing(connection, model_id)
            if modality == 'image' and is_google_image_endpoint(base_url) and model_name == GEMINI_IMAGE_MODEL:
                connection.execute('UPDATE model_connections SET image_unit_cost=? WHERE id=?', (GEMINI_IMAGE_RESERVE, model_id))
        return model_id

    @staticmethod
    def _resume_pricing_jobs(connection, company_id, model_id):
        # Queue only price-related holds. The worker still checks all budget/retry gates.
        connection.execute("""UPDATE workflow_jobs SET status='queued',error_text='',budget_block_reason='',
            updated_at=CURRENT_TIMESTAMP WHERE company_id=? AND status='blocked_budget'
            AND (budget_block_reason IN ('missing_pricing','budget_limit')
                 OR error_text LIKE 'Cần khai báo đơn giá%'
                 OR error_text LIKE 'Vượt ngân sách văn bản%')
            AND agent_id IN (SELECT a.id FROM agents a JOIN roles r ON r.id=a.role_id
                JOIN departments d ON d.id=r.department_id WHERE d.company_id=? AND d.model_id=? AND a.status='active')""",
            (company_id, company_id, model_id))

    def _refresh_model_pricing(self, connection, model_id=None):
        from ai_neo.model_pricing import reference_pricing, REFERENCE_SOURCES
        rows = connection.execute('SELECT * FROM model_connections WHERE (? IS NULL OR id=?)', (model_id, model_id)).fetchall()
        for row in rows:
            auto = row['pricing_source'] in REFERENCE_SOURCES
            missing = (not row['pricing_source'] and not row['pricing_confirmed']
                       and row['input_cost_per_million'] == 0 and row['output_cost_per_million'] == 0)
            if not (auto or missing):
                continue
            price = reference_pricing(row['base_url'], row['model_name'], row['modality'])
            if not price:
                continue
            values = (price['input_cost'], price['output_cost'], price['source'], price['checked_at'])
            old = (row['input_cost_per_million'], row['output_cost_per_million'], row['pricing_source'], row['pricing_checked_at'])
            if values == old and row['pricing_confirmed']:
                continue
            connection.execute('''UPDATE model_connections SET input_cost_per_million=?,output_cost_per_million=?,
                pricing_source=?,pricing_checked_at=?,pricing_confirmed=1 WHERE id=?''', (*values, row['id']))
            if values[:2] != old[:2] or not row['pricing_confirmed']:
                self._resume_pricing_jobs(connection, row['company_id'], row['id'])

    def update_model_pricing(self, owner_id, company_id, model_id, input_cost, output_cost, confirmed):
        import math
        if not all(math.isfinite(value) and 0 <= value <= 1000000 for value in (input_cost, output_cost)):
            raise ValueError('Đơn giá không hợp lệ.')
        with self.connect() as connection:
            self._owned(connection, owner_id, company_id)
            connection.execute('BEGIN IMMEDIATE')
            cursor = connection.execute("UPDATE model_connections SET input_cost_per_million=?,output_cost_per_million=?,pricing_confirmed=?,pricing_source='manual',pricing_checked_at='' WHERE id=? AND company_id=?",
                (input_cost,output_cost,int(confirmed),model_id,company_id))
            if cursor.rowcount != 1:
                raise NotFound
            if confirmed or input_cost + output_cost > 0:
                self._resume_pricing_jobs(connection, company_id, model_id)
