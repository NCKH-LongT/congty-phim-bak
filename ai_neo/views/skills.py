"""Editable department skills, director settings, review diffs and history."""

import difflib
from html import escape as h
from .layout import layout, csrf_input, workspace_nav

STATES = {'queued':'Đang chờ worker', 'running':'Phó giám đốc đang phân tích', 'received':'Đã nhận, đang kiểm tra',
          'draft':'Đề xuất chờ bạn duyệt', 'conflict':'Bản gốc đã thay đổi · cần hợp nhất', 'applied':'Đã áp dụng',
          'dismissed':'Đã đóng', 'blocked':'Chưa đủ điều kiện', 'error':'Chưa hoàn tất', 'uncertain':'Lượt cũ chưa rõ kết quả'}


def request_card(base, department, request, csrf):
    forms = ''
    if request['status'] in ('draft', 'conflict'):
        diff = '\n'.join(difflib.unified_diff(department['content'].splitlines(), request['proposed_content'].splitlines(),
                                             fromfile=f"Đang dùng v{department['version']}", tofile='Bản đề xuất', lineterm=''))
        forms = f'''<details open><summary>Thay đổi đề xuất</summary><pre>{h(diff or 'Nội dung không thay đổi.')}</pre>
<label>Toàn bộ bản đề xuất<textarea readonly rows="10">{h(request['proposed_content'])}</textarea></label></details>'''
    if request['status'] in ('draft', 'conflict', 'queued'):
        approve = '<button name="decision" value="accept">Duyệt và áp dụng</button>' if request['status'] == 'draft' and request['base_version'] == department['version'] else ''
        forms += f'''<form method="post" action="{base}/requests/{request['id']}/decision">{csrf_input(csrf)}
{approve}<button class="secondary-button" name="decision" value="dismiss">Đóng đề xuất</button></form>'''
    if request['status'] == 'conflict' or request['status'] == 'draft' and request['base_version'] != department['version']:
        forms += '<p>Skill đã đổi trong lúc phân tích. Sao chép phần phù hợp vào ô chỉnh sửa, lưu rồi đóng đề xuất này.</p>'
    cost = f"${request['actual_usd']:.6f} theo token báo cáo" if request['actual_usd'] is not None else f"Giữ chỗ ${request['reserved_usd']:.6f} · chưa xác minh phí"
    if request['model_name'] == 'Liêm ISO':
        cost = 'Phí model được ghi trong lượt chat với Liêm ISO.'
    return f'''<article class="panel"><strong>{h(STATES[request['status']])}</strong>
<small>v{request['base_version']} · {h(request['created_at'])} UTC · {h(request['model_name'] or 'Model theo cấu hình khi chạy')}</small>
<p>{h(request['instruction'])}</p><p>{h(request['summary'])}</p>
{f'<p class="error">{h(request["error_text"])}</p>' if request['error_text'] else ''}
<small>{h(cost)}</small>{forms}</article>'''


