"""Catalog preview and decisions shared by the work page and office popup."""

import json
from html import escape as h
from ai_neo.views.layout import csrf_input


def catalog_panel(company, job, draft, csrf):
    if not draft:
        return ''
    try:
        entries = json.loads(draft['entries_json'])
        if not isinstance(entries, list):
            entries = []
    except (KeyError, TypeError, ValueError):
        entries = []
    evidence = ''.join(
        f'<li><strong>{h(str(entry.get("code", "")))} · {h(str(entry.get("name", "")))}</strong>'
        f'<blockquote>{h(str(entry.get("source_quote", "")))}</blockquote></li>'
        for entry in entries if isinstance(entry, dict) and entry.get('source_quote'))
    evidence_html = f'<details><summary>Căn cứ từ đầu vào đã duyệt</summary><ul>{evidence}</ul></details>' if evidence else ''
    state = {'prepared':'Đã soạn nháp','review':'Chờ duyệt','needs_user':'Cần bạn kiểm tra',
             'approving':'Đang xác nhận duyệt','approved':'Đã duyệt','rejected':'Đã từ chối'}.get(draft['state'],draft['state'])
    actions = ''
    if draft['state'] in ('prepared','review','needs_user') and job['status'] == 'waiting_tool':
        actions = f'''<form method="post" action="/companies/{h(company)}/workflow/jobs/{h(job['id'])}/catalog/decision" class="stack">
{csrf_input(csrf)}<input type="hidden" name="revision" value="{draft['revision']}">
<input type="hidden" name="digest" value="{h(draft['digest'])}">
<label>Góp ý / lý do từ chối<textarea name="feedback" maxlength="2000" rows="2"></textarea></label>
<div class="review-actions"><button name="decision" value="approve">✓ Duyệt danh mục B/P</button>
<button name="decision" value="manager" class="secondary-button">Giao quản lý kiểm tra &amp; duyệt</button>
<button name="decision" value="reject" class="danger-button">Từ chối danh mục</button></div></form>'''
    return f'''<section class="panel job-detail" id="catalog-review"><h2>Danh mục bối cảnh &amp; đạo cụ · {h(state)}</h2>
<p>Đây là danh sách mã và prompt trước khi vẽ, chưa phải ảnh đã tạo. Duyệt danh mục cho phép Sơn tiếp tục kiểm ngân sách và tạo PNG.</p>
<pre>{h(draft['document'])}</pre>{evidence_html}<p>{h(draft['feedback'])}</p>
<details><summary>Nhận xét kiểm tra của quản lý</summary><pre>{h(draft['qc_json'])}</pre></details>{actions}</section>'''
