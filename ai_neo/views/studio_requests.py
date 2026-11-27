"""Explain uncertain provider calls and collect owner-verified receipts."""

from html import escape as h
import json
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from ai_neo.views.layout import csrf_input
from ai_neo.studio_pipeline.recovery_mail import RECOVERY_LABELS


REQUEST_STATUS = {
    'running': 'Đang gọi model', 'succeeded': 'Đã nhận phản hồi',
    'uncertain': 'Cần đối soát lượt gọi', 'reconciled': 'Đã đối soát',
    'not_sent': 'Chưa gửi · không tính phí',
}


def local_time(value):
    return datetime.fromisoformat(value).replace(tzinfo=timezone.utc).astimezone(ZoneInfo('Asia/Ho_Chi_Minh')).strftime('%H:%M:%S %d/%m/%Y (giờ Việt Nam)')


def token_review_panel(company_id, requests, revision):
    related = [dict(q) for q in requests if q['revision'] == revision and
               (dict(q).get('granted_tokens') or dict(q).get('finish_reason') in ('length', 'max_tokens', 'max_output_tokens'))]
    if not related:
        return ''
    request = max(related, key=lambda q: q['attempt'])
    granted = request.get('granted_tokens')
    text = f"{request['output_tokens']:,} → {granted:,} token" if granted else f"{request['output_tokens']:,} token"
    return f'''<section id="token-review" aria-label="Quản lý cấp token"><h2>🎛 {h(RECOVERY_LABELS.get(request['recovery_state'], 'Quản lý kiểm tra đầu ra'))}</h2>
<p>{h(text)} · {h(request['model_name'])}. Quyết định và tiến độ được cập nhật trong Mailbox.</p>
<p>Lượt bị cắt vẫn tính usage. Lượt tiếp theo phải đủ ngân sách và hạn mức lượt thử; kết quả vẫn qua quy trình duyệt.</p>
<a href="/companies/{h(company_id)}/settings#departments">Đổi model cho phòng ban →</a> ·
<a href="/companies/{h(company_id)}/settings#models">API key và hạn mức token →</a></section>'''


def recovery_panel(requests, revision):
    requests = [dict(item) for item in requests if item['revision'] == revision]
    if not requests:
        return ''
    request = max(requests, key=lambda item: item['attempt'])
    if request['status'] != 'not_sent' or request['failure_kind'] != 'dns':
        return ''
    state = request['recovery_state']
    schedule = (f'<p>Thử lại sớm nhất: <strong>{h(local_time(request["retry_at"]))}</strong>. '
                'Worker sẽ tiếp tục khi có tài nguyên và đủ ngân sách.</p>' if state == 'scheduled' and request['retry_at'] else '')
    return f'''<section id="request-recovery" aria-label="Giám sát tự động">
<h2>🛠 Giám sát tự động · {h(RECOVERY_LABELS.get(state, 'Đã ghi nhận lỗi DNS'))}</h2>
<p>Yêu cầu chưa được gửi tới model do lỗi DNS. Chi phí lượt này: <strong>$0</strong>.
Đã trả lại <strong>${request['reserved_usd']:.6f}</strong> ngân sách giữ chỗ; không trừ lượt gọi model.</p>
<p>Bạn không cần nhập mã biên nhận. Quản lý sẽ cập nhật báo cáo trong Mailbox của văn phòng 3D.</p>
{schedule}<p class="muted">Tự thử lại tối đa 3 lần, chờ lần lượt 30 giây, 2 phút, 5 phút. Tải lại trang để xem trạng thái mới nhất.</p>
</section>'''


