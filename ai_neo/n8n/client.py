"""Fixed-origin n8n API client; secrets stay on the Studio server."""

import json
import hmac
import hashlib
import os
import re
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener
from pathlib import Path


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class N8nConflict(ValueError):
    pass


class N8nAccessDenied(ValueError):
    """The remote API explicitly refused this request before accepting it."""


def _configuration(*, iso=False):
    base = os.environ.get('N8N_INTERNAL_API_URL', '').strip().rstrip('/')
    key = os.environ.get('N8N_INTERNAL_API_KEY', '').strip()
    key_file = os.environ.get('N8N_ISO_API_KEY_FILE')
    if iso and key_file:
        try:
            key = Path(key_file).read_text(encoding='ascii').strip()
        except FileNotFoundError:
            # Existing installations can continue using their configured API key.
            pass
        except (OSError, UnicodeError):
            raise ValueError('Worker không đọc được tệp khóa API dành cho ISO.') from None
    if not base or not key:
        raise ValueError('Chưa cấu hình địa chỉ API và khóa n8n nội bộ trên máy chủ.')
    if len(key) > 8192 or any(ord(c) < 33 or ord(c) > 126 for c in key):
        raise ValueError('Khóa API n8n chưa hợp lệ.')
    try:
        parsed = urlsplit(base)
        parsed.port
    except ValueError:
        raise ValueError('Địa chỉ API n8n chưa hợp lệ.') from None
    if (not parsed.hostname or parsed.username or parsed.password or parsed.path or parsed.query or parsed.fragment
            or parsed.scheme not in ('http','https') or any(c in base for c in "\r\n\t '\";")):
        raise ValueError('Địa chỉ API n8n chưa hợp lệ.')
    if parsed.scheme == 'http' and parsed.hostname not in ('localhost','127.0.0.1','::1','liem-n8n','n8n'):
        raise ValueError('API n8n cần HTTPS hoặc địa chỉ nội bộ được hỗ trợ.')
    return base, key


def _request(method, path, payload=None, *, query=None, iso=False):
    if not re.fullmatch(r'/api/v1/(?:(?:workflows|credentials)(?:/[A-Za-z0-9_-]{1,100})?|executions/[0-9]{1,20}|workflows/[A-Za-z0-9_-]{1,100}/(?:publish|unpublish))', path):
        raise ValueError('Đường dẫn API n8n chưa hợp lệ.')
    if query is not None:
        from urllib.parse import urlencode
        if method != 'GET' or path != '/api/v1/workflows' or set(query) - {'name','limit','cursor'}:
            raise ValueError('Bộ lọc API không hợp lệ.')
        path += '?' + urlencode(query)
    base, key = _configuration(iso=iso)
    body = None if payload is None else json.dumps(payload, ensure_ascii=False).encode()
    if body is not None and len(body) > 256_000:
        raise ValueError('Workflow n8n vượt giới hạn kích thước.')
    headers = {'X-N8N-API-KEY': key, 'Accept':'application/json'}
    if body is not None:
        headers['Content-Type'] = 'application/json'
    request = Request(base + path, data=body, headers=headers, method=method)
    try:
        with build_opener(ProxyHandler({}), NoRedirect()).open(request, timeout=8) as response:
            data = response.read(1_000_001)
        if len(data) > 1_000_000:
            raise ValueError('Phản hồi n8n quá lớn.')
        return json.loads(data) if data else {}
    except HTTPError as error:
        operation = f'{method} {path.split("?")[0]}'
        if error.code == 401:
            raise N8nAccessDenied(f'n8n trả HTTP 401 cho {operation}. Kiểm tra khóa API và hạn sử dụng.') from None
        if error.code == 403:
            raise N8nAccessDenied(f'n8n trả HTTP 403 cho {operation}. Kiểm tra quyền của khóa và quyền truy cập tài nguyên.') from None
        if error.code == 409:
            raise N8nConflict('n8n đang cập nhật workflow; thử lại sau.') from None
        if error.code == 404:
            raise ValueError('Không tìm thấy workflow hoặc credential trong n8n.') from None
        raise ValueError(f'n8n trả HTTP {error.code} cho {operation}.') from None
    except (URLError, OSError, ValueError) as error:
        if isinstance(error, ValueError) and str(error) == 'Phản hồi n8n quá lớn.':
            raise
        raise ValueError('Không kết nối được n8n hoặc phản hồi chưa hợp lệ.') from None


