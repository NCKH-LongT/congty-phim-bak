"""Redact credentials before rendering operational diagnostics."""

import re


def safe_detail(value, secrets=()):
    text = str(value or '')
    for secret in sorted({str(s) for s in secrets if s}, key=len, reverse=True):
        text = text.replace(secret, '[ẩn]')
    text = re.sub(r'(?i)\bBearer\s+[^\s,\"\'<>]+', 'Bearer [ẩn]', text)
    text = re.sub(r'''(?ix)
        ((?:api[_-]?key|access[_-]?token|refresh[_-]?token|client[_-]?secret|password|passcode)
        ["']?\s*[:=]\s*) (?:"[^"]*"|'[^']*'|[^\s,;&<>}]+)
        ''', r'\1[ẩn]', text)
    text = re.sub(r'(https?://)[^\s/@]+:[^\s/@]+@', r'\1[ẩn]@', text)
    return text[:2000]
