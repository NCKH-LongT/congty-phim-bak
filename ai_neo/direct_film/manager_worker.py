"""Department managers review direct-film evidence inside each revision vault."""

import hashlib
import json
import logging

from ai_neo.model_pricing import text_cost
from ai_neo.workers.models import model_token
from ai_neo.workers.transport import request_json, RequestRejected
from .vault import WorkflowVault


def _reviewer(store, company_id, worker_id):
    with store.connect() as db:
        manager = db.execute("""SELECT m.id,m.name,d.id AS department_id,d.name AS department_name
            FROM agents a JOIN roles ar ON ar.id=a.role_id
            JOIN departments d ON d.id=ar.department_id
            JOIN roles mr ON mr.department_id=d.id AND mr.title='Trưởng phòng kiểm duyệt'
            JOIN agents m ON m.role_id=mr.id AND m.status='active'
            WHERE a.id=? AND a.company_id=? AND a.status='active' LIMIT 1""",
            (worker_id,company_id)).fetchone()
        if not manager:
            raise ValueError('Chưa có trưởng phòng đang làm việc cho bước này.')
        # A media department may have only an image model. Its manager can use a
        # confirmed text model in the same company to review the written evidence.
        model = db.execute("""SELECT m.* FROM departments d JOIN model_connections m ON m.id=d.model_id
            WHERE d.company_id=? AND m.enabled=1 AND m.modality='text' AND m.pricing_confirmed=1
            ORDER BY CASE WHEN d.id=? THEN 0 ELSE 1 END,d.position LIMIT 1""",
            (company_id,manager['department_id'])).fetchone()
        if not model:
            raise ValueError('Cần gán model văn bản đã xác nhận giá để trưởng phòng duyệt tự động.')
        owner = db.execute('SELECT owner_id FROM companies WHERE id=?',(company_id,)).fetchone()[0]
    return dict(manager),dict(model),owner


def _evidence(vault, run_id, key):
    run, _, _ = vault.run(run_id)
    step = vault.step(run_id,key)
    result = json.loads(step['result_json'])
    if key=='shots':
        if 'shots' not in result:
            raise ValueError('Shot list chưa có manifest có cấu trúc; cần làm lại trước khi trưởng phòng duyệt.')
        vault._validate_shots(result['shots'])
    with vault.connect() as db:
        vault._require_asset_coverage(db,run_id,key,result)
    asset_ids = result.get('artifact_ids') or [result.get('artifact_id')]
    assets = []
    expected = {'brief':('brief','application/json'),'story':('script','application/json'),
                'episode':('script','application/json'),'shots':('shots','application/json'),
                'package':('script','application/json'),'characters':('images','image/'),
                'environment':('images','image/'),'takes':('takes','video/mp4'),
                'edit':('subtitles','application/x-subrip'),'music':('audio','audio/'),
                'master':('exports','video/mp4')}
    for asset_id in asset_ids:
        if not asset_id:
            raise ValueError('Bản nháp chưa có asset thật.')
        row, _ = vault.artifact(run_id,asset_id)
        if row['step_key'] != key:
            raise ValueError('Asset không thuộc bước đang duyệt.')
        kind,mime = expected[key]
        if row['kind']!=kind or not (row['mime'].startswith(mime) if mime.endswith('/') else row['mime']==mime):
            raise ValueError('Định dạng asset không khớp bước sản xuất.')
        assets.append({'id':asset_id,'kind':row['kind'],'mime':row['mime'],
                       'bytes':row['bytes'],'sha256':row['sha256'],
                       'source':json.loads(row['metadata_json']).get('source','')})
    if not assets:
        raise ValueError('Bước chưa có asset để duyệt.')
    return run,step,result,assets


