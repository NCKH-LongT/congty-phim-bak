"""Login rendering and verification before any password check or session creation."""

import secrets
from ai_neo import views
from ai_neo.store import SESSION_DURATION
from ai_neo.turnstile import TurnstileError
from ai_neo.web.patterns import CSRF_COOKIE, EMAIL, SESSION_COOKIE


class AuthMixin:
    def show_login(self, message='', email='', status=200):
        self.html(views.auth_page('login', self.csrf, message, email,
                                 turnstile=self.server.turnstile), status)

    def authenticate(self, form):
        store = self.server.store
        email = form.get('email', '').strip().casefold()
        password = form.get('password', '')
        message = ''
        if len(email) > 254 or not EMAIL.fullmatch(email):
            message = 'Vui lòng nhập email hợp lệ.'
        elif not password or len(password) > 128:
            message = 'Vui lòng nhập mật khẩu, tối đa 128 ký tự.'
        if message:
            self.show_login(message, email[:254], 400)
            return
        if self.server.turnstile.enabled:
            token = form.get('cf-turnstile-response', '')
            try:
                self.server.turnstile.verify(token, self.csrf)
                if not store.consume_turnstile_token(token):
                    raise TurnstileError('Xác minh đã được dùng. Vui lòng xác minh lại.')
            except TurnstileError as error:
                self.show_login(str(error), email, 503 if error.unavailable else 400)
                return
        user_id = store.check_credentials(email, password)
        if user_id is None:
            self.show_login('Email hoặc mật khẩu chưa đúng.', email, 400)
            return
        self.set_cookie(SESSION_COOKIE, store.start_session(user_id), SESSION_DURATION)
        self.set_cookie(CSRF_COOKIE, secrets.token_urlsafe(32), SESSION_DURATION)
        self.redirect('/')
