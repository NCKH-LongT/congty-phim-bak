"""Explicit deployment requests, applied once. No credentials in source."""
# Owner requested this company's configuration via git/CI, never remote writes.
REQUESTED_COMPANY='70601289-aa7d-4f8c-b64e-0ac576a924e9'
ROLLOUT='2026-11-18-department-models-v1'


def apply_requested_rollouts(store):
    with store.connect() as c:
        c.execute('BEGIN IMMEDIATE')
        for row in c.execute("SELECT DISTINCT company_id FROM agents WHERE status='active' AND trim(prompt)<>''").fetchall():
            store._ensure_department_skills(c,row[0])
        company=c.execute('SELECT * FROM companies WHERE id=?',(REQUESTED_COMPANY,)).fetchone()
        if not company or not company['studio_profile'] or c.execute('SELECT 1 FROM company_model_rollouts WHERE company_id=? AND rollout=?',(REQUESTED_COMPANY,ROLLOUT)).fetchone():
            return
        c.execute('SAVEPOINT requested_models')
        try:
            store._apply_openrouter_plan(c,REQUESTED_COMPANY)
        except ValueError:
            c.execute('ROLLBACK TO requested_models')
            from ai_neo.store.common import new_id
            c.execute("INSERT INTO office_mail(id,company_id,kind,subject,body) VALUES (?,?,'report',?,?)",
                      (new_id(),REQUESTED_COMPANY,'Cần kiểm tra phân bổ OpenRouter',
                       'Cấu hình hiện tại chưa đủ điều kiện áp dụng tự động. Mở Model & nhân sự, kiểm tra catalog/key và bấm áp dụng cho công ty. Các phân bổ cũ được giữ.'))
        finally:
            c.execute('RELEASE requested_models')
        c.execute('INSERT INTO company_model_rollouts(company_id,rollout) VALUES (?,?)',(REQUESTED_COMPANY,ROLLOUT))
