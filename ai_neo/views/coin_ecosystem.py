"""Overview of simulated company economies."""

from html import escape as h
from uuid import uuid4
from ai_neo.views.layout import layout, workspace_nav, csrf_input


def coin_ecosystem_page(user, companies, economies, csrf, owner_wallet, employees):
    fields = [('issued', 'Đi vào kinh tế công ty'), ('circulating', 'Đang lưu thông trong công ty'),
              ('employee_wallets', 'Ví nhân viên'), ('shop_wallets', 'Ví quán'),
              ('returned', 'Đã về hệ thống'), ('debt', 'Dư nợ'), ('difference', 'Chênh lệch đối soát')]
    totals = {key: sum(item['cash'][key] for item in economies) for key, _ in fields}
    stats = ''.join(f'<li>{label}: <strong>{totals[key]:,} xu</strong></li>' for key, label in fields)
    cards = []
    for company in economies:
        cash, change = company['cash'], company['price_change']
        price_text = (f"Giá giỏ hàng cùng món: {change:+.1f}% so với 7 ngày trước ({company['price_items']} món)."
                      if change is not None else 'Chưa đủ giao dịch cùng món trong hai kỳ 7 ngày để so sánh giá.')
        shops = ''.join(f'<li>{h(shop["name"])}: {shop["balance"]:,} xu · {shop["customers"]:,} lượt</li>'
                        for shop in company['shops']) or '<li>Chưa có quán phát sinh số dư.</li>'
        options = ''.join(f'<option value="{h(a["id"])}">{h(a["name"])} · {h(a["role_title"])}</option>'
                          for a in employees.get(company['id'], []) if a['status'] == 'active')
        hire = (f'''<form method="post" action="/companies/{h(company['id'])}/coin-hire" class="stack">{csrf_input(csrf)}
<input type="hidden" name="request_id" value="{uuid4()}">
<label>Nhân viên<select name="agent_id" required>{options}</select></label>
<label>Tên công việc<input name="title" maxlength="180" required></label>
<label>Yêu cầu<textarea name="brief" maxlength="10000"></textarea></label>
<label>Tiền công (xu)<input type="number" name="amount" min="1" max="1000000" required></label>
<button>Giao việc và giữ xu</button></form>''' if options else '<p>Chưa có nhân viên đang hoạt động.</p>')
        cards.append(f'''<article class="panel"><h2>{h(company['name'])}</h2>
<p>Đi vào kinh tế công ty {cash['issued']:,} · lưu thông {cash['circulating']:,} · lương {cash['salary']:,} · chi tiêu {cash['purchases']:,} · dư nợ {cash['debt']:,} xu.</p>
<p>{h(price_text)}</p><ul>{shops}</ul>
<p>Lãi đã ghi nhận từ khi bật thống kê: {company['interest_total']:,} xu.</p>
<form method="post" action="/companies/{h(company['id'])}/coin-interest" class="inline-form">{csrf_input(csrf)}
<label>Lãi vay (% mỗi 30 ngày)<input type="number" name="interest_percent" min="0" max="10" step="0.01" value="{company['interest_bps']/100:.2f}" required></label>
<button>Lưu lãi suất</button></form><p class="muted">Mức mới áp dụng vào lần tính lãi kế tiếp.</p>
<h3>Thuê nhân viên bằng Liem Coin</h3>{hire}
<a href="/companies/{h(company['id'])}">Mở văn phòng →</a></article>''')
    return layout('Hệ sinh thái Liem Coin', f'''<h1>🪙 Hệ sinh thái Liem Coin</h1>
<p>Thống kê xu mô phỏng của các công ty thuộc tài khoản này. Các số dưới đây là số dư và giao dịch đã ghi nhận.</p>
<section class="panel"><h2>Ví của bạn</h2><p>Khả dụng: <strong>{owner_wallet['balance']:,} xu</strong> · Đang giữ cho công việc: {owner_wallet['held']:,} xu · Đã nhận: {owner_wallet['earned']:,} xu.</p>
<p>Nhận 1 xu cho mỗi 1.000 token thực tế được model báo cáo, cộng dồn giữa các lượt và công ty từ khi tính năng được bật. Tiến độ: {owner_wallet['remainder']:,}/1.000 token. Các lượt không báo token, kể cả lượt tạo ảnh, không được cộng.</p>
<p>Khi giao việc, tiền công được giữ trước và chuyển cho nhân viên sau khi bạn duyệt. Nếu hủy hoặc từ chối, xu được hoàn về ví. Xu mô phỏng không phải tiền thanh toán API.</p></section>
<section class="panel"><h2>Tổng hợp dòng tiền</h2><ul>{stats}</ul>
<p>Xu chuyển từ ví của bạn sang nhân viên được tính là dòng tiền đi vào công ty; số đó đã được tính một lần trong tổng xu bạn nhận, không phải phát hành thêm.</p>
<p>Lương nhân viên được ghi khi công việc được duyệt; nhân viên chi xu cho hoạt động trong văn phòng. Dư nợ được theo dõi riêng.</p>
<p>Lãi vay mặc định là 0,6% mỗi 30 ngày, làm tròn tối thiểu 1 xu nếu lãi suất lớn hơn 0. Mức biến động giá so sánh các món bán ở cả hai kỳ theo lượng bán kỳ trước; đây là chỉ số tham khảo của giỏ hàng quan sát được.</p></section>
{''.join(cards) or '<p>Chưa có công ty.</p>'}''', workspace_nav(user, companies, csrf))
