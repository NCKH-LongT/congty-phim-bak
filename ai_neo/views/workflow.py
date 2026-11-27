"""Workflow."""

from html import escape as h
from ai_neo.views.layout import layout, csrf_input, workspace_nav
from ai_neo.views.attempts import attempt_controls
from ai_neo.views.studio_handoff import handoff_result, clarification_form
from ai_neo.views.studio_requests import uncertain_request_panel, recovery_panel, token_review_panel, input_review_panel


WORKFLOW_STATUS = {
    "archived": "Đã lưu trữ", "cancelled": "Đã hủy", "queued": "Chờ chạy", "running": "Đang tạo", "review": "Chờ duyệt",
    "done": "Hoàn tất", "error": "Lỗi", "waiting_model": "Chờ model",
    "waiting_input": "Chờ bạn bổ sung",
    "rejected": "Đã từ chối", "blocked": "Chờ đầu vào", "blocked_budget": "Chờ ngân sách", "waiting_tool": "Chờ công cụ / media",
}


def workflow_page(user, companies, company, departments, steps, jobs, csrf, custom_readiness=None):
    company_id = h(company["id"])
    roles = [(role["id"], f'{department["name"]} · {role["title"]}')
             for department, department_roles in departments for role in department_roles]
    role_options = '<option value="">Chưa chọn vai trò</option>' + "".join(
        f'<option value="{h(role_id)}">{h(label)}</option>' for role_id, label in roles)
    lanes = []
    for step in steps:
        cards = []
        for job in jobs:
            if job["step_id"] != step["id"] or job["status"] == "done":
                continue
            status = job["status"]
            cards.append(f"""<article class="workflow-card {h(status)}" data-job-id="{h(job['id'])}">
<a href="/companies/{company_id}/workflow/jobs/{h(job['id'])}"><strong>{h(job['title'])}</strong></a>
<small>{h(job['agent_name'] or 'Chưa có nhân sự')}</small>
<span class="workflow-status">{WORKFLOW_STATUS[status]}</span></article>""")
        step_roles = '<option value="">Chưa chọn vai trò</option>' + "".join(
            f'<option value="{h(role_id)}"{" selected" if role_id == step["role_id"] else ""}>{h(label)}</option>'
            for role_id, label in roles
        )
        lanes.append(f"""<section class="workflow-column" data-step-id="{h(step['id'])}">
<div class="workflow-step-heading"><span class="step-handle" title="Kéo để đổi thứ tự">⋮⋮</span>
<div><strong>{h(step['name'])}</strong><small>{h(step['role_title'] or 'Chưa gán vai trò')} · {'Cần duyệt' if step['review_required'] else 'Tự chuyển'}</small></div></div>
<details class="step-config"><summary>Phụ trách &amp; duyệt</summary><form method="post" action="/companies/{company_id}/workflow/steps/{h(step['id'])}/update" class="stack">
{csrf_input(csrf)}<label>Vai trò<select name="role_id">{step_roles}</select></label>
<label class="check-label"><input type="checkbox" name="review_required" value="1"{' checked' if step['review_required'] else ''}> Yêu cầu duyệt</label>
<button class="small-button">Lưu bước</button></form></details>
<div class="workflow-lane" data-step-id="{h(step['id'])}">{''.join(cards) or '<p class="lane-empty">Kéo việc vào đây</p>'}</div></section>""")
    done = "".join(f'<a class="done-job" href="/companies/{company_id}/workflow/jobs/{h(job["id"])}">✓ {h(job["title"])}</a>'
                   for job in jobs if job["status"] == "done")
    custom = company['template'] == 'empty'
    if custom_readiness:
        reasons = '; '.join(custom_readiness['issues'][:3])
        run_status = (f'<section class="panel" id="workflow-readiness"><h2>Quy trình n8n của Liêm ISO</h2>'
            f'<p>{"Sẵn sàng nhận lượt mới" if custom_readiness["ready"] else "Đang chờ cấu hình"}. '
            f'n8n: {h(custom_readiness["release"])}. {h(reasons)}</p>'
            f'<p><a href="/companies/{company_id}/iso#iso-readiness">Xem điều kiện từng bước và chạy qua Phòng ISO →</a></p></section>')
    else:
        run_status = ''
    project_field = (f'<label>Mã dự án Film Studio (tùy chọn)<input name="project_id" maxlength="100" '
                     'placeholder="Dùng khi gửi bản nháp qua MCP"></label>') if not custom else ''
    return layout("Workflow", f"""
<a class="breadcrumb" href="/companies/{company_id}">← {h(company['name'])}</a>
<p>{'Bảng này cho phép giao việc local thủ công. Quy trình do Liêm ISO phát hành trên n8n được chạy tại Phòng ISO.' if custom else 'Tạo bước và kéo thả theo lĩnh vực của bạn.'}</p>
<header><span class="eyebrow">{'CÔNG TY CUSTOM' if custom else 'SẢN XUẤT PHIM'}</span><h1>Workflow trực quan</h1>
<p class="muted">Kéo việc giữa các bước, kéo tiêu đề bước để sắp xếp. Việc chờ duyệt chỉ chuyển sau khi bạn duyệt.</p></header>
{run_status}
<div class="workflow-intro">
<section class="panel"><h2>{'Giao việc local thủ công' if custom else 'Tạo công việc'}</h2><form method="post" action="/companies/{company_id}/workflow/jobs" class="stack">
{csrf_input(csrf)}<label>Tên công việc<input name="title" maxlength="180" placeholder="Ví dụ: Tập 1 — mở đầu" required></label>
<label>Brief<textarea name="brief" maxlength="6000" rows="4" placeholder="Ý tưởng, nhân vật, phong cách, thời lượng..." required></textarea></label>
{project_field}
<label class="check-label"><input type="checkbox" name="review_enabled" value="1" checked> Dừng từng bước để tôi kiểm duyệt</label>
<button>Giao việc vào workflow</button></form></section>
<section class="panel"><h2>Luồng hiện tại</h2><p>{h(' → '.join(step['name'] for step in steps))}.</p>
<p class="muted">Mỗi bước chọn vai trò chịu trách nhiệm. Worker dùng model riêng của nhân sự hoặc model phòng ban; kết quả dừng ở chỗ cần duyệt. Ba bước tạo ảnh cần model loại Tạo ảnh; model văn bản không tạo được file ảnh.</p>
<details><summary>Thêm bước</summary><form method="post" action="/companies/{company_id}/workflow/steps" class="stack">
{csrf_input(csrf)}<label>Tên bước<input name="name" maxlength="80" required></label>
<label>Loại công việc<select name="kind"><option value="script">Kịch bản</option><option value="character">Ảnh nhân vật</option><option value="background">Bối cảnh</option><option value="prop">Đạo cụ</option><option value="custom">Văn bản khác</option></select></label>
<label>Vai trò phụ trách<select name="role_id">{role_options}</select></label>
<label class="check-label"><input type="checkbox" name="review_required" value="1" checked> Yêu cầu tôi duyệt trước khi chuyển bước</label>
<button>Thêm bước</button></form></details></section></div>
<div class="workflow-board" id="workflow-board" data-company-id="{company_id}" data-csrf="{h(csrf)}">{''.join(lanes)}</div>
<section class="panel done-section"><h2>Đã hoàn tất</h2>{done or '<p class="muted">Chưa có workflow hoàn tất.</p>'}</section>
""", workspace_nav(user, companies, csrf, selected=company["id"]),
    '<script src="/static/vendor/Sortable.min.js"></script><script type="module" src="/static/workflow.js"></script>')


