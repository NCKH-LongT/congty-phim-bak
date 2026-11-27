"""Separate local compute from billable API token usage."""

from html import escape as h
from ai_neo.usage_periods import PERIODS


LABELS = {
    'local': ('🖥 Local / nội bộ', 'Token chạy tại máy chủ; không tính vào phí API. Điện và phần cứng tính riêng.'),
    'paid': ('💳 API tính phí', 'Lượt gọi dùng đơn giá có phí, kể cả lượt API chưa trả số token.'),
    'free': ('🎁 API miễn phí đã xác nhận', 'Dịch vụ bên ngoài có đơn giá 0/0 đã xác nhận khi gọi.'),
    'unknown': ('❔ Chưa xác định phí', 'Thiếu đơn giá hoặc thông tin lịch sử; chi phí thực tế có thể cao hơn tổng đang hiển thị.'),
}


def usage_table(rows, who=''):
    company_column = bool(rows and 'company_name' in rows[0] and who != 'company_name')
    body = ''.join('<tr>' + (f'<td>{h(row[who])}</td>' if who else '') +
        (f'<td>{h(row["company_name"])}</td>' if company_column else '') +
        f'<td>{h(row["model_label"])}</td><td>{h(row["provider_label"])}</td><td>{row["calls"]:,}</td>'
        f'<td>{row["input_tokens"]:,}</td><td>{row["output_tokens"]:,}</td><td>{row["tokens"]:,}</td>'
        f'<td>${row["cost"]:.6f}</td></tr>' for row in rows)
    if not body:
        return '<p class="muted">Chưa có lượt gọi thuộc nhóm này.</p>'
    return ('<div class="table-scroll"><table><thead><tr>' + ('<th>Phân bổ</th>' if who else '') +
            ('<th>Công ty</th>' if company_column else '') +
            '<th>Model</th><th>Nguồn</th><th>Lượt gọi</th><th>Token vào</th><th>Token ra</th><th>Tổng</th>'
            '<th>USD ước tính</th></tr></thead><tbody>' + body + '</tbody></table></div>')


def usage_section(kind, data):
    total = data['total']
    title, note = LABELS[kind]
    cost = f'${total["cost"]:.6f} ước tính' if kind == 'paid' else '$0 phí API' if kind in ('local', 'free') else 'Chưa đủ dữ liệu tính phí'
    details = ''.join(f'<details><summary>{label}</summary>{usage_table(data[key], who)}</details>'
                      for key, label, who in (('users', 'User × model', 'user_email'),
                         ('models', 'Chi tiết theo model', ''), ('companies', 'Công ty × model', 'company_name'),
                         ('departments', 'Phòng ban × model', 'department_name'), ('agents', 'Nhân viên × model', 'agent_name')) if key in data)
    extra = (f'<p class="muted">{total["unknown_calls"]:,} lượt thiếu usage; token đang hiển thị có thể chưa đủ.</p>'
             if total['unknown_calls'] else '')
    if kind == 'local' and total['cost']:
        extra += f'<p class="muted">Chi phí nội bộ do bạn cấu hình: ${total["cost"]:.6f} (tách khỏi API).</p>'
    return f'''<section class="panel usage-section usage-{kind}" id="usage-{kind}" aria-labelledby="usage-{kind}-title">
<h2 id="usage-{kind}-title">{title}</h2><p class="muted">{note}</p>
<div class="usage-metrics"><div><span>Token vào</span><strong>{total['input_tokens']:,}</strong></div>
<div><span>Token ra</span><strong>{total['output_tokens']:,}</strong></div>
<div><span>Tổng token</span><strong>{total['tokens']:,}</strong></div>
<div><span>Lượt gọi</span><strong>{total['calls']:,}</strong></div></div>
<p class="usage-cost">{cost}</p>{extra}{details}</section>'''


def usage_report(usage):
    billing = usage['billing']
    primary = ''.join(usage_section(kind, billing[kind]) for kind in ('local', 'paid'))
    others = ''.join(usage_section(kind, billing[kind]) for kind in ('free', 'unknown') if billing[kind]['total']['calls'])
    total = usage['total']
    legacy = ('<p class="muted">Dữ liệu cũ phân nhóm theo nguồn đã lưu: NPC/chat cũ không có model ID được xếp Local; '
              'lượt không đủ thông tin vào Chưa xác định phí. Sửa giá hiện tại không tính lại chi phí lịch sử.</p>'
              if total['legacy_calls'] else '')
    return (f'<p class="muted" id="usage-total">{h(usage.get("scope_label", "Toàn công ty"))}: {total["calls"]:,} lượt · {total["tokens"]:,} token. '
            'Các nhóm dưới đây không cộng trùng.</p>'
            f'<div class="usage-split">{primary}</div>' + others + legacy)


def usage_filters(action, usage):
    window = usage['filters']
    periods = ''.join(f'<option value="{key}"{" selected" if window["period"] == key else ""}>{label}</option>'
                      for key, label in PERIODS.items())
    accounts = ''
    if usage.get('accounts'):
        options = ''.join(f'<option value="{h(account["id"])}"{" selected" if account["id"] == usage["selected_user_id"] else ""}>'
                          f'{h(account["email"])}{" · Tạm khóa" if not account["is_active"] else ""}</option>'
                          for account in usage['accounts'])
        accounts = f'<label>User<select name="user_id"><option value="">Tất cả user</option>{options}</select></label>'
    return f'''<section class="panel usage-filter-panel" aria-labelledby="usage-filter-title">
<h2 id="usage-filter-title">Lọc thống kê token</h2>
<form method="get" action="{h(action)}" class="usage-filters">
{accounts}<label>Khoảng thời gian<select name="period">{periods}</select></label>
<label>Ngày tham chiếu<input type="date" name="date" value="{h(window['date'])}" required aria-describedby="usage-date-help"></label>
<button>Xem thống kê</button><a href="{h(action)}">Đặt lại</a></form>
<p class="muted" id="usage-date-help">Chọn một ngày trong tuần hoặc tháng muốn xem. Tuần bắt đầu thứ Hai, kết thúc Chủ nhật.</p>
<p class="usage-range"><strong>Đang xem: {h(window['label'])}</strong> · Giờ Việt Nam (UTC+7)</p></section>'''
