"""Settings."""

from html import escape as h
from ai_neo.model_catalog import PRESETS
from ai_neo.model_pricing import reference_pricing, GOOGLE_SOURCE, QWEN_SOURCE, CHECKED_AT, ROUTER_TIERS, ROUTER_ENDPOINT
from ai_neo.views.layout import layout, csrf_input, workspace_nav
from ai_neo.views.accounts import resource_summary
from ai_neo.views.model_settings import model_config_forms
from ai_neo.views.model_recommendations import department_model_recommendations
from ai_neo.views.openrouter_plan import openrouter_plan_panel
from ai_neo.model_connection import connection_info
from ai_neo.film_mcp.config import legacy_film_enabled


def model_options(models, selected=None, inherit="Kế thừa từ phòng ban", modality=None):
    choices = [f'<option value="">{h(inherit)}</option>']
    for model in models:
        if modality and model['modality'] != modality:
            continue
        if not dict(model).get("enabled",1) and selected != model["id"]:
            continue
        chosen = ' selected' if selected == model["id"] else ''
        info = connection_info(model)
        missing = info['credential'] == 'missing'
        mismatch = info['model_mismatch']
        warning = ' · Thiếu API key' if missing else ' · Sai model ID / endpoint' if mismatch else ''
        choices.append(f'<option value="{h(model["id"])}"{chosen}{" disabled" if missing or mismatch else ""}>{h(model["name"])} · {h(info["provider"])} · {h(model["modality"])}{warning}</option>')
    return "".join(choices)


def model_pricing_note(model):
    source = model['pricing_source']
    if source.startswith('https://'):
        tiers = ROUTER_TIERS.get(model['model_name'], ()) if model['base_url'].rstrip('/') == ROUTER_ENDPOINT else ()
        tier_note = (' Ngữ cảnh dài: ' + '; '.join(f'từ {minimum:,} token vào: ${i:g}/${o:g}'
                      for minimum, i, o in tiers) + ' / 1M token vào/ra.') if tiers else ''
        return (f'<small>Đơn giá tham khảo · kiểm tra {h(model["pricing_checked_at"])} · '
                f'<a href="{h(source)}" target="_blank" rel="noopener noreferrer">Nguồn đơn giá</a>. '
                f'Có thể sửa theo gói API thực tế của bạn.{h(tier_note)}</small>')
    if not model['pricing_confirmed'] and not (model['input_cost_per_million'] or model['output_cost_per_million']):
        from urllib.parse import urlsplit
        if urlsplit(model['base_url']).hostname in ('ollama','localhost','127.0.0.1','host.docker.internal'):
            return '<small>Model nội bộ · không cần khai báo phí API.</small>'
        return '<small class="error">Chưa có đơn giá: kế hoạch phim sẽ chờ cấu hình giá hoặc xác nhận gói miễn phí.</small>'
    return '<small>Đơn giá do bạn cấu hình. Lưu thay đổi sẽ kiểm tra lại các việc đang chờ giá/ngân sách.</small>'


def model_presets():
    cards = []
    for provider, name, base_url, model_id, modality, secret_env, note in PRESETS:
        price = reference_pricing(base_url, model_id, modality)
        cost_note = (f'Vào ${price["input_cost"]:g} · Ra ${price["output_cost"]:g} / 1M token'
                     if price else 'Local · không có phí API' if provider == 'Ollama' else 'Nhập đơn giá theo gói API của bạn')
        cards.append(f'''<button type="button" class="model-preset" data-name="{h(name)}"
data-base-url="{h(base_url)}" data-model-name="{h(model_id)}" data-modality="{h(modality)}"
data-secret-env="{h(secret_env)}" data-input-cost="{price['input_cost'] if price else 0}"
data-output-cost="{price['output_cost'] if price else 0}" data-reference-price="{int(price is not None)}">
<strong>{h(provider)}</strong><span>{h(name)}</span><b>{cost_note}</b><small>{h(note)}</small></button>''')
    return ''.join(cards)


