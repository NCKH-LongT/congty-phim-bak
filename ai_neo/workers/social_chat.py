"""Affordable social chat with worker leases and complete responses."""

from ai_neo.resource_limits import ResourceLimitError
from ai_neo.workers import transport
from ai_neo.workers.ollama import thread_options


def run_social_chat(store, context, messages, source="chat", request=None, response_schema=None):
    with store.background_worker(context['company_id'], source) as granted:
        if not granted:
            raise ResourceLimitError('Tài khoản đang dùng hết worker hoặc đã tạm dừng. Hãy thử lại khi có chỗ trống.')
        return _run_social_chat(store, context, messages, source, request, response_schema)


def run_iso_chat(store, context, messages, source="chat", request=None):
    """Use the ISO room's assigned text connection for its advisory chat."""
    from ai_neo.workers.models import model_token
    request = request or transport.request_json
    label = 'Liêm IT' if context.get('agent_system_key') == 'liem_it' else 'ISO'
    with store.background_worker(context['company_id'], source) as granted:
        if not granted:
            raise ResourceLimitError('Tài khoản đang dùng hết worker hoặc đã tạm dừng. Hãy thử lại khi có chỗ trống.')
        response = request(context['base_url'].rstrip('/') + '/chat/completions', {
            'model': context['model_name'], 'messages': messages,
            'temperature': .5, 'max_tokens': min(4096 if context.get('iso_company_build') or context.get('iso_skill_request') else 1536,
                int(context.get('output_token_limit') or (4096 if context.get('iso_company_build') or context.get('iso_skill_request') else 1536))),
            'response_format': {'type': 'json_object'},
        }, model_token(context), timeout=90)
        choices = response.get('choices') or []
        if not choices or choices[0].get('finish_reason') in ('length', 'max_tokens', 'content_filter'):
            raise RuntimeError(f'Model {label} chưa trả đủ câu trả lời; hãy thử lại với yêu cầu ngắn hơn.')
        content = (choices[0].get('message') or {}).get('content', '')
        if isinstance(content, list):
            content = '\n'.join(part.get('text', '') for part in content if isinstance(part, dict))
        if not isinstance(content, str) or not content.strip():
            raise RuntimeError(f'Model {label} không trả nội dung văn bản.')
        store.record_usage(context, dict(response.get('usage') or {}) |
                           {'_model': response.get('model') or context['model_name']}, source)
        return content.strip()


def _run_social_chat(store, context, messages, source="chat", request=None, response_schema=None):
    """Generate office conversation through the local Ollama model."""
    request = request or transport.request_json
    limits = (1536, 4096) if context.get('iso_company_build') or context.get('iso_skill_request') else (768, 1536)
    for limit in limits:
        response = request(context["base_url"].rstrip("/") + "/api/chat", {
            "model": context["model_name"], "messages": messages,
            "stream": False, "think": False,
            "options": {"temperature": .65, "num_predict": limit, **thread_options(),
                        **({'num_ctx': 16384} if response_schema else {})},
            **({'format': response_schema} if response_schema else {}),
        }, timeout=90)
        usage = {"prompt_tokens": response.get("prompt_eval_count", 0),
                 "completion_tokens": response.get("eval_count", 0)}
        usage["total_tokens"] = usage["prompt_tokens"] + usage["completion_tokens"]
        answer = response.get("message", {}).get("content", "")
        clipped = response.get("done_reason") == "length"
        usage['_model'] = response.get('model') or context['model_name']
        store.record_usage(context, usage, source)
        if isinstance(answer, list):
            answer = "\n".join(part.get("text", "") for part in answer if isinstance(part, dict))
        if clipped or not isinstance(answer, str) or not answer.strip():
            if limit == limits[0]:
                continue
            raise RuntimeError("Model trò chuyện đã đạt giới hạn token hoặc chưa trả lời; hãy thử câu hỏi ngắn hơn.")
        return answer.strip()
