"""Direct ISO agent drafts in each private revision vault."""

import json
import hashlib
import logging
import time

from ai_neo.model_pricing import text_cost
from ai_neo.workers.images import generate_png
from ai_neo.workers.models import model_token, VIETNAMESE_OUTPUT
from ai_neo.workers.transport import request_json, RequestRejected
from .vault import WorkflowVault


TEXT_STEPS = ("brief","story","episode","shots","package")
IMAGE_STEPS = ("characters","environment")
AUTO_STEPS = TEXT_STEPS + IMAGE_STEPS


def _model(store, company, agent_id):
    with store.connect() as db:
        row = db.execute("""SELECT a.id AS agent_id,a.prompt AS agent_prompt,r.title AS role_title,
            r.responsibilities AS role_instructions,d.id AS department_id,d.name AS department_name,
            m.* FROM agents a JOIN roles r ON r.id=a.role_id
            JOIN departments d ON d.id=r.department_id
            LEFT JOIN model_connections m ON m.id=d.model_id AND m.enabled=1
            WHERE a.id=? AND a.company_id=? AND a.status='active'""",(agent_id,company)).fetchone()
        if not row or not row["model_name"]:
            raise ValueError("Nhân sự hoặc model phòng ban chưa sẵn sàng.")
        skill = db.execute("SELECT content,version FROM department_skills WHERE department_id=?",
                           (row["department_id"],)).fetchone()
        personal = store._ensure_agent_skill(db,company,agent_id)
    document = dict(skill) if skill else {"content":"","version":0}
    document['content'] = (f"Skill cá nhân v{personal['version']}: {personal['content'][:2000]}\n\n"
                           f"Skill phòng ban v{document['version']}: {document['content'][:1500]}")
    document['agent_skill_version'] = personal['version']
    return dict(row),document