def result_block(text):
    if not text:
        return '<p class="muted">Chưa có kết quả.</p>'
    packet = handoff_result(text)
    if packet is not None:
        return packet
    if text.startswith("Ảnh đã tạo: "):
        url = text.splitlines()[0].removeprefix("Ảnh đã tạo: ").strip()
        if url.startswith("/companies/") or url.startswith("https://"):
            return f'<a href="{h(url)}" target="_blank" rel="noopener noreferrer"><img class="result-image" src="{h(url)}" alt="Ảnh do model tạo"></a><pre>{h(text)}</pre>'
    links = ''
    if text.startswith(('Bàn giao từ nguồn ngoài', 'Ảnh nhân vật đã duyệt trên Film Studio:')):
        try:
            data = __import__('json').loads(text.split('\n',1)[1])
            links = '<ul>' + ''.join(f'<li><a href="{h(item["url"])}" target="_blank" rel="noopener noreferrer">↗ {h(str(item["asset_id"]))} · v{h(str(item["version"]))} · {h(item["kind"])}</a></li>' for item in data.get('files',[]) if isinstance(item.get('url'),str) and item['url'].startswith('https://')) + '</ul>'
            links += ''.join(f'<video controls preload="metadata" class="result-video" src="{h(item["url"])}"></video>'
                             for item in data.get('files', []) if item.get('kind') == 'mp4'
                             and isinstance(item.get('url'), str) and item['url'].startswith('https://'))
            links += ''.join(f'<figure><img class="result-image" loading="lazy" src="{h(item["url"])}" alt="{h(str(item.get("asset_id","Ảnh")))}" referrerpolicy="no-referrer"></figure>'
                             for item in data.get('files',[]) if item.get('kind')=='png'
                             and isinstance(item.get('url'),str) and item['url'].startswith('https://'))
        except (ValueError,KeyError,TypeError):
            pass
    return links + f'<pre>{h(text)}</pre>'


