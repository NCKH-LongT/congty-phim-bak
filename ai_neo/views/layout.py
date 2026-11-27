"""Layout."""

from html import escape as h
from dataclasses import dataclass
from ai_neo.views.company_header import company_header
from ai_neo.film_mcp.config import legacy_film_enabled
from ai_neo.views.icons import icon


@dataclass
class WorkspaceNavigation:
    """Keep common company chrome with the navigation, away from page content."""
    sidebar: str
    company_id: str
    csrf: str
    company: dict | None = None


def layout(title, content, sidebar="", scripts="", *, live=False):
    header = ''
    if isinstance(sidebar, WorkspaceNavigation):
        header = company_header(sidebar.company_id, sidebar.csrf, sidebar.company)
        sidebar = sidebar.sidebar
        scripts += '<script src="/static/company-status.js" defer></script>'
        scripts += '<script src="/static/realtime.js" defer></script>'
    if live:
        content = f'<div data-live-region>{content}</div>'
    navigation = sidebar or '<div class="sidebar-note">Không gian tổ chức<br>cho studio làm phim.</div>'
    if 'data-mailbox-count' in navigation:
        scripts += '<script src="/static/mailbox-nav.js" defer></script>'
    return f"""<!doctype html>
<html lang="vi">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{h(title)} · Liêm\'s Studio</title>
<link rel="icon" type="image/png" href="/static/logo.png">
<link rel="stylesheet" href="/static/style.css">
</head>
<body>
<div class="shell">
<aside class="sidebar">
<a href="/" class="brand" aria-label="Trang chủ Liêm\'s Studio"><img src="/static/logo.png" alt="Liêm Movie Company"></a>
{navigation}
</aside>
<main>{header}{content}</main>
</div>
{scripts}
</body>
</html>"""


def csrf_input(csrf):
    return f'<input type="hidden" name="csrf" value="{h(csrf)}">'


def error_message(message):
    if not message:
        return ""
    return f'<p class="error" role="alert">{h(message)}</p>'


def workspace_nav(user, companies, csrf, selected=None):
    companies = [dict(company) for company in companies]
    active = next((company for company in companies if company['id'] == selected), None)

    def link(path, label, symbol, extra=''):
        return f'<a class="nav-item {extra}" href="{h(path)}">{icon(symbol)}<span>{h(label)}</span></a>'

    global_items = [('/', 'Tất cả công ty', 'grid'), ('/account/usage', 'Thống kê token', 'chart'),
                    ('/account/credits', 'Ví credit · Nạp PayOS', 'wallet'),
                    ('/account/coins', 'Hệ sinh thái Liem Coin', 'wallet'),
                    ('/account/discord', 'Discord của tôi', 'chat'), ('/account/mcp', 'MCP & xác nhận', 'key')]
    if user['role'] == 'admin':
        global_items += [('/admin/users', 'Quản lý tài khoản', 'users'),
                         ('/admin/models', 'Catalog model AI', 'grid'),
                         ('/admin/n8n', 'Cấp workflow n8n', 'workflow'),
                         ('/admin/system-skills', 'Skill hệ thống · ISO & IT', 'shield')]
        if legacy_film_enabled():
            global_items.append(('/admin/billing', 'Bảng giá Film Studio (lịch sử)', 'wallet'))
    items = []
    for company in companies:
        cid, name = h(company['id']), h(company['name'])
        unread = int(company.get('unread_mail_count') or 0)
        badge = (f'<span class="mailbox-count" data-mailbox-count="{cid}"'
                 f' aria-label="{unread} thư chưa đọc"' + ('' if unread else ' hidden') +
                 f'>{unread}</span>')
        current = active is not None and company['id'] == active['id']
        is_film = bool(company.get('studio_profile'))
        children = ''
        if current:
            actions = [('#mailbox', 'Mailbox', 'chat'),
                       ('iso', 'Phòng ISO · Quy trình', 'workflow'), ('guardrails', 'Liêm IT · Guardrail', 'shield'),
                       ('skills', 'Skill phòng ban', 'book'), ('logs', 'Nhật ký agent', 'log'),
                       ('n8n', 'Workflow n8n', 'workflow')]
            actions += ([('direct-film', 'Dựng phim trực tiếp', 'film'), ('film-models', 'Model phim video', 'film')]
                        if is_film else [('workflow', 'Workflow custom', 'grid')])
            actions += [('settings', 'Model & nhân sự', 'settings'),
                        ('settings#delete-company', 'Xóa công ty', 'settings'),
                        ('insights', 'Báo cáo & token', 'chart')]
            children = (f'<nav class="company-submenu" aria-label="Chức năng của {name}">'
                        + ''.join(link(f'/companies/{company["id"]}{path if path.startswith("#") else "/" + path}',
                                       label, symbol)
                                  for path, label, symbol in actions) + '</nav>')
        items.append(f'<section class="company-nav{" is-active" if current else ""}">'
                     f'<a class="company-switch" href="/companies/{cid}"'
                     + (' aria-current="location"' if current else '') + '>'
                     f'<span class="company-mark">{icon("company")}</span><span class="company-copy">'
                     f'<strong>{name}</strong><small>{"Công ty dựng phim" if is_film else "Công ty custom"}</small></span>'
                     f'{badge}<span class="company-chevron" aria-hidden="true">{"⌄" if current else "›"}</span></a>{children}</section>')
    navigation = f"""
<nav class="global-navigation" aria-label="Tài khoản và quản trị">
{''.join(link(path, label, symbol, 'all-companies' if path == '/' and not active else '') for path,label,symbol in global_items)}
</nav><section class="company-navigation" aria-label="Công ty của bạn"><div class="nav-label">Công ty của bạn</div>
{''.join(items) or '<div class="sidebar-note">Chưa có công ty</div>'}</section>
<div class="account">
<span>{h(user["email"])}</span>
<form method="post" action="/logout">{csrf_input(csrf)}
<button class="quiet">Đăng xuất</button></form>
</div>
"""
    return WorkspaceNavigation(navigation, selected, csrf, active) if active else navigation


def message_page(title, message):
    return layout(title, f'<h1>{h(title)}</h1><p>{h(message)}</p><a href="/">Về trang chính</a>')
