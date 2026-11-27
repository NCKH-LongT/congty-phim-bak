"""Reserve project media budgets within a single SQLite transaction."""

import json


class FilmBudgetsMixin:
    def reserve_film_media(self, op, category, exact_cost=None):
        with self.connect() as c:
            c.execute('BEGIN IMMEDIATE')
            return self._reserve_film_media(c,op,category,exact_cost)

    def _reserve_film_media(self,c,op,category,exact_cost=None,*,extend=False):
        from .protocol import FilmWait
        row = c.execute('SELECT * FROM studio_film_operations WHERE id=? AND claim_token=?', (op['id'], op['claim_token'])).fetchone()
        plan = c.execute('SELECT * FROM studio_plans WHERE id=?', (op['plan_id'],)).fetchone()
        limit = json.loads(plan['budgets'])[category]
        if row['reserved_usd'] is not None and not extend:
            return row['reserved_usd']
        spent = c.execute('''SELECT COALESCE(SUM(CASE
            WHEN EXISTS(SELECT 1 FROM billing_image_purchases b WHERE b.op_id=o.id)
            THEN (SELECT COALESCE(SUM(b.sale_usd),0)/1000000.0 FROM billing_image_purchases b WHERE b.op_id=o.id AND b.status<>'released')
            ELSE COALESCE(o.actual_usd,o.reserved_usd) END),0)
            FROM studio_film_operations o JOIN studio_plans p ON p.id=o.plan_id
            WHERE p.company_id=? AND p.project_id=? AND o.cost_category=? AND o.id<>?''',
            (plan['company_id'], plan['project_id'], category, op['id'])).fetchone()[0]
        available = None if limit is None else max(0, limit - spent)
        if available is not None and ((available <= 0 and exact_cost != 0) or exact_cost is not None and exact_cost > available + 1e-9):
            raise FilmWait('Ngân sách media còn lại không đủ. Điều chỉnh hạn mức trong kế hoạch.', 'waiting_review')
        reserve = exact_cost if exact_cost is not None else available
        c.execute('UPDATE studio_film_operations SET cost_category=?,reserved_usd=? WHERE id=?', (category, reserve, op['id']))
        return reserve