def input_review_panel(company_id, job_id, review, csrf):
    if not review:
        return ''
    breakdown = json.loads(review['breakdown'])
    labels = {'system': 'Hướng dẫn hệ thống', 'department_skill': 'Skill phòng ban',
              'brief': 'Brief', 'approved_inputs': 'Kết quả bước trước',
              'clarifications': 'Câu trả lời bổ sung', 'output_repair': 'Dữ liệu tự sửa',
              'other_prompt': 'Phiếu bàn giao và phần khác'}
    rows = ''.join(f'<li>{h(labels.get(key, key))}: {int(value):,} byte</li>' for key, value in breakdown.items())
    state = ('Vượt trần cứng, cần rút gọn' if review['status'] == 'rejected' and not review['decided_by'] else
             {'pending': 'Chờ chủ studio hoặc admin quyết định', 'approved': 'Đã cho phép với đúng đầu vào này',
              'rejected': 'Không cho phép mở rộng'}[review['status']])
    form = ''
    if review['status'] == 'pending':
        action = f'/companies/{h(company_id)}/workflow/jobs/{h(job_id)}/studio/input-review'
        form = f'''<form method="post" action="{action}" class="stack">
{csrf_input(csrf)}<input type="hidden" name="revision" value="{review['revision']}">
<input type="hidden" name="fingerprint" value="{h(review['fingerprint'])}">
<label>Ghi chú quyết định<textarea name="note" maxlength="2000" rows="2"></textarea></label>
<div class="review-actions"><button name="decision" value="approved">Cho phép đúng gói này</button>
<button name="decision" value="rejected" class="secondary-button">Không cho phép</button></div></form>'''
    return f'''<section class="panel" id="input-review"><h2>🛡 Kiểm tra đầu vào · {h(state)}</h2>
<p>Đo được {review['required_bytes']:,} byte UTF-8 cho system + prompt. Mặc định 79.000 byte; trần cứng 256.000 byte.
Đây là nội dung ghép trong bộ nhớ, không phải một tệp. Lượt vượt trần đã bị chặn trước khi gửi model và không tính phí.</p>
<ul>{rows}</ul><p class="muted">Cho phép chỉ áp dụng cho đúng phiên bản, model và nội dung đã đo.
Lượt sau vẫn kiểm tra ngân sách, hạn mức lượt thử và kiểm duyệt kết quả.</p>{form}</section>'''


def reconciliation_form(company_id, request, csrf):
    return f'''<form method="post" action="/companies/{h(company_id)}/studio/reconcile" class="stack">
{csrf_input(csrf)}<input type="hidden" name="request_id" value="{h(request['id'])}">
<label>Mã job/biên nhận đã tra từ nhà cung cấp<input name="provider_job_id" maxlength="200" required></label>
<label>Chi phí đã xác minh (USD)<input type="number" name="cost" min="0" step="any" required></label>
<p class="muted">Chỉ nhập 0 khi đã xác minh lượt cũ không tính phí. Xác nhận này chưa gọi model; sau đó bạn chọn Chạy lại nếu cần tạo kết quả mới.</p>
<button>Xác nhận đã đối soát</button></form>'''


def uncertain_request_panel(company_id, requests, csrf):
    pending = [request for request in requests if request['status'] == 'uncertain']
    if not pending:
        return ''
    cards = []
    for request in pending:
        receipt = (f'Mã nhà cung cấp: {request["provider_job_id"]}' if request['provider_job_id'] else
                   'Chưa lưu được mã phản hồi từ nhà cung cấp.')
        cards.append(f'''<article class="history-item" id="request-{h(request['id'])}">
<h3>{h(request['model_name'])} · v{request['revision']} · lần {request['attempt']}</h3>
<p><strong>Nguyên nhân đã ghi nhận:</strong> {h(request['error_text'] or 'Kết nối bị gián đoạn trước khi lưu kết quả.')}</p>
<p>{h(local_time(request['created_at']))} · {h(request['provider'])}</p>
<p>{h(receipt)} Mã lượt nội bộ: <code>{h(request['id'])}</code></p>
<p>Ngân sách giữ chỗ: ${request['reserved_usd']:.6f}. Đây chưa phải chi phí đã xác minh.</p>
<details><summary>Tôi đã kiểm tra nhà cung cấp · nhập bằng chứng</summary>
{reconciliation_form(company_id, request, csrf)}</details></article>''')
    return f'''<section id="request-reconciliation" aria-label="Đối soát lượt gọi">
<h2>Cần đối soát lượt gọi</h2>
<p>Lượt trước bị gián đoạn. Nhà cung cấp có thể đã xử lý và tính phí, nhưng hệ thống chưa lưu đủ kết quả.
Quản lý đã kiểm tra dữ liệu nội bộ và báo cáo trong Mailbox. Hiện chưa có đủ bằng chứng để tự xác nhận chi phí.
Nếu chưa có biên nhận, bạn chưa cần điền gì; không tự nhập 0. Hãy tra lịch sử nhà cung cấp hoặc nhờ quản trị kiểm tra lượt này.</p>
{''.join(cards)}</section>'''
