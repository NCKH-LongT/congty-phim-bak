from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from urllib.error import URLError
from ai_neo.store import Store
from ai_neo.turnstile import TurnstileConfig
from support.http import Browser, CompanyCase
from support.turnstile import ENV, valid_response, http_response


class TurnstileHTTPTests(CompanyCase):
    def setUp(self):
        super().setUp()
        self.server.turnstile = TurnstileConfig.from_env(ENV)
        self.guest = Browser(self.base)
        self.guest.request('/login')

    def login(self, token='', password='a long test password'):
        return self.guest.post('/login', email='owner@example.com', password=password,
                               **{'cf-turnstile-response': token})

    def test_widget_and_csp_are_only_on_login_and_secret_never_rendered(self):
        with self.guest.opener.open(self.base + '/login') as response:
            html = response.read().decode()
            policy = response.headers['Content-Security-Policy']
        self.assertIn('data-sitekey="production-sitekey"', html)
        self.assertIn('/static/login.js', html)
        self.assertIn('id="login-submit" disabled', html)
        self.assertIn('Thử xác minh lại', html)
        self.assertNotIn(ENV['TURNSTILE_PRODUCTION_SECRET_KEY'], html)
        self.assertIn('frame-src https://challenges.cloudflare.com', policy)
        self.assertNotIn('unsafe-inline', policy)
        self.assertNotIn('unsafe-eval', policy)
        with self.owner.opener.open(self.base + '/account/usage') as response:
            self.assertNotIn('challenges.cloudflare.com', response.headers['Content-Security-Policy'])
            self.assertNotIn('/static/login.js', response.read().decode())
        self.assertEqual(self.guest.request('/static/login.js')[0], 200)

    def test_direct_post_without_captcha_or_csrf_cannot_check_password(self):
        with patch.object(self.server.store, 'check_credentials') as password, patch('ai_neo.turnstile.urlopen') as verify:
            self.assertEqual(self.login()[0], 400)
            self.assertEqual(self.login('x' * 2049)[0], 400)
            self.assertEqual(self.guest.request('/login', {'email': 'owner@example.com', 'password': 'a long test password',
                                                        'cf-turnstile-response': 'token'})[0], 403)
            password.assert_not_called()
            verify.assert_not_called()

    def test_valid_captcha_creates_session_but_reuse_is_rejected(self):
        with patch('ai_neo.turnstile.urlopen', return_value=http_response(valid_response(self.guest.csrf))):
            status, _, path = self.login('same-token')
        self.assertEqual(status, 200)
        self.assertEqual(path, self.base + '/')
        self.guest.post('/logout')
        # Even if Cloudflare has not converged its redemption state, SQLite rejects reuse.
        with patch('ai_neo.turnstile.urlopen', return_value=http_response(valid_response(self.guest.csrf))), \
             patch.object(self.server.store, 'check_credentials') as password:
            self.assertEqual(self.login('same-token')[0], 400)
            password.assert_not_called()

    def test_captcha_failure_wrong_context_and_outage_do_not_create_sessions(self):
        for result, status in (({'success': False}, 400), (valid_response('wrong-session'), 400)):
            with patch('ai_neo.turnstile.urlopen', return_value=http_response(result)), \
                 patch.object(self.server.store, 'check_credentials') as password:
                self.assertEqual(self.login('token')[0], status)
                password.assert_not_called()
        with patch('ai_neo.turnstile.urlopen', side_effect=URLError('private detail')), \
             patch.object(self.server.store, 'check_credentials') as password:
            status, html, _ = self.login('token')
            self.assertEqual(status, 503)
            self.assertNotIn('private detail', html)
            self.assertIn('value="owner@example.com"', html)
            self.assertIn('id="login-submit" disabled', html)
            password.assert_not_called()
        self.assertIn('/login', self.guest.request('/account/usage')[2])

    def test_wrong_password_consumes_captcha_and_new_token_can_retry(self):
        for token, password, expected in (('first-token', 'wrong-password', 400),
                                          ('first-token', 'a long test password', 400),
                                          ('second-token', 'a long test password', 200)):
            with patch('ai_neo.turnstile.urlopen', return_value=http_response(valid_response(self.guest.csrf))):
                status, html, _ = self.login(token, password)
                self.assertEqual(status, expected)
                self.assertNotIn('value="wrong-password"', html)

    def test_redemption_is_atomic_and_survives_restart(self):
        store = self.server.store
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(store.consume_turnstile_token, ['racing-token'] * 2))
        self.assertEqual(sorted(results), [False, True])
        self.assertFalse(Store(store.path).consume_turnstile_token('racing-token'))
        with store.connect() as db:
            row = db.execute('SELECT token_digest FROM turnstile_redemptions').fetchone()
            self.assertIsInstance(row['token_digest'], bytes)
            self.assertNotEqual(row['token_digest'], b'racing-token')
            db.execute('UPDATE turnstile_redemptions SET expires_at=0')
        self.assertTrue(store.consume_turnstile_token('a-new-token'))
        with store.connect() as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM turnstile_redemptions').fetchone()[0], 1)

    def test_disabled_mode_keeps_existing_login_and_no_cloudflare_resource(self):
        self.server.turnstile = TurnstileConfig()
        status, html, _ = self.guest.request('/login')
        self.assertEqual(status, 200)
        self.assertNotIn('challenges.cloudflare.com', html)
        with patch('ai_neo.turnstile.urlopen') as verify:
            self.assertEqual(self.login()[0], 200)
            verify.assert_not_called()
