"""Human selection of the remote destination; reading choices cannot start media."""

from html import escape as h
from urllib.parse import quote
from ai_neo.film_mcp import origin
from ai_neo.views.layout import layout, csrf_input
from .targets import TARGET_NODES


TARGET_HELP = {
    'characters': ('Nhân vật cần tạo ảnh',
        'Thiết lập danh mục prompt ảnh với các nhân vật mã C01, C02… và duyệt danh mục trên Film Studio.'),
    'takes': ('Shot cần tạo video',
        'Nhập hoặc tạo kịch bản gồm tập, cảnh và shot trên Film Studio; kiểm tra prompt và ảnh tham chiếu của shot.'),
    'master': ('Timeline cần xuất phim',
        'Tạo timeline từ các take đã chọn, kiểm tra bản dựng và duyệt timeline trên Film Studio.'),
}


def target_page(job, selected, choices, csrf, error='', *, missing='', sidebar=''):
    cid, jid = h(job['company_id']), h(job['id'])
    node = job['node_key']
    key = {'characters': 'catalogCode', 'takes': 'shotId', 'master': 'timelineVersionId'}[node]
    options = '<option value="">Chọn từ dự án Film Studio…</option>' + ''.join(
        f'<option value="{h(value)}"{" selected" if value == selected.get(key) else ""}>{h(label)}</option>'
        for value, label in choices)
    extra = ''
    if node == 'takes':
        req = selected.get('request', {})
        opts = req.get('options', {})
        def select(name, label, values, current):
            return f'<label>{label}<select name="{name}">' + ''.join(
                f'<option{" selected" if value == current else ""}>{value}</option>' for value in values) + '</select></label>'
        extra = f'''<p>Provider: Seedance qua Film Studio. Worker gọi MCP chuẩn bị prompt và ảnh đã duyệt của shot trước khi tạo take.</p>
<label>Model video<input name="model" maxlength="100" value="{h(req.get('model') or 'dreamina-seedance-2-0-mini-260615')}"></label>
<label>Thời lượng (giây)<input name="duration" type="number" min="4" max="30" value="{opts.get('durationSec', 5)}" required></label>
{select('resolution', 'Độ phân giải', ('480p', '720p', '1080p', '4k'), opts.get('resolution', '720p'))}
{select('ratio', 'Tỷ lệ cho model khác (Mini dùng tỷ lệ dự án)', ('16:9', '9:16', '1:1', '4:3', '3:4', '21:9'), opts.get('aspectRatio', '16:9'))}
<label><input type="checkbox" name="audio" value="1"{' checked' if opts.get('generateAudio') else ''}> Tạo âm thanh</label>
<label><input type="checkbox" name="confirm_paid" value="1" required> Tôi xác nhận tạo một take Seedance có phí cho shot này khi đủ ảnh và kịch bản đã duyệt</label>
<p>Seedance Mini dùng tỷ lệ khung hình của dự án, 4–15 giây và 480p/720p. Model khác dùng công cụ video kế hoạch hiện có. Film Studio kiểm lại ảnh và thông số trước khi gửi provider.</p>'''
    label, instruction = TARGET_HELP[node]
    if job['film_project_id']:
        url = h(origin() + '/projects/' + quote(job['film_project_id'], safe=''))
        project = f'''<p>✓ Đã liên kết: <strong>{h(job.get('film_project_name') or job['plan_title'])}</strong></p>
<p><small>Mã dự án: {h(job['film_project_id'])}</small></p>
<p><a class="secondary-button" href="{url}" target="_blank" rel="noopener noreferrer">Mở dự án Film Studio ↗</a></p>'''
    else:
        project = f'''<p>Chưa liên kết dự án Film Studio cho kế hoạch này.</p>
<form method="post" action="/companies/{cid}/studio/film-project">{csrf_input(csrf)}
<input type="hidden" name="plan_id" value="{h(job['plan_id'])}"><button>Tạo / liên kết lại dự án</button></form>
<p>Quản lý sẽ xử lý yêu cầu và báo vào Mailbox. Sau đó bấm “Đọc lại từ Film Studio”.</p>'''
    notices = f'''<div role="alert"><h3>Chưa đọc được danh sách từ Film Studio</h3><p>{h(error)}</p>
<a href="/companies/{cid}/settings">Kiểm tra kết nối Film Studio →</a></div>''' if error else ''
    if not choices and not error and job['film_project_id']:
        notices += f'''<div role="status"><h3>Cần bổ sung đầu vào</h3><p>{h(missing or 'Chưa có lựa chọn phù hợp trong dự án.')}</p>
<ol><li>Bấm “Mở dự án Film Studio” ở trên.</li><li>{h(instruction)}</li>
<li>Quay lại đây, bấm “Đọc lại từ Film Studio”, rồi chọn {h(label.lower())}.</li></ol></div>'''
        if node == 'characters':
            notices += '<p>Phiếu nội dung đã đồng bộ sang dự án chưa thay thế danh mục nhân vật đã duyệt.</p>'
    form = f'''<p>Đã tìm thấy {len(choices)} lựa chọn trong dự án. Mỗi lượt công việc xử lý một đích, lưu riêng theo phiên bản.</p>
<form method="post" action="/companies/{cid}/studio/film-target" class="stack">{csrf_input(csrf)}
<input type="hidden" name="job_id" value="{jid}"><input type="hidden" name="revision" value="{job['input_revision']}">
<label>{h(label)}<select name="target_id" required>{options}</select></label>{extra}
<p>Lưu lựa chọn cho phép worker tiếp tục khi đủ đầu vào, điều kiện duyệt và ngân sách đã cấu hình. Không thay đổi hạn mức USD của bạn.</p>
<button>Lưu đích và tiếp tục khi đủ điều kiện</button></form>''' if choices else ''
    return layout('Chọn đích Film Studio', f'''<section class="panel">
<a href="/companies/{cid}/studio#plan-{h(job['plan_id'])}">← Kế hoạch</a>
<h1>{h(TARGET_NODES[node])}</h1><h2>{h(job['plan_title'])} · v{job['input_revision']}</h2>
<h3>1. Dự án Film Studio</h3>{project}
<h3>2. {h(label)}</h3>{notices}{form}
<p><a href="/companies/{cid}/studio?target_job={jid}">↻ Đọc lại từ Film Studio</a></p></section>''', sidebar)
