"""HTML for the production plan; ordinary links/forms also work without JS."""
import json
from html import escape as h
from ai_neo.views.studio_requests import REQUEST_STATUS
from .views import layout, workspace_nav, csrf_input, WORKFLOW_STATUS
from .studio_pipeline import BLUEPRINT, CATEGORIES, NODE_MAP
from .views.attempts import attempt_fields
from .film_sync.views import plan_film_panel
from .film_mcp.config import legacy_film_enabled


def budget_fields(values=None):
    values = values or {}
    names = ('Văn bản', 'Ảnh', 'Video', 'Hậu kỳ', 'Dự phòng')
    return '<div class="budget-fields">' + ''.join(f'<label>{name} (USD)<input type="number" name="{key}" min="0" max="10000" step="0.000001" value="{h(str(values[key])) if values.get(key) is not None else ""}" placeholder="Không giới hạn"></label>' for key,name in zip(CATEGORIES,names)) + '</div>'


def estimate_fields(estimate):
    unknown = ', '.join(estimate['unknown'])
    return f'''<details class="budget-estimator" data-text-cost="{estimate['text_per_attempt']}" data-unknown="{int(bool(unknown))}">
<summary>💡 Gợi ý kinh phí</summary><p>Dự toán theo quy mô phim; bạn có thể đổi mọi giả định bên dưới. Giá ảnh/video dưới đây là số giả định để lập kế hoạch, hãy thay bằng báo giá của công cụ bạn dùng.</p>
<div class="budget-fields"><label>Thời lượng (giây)<input data-estimate="seconds" type="number" min="1" max="36000" value="60"></label>
<label>Số ảnh cần tạo<input data-estimate="images" type="number" min="0" max="10000" value="16"></label>
<label>Giá / ảnh (USD, tham khảo Seedream)<input data-estimate="imageRate" type="number" min="0" step="0.000001" value="{estimate.get('image_per_image',0.018)}"></label>
<label>Giá / giây video (USD)<input data-estimate="videoRate" type="number" min="0" step="0.001" value="0.08"></label>
<label>Hậu kỳ (USD)<input data-estimate="post" type="number" min="0" step="0.01" value="2"></label>
<label>Dự phòng (%)<input data-estimate="contingency" type="number" min="0" max="100" value="20"></label></div>
<p class="muted">Ảnh và video nhân với số lượt thử của kế hoạch. Văn bản ước tính tối đa 80.000 token vào + 4.096 token ra / người / lượt, theo giá model đã lưu. Model nội bộ chưa tính điện và máy chủ.</p>
{f'<p class="muted">Chưa đủ đơn giá: {h(unknown)}. Tạm dự trù thêm 2 USD cho văn bản; cần cập nhật giá model để chạy dịch vụ ngoài.</p>' if unknown else ''}
<output class="budget-suggestion" aria-live="polite"></output><button type="button" class="secondary-button" data-apply-budget>Điền kinh phí gợi ý</button>
<p class="muted">Nút này chỉ điền biểu mẫu; bấm Lưu/Tạo kế hoạch để áp dụng. Dự phòng là khoản riêng, không tự cộng vào trần từng mục. Hiện hệ thống chặn chi phí gọi văn bản; media chạy bên công cụ ngoài cần kiểm tra chi phí riêng.</p></details>'''