def _prompt(vault, run_id, step_key, model, skill, targets=()):
    with vault.connect() as db:
        run = db.execute("SELECT title,brief FROM runs WHERE id=?",(run_id,)).fetchone()
        if not run:
            raise ValueError("Run không tồn tại trong kho workflow.")
        current = db.execute("SELECT error,request_json FROM steps WHERE run_id=? AND step_key=?",(run_id,step_key)).fetchone()
        from ai_neo.iso.spec import REQUIRED
        parents = {}
        for key in REQUIRED[step_key]:
            row = db.execute("SELECT result_json,state,review_state FROM steps WHERE run_id=? AND step_key=?",
                             (run_id,key)).fetchone()
            if not row or row["state"]!="done" or row["review_state"]!="approved":
                raise ValueError("Đầu vào của agent chưa được duyệt.")
            result = json.loads(row["result_json"])
            parents[key] = {"artifact_id":result.get("artifact_id"),
                            "text":(result.get("text") or "")[:6500]}
        if step_key=='package':
            manifest = [dict(row) for row in db.execute('''SELECT shot_key,prompt,seconds
                FROM shot_manifest WHERE run_id=? ORDER BY position''',(run_id,))]
            if manifest:
                packet = json.dumps(manifest,ensure_ascii=False)
                if len(packet.encode())>25000:
                    raise ValueError('Shot manifest quá lớn cho một lượt ghép; chia phim thành các run ngắn hơn.')
                parents['shots'] = {'artifact_id':parents['shots']['artifact_id'],
                                    'manifest':manifest}
            elif len(json.loads(db.execute('SELECT result_json FROM steps WHERE run_id=? AND step_key=?',
                                           (run_id,'shots')).fetchone()[0]).get('text','').encode())>6500:
                raise ValueError('Shot list cũ vượt gói input; cần tạo manifest có cấu trúc trước khi ghép.')
    assignments = {
        "brief":"Lập brief sản xuất có phạm vi, phong cách, ngân sách và câu hỏi còn thiếu.",
        "story":"Phát triển cốt truyện, nhân vật và địa điểm từ brief đã duyệt.",
        "episode":"Viết kịch bản cảnh và thoại cụ thể, giữ ngôn ngữ phim đã chọn.",
        "shots":"Lập shot list có thứ tự, thời lượng, phối cảnh và continuity.",
        "characters":"Vẽ một ảnh nhân vật gốc, nhất quán diện mạo, không có chữ.",
        "environment":"Vẽ một ảnh bối cảnh gốc theo kịch bản, không có nhân vật hoặc chữ.",
        "package":"Chuẩn bị gói prompt quay và ánh xạ ảnh đã duyệt cho từng shot. Không nhận đã tạo video.",
    }
    prompt = (f"Phim: {run['title']}\nYêu cầu gốc: {run['brief'][:4500]}\n"
              f"Bước {step_key}: {assignments[step_key]}\n"
              f"Chuyên môn: {model['role_title']} / {model['department_name']}\n"
              f"Skill v{skill['version']}: {skill['content'][:3500]}\n"
              f"Đầu vào đã duyệt: {json.dumps(parents,ensure_ascii=False) if step_key=='package' else json.dumps(parents,ensure_ascii=False)[:14500]}\n"
              f"Làm rõ đã nhận: {json.dumps(json.loads(current['request_json']).get('clarifications',[]),ensure_ascii=False)[:5000]}\n"
              f"Phòng có thể hỏi nội bộ: {json.dumps(list(targets),ensure_ascii=False)[:2000]}\n"
              f"Góp ý kiểm duyệt: {(current['error'] or '')[:500]}\n"
              + ("Riêng bước shots: trả JSON {\"text\":\"mô tả shot list\",\"shots\":[{\"key\":\"S01\",\"prompt\":\"mô tả hình và chuyển động chi tiết\",\"seconds\":5}]}. "
               "Mỗi shot có key S01, S02... duy nhất, 1–60 giây. Không bỏ shot.\n" if step_key=='shots' else '')
              + "Nếu thiếu thông tin thật sự cản trở, trả JSON {\"type\":\"clarify\",\"question\":\"câu hỏi\",\"department_id\":\"ID phòng liên quan\",\"options\":[\"gợi ý 1\",\"gợi ý 2\"]}. "
              "Hỏi phòng liên quan trước; nếu không có phòng phù hợp, để department_id rỗng. "
              "Không hỏi lại điều đã được làm rõ. Nếu đủ dữ liệu, trả bản nháp như thường. "
              "Chỉ tạo bản nháp. Không tự nhận đã duyệt, đã gọi model media hoặc đã có asset. "
              + VIETNAMESE_OUTPUT)
    return prompt


