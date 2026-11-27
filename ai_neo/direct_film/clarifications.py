"""Company-local questions for direct film, with one paid internal answer attempt."""

import json
import logging

from ai_neo.model_pricing import text_cost
from ai_neo.office_economy.internal import parse_response
from ai_neo.workers.models import model_token
from ai_neo.workers.transport import request_json, RequestRejected
from .vault import WorkflowVault


def run_once(store):
    with store.connect() as db:
        revisions = [dict(row) for row in db.execute('SELECT company_id,revision_id FROM workflow_vaults')]
    for item in revisions:
        vault = WorkflowVault(store.path.parent,item['company_id'],item['revision_id'])
        if not vault.db_path.is_file():
            continue
        vault.upgrade()
        with vault.connect() as db:
            saved = db.execute('''SELECT q.*,p.state AS provider_state,p.receipt_json
                FROM film_questions q JOIN provider_requests p ON p.id=q.provider_request_id
                WHERE q.status='running' AND p.state='succeeded' AND p.receipt_json<>''
                ORDER BY q.rowid LIMIT 1''').fetchone()
        if saved:
            receipt = json.loads(saved['receipt_json'])
            answer = receipt.get('answer')
            if answer:
                vault.answer_question(saved['run_id'],saved['id'],answer)
            else:
                vault.escalate_question(saved['run_id'],saved['id'],'Phòng liên quan chưa trả lời được.')
            return True
        with vault.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            question = db.execute("SELECT * FROM film_questions WHERE status='pending' ORDER BY rowid LIMIT 1").fetchone()
            if not question:
                continue
            question = dict(question)
            db.execute("UPDATE film_questions SET status='running' WHERE id=?",(question['id'],))
        request_id = None
        try:
            from .agent_worker import _model
            model,_ = _model(store,vault.company_id,question['target_agent_id'])
            if model['modality']!='text' or not model['pricing_confirmed']:
                raise ValueError('Phòng liên quan chưa có model văn bản đã xác nhận giá.')
            token = model_token(model)
            with vault.connect() as db:
                run = db.execute('SELECT title,brief FROM runs WHERE id=?',(question['run_id'],)).fetchone()
            prompt = (f"Phim: {run['title']}\nBrief: {run['brief'][:2500]}\n"
                      f"Câu hỏi từ bước {question['step_key']}: {question['question']}\n"
                      "Chỉ trả lời từ dữ liệu đã biết; không bịa nội dung và không hỏi user. "
                      "Trả JSON {\"type\":\"result\",\"result\":\"câu trả lời\"}. "
                      "Nếu không giải được, trả JSON có result rỗng.")
            estimate = text_cost(model,max(1,len(prompt)//3),
                                 min(1024,int(model.get('output_token_limit') or 1024)))
            request_id = vault.reserve_provider_request(question['run_id'],question['step_key'],
                model['base_url'],model['model_name'],{'internal_question_id':question['id'],
                'prompt_chars':len(prompt)},estimate)
            with vault.connect() as db:
                db.execute('UPDATE film_questions SET provider_request_id=? WHERE id=?',
                           (request_id,question['id']))
            with store.connect() as db:
                owner = db.execute('SELECT owner_id FROM companies WHERE id=?',(vault.company_id,)).fetchone()[0]
            store._hold_direct_request(owner,vault,question['run_id'],request_id)
            vault.update_provider_request(question['run_id'],request_id,'sent')
            response = request_json(model['base_url'].rstrip('/')+'/chat/completions',
                {'model':model['model_name'],'messages':[{'role':'system','content':'Bạn là phòng liên quan; chỉ trả JSON.'},
                 {'role':'user','content':prompt}],'temperature':0,
                 'max_tokens':min(1024,int(model.get('output_token_limit') or 1024))},token)
            choices = response.get('choices') or []
            content = (choices[0].get('message') or {}).get('content') if choices else ''
            kind,answer,_,_ = parse_response(content)
            if kind!='result' or not answer.strip() or answer.strip()==str(content).strip():
                answer = ''
            usage = response.get('usage') or {}
            actual = text_cost(model,int(usage.get('prompt_tokens') or 0),
                               int(usage.get('completion_tokens') or 0)) if usage else None
            vault.update_provider_request(question['run_id'],request_id,'succeeded',
                receipt={'answer':answer[:4000],'usage':usage,'provider_job_id':str(response.get('id') or '')[:200]},
                actual_usd=actual)
            if answer:
                vault.answer_question(question['run_id'],question['id'],answer)
            else:
                vault.escalate_question(question['run_id'],question['id'],'Phòng liên quan chưa giải quyết được.')
        except Exception as error:
            if request_id and isinstance(error,RequestRejected):
                vault.update_provider_request(question['run_id'],request_id,'failed',actual_usd=0,
                                              error=str(error)[:500])
                vault.escalate_question(question['run_id'],question['id'],str(error))
            elif request_id and vault.provider_request(question['run_id'],request_id)['state']=='failed':
                vault.escalate_question(question['run_id'],question['id'],str(error))
            elif request_id:
                with vault.connect() as db:
                    db.execute("UPDATE film_questions SET status='uncertain',answer=? WHERE id=?",
                               (str(error)[:500],question['id']))
                    db.execute("UPDATE steps SET state='uncertain',error=? WHERE run_id=? AND step_key=?",
                               ('Lượt hỏi nội bộ chưa rõ kết quả; cần đối soát.',question['run_id'],question['step_key']))
            else:
                vault.escalate_question(question['run_id'],question['id'],str(error))
            if not isinstance(error,ValueError):
                logging.getLogger(__name__).exception('Internal film question %s failed',question['id'])
        return True
    return False