def settings_page(user, companies, company, departments, agents, models, film_connection, recruitments, csrf, resources=None, catalog=None, social_model=None, npc_model='qwen3:1.7b'):
    company_id = h(company["id"])
    role_options = [(role["id"], f'{department["name"]} · {role["title"]}')
                    for department, roles in departments if not department["system_key"]
                    for role in roles if not role["system_key"]]
    from ai_neo.views.model_catalog import company_catalog
    preset_cards = company_catalog(company_id,catalog,models,csrf) if catalog is not None else model_presets()
    def key_label(model):
        info = connection_info(model)
        label = {'saved': 'Đã lưu trong hệ thống · chưa xác minh với nhà cung cấp', 'environment': 'Biến môi trường ' + str(model['secret_env']) + ' · cần có trong worker',
                'missing': '⚠ Thiếu API key · chọn model khác hoặc bổ sung key', 'not_required': 'Không khai báo key'}[info['credential']]
        return label + (' · ⚠ Model ID không khớp endpoint' if info['model_mismatch'] else '')
    model_rows = "".join(f"""<div class="settings-row" id="model-{h(model['id'])}"><div><strong>{h(model['name'])}</strong>
<small>{h(connection_info(model)['provider'])} · {h(model['modality'])} · {h(model['model_name'])} · {h(model['base_url'])}</small>
<small>API key: {h(key_label(model))} · {'Đang bật' if dict(model).get('enabled',1) else 'Đang tắt'} · Giá vào/ra mỗi triệu token: ${model['input_cost_per_million']:.3f} / ${model['output_cost_per_million']:.3f}</small>
{model_pricing_note(model)}
{model_config_forms(company['id'], model, csrf, user['role']=='admin')}
<details id="model-price-{h(model['id'])}"><summary>Cập nhật đơn giá / model miễn phí</summary><form method="post" action="/companies/{company_id}/models/{h(model['id'])}/pricing" class="stack">{csrf_input(csrf)}<label>USD / triệu token đầu vào<input type="number" name="input_cost" min="0" step="0.000001" value="{model['input_cost_per_million']}"></label><label>USD / triệu token đầu ra<input type="number" name="output_cost" min="0" step="0.000001" value="{model['output_cost_per_million']}"></label><label><input type="checkbox" name="confirmed" value="1"{' checked' if model['pricing_confirmed'] else ''}> Đơn giá đã xác định; chỉ xác nhận 0/0 khi gói API thật sự miễn phí</label><button>Lưu đơn giá</button></form></details></div></div>""" for model in models)
    dept_rows = "".join(f"""<form class="settings-row" method="post" action="/companies/{company_id}/departments/{h(department['id'])}/model">
{csrf_input(csrf)}<div><strong>{h(department['name'])}</strong><small>{'Model văn bản cho phòng hệ thống ISO/IT' if department['system_key'] in ('iso','it') else 'Model chung của mọi nhân viên trong phòng ban'}</small></div>
<select name="model_id" aria-label="Model cho {h(department['name'])}">{model_options(models, department['model_id'], 'Chưa gán', 'text' if department['system_key'] in ('iso','it') else None)}</select><button class="small-button">Lưu</button></form>"""
        for department, _ in departments if department['system_key'] != 'deputy')
    agent_rows = []
    for agent in agents:
        if agent["status"] != "active":
            continue
        if agent["system_key"]:
            agent_rows.append(f'<div class="person-summary"><strong>{h(agent["name"])}</strong><small>Nhân sự hệ thống · skill chung do admin quản lý</small></div>')
            continue
        role_choices = "".join(
            f'<option value="{h(role_id)}"{" selected" if role_id == agent["role_id"] else ""}>{h(label)}</option>'
            for role_id, label in role_options
        )
        agent_rows.append(f"""<details class="person-settings"><summary><strong>{h(agent['name'])}</strong><span>{h(agent['role_title'])}</span></summary>
<form class="agent-settings stack" method="post" action="/companies/{company_id}/agents/{h(agent['id'])}/update">
{csrf_input(csrf)}
<label>Vai trò<select name="role_id">{role_choices}</select></label>
<details><summary>Hướng dẫn bổ sung</summary><label>Hướng dẫn chưa hợp nhất (tùy chọn)<textarea name="prompt" maxlength="16000" rows="3">{h(agent['prompt'])}</textarea><small>Nội dung sẽ được hợp nhất vào skill theo vai trò và lưu bản gốc. Để trống khi skill đã đủ.</small></label></details>
<button class="small-button">Lưu</button></form>""")
        agent_rows.append(f"""<form method="post" action="/companies/{company_id}/agents/{h(agent['id'])}/fire">
{csrf_input(csrf)}<button class="secondary-button small-button">Sa thải {h(agent['name'])}</button></form></details>""")
    role_select = "".join(f'<option value="{h(role_id)}">{h(label)}</option>' for role_id, label in role_options)
    fired = "".join(f'<li>{h(a["name"])} · {h(a["role_title"])}</li>' for a in agents if a["status"] == "fired")
    requests = []
    for request in recruitments:
        if request["status"] == "hired":
            requests.append(f'<div class="settings-row"><strong>{h(request["name"])} · Đã tuyển</strong></div>')
            continue
        requests.append(f"""<article class="panel"><h3>{h(request['name'])} · {h(request['role_title'])}</h3>
<p class="muted">Vấn đề: {h(request['problem'])}<br>Mục tiêu: {h(request['goal'])}</p>
<form method="post" action="/companies/{company_id}/recruitment/{h(request['id'])}/update" class="stack">
{csrf_input(csrf)}<label>Prompt đề xuất<textarea name="prompt" maxlength="4000" rows="7" required>{h(request['proposed_prompt'])}</textarea></label>
<button class="secondary-button">Lưu prompt</button></form>
<form method="post" action="/companies/{company_id}/recruitment/{h(request['id'])}/hire">{csrf_input(csrf)}<button>Tuyển nhân sự này</button></form></article>""")
    film_section = f"""<p class="muted">Đã kết nối. Dự án đang dùng: <strong>{h(film_connection['project_id'] or 'Chưa chọn')}</strong>.</p>
<div class="film-project-picker" data-projects-url="/companies/{company_id}/film/projects.json" data-current-project="{h(film_connection['project_id'])}">
<form method="post" action="/companies/{company_id}/film/project" class="stack">
{csrf_input(csrf)}<label>Dự án Film Studio<select name="project_id" required><option value="">Đang tải dự án…</option></select></label>
<button>Chọn dự án</button></form><p class="muted" role="status"></p></div>""" if film_connection else '<p class="muted">Kết nối để xem dự án và gửi bản nháp qua MCP.</p>'
    snapshot = f'''<div class="film-snapshot" data-url="/companies/{company_id}/film/snapshot.json">
<button type="button" class="secondary-button">Xem tiến độ &amp; asset đã duyệt</button>
<pre hidden aria-live="polite"></pre></div>''' if film_connection and film_connection["project_id"] else ""
    legacy_panel = f'''<section class="panel settings-section" id="film-studio"><h2>Film Studio MCP</h2>
<p class="muted">Kết nối với ai-film.tiemnet.fun bằng tài khoản Film Studio. Bản nháp chỉ gửi khi bạn chọn gửi trong lịch sử công việc.</p>
<p class="muted">Bảng sản xuất cho phép tạo và sửa dự án, gửi và nhập kịch bản, tạo ảnh/take, xem trước và duyệt ảnh/take, chuyển PNG cục bộ qua MCP và lưu SRT của take vào Liêm Studio. Tài khoản Film Studio cần quyền tương ứng; kết nối lại để cấp quyền duyệt mới.</p>
<p><a href="/companies/{company_id}/film/connection">Kiểm tra kết nối &amp; công cụ →</a></p>
{film_section}{snapshot}
{f'<p><a class="secondary-button" href="/companies/{company_id}/film">Mở bảng sản xuất Film Studio</a></p>' if film_connection else ''}
<p class="muted">Kết nối lại sẽ đăng ký callback hiện tại và xin quyền đọc, gửi nháp, cùng quyền duyệt nếu gateway hỗ trợ. Bạn xác nhận tại Film Studio; nhân viên không tự duyệt thay bạn.</p>
<form method="post" action="/companies/{company_id}/film/connect">{csrf_input(csrf)}<button class="secondary-button">{ 'Kết nối lại Film Studio' if film_connection else 'Kết nối Film Studio' }</button></form></section>''' if legacy_film_enabled() else ''
    return layout("Cấu hình model", f"""
<a class="breadcrumb" href="/companies/{company_id}">← {h(company['name'])}</a>
<header><span class="eyebrow">CẤU HÌNH</span><h1>Model &amp; nhân sự</h1>
<p class="muted">Mỗi phòng ban dùng một model AI chung và skill chuyên môn; nhân viên có vai trò, tính cách riêng.</p>
<a class="secondary-button" href="/companies/{company_id}/skills">📚 Skill phòng ban &amp; phó giám đốc cải tiến</a></header>
<nav class="settings-row" aria-label="Chuyển nhanh cấu hình"><a href="#social-model">Hội thoại 3D</a> · <a href="#models">Model</a> · <a href="#departments">Phòng ban</a> · <a href="#agents">Nhân sự</a> · <a href="/companies/{company_id}/film-models">Model phim video</a></nav>
{resource_summary(resources)}
<section class="panel settings-section" id="social-model"><h2>Model trò chuyện trong văn phòng 3D</h2>
<p>Chat đời sống của công ty phim: <strong>{h((social_model or {}).get('provider', 'Chưa xác định'))} · {h((social_model or {}).get('name', 'Chưa xác định'))}</strong>. Công ty custom cần gán model văn bản cho phòng trước khi agent nhận chat công việc; nếu thiếu, agent sẽ báo rõ.</p>
<p>Hoạt động, đối thoại và hàng quán trong văn phòng dùng model Ollama cấu hình: <strong>{h(npc_model)}</strong>. Model phòng ban xử lý công việc chuyên môn.</p>
<details><summary>Cách cấu hình</summary><p>Chỉ quản trị viên máy chủ chỉnh <code>NEO_NPC_MODEL</code> và <code>NEO_SOCIAL_BASE_URL</code> trong cấu hình triển khai rồi khởi động lại web và worker. NPC và chat đời sống công ty phim dùng model nội bộ; công ty custom cần model văn bản đã gán cho các phòng. Trên Jenkins, biến môi trường nằm trong Secret file <code>ai-neo-prod-env</code>.</p></details>
<p class="muted">Các giá trị hiển thị theo cấu hình web. Nếu worker được cấu hình riêng, kiểm tra cấu hình worker.</p></section>
{openrouter_plan_panel(company, departments, models, csrf)}
<section class="panel settings-section" id="models"><h2>Kết nối API / model</h2>
<p class="muted">Mỗi dòng là một cấu hình gọi API: nhà cung cấp, model ID, loại đầu ra và khóa. OpenRouter là cổng API; <code>openrouter/free</code> là tuyến chọn một model văn bản miễn phí theo từng yêu cầu, nên giao diện lưu nó như một cấu hình model. Muốn cố định model, thêm dòng khác với model ID cụ thể qua cùng URL/key OpenRouter. Model Ollama chạy trong Docker không cần key; hạn mức và giá của nhà cung cấp có thể thay đổi.</p>
<details><summary>Danh mục model có sẵn</summary><div class="model-presets" aria-label="Danh mục model có sẵn">{preset_cards}</div></details>
<p class="muted">Giá văn bản Standard / triệu token, kiểm tra {CHECKED_AT}: <a href="{GOOGLE_SOURCE}" target="_blank" rel="noopener noreferrer">Google</a> · <a href="{QWEN_SOURCE}" target="_blank" rel="noopener noreferrer">Qwen trên OpenRouter</a>.
Đầu ra gồm token suy luận; chưa gồm caching, Batch, công cụ và media. Gói miễn phí cần xác nhận theo tài khoản.
<a href="https://aistudio.google.com/docs/deprecations" target="_blank" rel="noopener noreferrer">Lịch hỗ trợ model</a>.</p>
<p class="muted">Qwen3 30B A3B Instruct là model văn bản có phí, cố định model ID qua OpenRouter.
Giá hiện từ $0.09 vào / $0.30 ra; ứng dụng dự trù $0.10 / $0.30 theo các provider đã kiểm tra.
Đây là giá ước tính, không khóa giá nhà cung cấp; có thể chỉnh theo gói thực tế.</p>
<p class="muted">Với AI chạy ngoài Compose trên máy chủ, dùng <code>host.docker.internal</code> thay cho <code>localhost</code>.</p>
{model_rows or '<p class="muted">Chưa có model.</p>'}
<p class="muted">Chọn model trong catalog do admin cấp, dán API key của công ty rồi kích hoạt. Key được lưu trong SQLite tại máy chủ và không hiển thị lại. Giữ quyền truy cập thư mục <code>var/</code> và bản sao lưu.</p></section>
<section class="panel settings-section" id="departments"><h2>Một model AI cho mỗi phòng ban</h2><p class="muted">Phòng ISO cần model văn bản để xử lý yêu cầu. Chọn một model đã kết nối bên dưới; nếu danh sách trống, <a href="#models">thêm hoặc kích hoạt kết nối model</a> trước. Model của Liêm Phó Giám Đốc được chọn tại <a href="/companies/{company_id}/skills">Skill phòng ban</a>.</p>{department_model_recommendations(departments)}{dept_rows or '<p class="muted">Chưa có phòng ban.</p>'}</section>
<section class="panel settings-section" id="agents"><h2>Vai trò &amp; skill từng nhân vật</h2><details><summary>Xem và chỉnh sửa nhân sự</summary>{''.join(agent_rows) or '<p class="muted">Chưa có nhân sự.</p>'}</details></section>
<section class="panel settings-section" id="recruitment"><h2>Tuyển dụng Liêm\'s</h2>
<p class="muted">Điền vấn đề và mục tiêu để tạo prompt đề xuất. Chỉnh sửa và duyệt prompt trước khi tuyển; thao tác này không gọi model.</p>
<form method="post" action="/companies/{company_id}/recruitment" class="stack">{csrf_input(csrf)}
<label>Tên nhân sự mới<input name="name" maxlength="80" required></label>
<label>Vai trò<select name="role_id">{role_select}</select></label>
<label>Diện mạo<select name="appearance">{''.join(f'<option value="{i}">Liêm\'s phong cách {i + 1}</option>' for i in range(8))}</select></label>
<label>Vấn đề nhân sự cũ gặp phải<textarea name="problem" maxlength="1200" rows="3" required></textarea></label>
<label>Mục tiêu cần đạt<textarea name="goal" maxlength="1200" rows="3" required></textarea></label>
<button>Tạo đề xuất tuyển dụng</button></form>{''.join(requests)}
<details><summary>Nhân sự đã nghỉ</summary><ul>{fired or '<li>Chưa có.</li>'}</ul></details></section>
{legacy_panel}
<section class="panel settings-section" id="delete-company"><h2>Xóa công ty</h2>
<p>Xóa phòng ban, nhân sự, workflow, việc nền và file của công ty. Workflow n8n do Studio cấp sẽ được thu hồi trước; chỉ admin xem được nhật ký vận hành đã lưu.</p>
<form method="post" action="/companies/{company_id}/delete" class="stack">
{csrf_input(csrf)}<label>Nhập đúng tên công ty để xác nhận: <strong>{h(company['name'])}</strong>
<input name="confirmation" maxlength="100" autocomplete="off" required></label>
<button class="secondary-button">Xóa công ty và dữ liệu</button></form></section>
""", workspace_nav(user, companies, csrf, selected=company["id"]), '<script type="module" src="/static/settings.js"></script>')