def _run_job(store, vault, job):
    run_id, key = job["run_id"],job["step_key"]
    request_id = None
    try:
        model, skill = _model(store,vault.company_id,job["agent_id"])
        expected = "image" if key in IMAGE_STEPS else "text"
        if model["modality"] != expected:
            raise ValueError(f"Bước {key} cần model {expected} trong phòng ban.")
        if expected == "text" and not model["pricing_confirmed"]:
            raise ValueError("Model văn bản chưa xác nhận đơn giá.")
        if expected == "image" and not float(model.get("image_unit_cost") or 0)>0:
            raise ValueError("Model ảnh chưa có đơn giá mỗi ảnh.")
        token = model_token(model)
        with store.connect() as db:
            targets = [dict(item) for item in db.execute('''SELECT d.id,d.name FROM departments d
                JOIN roles r ON r.department_id=d.id AND r.archived=0
                JOIN agents a ON a.role_id=r.id AND a.status='active'
                JOIN model_connections m ON m.id=d.model_id AND m.enabled=1 AND m.modality='text'
                WHERE d.company_id=? AND d.id<>? GROUP BY d.id ORDER BY d.position LIMIT 12''',
                (vault.company_id,model['department_id']))]
        prompt = _prompt(vault,run_id,key,model,skill,targets)
        if expected == "text":
            estimated = text_cost(model,max(1,len(prompt)//3),
                                  int(model.get("output_token_limit") or 4096))
        else:
            estimated = float(model["image_unit_cost"])
        request_id = vault.reserve_provider_request(run_id,key,model["base_url"],model["model_name"],
            {"prompt_sha256":hashlib.sha256(prompt.encode()).hexdigest(),"prompt_chars":len(prompt),
             "model_id":model["id"],"skill_version":skill["version"],
             "agent_skill_version":skill['agent_skill_version']},estimated)
        with store.connect() as db:
            owner_id = db.execute("SELECT owner_id FROM companies WHERE id=?",
                                  (vault.company_id,)).fetchone()[0]
        store._hold_direct_request(owner_id,vault,run_id,request_id)
        vault.update_provider_request(run_id,request_id,"sent")
        if expected == "text":
            response = request_json(model["base_url"].rstrip("/")+"/chat/completions",
                {"model":model["model_name"],"messages":[
                    {"role":"system","content":f"Bạn là {model['role_title']} của công ty phim. Chỉ soạn bản nháp."},
                    {"role":"user","content":prompt}],"temperature":0.7,
                    "max_tokens":int(model.get("output_token_limit") or 4096)},token)
            choices = response.get("choices") or []
            content = (choices[0].get("message") or {}).get("content") if choices else None
            if not isinstance(content,str) or not content.strip():
                raise ValueError("Model văn bản chưa trả nội dung.")
            usage = response.get("usage") or {}
            actual = text_cost(model,int(usage.get("prompt_tokens") or 0),
                               int(usage.get("completion_tokens") or 0)) if usage else None
            from ai_neo.office_economy.internal import parse_response
            response_kind,question,target_id,options = parse_response(content)
            if response_kind=='clarify':
                receipt = {'provider_job_id':str(response.get('id') or '')[:200],'usage':usage,
                           'clarification':True}
                vault.update_provider_request(run_id,request_id,'succeeded',receipt=receipt,actual_usd=actual)
                with store.connect() as db:
                    target = db.execute('''SELECT a.id FROM agents a JOIN roles r ON r.id=a.role_id
                        JOIN departments d ON d.id=r.department_id
                        JOIN model_connections m ON m.id=d.model_id AND m.enabled=1 AND m.modality='text'
                        WHERE d.company_id=? AND d.id=? AND a.status='active' AND a.id<>?
                        ORDER BY a.rowid LIMIT 1''',(vault.company_id,target_id,job['agent_id'])).fetchone()
                vault.ask_question(run_id,key,question,options,target_id,target[0] if target else '')
                return
            shot_items = None
            if key=='shots':
                try:
                    parsed = json.loads(content.strip().removeprefix('```json').removesuffix('```').strip())
                    if isinstance(parsed,dict) and 'shots' in parsed:
                        vault._validate_shots(parsed['shots'])
                        shot_items = parsed['shots']
                        content = str(parsed.get('text') or content)
                except (ValueError,TypeError):
                    pass
            artifact_id,_ = vault.save_artifact(run_id,key,"brief" if key=="brief" else "shots" if key=="shots" else "script",
                json.dumps({"text":content},ensure_ascii=False).encode(),"json","application/json",
                request_id=request_id,metadata={"source":"direct_text_model","model":model["model_name"]})
            result = {"text":content,"artifact_id":artifact_id}
            if shot_items:
                result['shots'] = shot_items
            receipt = {"provider_job_id":str(response.get("id") or "")[:200],"usage":usage}
        else:
            content,usage = generate_png(model,prompt[:12000],token)
            artifact_id,_ = vault.save_artifact(run_id,key,"images",content,"png","image/png",
                request_id=request_id,metadata={"source":"direct_image_model","model":model["model_name"],
                "prompt":prompt[:12000],"approved":False})
            result = {"artifact_id":artifact_id,"prompt":prompt[:12000]}
            receipt = {"usage":usage}
            actual = None
        vault.update_provider_request(run_id,request_id,"succeeded",receipt=receipt,actual_usd=actual)
        vault.review_step(run_id,key,result)
    except Exception as error:
        if request_id and isinstance(error,RequestRejected):
            vault.update_provider_request(run_id,request_id,"failed",actual_usd=0,error=str(error)[:500])
        if not isinstance(error,ValueError):
            logging.getLogger(__name__).exception("Direct agent %s/%s failed",run_id,key)
        with vault.connect() as db:
            db.execute("""UPDATE steps SET state=CASE WHEN EXISTS(
                SELECT 1 FROM provider_requests WHERE run_id=? AND step_key=? AND state IN ('sent','uncertain'))
                THEN 'uncertain' ELSE 'waiting_model' END,error=?,updated_at=CURRENT_TIMESTAMP
                WHERE run_id=? AND step_key=?""",(run_id,key,str(error)[:500],run_id,key))


def run_once(store):
    from .clarifications import run_once as answer_internal_once
    if answer_internal_once(store):
        return True
    with store.connect() as db:
        revisions = [dict(row) for row in db.execute(
            "SELECT company_id,revision_id FROM workflow_vaults ORDER BY created_at")]
    for item in revisions:
        vault = WorkflowVault(store.path.parent,item["company_id"],item["revision_id"])
        if not vault.db_path.is_file():
            continue
        vault.upgrade()
        with vault.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            placeholders = ",".join("?" for _ in AUTO_STEPS)
            job = db.execute(f"SELECT run_id,step_key,agent_id FROM steps WHERE state='queued' AND step_key IN ({placeholders}) ORDER BY rowid LIMIT 1",
                             AUTO_STEPS).fetchone()
            if not job:
                continue
            job = dict(job)
            db.execute("UPDATE steps SET state='running',updated_at=CURRENT_TIMESTAMP WHERE run_id=? AND step_key=?",
                       (job["run_id"],job["step_key"]))
        _run_job(store,vault,job)
        return True
    return False


def recover_running(store):
    with store.connect() as db:
        revisions = [dict(row) for row in db.execute("SELECT company_id,revision_id FROM workflow_vaults")]
    for item in revisions:
        vault = WorkflowVault(store.path.parent,item["company_id"],item["revision_id"])
        if vault.db_path.is_file():
            vault.upgrade()
            with vault.connect() as db:
                db.execute('''UPDATE provider_requests SET state='failed',actual_usd=0,
                    error='Worker dừng trước khi gửi lượt hỏi nội bộ.'
                    WHERE state='prepared' AND id IN (
                    SELECT provider_request_id FROM film_questions WHERE status='running')''')
                db.execute('''UPDATE film_questions SET status='pending',provider_request_id=''
                    WHERE status='running' AND provider_request_id<>'' AND EXISTS (
                    SELECT 1 FROM provider_requests p WHERE p.id=film_questions.provider_request_id
                    AND p.state='failed' AND p.actual_usd=0)''')
                db.execute("UPDATE film_questions SET status='pending' WHERE status='running' AND provider_request_id='' ")
                db.execute('''UPDATE film_questions SET status='uncertain',answer='Worker đứt sau khi gửi model; đối soát trước khi tiếp tục.'
                    WHERE status='running' AND provider_request_id<>'' AND EXISTS (
                    SELECT 1 FROM provider_requests p WHERE p.id=film_questions.provider_request_id
                    AND p.state IN ('prepared','sent','queued','running','uncertain'))''')
                db.execute('''UPDATE steps SET state='uncertain',error='Lượt hỏi nội bộ chưa rõ kết quả; cần đối soát.'
                    WHERE state='waiting_internal' AND EXISTS (
                    SELECT 1 FROM film_questions q WHERE q.run_id=steps.run_id AND q.step_key=steps.step_key
                    AND q.status='uncertain')''')
                db.execute("""UPDATE steps SET state='uncertain',error='Worker khởi động lại; đối soát lượt model trước khi thử lại.'
                    WHERE state='running'""")
                # The old 50 KB receipt rejected this request before any provider call.
                db.execute("""UPDATE steps SET state='queued',error='',updated_at=CURRENT_TIMESTAMP
                    WHERE state='waiting_model' AND error='Phiếu model quá lớn.'
                    AND NOT EXISTS(SELECT 1 FROM provider_requests q
                        WHERE q.run_id=steps.run_id AND q.step_key=steps.step_key)""")
