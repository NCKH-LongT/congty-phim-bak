"""Internal editor configuration. Never accept an editor URL from a request."""

import os
from urllib.parse import urlsplit


def editor_origin(user):
    raw = os.environ.get('N8N_INTERNAL_EDITOR_URL', '').strip()
    if not user or user['role'] != 'admin' or not raw:
        return ''
    try:
        url = urlsplit(raw)
        port = url.port
    except ValueError:
        return ''
    if (not url.hostname or url.username or url.password or url.query or url.fragment
            or url.path not in ('', '/') or any(c in raw for c in "\r\n\t '\";")):
        return ''
    if url.scheme != 'https' and not (url.scheme == 'http' and url.hostname in ('localhost', '127.0.0.1', '::1')):
        return ''
    if port is not None and not 1 <= port <= 65535:
        return ''
    return f'{url.scheme}://{url.netloc}'
