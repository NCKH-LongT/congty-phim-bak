"""Persist image responses and usage before any PNG decoding or upload."""

import hashlib
import json
from ai_neo.workers.image_responses import response_details


def save_response(store,op,entry,progress,model,response):
    # Persist final responses only; thought parts are unnecessary for asset recovery.
    if isinstance(response,dict) and isinstance(response.get('candidates'),list):
        candidates=[]
        for candidate in response['candidates']:
            if not isinstance(candidate,dict):
                continue
            content=candidate.get('content')
            if isinstance(content,dict) and isinstance(content.get('parts'),list):
                candidate=dict(candidate,content=dict(content,parts=[p for p in content['parts'] if isinstance(p,dict) and not p.get('thought')]))
            candidates.append(candidate)
        response=dict(response,candidates=candidates)
    raw=json.dumps(response,ensure_ascii=False).encode()
    reference=store.save_artifact(op['company_id'],op['job_id'],raw,'json')
    diagnostic,usage=response_details(response,model)
    entry.update(state='response_received',response_file=reference.rsplit('/',1)[-1],
                 response_sha256=hashlib.sha256(raw).hexdigest(),diagnostic=diagnostic)
    with store.connect() as c:
        c.execute('BEGIN IMMEDIATE')
        changed=c.execute("UPDATE studio_film_operations SET progress_json=? WHERE id=? AND claim_token=? AND status='running'",
                          (json.dumps(progress,ensure_ascii=False),op['id'],op['claim_token']))
        if changed.rowcount!=1:
            raise ValueError('Lượt tạo ảnh mất quyền ghi biên nhận; không gọi lại model.')
        # Receipt + usage commit once. A replay only decodes the saved file.
        store._record_usage(c,dict(model,id=op['job_id'],company_id=op['company_id'],model_id=model['id']),usage,'film_image')


def read_response(store,op,entry):
    name=entry.get('response_file','')
    if '/' in name or '\\' in name or not name.startswith(op['job_id']+'_') or not name.endswith('.json'):
        raise ValueError('Biên nhận ảnh không thuộc công việc này.')
    path=store.artifact(op['owner_id'],op['company_id'],name)
    if path.stat().st_size>72*1048576:
        raise ValueError('Biên nhận ảnh vượt giới hạn dung lượng.')
    raw=path.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=entry.get('response_sha256'):
        raise ValueError('Biên nhận ảnh đã thay đổi; không gọi lại model.')
    return json.loads(raw)
