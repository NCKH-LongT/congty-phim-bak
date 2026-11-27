"""HTTP endpoints for company-scoped draft n8n assignments."""

import re
import json
from html import escape as h
from ai_neo.n8n.views import page, editor_panel
from ai_neo.n8n.editor import editor_origin
from ai_neo.turnstile import TurnstileError
from ai_neo.web.patterns import ID
from ai_neo.web.validation import InvalidRequest, field
from ai_neo.views.layout import layout, workspace_nav, csrf_input

PAGE = re.compile(fr'/companies/({ID})/n8n')
TEMPLATE = re.compile(fr'/companies/({ID})/n8n/company-template.json')
ACTION = re.compile(fr'/companies/({ID})/n8n/(save|({ID})/(remove|verify|run|director))')
ADMIN_COMPANY = re.compile(fr'/admin/n8n/({ID})')
ADMIN_PROVISION = re.compile(fr'/admin/n8n/({ID})/provision')
ADMIN_REVOKE = re.compile(fr'/admin/n8n/({ID})/revoke')
ADMIN_PUBLISH = re.compile(fr'/admin/n8n/({ID})/publish')
ADMIN_UNLOCK = '/admin/n8n/unlock'


class N8nRoutes:
    def read_n8n(self, user):
        if self.path_only == '/admin/n8n':
            if not user or user['role'] != 'admin':
                from ai_neo.errors import NotFound
                raise NotFound
            rows = self.server.store.admin_n8n_companies(user['id'])
            editor = editor_origin(user)
            self.frame_origin = editor
            granted = self.server.store.n8n_editor_granted(self.session_token, user['id'])
            editor_view, scripts = editor_panel(editor, self.csrf, self.server.turnstile,
                                                granted, '/admin/n8n')
            items = ''.join(f'<li><a href="/admin/n8n/{h(row["id"])}">{h(row["email"])} · {h(row["name"])}</a> · '
                            f'{h(row["workflow_id"] or "Chưa cấp")}</li>' for row in rows)
            self.html(layout('Quản trị n8n', '<h1>Cấp workflow n8n</h1>' + editor_view +
                             '<p><a href="/admin/deleted-companies">Nhật ký công ty đã xóa</a></p><ul>' + items + '</ul>',
                             workspace_nav(user, self.server.store.companies(user['id']), self.csrf), scripts=scripts))
            return True
        admin_company = ADMIN_COMPANY.fullmatch(self.path_only)
        if admin_company:
            if not user or user['role'] != 'admin':
                from ai_neo.errors import NotFound
                raise NotFound
            company, agents, binding = self.server.store.admin_n8n_company(user['id'], admin_company[1])
            options = ''.join(f'<option value="{h(agent["id"])}">{h(agent["name"])} · {h(agent["role_title"])}</option>'
                              for agent in agents)
            action = (f'''<p>Đã cấp workflow {h(binding['workflow_id'])} · mẫu {h(binding['template_version'])}.</p>
<form method="post" action="/admin/n8n/{h(company['id'])}/publish">{csrf_input(self.csrf)}
<button>Bật workflow cho chủ công ty</button></form>
<form method="post" action="/admin/n8n/{h(company['id'])}/revoke">{csrf_input(self.csrf)}
<button class="secondary-button">Thu hồi bản sao</button></form>'''
                      if binding else f'''<form method="post" action="/admin/n8n/{h(company['id'])}/provision">
{csrf_input(self.csrf)}<label>Nhân sự phụ trách<select name="agent_id" required>{options}</select></label>
<button{' disabled' if not options else ''}>Cấp bản sao workflow cho công ty</button></form>''')
            content = (f'<h1>n8n · {h(company["name"])}</h1><p>Chủ công ty: {h(company["owner_email"])}</p>'
                       f'<p><a href="/admin/n8n">Danh sách công ty</a></p>{action}')
            with self.server.store.connect() as db:
                system = db.execute('SELECT state,workflow_id,last_error FROM system_workflow_provisions WHERE company_id=?',
                                    (company['id'],)).fetchone()
            if system:
                content += (f'<section class="panel"><h2>Workflow ba phòng mặc định</h2>'
                            f'<p>ISO → IT → Phó Giám Đốc · {h(system["state"])}'
                            f'{" · " + h(system["workflow_id"]) if system["workflow_id"] else ""}</p>'
                            f'{"<p>" + h(system["last_error"]) + "</p>" if system["last_error"] else ""}'
                            '</section>')
            else:
                content += (f'<section class="panel"><h2>Workflow ba phòng mặc định</h2>'
                            '<p>Công ty được tạo trước tính năng cấp tự động.</p>'
                            f'<form method="post" action="/admin/n8n/{h(company["id"])}/enable-system">'
                            f'{csrf_input(self.csrf)}<button>Cấp workflow ISO → IT → Phó Giám Đốc</button>'
                            '</form></section>')
            if not binding:
                content += ('<p class="muted">Bản sao này chỉ đọc danh sách việc qua MCP; Liêm ISO có thể phụ trách '
                            'khi công ty chưa có nhân sự chuyên môn. Nó không tự phát hành graph điều phối nghiệp vụ.</p>')
            with self.server.store.connect() as db:
                self.server.store._ensure_department_skills(db,admin_company[1])
                enabled = db.execute("SELECT 1 FROM iso_pilots WHERE company_id=?",(admin_company[1],)).fetchone()
                custom_applied = db.execute("SELECT 1 FROM iso_company_builds WHERE company_id=? AND state='applied'",
                                            (admin_company[1],)).fetchone()
                skill = db.execute("""SELECT s.version,s.content FROM department_skills s JOIN departments d ON d.id=s.department_id
                    WHERE d.company_id=? AND d.system_key='iso'""",(admin_company[1],)).fetchone()
            if enabled:
                content += '<p id="iso-pilot">Đã cấp quyền pilot ISO cho công ty.</p>'
            elif company['template'] == 'empty' and not custom_applied:
                content += '<p id="iso-pilot">Chủ công ty cần duyệt và áp dụng đề án trong Phòng ISO trước khi bật pilot.</p>'
            else:
                content += (f'<form id="iso-pilot" method="post" action="/admin/n8n/{h(company["id"])}/iso-pilot">{csrf_input(self.csrf)}'
                            '<button>Bật pilot ISO cho công ty này</button></form>')
            if company['template'] == 'empty':
                from ai_neo.iso.custom_runner import release_status
                release = release_status(self.server.store,user['id'],company['id'])
                if custom_applied:
                    content += (f'<section class="panel"><h2>Workflow custom của Liêm ISO</h2>'
                        f'<p>Trạng thái: {h(release["state"] if release else "chưa phát hành")}. '
                        'Graph chỉ giao tác vụ văn bản cho agent theo role slot; backend giữ điều kiện phụ thuộc và duyệt. '
                        'Bước dùng connector ngoài cần adapter trước khi phát hành.</p>')
                    if not release:
                        content += (f'<form method="post" action="/admin/n8n/{h(company["id"])}/publish-custom">'
                            f'{csrf_input(self.csrf)}<button>Phát hành graph custom lên n8n</button></form>')
                    else:
                        content += f'<p>Remote workflow: <code>{h(release["workflow_id"] or "chưa xác nhận")}</code></p>'
                        if release['state'] in ('preparing', 'uncertain'):
                            content += (f'<form method="post" action="/admin/n8n/{h(company["id"])}/reconcile-custom">'
                                f'{csrf_input(self.csrf)}<button>Đối soát graph custom trên n8n</button></form>')
                    content += '</section>'
                else:
                    content += '<p class="muted">Chủ công ty cần duyệt đề án custom trước khi admin phát hành graph n8n.</p>'
            content += (f'<details class="panel"><summary>Xóa công ty và dữ liệu</summary>'
                        f'<p>Admin có thể xóa công ty này sau khi các lượt đang chạy đã được đối soát.</p>'
                        f'<form method="post" action="/companies/{h(company["id"])}/delete" class="stack">'
                        f'{csrf_input(self.csrf)}<label>Nhập đúng tên công ty: {h(company["name"])}'
                        '<input name="confirmation" maxlength="100" required></label>'
                        '<button class="secondary-button">Xóa công ty</button></form></details>')
            if company["owner_id"] == user["id"]:
                content += f'<p><a href="/companies/{h(company["id"])}/iso#iso-releases">Trở về bản nháp trong Phòng ISO</a></p>'
            if skill:
                content += ('<p class="panel">Skill Liêm ISO được admin quản lý chung cho tất cả công ty. '
                            '<a href="/admin/system-skills#iso">Quản lý bản chung ISO &amp; IT</a></p>')
            self.html(layout('Cấp workflow n8n', content,
                             workspace_nav(user, self.server.store.companies(user['id']), self.csrf)))
            return True
        template = TEMPLATE.fullmatch(self.path_only)
        if template:
            if not user:
                self.redirect('/login')
                return True
            if user['role'] != 'admin':
                from ai_neo.errors import NotFound
                raise NotFound
            from ai_neo.n8n.template import company_template
            company, _ = self.server.store.company(user['id'], template[1])
            try:
                workflow = company_template(company)
            except ValueError as error:
                raise InvalidRequest(str(error)) from error
            self.respond(json.dumps(workflow, ensure_ascii=False, indent=2).encode(),
                         content_type='application/json; charset=utf-8')
            return True
        match = PAGE.fullmatch(self.path_only)
        if not match:
            return False
        if not user:
            self.redirect('/login')
            return True
        store, cid = self.server.store, match[1]
        company, _ = store.company(user['id'], cid)
        editor = editor_origin(user)
        self.frame_origin = editor
        with store.connect() as db:
            orchestration = db.execute("SELECT remote_id FROM iso_releases WHERE company_id=? AND phase='active'",(cid,)).fetchone()
        self.html(page(user, store.companies(user['id']), company, store.agents_all(user['id'], cid),
                       store.n8n_bindings(user['id'], cid), self.csrf, editor,
                       store.n8n_company_runs(user['id'], cid), self.server.turnstile,
                       store.n8n_editor_granted(self.session_token, user['id']), orchestration,
                       store.system_workflow_status(user['id'], cid)))
        return True

    def write_n8n(self, user, form):
        enable_system = re.fullmatch(fr'/admin/n8n/({ID})/enable-system', self.path_only)
        if enable_system:
            self.server.store.request_system_workflow(user['id'],enable_system[1])
            self.redirect('/admin/n8n/' + enable_system[1])
            return True
        reconcile_custom = re.fullmatch(fr'/admin/n8n/({ID})/reconcile-custom', self.path_only)
        if reconcile_custom:
            from ai_neo.iso.custom_runner import reconcile
            try:
                reconcile(self.server.store,user['id'],reconcile_custom[1])
            except ValueError as error:
                raise InvalidRequest(str(error)) from error
            self.redirect('/admin/n8n/' + reconcile_custom[1])
            return True
        custom = re.fullmatch(fr'/admin/n8n/({ID})/publish-custom', self.path_only)
        if custom:
            from ai_neo.iso.custom_runner import publish
            try:
                publish(self.server.store,user['id'],custom[1])
            except ValueError as error:
                raise InvalidRequest(str(error)) from error
            self.redirect('/admin/n8n/' + custom[1])
            return True
        skill = re.fullmatch(fr'/admin/n8n/({ID})/iso-skill',self.path_only)
        if skill:
            store = self.server.store
            with store.connect() as db:
                store._require_admin(db,user['id'])
                department = db.execute("SELECT id FROM departments WHERE company_id=? AND system_key='iso'",(skill[1],)).fetchone()
                if not department:
                    from ai_neo.errors import NotFound
                    raise NotFound
            store.edit_department_skill(user['id'],skill[1],department[0],int(form.get('version','0')),
                                        form.get('content',''),field(form,'reason',500))
            self.redirect('/admin/n8n/'+skill[1])
            return True
        pilot = re.fullmatch(fr'/admin/n8n/({ID})/iso-pilot',self.path_only)
        if pilot:
            from ai_neo.iso.releases import enable_pilot
            try:
                enable_pilot(self.server.store,user['id'],pilot[1])
            except ValueError as error:
                raise InvalidRequest(str(error)) from error
            self.redirect('/admin/n8n/'+pilot[1])
            return True
        if self.path_only == ADMIN_UNLOCK:
            if not user or user['role'] != 'admin':
                from ai_neo.errors import NotFound
                raise NotFound
            editor = editor_origin(user)
            if not editor or not editor.startswith('https://') or not self.server.turnstile.enabled:
                raise InvalidRequest('Editor n8n hoặc Turnstile chưa được cấu hình.')
            token = form.get('cf-turnstile-response', '')
            try:
                self.server.turnstile.verify(token, self.csrf, action='n8n_editor')
                if not self.server.store.consume_turnstile_token(token):
                    raise TurnstileError('Xác minh đã được dùng. Vui lòng xác minh lại.')
            except TurnstileError as error:
                raise InvalidRequest(str(error), 503 if error.unavailable else 400) from error
            if not self.server.store.grant_n8n_editor(self.session_token, user['id']):
                raise InvalidRequest('Phiên đăng nhập đã hết hạn.', 401)
            target = form.get('next', '')
            if target != '/admin/n8n' and not PAGE.fullmatch(target):
                target = '/admin/n8n'
            self.redirect(target)
            return True
        publish = ADMIN_PUBLISH.fullmatch(self.path_only)
        if publish:
            if not user or user['role'] != 'admin':
                from ai_neo.errors import NotFound
                raise NotFound
            try:
                self.server.store.publish_n8n_company(user['id'], publish[1])
            except ValueError as error:
                raise InvalidRequest(str(error)) from error
            self.redirect('/admin/n8n/' + publish[1])
            return True
        revoke = ADMIN_REVOKE.fullmatch(self.path_only)
        if revoke:
            if not user or user['role'] != 'admin':
                from ai_neo.errors import NotFound
                raise NotFound
            try:
                self.server.store.revoke_n8n_company(user['id'], revoke[1])
            except ValueError as error:
                raise InvalidRequest(str(error)) from error
            self.redirect('/admin/n8n/' + revoke[1])
            return True
        provision = ADMIN_PROVISION.fullmatch(self.path_only)
        if provision:
            if not user or user['role'] != 'admin':
                from ai_neo.errors import NotFound
                raise NotFound
            try:
                self.server.store.provision_n8n_company(user['id'], provision[1], field(form,'agent_id',36))
            except ValueError as error:
                raise InvalidRequest(str(error)) from error
            self.redirect('/admin/n8n/' + provision[1])
            return True
        match = ACTION.fullmatch(self.path_only)
        if not match:
            return False
        cid, action, binding_id, operation = match.groups()
        if operation in ('run', 'director'):
            if not user:
                from ai_neo.errors import NotFound
                raise NotFound
            try:
                if operation == 'director':
                    self.server.store.run_n8n_director(user['id'], cid, binding_id, field(form,'request_id',36))
                else:
                    self.server.store.run_n8n_binding(user['id'], cid, binding_id, field(form,'request_id',36))
            except ValueError as error:
                raise InvalidRequest(str(error)) from error
            self.redirect(f'/companies/{cid}/n8n')
            return True
        if not user or user['role'] != 'admin':
            from ai_neo.errors import NotFound
            raise NotFound
        try:
            if action == 'save':
                self.server.store.save_n8n_binding(user['id'], cid, field(form,'workflow_id',100),
                                                  field(form,'title',180), field(form,'agent_id',36))
            elif operation == 'verify':
                if not editor_origin(user):
                    from ai_neo.errors import NotFound
                    raise NotFound
                self.server.store.verify_n8n_binding(user['id'], cid, binding_id, int(form.get('revision','0')))
            else:
                self.server.store.remove_n8n_binding(user['id'], cid, binding_id, int(form.get('revision','0')))
        except ValueError as error:
            raise InvalidRequest(str(error)) from error
        self.redirect(f'/companies/{cid}/n8n')
        return True
