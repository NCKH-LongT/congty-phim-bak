"""Attempt counters, owner actions and administrator approval forms."""

from html import escape as h
from ai_neo.views.layout import csrf_input
from ai_neo.studio_pipeline.attempts import MAX_REQUESTED_ATTEMPTS


def attempt_fields(user, value=2):
    label = 'Lượt dự kiến để tính kinh phí' if user['role'] == 'admin' else 'Lượt thử / bước / phiên bản'
    hint = ('Admin · không giới hạn lượt thử. Số này chỉ dùng dự toán và khi tài khoản chuyển về user.'
            if user['role'] == 'admin' else 'Tự tăng tối đa 10 lượt; xin thêm tại trang chi tiết công việc.')
    return (f'<label>{label}<input name="max_attempts" type="number" min="1" max="{max(10, value)}" '
            f'value="{value}" step="1" required></label><small>{hint}</small>')


def attempt_controls(company_id, job, policy, csrf):
    if not policy:
        return ''
    used, limit = policy['used'], policy['limit']
    scope = 'ở nhân vật có nhiều lần tạo nhất' if policy.get('scope') == 'character' else 'cho phiên bản này'
    rule = 'Hạn mức tạo ảnh áp dụng riêng cho mỗi nhân vật; viết prompt và kiểm ảnh được kiểm ngân sách riêng.' if policy.get('scope') == 'character' else 'Hạn mức áp dụng riêng cho mỗi bước / phiên bản trong kế hoạch.'
    if policy.get('scope') == 'image':
        scope = 'ở ảnh B/P có nhiều lần tạo nhất'
        rule = 'Hạn mức áp dụng riêng cho mỗi mã B/P; đọc lại phản hồi đã lưu không tính lượt mới.'
    if policy['unlimited']:
        return (f'<section class="attempt-controls" aria-label="Lượt thử"><h3>∞ Admin · không giới hạn lượt thử</h3>'
                f'<p>Đã dùng {used} lượt {scope}. Bạn có thể bấm Chạy lại khi công việc lỗi.</p>'
                '<small>Ngân sách và đối soát lượt gọi chưa rõ kết quả vẫn áp dụng.</small></section>')
    base = f'/companies/{h(company_id)}/workflow/jobs/{h(job["id"])}/studio'
    request = policy['request']
    status = ''
    if request:
        label = {'pending': '⏳ Đang chờ admin duyệt', 'approved': '✓ Admin đã duyệt', 'rejected': '✕ Admin đã từ chối'}[request['status']]
        status = (f'<p role="status">{label} · Tổng lượt đề nghị: {request["requested_limit"]}'
                  + (f' · Được cấp: {request["granted_limit"]}' if request['granted_limit'] else '') + '</p>'
                  + (f'<p>{h(request["decision_note"])}</p>' if request['decision_note'] else ''))
    forms = ''
    if job['status'] not in ('done', 'rejected', 'archived'):
        if limit < 10:
            forms += f'''<form method="post" action="{base}/attempts-increase" class="inline-form">
{csrf_input(csrf)}<label>Tổng lượt mới<input name="limit" type="number" min="{limit + 1}" max="10" step="1" value="{limit + 1}" required></label>
<button>Tăng số lượt thử</button></form>'''
        if (not request or request['status'] != 'pending') and limit < MAX_REQUESTED_ATTEMPTS:
            forms += f'''<details><summary>Xin thêm lượt từ admin</summary>
<form method="post" action="{base}/attempts-request" class="stack">{csrf_input(csrf)}
<label>Tổng lượt mong muốn<input name="limit" type="number" min="{limit + 1}" max="{MAX_REQUESTED_ATTEMPTS}" step="1" value="{min(MAX_REQUESTED_ATTEMPTS, limit + 3)}" required></label>
<label>Lý do (tùy chọn)<textarea name="reason" rows="2" maxlength="2000" placeholder="Ví dụ: cần thử lại do model trả JSON chưa đúng"></textarea></label>
<button>Gửi yêu cầu thêm lượt</button></form></details>'''
    return (f'<section class="attempt-controls" aria-label="Lượt thử"><h3>Lượt thử: {used} / {limit}</h3>'
            f'<progress value="{min(used, limit)}" max="{limit}" aria-label="Lượt đã dùng"></progress>'
            f'<p>{max(0, limit - used)} lượt còn lại {scope}. {rule}</p>'
            '<small>Bạn tự tăng đến 10 lượt hoặc xin admin cấp thêm. Tăng lượt không đổi ngân sách; '
            'sau khi được cấp, bấm Chạy lại để tiếp tục.</small>' + status + forms + '</section>')


def admin_attempt_requests(requests, csrf):
    pending = [row for row in requests if row['status'] == 'pending']
    cards, history = [], []
    for row in requests:
        label = f'{h(row["email"])} · {h(row["company_name"])} · {h(row["title"])}'
        if row['status'] != 'pending':
            decision = 'Đã duyệt' if row['status'] == 'approved' else 'Đã từ chối'
            history.append(f'<li>{label} — {decision}'
                           + (f' · {row["granted_limit"]} lượt' if row['granted_limit'] else '')
                           + f' · {h(row["decision_note"])} · {h(row["decided_at"])}</li>')
            continue
        cards.append(f'''<article class="panel" id="attempt-request-{h(row['id'])}">
<h3>{label}</h3><p>Hiện tại: {row['max_attempts']} · Đề nghị tổng: {row['requested_limit']} lượt / bước / phiên bản</p>
<p>{h(row['reason'] or 'Không ghi lý do.')}</p><small>{h(row['created_at'])}</small>
<form method="post" action="/admin/studio-attempt-requests/{h(row['id'])}/decide" class="stack">{csrf_input(csrf)}
<label>Tổng lượt được cấp<input name="limit" type="number" min="{max(row['max_attempts'], row['requested_limit'])}" max="{MAX_REQUESTED_ATTEMPTS}" step="1" value="{max(row['max_attempts'], row['requested_limit'])}" required></label>
<label>Ghi chú phản hồi<textarea name="note" rows="2" maxlength="2000"></textarea></label>
<div class="review-actions"><button name="decision" value="approved">Duyệt tăng lượt</button>
<button name="decision" value="rejected" class="secondary-button" formnovalidate>Từ chối yêu cầu</button></div></form></article>''')
    return (f'<section class="panel settings-section" id="attempt-requests"><h2>Yêu cầu thêm lượt thử <span class="count">{len(pending)}</span></h2>'
            '<p>Duyệt cấp tổng lượt cho kế hoạch của user. Không tự chạy lại công việc hoặc thay đổi ngân sách.</p>'
            + (''.join(cards) or '<p class="muted">Không có yêu cầu đang chờ.</p>')
            + ('<details><summary>Lịch sử duyệt (50 yêu cầu gần nhất)</summary><ul>' + ''.join(history) + '</ul></details>' if history else '') + '</section>')
