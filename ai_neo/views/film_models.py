"""Model phim video, nhạc nền và đường dựng bằng code."""

from html import escape as h

from ai_neo.direct_film.model_profiles import PRESETS, ASSIGNABLE
from ai_neo.views.layout import layout, workspace_nav, csrf_input


def film_models_page(user, companies, company, profiles, csrf):
    cid = h(company["id"])
    base = f"/companies/{cid}/film-models"
    token = csrf_input(csrf)
    if user['role'] != 'admin':
        summary = ''.join(f'<li>{h(p["name"])} · {h(p["model_name"])} · '
                          f'{"Đang bật" if p["enabled"] else "Đang tắt"}</li>' for p in profiles)
        return layout("Model phim video", f'''<a class="breadcrumb" href="/companies/{cid}/studio">← Kế hoạch phim</a>
<h1>Model phim video</h1><p>Quản trị viên cấu hình model tạo clip và nhạc cho công ty.</p>
<ul>{summary or '<li>Chưa có model phim.</li>'}</ul>''', workspace_nav(user,companies,csrf,company["id"]))
    cards = []
    for provider, preset in PRESETS.items():
        model = preset["model"]
        endpoint = preset["base_url"]
        cost = "" if preset["price"] is None else str(preset["price"])
        note = (f'Giá tham khảo: ${cost} / {"giây" if preset["unit"] == "second" else "lượt"}. '
                if cost else "Cần nhập giá theo tài khoản và cấu hình đang dùng. ")
        if provider == "code":
            note = "Không có phí API; máy chủ vẫn tốn CPU và lưu trữ. Video dựng từ asset, không phải clip model tạo. "
        if provider == "byteplus":
            note += "Ví dụ Seedance 2.5 720p, 16:9, không có video đầu vào: khoảng $0.231/giây; giá thật phụ thuộc model, độ phân giải và token. "
        if provider == "vertex_veo":
            note += "Vertex AI dùng service account qua GOOGLE_APPLICATION_CREDENTIALS, không dùng API key. "
        if provider == "custom_video":
            note += "Endpoint cần hỗ trợ POST /videos/generations và GET /videos/generations/{id}; trả id, status và video_base64 hoặc video_url. "
        source = f'<a href="{h(preset["source"])}" target="_blank" rel="noopener noreferrer">Nguồn API/giá</a>' if preset["source"] else ''
        cards.append(f'''<details class="panel"><summary>{h(preset["label"])}</summary>
<p class="muted">{h(note)}{source}</p>
<form method="post" action="{base}/profiles" class="stack">{token}
<input type="hidden" name="provider" value="{h(provider)}">
<label>Tên cấu hình<input name="name" maxlength="80" required value="{h(preset['label'])}"></label>
<label>Model ID<input name="model_name" maxlength="120" required value="{h(model)}"></label>
<label>Endpoint API<input name="base_url" maxlength="500" required value="{h(endpoint)}"{' readonly' if provider == 'code' else ''}></label>
<label>API key (có thể để trống và thêm sau)<input type="password" name="api_key" maxlength="512" autocomplete="new-password"{' disabled' if provider in ('vertex_veo','code') else ''}></label>
<label>Giá dự trù USD / {"giây" if preset['unit'] == 'second' else 'lượt'}<input type="number" name="price_usd" min="0" max="1000" step="any" required value="{h(cost)}"></label>
<label><input type="checkbox" name="confirmed" value="1"> Tôi đã kiểm tra giá/khả năng theo tài khoản thực tế</label>
<label><input type="checkbox" name="enabled" value="1"> Bật model sau khi lưu</label>
<button>Thêm cấu hình</button></form></details>''')
    rows = []
    for profile in profiles:
        info = PRESETS[profile["provider"]]
        rows.append(f'''<section class="panel" id="model-{h(profile['id'])}"><h3>{h(profile['name'])}</h3>
<p>{h(info['label'])} · <code>{h(profile['model_name'])}</code> · {'Đang bật' if profile['enabled'] else 'Đang tắt'} · {'Đã lưu key' if profile['key_configured'] else 'Chưa có key' if profile['provider'] not in ('vertex_veo','code') else 'Không dùng API key'}</p>
<form method="post" action="{base}/profiles/{h(profile['id'])}" class="stack">{token}
<label>API key mới (để trống nếu giữ key hiện tại)<input type="password" name="api_key" maxlength="512" autocomplete="new-password"{' disabled' if profile['provider'] in ('vertex_veo','code') else ''}></label>
<label><input type="checkbox" name="clear_key" value="1"> Xóa key hiện tại</label>
<label>Giá USD / {"giây" if profile['price_unit'] == 'second' else 'lượt'}<input type="number" name="price_usd" min="0" max="1000" step="any" required value="{profile['price_usd']}"></label>
<label><input type="checkbox" name="confirmed" value="1"{' checked' if profile['price_confirmed'] else ''}> Giá đã kiểm tra</label>
<label><input type="checkbox" name="enabled" value="1"{' checked' if profile['enabled'] else ''}> Bật</label>
<button>Lưu cấu hình</button></form></section>''')
    assignments = []
    labels = {"takes": "Hải · tạo clip", "music": "Nam · tạo nhạc", "master": "Quân · dựng master"}
    for key, modality in ASSIGNABLE.items():
        options = ['<option value="">Chọn model đã bật</option>']
        for profile in profiles:
            if profile["modality"] == modality and profile["enabled"] and (key != 'master' or profile['provider'] == 'code'):
                selected = ' selected' if profile["step_key"] == key else ''
                options.append(f'<option value="{h(profile["id"])}"{selected}>{h(profile["name"])} · {h(profile["model_name"])}</option>')
        assignments.append(f'''<form method="post" action="{base}/assign" class="settings-row">{token}
<input type="hidden" name="step_key" value="{h(key)}"><label>{h(labels[key])}<select name="profile_id" required>{''.join(options)}</select></label><button>Lưu</button></form>''')
    return layout("Model phim video", f'''<a class="breadcrumb" href="/companies/{cid}/studio">← Kế hoạch phim</a>
<header><h1>Model phim video</h1><p>Chọn model tạo clip, nhạc nền và đường dựng bằng code cho công ty. Ảnh nhân vật/bối cảnh dùng <a href="/companies/{cid}/settings#models">model ảnh của phòng ban</a>.</p></header>
<section class="panel"><h2>Gán model cho bước</h2>{''.join(assignments)}</section>
<section><h2>Cấu hình đã lưu</h2>{''.join(rows) or '<p>Chưa có model phim.</p>'}</section>
<section><h2>Thêm model</h2>{''.join(cards)}</section>
<p class="muted">Giá hiển thị là dự trù để giữ ngân sách, không phải hóa đơn của nhà cung cấp. Chỉ bật sau khi đã có quyền API và xác nhận giá. Trước khi nhập key, đặt DIRECT_FILM_KEY_ENCRYPTION_KEY trong secret của server. Key được mã hóa tại máy chủ, không hiển thị lại.</p>''',
        workspace_nav(user,companies,csrf,company["id"]))
