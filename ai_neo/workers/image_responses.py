"""Read provider image receipts without discarding diagnostics or valid JPEG/WebP."""

import base64
import re
from urllib.parse import urlsplit
from .image_formats import normalize_png, MAX_PNG_BYTES


class ImageResponseError(ValueError):
    def __init__(self, message, diagnostic, usage):
        super().__init__(message)
        self.diagnostic, self.usage = diagnostic, usage


def field(obj, camel, snake):
    return obj.get(camel, obj.get(snake)) if isinstance(obj,dict) else None


def final_parts(response):
    parts=[]
    candidates=response.get('candidates') if isinstance(response,dict) else []
    for candidate in candidates if isinstance(candidates,list) else []:
        content=candidate.get('content') if isinstance(candidate,dict) else None
        values=content.get('parts') if isinstance(content,dict) else []
        parts.extend(p for p in (values if isinstance(values,list) else []) if isinstance(p,dict) and not p.get('thought'))
    return parts


def response_details(response, model):
    """Keep only receipt metadata, never image bytes, prompts, thoughts or credentials."""
    if not isinstance(response, dict):
        return dict(image_count=0, finish_reasons=[], mime_types=[]), {}
    if urlsplit(model['base_url']).hostname != 'generativelanguage.googleapis.com':
        return dict(response_id=str(response.get('id') or '')[:200]), response.get('usage') or {}
    candidates = response.get('candidates') if isinstance(response.get('candidates'),list) else []
    parts = final_parts(response)
    images = [field(p,'inlineData','inline_data') for p in parts if isinstance(field(p,'inlineData','inline_data'),dict)]
    token_counts = field(response,'usageMetadata','usage_metadata') or {}
    def count(value):
        try:
            return max(0,min(1_000_000_000,int(value or 0)))
        except (TypeError,ValueError,OverflowError):
            return 0
    usage = {}
    for target,camel,snake in (('prompt_tokens','promptTokenCount','prompt_token_count'),
                              ('total_tokens','totalTokenCount','total_token_count')):
        if field(token_counts,camel,snake) is not None:
            usage[target] = count(field(token_counts,camel,snake))
    if field(token_counts,'candidatesTokenCount','candidates_token_count') is not None:
        usage['completion_tokens'] = count(field(token_counts,'candidatesTokenCount','candidates_token_count')) + count(field(token_counts,'thoughtsTokenCount','thoughts_token_count'))
    usage['_model'] = str(field(response,'modelVersion','model_version') or model['model_name'])[:200]
    feedback = field(response,'promptFeedback','prompt_feedback') or {}
    # Enums and identifiers only. Do not echo arbitrary provider text into logs.
    safe = lambda value: re.sub(r'[^A-Za-z0-9_.:/-]', '', str(value or ''))[:200]
    diagnostic = dict(response_id=safe(field(response,'responseId','response_id')),
        model=usage['_model'],block_reason=safe(field(feedback,'blockReason','block_reason')),
        finish_reasons=[safe(field(c,'finishReason','finish_reason')) for c in candidates if isinstance(c,dict)],
        mime_types=[safe(field(i,'mimeType','mime_type')) for i in images],image_count=len(images),
        text_present=any(bool(p.get('text')) for p in parts))
    return diagnostic,usage


def parse_image_response(response, model):
    diagnostic,usage = response_details(response,model)
    try:
        if not isinstance(response, dict):
            raise ValueError('Phản hồi tạo ảnh không phải JSON object.')
        if urlsplit(model['base_url']).hostname == 'generativelanguage.googleapis.com':
            blocked = diagnostic['block_reason']
            reasons = [r for r in diagnostic['finish_reasons'] if r and r!='STOP']
            if blocked or reasons:
                raise ValueError('Gemini dừng tạo ảnh: '+', '.join(([blocked] if blocked else [])+reasons)+'.')
            parts = final_parts(response)
            images = [field(p,'inlineData','inline_data') for p in parts if isinstance(field(p,'inlineData','inline_data'),dict)]
            if len(images)!=1:
                raise ValueError(f'Gemini trả {len(images)} ảnh thay vì 1 ảnh; '+('có phản hồi văn bản.' if diagnostic['text_present'] else 'không có ảnh đầu ra.'))
            encoded = images[0].get('data'); mime = field(images[0],'mimeType','mime_type') or ''
        else:
            images = response.get('data') or []
            if len(images)!=1:
                raise ValueError('Model phải trả đúng một ảnh base64.')
            encoded=images[0].get('b64_json'); mime='image/png'
        if not isinstance(encoded,str) or len(encoded)>4*((MAX_PNG_BYTES+2)//3):
            raise ValueError('Ảnh base64 thiếu hoặc vượt 50 MiB.')
        try:
            content=base64.b64decode(encoded,validate=True)
        except ValueError as error:
            raise ValueError('Dữ liệu ảnh base64 không hợp lệ.') from error
        content=normalize_png(content,mime)
    except (ValueError,KeyError,TypeError) as error:
        raise ImageResponseError(str(error),diagnostic,usage) from error
    return content,usage