def studio_page(user, companies, company, data, csrf, capabilities=None):
    legacy_enabled = legacy_film_enabled()
    cid = h(company['id'])
    base = f'/companies/{cid}/studio'
    fields = csrf_input(csrf)
    estimate = estimate_fields(data['estimate'])
    routes = {'Vy': 'Seedream qua Film Studio', 'Hải': 'Video qua Film Studio', 'Quân': 'Render qua Film Studio'}
    people = ''.join(f'<article class="studio-person"><strong>{h(item["name"])}</strong><span>{h(item["title"])}</span><small>{h(item["department"])} · {h(routes.get(item["studio_key"], item["model"] or "Chưa gán model phòng"))}</small><details><summary>Hướng dẫn bổ sung chưa hợp nhất</summary><pre>{h(item["prompt"] or "Chuyên môn đã dùng skill phòng ban. Mở Skill phòng ban để xem hoặc chỉnh sửa.")}</pre></details></article>' for item in data['staff'])
    if not people:
        people = '<p>' + ' · '.join(h(item['name']) for item in BLUEPRINT['staff']) + '</p>' + f'<form method="post" action="{base}/setup">{fields}<p>Sáu phòng, 11 chuyên viên và prompt từ update.md. Quy trình phim duy nhất của công ty.</p><button>Áp dụng đội Liêm Movie</button></form>'
    if not legacy_enabled:
        history = ''.join(f'<li><strong>{h(plan["title"])}</strong> · '
            f'{"Đã đóng băng" if plan["frozen_at"] else "Chờ chuyển đổi"} · '
            f'<a href="#history-{h(plan["id"])}">Xem trạng thái</a></li>' for plan in data['plans'])
        details = ''.join(f'<section class="panel" id="history-{h(plan["id"])}"><h2>{h(plan["title"])}</h2>'
            f'<p>Run cũ giữ nguyên kết quả và biên nhận; không tự chạy lại qua AI Film.</p>'
            f'<p>Mã kế hoạch: <code>{h(plan["id"])}</code></p></section>' for plan in data['plans'])
        return layout('Liêm Movie · Sản xuất',f'''<a class="breadcrumb" href="/companies/{cid}">← Văn phòng</a>
<h1>Kế hoạch phim</h1><p>Luồng Film Studio cũ đã đóng băng. Tạo run mới trong kho riêng của revision n8n.</p>
<p><a class="primary-button" href="/companies/{cid}/direct-film">Dựng phim trực tiếp</a> ·
<a href="/companies/{cid}/film-models">Model phim video</a> · <a href="/companies/{cid}/iso">Phòng ISO</a></p>
<section class="panel"><h2>Đội sản xuất</h2><div class="studio-team">{people}</div></section>
<section class="panel"><h2>Lịch sử kế hoạch cũ</h2><ul>{history or '<li>Chưa có.</li>'}</ul></section>{details}''',
            workspace_nav(user,companies,csrf,company['id']))
    projects = sorted({row['project_id'] for row in data['plans']})
    options = ''.join(f'<option>{h(value)}</option>' for value in projects)
    plans = []
    for plan in data['plans']:
        cards = []
        for job in data['jobs']:
            if job['plan_id'] != plan['id']:
                continue
            depends = ' + '.join(NODE_MAP[key][2] for key in NODE_MAP[job['node_key']][4]) or 'Người dùng'
            status, error = WORKFLOW_STATUS[job['status']], job['error_text']
            if job['has_uncertain_request']:
                status = 'Cần đối soát lượt gọi'
                error = 'Lượt gọi trước bị gián đoạn. Mở công việc để xem nguyên nhân và đối soát.'
            elif job['budget_block_reason'] == 'network_retry':
                status = 'Đang chờ tự thử lại kết nối'
            elif job['status'] == 'blocked_budget' and job['budget_block_reason'] == 'attempt_limit':
                status = 'Chờ chạy lại' if user['role'] == 'admin' else 'Kiểm tra lượt thử'
                error = ('Admin không giới hạn lượt thử. Mở công việc để chạy lại.' if user['role'] == 'admin'
                         else 'Mở công việc để tăng lượt, xin thêm hoặc xem số lượt đã được cấp.')
            cards.append(f'<a class="studio-node {h(job["status"])}" href="/companies/{cid}/workflow/jobs/{h(job["id"])}"><small>Nhận từ: {h(depends)} · Phụ trách: {h(job["agent_name"] or "Chưa gán")}</small><strong>{h(job["step_name"])}</strong><span>{h(status)} · v{job["input_revision"]}</span><small>{h(error)}</small></a>')
        done = sum(job['plan_id'] == plan['id'] and job['status'] == 'done' for job in data['jobs'])
        cancel_form = (f'<p class="muted">Kế hoạch đã hủy; lịch sử và dự án Film Studio được giữ lại.</p>' if plan['cancelled_at'] else
            '<p class="muted">Kế hoạch AI Film đã đóng băng; lịch sử và biên nhận được giữ lại.</p>' if plan['frozen_at'] else
            f'<form method="post" action="{base}/cancel">{fields}<input type="hidden" name="plan_id" value="{h(plan["id"])}">'
            f'<input type="hidden" name="revision" value="{plan["revision"]}"><button class="danger-button">Hủy kế hoạch</button></form>')
        plans.append(f'''<section class="panel studio-plan" id="plan-{h(plan['id'])}"><h2>{h(plan['title'])}</h2>
<p>{h(plan['project_id'])} · Tập {h(plan['episode'] or '—')} · Nhóm {h(plan['shot_group'] or '—')} · Shot {h(plan['shot'] or '—')}</p>
{cancel_form}{plan_film_panel(plan, data.get('film_operations', []), csrf, data['jobs']) if legacy_enabled and not plan['cancelled_at'] else ''}
<details class="plan-editor"><summary>✎ Sửa kế hoạch / tên phim</summary><form method="post" action="{base}/edit" class="stack">{fields}
<input type="hidden" name="plan_id" value="{h(plan['id'])}"><input type="hidden" name="revision" value="{plan['revision']}">
<label>Tên phim / nhóm việc<input name="title" value="{h(plan['title'])}" maxlength="180" required></label>
<label>Brief<textarea name="brief" maxlength="12000" rows="6" required>{h(plan['brief'])}</textarea></label>
<div class="budget-fields"><label>Tập<input name="episode" value="{h(plan['episode'])}" maxlength="100"></label><label>Nhóm shot<input name="shot_group" value="{h(plan['shot_group'])}" maxlength="100"></label><label>Shot<input name="shot" value="{h(plan['shot'])}" maxlength="100"></label></div>
<p class="muted">Đổi tên giữ nguyên kết quả. Đổi brief hoặc phạm vi sẽ chạy lại 11 bước với phiên bản mới; kết quả cũ còn trong lịch sử. Project ID giữ nguyên để bảo toàn liên kết và chi phí.</p>
<label><input type="checkbox" name="restart" value="1"> Tạo phiên bản mới khi đổi brief/phạm vi đã có kết quả</label><button>Lưu kế hoạch</button></form></details>
<label>{done}/11 bước hoàn tất <progress value="{done}" max="11"></progress></label><div class="studio-flow">{''.join(cards)}</div>
<details><summary>Hạn mức dự án và số lần thử</summary><form method="post" action="{base}/budget" class="stack">{fields}<input type="hidden" name="plan_id" value="{h(plan['id'])}">
{budget_fields(json.loads(plan['budgets']))}{attempt_fields(user, plan['max_attempts'])}{estimate}<p class="muted">Để trống ô USD = không giới hạn; 0 = không cho chi phí phát sinh. Ngân sách chia sẻ giữa các kế hoạch cùng Project ID.</p><button>Lưu hạn mức</button></form></details></section>''')
    policy_rows = ''.join(f'<li>{h(p["project_id"])} / {h(p["episode"] or "mọi tập")} / {h(p["shot_group"] or "mọi nhóm")} / {h(p["shot"] or "mọi shot")}: <b>{h(p["mode"])}</b></li>' for p in data['policies'])
    requests = []
    for req in data['requests']:
        detail = f'/companies/{cid}/workflow/jobs/{h(req["job_id"])}'
        fix = (f'<p>{h(req["error_text"])}</p><a href="{detail}#request-{h(req["id"])}">Xem nguyên nhân và đối soát →</a>' if req['status'] == 'uncertain' else '')
        requests.append(f'<tr><td><a href="{detail}">{h(req["title"])}</a></td><td>{h(req["model_name"])}</td><td>v{req["revision"]} · {req["attempt"]}</td><td>{h(REQUEST_STATUS.get(req["status"], req["status"]))}{fix}</td><td>${req["reserved_usd"]:.6f}</td><td>{h(str(req["actual_usd"]) if req["actual_usd"] is not None else "Chưa rõ")}</td></tr>')
    archive = ''.join(f'<li><a href="/companies/{cid}/workflow/jobs/{h(row["id"])}">{h(row["title"])}</a></li>' for row in data['archive'])
    archive += ''.join(f'<li><a href="/companies/{cid}/tasks/{h(row["id"])}">{h(row["title"])}</a></li>' for row in data['archive_tasks'])
    tool_html = ''
    if capabilities is not None:
        tool_html = ''.join(f'<details><summary>{h(tool["name"])}</summary><pre>{h(json.dumps(tool.get("inputSchema",{}),ensure_ascii=False,indent=2))}</pre></details>' for tool in capabilities)
    return layout('Liêm Movie · Sản xuất', f'''<a class="breadcrumb" href="/companies/{cid}">← Văn phòng</a>
<header><span class="eyebrow">LIÊM MOVIE COMPANY</span><h1>Kế hoạch phim</h1><p class="muted">Một workflow Liêm Movie · 6 phòng · 11 chuyên viên</p><p>Cốt truyện → Kịch bản tập / Mỹ thuật song song → Shotlist → Gói shot → Take → Hậu kỳ → Bàn giao.</p>
<a href="/companies/{cid}/settings">Cấu hình model phòng ban</a> · <a href="/companies/{cid}/insights">Token &amp; chi phí</a></header>
<section class="panel"><h2>Đội sản xuất</h2><div class="studio-team">{people}</div></section>
<div class="workflow-intro"><section class="panel"><h2>Tạo kế hoạch</h2><form method="post" action="{base}/plans" class="stack">{fields}
<label>Tên phim / nhóm việc<input name="title" maxlength="180" required></label><label>Brief<textarea name="brief" maxlength="12000" rows="5" required></textarea></label>
<p>Pipeline phim trực tiếp dùng model của công ty và lưu media tại AI NEO. Nếu bước chưa có model phù hợp, kế hoạch chờ cấu hình.</p>
<details><summary>Mã nhóm ngân sách nội bộ (tùy chọn)</summary><label>Project ID nội bộ<input name="project_id" maxlength="100"></label><small>Mã này dùng chia sẻ ngân sách giữa các kế hoạch.</small></details>
<div class="budget-fields"><label>Tập<input name="episode" maxlength="100"></label><label>Nhóm shot<input name="shot_group" maxlength="100"></label><label>Shot<input name="shot" maxlength="100"></label></div>
{budget_fields()}{attempt_fields(user)}
{estimate}<p class="muted">Để trống = không giới hạn. Nhập 0 USD = chỉ cho phép model không tính phí đã khai báo. Nếu Project ID đã tồn tại, để trống toàn bộ để kế thừa hạn mức của dự án đó. Mỗi tập/nhóm/shot có thể có kế hoạch độc lập. Chỉ bước đủ đầu vào mới chạy.</p><button>Tạo kế hoạch và giao An</button></form></section>
<section class="panel"><h2>Chế độ duyệt</h2><p>Ưu tiên: công việc → shot → nhóm shot → tập → dự án → mặc định từng vai trò. Thay đổi áp dụng cho lượt chưa bắt đầu.</p>
<form method="post" action="{base}/policy" class="stack">{fields}<label>Dự án<select name="project_id" required>{options}</select></label><label>Tập (trống = mọi tập)<input name="episode" maxlength="100"></label><label>Nhóm shot<input name="shot_group" maxlength="100"></label><label>Shot<input name="shot" maxlength="100"></label><label>Chế độ<select name="mode"><option value="manual">Thủ công · Duyệt / Sửa / Từ chối</option><option value="auto">Tự động sau kiểm tra</option><option value="inherit">Bỏ ghi đè, theo cấp trên</option></select></label><button>Lưu chính sách</button></form><ul>{policy_rows}</ul>
<p class="muted">Kết quả media vẫn cần kiểm tra file và xác nhận theo chính sách duyệt.</p></section></div>
{''.join(plans) or '<section class="panel"><p>Chưa có kế hoạch sản xuất.</p></section>'}
<details class="panel"><summary>Lịch sử workflow trước khi chuyển đổi</summary><p>Chỉ xem kết quả cũ; công việc mới chạy trong kế hoạch phía trên.</p><ul>{archive or "<li>Chưa có dữ liệu cũ.</li>"}</ul></details>
{f'<section class="panel"><h2>Công cụ AI Film cũ</h2><a href="{base}?tools=1">Đọc schema kết nối cũ</a>{tool_html}</section>' if legacy_enabled else ''}
<section class="panel"><h2>Lượt gọi và đối soát</h2><div class="table-scroll"><table><thead><tr><th>Việc</th><th>Model</th><th>Bản / lần</th><th>Trạng thái</th><th>Giữ chỗ USD</th><th>Thực tế USD</th></tr></thead><tbody>{''.join(requests)}</tbody></table></div><p class="muted">Timeout/worker khởi động lại: giữ hạn mức, tra job cũ; không tự gửi lại.</p></section>''', workspace_nav(user, companies, csrf, selected=company['id']), '<script type="module" src="/static/studio.js"></script>', live=True)