def skills_page(user, companies, company, models, agents, data, csrf):
    base = f'/companies/{company["id"]}/skills'
    settings = data['settings']
    model_options = '<option value="">Chưa chọn model</option>' + ''.join(
        f'<option value="{m["id"]}"{" selected" if m["id"] == settings["model_id"] else ""}>{h(m["name"])} · {h(m["model_name"])}</option>'
        for m in models if m['modality'] == 'text' and dict(m).get('enabled',1))
    agents_options = ''.join(
        f'<option value="{a["id"]}" selected>{h(a["name"])} · {h(a["role_title"])}</option>'
        for a in agents if a['status'] == 'active' and a['system_key'] == 'liem_deputy')
    cards = []
    for d in data['departments']:
        action = f'{base}/{d["department_id"]}'
        history = ''.join(f'''<details><summary>v{v['version']} · {h(v['author'])} · {h(v['created_at'])} UTC</summary>
<p>{h(v['reason'])}</p><pre>{h(v['content'])}</pre>
<form method="post" action="{action}/save">{csrf_input(csrf)}<input type="hidden" name="version" value="{d['version']}">
<input type="hidden" name="restore_version" value="{v['version']}"><button class="secondary-button">Khôi phục nội dung v{v['version']} thành phiên bản mới</button></form></details>'''
            for v in d['history'])
        archive=''.join(f'<details><summary>Prompt gốc đã hợp nhất vào v{a["skill_version"]} · {h(a["created_at"])}</summary><pre>{h(a["content"])}</pre></details>' for a in d.get('prompt_archive',[]))
        history+=archive
        requests = ''.join(request_card(base, d, r, csrf) for r in d['requests'])
        uncertain = any(r['status'] == 'uncertain' for r in d['requests'])
        warning = '<label><input type="checkbox" name="acknowledge" value="1"> Tôi hiểu lượt cũ có thể đã tính phí; yêu cầu mới có thể tính phí thêm.</label>' if uncertain else ''
        cards.append(f'''<section class="panel settings-section" id="{d['department_id']}"><h2>{h(d['name'])} <small>v{d['version']}</small></h2>
<p>Nhân viên trong phòng dùng chung skill này, áp dụng đúng vai trò; hướng dẫn cũ được hợp nhất vào skill. Bản mới áp dụng từ lượt xử lý tiếp theo.</p>
<details><summary>Xem / chỉnh sửa skill</summary><form method="post" action="{action}/save" class="stack">{csrf_input(csrf)}
<input type="hidden" name="version" value="{d['version']}"><label>Skill chuyên môn (Markdown)<textarea name="content" rows="18" minlength="40" maxlength="12000" required>{h(d['content'])}</textarea></label>
<label>Lý do thay đổi<input name="reason" maxlength="1000" placeholder="Ví dụ: thêm kiểm tra liên tục giữa các shot"></label><button>Lưu phiên bản mới</button></form></details>
<details><summary>Nhờ phó giám đốc cải tiến</summary><form method="post" action="{action}/improve" class="stack">{csrf_input(csrf)}
<input type="hidden" name="version" value="{d['version']}"><label>Mục tiêu hoặc góp ý<textarea name="instruction" rows="3" minlength="5" maxlength="3000" placeholder="Ví dụ: bổ sung checklist tránh đổi trang phục nhân vật giữa các cảnh" required></textarea></label>
{warning}<button>Giao phó giám đốc cải tiến</button></form></details>
<details><summary>Lịch sử phiên bản ({len(d['history'])})</summary>{history}</details>
<details{' open' if any(r['status'] in ('queued','running','draft','conflict') for r in d['requests']) else ''}><summary>Yêu cầu cải tiến gần đây</summary>{requests or '<p>Chưa có yêu cầu.</p>'}</details></section>''')
    system_cards = ''.join(
        f'<section class="panel system-skill-note" id="{h(d["department_id"])}"><h2>{h(d["name"])} · bản chung v{d["version"]}</h2>'
        '<p>Admin quản lý skill này cho mọi công ty. Agent và chủ công ty không tự sửa hoặc nâng cấp skill hệ thống.</p>'
        + (f'<p><a href="/admin/system-skills#{h(d["system_key"])}">Quản lý bản chung</a></p>' if user['role']=='admin' else '')
        + f'<details><summary>Xem skill hệ thống</summary><pre>{h(d["content"])}</pre></details>'
        + '<details><summary>Lịch sử tại công ty</summary>'
        + ''.join(f'<details><summary>v{v["version"]} · {h(v["created_at"])}</summary>'
                  f'<p>{h(v["reason"])}</p><pre>{h(v["content"])}</pre></details>' for v in d.get('history',[]))
        + '</details></section>'
        for d in data.get('system_skills', []))
    agent_cards = []
    for agent in data.get('agent_skills',[]):
        action = f'{base}/agents/{h(agent["agent_id"])}'
        history = ''.join(f'<details><summary>v{v["version"]} · {h(v["author"])}</summary>'
                          f'<p>{h(v["reason"])}</p><pre>{h(v["content"])}</pre>'
                          f'<form method="post" action="{action}/save">{csrf_input(csrf)}'
                          f'<input type="hidden" name="version" value="{agent["version"]}">'
                          f'<input type="hidden" name="restore_version" value="{v["version"]}">'
                          f'<button>Khôi phục v{v["version"]}</button></form></details>'
                          for v in agent['history'])
        requests = ''.join(request_card(base,agent,item,csrf) for item in agent['requests'])
        agent_cards.append(f'''<section class="panel settings-section" id="{h(agent['agent_id'])}">
<h2>{h(agent['name'])} · skill riêng v{agent['version']}</h2>
<p>Skill cá nhân chỉ áp dụng cho lượt mới của nhân sự này; bản đang chạy giữ snapshot cũ.</p>
<details><summary>Xem / chỉnh sửa</summary><form method="post" action="{action}/save" class="stack">{csrf_input(csrf)}
<input type="hidden" name="version" value="{agent['version']}">
<label>Nội dung<textarea name="content" rows="12" minlength="40" maxlength="12000" required>{h(agent['content'])}</textarea></label>
<label>Lý do<input name="reason" maxlength="1000"></label><button>Lưu bản mới</button></form></details>
<details><summary>Nhờ phó giám đốc cải tiến theo lỗi của {h(agent['name'])}</summary>
<form method="post" action="{action}/improve" class="stack">{csrf_input(csrf)}
<input type="hidden" name="version" value="{agent['version']}">
<label>Mục tiêu<textarea name="instruction" minlength="5" maxlength="3000" required></textarea></label>
<button>Gửi đề xuất</button></form></details>
<details><summary>Lịch sử ({len(agent['history'])} bản)</summary>{history}</details>
<details{' open' if any(r['status'] in ('queued','running','draft','conflict') for r in agent['requests']) else ''}>
<summary>Đề xuất gần đây</summary>{requests or '<p>Chưa có đề xuất.</p>'}</details></section>''')
    body = f'''<a class="breadcrumb" href="/companies/{company['id']}/settings">← Model &amp; nhân sự</a>
<header><h1>Skill phòng ban</h1><p>Quy trình, tiêu chí chất lượng và cách bàn giao có phiên bản. Tính cách và sở thích vẫn thuộc hồ sơ từng nhân viên.</p></header>
<section class="panel settings-section"><h2>Phó giám đốc cải tiến năng lực</h2>
<p>Chọn model văn bản có năng lực phân tích tốt từ các kết nối của công ty. Model này chỉ dùng khi cải tiến skill; công việc thông thường vẫn dùng model phòng ban, trò chuyện đời sống vẫn dùng model local/free.</p>
<form method="post" action="{base}/director" class="stack">{csrf_input(csrf)}
<label>Nhân viên phụ trách vai trò phó giám đốc cải tiến<select name="agent_id">{agents_options}</select></label>
<label>Model riêng cho phó giám đốc<select name="model_id">{model_options}</select></label>
<label>Ngân sách cải tiến mỗi ngày (USD, ngày UTC)<input type="number" name="budget" min="0" max="1000" step="0.01" value="{settings['daily_budget_usd']}" required></label>
<small>Đã dùng / giữ chỗ hôm nay: ${data['spent']:.6f}. 0 USD chỉ cho phép model đã xác nhận miễn phí hoặc local.</small>
<label><input type="checkbox" name="auto_improve" value="1"{' checked' if settings['auto_improve'] else ''}> Chỉ phân tích skill đã dùng khi có kết quả bị từ chối, góp ý lặp lại hoặc hỏi khách nhiều lần; tối đa một lượt mỗi phòng mỗi ngày</label>
<p>Phó giám đốc chỉ soạn đề xuất khi có lỗi chất lượng của việc đã dùng skill; chủ công ty duyệt trước khi áp dụng.</p>
<button>Lưu cấu hình phó giám đốc</button></form>
<p>Skill không cấp thêm quyền gọi công cụ, duyệt nội dung hay tăng ngân sách. Mỗi lượt cải tiến được ghi token và chi phí; lỗi chưa rõ kết quả sẽ không tự gọi lại.</p></section>
<nav aria-label="Phòng ban">{' · '.join(f'<a href="#{d["department_id"]}">{h(d["name"])}</a>' for d in data['departments'])}</nav>
{''.join(cards)}<h2>Skill riêng từng nhân sự</h2>{''.join(agent_cards) or '<p>Chưa có nhân sự chuyên môn.</p>'}{system_cards}'''
    return layout('Skill phòng ban', f'<div class="skills-page">{body}</div>',
                  workspace_nav(user, companies, csrf, selected=company['id']), live=True)
