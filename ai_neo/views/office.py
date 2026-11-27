"""Office."""

from html import escape as h
import json
from ai_neo.views.layout import layout, csrf_input, error_message, workspace_nav


def company_page(user, companies, company, departments, agents, tasks, csrf, message="", preview=False, custom_readiness=None, system_workflow=None):
    company_id = h(company["id"])
    cards = []
    for department, roles in departments:
        department_id = h(department["id"])
        entries = "".join(
            f'<li><strong>{h(role["title"])}</strong><p>{h(role["responsibilities"])}</p></li>'
            for role in roles
        )
        role_list = f'<ul class="roles">{entries}</ul>' if roles else '<p class="muted">Chưa có vai trò.</p>'
        role_controls = (f'''<details><summary>Thêm vai trò</summary>
<form method="post" action="/companies/{company_id}/departments/{department_id}/roles" class="stack">
{csrf_input(csrf)}<label>Tên vai trò<input name="title" maxlength="100" required></label>
<label>Trách nhiệm<textarea name="responsibilities" maxlength="1200" rows="3" required></textarea></label>
<button>Thêm vai trò</button></form></details>''' if not department['system_key'] else
                         '<p class="muted">Phòng hệ thống · skill chung do admin quản lý.</p>')
        cards.append(f"""
<article class="panel department" id="d-{department_id}">
<h2><button type="button" class="department-focus" data-focus-department="{department_id}" aria-label="Gọi quản lý {h(department['name'])} về bàn làm việc">{h(department["name"])}</button></h2>
<p class="muted">{h(department["responsibilities"])}</p>
{role_list}
{role_controls}
</article>
""")
    total_roles = sum(len(roles) for _, roles in departments)
    active_count = sum(bool(agent["active_task"]) for agent in agents)
    role_options = "".join(
        f'<option value="{h(role["id"])}">{h(department["name"])} · {h(role["title"])}</option>'
        for department, roles in departments for role in roles if not dict(role).get('system_key')
    )
    agent_options = "".join(
        f'<option value="{h(agent["id"])}">{h(agent["name"])} · {h(agent["role_title"])}</option>'
        for agent in agents if not dict(agent).get('system_key')
    )
    roster = "".join(f"""
<button class="person-row" type="button" data-focus-agent="{h(agent['id'])}">
<span class="avatar-chip avatar-{agent['appearance']}">N</span>
<span class="person-copy"><strong>{h(agent['name'])}</strong><small>{h(agent['role_title'])} · {h(agent['department_name'])}</small></span>
<span class="status {'busy' if agent['active_task'] else 'idle'}{' processing' if agent.get('work') and agent['work']['status'] == 'running' else ''}">{h(agent['work']['label'] if agent.get('work') else 'Rảnh')}</span>
</button>""" for agent in agents)
    task_cards = ""
    for task in tasks:
        task_id = h(task["id"])
        output = task["output_status"]
        result = (f'<details><summary>Xem bản nháp của {h(task["agent_name"])}</summary>'
                  f'<pre class="task-result">{h(task["result_text"])}</pre></details>') if task["result_text"] else ""
        if task["status"] == "done":
            action = '<span class="status done">Đã duyệt · đã trả lương</span>'
        elif task["status"] == "cancelled":
            action = '<span class="status">Đã hủy</span>'
        elif output in ("review", None):
            action = (f'<form method="post" action="/companies/{company_id}/tasks/{task_id}/complete">'
                      f'{csrf_input(csrf)}<label>Hài lòng <select name="rating">'
                      + ''.join(f'<option value="{score}"{" selected" if score == 4 else ""}>{score} sao</option>'
                                for score in range(1, 6))
                      + '</select></label><button class="small-button">Duyệt &amp; trả lương</button></form>')
        elif output == "error":
            action = (f'<span class="muted">{h(task["output_error"])}</span>'
                      f'<form method="post" action="/companies/{company_id}/tasks/{task_id}/retry">'
                      f'{csrf_input(csrf)}<button class="small-button">Chạy lại</button></form>')
        else:
            action = f'<span class="status busy">{"Đã nhận việc · chờ xử lý" if output == "queued" else "Đang thực hiện"}</span>'
        task_cards += (f'<article class="task-row" id="task-{task_id}"><div><strong>{h(task["title"])}</strong>'
                       f'<small>{h(task["agent_name"])} · {h(task["role_title"])}</small>{result}</div>{action}</article>')
    seed_action = f"""<form method="post" action="/companies/{company_id}/seed-agents">
{csrf_input(csrf)}<button>Tạo đội Liêm\'s theo vai trò</button></form>""" if not agents and total_roles else ""
    add_agent = f"""<details><summary>Thêm nhân sự Liêm\'s</summary>
<form method="post" action="/companies/{company_id}/agents" class="stack">
{csrf_input(csrf)}
<label>Tên nhân sự<input name="name" maxlength="80" placeholder="Liêm\'s Mai" required></label>
<label>Vai trò<select name="role_id">{role_options}</select></label>
<label>Diện mạo<select name="appearance">{''.join(f'<option value="{i}">Liêm\'s phong cách {i + 1}</option>' for i in range(8))}</select></label>
<button>Thêm nhân sự</button>
</form></details>""" if role_options else ""
    add_task = f"""<form method="post" action="/companies/{company_id}/tasks" class="stack task-form">
{csrf_input(csrf)}
<label>Tên công việc<input name="title" maxlength="180" placeholder="Ví dụ: Viết outline tập 1" required></label>
<label>Giao cho<select name="agent_id">{agent_options}</select></label>
<button>Giao việc</button>
</form>""" if agent_options else '<p class="muted">Thêm nhân sự chuyên môn trước khi giao việc nghiệp vụ.</p>'
    convert = f"""<details class="panel settings-section"><summary>Chuyển studio 8 phòng sang mẫu 6 phòng</summary>
<p class="muted">Áp dụng cho mẫu 8 phòng nguyên gốc. Hệ thống giữ ID vai trò, nhân sự, việc và workflow; chuyển vai trò sang sáu phòng rồi cập nhật mặt bằng.</p>
<form method="post" action="/companies/{company_id}/convert-six-room">{csrf_input(csrf)}
<button>Chuyển sang 6 phòng</button></form></details>""" if company["template"] == "film_studio_v1" and company["organization_variant"] == "eight_room" else ""
    custom_status = ''
    if custom_readiness:
        summary = ('Workflow custom sẵn sàng nhận lượt mới.' if custom_readiness['ready'] else
                   'Workflow custom đang chờ: ' + '; '.join(custom_readiness['issues'][:3]))
        custom_status = (f'<section class="panel" aria-label="Khả năng vận hành workflow custom">'
            f'<strong>{h(summary)}</strong> '
            f'<a href="/companies/{company_id}/iso#iso-readiness">Xem từng bước tại Phòng ISO →</a></section>')
    system_state = (system_workflow or {}).get('state', 'not_configured')
    system_label = {'active': 'Đã cấp và bật trên n8n', 'pending': 'Đang chờ cấp trên n8n',
                    'provisioning': 'Đang cấp trên n8n', 'uncertain': 'Cần admin đối soát n8n',
                    'not_configured': 'Công ty cũ chưa được cấp'}.get(system_state, system_state)
    system_error = (f'<p class="muted">{h(system_workflow["last_error"])}</p>'
                    if system_workflow and system_workflow.get('last_error') else '')
    governance_status = (f'<section class="panel" aria-label="Workflow ba phòng hệ thống">'
        f'<strong>Workflow điều hành 3 phòng: {h(system_label)}</strong>'
        f'<p>Liêm ISO → Liêm IT → Liêm Phó Giám Đốc · mỗi người nhận 1 xu cho mỗi phút hoạt động. '
        f'Workflow n8n kiểm tra việc cần chú ý mỗi 15 phút; các quyết định duyệt vẫn qua quyền của chủ công ty/admin.</p>'
        f'{system_error}'
        f'</section>')
    return layout(company["name"], f"""
<a class="breadcrumb" href="/">← Tất cả công ty</a>
<header class="studio-header">
<div><h1>{h(company["name"])}</h1>
<p class="muted">{len(departments)} phòng ban · {total_roles} vai trò</p></div>
<details class="new-department">
<summary>Thêm phòng ban</summary>
<form method="post" action="/companies/{company_id}/departments" class="stack">
{csrf_input(csrf)}
<label>Tên phòng ban<input name="name" maxlength="100" required></label>
<label>Trách nhiệm<textarea name="responsibilities" maxlength="1200" rows="3" required></textarea></label>
<button>Thêm phòng ban</button>
</form>
</details>
</header>
<nav class="studio-actions" aria-label="Quản lý studio">
{f'<a href="/companies/{company_id}/studio">🎬 Kế hoạch phim · Liêm Movie</a>' if company['studio_profile'] else f'<a href="/companies/{company_id}/workflow">▦ Workflow custom</a>'}
{f'<a href="/companies/{company_id}/iso#iso-company-builds">📐 Bàn với Liêm ISO để xây công ty</a>' if company['template'] == 'empty' else ''}
<a href="/companies/{company_id}/office-layout">▤ Bố trí văn phòng</a>
<a href="/companies/{company_id}/settings">⚙ Model &amp; nhân sự</a>
<a href="/companies/{company_id}/skills">📚 Skill phòng ban</a>
<a href="/companies/{company_id}/guardrails">🛡 Liêm IT · Guardrail</a>
<a href="/companies/{company_id}/settings#delete-company">🗑 Xóa công ty</a>
<a href="/companies/{company_id}/insights">◫ Báo cáo &amp; token</a>
</nav>
{error_message(message)}
{convert}
{governance_status}
{custom_status}
<section class="office-section" aria-label="Văn phòng Liêm\'s 3D">
{f'<p class="muted" style="padding:12px 20px">Đang xem trước bản nháp bố trí. <a href="/companies/{company_id}">Xem bản đã xuất bản</a></p>' if preview else ''}
<div class="office-stage" id="neo-office" data-company="{company_id}" data-csrf="{h(csrf)}" data-scene-url="/companies/{company_id}/scene.json{'?draft=1' if preview else ''}">
<div class="office-loading" role="status">Đang dựng văn phòng 3D…</div>
<div class="office-hud" aria-label="Điều khiển văn phòng 3D">
<div class="office-hud-heading"><span class="eyebrow">Liêm\'s WORLD · MÔ PHỎNG</span><strong>Văn phòng 3D</strong></div>
<div class="office-stats" aria-label="Thống kê nhân sự"><span><b data-office-count="staff">{len(agents)}</b> nhân sự</span><span><b data-office-count="busy">{active_count}</b> có việc</span><span><b data-office-count="idle">{len(agents)-active_count}</b> rảnh</span></div>
<div class="office-toolbar" aria-label="Công cụ văn phòng"><button type="button" data-open-work-results="all">📋 Kết quả phòng ban</button><button type="button" data-office-tab="world" aria-controls="office-dock" aria-expanded="false">☰ Thông tin</button><button type="button" data-office-tab="talk" aria-controls="office-dock" aria-expanded="false">💬 Liêm\'s nói</button><button type="button" data-office-tab="mail" aria-controls="office-dock" aria-expanded="false">✉ Mailbox <span id="office-mail-count"></span></button><button type="button" data-office-tab="market" aria-controls="office-dock" aria-expanded="false">🪙 Liem Coin</button><button type="button" data-office-tab="bumper" aria-controls="office-dock" aria-expanded="false">🚙 Xe điện đụng</button><button type="button" data-office-tab="schedule" aria-controls="office-dock" aria-expanded="false">🗓 Việc định kỳ</button></div><button type="button" class="office-fullscreen-button" id="office-fullscreen" aria-label="Mở toàn màn hình văn phòng 3D" aria-pressed="false">⛶ Toàn màn hình</button>
<span class="office-fullscreen-status" id="office-fullscreen-status" role="status" aria-live="polite"></span>
</div>
<aside class="office-dock" id="office-dock" aria-label="Thông tin văn phòng" hidden><div class="office-dock-head"><strong id="office-dock-title">Thông tin</strong><button type="button" id="office-dock-close" aria-label="Đóng bảng thông tin">✕</button></div>
<div data-office-panel="world" class="office-panel"><p>Trạng thái lấy từ danh sách việc. Nhân sự rảnh ghé các khu sinh hoạt theo nhu cầu. Khi đói và thiếu xu, họ tới ngân hàng rồi mua bữa ăn.</p><div class="place-strip" aria-label="Khu sinh hoạt"><span>🧋 Quán trà sữa</span><span>🍜 Quán bún riêu</span><span>🍲 Quán hủ tiếu</span><span>🎮 Khu vui chơi</span><span>🏦 Ngân hàng</span></div><p class="nameplate-legend">Bảng tên: <span class="rank rank-1">B1</span> mới · <span class="rank rank-2">B2</span> có kinh nghiệm · <span class="rank rank-3">B3</span> chuyên gia · <span class="rank rank-4">B4</span> dẫn dắt. Chấm màu: <span class="mood-dot happy"></span> vui · <span class="mood-dot normal"></span> bình thường · <span class="mood-dot hungry"></span> đói · <span class="mood-dot sad"></span> buồn.</p></div>
<div data-office-panel="talk" hidden class="office-panel office-talk"><h3>💬 Liêm\'s đang nói</h3><div class="office-talk-list" id="office-talk-list"><span>Model nội bộ đang chuẩn bị lời thoại…</span></div></div>
<div data-office-panel="mail" hidden class="office-panel office-mail-panel"><h3>✉ Mailbox của chủ công ty</h3><div class="mailbox-tools"><button type="button" class="active" data-mail-filter="all">Tất cả</button><button type="button" data-mail-filter="unread">Chưa đọc</button><button type="button" data-mail-filter="replied">Đã trả lời</button><input id="office-mail-search" type="search" placeholder="Tìm theo người gửi hoặc tiêu đề" aria-label="Tìm thư"><button type="button" id="office-mail-refresh" aria-label="Làm mới hộp thư">↻</button></div><div class="mailbox-layout"><div id="office-mail-list" class="office-mail-list" aria-label="Hộp thư đến" role="list">Đang tải thư…</div><div id="office-mail-detail" class="office-mail-detail" aria-live="polite">Chọn thư để xem và trả lời.</div></div></div>
<div data-office-panel="market" hidden class="office-panel society-panel"><h3>🪙 Dòng tiền Liem Coin</h3><p class="muted">Xu mô phỏng trong văn phòng. Lương phát sinh khi bạn duyệt việc; mua hàng chuyển xu sang quán, quán trả chi phí về hệ thống.</p><button type="button" id="society-refresh" class="small-button">↻ Cập nhật</button><p id="society-status" role="status"></p><div id="society-finance"></div><h3>🏪 Các quán đang kinh doanh</h3><div id="society-shops" class="society-shops"></div><h3>💬 Trải nghiệm gần đây</h3><div id="society-receipts"></div><details><summary>Quy tắc kinh tế</summary><p>Lương 30/40/50/60 xu theo bậc. Mỗi việc được duyệt dùng tối đa 25% lương trả nợ. Hạn mức vay 2–5 lần lương theo thâm niên; lãi 0,6% mỗi 30 ngày. Quán trả 35% doanh thu (làm tròn lên) cho vận hành; giữ phần còn lại để cải tiến hoặc mở món mới. Dư nợ được theo dõi riêng, không cộng lần nữa vào tổng xu.</p></details></div>
<div data-office-panel="bumper" hidden class="office-panel bumper-panel"><h3>🚙 Xe điện đụng</h3><p class="bumper-price" data-bumper-price></p><button type="button" data-bumper-focus class="secondary-button">⌖ Xem sân chơi</button><div data-bumper-riders class="bumper-seats" aria-label="Trạng thái các xe"></div><h4>🎟 Hàng chờ</h4><ol data-bumper-queue class="bumper-queue"></ol><form class="stack"><label>Mời nhân viên rảnh<select name="agent_id" required aria-label="Nhân viên đi chơi"></select></label><button type="submit">Mời tới quầy vé</button></form><p role="status" aria-live="polite"></p><p class="muted">Tự chơi khi rảnh, đã có việc được duyệt, đủ xu và cần thư giãn. Ưu tiên ăn khi đói. Giá vé có giảm giá/phúc lợi; trừ xu khi lên xe. Nhận việc mới sẽ rời sân, vé đã dùng không hoàn lại. Hoàn tất lượt mới nhận hiệu quả tinh thần.</p></div>
<div data-office-panel="schedule" hidden class="office-panel society-panel"><h3>🗓 Công việc định kỳ</h3><p class="muted">Giờ Việt Nam (UTC+7). Lịch tự chạy khi worker hoạt động, kể cả khi bạn đóng trình duyệt.</p><form id="office-schedule-form" class="stack"><input type="hidden" name="id"><label>Tên lịch<input name="title" maxlength="180" required placeholder="Ví dụ: Đề xuất ý tưởng phim mỗi sáng"></label><div class="society-form-grid"><label>Loại việc<select name="kind"><option value="work">Giao việc cho nhân viên</option><option value="finance">Báo cáo dòng tiền vào Mailbox</option></select></label><label>Người phụ trách<select name="agent_id"><option value="">Chọn nhân viên</option>{''.join(f'<option value="{h(a["id"])}">{h(a["name"])} · {h(a["role_title"])}</option>' for a in agents)}</select></label></div><label>Nội dung giao việc<textarea name="brief" maxlength="6000" rows="3" placeholder="Nêu đầu ra bạn muốn nhận"></textarea></label><div class="society-form-grid"><label>Lặp lại<select name="cadence"><option value="daily">Mỗi ngày</option><option value="interval">Theo khoảng thời gian</option></select></label><label id="schedule-time-label">Giờ chạy<input name="local_time" type="time" value="09:00" required></label><label id="schedule-interval-label" hidden>Số phút<input name="interval_minutes" type="number" min="15" max="43200" value="60" required></label></div><p class="muted">Việc chuyên môn dùng model của phòng ban. Nếu người nhận còn việc hoặc bản nháp chờ duyệt, lượt đó sẽ bỏ qua. Mỗi lần tạo kết quả vẫn cần bạn kiểm duyệt trước khi trả lương.</p><div class="society-actions"><button>Lưu lịch</button><button type="button" class="secondary-button" id="schedule-reset">Tạo lịch mới</button></div><p id="schedule-status" role="status"></p></form><h3>Lịch đã lưu</h3><div id="society-schedules"></div><h3>Lịch sử chạy</h3><div id="society-runs"></div></div>
</aside>
<div class="office-hint">Kéo để xoay · Cuộn để phóng to · Chọn nhân vật để trò chuyện · Chọn tên phòng để gọi quản lý về bàn</div>
<dialog class="office-results-dialog" id="office-results-dialog" aria-labelledby="office-results-title">
<div class="office-results-head"><h2 id="office-results-title">Công việc &amp; kết quả phòng ban</h2><button type="button" data-results-close aria-label="Đóng kết quả">Đóng</button></div>
<div class="project-tabs" data-results-projects role="tablist" aria-label="Dự án"></div>
<div class="office-results-select"><label>Phòng ban<select data-results-department></select></label><label>Công việc<select data-results-jobs></select></label><button type="button" data-results-refresh>Làm mới</button></div>
<p class="office-results-status" data-results-status role="status"></p><div class="office-results-content" data-results-content></div></dialog>
<dialog class="agent-dialog" id="office-agent-dialog" aria-labelledby="agent-dialog-title"><div class="agent-dialog-head"><div><span class="eyebrow">TRÒ CHUYỆN VỚI Liêm\'s</span><h2 id="agent-dialog-title"></h2><p id="agent-dialog-detail" class="muted"></p></div><button type="button" id="agent-dialog-close" class="secondary-button">Đóng</button></div>
<button type="button" id="agent-camera-follow" class="secondary-button" title="Đóng trò chuyện và di chuyển camera theo nhân viên">◎ Theo dõi</button>
<div id="agent-dialog-wallet" class="agent-dialog-wallet"></div>
<section class="agent-work" aria-labelledby="agent-work-heading"><h3 id="agent-work-heading"><button type="button" class="secondary-button" data-open-work-results="agent" title="Xem và duyệt kết quả phòng ban">📋 Công việc &amp; kết quả ↗</button></h3><p id="agent-work-activity" role="status"></p><div id="agent-work-list"></div></section>
<details class="agent-profile" name="agent-detail-section" open><summary>Hồ sơ năng lực &amp; đời sống</summary>
<p id="agent-profile-competence"></p><p id="agent-profile-models" class="muted"></p>
<a id="agent-profile-skill" href="/companies/{company_id}/skills">📚 Xem / chỉnh sửa skill phòng ban</a>
<div class="agent-profile-metrics" aria-label="Chỉ số sức khỏe và cảm xúc">
<div class="agent-vital" title="Sức khỏe mô phỏng"><span aria-hidden="true">❤️</span><progress id="agent-profile-health-bar" aria-label="Sức khỏe mô phỏng" max="100"></progress></div>
<div class="agent-vital" title="Mức đói"><span aria-hidden="true">🍽️</span><progress id="agent-profile-hunger-bar" aria-label="Mức đói" max="100"></progress></div>
<div class="agent-vital" title="Cảm xúc"><span id="agent-profile-mood-icon" aria-hidden="true">😐</span><progress id="agent-profile-mood-bar" aria-label="Cảm xúc" max="100"></progress></div>
</div>
<p class="agent-profile-finance">🪙 Đã kiếm <b id="agent-profile-earned"></b> · 🏦 Nợ <b id="agent-profile-debt"></b></p>
<p id="agent-profile-performance" class="muted"></p>
<p><strong>Dự định:</strong> <span id="agent-profile-plan"></span></p>
<p><strong>Mong ước:</strong> <span id="agent-profile-wish"></span></p>
</details>
<details class="agent-memory" name="agent-detail-section"><summary>🧠 Tính cách &amp; nhật ký</summary>
<form id="agent-personality-form" class="stack">
<label>Tên nhân viên<input name="name" maxlength="80" required></label>
<label>Tính cách<input name="personality" maxlength="240" required></label>
<label>Sở thích<input name="interests" maxlength="240" required></label>
<label>Cách nói chuyện<input name="speaking_style" maxlength="240" required></label>
<label>Mong ước<input name="wish" maxlength="240" required></label>
<div class="society-form-grid"><label>Hướng ngoại (0–100)<input type="number" min="0" max="100" name="sociability" required></label><label>Tò mò (0–100)<input type="number" min="0" max="100" name="curiosity" required></label><label>Tiết kiệm (0–100)<input type="number" min="0" max="100" name="frugality" required></label><label>Kiên nhẫn (0–100)<input type="number" min="0" max="100" name="patience" required></label></div><label>Nơi yêu thích<select name="favorite_place"><option value="0">Quán trà sữa</option><option value="1">Bún riêu</option><option value="2">Hủ tiếu</option><option value="3">Khu vui chơi</option></select></label>
<button class="secondary-button">Lưu hồ sơ</button><button type="button" id="agent-randomize-profile" class="secondary-button">🎲 Tạo tính cách ngẫu nhiên</button></form>
<div class="agent-journal-tools"><label>Nhật ký ngày<input type="date" id="agent-journal-date"></label><button type="button" id="agent-journal-refresh" class="secondary-button">↻ Làm mới</button></div>
<p class="muted">Giờ Việt Nam · 💭 Suy nghĩ là lời tự thoại, chưa phải hành động đã thực hiện.</p>
<div id="agent-journal-summary" class="agent-journal-summary"></div><ol id="agent-journal-list" class="agent-journal-list"></ol>
<p id="agent-memory-status" role="status"></p></details>
<details class="agent-appearance" name="agent-detail-section"><summary>🧍 Đổi mẫu nhân vật 3D</summary>
<form id="agent-asset-upload" class="stack"><label>Tải mẫu mới (.glb, tối đa 25 MB)<input type="file" name="asset" accept=".glb,model/gltf-binary" required></label><button type="submit" class="secondary-button">Tải lên thư viện</button></form>
<form id="agent-asset-form" class="stack"><label>Mẫu nhân vật<select name="asset_id" id="agent-asset-select"><option value="">Mẫu mặc định</option></select></label><label>Áp dụng cho<select name="scope"><option value="agent">Nhân viên này</option><option value="department">Cả phòng ban</option></select></label><button type="submit">Áp dụng mẫu</button></form>
<form id="agent-animation-form" class="stack" hidden><strong>Gán animation cho hoạt động</strong><p id="agent-animation-clips" class="muted"></p><div id="agent-animation-fields" class="society-form-grid"></div><button type="submit" class="secondary-button">Lưu cách gán animation</button></form>
<p class="muted">Dùng GLB có texture nhúng. Animation và biểu cảm sẽ dùng theo các clip/morph có trong file. Mẫu không có animation vẫn di chuyển được.</p><p id="agent-asset-status" role="status" aria-live="polite"></p>
</details><div class="agent-chat-tools"><strong>💬 Hội thoại đã lưu</strong><button type="button" id="agent-chat-older" class="secondary-button" hidden>Xem tin nhắn cũ hơn</button><button type="button" id="agent-chat-refresh" class="secondary-button" aria-label="Tải lại hội thoại">↻</button></div><div id="agent-chat-log" class="agent-chat-log" role="log" aria-live="polite"></div><form id="agent-chat-form" class="agent-chat-form"><label>Trò chuyện hoặc giao việc<textarea name="message" maxlength="2000" rows="2" placeholder="Ví dụ: Viết giúp tôi kịch bản 1 phút theo ý tưởng mình vừa trao đổi…" required></textarea></label><button>Gửi tin nhắn</button></form><form id="agent-task-form" class="agent-task-form"><label>Giao việc cho nhân vật<input name="title" maxlength="180" placeholder="Ví dụ: Viết bản tóm tắt cảnh mở đầu" required></label><button class="secondary-button">Giao việc</button></form><p id="agent-dialog-status" role="status"></p></dialog>
</div>
</section>
<div class="office-data-grid">
<section class="panel" id="team"><div class="section-heading"><h2>Nhân sự Liêm\'s <span class="count">{len(agents)}</span></h2></div>
<p class="muted">Mỗi nhân vật gắn với một vai trò trong công ty.</p>
<div class="person-list">{roster or '<p class="muted">Chưa có nhân sự Liêm\'s.</p>'}</div>
{seed_action}{add_agent}
</section>
<section class="panel" id="tasks"><h2>Công việc <span class="count">{len(tasks)}</span></h2>
<p class="muted">Hoàn tất việc để nhân vật rời bàn và đi nghỉ.</p>
{add_task}<div class="task-list">{task_cards or '<p class="muted">Chưa có công việc nào.</p>'}</div>
</section>
</div>
<h2 class="organization-title">Phòng ban &amp; vai trò</h2>
<section class="org-grid" aria-label="Cơ cấu tổ chức">
{''.join(cards) or '<p class="muted empty">Thêm phòng ban đầu tiên để bắt đầu xây cơ cấu tổ chức.</p>'}
</section>
""", workspace_nav(user, companies, csrf, selected=company["id"]), '<script src="/static/studio-answers.js" defer></script><script type="module" src="/static/office.js"></script>')


