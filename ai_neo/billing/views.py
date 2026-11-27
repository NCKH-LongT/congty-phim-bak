"""Price publication, credit purchase and payment receipts."""

from html import escape as h
import json
import secrets
from ai_neo.views.layout import layout, workspace_nav, csrf_input
from . import payos

LABELS=dict(creating='Đang tạo đơn',pending='Chờ thanh toán',uncertain='Cần đối soát',paid='Đã nạp',closed='Ngừng theo dõi tự động',
    cancelled='Đã hủy',expired='Hết hạn',held='Đang giữ credit',sending='Đang gửi tạo ảnh',
    submitted='Đang tạo ảnh',charged='Đã thanh toán',released='Đã hoàn giữ chỗ')


def number(n):
    return f'{n:,}'.replace(',','.')


def price_card(price,admin=False):
    state='Đang áp dụng' if price['enabled'] and price['exchange_vnd'] else 'Chờ admin công bố giá/tỷ giá'
    exempt='<p>Admin dùng nội bộ: không trừ credit. Ngân sách kế hoạch vẫn áp dụng.</p>' if admin else ''
    return f'''<section class="panel"><h2>Giá ảnh Film Studio</h2><p>{h(price['model'])} · {state}</p>
<div class="usage-metrics"><div><span>Giá gốc MCP / ảnh</span><strong>${price['provider_usd']/1000000:g}</strong></div>
<div><span>Giá bán / ảnh thành công</span><strong>${price['unit_usd']/1000000:g}</strong></div>
<div><span>Tỷ giá admin công bố</span><strong>{number(price['exchange_vnd'])} VND/USD</strong></div>
<div><span>Credit mỗi ảnh (làm tròn lên)</span><strong>{number(price['unit_credits'])}</strong></div></div>
<p>1 credit = 1 VND. Giữ credit trước khi gửi; thu khi tạo ảnh thành công, hoàn giữ chỗ khi có biên nhận thất bại.
Góp ý tạo bản mới tính một lượt mới; dùng lại ảnh có sẵn không thu thêm.</p>{exempt}</section>'''


def wallet_page(user,companies,csrf,price,wallet):
    token=csrf_input(csrf)
    rows=''.join(f'''<tr><td>{r['order_code']}</td><td>{number(r['amount'])}</td>
<td data-order="{h(r['id'])}">{h(LABELS.get(r['status'],r['status']))}</td><td>
{f'<a href="{h(r["checkout_url"])}" target="_blank" rel="noopener noreferrer">Mở PayOS</a>' if r['checkout_url'] and r['status'] not in ('paid','cancelled','expired') else ''}
<form method="post" action="/account/credits/check">{token}<input type="hidden" name="order_id" value="{h(r['id'])}"><button class="quiet">Kiểm tra thanh toán</button></form>
{f'<form method="post" action="/account/credits/close">{token}<input type="hidden" name="order_id" value="{h(r["id"])}"><button class="quiet">Ngừng theo dõi tự động</button></form>' if r['status'] in ('creating','pending','uncertain') else ''}
<small>{h(r['error'])}</small></td></tr>''' for r in wallet['topups'])
    ledger=''.join(f'<tr><td>{h(r["created_at"])}</td><td>{h(r["description"])}</td><td>{r["amount"]:+,}</td><td>{r["held_delta"]:+,}</td></tr>' for r in wallet['ledger'])
    disabled='' if payos.configured() else 'disabled'
    return layout('Ví credit',f'''<h1>Ví credit</h1><p>Credit thanh toán lượt model có phí · 1 credit = 1 VND · dùng chung cho các công ty của bạn.</p>
<section class="panel"><div class="usage-metrics"><div><span>Tổng số dư</span><strong data-credit="balance">{number(wallet['balance'])}</strong></div>
<div><span>Đang giữ cho ảnh</span><strong data-credit="held">{number(wallet['held'])}</strong></div>
<div><span>Có thể sử dụng</span><strong data-credit="available">{number(wallet['available'])}</strong></div></div></section>
{price_card(price,user['role']=='admin')}
<section class="panel"><h2>Nạp credit qua PayOS</h2><p>{'Chọn số tiền, mở PayOS và thanh toán bằng chuyển khoản/QR trên trang PayOS.' if payos.configured() else 'Admin cần cấu hình kênh PayOS trên server để bật nạp credit.'}</p>
<form class="stack" method="post" action="/account/credits/topup">{token}<input type="hidden" name="intent" value="{secrets.token_urlsafe(24)}">
<label>Số tiền VND<input type="number" name="amount" min="10000" max="5000000" step="1" value="50000" required></label>
<button {disabled}>Tạo link nạp credit</button></form><p>Credit được cộng sau khi server xác minh thanh toán. Đóng trang PayOS không làm mất đơn.</p></section>
<section class="panel"><h2>Đơn nạp</h2><p>Ngừng theo dõi tự động không hủy link PayOS. Nếu đã chuyển tiền, dùng Kiểm tra thanh toán; webhook hợp lệ vẫn được xử lý.</p><table><thead><tr><th>Mã đơn</th><th>VND / credit</th><th>Trạng thái</th><th>Thao tác</th></tr></thead><tbody>{rows}</tbody></table></section>
<section class="panel"><h2>Lịch sử ví</h2><table><thead><tr><th>Thời điểm UTC</th><th>Nội dung</th><th>Thay đổi số dư</th><th>Thay đổi giữ chỗ</th></tr></thead><tbody id="credit-ledger">{ledger}</tbody></table></section>''',
        workspace_nav(user,companies,csrf),scripts='<script src="/static/credits.js" defer></script>')


