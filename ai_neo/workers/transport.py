"""JSON HTTP transport shared by workers and interactive chat."""

import json
import socket
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener
from urllib.parse import urlsplit


class RequestNotSent(RuntimeError):
    """Local DNS failed before the first HTTP request could reach a server."""


class RequestRejected(RuntimeError):
    """The provider returned an explicit request/configuration rejection."""

    def __init__(self, status, host):
        self.status = status
        reason = {400: 'tham số hoặc định dạng chưa được model hỗ trợ',
                  401: 'API key không hợp lệ hoặc đã hết hạn',
                  402: 'tài khoản không đủ credit',
                  403: 'API key không có quyền dùng model',
                  404: 'model ID hoặc endpoint không tồn tại',
                  422: 'tham số hoặc định dạng chưa được model hỗ trợ'}[status]
        super().__init__(f'{host or "Nhà cung cấp"} từ chối HTTP {status}: {reason}. Kiểm tra cấu hình hoặc chọn model khác.')


class _RedirectTracker(HTTPRedirectHandler):
    redirected = False

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        self.redirected = True
        redirected = super().redirect_request(req, fp, code, msg, headers, newurl)
        if redirected and (urlsplit(req.full_url).scheme, urlsplit(req.full_url).netloc) != (urlsplit(newurl).scheme, urlsplit(newurl).netloc):
            for name in list(redirected.headers):
                if name.lower() in ('authorization', 'x-goog-api-key'):
                    redirected.remove_header(name)
        return redirected


def request_json(url, payload, token="", timeout=120, *, max_response_bytes=25_000_000, headers=None):
    body = json.dumps(payload, ensure_ascii=False).encode()
    headers = {"Content-Type": "application/json", "Accept": "application/json", **(headers or {})}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    redirects = _RedirectTracker()
    opened = False
    try:
        with build_opener(redirects).open(Request(url, data=body, headers=headers), timeout=timeout) as response:
            opened = True
            content = response.read(max_response_bytes + 1)
            if len(content) > max_response_bytes:
                raise RuntimeError('Phản hồi API vượt giới hạn dung lượng cho phép.')
            return json.loads(content) if content else {}
    except HTTPError as error:
        if error.code in (400, 401, 402, 403, 404, 422):
            raise RequestRejected(error.code, urlsplit(url).hostname) from error
        detail = error.read(2000).decode("utf-8", "replace")
        if token:
            detail = detail.replace(token, '[đã ẩn]')
        raise RuntimeError(f"API HTTP {error.code}: {detail}") from error
    except URLError as error:
        if isinstance(error.reason, socket.gaierror) and not redirects.redirected and not opened:
            raise RequestNotSent(f"Không kết nối được API: {error.reason}") from error
        raise RuntimeError(f"Không kết nối được API: {error.reason}") from error