def fetch_workflow_data(workflow_id, *, iso=False):
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,100}', workflow_id):
        raise ValueError('Mã workflow chưa hợp lệ.')
    result = _request('GET', '/api/v1/workflows/' + workflow_id, iso=iso)
    if not isinstance(result, dict) or result.get('id') != workflow_id or not isinstance(result.get('name'), str):
        raise ValueError('Phản hồi workflow từ n8n chưa hợp lệ.')
    return result


def fetch_workflow(workflow_id):
    result = fetch_workflow_data(workflow_id)
    return {'id': workflow_id, 'name': result['name'][:180], 'active': bool(result.get('active', False))}


def create_header_credential(name, header_name, header_value, *, iso=False):
    result = _request('POST', '/api/v1/credentials', {'name':name, 'type':'httpHeaderAuth',
        'data':{'name':header_name, 'value':header_value}}, iso=iso)
    credential_id = result.get('id') if isinstance(result, dict) else None
    if not isinstance(credential_id, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,100}', credential_id):
        raise ValueError('n8n không trả mã credential hợp lệ.')
    return credential_id


def create_credential(name, token):
    return create_header_credential(name, 'Authorization', 'Bearer ' + token)


def create_workflow(workflow, *, iso=False):
    result = _request('POST', '/api/v1/workflows', workflow, iso=iso)
    workflow_id = result.get('id') if isinstance(result, dict) else None
    if not isinstance(workflow_id, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,100}', workflow_id):
        raise ValueError('n8n không trả mã workflow hợp lệ.')
    return workflow_id


def delete_resource(kind, resource_id, *, iso=False):
    if kind not in ('workflows','credentials') or not re.fullmatch(r'[A-Za-z0-9_-]{1,100}', resource_id):
        raise ValueError('Mã tài nguyên n8n chưa hợp lệ.')
    for attempt in range(3):
        try:
            _request('DELETE', '/api/v1/' + kind + '/' + resource_id, iso=iso)
            return
        except N8nConflict:
            if attempt == 2:
                raise
            time.sleep(0.25 * (attempt + 1))


def publish_workflow(workflow_id, *, iso=False):
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,100}', workflow_id):
        raise ValueError('Mã workflow chưa hợp lệ.')
    result = _request('POST', '/api/v1/workflows/' + workflow_id + '/publish', {}, iso=iso)
    if not isinstance(result, dict) or result.get('id') != workflow_id:
        raise ValueError('n8n không xác nhận đã bật workflow.')
    return result


def unpublish_workflow(workflow_id, *, iso=False):
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,100}', workflow_id):
        raise ValueError('Mã workflow chưa hợp lệ.')
    _request('POST', '/api/v1/workflows/' + workflow_id + '/unpublish', {}, iso=iso)


def run_header_value(company_id):
    secret = os.environ.get('N8N_RUN_SIGNING_KEY', '').strip()
    try:
        key = bytes.fromhex(secret)
    except ValueError:
        key = b''
    if len(key) < 32:
        raise ValueError('Chưa cấu hình khóa chạy n8n an toàn.')
    return hmac.new(key, company_id.encode(), hashlib.sha256).hexdigest()


def trigger_workflow(webhook_path, company_id):
    if not re.fullmatch(r'[a-f0-9]{32}', webhook_path):
        raise ValueError('Đường dẫn webhook n8n chưa hợp lệ.')
    base, _ = _configuration()
    request = Request(base + '/webhook/' + webhook_path, data=b'{}', method='POST',
        headers={'Content-Type':'application/json','X-Liem-Run-Key':run_header_value(company_id)})
    try:
        with build_opener(ProxyHandler({}), NoRedirect()).open(request, timeout=10) as response:
            body = response.read(1_000_001)
        if len(body) > 1_000_000:
            raise ValueError('Phản hồi workflow n8n quá lớn.')
        result = json.loads(body)
        if not isinstance(result, dict) or result.get('jsonrpc') != '2.0' or not isinstance(result.get('result'), dict):
            raise ValueError('Phản hồi workflow n8n chưa đúng định dạng MCP.')
        return result
    except (HTTPError, URLError, OSError, ValueError):
        raise ValueError('Chưa xác nhận được kết quả workflow n8n; admin cần đối soát lần chạy.') from None