def admin_page(user,companies,csrf,price,data):
    token=csrf_input(csrf)
    options=''.join(f'<option value="{h(c["id"])}">{h(c["name"])}</option>' for c in companies)
    upstream=json.loads(price['source_json']).get('filmStudioTokens',{})
    ref=(f'<p>Token tại Film Studio: {h(str(upstream.get("seedreamPerImage","—")))} / ảnh; '
         f'{h(str(upstream.get("vndPer1000Tokens","—")))} VND / 1.000 token. Đây là biểu phí phía Film Studio, ví credit tại đây được quản lý riêng.</p>') if upstream else ''
    audit=''.join(f'<li>{h(r["created_at"])} · {h(r["email"])} · {h(r["action"])}</li>' for r in data['audit'])
    orders=''.join(f'<tr><td>{h(r["email"])}</td><td>{r["order_code"]}</td><td>{number(r["amount"])} / {number(r["paid_amount"])}</td><td>{h(LABELS.get(r["status"],r["status"]))}</td></tr>' for r in data['topups'])
    purchases=[]
    for r in data['purchases']:
        resolve=''
        if r['status'] in ('held','sending','uncertain'):
            resolve=f'''<details><summary>Đối soát lượt mất phản hồi</summary><form method="post" action="/admin/billing/resolve" class="stack">{token}
<input type="hidden" name="purchase_id" value="{h(r['id'])}"><label>Căn cứ xác nhận chưa tạo ảnh<textarea name="note" minlength="20" maxlength="1000" required></textarea></label>
<label><input type="checkbox" name="confirmed" value="1" required> Tôi đã kiểm tra Film Studio và xác nhận không có ảnh tạo thành công cho lượt này.</label>
<button>Hoàn giữ credit</button></form></details>'''
        purchases.append(f'<tr><td>{h(r["user_id"]) if not r.get("email") else h(r["email"])}</td><td>{h(r["remote_job_id"] or "Chưa có biên nhận")}</td><td>{number(r["credits"])}{" · nội bộ admin" if r["admin_exempt"] else ""}</td><td>{h(LABELS.get(r["status"],r["status"]))}{resolve}</td></tr>')
    sale='' if price['sale_usd'] is None else str(price['sale_usd']/1000000)
    return layout('Bảng giá Film Studio',f'''<h1>Bảng giá Film Studio &amp; credit</h1>{price_card(price,True)}
<section class="panel"><h2>Giá gốc từ MCP</h2><p>Nguồn: <a href="{h(price['source_url'])}">BytePlus ModelArk</a> · đối chiếu {h(price['source_checked'])} · đồng bộ {h(price['synced_at'] or 'Chưa đồng bộ; dùng giá mặc định trong tài liệu MCP')}</p>{ref}
<form method="post" action="/admin/billing/sync" class="stack">{token}<label>Công ty của admin đã kết nối Film Studio<select name="company_id" required>{options}</select></label><button>↻ Đồng bộ giá từ MCP</button></form>
<p>Đồng bộ cập nhật giá gốc. Giá bán chỉnh riêng và tỷ giá được giữ nguyên; để trống giá bán sẽ theo giá gốc ở các lượt tiếp theo.</p></section>
<section class="panel"><h2>Công bố giá bán</h2><form method="post" action="/admin/billing/price" class="stack">{token}
<input type="hidden" name="revision" value="{price['revision']}"><label>Giá bán USD / ảnh (trống = theo MCP)<input type="number" name="sale_usd" step="0.000001" min="0" max="10000" value="{sale}"></label>
<label>Tỷ giá: VND cho 1 USD<input type="number" name="exchange_vnd" min="1" max="1000000" value="{price['exchange_vnd'] or ''}" required></label>
<label><input type="checkbox" name="enabled" value="1" {'checked' if price['enabled'] else ''}> Bật tạo ảnh theo bảng giá này</label><button>Lưu bảng giá</button></form>
<p>Credit/ảnh = làm tròn lên (giá bán USD × tỷ giá). Giá được chốt khi giữ credit, không tính lại các lượt đã gửi.
Admin dùng nội bộ không trừ ví; mọi lượt vẫn được ghi nhận.</p></section>
<section class="panel"><h2>Kết nối PayOS</h2><p>{'Đã có đủ biến cấu hình PayOS.' if payos.configured() else 'Chưa có đủ PAYOS_CLIENT_ID, PAYOS_API_KEY, PAYOS_CHECKSUM_KEY trong môi trường server.'}</p>
<p>Đăng ký webhook tại PayOS: <code>https://&lt;domain-web&gt;/payments/payos/webhook</code>. Xem hướng dẫn BILLING_AND_PAYOS.md trong repo.</p></section>
<section class="panel"><h2>Đơn nạp gần đây</h2><table><tr><th>User</th><th>Mã đơn</th><th>VND đặt / đã nhận</th><th>Trạng thái</th></tr>{orders}</table></section>
<section class="panel"><h2>Lượt tạo ảnh</h2><table><tr><th>User</th><th>Job Film Studio</th><th>Credit</th><th>Trạng thái</th></tr>{''.join(purchases)}</table></section>
<details><summary>Lịch sử cấu hình giá</summary><ul>{audit}</ul></details>''',workspace_nav(user,companies,csrf))
