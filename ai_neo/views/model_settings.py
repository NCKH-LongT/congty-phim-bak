"""Per-connection credential rotation and manager output allowance."""

from html import escape as h
from ai_neo.views.layout import csrf_input


def model_config_forms(company_id, model, csrf, allow_environment=False):
    base = f'/companies/{h(company_id)}/models/{h(model["id"])}'
    activation=f'''<form method="post" action="{base}/activation">{csrf_input(csrf)}
<input type="hidden" name="enabled" value="{0 if dict(model).get('enabled',1) else 1}"><button class="secondary-button">{'Tắt model' if dict(model).get('enabled',1) else 'Kích hoạt model'}</button></form>'''
    environment_option='<option value="environment">Dùng biến môi trường máy chủ</option>' if allow_environment else ''
    environment_field=f'<label>Tên biến môi trường<input name="secret_env" maxlength="80" value="{h(model["secret_env"])}"></label>' if allow_environment else ''
    credentials = activation + f'''<details><summary>🔑 Cập nhật API key</summary>
<form method="post" action="{base}/credentials" class="stack">{csrf_input(csrf)}
<label>Cách cập nhật<select name="action"><option value="replace">Dán API key mới</option>
{environment_option}<option value="clear">Không dùng API key</option></select></label>
<label>API key mới<input name="api_key" type="password" maxlength="512" autocomplete="new-password" placeholder="Key cũ không được hiển thị"></label>
{environment_field}
<small>Thay đổi riêng kết nối này, áp dụng từ lượt gọi tiếp theo. Không cần tạo lại model hoặc khởi động lại Docker.
Biến môi trường cần có sẵn trong container; key mới thay thế cả cách lấy key cũ.</small>
<button>Lưu API key</button></form></details>'''
    if model['modality'] != 'text':
        price = model['image_unit_cost']
        from ai_neo.workers.images import is_google_image_endpoint, GEMINI_IMAGE_MODEL, GEMINI_IMAGE_RESERVE
        if is_google_image_endpoint(model['base_url']):
            credentials += f'''<details><summary>🎨 Cấu hình Gemini tạo ảnh cho Sơn</summary>
<form method="post" action="{base}/gemini-image" class="stack">{csrf_input(csrf)}
<p>Dùng <strong>{GEMINI_IMAGE_MODEL}</strong> để tạo PNG bối cảnh/đạo cụ 1K. Giữ API key và phòng ban đang gán.</p>
<label>Dự trù USD / ảnh<input name="image_price" type="number" min="0.000001" max="10000" step="any" value="{GEMINI_IMAGE_RESERVE}" required></label>
<small>Giá tham khảo ảnh 1K: $0.0336, chưa gồm đầu vào. Mức $0.05 là dự trù, không phải hóa đơn đã xác minh.
Sau khi lưu, bấm Làm lại / tiếp tục công cụ ở công việc của Sơn. Ảnh nhân vật dùng model ảnh được gán trong công ty.</small>
<button>Dùng Gemini tạo ảnh</button></form></details>'''
        return credentials + f'''<details><summary>💰 Đơn giá mỗi ảnh</summary>
<form method="post" action="{base}/image-price" class="stack">{csrf_input(csrf)}
<label>USD / ảnh<input name="image_price" type="number" min="0" max="10000" step="any" value="{price if price is not None else ''}" required></label>
<small>Giá theo cấu hình một ảnh trả về. Nhập 0 chỉ khi model miễn phí. Dùng để giữ ngân sách trước khi Sơn tạo bối cảnh/đạo cụ.</small>
<button>Lưu đơn giá ảnh</button></form></details>'''
    return credentials + f'''<details><summary>🎛 Hạn mức đầu ra · quản lý tự cấp</summary>
<form method="post" action="{base}/output-limits" class="stack">{csrf_input(csrf)}
<label>Token đầu ra mặc định<input name="output_tokens" type="number" min="1024" max="65536" step="1024" value="{model['output_token_limit']}" required></label>
<label>Trần quản lý được tự nâng<input name="auto_tokens" type="number" min="1024" max="65536" step="1024" value="{model['auto_output_token_limit']}" required></label>
<small>Trong kế hoạch phim, khi model báo hết token, quản lý nâng gấp đôi, tối đa 3 lần cho mỗi bước/phiên bản.
Ngân sách và hạn mức lượt thử vẫn áp dụng. Đặt hai giá trị bằng nhau để tắt tự nâng.
Đây là giới hạn của ứng dụng; chọn mức nhà cung cấp hỗ trợ, không làm tăng quota tài khoản API.</small>
<button>Lưu hạn mức token</button></form></details>'''
