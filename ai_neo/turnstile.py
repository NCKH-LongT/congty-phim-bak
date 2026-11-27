"""Cloudflare Turnstile configuration and server-side login verification."""

from dataclasses import dataclass, field
from datetime import datetime, timezone
from http.client import HTTPException
import hashlib
import hmac
import json
import os
import re
from urllib.error import URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen


SITEVERIFY = 'https://challenges.cloudflare.com/turnstile/v0/siteverify'
SCRIPT = 'https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit&onload=liemTurnstileReady'


class TurnstileError(Exception):
    def __init__(self, message, unavailable=False):
        super().__init__(message)
        self.unavailable = unavailable


def challenge_context(csrf):
    return hashlib.sha256(csrf.encode()).hexdigest()


@dataclass(frozen=True)
class TurnstileConfig:
    enabled: bool = False
    sitekey: str = ''
    secret: str = field(default='', repr=False)
    hostnames: tuple = ()

    @classmethod
    def from_env(cls, env=None):
        env = os.environ if env is None else env
        sitekey = env.get('TURNSTILE_SITEKEY', '').strip()
        secret = env.get('TURNSTILE_PRODUCTION_SECRET_KEY', '').strip()
        setting = env.get('TURNSTILE_ENABLED', 'auto').strip().lower()
        if setting not in ('auto', 'true', 'false', '1', '0'):
            raise ValueError('TURNSTILE_ENABLED phải là auto, true hoặc false.')
        enabled = bool(sitekey or secret) if setting == 'auto' else setting in ('true', '1')
        if not enabled:
            return cls()
        if not sitekey or not secret:
            raise ValueError('Turnstile cần cả TURNSTILE_SITEKEY và TURNSTILE_PRODUCTION_SECRET_KEY.')
        public_host = urlsplit(env.get('PUBLIC_BASE_URL', 'http://127.0.0.1:8000')).hostname or ''
        hostnames = tuple(dict.fromkeys(host.strip().lower().rstrip('.') for host in
                                      (env.get('TURNSTILE_HOSTNAMES', '').strip() or public_host).split(',')))
        if any(not re.fullmatch(r'[a-z0-9](?:[a-z0-9.-]{0,251}[a-z0-9])?', host) or '..' in host for host in hostnames):
            raise ValueError('TURNSTILE_HOSTNAMES cần danh sách hostname, không có scheme, cổng, đường dẫn hoặc wildcard.')
        if (sitekey.startswith(('1x0000', '2x0000', '3x0000')) or secret.startswith(('1x0000', '2x0000', '3x0000'))) and any(
            host not in ('localhost', '127.0.0.1') for host in hostnames):
            raise ValueError('Không dùng Turnstile test key cho hostname production.')
        return cls(True, sitekey, secret, hostnames)

    def verify(self, token, csrf, *, action='login'):
        if not self.enabled:
            return
        if not isinstance(token, str) or not 1 <= len(token) <= 2048 or not token.strip() or '\x00' in token:
            raise TurnstileError('Vui lòng hoàn tất xác minh bảo mật.')
        request = Request(SITEVERIFY, urlencode({'secret': self.secret, 'response': token}).encode(),
                          headers={'Content-Type': 'application/x-www-form-urlencoded', 'Accept': 'application/json'})
        try:
            with urlopen(request, timeout=8) as response:
                data = json.loads(response.read(16385))
        except (URLError, OSError, HTTPException, ValueError) as error:
            raise TurnstileError('Chưa thể kết nối dịch vụ xác minh. Vui lòng thử lại sau.', unavailable=True) from error
        if not isinstance(data, dict):
            raise TurnstileError('Dịch vụ xác minh trả phản hồi chưa hợp lệ. Vui lòng thử lại sau.', unavailable=True)
        if data.get('success') is not True:
            errors = data.get('error-codes') if isinstance(data.get('error-codes'), list) else []
            if any(code in errors for code in ('missing-input-secret', 'invalid-input-secret', 'internal-error')):
                raise TurnstileError('Dịch vụ xác minh chưa sẵn sàng. Vui lòng thử lại sau.', unavailable=True)
            raise TurnstileError('Xác minh chưa hợp lệ, đã hết hạn hoặc đã được dùng. Vui lòng xác minh lại.')
        hostname, context = data.get('hostname'), data.get('cdata')
        if (not isinstance(hostname, str) or hostname.lower().rstrip('.') not in self.hostnames or
            data.get('action') != action or not isinstance(context, str) or
            not hmac.compare_digest(context.encode(), challenge_context(csrf).encode())):
            raise TurnstileError('Xác minh không khớp trang hiện tại. Vui lòng tải lại trang.')
        try:
            issued = datetime.fromisoformat(str(data.get('challenge_ts', '')).replace('Z', '+00:00'))
            age = (datetime.now(timezone.utc) - issued).total_seconds()
            if not -30 <= age <= 300:
                raise ValueError
        except (ValueError, TypeError) as error:
            raise TurnstileError('Xác minh đã hết hạn. Vui lòng xác minh lại.') from error
