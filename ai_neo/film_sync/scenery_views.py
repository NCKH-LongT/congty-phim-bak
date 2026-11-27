"""Image receipt diagnostics and explicit retry in both office popup and job page."""

from html import escape as h
from ai_neo.views.layout import csrf_input
from .scenery_recovery import blocked_content


def scenery_panel(company,job,work,csrf):
    if not work or not work['progress'].get('entries'):
        return ''
    parts=[]
    for entry in work['progress']['entries']:
        if entry['state'] not in ('generating','response_error'):
            continue
        details=entry.get('diagnostic') or {}
        description=(f'Mã phản hồi: {details.get("response_id") or "chưa được cung cấp"}. '
            f'Lý do dừng: {", ".join(filter(None,[details.get("block_reason","")]+details.get("finish_reasons",[]))) or "chưa có"}. '
            f'MIME: {", ".join(details.get("mime_types",[])) or "không có"}.') if details else 'Lượt cũ chưa lưu phản hồi Gemini. Chưa thể xác định nguyên nhân cụ thể hoặc phí thực tế.'
        form=''
        if work['status'] in ('uncertain','waiting_review','error') and job['status']=='waiting_tool' and not blocked_content(entry):
            extra=work['progress']['image_unit_cost']; total=(work['reserved_usd'] or 0)+extra
            form=f'''<form method="post" action="/companies/{h(company)}/workflow/jobs/{h(job['id'])}/scenery/retry" class="stack">
{csrf_input(csrf)}<input type="hidden" name="revision" value="{work['revision']}"><input type="hidden" name="code" value="{h(entry['code'])}">
<input type="hidden" name="digest" value="{work['digest']}">
<label><input type="checkbox" name="accept_cost" value="1" required> Tôi chấp nhận giữ dự phòng lượt cũ và thêm ${extra:g} cho lượt mới (tổng bộ ảnh ${total:g}). Chi phí này là ước tính, chưa phải hóa đơn.</label>
<button>Tạo lại {h(entry['code'])} và tiếp tục bộ ảnh</button></form>'''
        if entry.get('response_file'):
            description+=' Phản hồi đã được lưu; Chạy lại công việc đọc lại dữ liệu của ảnh này; nếu hợp lệ, bộ ảnh tiếp tục các mục chưa tạo theo ngân sách.'
        if blocked_content(entry):
            description+=' Cần sửa prompt/đầu vào và duyệt phiên bản mới; không tự gửi lại nội dung bị chặn.'
        parts.append(f'<article><h3>{h(entry["code"])} · Lần {len(entry.get("history",[]))+1}</h3><p>{h(description)}</p>{form}</article>')
    if not parts:
        return ''
    return '<section class="panel job-detail" id="scenery-recovery"><h2>Phản hồi tạo ảnh bối cảnh / đạo cụ</h2><p>Quản lý giữ tiến độ từng ảnh. Ảnh đã lưu được tái sử dụng; ảnh đang chờ chưa bị gọi lại.</p>'+''.join(parts)+'</section>'
