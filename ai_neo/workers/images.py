"""Native Gemini image requests and OpenAI-compatible PNG responses."""

import re
from urllib.parse import urlsplit, quote
from . import transport
from .image_formats import MAX_PNG_BYTES
from .image_responses import parse_image_response


GEMINI_IMAGE_MODEL = 'gemini-3.1-flash-lite-image'
GEMINI_IMAGE_RESERVE = 0.05  # Planning allowance for one 1K image, including input.


def is_google_image_endpoint(base_url):
    return urlsplit(base_url).hostname == 'generativelanguage.googleapis.com'


def validate_image_model(model):
    if model.get('modality') != 'image':
        raise ValueError('Cần chọn model có khả năng tạo ảnh cho phòng Mỹ thuật.')
    if is_google_image_endpoint(model['base_url']):
        name = model['model_name']
        if not re.fullmatch(r'gemini-[a-zA-Z0-9.\-]+', name) or not ('image' in name or 'nano-banana' in name):
            raise ValueError(f'{name} không phải model Gemini tạo ảnh. Chọn {GEMINI_IMAGE_MODEL} trong cấu hình model ảnh.')
        parsed = urlsplit(model['base_url'])
        if parsed.scheme != 'https' or parsed.port not in (None, 443) or parsed.username or parsed.password or parsed.query or parsed.fragment:
            raise ValueError('Địa chỉ Gemini phải là HTTPS chính thức, không kèm tài khoản hoặc query.')
        if parsed.path.rstrip('/') not in ('', '/v1', '/v1beta', '/v1/openai', '/v1beta/openai'):
            raise ValueError('Base URL Gemini chưa hợp lệ; dùng https://generativelanguage.googleapis.com/v1beta.')


_NO_RESPONSE = object()


def generate_png(model, prompt, token, *, on_response=None, saved_response=_NO_RESPONSE):
    """One API call; checkpoint its response before decoding or converting bytes."""
    validate_image_model(model)
    if saved_response is not _NO_RESPONSE:
        return parse_image_response(saved_response,model)
    max_bytes = 4 * ((MAX_PNG_BYTES + 2) // 3) + 1048576
    if is_google_image_endpoint(model['base_url']):
        if not token:
            raise ValueError('Thiếu API key Gemini cho model ảnh.')
        base = model['base_url'].rstrip('/').removesuffix('/openai')
        if not urlsplit(base).path:
            base += '/v1beta'
        config = {'responseModalities': ['TEXT', 'IMAGE'], 'candidateCount': 1}
        if not model['model_name'].startswith('gemini-2.5-'):
            config['imageConfig'] = {'imageSize': '1K'}
        response = transport.request_json(base + '/models/' + quote(model['model_name'], safe='') + ':generateContent',
            {'contents': [{'role': 'user', 'parts': [{'text': prompt}]}], 'generationConfig': config},
            headers={'x-goog-api-key': token}, max_response_bytes=max_bytes)
    else:
        response = transport.request_json(model['base_url'].rstrip('/') + '/images/generations',
            dict(model=model['model_name'], prompt=prompt, n=1, response_format='b64_json'), token,
            max_response_bytes=max_bytes)
    if on_response:
        on_response(response)
    return parse_image_response(response,model)