def office_task_page(user, companies, company, task, csrf, *, embedded=False):
    import hashlib
    cid = h(company['id'])
    action = (f'<a href="/companies/{cid}?agent={h(task["agent_id"])}&amp;task={h(task["id"])}">Mở nhân viên và thao tác công việc →</a>'
              if task['agent_status'] == 'active' else '<p class="muted">Nhân sự đã được lưu trữ; nội dung công việc được giữ lại để tra cứu.</p>')
    base = f'/companies/{cid}/tasks/{h(task["id"])}'
    cancel_action = ''
    if task['agent_status'] == 'active' and task['status'] == 'doing' and task['output_status'] in ('queued','review','error','waiting_model'):
        cancel_action = f'<form method="post" action="{base}/cancel">{csrf_input(csrf)}<button class="danger-button">Hủy công việc</button></form>'
    elif task['agent_status'] == 'active' and task['status'] == 'cancelled':
        cancel_action = f'<form method="post" action="{base}/retry">{csrf_input(csrf)}<button>Làm lại công việc</button></form>'
    model_hint = (f'<p class="error">{h(task["error_text"])}</p><p><a href="/companies/{cid}/settings#departments">Gán model văn bản cho phòng ban →</a></p>'
                  if task['output_status'] == 'waiting_model' else '')
    error_html = model_hint or f'<p class="error">{h(task["error_text"])}</p>'
    if embedded:
        status = 'done' if task['status']=='done' else task['output_status']
        status_label = {'cancelled': 'Đã hủy', 'waiting_model': 'Chờ model văn bản'}.get(status, status)
        actions = ''
        if status in ('review','manual','error') and task['agent_status']=='active':
            buttons = (f'<button formaction="{base}/retry">Thử lại</button>' if status=='error' else
                       f'<button formaction="{base}/complete">Duyệt &amp; trả lương</button>')
            if status=='review':
                buttons += f'<button formaction="{base}/revise">Yêu cầu sửa</button><button formaction="{base}/reject">Từ chối</button>'
            actions = f'''<form method="post" action="{base}/complete" class="stack">{csrf_input(csrf)}
<label>Hài lòng<select name="rating">{''.join(f'<option value="{n}"{" selected" if n==4 else ""}>{n} sao</option>' for n in range(1,6))}</select></label>
<input type="hidden" name="expected" value="{hashlib.sha256(task['result_text'].encode()).hexdigest()}">
<label>Góp ý<textarea name="feedback" maxlength="2000"></textarea></label><div class="review-actions">{buttons}</div></form>'''
        return f'''<div data-office-job-detail="{h(task['id'])}"><header><h1>{h(task['title'])}</h1>
<p>{h(task['agent_name'])} · {h(status_label)}</p></header><section class="panel"><h2>Kết quả</h2>
{result_block(task['result_text'])}{error_html}{actions}{cancel_action}</section></div>'''
    return layout(task['title'], f'''<a class="breadcrumb" href="/companies/{cid}">← Văn phòng</a>
<header><h1>{h(task['title'])}</h1><p>{h(task['agent_name'])} · {h(task['created_at'])} · {"Đã hủy" if task['status']=='cancelled' else h(task['status'])}</p></header>
<section class="panel"><h2>Yêu cầu</h2><p>{h(task['brief'] or task['title'])}</p></section>
<section class="panel"><h2>Nội dung công việc</h2>{result_block(task['result_text'])}{model_hint}{action}{cancel_action}</section>''',
                  workspace_nav(user, companies, csrf, selected=company['id']))