def office_layout_page(user, companies, company, departments, plan, csrf):
    company_id = h(company["id"])
    data = json.dumps({"draft": plan["draft"], "revision": plan["revision"],
                       "published_revision": plan["published_revision"],
                       "departments": [{"id": department["id"], "name": department["name"]}
                                       for department, _ in departments]}, ensure_ascii=False).replace("<", "\\u003c")
    return layout("Bố trí văn phòng", f"""
<a class="breadcrumb" href="/companies/{company_id}">← {h(company['name'])}</a>
<header><h1>Bố trí văn phòng</h1><p class="muted">Kéo phòng và vật thể trên mặt bằng. Lưu bản nháp, xem trước rồi xuất bản cho mọi người trong công ty.</p></header>
<div class="panel office-editor-shell" id="office-editor" data-company="{company_id}" data-csrf="{h(csrf)}">
<div class="office-editor-toolbar">
<button type="button" data-editor-add="desk">+ Bàn</button>
<button type="button" data-editor-add="chair">+ Ghế</button>
<button type="button" data-editor-add="screen">+ Màn hình</button>
<button type="button" data-editor-add="reel">+ Cuộn phim</button>
<button type="button" data-editor-add="sign">+ Biển</button>
<button type="button" data-editor-action="rotate">Xoay 90°</button>
<button type="button" data-editor-action="delete">Xóa vật thể</button>
<button type="button" data-editor-action="undo">Hoàn tác</button>
<button type="button" data-editor-action="redo">Làm lại</button>
</div>
<div class="office-editor-canvas-wrap"><canvas id="office-editor-canvas" width="920" height="660" aria-label="Mặt bằng văn phòng kéo thả"></canvas></div>
<div class="office-editor-toolbar"><button type="button" data-editor-action="save">Lưu nháp</button>
<button type="button" data-editor-action="publish">Xuất bản vào 3D</button>
<a href="/companies/{company_id}?layout_preview=1">Xem trước 3D ↗</a>
<span id="office-editor-status" role="status">Bản đã xuất bản: revision {plan['published_revision']}</span></div>
<p class="muted">Các phòng ban luôn hiện diện; vật thể có thể xoay hoặc xóa. Kéo theo lưới 0,5 đơn vị. Vị trí công bố được dùng chung với cảnh 3D.</p>
</div>
<script type="application/json" id="office-editor-data">{data}</script>
""", workspace_nav(user, companies, csrf, selected=company["id"]),
                  '<script type="module" src="/static/office-editor.js"></script>')
