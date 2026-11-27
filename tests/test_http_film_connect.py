import base64
import hashlib
import re
from html import unescape
from unittest.mock import patch
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import Request
from ai_neo import film_mcp
from ai_neo.film_mcp import oauth
from support.http import Browser, CompanyCase


AUTH = {key: 'https://ai-film.tiemnet.fun/oauth/' + path for key, path in (
    ('authorization_endpoint', 'authorize'), ('registration_endpoint', 'register'), ('token_endpoint', 'token'))}
AUTH['scopes_supported'] = ['film:read', 'film:draft', 'film:review']


class FilmConnectHTTPTests(CompanyCase):
    def setUp(self):
        super().setUp()
        _, _, self.root = self.owner.create_company('Film connect', 'liem_movie_v1')
        self.cid = self.root.rsplit('/', 1)[-1]
        self.endpoint = self.root + '/film/connect'

    def test_post_returns_navigation_document_and_pkce_callback_completes(self):
        with patch.dict('os.environ', PUBLIC_BASE_URL=self.base), \
             patch.object(oauth, 'discover', return_value=AUTH), \
             patch.object(oauth, 'http_json', side_effect=[
                 ({'client_id': 'test-client'}, {}),
                 ({'access_token': 'test-access', 'refresh_token': 'test-refresh', 'expires_in': 3600}, {}),
             ]) as api:
            request = Request(self.base + self.endpoint, urlencode({'csrf': self.owner.csrf}).encode())
            with self.owner.opener.open(request) as response:
                self.assertEqual(response.status, 200)
                self.assertEqual(response.url, self.base + self.endpoint)
                self.assertIsNone(response.headers.get('Location'))
                policy = response.headers['Content-Security-Policy']
                self.assertIn("form-action 'self'", policy)
                self.assertNotIn('unsafe-inline', policy)
                self.assertNotIn('ai-film.tiemnet.fun', policy)
                self.assertEqual(response.headers['Cache-Control'], 'no-store')
                html = response.read().decode()
            self.assertIn('/static/film-connect.js', html)
            url = unescape(re.search(r'id="film-authorize" href="([^"]+)"', html)[1])
            query = parse_qs(urlsplit(url).query)
            self.assertEqual(query['redirect_uri'], [self.base + '/oauth/film/callback'])
            self.assertEqual(query['scope'], ['film:read film:draft film:review'])
            with self.server.store.connect() as db:
                pending = db.execute('SELECT * FROM film_oauth_pending WHERE company_id=?', (self.cid,)).fetchone()
                owner = pending['owner_id']
            challenge = base64.urlsafe_b64encode(hashlib.sha256(pending['verifier'].encode()).digest()).rstrip(b'=').decode()
            self.assertEqual(query['code_challenge'], [challenge])
            self.assertNotIn(pending['verifier'], html)
            self.assertIsNone(self.server.store.film_connection(owner, self.cid))
            callback = '/oauth/film/callback?' + urlencode({'state': query['state'][0], 'code': 'test-code'})
            outsider = self.visitor('film-outsider@example.test')
            self.assertEqual(outsider.request(callback)[0], 404)
            status, html, path = self.owner.request(callback)
            self.assertEqual(status, 200)
            self.assertTrue(path.endswith('/settings#film-studio'))
            self.assertIn('Đã kết nối.', html)
            self.assertEqual(api.call_args.kwargs['form'], True)
            self.assertEqual(api.call_args.args[1]['code_verifier'], pending['verifier'])
            self.assertEqual(self.server.store.film_connection(owner, self.cid)['access_token'], 'test-access')
            self.assertEqual(self.owner.request(callback)[0], 404)
            self.assertEqual(api.call_count, 2)
        status, script, _ = self.owner.request('/static/film-connect.js')
        self.assertEqual(status, 200)
        self.assertIn('window.location.replace', script)

    def test_get_link_does_not_start_oauth_and_post_requires_owner_and_csrf(self):
        with patch.object(film_mcp, 'start_oauth') as start:
            status, _, path = self.owner.request(self.endpoint)
            self.assertEqual(status, 200)
            self.assertTrue(path.endswith('/settings#film-studio'))
            guest = Browser(self.base)
            self.assertTrue(guest.request(self.endpoint)[2].endswith('/login'))
            outsider = self.visitor('connect-outsider@example.test')
            self.assertEqual(outsider.request(self.endpoint)[0], 404)
            self.assertEqual(outsider.post(self.endpoint)[0], 404)
            self.assertEqual(self.owner.request(self.endpoint, {'csrf': 'wrong'})[0], 403)
            start.assert_not_called()
        with self.server.store.connect() as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM film_oauth_pending').fetchone()[0], 0)

    def test_discovery_failure_shows_error_without_navigation_script(self):
        with patch.object(oauth, 'discover', side_effect=film_mcp.FilmMCPError('Gateway chưa sẵn sàng')):
            status, html, _ = self.owner.post(self.endpoint)
        self.assertEqual(status, 502)
        self.assertIn('Gateway chưa sẵn sàng', html)
        self.assertNotIn('/static/film-connect.js', html)

    def test_capabilities_are_owner_only_and_distinguish_plan_schemas(self):
        tools = [dict(name='film_create_project', inputSchema=dict(type='object',
                    properties={'workspaceId': {}, 'name': {}}, required=['workspaceId', 'name']))]
        endpoint = self.root + '/film/connection'
        with patch.object(film_mcp, 'list_tools', return_value=tools) as discovery, \
             patch.object(film_mcp, 'call_tool') as call:
            outsider = self.visitor('capabilities-outsider@example.test')
            self.assertEqual(outsider.request(endpoint)[0], 404)
            discovery.assert_not_called()
            self.assertTrue(Browser(self.base).request(endpoint)[2].endswith('/login'))
            status, html, _ = self.owner.request(endpoint)
            self.assertEqual(status, 200)
            self.assertIn('Đọc được 1 công cụ', html)
            self.assertIn('Schema chưa khớp worker kế hoạch', html)
            self.assertIn('film_sync_plan_artifact', html)
            self.assertIn('Đồng bộ kế hoạch tự động chưa đủ', html)
            call.assert_not_called()
