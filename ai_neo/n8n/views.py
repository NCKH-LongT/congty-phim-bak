"""Draft assignment list; external n8n access is not enabled yet."""

from html import escape as h
from uuid import uuid4
from ai_neo.views.layout import layout, workspace_nav, csrf_input
from ai_neo.turnstile import challenge_context, SCRIPT


def editor_panel(editor, csrf, turnstile, granted, next_path):
    """Gate the Studio iframe on a recent admin Turnstile verification."""
    if not editor:
        return '<p>Chưa cấu hình URL editor n8n.</p>', ''
    if editor.startswith('https://') and not (turnstile and turnstile.enabled):
        return '<p>Admin cần cấu hình Cloudflare Turnstile trước khi mở editor n8n.</p>', ''
    if editor.startswith('https://') and not granted:
        form = f'''<section class="panel"><h2>Xác minh trước khi mở n8n</h2>
<p>Admin hoàn tất Turnstile để mở editor trong 10 phút.</p>
<form method="post" action="/admin/n8n/unlock" id="n8n-unlock-form" class="stack">
{csrf_input(csrf)}<input type="hidden" name="next" value="{h(next_path, quote=True)}">
<div id="n8n-captcha" data-sitekey="{h(turnstile.sitekey, quote=True)}" data-context="{challenge_context(csrf)}"></div>
<p id="n8n-captcha-status" role="status" aria-live="polite">Đang tải xác minh bảo mật…</p>
<button id="n8n-unlock-submit" disabled>Mở editor n8n</button></form></section>'''
        scripts = f'<script src="/static/n8n-editor.js" defer></script><script src="{h(SCRIPT, quote=True)}" defer></script>'
        return form, scripts
    return (f'''<section class="panel"><h2>Editor n8n</h2>
<p><a href="{h(editor, quote=True)}/" target="_blank" rel="noopener noreferrer">Mở n8n trong cửa sổ mới</a></p>
<iframe class="n8n-editor" title="Editor n8n cho admin" src="{h(editor, quote=True)}/" referrerpolicy="no-referrer"></iframe></section>''', '')


