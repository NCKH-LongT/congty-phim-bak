"""Director calls run in the shared worker, never in a web request."""

import json
import threading
from ai_neo.workers import transport
from ai_neo.workers.models import model_token


def start_skill_worker(store, stopping, interval=5):
    """One director lane; active calls still count toward the owner's job/worker quota."""
    def loop():
        while not stopping.is_set():
            try:
                skill_once(store)
            except Exception:
                # A durable running request is later marked uncertain, never replayed.
                print('Chưa xử lý được hàng đợi skill; kiểm tra worker và cơ sở dữ liệu.', flush=True)
            stopping.wait(max(1, interval))
    thread = threading.Thread(target=loop, name='skill-director', daemon=True)
    thread.start()
    return thread


def skill_once(store):
    if store.finish_skill_improvement():
        return True
    store.schedule_skill_improvement()
    job = store.claim_skill_improvement()
    if not job:
        return False
    sent = False
    try:
        token = model_token(job)
        sent = True
        payload = {
            'model': job['model_name'], 'messages': job['messages'], 'temperature': .25,
            'max_tokens': job['output_tokens'],
        }
        if job['base_url'].rstrip('/') != 'https://api.anthropic.com/v1':
            payload['response_format'] = {'type':'json_object'}
        response = transport.request_json(job['base_url'].rstrip('/') + '/chat/completions', payload, token, timeout=120)
        choice = (response.get('choices') or [{}])[0]
        content = (choice.get('message') or {}).get('content') or ''
        if not isinstance(content, str):
            content = ''
        # Persist the complete receipt before validation. Never apply a truncated result.
        if choice.get('finish_reason') not in ('stop', None):
            content = json.dumps({'invalid_finish_reason': choice.get('finish_reason'), 'partial': content[:90000]})
        store.skill_response(job, content, response.get('usage'), response.get('id', ''))
    except Exception as error:
        not_sent = not sent or isinstance(error, transport.RequestNotSent)
        message = ('Chưa gửi được yêu cầu. Kiểm tra API key, model hoặc kết nối; không tính phí lượt chưa gửi.' if not_sent else
                   'Lượt cải tiến bị gián đoạn, chưa rõ kết quả/chi phí. Kiểm tra nhà cung cấp trước khi gửi yêu cầu mới.')
        store.skill_response(job, '', None, '', message, not_sent=not_sent)
        return True
    store.finish_skill_improvement()
    return True
