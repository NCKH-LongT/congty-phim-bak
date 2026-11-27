"""Usage snapshots and separate local, paid, free and unknown-price reports."""

from urllib.parse import urlsplit
from ai_neo.store.common import new_id, NotFound
from ai_neo.usage_billing import BILLING_KINDS, billing_kind, legacy_billing_kind
from ai_neo.usage_periods import usage_window, usage_time_clause
from ai_neo.model_pricing import text_token_rates


class UsageMixin:
    @staticmethod
    def init_usage(add_column):
        for name, definition in (
            ('billing_kind', "TEXT NOT NULL DEFAULT ''"),
            ('input_cost_per_million', 'REAL'),
            ('output_cost_per_million', 'REAL'),
        ):
            add_column('model_usage', name, definition)

    def record_usage(self, job, usage, source='workflow'):
        with self.connect() as connection:
            self._record_usage(connection, job, usage, source)

    def _record_usage(self, connection, job, usage, source='workflow'):
        """Allow provider receipts and their usage snapshot to commit together."""
        prompt = max(0, int(usage.get('prompt_tokens') or 0))
        completion = max(0, int(usage.get('completion_tokens') or 0),
                         int(usage.get('total_tokens') or 0) - prompt)
        row = connection.execute('SELECT * FROM model_connections WHERE id=?', (job.get('model_id'),)).fetchone()
        model = dict(row) if row else {}
        # Prefer the settings captured at claim time over a subsequently edited connection.
        snapshot = model | job
        base_url = snapshot.get('base_url') or ''
        in_rate, out_rate = text_token_rates(snapshot, prompt)
        kind = billing_kind(base_url, in_rate, out_rate, snapshot.get('pricing_confirmed', False),
                            snapshot.get('social_transport') == 'ollama')
        model_name = str(usage.get('_model') or snapshot.get('model_name') or 'Model chưa được lưu')[:200]
        provider = 'Local' if kind == 'local' else urlsplit(base_url).hostname or 'Chưa ghi nhà cung cấp'
        cost = (prompt * in_rate + completion * out_rate) / 1_000_000
        if source == 'film_image':
            unit_cost = snapshot.get('image_unit_cost')
            cost = float(unit_cost or 0)
            kind = billing_kind(base_url, cost, 0, unit_cost is not None)
            # A per-image allowance is an estimate, not a token rate or verified bill.
            in_rate = out_rate = None
        usage_id = new_id()
        reported = int(any(usage.get(key) is not None for key in ('prompt_tokens', 'completion_tokens', 'total_tokens')))
        connection.execute('''INSERT INTO model_usage
            (id,company_id,agent_id,department_id,model_id,source,prompt_tokens,completion_tokens,
             total_tokens,estimated_cost_usd,shot_id,model_name,provider,base_url,usage_reported,job_id,
             billing_kind,input_cost_per_million,output_cost_per_million)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
            (usage_id, job['company_id'], job.get('agent_id'), job.get('department_id'), job.get('model_id'),
             source, prompt, completion, prompt + completion, cost, job.get('shot_id'), model_name, provider,
             base_url, reported,
             job.get('id') or job.get('task_id'), kind, in_rate, out_rate))
        if reported:
            self._reward_owner(connection, job['company_id'], usage_id, prompt + completion)

    def model_usage_summary(self, owner_id, company_id, period='all', on_date=''):
        with self.connect() as connection:
            connection.execute('BEGIN')
            self._owned(connection, owner_id, company_id)
            return self._usage_summary(connection, 'u.company_id=?', (company_id,), usage_window(period, on_date))

    def user_usage_summary(self, viewer_id, user_id='', period='all', on_date=''):
        """Users see their companies; only active admins can aggregate other accounts."""
        with self.connect() as connection:
            connection.execute('BEGIN')
            viewer = connection.execute('SELECT role FROM users WHERE id=? AND is_active=1', (viewer_id,)).fetchone()
            if not viewer:
                raise NotFound
            is_admin = viewer['role'] == 'admin'
            if not is_admin:
                if user_id and user_id != viewer_id:
                    raise NotFound
                user_id = viewer_id
            account = connection.execute('SELECT email FROM users WHERE id=?', (user_id,)).fetchone() if user_id else None
            if user_id and not account:
                raise NotFound
            result = self._usage_summary(connection, 'c.owner_id=?' if user_id else '1=1',
                                         (user_id,) if user_id else (), usage_window(period, on_date),
                                         companies=True, users=is_admin)
            result['accounts'] = [dict(row) for row in connection.execute(
                'SELECT id,email,is_active FROM users ORDER BY email COLLATE NOCASE,id')] if is_admin else []
            result['selected_user_id'] = user_id
            result['scope_label'] = f'Tài khoản {account["email"]}' if account else 'Tất cả tài khoản'
            return result

    @staticmethod
    def _usage_summary(connection, where, params, window, companies=False, users=False):
        connection.create_function('legacy_billing_kind', 6, legacy_billing_kind, deterministic=True)
        time_clause, time_params = usage_time_clause(window)
        params += time_params
        source = """SELECT u.*,c.name AS company_name,c.owner_id AS user_id,owner.email AS user_email,
                       COALESCE(NULLIF(u.model_name,''),m.model_name,
                       CASE WHEN u.source IN ('npc','npc_dialogue','chat','discord') AND u.model_id IS NULL
                       AND u.provider='' AND u.base_url='' THEN 'Local (model cũ chưa lưu)' ELSE 'Model chưa được lưu' END) AS model_label,
                       COALESCE(NULLIF(u.provider,''),CASE WHEN u.model_id IS NULL AND u.provider='' AND u.base_url=''
                       AND u.source IN ('npc','npc_dialogue','chat','discord') THEN 'Local' ELSE 'API chưa ghi nguồn' END) AS provider_label,
                       COALESCE(a.name,'Chưa phân bổ') AS agent_name,COALESCE(d.name,'Chưa phân bổ') AS department_name,
                       CASE WHEN u.billing_kind IN ('local','paid','free','unknown') THEN u.billing_kind
                       ELSE legacy_billing_kind(u.provider,u.base_url,u.estimated_cost_usd,u.model_id,u.source,u.model_name) END AS billing_bucket
                       FROM model_usage u JOIN companies c ON c.id=u.company_id JOIN users owner ON owner.id=c.owner_id
                       LEFT JOIN model_connections m ON m.id=u.model_id
                       LEFT JOIN agents a ON a.id=u.agent_id LEFT JOIN departments d ON d.id=u.department_id
                       WHERE """ + where + time_clause
        aggregate = """COUNT(*) AS calls,COALESCE(SUM(prompt_tokens),0) AS input_tokens,
                COALESCE(SUM(completion_tokens),0) AS output_tokens,COALESCE(SUM(total_tokens),0) AS tokens,
                COALESCE(SUM(estimated_cost_usd),0) AS cost,COALESCE(SUM(usage_reported=0),0) AS unknown_calls,
                COALESCE(SUM(billing_kind=''),0) AS legacy_calls"""
        total = dict(connection.execute(f'SELECT {aggregate} FROM ({source})', params).fetchone())
        groups = {'models': 'provider_label,model_label',
                  'agents': 'agent_id,agent_name,provider_label,model_label',
                  'departments': 'department_id,department_name,provider_label,model_label'}
        if companies:
            groups['companies'] = 'company_id,company_name,provider_label,model_label'
            for key in ('agents', 'departments'):
                groups[key] = 'company_id,company_name,' + groups[key]
        if users:
            groups['users'] = 'user_id,user_email,provider_label,model_label'
        buckets = {kind: dict(total=dict.fromkeys(total, 0), **{key: [] for key in groups}) for kind in BILLING_KINDS}
        for row in connection.execute(f'SELECT billing_bucket,{aggregate} FROM ({source}) GROUP BY billing_bucket', params):
            buckets[row['billing_bucket']]['total'] = {key: row[key] for key in total}
        result = dict(total=total, billing=buckets, filters=window, scope_label='Toàn công ty')
        for key, group in groups.items():
            result[key] = [dict(row) for row in connection.execute(
                f'SELECT billing_bucket,{group},{aggregate} FROM ({source}) GROUP BY billing_bucket,{group} ORDER BY tokens DESC,{group}',
                params)]
            for row in result[key]:
                buckets[row['billing_bucket']][key].append(row)
        return result
