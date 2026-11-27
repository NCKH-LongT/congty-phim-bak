"""Companies HTTP routes; return True after handling a request."""

import json
from http import HTTPStatus
import sqlite3
import re
from html import escape as h
from urllib.parse import parse_qs, urlsplit, urlencode
from ai_neo.web.patterns import ID
from ai_neo.views.layout import layout, workspace_nav, csrf_input
from ai_neo.store import NotFound
from ai_neo.store.company_deletion import CompanyHasActiveWork
from ai_neo.web.patterns import (
    COMPANY_PATH,
    CONVERT_PATH,
    DEPARTMENT_PATH,
    ROLE_PATH,
    LAYOUT_PATH,
    LAYOUT_ACTION_PATH,
    SETTINGS_PATH,
    INSIGHTS_PATH,
    RECRUIT_PATH,
    RECRUIT_ACTION_PATH,
    FIRE_PATH,
)
from ai_neo.web.validation import InvalidRequest, field


class CompaniesRoutes:
    def read_companies(self, user):
        path = self.path_only
        if path == '/admin/deleted-companies':
            if not user or user['role'] != 'admin':
                raise NotFound
            query = parse_qs(urlsplit(self.path).query)
            company_filter = query.get('company', [''])[0]
            before = query.get('before', ['0'])[0]
            if company_filter and not re.fullmatch(ID, company_filter):
                raise InvalidRequest('Mã công ty cần là UUID.')
            if not before.isascii() or not before.isdigit() or len(before) > 16:
                raise InvalidRequest('Mốc nhật ký không hợp lệ.')
            rows = self.server.store.deleted_company_logs(user['id'], company_filter, int(before))
            holds = self.server.store.deleted_company_holds(user['id'])
            hold_rows = ''.join(f'''<li><strong>{h(row['company_name'])} · {h(row['id'])}</strong>
                <p>Tài khoản <code>{h(row['user_id'])}</code> · đang giữ {row['credits']} credit · {h(row['details'])}</p>
                <form method="post" action="/admin/deleted-company-holds/{h(row['id'])}/settle" class="stack">
                {csrf_input(self.csrf)}<label>Credit thực tế cần thu (0–{row['credits']})
                <input name="charged" type="number" min="0" max="{row['credits']}" required></label>
                <label>Bằng chứng đối soát<input name="reason" minlength="10" maxlength="1000" required></label>
                <button>Hoàn tất đối soát khoản giữ</button></form></li>''' for row in holds)
            items = ''.join(f'<tr><td>{h(row["created_at"])}</td><td>{h(row["company_name"])}</td>'
                            f'<td>{h(row["company_ref"])}</td><td>{h(row["event"])}</td>'
                            f'<td>{h(row["detail"])}</td></tr>' for row in rows)
            next_link = ('<p><a href="/admin/deleted-companies?' + h(urlencode(
                {'company':company_filter,'before':rows[-1]['id']}), quote=True) +
                '">Xem nhật ký cũ hơn</a></p>' if len(rows) == 100 else '')
            content = ('<h1>Nhật ký công ty đã xóa</h1><p>Chỉ admin xem được metadata vận hành; '
                       'dữ liệu công việc và nội dung workflow đã được xóa.</p>'
                       '<h2>Khoản credit chờ đối soát</h2><p>Kiểm tra trực tiếp với nhà cung cấp trước khi thu hoặc hoàn khoản giữ.</p>'
                       + '<ul>' + (hold_rows or '<li>Không có khoản chờ đối soát.</li>') + '</ul>'
                       '<form method="get" action="/admin/deleted-companies"><label>Lọc theo ID công ty'
                       f'<input name="company" value="{h(company_filter)}" maxlength="36"></label>'
                       '<button>Lọc</button></form>'
                       '<table><thead><tr><th>Thời điểm</th><th>Công ty</th><th>ID</th><th>Sự kiện</th>'
                       '<th>Chi tiết</th></tr></thead><tbody>' + items + '</tbody></table>' + next_link)
            self.html(layout('Nhật ký công ty đã xóa', content,
                             workspace_nav(user,self.server.store.companies(user['id']),self.csrf)))
            return True
        company_match = COMPANY_PATH.fullmatch(path)
        if company_match:
            if user:
                self.show_company(user, company_match[1])
            else:
                self.redirect("/login")
            return True
        layout_match = LAYOUT_PATH.fullmatch(path)
        if layout_match:
            self.show_office_layout(user, layout_match[1]) if user else self.redirect("/login")
            return True
        settings_match = SETTINGS_PATH.fullmatch(path)
        if settings_match:
            if not user:
                self.redirect("/login")
                return True
            self.show_settings(user, settings_match[1])
            return True
        insights_match = INSIGHTS_PATH.fullmatch(path)
        if insights_match:
            if not user:
                self.redirect("/login")
                return True
            self.show_insights(user, insights_match[1])
            return True
        return False

    def write_companies(self, user, form):
        path = self.path_only
        store = self.server.store
        settle = re.fullmatch(r'/admin/deleted-company-holds/((?:direct|image):[A-Za-z0-9_-]{1,100})/settle', path)
        if settle:
            try:
                store.settle_deleted_company_hold(user['id'], settle[1], form.get('charged', ''), form.get('reason', ''))
            except ValueError as error:
                raise InvalidRequest(str(error)) from error
            self.redirect('/admin/deleted-companies')
            return True
        if path == "/companies":
            if user['role'] != 'admin' and any(key in form for key in ('owner_id', 'worker_limit', 'job_limit')):
                raise InvalidRequest('Chỉ admin được chọn chủ công ty và thay đổi hạn mức tài nguyên.', 403)
            name = form.get("name", "")
            template = form.get("template", "")
            try:
                name = field(form, "name", 100)
                if template not in ("film_studio_v1", "film_studio_v2", "liem_movie_v1", "empty"):
                    raise InvalidRequest("Vui lòng chọn mẫu tổ chức hợp lệ.")
            except InvalidRequest as error:
                self.show_companies(user, error.message, name[:100], template, form)
                return True
            owner_id = (form.get('owner_id') or user['id']) if user['role'] == 'admin' else user['id']
            try:
                company_id = store.create_company(owner_id, name, template,
                    admin_id=user['id'] if user['role'] == 'admin' else None,
                    workers=form.get('worker_limit') or None, jobs=form.get('job_limit') or None)
            except ValueError as error:
                self.show_companies(user, str(error), name, template, form)
                return True
            self.redirect(f"/companies/{company_id}" if owner_id == user['id'] else f'/admin/users#user-{owner_id}')
            return True
        delete = re.fullmatch(fr'/companies/({ID})/delete', path)
        if delete:
            try:
                store.delete_company(user['id'], delete[1], field(form, 'confirmation', 100),
                                     confirm_active=form.get('confirm_active', ''))
            except CompanyHasActiveWork as pending:
                items = ''.join(f'<li><strong>{h(item["kind"])} · {h(item["label"])}</strong> '
                                f'· {h(item["status"])} · <code>{h(item["id"])}</code></li>' for item in pending.work)
                changed = '<p class="error">Danh sách đã thay đổi; hãy xem lại trước khi xác nhận.</p>' if pending.changed else ''
                cancel_url = (f'/companies/{delete[1]}/settings#delete-company' if user['id'] == pending.company['owner_id']
                              else f'/admin/n8n/{delete[1]}')
                content = (f'<h1>Xác nhận xóa {h(pending.company["name"])}</h1>{changed}'
                    f'<p>Có {len(pending.work)} công việc hoặc lượt chưa đối soát:</p><ul>{items}</ul>'
                    '<p>Xác nhận sẽ xóa công ty và các công việc trong hệ thống. Lượt đã gửi tới nhà cung cấp '
                    'có thể vẫn chạy hoặc phát sinh phí. Credit đang giữ sẽ tiếp tục được giữ để quản trị viên đối soát.</p>'
                    f'<form method="post" action="/companies/{h(delete[1])}/delete" class="stack">{csrf_input(self.csrf)}'
                    f'<input type="hidden" name="confirmation" value="{h(pending.company["name"])}">'
                    f'<input type="hidden" name="confirm_active" value="{h(pending.fingerprint)}">'
                    '<button>Xác nhận xóa công ty và các job</button></form>'
                    f'<p><a href="{h(cancel_url)}">Quay lại</a></p>')
                self.html(layout('Xác nhận xóa công ty', content,
                                 workspace_nav(user, store.companies(user['id']), self.csrf)), status=400)
                return True
            except ValueError as error:
                raise InvalidRequest(str(error)) from error
            self.redirect('/')
            return True
        convert_match = CONVERT_PATH.fullmatch(path)
        if convert_match:
            try:
                store.convert_company_six_room(user["id"], convert_match[1])
            except ValueError as error:
                raise InvalidRequest(str(error))
            self.redirect(f"/companies/{convert_match[1]}")
            return True

        layout_action = LAYOUT_ACTION_PATH.fullmatch(path)
        if layout_action:
            company_id, action = layout_action.groups()
            try:
                revision = int(form.get("revision", "-1"))
                if revision < 0:
                    raise ValueError("Revision không hợp lệ")
                if action == "save":
                    raw = form.get("layout", "")
                    if len(raw) > 60000:
                        raise ValueError("Sơ đồ quá lớn")
                    result = store.save_office_layout(user["id"], company_id, json.loads(raw), revision)
                else:
                    result = store.publish_office_layout(user["id"], company_id, revision)
                self.respond(json.dumps({"revision": result}).encode(), content_type="application/json; charset=utf-8")
            except (ValueError, json.JSONDecodeError) as error:
                self.respond(json.dumps({"error": str(error)}, ensure_ascii=False).encode(),
                             HTTPStatus.CONFLICT if "tải lại" in str(error) or "bản nháp" in str(error) else HTTPStatus.BAD_REQUEST,
                             content_type="application/json; charset=utf-8")
            return True
        fire_match = FIRE_PATH.fullmatch(path)
        if fire_match:
            store.fire_agent(user["id"], fire_match[1], fire_match[2])
            self.redirect(f"/companies/{fire_match[1]}/settings#agents")
            return True
        recruit_match = RECRUIT_PATH.fullmatch(path)
        if recruit_match:
            role_id = field(form, "role_id", 36)
            name = field(form, "name", 80)
            problem = field(form, "problem", 1200)
            goal = field(form, "goal", 1200)
            appearance = form.get("appearance", "0")
            if appearance not in tuple(str(i) for i in range(8)):
                raise InvalidRequest("Hình nhân vật chưa hợp lệ.")
            store.create_recruitment(user["id"], recruit_match[1], role_id, name, int(appearance),
                                     problem, goal, form.get("source_agent_id", ""))
            self.redirect(f"/companies/{recruit_match[1]}/settings#recruitment")
            return True
        recruit_action = RECRUIT_ACTION_PATH.fullmatch(path)
        if recruit_action:
            company_id, request_id, action = recruit_action.groups()
            if action == "update":
                store.update_recruitment(user["id"], company_id, request_id, field(form, "prompt", 4000))
            else:
                store.hire_recruitment(user["id"], company_id, request_id)
            self.redirect(f"/companies/{company_id}/settings#recruitment")
            return True
        department_match = DEPARTMENT_PATH.fullmatch(path)
        role_match = ROLE_PATH.fullmatch(path)
        if department_match or role_match:
            company_id = (department_match or role_match)[1]
            try:
                responsibilities = field(form, "responsibilities", 1200)
                if department_match:
                    name = field(form, "name", 100)
                    department_id = store.add_department(user["id"], company_id, name, responsibilities)
                else:
                    department_id = role_match[2]
                    title = field(form, "title", 100)
                    store.add_role(user["id"], company_id, department_id, title, responsibilities)
            except InvalidRequest as error:
                self.show_company(user, company_id, error.message)
                return True
            except sqlite3.IntegrityError:
                self.show_company(user, company_id, "Tên đã được dùng trong phạm vi này.")
                return True
            self.redirect(f"/companies/{company_id}#d-{department_id}")
            return True
        return False
