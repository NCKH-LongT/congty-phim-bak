from datetime import datetime, timedelta, timezone
from http.client import IncompleteRead
import unittest
from unittest.mock import patch
from urllib.error import URLError
from urllib.parse import parse_qs
from ai_neo.turnstile import TurnstileConfig, TurnstileError, SITEVERIFY
from support.turnstile import ENV, valid_response, http_response


class TurnstileTests(unittest.TestCase):
    def test_configuration_modes_and_hostname_validation(self):
        self.assertFalse(TurnstileConfig.from_env({}).enabled)
        self.assertFalse(TurnstileConfig.from_env(ENV | {'TURNSTILE_ENABLED': 'false'}).enabled)
        settings = TurnstileConfig.from_env(ENV | {'TURNSTILE_ENABLED': 'auto'})
        self.assertEqual(settings.hostnames, ('congty.tiemnet.fun',))
        self.assertNotIn(ENV['TURNSTILE_PRODUCTION_SECRET_KEY'], repr(settings))
        for change in ({'TURNSTILE_SITEKEY': ''}, {'TURNSTILE_PRODUCTION_SECRET_KEY': ''},
                       {'TURNSTILE_ENABLED': 'tru'}, {'TURNSTILE_HOSTNAMES': '*.tiemnet.fun'},
                       {'TURNSTILE_HOSTNAMES': 'https://congty.tiemnet.fun/'},
                       {'TURNSTILE_HOSTNAMES': 'congty.tiemnet.fun:443'},
                       {'TURNSTILE_SITEKEY': '1x00000000000000000000AA'}):
            with self.subTest(change=tuple(change)), self.assertRaises(ValueError):
                TurnstileConfig.from_env(ENV | change)
        self.assertEqual(TurnstileConfig.from_env(ENV | {'TURNSTILE_HOSTNAMES': 'congty.tiemnet.fun, LOGIN.example.test'}).hostnames,
                         ('congty.tiemnet.fun', 'login.example.test'))

    def test_siteverify_request_contains_only_secret_and_challenge_with_timeout(self):
        settings = TurnstileConfig.from_env(ENV)
        with patch('ai_neo.turnstile.urlopen', return_value=http_response(valid_response('csrf-test'))) as verify:
            settings.verify('browser-token', 'csrf-test')
        request = verify.call_args.args[0]
        self.assertEqual(request.full_url, SITEVERIFY)
        self.assertEqual(request.get_method(), 'POST')
        self.assertEqual(parse_qs(request.data.decode()), {'secret': [settings.secret], 'response': ['browser-token']})
        self.assertEqual(verify.call_args.kwargs['timeout'], 8)
        with patch('ai_neo.turnstile.urlopen') as verify:
            TurnstileConfig().verify('', 'csrf-test')
            verify.assert_not_called()

    def test_missing_oversized_tokens_do_not_call_cloudflare(self):
        with patch('ai_neo.turnstile.urlopen') as verify:
            for token in ('', ' ', 'x' * 2049, '\x00', None):
                with self.subTest(token_type=type(token)), self.assertRaises(TurnstileError):
                    TurnstileConfig.from_env(ENV).verify(token, 'csrf-test')
            verify.assert_not_called()

    def test_success_requires_hostname_action_form_context_and_freshness(self):
        now = datetime.now(timezone.utc)
        for change in ({'success': 'true'}, {'success': False, 'error-codes': ['timeout-or-duplicate']},
                       {'success': False, 'error-codes': None}, {'hostname': 'evil.congty.tiemnet.fun'},
                       {'hostname': None}, {'action': 'signup'}, {'action': ''}, {'cdata': 'other-session'},
                       {'cdata': 'nội dung giả'}, {'challenge_ts': 'invalid'}, {'challenge_ts': '2026-01-01'},
                       {'challenge_ts': (now - timedelta(minutes=6)).isoformat()},
                       {'challenge_ts': (now + timedelta(minutes=5)).isoformat()}):
            with self.subTest(fields=tuple(change)), patch('ai_neo.turnstile.urlopen', return_value=http_response(valid_response('csrf-test') | change)):
                with self.assertRaises(TurnstileError):
                    TurnstileConfig.from_env(ENV).verify('browser-token', 'csrf-test')

    def test_network_and_provider_errors_fail_closed_without_exposing_secret(self):
        settings = TurnstileConfig.from_env(ENV)
        for failure in (URLError('private provider details'), TimeoutError('private provider details'),
                        IncompleteRead(b'private provider details')):
            with patch('ai_neo.turnstile.urlopen', side_effect=failure), self.assertRaises(TurnstileError) as caught:
                settings.verify('browser-token', 'csrf-test')
            self.assertTrue(caught.exception.unavailable)
            self.assertNotIn('private', str(caught.exception))
        for response in ([], {'success': False, 'error-codes': ['invalid-input-secret']}, {'success': False, 'error-codes': ['internal-error']}):
            with patch('ai_neo.turnstile.urlopen', return_value=http_response(response)), self.assertRaises(TurnstileError) as caught:
                settings.verify('browser-token', 'csrf-test')
            self.assertTrue(caught.exception.unavailable)
        response = http_response({})
        response.__enter__.return_value.read.return_value = b'not json'
        with patch('ai_neo.turnstile.urlopen', return_value=response), self.assertRaises(TurnstileError) as caught:
            settings.verify('browser-token', 'csrf-test')
        self.assertTrue(caught.exception.unavailable)
