"""Compact, company-specific connection indicator above each workspace page."""

from html import escape as h
from ai_neo.film_mcp.config import legacy_film_enabled


def company_header(company_id, csrf, company=None):
    base = f'/companies/{h(company_id)}'
    unread = int(company.get('unread_mail_count') or 0) if company else 0
    mailbox = (f'<a class="header-mailbox" href="{base}#mailbox">✉ Mailbox '
               f'<span class="mailbox-count" data-mailbox-count="{h(company_id)}"'
               f' aria-label="{unread} thư chưa đọc"' + ('' if unread else ' hidden') +
               f'>{unread}</span></a>')
    if not company or not company.get('studio_profile'):
        return f'''<header class="company-health company-operations" aria-label="Điều hành công ty">
<div class="connection-copy"><strong>{h(company.get('name', 'Công ty') if company else 'Công ty')}</strong>
<small>Quy trình, nhân sự và skill của công ty đang chọn</small></div>
<div class="connection-actions">{mailbox}<a href="{base}/iso">Phòng ISO</a><a href="{base}/guardrails">Liêm IT</a>
<a href="{base}/skills">Skill phòng ban</a></div></header>'''
    if not legacy_film_enabled():
        return f'''<header class="company-health" aria-label="Sản xuất phim">
<div class="connection-copy"><a href="{base}/direct-film">Dựng phim trực tiếp · Kho theo workflow</a>
<small>Model, sản phẩm và biên nhận trong kho riêng của công ty</small></div>
<div class="connection-actions">{mailbox}<a href="{base}/film-models">Model phim video</a>
<a href="{base}/logs">📋 Nhật ký agent</a><a href="{base}/skills">📚 Skill phòng ban</a></div></header>'''
    return f'''<header class="company-health" data-company-health="{base}" aria-label="Kết nối và nhật ký">
<div class="connection-copy"><a class="connection-state" data-film-state="loading" href="{base}/settings#film-studio">
<span class="connection-dot" aria-hidden="true"></span>Film Studio · <span data-film-label>Đang đọc trạng thái…</span></a>
<small data-film-message role="status" aria-live="polite">Trạng thái của công ty hiện tại</small>
<small data-film-checked></small>
<small data-live-state role="status">Đang kết nối cập nhật trực tiếp…</small>
<a data-film-issues href="{base}/logs?source=film" hidden></a></div>
<div class="connection-actions">{mailbox}<form action="{base}/film/check" method="post" data-film-check>
<input type="hidden" name="csrf" value="{h(csrf)}"><button class="quiet small-button" type="submit">↻ Kiểm tra</button></form>
<form action="{base}/film/connect" method="post" data-film-reconnect hidden>
<input type="hidden" name="csrf" value="{h(csrf)}"><button type="submit">Kết nối lại</button></form>
<a href="{base}/film/connection">Chi tiết kết nối</a><a class="work-log-link" href="{base}/logs">📋 Nhật ký agent</a>
<a href="{base}/skills">📚 Skill phòng ban</a></div>
<noscript><a href="{base}/film/connection">Mở trang kiểm tra kết nối Film Studio</a></noscript>
</header>'''
