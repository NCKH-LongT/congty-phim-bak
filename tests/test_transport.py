from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import os
import socket
from threading import Thread
import unittest
from unittest.mock import Mock, patch
from urllib.error import URLError

from ai_neo.workers.transport import RequestNotSent, request_json, _RedirectTracker


class TransportFailureTests(unittest.TestCase):
    def test_provider_keys_are_not_forwarded_to_another_origin(self):
        from urllib.request import Request
        request = Request('https://generativelanguage.googleapis.com/v1/models/image:generateContent',
                          data=b'{}', headers={'x-goog-api-key': 'private-key', 'Authorization': 'Bearer private-token'})
        redirected = _RedirectTracker().redirect_request(request, None, 302, '', {}, 'https://other.test/result')
        self.assertNotIn('x-goog-api-key', {k.lower() for k in redirected.headers})
        self.assertNotIn('authorization', {k.lower() for k in redirected.headers})

    def test_initial_dns_failure_is_proven_not_sent(self):
        with patch('socket.getaddrinfo', side_effect=socket.gaierror(-5, 'No address associated with hostname')):
            with self.assertRaises(RequestNotSent):
                request_json('https://provider.invalid/v1/chat/completions', {'model': 'test'})

    def test_redirect_dns_failure_is_ambiguous_after_original_post_reached_server(self):
        posted = []
        class Redirect(BaseHTTPRequestHandler):
            def do_POST(self):
                posted.append(self.rfile.read(int(self.headers.get('Content-Length', 0))))
                self.send_response(302)
                self.send_header('Location', 'http://unresolved.invalid/result')
                self.end_headers()

            def log_message(self, *args):
                pass

        server = ThreadingHTTPServer(('127.0.0.1', 0), Redirect)
        self.addCleanup(server.server_close)
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 5)
        self.addCleanup(server.shutdown)
        lookup = socket.getaddrinfo
        def dns(host, *args, **kwargs):
            if host == 'unresolved.invalid':
                raise socket.gaierror(-5, 'No address associated with hostname')
            return lookup(host, *args, **kwargs)
        with patch.dict(os.environ, {'NO_PROXY': '*', 'no_proxy': '*'}), patch('socket.getaddrinfo', side_effect=dns):
            with self.assertRaises(RuntimeError) as error:
                request_json(f'http://127.0.0.1:{server.server_port}/send', {'model': 'test'})
        self.assertNotIsInstance(error.exception, RequestNotSent)
        self.assertEqual(len(posted), 1)

    def test_connection_timeout_and_reset_are_not_classified_as_safe_retry(self):
        for reason in (TimeoutError('timeout'), ConnectionResetError('reset')):
            with self.subTest(reason=reason), patch('ai_neo.workers.transport.build_opener') as opener:
                opener.return_value.open.side_effect = URLError(reason)
                with self.assertRaises(RuntimeError) as error:
                    request_json('https://provider.invalid', {})
                self.assertNotIsInstance(error.exception, RequestNotSent)

    def test_error_reading_existing_response_cannot_claim_request_was_not_sent(self):
        response = Mock()
        response.read.side_effect = URLError(socket.gaierror(-5, 'DNS error while reading'))
        with patch('ai_neo.workers.transport.build_opener') as opener:
            opener.return_value.open.return_value.__enter__.return_value = response
            with self.assertRaises(RuntimeError) as error:
                request_json('https://provider.invalid', {})
        self.assertNotIsInstance(error.exception, RequestNotSent)