def page(user, companies, company, agents, bindings, csrf, editor='', runs=(), turnstile=None, granted=False, orchestration=None, system_workflow=None):
    cid = h(company['id'])
    is_admin = user['role'] == 'admin'
    options = ''.join(f'<option value="{h(a["id"])}">{h(a["name"])} · {h(a["role_title"])}</option>'
                      for a in agents if a['status'] == 'active')
    rows = []
    for b in bindings:
        assignment = ('Bản sao do admin cấp · mẫu ' + h(b['template_version'])
                      if b['managed'] else 'Liên kết nháp; chưa được Studio điều khiển')
        check = (f"Đã tìm thấy trên n8n: {h(b['workflow_name'])} · {'đang bật' if b['workflow_active'] else 'đang tắt'} · kiểm tra lúc {h(b['checked_at'])}."
                 if b['checked_at'] else 'Chưa xác thực workflow trên n8n.')
        verify = (f'''<form method="post" action="/companies/{cid}/n8n/{h(b['id'])}/verify">{csrf_input(csrf)}
<input type="hidden" name="revision" value="{b['revision']}"><button class="secondary-button">Kiểm tra trên n8n</button></form>''' if is_admin and editor else '')
        run = (f'''<form method="post" action="/companies/{cid}/n8n/{h(b['id'])}/run">{csrf_input(csrf)}
<input type="hidden" name="request_id" value="{uuid4()}"><button>Chạy kiểm tra công việc</button></form>'''
               if b['managed'] and b['workflow_active'] and b['agent_status']=='active' else '')
        director = (f'''<form method="post" action="/companies/{cid}/n8n/{h(b['id'])}/director">{csrf_input(csrf)}
<input type="hidden" name="request_id" value="{uuid4()}"><button>Phó giám đốc kiểm tra và điều hành</button></form>'''
                    if b['managed'] and b['workflow_active'] and b['agent_status']=='active' and b['director_available'] else '')
        latest = (f"Lần chạy {h(b['run_at'])}: " +
                  (f"thành công, {b['job_count']} công việc." if b['run_status']=='success' else
                   'MCP trả lỗi; admin cần kiểm tra.' if b['run_status']=='failed' else
                   'chưa xác nhận kết quả; admin cần đối soát, không tự gửi lại.')
                  if b['run_status'] else '')
        remove = (f'''<form method="post" action="/companies/{cid}/n8n/{h(b['id'])}/remove">{csrf_input(csrf)}
<input type="hidden" name="revision" value="{b['revision']}"><button class="secondary-button">Xóa liên kết</button></form>''' if is_admin and not b['managed'] else '')
        rows.append(f'''<article class="panel"><h2>{h(b['title'])}</h2>
<p>{h(b['workflow_id'])} · {h(b['agent_name'])} ({h(b['agent_status'])})</p>
<p class="muted">{assignment}. {check} {latest}</p>{run}{director}{verify}{remove}</article>''')
    editor_view, scripts = editor_panel(editor, csrf, turnstile, granted,
                                         f'/companies/{cid}/n8n') if editor else (
        '<p>Chỉ admin được vào editor n8n. Workflow do admin cấp sẽ hiển thị bên dưới.</p>', '')
    admin_controls = f'''<section class="panel"><h2>Mẫu theo dõi workflow của công ty</h2>
<p>Mẫu đọc danh sách công việc qua MCP; cần credential riêng của công ty do admin cấu hình trong n8n.</p>
<a href="/companies/{cid}/n8n/company-template.json" download="liem-studio-workflow.json">Tải mẫu workflow JSON</a></section>
<section class="panel"><h2>Thêm liên kết nháp</h2><form method="post" action="/companies/{cid}/n8n/save" class="stack">{csrf_input(csrf)}
<label>Tên workflow<input name="title" maxlength="180" required></label>
<label>ID workflow n8n<input name="workflow_id" maxlength="100" pattern="[A-Za-z0-9_-]+" required></label>
<label>Nhân sự phụ trách<select name="agent_id" required>{options}</select></label><button>Lưu liên kết nháp</button></form></section>''' if is_admin else ''
    history = ''.join(f'<li>{h(run["created_at"])} · {h(run["workflow_id"])} · '
                      f'{"thành công, " + str(run["job_count"]) + " công việc" if run["status"] == "success" else "MCP trả lỗi, admin cần kiểm tra" if run["status"] == "failed" else "chưa xác nhận, admin cần đối soát"}'
                      + (f'<pre>{h(json.loads(run["director_report"])["answer"])}</pre>' if run['director_report'] else '') + '</li>'
                      for run in runs)
    runtime = (f'Kế hoạch mới dùng n8n · workflow <code>{h(orchestration["remote_id"])}</code>'
               if orchestration else 'Kế hoạch mới dùng runner Studio.')
    if orchestration and is_admin and editor and (granted or editor.startswith('http://')):
        runtime += f' · <a href="{h(editor)}/workflow/{h(orchestration["remote_id"])}">Mở graph của công ty</a>'
    system_label = {'active': 'Đang chạy trên n8n', 'pending': 'Đang chờ cấp tự động',
                    'provisioning': 'Đang tạo trên n8n', 'uncertain': 'Cần admin đối soát'}.get(
                    (system_workflow or {}).get('state'), 'Chưa có')
    system_panel = (f'<section class="panel"><h2>Workflow mặc định: ISO → IT → Phó Giám Đốc</h2>'
                    f'<p>{h(system_label)}. Ba node kiểm tra việc cần chú ý mỗi 15 phút; '
                    'công việc chuyên môn tiếp tục theo skill và quyền đã cấu hình.</p>'
                    f'{"<p class=\"muted\">" + h(system_workflow["last_error"]) + "</p>" if system_workflow and system_workflow["last_error"] else ""}'
                    f'{"<p>ID n8n: <code>" + h(system_workflow["workflow_id"]) + "</code></p>" if system_workflow and system_workflow["workflow_id"] else ""}'
                    '</section>')
    return layout('Workflow n8n', f'''<h1>Workflow n8n · {h(company['name'])}</h1>
<section class="panel"><h2>Điều phối sản xuất</h2><p>{runtime}</p>
<a href="/companies/{cid}/iso#iso-releases">Xem bản nháp, phát hành và lượt chạy trong Phòng ISO</a></section>
{system_panel}
<p>Workflow của công ty và nhân sự phụ trách. Phó giám đốc chỉ điều hành sau khi n8n kiểm tra công việc thành công; quyền duyệt và ngân sách vẫn theo chính sách công ty.</p>
{editor_view}
{admin_controls}
{''.join(rows) or '<p>Chưa có liên kết.</p>'}
<section class="panel"><h2>Lịch sử chạy</h2><ul>{history or '<li>Chưa có lần chạy.</li>'}</ul></section>''',
                  workspace_nav(user, companies, csrf, selected=company['id']), scripts=scripts)
