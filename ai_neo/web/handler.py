"""HTTP authentication, CSRF, error handling and ordered route dispatch."""

import hmac
import json
import os
from http import HTTPStatus
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler
import re
import secrets
import sqlite3
import logging
from urllib.parse import parse_qs, urlsplit, unquote
from ai_neo import mcp_server, views
from ai_neo.store import NotFound, SESSION_DURATION
from ai_neo.character_assets import MAX_AVATAR_BYTES
from ai_neo.resource_limits import ResourceLimitError
from ai_neo.web.patterns import (
    SESSION_COOKIE,
    CSRF_COOKIE,
    TOKEN,
    ID,
    CHARACTER_UPLOAD_PATH,
    LAYOUT_ACTION_PATH,
    SHOT_PART_PATH,
    AGENT_UPDATE_PATH,
    FILM_MANAGE_PATH,
    STUDIO_ACTION_PATH,
    STUDIO_JOB_PATH,
)
from ai_neo.web.assets import STATIC_FILES
from ai_neo.web.auth import AuthMixin
from ai_neo.web.security import content_security_policy
from ai_neo.web.validation import InvalidRequest
from ai_neo.web.pages import PagesMixin
from ai_neo.web.routes.office import OfficeRoutes
from ai_neo.web.routes.studio import StudioRoutes
from ai_neo.web.routes.film_models import FilmModelRoutes
from ai_neo.web.routes.direct_film import DirectFilmRoutes
from ai_neo.web.routes.assets import AssetsRoutes
from ai_neo.web.routes.accounts import AccountsRoutes
from ai_neo.web.routes.companies import CompaniesRoutes
from ai_neo.web.routes.production import ProductionRoutes
from ai_neo.web.routes.workflow import WorkflowRoutes
from ai_neo.web.routes.models import ModelsRoutes
from ai_neo.web.routes.model_catalog import ModelCatalogRoutes
from ai_neo.web.routes.tasks import TasksRoutes
from ai_neo.web.routes.activity import ActivityRoutes
from ai_neo.web.routes.live import LiveRoutes
from ai_neo.web.routes.billing import BillingRoutes
from ai_neo.web.routes.skills import SkillsRoutes, ACTION as SKILL_ACTION
from ai_neo.n8n.routes import N8nRoutes
from ai_neo.web.routes.iso import IsoRoutes


