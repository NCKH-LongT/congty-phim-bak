from datetime import datetime, timezone
import json
from unittest.mock import MagicMock
from ai_neo.turnstile import challenge_context


ENV = {'TURNSTILE_ENABLED': 'true', 'TURNSTILE_SITEKEY': 'production-sitekey',
       'TURNSTILE_PRODUCTION_SECRET_KEY': 'private-secret-for-tests',
       'PUBLIC_BASE_URL': 'https://congty.tiemnet.fun'}


def valid_response(csrf):
    return {'success': True, 'hostname': 'congty.tiemnet.fun', 'action': 'login',
            'cdata': challenge_context(csrf), 'challenge_ts': datetime.now(timezone.utc).isoformat()}


def http_response(data):
    result = MagicMock()
    result.__enter__.return_value.read.return_value = json.dumps(data).encode()
    return result
