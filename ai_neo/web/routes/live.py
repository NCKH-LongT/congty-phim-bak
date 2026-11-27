"""Authenticated, bounded SSE streams; no model calls and no long DB locks."""

import json
import logging
import re
import time
from ai_neo.errors import NotFound
from ai_neo.web.patterns import ID


LIVE_PATH = re.compile(fr'/companies/({ID})/events')
STREAM_SECONDS = 55
CHECK_SECONDS = 1
HEARTBEAT_SECONDS = 10


class LiveRoutes:
    def read_live(self, user):
        match = LIVE_PATH.fullmatch(self.path_only)
        if not match:
            return False
        if not user:
            self.respond(b'{"error":"login_required"}', 401, content_type='application/json')
            return True
        if self.headers.get('Sec-Fetch-Site') == 'cross-site':
            self.respond(b'', 403)
            return True
        store, company = self.server.store, match[1]
        revision = store.company_live_revision(user['id'], company)
        if not self.server.live_slots.acquire(blocking=False):
            self.respond(b'{"error":"live_busy"}', 503, content_type='application/json')
            return True
        try:
            self.close_connection = True
            self.connection.settimeout(5)
            self.send_response(200)
            self.send_header('Content-Type', 'text/event-stream; charset=utf-8')
            self.send_header('Cache-Control', 'no-cache, no-transform')
            self.send_header('X-Accel-Buffering', 'no')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.send_header('Connection', 'close')
            for cookie in self.outgoing_cookies:
                self.send_header('Set-Cookie', cookie)
            self.end_headers()
            self.wfile.write(b'retry: 3000\n\n')
            sent, deadline = None, time.monotonic() + STREAM_SECONDS
            heartbeat = time.monotonic()
            while time.monotonic() < deadline:
                # Recheck session and ownership while the connection is open.
                current = store.session_user(self.session_token)
                if not current or current['id'] != user['id']:
                    self.wfile.write(b'event: signed-out\ndata: {}\n\n')
                    self.wfile.flush()
                    break
                revision = store.company_live_revision(user['id'], company)
                if revision != sent:
                    payload = json.dumps({'revision': revision})
                    self.wfile.write(f'id: {revision}\nevent: change\ndata: {payload}\n\n'.encode())
                    self.wfile.flush()
                    sent = revision
                if time.monotonic() - heartbeat >= HEARTBEAT_SECONDS:
                    self.wfile.write(b': heartbeat\n\n')
                    self.wfile.flush()
                    heartbeat = time.monotonic()
                time.sleep(CHECK_SECONDS)
        except (BrokenPipeError, ConnectionResetError, TimeoutError, NotFound):
            pass
        except Exception:
            # Headers are already sent; let EventSource reconnect, never append an HTTP error.
            logging.getLogger(__name__).exception('Realtime stream interrupted for company %s', company)
        finally:
            self.server.live_slots.release()
        return True
