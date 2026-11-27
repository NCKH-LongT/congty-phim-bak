"""Shared admin policy publishing and company-local IT inspection."""

from html import escape as h
from ai_neo.guardrails.policy import POLICY_SOURCES
from .layout import layout, workspace_nav, csrf_input


def system_skills_page(user, companies, skills, csrf):
    cards = []
    for skill in skills:
        key, version = skill['key'], skill['version']
        title = {'iso': 'Liêm ISO', 'it': 'Liêm IT', 'deputy': 'Liêm Phó Giám Đốc'}[key]
        history = ''.join(
            f'<details><summary>v{row["version"]} · {h(row["created_at"])} UTC</summary>'
            f'<p>{h(row["reason"])}</p><pre>{h(row["content"])}</pre>'
            f'<form method="post" action="/admin/system-skills/{key}/save">{csrf_input(csrf)}'
            f'<input type="hidden" name="version" value="{version}">'
            f'<input type="hidden" name="restore_version" value="{row["version"]}">'
            '<button class="secondary-button">Khôi phục thành bản chung mới</button></form></details>'
            for row in skill['history'])
        cards.append(f'''<section class="panel settings-section" id="{key}"><h2>{title} · bản chung v{version}</h2>
<p>Phát hành cập nhật skill của phòng {key.upper()} ở tất cả công ty. Công việc đang gọi model giữ snapshot cũ.</p>
<form method="post" action="/admin/system-skills/{key}/save" class="stack">{csrf_input(csrf)}
<input type="hidden" name="version" value="{version}">
<label>Skill hệ thống (Markdown)<textarea name="content" rows="20" minlength="40" maxlength="12000" required>{h(skill['content'])}</textarea></label>
<label>Lý do phát hành<input name="reason" maxlength="1000" required></label>
<button>Phát hành cho tất cả công ty</button></form>
<details><summary>Lịch sử bản chung</summary>{history}</details></section>''')
    sources = ' · '.join(f'<a href="{h(url)}" target="_blank" rel="noopener noreferrer">{h(name)}</a>'
                         for name, url in POLICY_SOURCES)
    body = f'''<header><span class="eyebrow">QUẢN TRỊ HỆ THỐNG</span><h1>Skill chung · ISO, IT &amp; Phó Giám Đốc</h1>
<p>Chỉ admin phát hành. Chủ công ty và agent chỉ nâng cấp skill nghiệp vụ của chính công ty.</p></header>
<section class="panel"><h2>Guard mặc định và mở rộng</h2>
<p>Backend kiểm một số mẫu yêu cầu rõ ràng, credential và phần mở rộng trong khối <code>guardrail-rules</code> của skill IT.
Quyền, quota, ví và cổng duyệt vẫn do code thực thi; bộ lọc provider tiếp tục có hiệu lực.
Kiểm tra quy tắc không thay thế phân loại ngữ nghĩa hay xác nhận policy từ nhà cung cấp.</p>
<p>Admin bổ sung cụm chặn chung hoặc theo provider; cấu hình không được thực thi như regex, shell hay URL.</p>
<p>Tham chiếu policy (cần rà lại khi nhà cung cấp cập nhật): {sources}</p></section>{''.join(cards)}'''
    return layout('Skill hệ thống', body, workspace_nav(user, companies, csrf))


def company_guardrails_page(user, companies, company, data, csrf):
    cid = h(company['id'])
    rows = ''.join(
        f'<tr><td>{h(item["created_at"])} UTC</td><td>{h(item["action"])}</td>'
        f'<td>{"Đã chặn" if item["decision"] == "blocked" else "Qua quy tắc"}</td>'
        f'<td>{h(item["message"])}<details><summary>Chi tiết</summary>'
        f'<small>Mã: {h(item["code"])}<br>Mã lượt: {h(item["id"])}<br>'
        f'Người thực hiện: {h(item["actor_id"] or "Hệ thống")}<br>SHA-256: {h(item["input_hash"])}</small>'
        f'</details></td><td>v{item["skill_version"]}</td></tr>' for item in data['events'])
    admin = '<a href="/admin/system-skills#it">Quản lý skill IT chung</a>' if user['role'] == 'admin' else ''
    body = f'''<a class="breadcrumb" href="/companies/{cid}">← {h(company['name'])}</a>
<header><span class="eyebrow">PHÒNG IT</span><h1>Liêm IT · Guardrail</h1>
<p>Bảo mật, quyền, ngân sách và chính sách nhà cung cấp cho công ty đang chọn.</p></header>
<section class="panel system-skill-note"><h2>Skill IT chung · v{data['skill']['version']}</h2>
<p>Admin quản lý bản chung. Khi admin phát hành, phòng IT của mọi công ty nhận bản mới;
lượt xử lý đã bắt đầu giữ snapshot để đối soát. Chủ công ty không thay đổi guardrail bằng prompt hoặc skill riêng.</p>
<p><a href="/companies/{cid}?agent={h(data['agent_id'])}">Trao đổi với Liêm IT</a> ·
<a href="/companies/{cid}/settings#departments">Gán model văn bản</a> · {admin or 'Liên hệ admin để bổ sung policy chung.'}</p>
<details><summary>Xem skill Liêm IT</summary><pre>{h(data['skill']['content'])}</pre></details></section>
<section class="panel"><h2>Phạm vi kiểm soát</h2>
<p>Kiểm tra quy tắc trước khi lưu prompt/agent/lệnh và trước các lệnh model liên quan.
Quyền tenant, ngân sách và xác nhận duyệt được backend kiểm khi thực thi; provider có thể tiếp tục từ chối nội dung.
Qua quy tắc không có nghĩa đã được nhà cung cấp chấp thuận mọi nội dung.</p>
<p>Nhật ký chỉ lưu loại hành động, hash đầu vào, kết quả và phiên bản policy; không lưu prompt hoặc credential thô.</p></section>
<p class="muted">Kiểm tra quy tắc chạy tại backend, không gọi LLM và không phát sinh phí model. Muốn nhờ Liêm IT phân tích nhật ký, gán model local hoặc model giá thấp cho phòng IT; hội thoại dùng model đã chọn. Nhật ký chỉ gồm các lượt đã được lưu thành công; giao dịch bị hủy có thể không xuất hiện.</p>
<section class="panel"><h2>Kiểm tra gần đây của công ty</h2><div class="table-scroll"><table class="guardrail-decisions">
<thead><tr><th>Thời gian</th><th>Hành động</th><th>Kết quả</th><th>Lý do</th><th>Skill IT</th></tr></thead>
<tbody>{rows or '<tr><td colspan="5">Chưa có lượt kiểm tra.</td></tr>'}</tbody></table></div></section>'''
    return layout('Liêm IT · Guardrail', body, workspace_nav(user, companies, csrf, selected=company['id']))
