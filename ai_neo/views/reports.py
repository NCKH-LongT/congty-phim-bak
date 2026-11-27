"""Reports."""

from html import escape as h
from ai_neo.views.layout import layout, workspace_nav
from ai_neo.views.usage import usage_report, usage_filters


def insights_page(user, companies, company, by_agent, by_department, reports, csrf, usage=None):
    company_id = h(company["id"])
    def table(rows, name):
        body = "".join(f"<tr><td>{h(row[name])}</td><td>{row['calls']}</td><td>{row['tokens']}</td><td>${row['cost']:.4f}</td></tr>" for row in rows)
        return f'<div class="table-scroll"><table><thead><tr><th>Tên</th><th>Lượt gọi</th><th>Token</th><th>USD ước tính</th></tr></thead><tbody>{body}</tbody></table></div>'
    report_cards = "".join(f"""<article class="history-item"><strong>{h(report['agent_name'] or report['kind'])}
· {h(report['department_name'] or 'Toàn công ty')} · {h(report['report_day'])}</strong>
<p>{h(report['body'])}</p></article>""" for report in reports)
    usage_html = usage_filters(f'/companies/{company["id"]}/insights', usage) + usage_report(usage) if usage else ''
    return layout("Báo cáo & token", f"""<a class="breadcrumb" href="/companies/{company_id}">← {h(company['name'])}</a>
<header><h1>Báo cáo &amp; token</h1><p class="muted">Số token từ usage do API model trả về; nếu API không trả usage thì lượt gọi vẫn được ghi với 0 token. Giá USD dựa trên đơn giá bạn nhập, không gồm điện/phần cứng local. Model thực tế do API trả về được lưu riêng cho từng lượt; dữ liệu local cũ không có tên model được ghi rõ chưa lưu.</p></header>
<p><a href="/account/usage">Thống kê token theo tài khoản →</a></p>
{usage_html}
<details class="panel settings-section"><summary>Tổng hợp mọi nguồn theo nhân sự và phòng ban</summary>
<h2>Theo nhân sự</h2>{table(by_agent, 'name')}<h2>Theo phòng ban</h2>{table(by_department, 'name')}</details>
<section class="panel settings-section"><h2>Báo cáo cải tiến</h2>
<p class="muted">Phó giám đốc và quản lý phòng ban lập báo cáo quy tắc hằng ngày, không gọi model. Đây là các bản báo cáo đã lưu, không tính lại theo bộ lọc token.</p>
{report_cards or '<p class="muted">Worker sẽ tạo báo cáo trong chu kỳ tiếp theo.</p>'}</section>""",
                  workspace_nav(user, companies, csrf, selected=company["id"]))


def account_usage_page(user, companies, usage, csrf):
    note = ('Admin có thể xem tất cả user hoặc chọn một tài khoản, gồm cả tài khoản đang tạm khóa.'
            if user['role'] == 'admin' else 'Tổng hợp các lượt gọi AI thuộc tất cả công ty của bạn.')
    return layout('Thống kê token', f'''<header><h1>Thống kê token theo tài khoản</h1>
<p class="muted">{note} Token vào/ra, lượt gọi và USD ước tính cùng áp dụng khoảng thời gian đã chọn.
Local được tách riêng với API tính phí; lượt thiếu usage vẫn được tính là một lượt gọi.</p></header>
{usage_filters('/account/usage', usage)}{usage_report(usage)}''', workspace_nav(user, companies, csrf))
