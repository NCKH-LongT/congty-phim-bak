"""Accounts."""

import json
from html import escape as h
from ai_neo.views.layout import layout, csrf_input, error_message, workspace_nav
from ai_neo.views.attempts import admin_attempt_requests
from ai_neo.turnstile import challenge_context, SCRIPT


def auth_page(mode, csrf, message="", email="", *, turnstile=None):
    title = "Đăng nhập"
    enabled = turnstile is not None and turnstile.enabled
    captcha = (f'''<div id="login-captcha" data-sitekey="{h(turnstile.sitekey)}" data-context="{challenge_context(csrf)}"></div>
<p id="captcha-status" class="muted" role="status" aria-live="polite">Đang tải xác minh bảo mật…</p>
<button type="button" class="quiet" id="captcha-retry">Thử xác minh lại</button>
<noscript><p class="error">Cần bật JavaScript để xác minh bảo mật và đăng nhập.</p></noscript>''' if enabled else '')
    scripts = (f'<script src="/static/login.js" defer></script><script src="{h(SCRIPT)}" defer></script>' if enabled else '')
    return layout(title, f"""
<section class="auth">
<h1>{title}</h1>
<p class="muted">Quản lý các công ty và đội ngũ làm phim của bạn.</p>
{error_message(message)}
<form method="post" action="/login" class="panel stack" id="login-form">
{csrf_input(csrf)}
<label>Email<input name="email" type="email" autocomplete="email" maxlength="254" value="{h(email)}" required></label>
<label>Mật khẩu<input name="password" type="password" autocomplete="current-password" maxlength="128" required></label>
{captcha}<button id="login-submit"{' disabled' if enabled else ''}>{title}</button>
</form>
<p class="muted">Tài khoản do quản trị viên cấp.</p>
</section>
""", scripts=scripts)


def resource_fields(workers=4, jobs=2):
    return (f'<div class="resource-fields"><label>Worker tối đa<input name="worker_limit" type="number" min="0" max="256" step="1" value="{h(str(workers))}" placeholder="Giữ hạn mức hiện tại"></label>'
            f'<label>Job chạy đồng thời<input name="job_limit" type="number" min="0" max="256" step="1" value="{h(str(jobs))}" placeholder="Giữ hạn mức hiện tại"></label></div>')


def resource_summary(resources):
    if resources is None:
        return ''
    unlimited = resources['role'] == 'admin'
    worker_max = '∞' if unlimited else str(resources['worker_limit'])
    job_max = '∞' if unlimited else str(resources['job_limit'])
    return (f'<div class="resource-usage" aria-label="Sử dụng tài nguyên"><span>⚙ Worker <b>{resources["active_workers"]} / {worker_max}</b></span>'
            f'<span>▶ Job <b>{resources["active_jobs"]} / {job_max}</b></span>'
            f'<span>{"Admin · không giới hạn theo tài khoản" if unlimited else "Dùng chung cho tất cả công ty của tài khoản"}</span></div>')


def company_list(user, companies, csrf, message="", name="", template="liem_movie_v1", resources=None, accounts=(), creation=None):
    creation = creation or {}
    owner_fields = ''
    if user['role'] == 'admin':
        options = ''.join(f'<option value="{h(a["id"])}"{" selected" if a["id"] == (creation.get("owner_id") or user["id"]) else ""}>{h(a["email"])} · '
            f'{"Admin: không giới hạn" if a["role"] == "admin" else str(a["worker_limit"]) + " worker / " + str(a["job_limit"]) + " job"}</option>'
            for a in accounts if a['is_active'])
        owner_fields = (f'<label>Chủ công ty<select name="owner_id">{options}</select></label>'
            f'<details{" open" if message else ""}><summary>Hạn mức tài nguyên của chủ công ty</summary>{resource_fields(creation.get("worker_limit", ""), creation.get("job_limit", ""))}'
            '<p class="muted">Để trống để giữ hạn mức. Khi sửa, áp dụng cho mọi công ty của user này, gồm cả công ty đang có. '
            'Tài khoản admin luôn được miễn hạn mức.</p></details>')
    cards = []
    for company in companies:
        cards.append(f"""
<a class="panel company-card" href="/companies/{h(company["id"])}">
<span><strong>{h(company["name"])}</strong><small>{company["department_count"]} phòng ban</small></span>
<span aria-hidden="true">↗</span>
</a>
""")
    listing = "".join(cards) or '<p class="muted empty">Công ty bạn tạo sẽ xuất hiện tại đây.</p>'
    empty = ' selected' if template == "empty" else ""
    return layout("Tất cả công ty", f"""
<header><h1>Công ty của bạn</h1><p class="muted">Tạo một không gian riêng cho mỗi studio.</p></header>
{resource_summary(resources)}
<div class="dashboard">
<section><h2>Danh sách công ty <span class="count">{len(companies)}</span></h2>{listing}</section>
<section class="panel create">
<h2>Tạo công ty</h2>
{error_message(message)}
<form method="post" action="/companies" class="stack">
{csrf_input(csrf)}
{owner_fields}
<label>Tên công ty<input name="name" maxlength="100" placeholder="Ví dụ: Liêm Studio" value="{h(name)}" required></label>
<label>Lĩnh vực / workflow duy nhất<select name="template">
<option value="liem_movie_v1"{' selected' if template == "liem_movie_v1" else ""}>Liêm Movie · 6 phòng · 11 chuyên viên</option>
<option value="empty"{empty}>Lĩnh vực khác · Workflow custom (tự thiết kế)</option>
</select></label>
<button>Tạo công ty</button>
</form>
</section>
</div>
""", workspace_nav(user, companies, csrf))


