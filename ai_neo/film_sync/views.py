"""Small per-plan connection and synchronization panel."""

from html import escape as h
from urllib.parse import quote
from ai_neo.film_mcp import origin
from ai_neo.views.layout import csrf_input
from .schema import LABELS


def plan_film_panel(plan, operations, csrf, jobs=()):
    cid, pid = h(plan['company_id']), h(plan['id'])
    relevant = [op for op in operations if op['plan_id'] == plan['id']]
    if plan['film_project_id']:
        url = origin() + '/projects/' + quote(plan['film_project_id'], safe='')
        link = f'<a href="{h(url)}" target="_blank" rel="noopener noreferrer">🎬 {h(plan["film_project_name"] or plan["title"])} ↗</a> · {h(plan["film_project_id"])}'
    else:
        link = 'Chưa tạo dự án bên Film Studio. Quản lý sẽ tạo sau khi kết nối và có đủ công cụ MCP.'
    kinds = dict(create_project='Tạo dự án', check_project='Kiểm tra liên kết dự án', sync_plan='Thông tin kế hoạch', sync_output='Nội dung bàn giao', sync_review='Đồng bộ quyết định duyệt', media='Ảnh / video / gắn asset')
    rows = ''
    for op in relevant[:30]:
        cost = f'Đã xác minh: ${op["actual_usd"]:.4f}' if op['actual_usd'] is not None else f'Giữ chỗ: ${op["reserved_usd"]:.4f}' if op['reserved_usd'] is not None else 'Chưa xác minh'
        rows += f'<tr><td>{h(kinds[op["kind"]])}</td><td>{h(LABELS[op["status"]])}</td><td>{h(cost)}</td><td>{h(op["error_text"])}</td></tr>'
    button = 'Kiểm tra kết nối / công cụ và tiếp tục' if plan['film_sync_enabled'] else 'Bật đồng bộ cho kế hoạch này'
    from .targets import TARGET_NODES
    targets = ' · '.join(f'<a href="/companies/{cid}/studio?target_job={h(job["id"])}">{h(TARGET_NODES[job["node_key"]])} →</a>'
        for job in jobs if job['plan_id'] == plan['id'] and job['node_key'] in TARGET_NODES)
    return f'''<div class="film-plan-sync"><h3>🔗 Dự án Film Studio</h3><p>{link}</p>
<p>Ảnh nhân vật, bối cảnh và đạo cụ: PNG. Vy: Seedream trên Film Studio · Sơn: model ảnh phòng Mỹ thuật · Hải/Quân: video và render trên Film Studio.</p>
<p><strong>Kiểm tra đích xử lý tự động:</strong> {targets}</p>
<form method="post" action="/companies/{cid}/studio/film-project">{csrf_input(csrf)}
<input type="hidden" name="plan_id" value="{pid}"><button>Tạo / liên kết lại dự án</button></form>
<p>Quản lý xử lý yêu cầu và báo vào Mailbox. Nếu đã liên kết, nút này kiểm tra lại dự án hiện có.</p>
<form method="post" action="/companies/{cid}/studio/film-sync">{csrf_input(csrf)}
<input type="hidden" name="plan_id" value="{pid}"><button class="secondary-button">{button}</button>
<a href="/companies/{cid}/settings">Kết nối Film Studio / đổi model →</a></form>
<details><summary>Tiến độ đồng bộ ({len(relevant)})</summary><div class="table-wrap"><table>
<thead><tr><th>Thao tác</th><th>Trạng thái</th><th>Chi phí USD</th><th>Thông tin</th></tr></thead><tbody>{rows}</tbody></table></div>
<p>Duyệt ảnh/kịch bản tại Liêm Studio sẽ gửi quyết định sang Film Studio. Chờ xác nhận đúng phiên bản trước khi tạo media tiếp theo. Lỗi đồng bộ duyệt có thể tiếp tục mà không tạo lại ảnh.</p></details></div>'''


def review_sync_panel(company_id, job, csrf, catalog_work=None):
    data=dict(job)
    if not data.get('film_sync_enabled') or data.get('node_key') not in ('episode','shots','environment','package'):
        return ''
    state=data.get('film_review_status')
    link = ''
    if state == 'succeeded':
        message = '✅ Film Studio đã xác nhận duyệt. Không cần duyệt lại bên đó.'
    elif state:
        message = '⏳ Đã duyệt tại Liêm Studio; đang chờ Film Studio xác nhận.'
    elif job['status'] == 'review':
        message = 'Kết quả đã sẵn sàng. Duyệt trong phần Kết quả hiện tại để gửi quyết định sang Film Studio.'
        link = '<a href="#review-actions">Đến nút duyệt kết quả ↓</a>'
    elif (job['node_key'] == 'environment' and catalog_work
          and catalog_work['state'] in ('prepared', 'review', 'needs_user')):
        message = 'Danh mục bối cảnh và đạo cụ đang chờ bạn xem và duyệt trước khi tạo ảnh.'
        link = '<a href="#catalog-review">Đến nút duyệt danh mục ↑</a>'
    elif job['status'] == 'waiting_tool':
        message = ('Chưa có kết quả sẵn sàng để duyệt. Xem trạng thái và tiếp tục công cụ '
                   'trong phần Kết quả hiện tại; nút duyệt sẽ xuất hiện khi có nội dung cần duyệt.')
        link = '<a href="#current-result">Xem trạng thái công việc ↓</a>'
    elif job['status'] == 'done':
        message = 'Kết quả đã hoàn tất. Có thể kiểm tra và tiếp tục đồng bộ quyết định sang Film Studio.'
    else:
        message = 'Công việc chưa có kết quả sẵn sàng để duyệt. Theo dõi trạng thái trong phần Kết quả hiện tại.'
        link = '<a href="#current-result">Xem trạng thái công việc ↓</a>'
    error=data.get('film_review_error') or ''
    retry=''
    if job['status']=='done' and state not in ('running','succeeded'):
        retry=f'''<form method="post" action="/companies/{h(company_id)}/workflow/jobs/{h(job['id'])}/studio/sync-review">
{csrf_input(csrf)}<input type="hidden" name="revision" value="{job['input_revision']}"><button>↻ Đồng bộ duyệt sang Film Studio</button></form>'''
    return f'<section class="panel"><h2>🔗 Đồng bộ duyệt Film Studio</h2><p>{h(message)}</p><p role="status">{h(error)}</p>{link}{retry}</section>'