def workflow_job_page(user, companies, company, job, runs, film_connection, csrf, takes=(), assets=(), attempts=None, *, answer_values=None, answer_error='', provider_requests=(), input_review=None, character_work=None, catalog_work=None, scenery_work=None, film_target=None, embedded=False):
    from .film_reconnect import needs_film_reconnect, film_reconnect
    company_id, job_id = h(company["id"]), h(job["id"])
    from ai_neo.film_sync.character_views import character_panel
    character_html = character_panel(company['id'], job, character_work, csrf)
    from ai_neo.film_sync.catalog_views import catalog_panel
    catalog_html = catalog_panel(company['id'],job,catalog_work,csrf)
    from ai_neo.film_sync.scenery_views import scenery_panel
    scenery_html = scenery_panel(company['id'],job,scenery_work,csrf)
    from ai_neo.film_sync.views import review_sync_panel
    sync_html=review_sync_panel(company['id'],job,csrf,catalog_work)
    status_label = WORKFLOW_STATUS[job['status']]
    provider_response = ''
    if job['status'] in ('error', 'blocked_budget') and job['provider_response']:
        provider_response = ('<details><summary>Phản hồi model · chưa được bàn giao</summary>'
                             f'<pre>{h(job["provider_response"])}</pre></details>')
    run_input = f'<input type="hidden" name="run_id" value="{h(runs[-1]["id"] if runs else "")}">'
    review_forms = f"""<div class="review-actions" id="review-actions"><form method="post" action="/companies/{company_id}/workflow/jobs/{job_id}/approve">
{csrf_input(csrf)}{run_input}<label>Hài lòng <select name="rating">{''.join(f'<option value="{score}"{" selected" if score == 4 else ""}>{score} sao</option>' for score in range(1, 6))}</select></label><button>✓ Duyệt và chuyển bước tiếp</button></form>
<form method="post" action="/companies/{company_id}/workflow/jobs/{job_id}/reject" class="stack">
{csrf_input(csrf)}{run_input}<label>Yêu cầu sửa<textarea name="feedback" maxlength="2000" rows="3" placeholder="Góp ý để nhân sự làm lại"></textarea></label>
<button class="secondary-button">↺ Yêu cầu sửa</button></form>
<form method="post" action="/companies/{company_id}/workflow/jobs/{job_id}/decline" class="stack">
{csrf_input(csrf)}{run_input}<label>Lý do từ chối<textarea name="feedback" maxlength="2000" rows="3"></textarea></label>
<button class="danger-button">✕ {'Từ chối theo quy trình ISO' if job['iso_revision_id'] else 'Từ chối và dừng'}</button></form></div>""" if job["status"] == "review" else ""
    retry_label = 'Làm lại / tiếp tục công cụ' if job['status'] == 'waiting_tool' else 'Chạy lại'
    retry_form = f'<form method="post" action="/companies/{company_id}/workflow/jobs/{job_id}/retry">{csrf_input(csrf)}<button>{retry_label}</button></form>' if job["status"] in ("error", "waiting_model", "blocked_budget", "waiting_tool") else ""
    if character_work and character_work['progress'].get('workflow') == 'characters_v2' and character_work['operation_status']!='succeeded':
        review_forms = ''
        if job['status'] == 'review':
            retry_form = f'<form method="post" action="/companies/{company_id}/workflow/jobs/{job_id}/retry">{csrf_input(csrf)}<button>Kiểm tra / tiếp tục ảnh</button></form>'
    error_text = job['error_text']
    error_class = 'error'
    if attempts:
        exhausted = not attempts['unlimited'] and attempts['used'] >= attempts['limit']
        if exhausted and retry_form:
            retry_form = '<p class="muted">Cần tăng lượt hoặc xin admin cấp thêm trước khi chạy lại.</p>'
        if job['budget_block_reason'] == 'attempt_limit' and not exhausted:
            error_text = 'Đã có quyền thử tiếp. Bấm Chạy lại để kiểm tra ngân sách và tiếp tục công việc.'
            error_class = 'muted'
            status_label = 'Chờ chạy lại'
        elif job['budget_block_reason'] == 'attempt_limit':
            status_label = 'Cần thêm lượt thử'
    reconciliation = uncertain_request_panel(company['id'], provider_requests, csrf)
    recovery = recovery_panel(provider_requests, job['input_revision'])
    recovery += token_review_panel(company['id'], provider_requests, job['input_revision'])
    input_review_html = input_review_panel(company['id'], job['id'], input_review, csrf)
    if job['budget_block_reason'] in ('input_review', 'input_rejected'):
        status_label = 'Chờ duyệt đầu vào' if job['budget_block_reason'] == 'input_review' else 'Đầu vào không được duyệt'
        retry_form = ''
    if job['budget_block_reason'] == 'network_retry':
        status_label = 'Đang chờ tự thử lại kết nối'
        error_class = 'muted'
        retry_form = ''
    if reconciliation:
        status_label = 'Cần đối soát lượt gọi'
        error_text = 'Lượt gọi trước bị gián đoạn. Xem nguyên nhân và đối soát bên dưới trước khi thử lại.'
        retry_form = ''
    connection_notice = ''
    if needs_film_reconnect(film_connection, error_text):
        connection_notice = film_reconnect(company['id'], csrf)
        retry_form = ''
    mode_form = (f'<form method="post" action="/companies/{company_id}/workflow/jobs/{job_id}/review-mode" class="inline-form">'
        f'{csrf_input(csrf)}<label>Chế độ duyệt<select name="mode">' + ''.join(
        f'<option value="{mode}"{" selected" if mode == job["review_override"] else ""}>{label}</option>'
        for mode,label in (("inherit","Theo cấu hình"),("manual","Thủ công"),("auto","Tự động"))) + '</select></label><button>Lưu</button></form>'
        if job["status"] not in ("running","review","waiting_input","done","rejected","archived","cancelled") else '')
    studio_forms = ''
    future_review = ''
    if job['plan_id']:
        project_mode = 'legacy' if job['project_review_mode'] == 'auto' and not job['project_auto_media'] else job['project_review_mode']
        choices = ''.join(f'<option value="{value}"{" selected" if value == project_mode else ""}>{label}</option>'
                          for value,label in (('inherit','Theo mặc định từng bước'),('manual','Tôi duyệt các lần sau'),('auto','Tự duyệt các lần sau')))
        if project_mode == 'legacy':
            choices = '<option value="" selected disabled>Tự duyệt văn bản theo thiết lập cũ</option>' + choices
        future_review = f'''<section class="panel"><h2>Duyệt các lần sau của dự án</h2>
<form method="post" action="/companies/{company_id}/workflow/jobs/{job_id}/studio/future-review" class="stack">{csrf_input(csrf)}
<input type="hidden" name="revision" value="{job['input_revision']}"><label>Chế độ duyệt của dự án<select name="mode">{choices}</select></label>
<p>Áp dụng cho các lượt bắt đầu sau khi lưu; bản đang chờ vẫn giữ quyết định hiện tại. Ở chế độ tự duyệt, văn bản và media do hệ thống tạo được chuyển sau khi kiểm tra điều kiện và biên nhận; kiểm tra này không bảo đảm chất lượng hình ảnh hoặc video. Quản lý kiểm danh mục và ảnh nhân vật theo tiêu chí. File do bạn bàn giao thủ công vẫn cần duyệt riêng. Quy tắc riêng của tập hoặc công việc được ưu tiên.</p>
<button>Lưu chế độ cho dự án</button></form></section>'''
        studio_forms = f'<p><a href="/companies/{company_id}/studio#plan-{h(job["plan_id"])}">← Kế hoạch và các bước phụ thuộc</a> · Phiên bản đầu vào {job["input_revision"]}</p>'
        if job['node_key'] == 'takes' and job['status'] == 'waiting_tool' and film_target and film_target.get('shotId') and film_target.get('paidConfirmed') is False:
            request = film_target.get('request') or {}
            options = request.get('options') or {}
            studio_forms += f'''<div class="panel"><h3>Shot đã tự xác định</h3>
<p>{h(str(film_target.get('label') or film_target['shotId']))} · {h(str(options.get('durationSec', 5)))} giây · {h(str(options.get('resolution', '720p')))}</p>
<p>Film Studio sẽ kiểm tra lại kịch bản, ảnh, model và ngân sách trước khi tạo video. Lượt tạo có thể phát sinh chi phí.</p>
<form method="post" action="/companies/{company_id}/studio/film-target">{csrf_input(csrf)}
<input type="hidden" name="job_id" value="{job_id}"><input type="hidden" name="revision" value="{job['input_revision']}">
<input type="hidden" name="target_id" value="{h(film_target['shotId'])}"><input type="hidden" name="confirm_paid" value="1">
<input type="hidden" name="model" value="{h(str(request.get('model') or 'dreamina-seedance-2-0-mini-260615'))}">
<input type="hidden" name="duration" value="{h(str(options.get('durationSec', 5)))}"><input type="hidden" name="resolution" value="{h(str(options.get('resolution', '720p')))}">
<input type="hidden" name="ratio" value="{h(str(options.get('aspectRatio', '16:9')))}"><button>Xác nhận tạo video cho shot này</button></form></div>'''
        if job['status'] not in ('running','done','archived','cancelled'):
            studio_forms += f'<form method="post" action="/companies/{company_id}/workflow/jobs/{job_id}/studio/cancel">{csrf_input(csrf)}<input type="hidden" name="revision" value="{job["input_revision"]}"><button class="danger-button">Hủy công việc</button></form>'
        if job['status'] not in ('running','rejected','blocked','queued','waiting_model','waiting_input'):
            studio_forms += f'<details><summary>Sửa bước này và đầu ra phụ thuộc</summary><form method="post" action="/companies/{company_id}/workflow/jobs/{job_id}/studio/revise" class="stack">{csrf_input(csrf)}<label>Phần cần sửa<textarea name="feedback" maxlength="2000" required></textarea></label><button>Tạo phiên bản mới</button></form></details>'
        if job['status'] == 'waiting_tool' and not character_work:
            if job['node_key'] in ('characters', 'takes', 'master'):
                studio_forms += f'<p>Liêm Studio tự kiểm tra đích trong dự án Film Studio đã liên kết. <a href="/companies/{company_id}/studio?target_job={job_id}">Kiểm tra hoặc chỉnh đích trong Liêm Studio →</a></p>'
            route = ('Ảnh nhân vật: tạo bằng công cụ Film Studio (Seedream). Chọn nhân vật trong danh mục đã duyệt.'
                     if job['node_key'] == 'characters' else
                     'Ảnh bối cảnh và đạo cụ: tạo bằng model ảnh của phòng Mỹ thuật; có hỗ trợ Gemini Image. PNG được gửi sang Film Studio để duyệt.'
                     if job['node_key'] == 'environment' else 'Công việc đang chờ công cụ hoặc đầu vào media.')
            studio_forms += f'''<div class="panel"><p>{h(route)}</p>
<p><a href="/companies/{company_id}/studio#plan-{h(job['plan_id'])}">Kiểm tra dự án / danh mục đã duyệt →</a> ·
<a href="/companies/{company_id}/settings#models">Cấu hình model ảnh / đơn giá →</a></p>
<p>Làm lại sẽ kiểm tra điều kiện mới hoặc tiếp tục lượt đã có; không tự bỏ qua duyệt hoặc gọi lại lượt chưa rõ kết quả.</p></div>'''
            studio_forms += f'''<details open><summary>Bàn giao từ công cụ bên ngoài</summary><p>Đường dẫn sẽ mở tại nguồn để bạn kiểm tra. Hệ thống chưa tự xác minh file ngoài, nên luôn chờ bạn duyệt riêng.</p>
<form method="post" action="/companies/{company_id}/workflow/jobs/{job_id}/studio/evidence" class="stack">{csrf_input(csrf)}<input type="hidden" name="revision" value="{job["input_revision"]}">
<label>Mã job / biên nhận từ công cụ<input name="provider_job_id" maxlength="200"></label>
<div class="budget-fields"><label>Mã tài sản<input name="asset_id" maxlength="100" placeholder="C1 / B1 / S1-take1"></label><label>Phiên bản<input name="version" maxlength="100" value="1"></label><label>Loại file<select name="kind"><option value="png">PNG · ảnh</option><option value="mp4">MP4 · video</option><option value="json">JSON · timeline/mapping</option><option value="wav">WAV · âm thanh</option><option value="srt">SRT · phụ đề</option></select></label></div>
<label>Link xem/tải file (HTTPS)<input name="media_url" type="url" maxlength="2000" placeholder="https://…"></label>
<div class="budget-fields"><label>Model / công cụ<input name="model_name" maxlength="200"></label><label>Thời lượng thực (giây, với video)<input type="number" step="0.01" min="0" name="actual_duration"></label></div>
<label>Ghi chú kiểm tra file<textarea name="qc_notes" rows="2" maxlength="2000"></textarea></label>
<details><summary>Mapping, timeline và quyền nhạc</summary><div class="stack"><label>Revision Liêm AI Maker<input name="external_revision" maxlength="100"></label><label>Duyệt tại Liêm AI Maker<select name="external_approval"><option value="pending">Chưa xác nhận</option><option value="approved">Đã kiểm: đã được duyệt</option></select></label><label><input type="checkbox" name="mapping_clear" value="1"> Đã kiểm mapping, không còn unresolved</label><label>Mã timeline đã khóa<input name="locked_timeline" maxlength="200"></label><label>Nguồn / quyền sử dụng nhạc<input name="license" maxlength="2000"></label></div></details>
<details><summary>Nâng cao: manifest nhiều file</summary><label>JSON đầy đủ (ghi đè các trường trên)<textarea name="manifest" rows="8" maxlength="50000" placeholder='{{"provider_job_id":"…","files":[{{"asset_id":"C1","version":1,"kind":"png","url":"https://…"}}]}}'></textarea></label></details>
<button>Đưa vào hàng chờ duyệt</button></form></details>'''
    image_runs = [run for run in runs if run["step_kind"] in ("character", "background", "prop") and run["result_text"]]
    image_ready = {run["step_kind"] for run in image_runs} == {"character", "background", "prop"}
    image_submit_id = image_runs[-1]["id"] if image_ready else ""
    history_parts = []
    for run in runs:
        can_submit = not job['plan_id'] and job['status'] != 'archived' and film_connection and (job["project_id"] or film_connection["project_id"]) and run["result_text"] and not run["external_status"] and (run["step_kind"] == "script" or run["id"] == image_submit_id)
        label = "Gửi kịch bản nháp" if run["step_kind"] == "script" else "Gửi catalog prompt ảnh"
        submit = f'<form method="post" action="/companies/{company_id}/workflow/jobs/{job_id}/runs/{h(run["id"])}/submit">{csrf_input(csrf)}<button class="secondary-button">{label} sang Film Studio</button></form>' if can_submit else ""
        history_parts.append(f'<article class="history-item" id="run-{h(run["id"])}"><strong>{h(run["step_name"])} · {h(run["agent_name"] or "Chưa gán")}</strong>{result_block(run["result_text"])}<p class="muted">{h(run["review_mode"])} · {h(run["review_decision"])} · {h(run["feedback"])} · {h(run["external_status"])}</p>{submit}</article>')
    history = "".join(history_parts)
    take_parts = []
    for take in takes:
        preview = (f'<video controls preload="metadata" style="max-width:100%;width:720px" '
                   f'src="/companies/{company_id}/video/takes/{h(take["id"])}.mp4"></video>'
                   if take["file_name"] else "")
        request_take = (f'<form method="post" action="/companies/{company_id}/workflow/jobs/{job_id}/reel/takes/{h(take["id"])}/approve">'
                        f'{csrf_input(csrf)}<button>Xin duyệt take này</button></form>') if take["status"] == "review" and job["status"] != "archived" else ""
        take_parts.append(f'<article class="history-item"><strong>Take {h(take["id"][:8])} · {h(take["status"])}</strong>'
                          f'{preview}<p class="muted">{h(take["error_text"])}</p>{request_take}</article>')
    script_request = (f'<form method="post" action="/companies/{company_id}/workflow/jobs/{job_id}/reel/script">'
                      f'{csrf_input(csrf)}<button>Xin duyệt kịch bản qua passcode</button></form>') if job["step_kind"] == "script" and job["status"] == "review" else ""
    render_request = (f'<form method="post" action="/companies/{company_id}/workflow/jobs/{job_id}/reel/render">'
                      f'{csrf_input(csrf)}<button>Xin dựng video nháp</button></form>') if image_runs and job["status"] != "archived" else ""
    asset_rows = "".join(f'<li><strong>{h(asset["kind"])} v{asset["version"]}</strong> · {h(asset["model_name"])} · '
                         f'{h(asset["sha256"][:12] if asset["sha256"] else "URL ngoài")}</li>' for asset in assets)
    legacy_media = f"""<section class="panel job-detail"><h2>Phiên bản ảnh</h2><ul>{asset_rows or '<li>Chưa có ảnh được tạo.</li>'}</ul></section>
<section class="panel job-detail"><h2>Cuốn phim &amp; kiểm duyệt</h2>
<button type="button" data-reel-open>Xem cuốn phim</button>
<p class="muted">Yêu cầu sẽ mở trang xác nhận bằng passcode; Discord gửi liên kết nếu đã cấu hình webhook.</p>
</section>
<dialog id="film-reel" aria-label="Cuốn phim và danh sách take"><div class="reel-head"><h2>🎞 Cuốn phim · {h(job['title'])}</h2>
<button type="button" data-reel-close aria-label="Đóng">✕</button></div>
<p class="muted">Nguồn: Liêm\'s Studio · video MP4 nháp từ ảnh cục bộ. Làm mới trang để cập nhật trạng thái.</p>
<div class="review-actions">{script_request}{render_request}<button type="button" data-reel-refresh>Làm mới trạng thái</button></div>
{''.join(take_parts) or '<p class="muted">Chưa có take.</p>'}</dialog>""" if not job["plan_id"] else ""
    if character_work:
        mode_form = ''
    processing = (f'<p class="processing-indicator" role="status" aria-live="polite">'
                  f'<span class="processing-indicator-dot" aria-hidden="true"></span>'
                  f'Đang xử lý bằng model · {h(job["agent_name"] or "Nhân viên")} đang tạo kết quả. Trạng thái sẽ tự cập nhật.</p>'
                  if job['status'] == 'running' else '')
    content = f"""
<a class="breadcrumb" href="/companies/{company_id}/{'studio' if company['studio_profile'] else 'workflow'}">← {'Kế hoạch phim' if company['studio_profile'] else 'Workflow custom'} {h(company['name'])}</a>
<header><span class="eyebrow">{h(job['step_name'])} · {status_label}</span><h1>{h(job['title'])}</h1>
<p class="muted">Phụ trách: {h(job['agent_name'] or 'Chưa có nhân sự')} · Mã dự án: {h(job['project_id'] or 'Chưa chọn')} · {'Có kiểm duyệt' if job['review_enabled'] else 'Tự chuyển bước'}</p></header>
<section class="panel job-detail"><h2>Brief</h2><p>{h(job['brief'])}</p></section>
{character_html}
{catalog_html}
{scenery_html}
{sync_html}
{future_review}
<section class="panel job-detail" id="current-result"><h2>Kết quả hiện tại</h2>{processing}{result_block(job['result_text'])}
{f'<p class="{error_class}">{h(error_text)}</p>' if error_text else ''}
{connection_notice}{provider_response}{reconciliation}{recovery}{input_review_html}{f'<p class="error" role="alert">{h(answer_error)}</p>' if answer_error else ''}
{clarification_form(company['id'], job, runs, csrf, answer_values)}{review_forms}{attempt_controls(company['id'], job, attempts, csrf)}{retry_form}{mode_form}{studio_forms}</section>
<section class="panel job-detail"><h2>Lịch sử bàn giao</h2>{history or '<p class="muted">Chưa có kết quả.</p>'}</section>
{legacy_media}
"""
    if embedded:
        return f'<div data-office-job-detail="{h(job["id"])}">{content}</div>'
    return layout(job["title"], content, workspace_nav(user, companies, csrf, selected=company["id"]),
        '<script src="/static/reel.js" defer></script>' if not job['plan_id'] else
        '<script src="/static/studio-answers.js" defer></script>', live=bool(job['plan_id']) and not answer_error)