def _review(store, vault, job):
    run_id,key = job['run_id'],job['step_key']
    request_id = None
    try:
        manager,model,owner = _reviewer(store,vault.company_id,job['agent_id'])
        token = model_token(model)
        run,step,result,assets = _evidence(vault,run_id,key)
        prompt = (f"Bạn là {manager['name']} của {manager['department_name']}. Kiểm tra bản nháp bước {key}. "
                  "Chỉ dựa trên bằng chứng cung cấp; không tuyên bố đã xem nội dung ảnh, nghe nhạc hoặc xem video. "
                  "Nếu asset hợp lệ nhưng không thể đánh giá thẩm mỹ từ metadata, đánh giá cấu trúc và provenance. "
                  "Trả JSON duy nhất: {\"decision\":\"approve\" hoặc \"reject\",\"reason\":\"lý do tiếng Việt\"}. "
                  "Từ chối nếu nội dung văn bản lệch brief, thiếu đầu ra hoặc chứng cứ không đủ.\n"
                  f"Phim: {run['title']}\nBrief: {run['brief'][:3000]}\n"
                  f"Kết quả: {(result.get('text') or '')[:9000]}\n"
                  f"Bằng chứng: {json.dumps(assets,ensure_ascii=False)}")
        estimated = text_cost(model,max(1,len(prompt)//3),min(512,int(model.get('output_token_limit') or 512)))
        request_id = vault.reserve_provider_request(run_id,'review_'+key,model['base_url'],model['model_name'],
            {'prompt_sha256':hashlib.sha256(prompt.encode()).hexdigest(),'reviewer_id':manager['id'],
             'model_id':model['id'],'step_attempt':step['attempt']},estimated)
        store._hold_direct_request(owner,vault,run_id,request_id)
        vault.update_provider_request(run_id,request_id,'sent')
        response = request_json(model['base_url'].rstrip('/')+'/chat/completions',
            {'model':model['model_name'],'messages':[{'role':'system','content':'Bạn là trưởng phòng kiểm duyệt. Chỉ trả JSON.'},
                {'role':'user','content':prompt}], 'temperature':0,'max_tokens':min(512,int(model.get('output_token_limit') or 512))},
            token)
        choices = response.get('choices') or []
        content = (choices[0].get('message') or {}).get('content') if choices else None
        if not isinstance(content,str):
            raise ValueError('Model trưởng phòng chưa trả quyết định.')
        answer = json.loads(content.strip().removeprefix('```json').removesuffix('```').strip())
        if answer.get('decision') not in ('approve','reject') or not isinstance(answer.get('reason'),str) or not answer['reason'].strip():
            raise ValueError('Quyết định trưởng phòng chưa đúng schema.')
        usage = response.get('usage') or {}
        actual = text_cost(model,int(usage.get('prompt_tokens') or 0),int(usage.get('completion_tokens') or 0)) if usage else None
        decision = 'approved' if answer['decision']=='approve' else 'rejected'
        vault.update_provider_request(run_id,request_id,'succeeded',receipt={
            'usage':usage,'reviewer_id':manager['id'],'decision':decision,'reason':answer['reason'][:2000],
            'provider_job_id':str(response.get('id') or '')[:200]},actual_usd=actual)
        vault.manager_decide(run_id,key,manager['id'],
                             decision,answer['reason'])
        if answer['decision']=='reject' and step['attempt']<1 and key in ('brief','story','episode','shots','characters','environment','package'):
            vault.retry_waiting_step(run_id,key)
        if key=='master' and answer['decision']=='approve':
            with vault.connect() as db:
                db.execute("UPDATE runs SET state='done' WHERE id=?",(run_id,))
    except Exception as error:
        if request_id and isinstance(error,RequestRejected):
            vault.update_provider_request(run_id,request_id,'failed',actual_usd=0,error=str(error)[:500])
        if not isinstance(error,ValueError):
            logging.getLogger(__name__).exception('Manager review %s/%s failed',run_id,key)
        with vault.connect() as db:
            db.execute("UPDATE steps SET error=?,updated_at=CURRENT_TIMESTAMP WHERE run_id=? AND step_key=? AND state='review'",
                       (str(error)[:500],run_id,key))


def run_once(store):
    with store.connect() as db:
        revisions = [dict(row) for row in db.execute('SELECT company_id,revision_id FROM workflow_vaults ORDER BY created_at')]
    for item in revisions:
        vault = WorkflowVault(store.path.parent,item['company_id'],item['revision_id'])
        if not vault.db_path.is_file():
            continue
        vault.upgrade()
        with vault.connect() as db:
            saved = db.execute('''SELECT s.run_id,s.step_key FROM steps s JOIN runs r ON r.id=s.run_id
                JOIN provider_requests q ON q.run_id=s.run_id AND q.step_key='review_'||s.step_key
                WHERE r.review_mode='manager' AND s.state='review' AND q.state='succeeded'
                AND q.attempt=s.attempt+1+s.review_retry_count
                AND q.receipt_json LIKE '%"decision"%'
                AND NOT EXISTS(SELECT 1 FROM review_decisions d WHERE d.run_id=s.run_id
                    AND d.step_key=s.step_key AND d.attempt=s.attempt)
                ORDER BY q.rowid DESC LIMIT 1''').fetchone()
        if saved:
            try:
                decision = vault.reconcile_manager_review(saved['run_id'],saved['step_key'])
                if saved['step_key']=='master' and decision=='approved':
                    with vault.connect() as db:
                        db.execute("UPDATE runs SET state='done' WHERE id=?",(saved['run_id'],))
            except ValueError:
                logging.getLogger(__name__).exception('Manager receipt reconciliation failed')
            return True
        with vault.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            job = db.execute("""SELECT s.run_id,s.step_key,s.agent_id FROM steps s JOIN runs r ON r.id=s.run_id
                WHERE r.review_mode='manager' AND s.state='review' AND s.agent_id<>'' AND s.error=''
                AND NOT EXISTS(SELECT 1 FROM provider_requests q WHERE q.run_id=s.run_id
                    AND q.step_key='review_'||s.step_key AND q.attempt=s.attempt+1+s.review_retry_count)
                AND NOT EXISTS(SELECT 1 FROM provider_requests q WHERE q.run_id=s.run_id
                    AND q.step_key=s.step_key AND q.state IN ('prepared','sent','queued','running','uncertain'))
                ORDER BY s.rowid LIMIT 1""").fetchone()
            if not job:
                continue
            job = dict(job)
        _review(store,vault,job)
        return True
    return False