class Handler(
    AuthMixin,
    PagesMixin,
    OfficeRoutes,
    StudioRoutes,
    FilmModelRoutes,
    DirectFilmRoutes,
    AssetsRoutes,
    AccountsRoutes,
    CompaniesRoutes,
    ProductionRoutes,
    WorkflowRoutes,
    ModelsRoutes,
    ModelCatalogRoutes,
    TasksRoutes,
    ActivityRoutes,
    LiveRoutes,
    BillingRoutes,
    SkillsRoutes,
    N8nRoutes,
    IsoRoutes,
    BaseHTTPRequestHandler,
):
    def do_GET(self):
        self.handle_request("GET")

    def do_POST(self):
        self.handle_request("POST")

    def handle_request(self, method):
        self.outgoing_cookies = []
        try:
            self.path_only = urlsplit(self.path).path
            if method == "GET" and self.path_only == "/healthz":
                self.respond(b"ok", content_type="text/plain; charset=utf-8")
                return
            if self.path_only == "/mcp":
                self.handle_mcp(method)
                return
            if method == 'POST' and re.fullmatch(fr'/internal/iso/{ID}', self.path_only):
                from ai_neo.iso.runtime import callback
                size = int(self.headers.get('Content-Length','0'))
                if self.headers.get_content_type() != 'application/json' or not 0 < size <= 8192:
                    raise InvalidRequest('Sai envelope ISO.')
                result = callback(self.server.store,self.path_only.rsplit('/',1)[1],
                                  self.headers.get('X-ISO-Service',''),json.loads(self.rfile.read(size)))
                self.respond(json.dumps(result).encode(), content_type='application/json')
                return
            custom = re.fullmatch(r'/internal/custom-step/([0-9a-f-]{36})/([a-z][a-z0-9_]{1,39})', self.path_only)
            if method == 'POST' and custom:
                from ai_neo.iso.custom_runner import dispatch_step
                size = int(self.headers.get('Content-Length','0'))
                if self.headers.get_content_type() != 'application/json' or not 0 < size <= 4096:
                    raise InvalidRequest('Sai envelope bước custom.')
                result = dispatch_step(self.server.store,custom[1],custom[2],
                                       self.headers.get('X-Custom-Step',''),json.loads(self.rfile.read(size)))
                self.respond(json.dumps(result).encode(), content_type='application/json')
                return
            system_step = re.fullmatch(fr'/internal/system-workflow/({ID})/(iso|it|deputy)', self.path_only)
            if method == 'POST' and system_step:
                from ai_neo.iso.system_workflow import system_step as inspect_room
                size = int(self.headers.get('Content-Length', '0'))
                if size < 0 or size > 1024:
                    raise InvalidRequest('Yêu cầu workflow hệ thống quá lớn.')
                if size:
                    self.rfile.read(size)
                try:
                    result = inspect_room(self.server.store,system_step[1],system_step[2],
                                          self.headers.get('X-Liem-System-Key',''))
                except ValueError as error:
                    raise InvalidRequest(str(error), 403) from error
                self.respond(json.dumps(result,ensure_ascii=False).encode(),
                             content_type='application/json; charset=utf-8')
                return
            if method == 'POST' and self.path_only == '/payments/payos/webhook':
                self.handle_payos_webhook()
                return
            cookies = SimpleCookie()
            cookies.load(self.headers.get("Cookie", ""))
            self.session_token = self.cookie_token(cookies, SESSION_COOKIE)
            self.csrf = self.cookie_token(cookies, CSRF_COOKIE)
            if method == "POST" and self.upload_direct_film(
                    self.server.store.session_user(self.session_token)):
                return
            upload = CHARACTER_UPLOAD_PATH.fullmatch(self.path_only)
            if method == "POST" and upload:
                user = self.server.store.session_user(self.session_token)
                if not user:
                    raise InvalidRequest("Vui lòng đăng nhập lại.", HTTPStatus.UNAUTHORIZED)
                submitted = self.headers.get("X-CSRF-Token", "")
                if not self.csrf or not TOKEN.fullmatch(submitted) or not hmac.compare_digest(self.csrf, submitted):
                    raise InvalidRequest("Hãy tải lại trang và thử lại.", HTTPStatus.FORBIDDEN)
                self.server.store.company(user["id"], upload[1])
                size = int(self.headers.get("Content-Length", "0"))
                if not 0 < size <= MAX_AVATAR_BYTES:
                    raise InvalidRequest("File GLB tối đa 25 MB.", HTTPStatus.REQUEST_ENTITY_TOO_LARGE)
                try:
                    asset = self.server.store.upload_character_asset(user["id"], upload[1],
                        unquote(self.headers.get("X-Asset-Name", "character.glb")), self.rfile.read(size))
                    self.respond(json.dumps(asset, ensure_ascii=False).encode(), 201, content_type="application/json")
                except ValueError as error:
                    self.respond(json.dumps({"error": str(error)}, ensure_ascii=False).encode(), 400,
                                 content_type="application/json")
                return
            if method == "GET" and self.path_only in STATIC_FILES:
                static_file, content_type = STATIC_FILES[self.path_only]
                self.respond(static_file.read_bytes(), content_type=content_type)
                return
            if method == "POST":
                form = self.read_form()
                submitted = form.get("csrf", "")
                if not self.csrf or not TOKEN.fullmatch(submitted) or not hmac.compare_digest(self.csrf, submitted):
                    raise InvalidRequest("Hãy tải lại trang và gửi lại biểu mẫu.", HTTPStatus.FORBIDDEN)
            elif not self.csrf:
                self.csrf = secrets.token_urlsafe(32)
                self.set_cookie(CSRF_COOKIE, self.csrf, SESSION_DURATION)

            user = self.server.store.session_user(self.session_token)
            if method == "GET":
                if self.read_live(user):
                    return
                self.read_route(user)
            else:
                self.write_route(user, form)
        except NotFound:
            self.html(views.message_page("Không tìm thấy", "Trang này không có trong tài khoản của bạn."), 404)
        except ResourceLimitError as error:
            self.respond(json.dumps({'error':str(error)}, ensure_ascii=False).encode(), 429, content_type='application/json; charset=utf-8')
        except InvalidRequest as error:
            self.html(views.message_page("Yêu cầu chưa hợp lệ", error.message), error.status)
        except (CookieError, ValueError):
            self.html(views.message_page("Yêu cầu chưa hợp lệ", "Hãy tải lại trang và thử lại."), 400)
        except (BrokenPipeError, ConnectionResetError):
            # A disconnected browser must not terminate a queued chat job.
            pass
        except sqlite3.OperationalError:
            logging.getLogger(__name__).exception('Database unavailable: %s', self.path_only)
            self.respond(json.dumps({'error': 'Dữ liệu đang bận hoặc chưa sẵn sàng. Hãy thử lại sau vài giây.'},
                         ensure_ascii=False).encode(), 503, content_type='application/json; charset=utf-8')
        except Exception:
            # Leave the traceback in Docker logs instead of closing the socket
            # without a response (which the reverse proxy reports as 502).
            logging.getLogger(__name__).exception('Request failed: %s', self.path_only)
            self.respond(json.dumps({'error': 'Máy chủ gặp lỗi xử lý. Quản trị viên có thể kiểm tra log web.'},
                         ensure_ascii=False).encode(), 500, content_type='application/json; charset=utf-8')

    @staticmethod
    def cookie_token(cookies, key):
        entry = cookies.get(key)
        return entry.value if entry and TOKEN.fullmatch(entry.value) else ""

    def set_cookie(self, name, value, max_age):
        cookie = SimpleCookie()
        cookie[name] = value
        cookie[name]["path"] = "/"
        cookie[name]["max-age"] = max_age
        cookie[name]["httponly"] = True
        cookie[name]["samesite"] = "Lax"
        if self.server.secure_cookies:
            cookie[name]["secure"] = True
        self.outgoing_cookies.append(cookie[name].OutputString())

    def read_form(self):
        if self.headers.get_content_type() != "application/x-www-form-urlencoded":
            raise InvalidRequest("Định dạng biểu mẫu không hợp lệ.", HTTPStatus.UNSUPPORTED_MEDIA_TYPE)
        size = int(self.headers.get("Content-Length", "0"))
        large_form = any(pattern.fullmatch(self.path_only) for pattern in
                         (STUDIO_ACTION_PATH, STUDIO_JOB_PATH, AGENT_UPDATE_PATH, SKILL_ACTION))
        large_form = large_form or bool(re.fullmatch(
            fr'/companies/{ID}/direct-film/{ID}/{ID}/subtitles/{ID}/approve',self.path_only))
        limit = 1048576 if FILM_MANAGE_PATH.fullmatch(self.path_only) else 262144 if large_form else 65536 if (
            LAYOUT_ACTION_PATH.fullmatch(self.path_only) or SHOT_PART_PATH.fullmatch(self.path_only)) else 16384
        if not 0 < size <= limit:
            raise InvalidRequest("Biểu mẫu vượt kích thước cho phép.", HTTPStatus.REQUEST_ENTITY_TOO_LARGE)
        studio_answer = STUDIO_JOB_PATH.fullmatch(self.path_only)
        fields_limit = 64 if studio_answer and studio_answer[3] == 'answer' else 24
        pairs = parse_qs(self.rfile.read(size).decode("utf-8"), keep_blank_values=True, max_num_fields=fields_limit)
        if any(len(values) != 1 for values in pairs.values()):
            raise InvalidRequest("Biểu mẫu có trường bị lặp.")
        return {key: values[0] for key, values in pairs.items()}

    def handle_mcp(self, method):
        if method != "POST":
            self.respond(b"", HTTPStatus.METHOD_NOT_ALLOWED, content_type="application/json")
            return
        public = urlsplit(os.environ.get("PUBLIC_BASE_URL", "http://127.0.0.1:8000"))
        origin = self.headers.get("Origin", "")
        if origin:
            parsed = urlsplit(origin)
            if parsed.scheme != public.scheme or parsed.netloc != public.netloc or parsed.path not in ("", "/"):
                self.respond(b'{"error":"Origin not allowed"}', HTTPStatus.FORBIDDEN, content_type="application/json")
                return
        authorization = self.headers.get("Authorization", "")
        token = authorization[7:] if authorization.startswith("Bearer ") else ""
        user = self.server.store.mcp_user(token)
        scope_company = None
        if user is None:
            user = self.server.store.n8n_mcp_user(token)
            scope_company = user['company_id'] if user else None
        if user is None:
            self.respond(b'{"error":"MCP token required"}', HTTPStatus.UNAUTHORIZED, content_type="application/json")
            return
        if self.headers.get_content_type() != "application/json":
            self.respond(b'{"error":"JSON required"}', HTTPStatus.UNSUPPORTED_MEDIA_TYPE, content_type="application/json")
            return
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 65536:
                raise ValueError
            payload = json.loads(self.rfile.read(size))
        except (ValueError, json.JSONDecodeError):
            self.respond(b'{"error":"Invalid JSON"}', HTTPStatus.BAD_REQUEST, content_type="application/json")
            return
        result = mcp_server.dispatch(self.server.store, user["id"], payload,
                                     allowed_tools={'neo_list_jobs'} if scope_company else None,
                                     scope_company=scope_company)
        if result is None:
            self.respond(b"", HTTPStatus.ACCEPTED, content_type="application/json")
        else:
            self.respond(json.dumps(result, ensure_ascii=False).encode(), content_type="application/json; charset=utf-8")

    def html(self, document, status=200):
        self.respond(document.encode(), status)

    def redirect(self, location):
        self.respond(b"", HTTPStatus.SEE_OTHER, location=location)

    def respond(self, body, status=200, *, content_type="text/html; charset=utf-8", location=None):
        frame_origin = getattr(self, 'frame_origin', '')
        self.frame_origin = ''
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "same-origin")
        editor_page = self.path_only == '/admin/n8n' or bool(re.fullmatch(fr'/companies/{ID}/n8n', self.path_only))
        challenge_page = self.path_only == '/login' or editor_page
        self.send_header('Content-Security-Policy', content_security_policy(
            self.server.turnstile.enabled and challenge_page, frame_origin))
        if location is not None:
            self.send_header("Location", location)
        for cookie in self.outgoing_cookies:
            self.send_header("Set-Cookie", cookie)
        self.end_headers()
        self.wfile.write(body)

    def respond_file(self, path, content_type):
        size = path.stat().st_size
        start, end, status = 0, size - 1, HTTPStatus.OK
        requested = self.headers.get("Range", "")
        if requested:
            match = re.fullmatch(r"bytes=(\d+)-(\d*)", requested)
            if not match:
                raise InvalidRequest("Khoảng byte chưa hợp lệ")
            start = int(match[1])
            end = min(size - 1, int(match[2])) if match[2] else size - 1
            if start > end or start >= size:
                raise InvalidRequest("Khoảng byte vượt dung lượng file")
            status = HTTPStatus.PARTIAL_CONTENT
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(end - start + 1))
        self.send_header("Accept-Ranges", "bytes")
        if status == HTTPStatus.PARTIAL_CONTENT:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "same-origin")
        self.send_header('Content-Security-Policy', content_security_policy())
        for cookie in self.outgoing_cookies:
            self.send_header("Set-Cookie", cookie)
        self.end_headers()
        with path.open("rb") as handle:
            handle.seek(start)
            remaining = end - start + 1
            while remaining:
                block = handle.read(min(262144, remaining))
                if not block:
                    break
                self.wfile.write(block)
                remaining -= len(block)

    def read_route(self, user):
        for route in (
            self.read_iso,
            self.read_n8n,
            self.read_skills,
            self.read_billing,
            self.read_activity,
            self.read_office,
            self.read_studio,
            self.read_direct_film,
            self.read_film_models,
            self.read_assets,
            self.read_model_catalog,
            self.read_accounts,
            self.read_companies,
            self.read_production,
            self.read_workflow,
        ):
            if route(user):
                return
        raise NotFound

    def write_route(self, user, form):
        path = self.path_only
        store = self.server.store
        if path == "/register":
            raise NotFound
        if path == "/login":
            if user:
                self.redirect("/")
            else:
                self.authenticate(form)
            return
        if not user:
            self.redirect("/login")
            return
        old_pipeline = re.match(fr"/companies/({ID})/(production(?:/|$)|workflow(?:/|$))", path)
        if old_pipeline:
            company, _ = store.company(user['id'], old_pipeline[1])
            if company['studio_profile']:
                job_path = re.match(fr"/companies/({ID})/workflow/jobs/({ID})(?:/|$)", path)
                if job_path:
                    job, _ = store.workflow_job(user['id'], company['id'], job_path[2])
                    if not job['plan_id']:
                        raise InvalidRequest('Workflow cũ chỉ để xem lịch sử. Hãy sử dụng kế hoạch Liêm Movie.')
                else:
                    raise InvalidRequest('Công ty phim chỉ dùng workflow Liêm Movie. Mở mục Kế hoạch phim.')
        for route in (
            self.write_n8n,
            self.write_iso,
            self.write_skills,
            self.write_billing,
            self.write_model_catalog,
            self.write_models,
            self.write_activity,
            self.write_studio,
            self.write_direct_film,
            self.write_film_models,
            self.write_office,
            self.write_accounts,
            self.write_companies,
            self.write_production,
            self.write_tasks,
            self.write_workflow,
        ):
            if route(user, form):
                return
        raise NotFound