def admin_input_reviews(reviews, csrf):
    if not reviews:
        return ''
    cards = []
    for review in reviews:
        parts = json.loads(review['breakdown'])
        counts = ''.join(f'<li>{h(key)}: {int(value):,} byte</li>' for key, value in parts.items())
        cards.append(f'''<article class="panel"><h3>{h(review['company_name'])} · {h(review['title'])}</h3>
<p>{review['required_bytes']:,} byte · model {h(review['model_name'] or review['model_id'])} · phiên bản {review['revision']}</p>
<ul>{counts}</ul><form method="post" action="/admin/studio-input-reviews/{h(review['job_id'])}/decide" class="stack">
{csrf_input(csrf)}<input type="hidden" name="company_id" value="{h(review['company_id'])}">
<input type="hidden" name="revision" value="{review['revision']}">
<input type="hidden" name="fingerprint" value="{h(review['fingerprint'])}">
<label>Ghi chú<textarea name="note" maxlength="2000" rows="2"></textarea></label>
<div class="review-actions"><button name="decision" value="approved">Cho phép đúng gói này</button>
<button name="decision" value="rejected" class="secondary-button">Không cho phép</button></div></form></article>''')
    return '<section id="input-reviews"><h2>Yêu cầu mở rộng đầu vào</h2>' + ''.join(cards) + '</section>'


def admin_users_page(user, companies, users, csrf, attempt_requests=(), input_reviews=()):
    rows = []
    for account in users:
        admin = ' selected' if account['role'] == 'admin' else ''
        regular = ' selected' if account['role'] == 'user' else ''
        active = ' checked' if account['is_active'] else ''
        rows.append(f"""<article class="panel resource-account" id="user-{h(account['id'])}">
<form method="post" action="/admin/users/{h(account['id'])}/update" class="settings-row">
{csrf_input(csrf)}<strong>{h(account['email'])}</strong>
<label>Quyền<select name="role"><option value="user"{regular}>User</option><option value="admin"{admin}>Admin</option></select></label>
<label><input type="checkbox" name="is_active" value="1"{active}> Hoạt động</label>
<button class="small-button">Lưu quyền</button></form>
<p class="muted">{account['company_count']} công ty · Hạn mức tính trên tổng công ty của tài khoản.</p>
<p><a href="/account/usage?user_id={h(account['id'])}">Xem thống kê token của user →</a></p>
{resource_summary(account)}
<form method="post" action="/admin/users/{h(account['id'])}/resources" class="stack">
{csrf_input(csrf)}{resource_fields(account['worker_limit'], account['job_limit'])}
<small>{'Quyền admin được miễn hạn mức. Các số lưu chỉ áp dụng khi chuyển sang user.' if account['role'] == 'admin' else 'Giảm hạn mức sẽ chặn lượt mới; các lượt đang xử lý được chạy xong.'}</small>
<button class="secondary-button">Lưu hạn mức</button></form></article>""")
    return layout("Quản lý tài khoản", f"""<header><h1>Quản lý tài khoản</h1>
<p class="muted">Chỉ admin tạo tài khoản và cấp quyền. Phải giữ ít nhất một admin hoạt động.</p></header>
<section class="panel"><h2>Phân bổ tài nguyên</h2>
<p><b>Worker</b> là số lượt xử lý đang chạy, gồm công việc AI, render, chat và đời sống NPC. <b>Job</b> là phần dành cho công việc và render; số job không vượt quá số worker.</p>
<p class="muted">0 = tạm dừng nhận lượt mới. Việc vượt hạn mức giữ trong hàng đợi và tự chạy khi có chỗ. Admin không có hạn mức theo tài khoản; năng lực thực tế phụ thuộc số worker trên máy chủ.</p>
<a href="/">Tạo công ty cho user và cấu hình hạn mức →</a></section>
{admin_attempt_requests(attempt_requests, csrf)}
{admin_input_reviews(input_reviews, csrf)}
<section class="panel settings-section"><h2>Tạo tài khoản</h2><form method="post" action="/admin/users" class="stack">
{csrf_input(csrf)}<label>Email<input type="email" name="email" maxlength="254" required></label>
<label>Mật khẩu ban đầu<input type="password" name="password" minlength="12" maxlength="128" required></label>
<label>Quyền<select name="role"><option value="user">User</option><option value="admin">Admin</option></select></label>
{resource_fields()}
<button>Tạo tài khoản</button></form></section>
<section class="panel settings-section"><h2>Danh sách tài khoản</h2>{''.join(rows)}</section>""",
                  workspace_nav(user, companies, csrf))
