"""Accounts HTTP routes; return True after handling a request."""

from http import HTTPStatus
import re
import sqlite3
from decimal import Decimal, InvalidOperation
from urllib.parse import urlsplit
from ai_neo.store import NotFound
from ai_neo.resource_limits import DEFAULT_WORKERS, DEFAULT_JOBS
from ai_neo.web.patterns import (
    SESSION_COOKIE,
    EMAIL,
    ADMIN_USER_PATH,
    ADMIN_RESOURCES_PATH,
    ADMIN_ATTEMPT_PATH,
    ADMIN_INPUT_REVIEW_PATH,
    MCP_APPROVAL_PATH,
    ID,
)
from ai_neo.web.validation import InvalidRequest, field


class AccountsRoutes:
    def read_accounts(self, user):
        path = self.path_only
        if path == '/account/coins':
            if not user:
                self.redirect('/login')
                return True
            from ai_neo.views.coin_ecosystem import coin_ecosystem_page
            store = self.server.store
            companies = store.companies(user['id'])
            employees = {c['id']: store.agents_all(user['id'], c['id']) for c in companies}
            self.html(coin_ecosystem_page(user, companies, store.coin_ecosystem(user['id']), self.csrf,
                                          store.owner_coin_summary(user['id']), employees))
            return True
        if path == '/account/usage':
            if not user:
                self.redirect('/login')
                return True
            self.show_account_usage(user)
            return True
        if path == "/account/mcp":
            if not user:
                self.redirect("/login")
                return True
            self.show_mcp(user)
            return True
        approval_match = MCP_APPROVAL_PATH.fullmatch(path)
        if approval_match:
            if not user:
                self.redirect("/login")
                return True
            self.show_mcp_approval(user, approval_match[1])
            return True
        if path == "/login":
            if user:
                self.redirect("/")
            else:
                self.show_login()
            return True
        if path == "/register":
            raise NotFound
        if path == "/admin/users":
            if not user:
                self.redirect("/login")
                return True
            self.show_admin_users(user)
            return True
        if path == "/account/discord":
            if not user:
                self.redirect("/login")
                return True
            self.show_discord(user)
            return True
        if path == "/":
            if user:
                self.show_companies(user)
            else:
                self.redirect("/login")
            return True
        return False

    def write_accounts(self, user, form):
        path = self.path_only
        store = self.server.store
        coin_hire = re.fullmatch(fr'/companies/({ID})/coin-hire', path)
        if coin_hire:
            try:
                raw_amount = form.get('amount', '')
                if not re.fullmatch(r'[0-9]{1,7}', raw_amount):
                    raise ValueError('Số xu phải là số nguyên dương.')
                task = store.hire_with_coins(user['id'], coin_hire[1], field(form, 'agent_id', 36),
                    field(form, 'title', 180), form.get('brief', ''), int(raw_amount), field(form, 'request_id', 36))
            except ValueError as error:
                raise InvalidRequest(str(error)) from error
            self.redirect(f'/companies/{coin_hire[1]}/tasks/{task}')
            return True
        coin_interest = re.fullmatch(fr'/companies/({ID})/coin-interest', path)
        if coin_interest:
            try:
                value = Decimal(form.get('interest_percent', '')) * 100
                if not value.is_finite() or value != value.to_integral_value() or not 0 <= value <= 1000:
                    raise ValueError('Lãi suất cần từ 0% đến 10%, tối đa hai chữ số thập phân.')
                store.set_coin_interest(user['id'], coin_interest[1], int(value))
            except (InvalidOperation, ValueError) as error:
                raise InvalidRequest(str(error) or 'Lãi suất chưa hợp lệ.') from error
            self.redirect('/account/coins')
            return True
        if path == "/account/mcp":
            try:
                token = store.setup_mcp(user["id"], field(form, "passcode", 64))
            except ValueError as error:
                raise InvalidRequest(str(error))
            self.show_mcp(user, token)
            return True
        approval_match = MCP_APPROVAL_PATH.fullmatch(path)
        if approval_match:
            action = form.get("action", "")
            if action not in ("approve", "reject"):
                raise InvalidRequest("Hãy chọn duyệt hoặc từ chối.")
            try:
                valid = store.mcp_decide(user["id"], approval_match[1], form.get("passcode", ""), action == "approve")
            except ValueError as error:
                raise InvalidRequest(str(error))
            if not valid:
                raise InvalidRequest("Passcode không đúng.", HTTPStatus.FORBIDDEN)
            self.redirect(path)
            return True
        if path == "/logout":
            store.end_session(self.session_token)
            self.set_cookie(SESSION_COOKIE, "", 0)
            self.redirect("/login")
            return True
        if path == "/admin/users":
            if user["role"] != "admin":
                raise NotFound
            email = field(form, "email", 254).casefold()
            password = field(form, "password", 128)
            role = form.get("role", "")
            if not EMAIL.fullmatch(email) or len(password) < 12 or role not in ("admin", "user"):
                raise InvalidRequest("Email, mật khẩu từ 12 ký tự hoặc quyền tài khoản chưa hợp lệ.")
            try:
                store.create_user_by_admin(user["id"], email, password, role,
                    form.get('worker_limit', DEFAULT_WORKERS), form.get('job_limit', DEFAULT_JOBS))
            except sqlite3.IntegrityError:
                raise InvalidRequest("Email này đã được dùng.")
            except ValueError as error:
                raise InvalidRequest(str(error))
            self.redirect("/admin/users")
            return True
        admin_resources = ADMIN_RESOURCES_PATH.fullmatch(path)
        attempt_request = ADMIN_ATTEMPT_PATH.fullmatch(path)
        input_review = ADMIN_INPUT_REVIEW_PATH.fullmatch(path)
        if input_review:
            try:
                store.decide_studio_input_review(user['id'], field(form, 'company_id', 36), input_review[1],
                    int(form.get('revision', '0')), field(form, 'fingerprint', 64),
                    form.get('decision', ''), form.get('note', ''))
            except (ValueError, TypeError) as error:
                raise InvalidRequest(str(error))
            self.redirect('/admin/users#input-reviews')
            return True
        if attempt_request:
            try:
                store.decide_studio_attempt_request(user['id'], attempt_request[1], form.get('decision', ''),
                                                   form.get('limit', ''), form.get('note', ''))
            except ValueError as error:
                raise InvalidRequest(str(error))
            self.redirect('/admin/users#attempt-requests')
            return True
        if admin_resources:
            try:
                store.update_user_resources(user['id'], admin_resources[1], form.get('worker_limit', ''), form.get('job_limit', ''))
            except ValueError as error:
                raise InvalidRequest(str(error))
            self.redirect(f'/admin/users#user-{admin_resources[1]}')
            return True
        admin_update = ADMIN_USER_PATH.fullmatch(path)
        if admin_update:
            if user["role"] != "admin":
                raise NotFound
            try:
                store.update_user_by_admin(user["id"], admin_update[1], form.get("role", ""),
                                           form.get("is_active") == "1")
            except ValueError as error:
                raise InvalidRequest(str(error))
            self.redirect("/admin/users")
            return True
        if path == "/account/discord":
            webhook = form.get("webhook_url", "").strip()
            bot_token = form.get("bot_token", "").strip()
            channel_id = form.get("channel_id", "").strip()
            owner_discord_id = form.get("owner_discord_id", "").strip()
            if len(webhook) > 400:
                raise InvalidRequest("Discord webhook URL quá dài.")
            if webhook:
                parsed = urlsplit(webhook)
                if parsed.scheme != "https" or parsed.hostname not in ("discord.com", "discordapp.com") or not re.fullmatch(r"/api/webhooks/\d+/[A-Za-z0-9._-]+", parsed.path) or parsed.query or parsed.fragment:
                    raise InvalidRequest("Discord webhook URL chưa hợp lệ.")
            if len(bot_token) > 200 or not re.fullmatch(r"\d{17,22}|", channel_id) or not re.fullmatch(r"\d{17,22}|", owner_discord_id):
                raise InvalidRequest("Bot token hoặc Discord ID chưa hợp lệ.")
            store.save_discord_settings(user["id"], webhook, bot_token, channel_id, owner_discord_id,
                                        form.get("clear_webhook") == "1", form.get("clear_bot") == "1")
            self.redirect("/account/discord")
            return True
        if path == "/account/discord/test":
            from ai_neo.workers.transport import request_json
            settings = store.discord_settings(user['id'])
            if not settings['webhook_url']:
                raise InvalidRequest('Chưa cấu hình Discord webhook.')
            request_json(settings['webhook_url'], {'content': "✅ Liêm Studio đã kết nối Discord cho tài khoản này.",
                                                    'allowed_mentions': {'parse': []}}, timeout=15)
            self.redirect('/account/discord?test=sent')
            return True
        return False
