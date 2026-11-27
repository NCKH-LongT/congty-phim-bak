"""Readable timeline and filters for real agent work transitions."""

from html import escape as h
from urllib.parse import urlencode
from ai_neo.observability.logs import GROUP_LABELS, SOURCE_LABELS
from ai_neo.views.layout import csrf_input, layout, workspace_nav


def activity_page(user, companies, company, csrf, logs):
    base = f'/companies/{company["id"]}'
    filters = logs['filters']

    def options(items, selected):
        return '<option value="">Tất cả</option>' + ''.join(
            f'<option value="{h(key)}"{" selected" if key == selected else ""}>{h(label)}</option>'
            for key, label in items)

    def page_link(page, label):
        query = {key: value for key, value in filters.items() if value}
        query['page'] = page
        return f'<a href="{base}/logs?{h(urlencode(query))}">{label}</a>'

    cards = []
    icons = {'queued': '📥', 'running': '⚙', 'waiting': '⏳', 'done': '✓', 'error': '⚠',
             'cancelled': '✕', 'archived': '▤'}
    for event in logs['events']:
        snapshot = '<small class="muted">Trạng thái có sẵn khi bắt đầu ghi nhật ký</small>' if event['event'] == 'snapshot' else ''
        detail = f'<pre class="work-log-detail">{h(event["detail"])}</pre>' if event['detail'] else ''
        cancel = (f'<form class="work-log-cancel" method="post" action="{base}/logs/{event["id"]}/cancel" '
                  'onsubmit="return confirm(&quot;Hủy công việc đang chờ chạy này?&quot;)">'
                  f'{csrf_input(csrf)}<button class="small-button" type="submit">Hủy chờ chạy</button></form>') if event['can_cancel'] else ''
        cards.append(f'''<article class="work-log-event">
<div class="work-log-time"><time datetime="{h(event['created_at'].replace(' ', 'T'))}Z">{h(event['time_local'])}</time>
<small>{h(SOURCE_LABELS[event['source']])}</small></div>
<div class="work-log-content"><div class="work-log-heading"><strong>{h(event['agent_name'])}</strong>
<span class="work-log-status {event['group']}">{icons[event['group']]} {h(event['label'])}</span></div>
<a href="{h(event['href'])}">{h(event['title'])} →</a>{snapshot}
<details><summary>Chi tiết sự kiện #{event['id']}</summary>{detail}
<small>Mã công việc: <code>{h(event['target_id'])}</code></small></details>{cancel}</div></article>''')
    totals = ''.join(f'<div class="work-log-total {group}"><span>{icons[group]} {label}</span><strong>{logs["counts"][group]}</strong></div>'
                     for group, label in GROUP_LABELS.items())
    pagination = ((page_link(logs['page'] - 1, '← Trước') if logs['page'] > 1 else '')
                  + f'<span>Trang {logs["page"]} / {logs["pages"]}</span>'
                  + (page_link(logs['page'] + 1, 'Tiếp →') if logs['page'] < logs['pages'] else ''))
    content = f'''<a class="breadcrumb" href="{base}">← Văn phòng 3D</a>
<header><span class="eyebrow">{h(company['name'])}</span><h1>Nhật ký agent</h1>
<p class="muted">Theo dõi giao việc, thực hiện, chờ duyệt và đồng bộ Film Studio. Giờ Việt Nam (UTC+7).</p></header>
<form class="panel work-log-filters" method="get" action="{base}/logs">
<label>Nhân viên<select name="agent">{options(((a['id'], a['name']) for a in logs['agents']), filters['agent'])}</select></label>
<label>Nguồn<select name="source">{options(SOURCE_LABELS.items(), filters['source'])}</select></label>
<label>Trạng thái<select name="status">{options(GROUP_LABELS.items(), filters['status'])}</select></label>
<label>Từ ngày<input type="date" name="start" value="{h(filters['start'])}"></label>
<label>Đến ngày<input type="date" name="end" value="{h(filters['end'])}"></label>
<div class="work-log-filter-actions"><button>Lọc / Làm mới</button><a href="{base}/logs">Xóa bộ lọc</a></div></form>
<section class="work-log-totals" aria-label="Số sự kiện theo bộ lọc">{totals}</section>
<p class="muted">{logs['total']} {"công việc đang chờ chạy" if filters['status'] == 'queued' else 'sự kiện theo bộ lọc. Một công việc có thể có nhiều sự kiện; đây không phải số job'}.</p>
<section class="panel work-log-list" aria-label="Lịch sử công việc">{''.join(cards) or '<p>Chưa có sự kiện phù hợp bộ lọc. Nhật ký sẽ cập nhật khi có công việc.</p>'}</section>
<nav class="work-log-pagination" aria-label="Phân trang nhật ký">{pagination}</nav>'''
    return layout('Nhật ký agent', content, workspace_nav(user, companies, csrf, selected=company['id']))
