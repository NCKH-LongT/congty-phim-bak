"""An OAuth failure needs consent, not more model attempts."""

from html import escape as h


def needs_film_reconnect(connection, error=''):
    return bool(connection and dict(connection).get('auth_error')) or any(code in error.lower() for code in ('invalid_grant', 'invalid_client'))


def film_reconnect(company, csrf):
    return f'''<aside class="panel" role="alert"><h3>🔑 Cần kết nối lại Film Studio</h3>
<p>Phiên cấp quyền Film Studio không còn dùng được. Số lượt thử và chế độ duyệt của công việc vẫn giữ nguyên.</p>
<form method="post" action="/companies/{h(company)}/film/connect"><input type="hidden" name="csrf" value="{h(csrf)}">
<button>Kết nối lại Film Studio</button></form>
<p class="muted">Sau khi cấp quyền, tác vụ đang chờ kết nối sẽ tiếp tục. Lượt chưa rõ đã tạo ảnh/tính phí vẫn cần đối soát trước khi gửi lại.</p></aside>'''
