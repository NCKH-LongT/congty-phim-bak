"""Show exact per-department models before activation."""
from html import escape as h
from ai_neo.store.openrouter_plan import DEPARTMENT_MODELS, DIRECTOR_MODEL
from ai_neo.views.layout import csrf_input


def openrouter_plan_panel(company,departments,models,csrf):
    if not company['studio_profile'] or not set(DEPARTMENT_MODELS).issubset(d['name'] for d,_ in departments): return ''
    by_id={m['id']:m for m in models}
    rows=''
    for d,_ in departments:
        current=by_id.get(d['model_id'])
        next_model=DEPARTMENT_MODELS.get(d['name'],'Model tạo ảnh hợp lệ hiện có · cấu hình tại Model phim video')
        rows+=f'<tr><td>{h(d["name"])}</td><td>{h(current["model_name"]) if current else "Chưa gán"}</td><td>{h(next_model)}</td></tr>'
    base='/companies/'+h(company['id'])
    return f'''<section class="panel settings-section" id="openrouter-plan"><h2>Phân bổ OpenRouter cho 6 phòng ban</h2>
<table><thead><tr><th>Phòng</th><th>Hiện tại</th><th>Sau khi áp dụng</th></tr></thead><tbody>{rows}</tbody></table>
<p>OpenRouter là cổng API. Mỗi phòng dùng model ID cụ thể ở bảng trên. Model văn bản đọc ảnh không thay model tạo ảnh.</p>
<form method="post" action="{base}/models/openrouter-plan" class="stack">{csrf_input(csrf)}
<label>API key OpenRouter riêng của công ty<input name="api_key" type="password" maxlength="512" autocomplete="new-password" placeholder="Để trống để dùng key OpenRouter đã lưu trong công ty"></label>
<label>Phó giám đốc cải tiến skill<select name="director"><option value="{DIRECTOR_MODEL}">Gemini 3.8 Flash qua OpenRouter</option>
<option value="anthropic/claude-haiku-5.5">Claude Haiku 5.5</option><option value="keep">Giữ cấu hình hiện tại</option></select></label>
<p>Chưa có key: thêm sẵn các kết nối ở trạng thái tắt. Có key: kích hoạt model được phân công; model dự phòng mới vẫn tắt.
Chỉ dùng key thuộc công ty này, không lấy key admin hoặc công ty khác. Giá từ catalog admin; giá kết nối đã sửa được giữ.</p>
<button>Thêm model &amp; áp dụng cho công ty</button></form>
<p><a href="{base}/skills">Xem skill, hạn mức và quyền của phó giám đốc →</a></p></section>'''
