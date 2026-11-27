from uuid import uuid4


def record_at(store, company, stamp, prompt=100, completion=20, kind='paid', **context):
    job_id = str(uuid4())
    job = dict(company_id=company, id=job_id, model_name=kind + '-test-model',
               base_url='http://ollama:11434' if kind == 'local' else 'https://api.test/v1',
               input_cost_per_million=1 if kind == 'paid' else 0,
               output_cost_per_million=2 if kind == 'paid' else 0,
               pricing_confirmed=kind in ('paid', 'free')) | context
    store.record_usage(job, dict(prompt_tokens=prompt, completion_tokens=completion) if prompt is not None else {})
    with store.connect() as db:
        db.execute('UPDATE model_usage SET created_at=? WHERE job_id=?', (stamp, job_id))
