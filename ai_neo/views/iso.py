"""Company workflow revisions, approval controls and execution receipts."""

from html import escape as h
import json
from uuid import uuid4

from .layout import layout, workspace_nav, csrf_input
from ai_neo.studio_pipeline.contracts import NODE_MAP


def release_panel(company, flow, csrf, management, slots, is_admin):
    rows, runs, events, logs = management
    by_slot = {s["id"]:s for s in slots}
    labels = {
        "simulate": "Mô phỏng",
        "approve": "Duyệt bản này",
        "reject": "Từ chối",
        "publish": "Phát hành lên n8n",
        "pause": "Dừng nhận kế hoạch mới",
        "resume": "Mở lại",
        "inspect": "Đối chiếu graph n8n",
        "import": "Soạn bản nháp từ ghi chú trong editor",
        "repair": "Khôi phục graph candidate theo bản đã duyệt",
        "close": "Đóng đợt phát hành nếu n8n chưa có workflow",
        "reconcile": "Đối soát đợt phát hành",
        "rollback": "Khôi phục revision",
    }
    controls = {
        "validated": ["simulate", "reject"],
        "awaiting_approval": ["approve", "reject"],
        "approved": ["publish", "reject"],
        "failed": ["publish"],
        "uncertain": ["reconcile", "repair", "close"],
        "retained": ["inspect", "rollback"],
        "active": ["inspect", "import", "resume" if flow["admission_state"] == "paused" else "pause"],
    }
    cards = []
    for row in rows:
        rev, fingerprint, phase = h(row["revision_id"]), h(row["spec_hash"]), h(row["phase"])
        forms = []
        for op in controls.get(phase, []):
            if op == "publish" and not flow["pilot_enabled"]:
                help_text = (
                    f'<a href="/admin/n8n/{company}#iso-pilot">Bật quyền phát hành cho công ty trong Quản trị n8n</a>'
                    if is_admin else "Liên hệ quản trị viên để bật quyền phát hành n8n cho công ty."
                )
                forms.append(f"<p>Bản này đã được duyệt. {help_text}</p>")
                continue
            if (op == "close" and row["remote_id"]) or (op == "repair" and not row["remote_id"]):
                continue
            reason = (
                '<label>Lý do <input required name="reason" maxlength="500"></label>'
                if op in ("rollback", "close")
                else ""
            )
            forms.append(
                f'<form method="post" action="/companies/{company}/iso/{rev}/{op}">{csrf_input(csrf)}'
                f'<input type="hidden" name="hash" value="{fingerprint}"><input type="hidden" name="epoch" value="{flow["row_version"]}">'
                f"{reason}<button>{labels[op]}</button></form>"
            )
        diff = "".join(
            f"<li>{h(key)} · {h(field)}: {h(str(old))} → {h(str(new))}</li>"
            for key, field, old, new in row["diff"]
        )
        waves = " → ".join(" + ".join(wave) for wave in row["waves"])
        steps = json.loads(row["spec_json"])["steps"]
        handoffs = []
        for step in steps:
            slot = by_slot.get(step["role_slot_id"])
            department = slot["department_name"] if slot else "Vị trí lưu trữ"
            title = NODE_MAP[step["step_key"]][1]
            role = slot["role_title"] if slot else "—"
            assignee = slot["assignee_name"] if slot else None
            fallback = by_slot.get(step.get('fallback_role_slot_id'))
            fallback_label = ((fallback['assignee_name'] or 'Chờ phân công') + ' · ' + fallback['role_title']) if fallback else '—'
            category_slots = step.get('category_role_slots', {})
            if category_slots:
                def category_label(key):
                    item = by_slot.get(category_slots.get(key))
                    return (item['assignee_name'] or item['role_title']) if item else 'Chưa phân công'
                assignee = f"Sản phẩm: {category_label('product')}; Tin tức: {category_label('news')}"
            handoffs.append(
                f'<tr><th scope="row">{h(title)}</th><td>{h(department)}</td>'
                f'<td>{h(role)}</td><td>{h(assignee or "Chờ phân công")}'
                + (f'<br><small>Dự phòng: {h(fallback_label)}</small>' if fallback else '') + '</td></tr>'
            )
        gates = "".join(
            f"<li>{h(s['step_key'])} · chủ công ty duyệt trước khi bàn giao. "
            f"Từ chối trả lại vị trí vừa phụ trách, tối đa {s['max_rework']} lượt sửa.</li>"
            for s in steps
            if s["review"] == "owner"
        )
        cards.append(
            f"<article><h3>Revision {row['revision_no']} · {phase}</h3><p>{h(row['prompt_snapshot'])}</p>"
            f"<ul>{diff}{gates}</ul><details{' open' if not cards else ''}><summary>Phân công từng bước</summary>"
            '<div class="table-scroll"><table aria-label="Phân công từng bước"><thead><tr>'
            '<th>Bước</th><th>Phòng</th><th>Vị trí</th><th>Người phụ trách hiện tại</th></tr></thead>'
            f"<tbody>{''.join(handoffs)}</tbody></table></div></details>"
            f"<p>{h(waves)}</p><p>SHA-256 <code>{fingerprint}</code></p>"
            f"<p>Workflow n8n <code>{h(row['remote_id'] or 'Chưa cấp')}</code> {h(row['error'])}</p>{''.join(forms)}</article>"
        )

    def listing(items):
        return (
            "<ul>"
            + ("".join(f"<li>{h(item)}</li>" for item in items) or "<li>Chưa có dữ liệu.</li>")
            + "</ul>"
        )

    return (
        f'<section id="iso-releases" class="panel"><h2>Đề xuất và phát hành</h2>'
        + ("".join(cards) or "<p>Gửi yêu cầu sửa quy trình cho Liêm ISO để tạo đề xuất đầu tiên.</p>")
        + "<h3>Kế hoạch qua n8n</h3>"
        + listing(
            f"{r['title']} · {r['id']} · revision {r['revision_id']} · {r['done']}/11 · chờ phân công: {r['waiting'] or '—'} · Đã giao: {r['commands'] or '—'}"
            for r in runs
        )
        + "<h3>Sự kiện và biên nhận</h3>"
        + listing(
            f"{e['kind']} · {e['step_key'] or '—'} · {e['state']} · run {e['plan_id'] or 'smoke'} · event {e['id']} · execution {e['execution_id'] or '—'} {e['error']}"
            for e in events
        )
        + "<h3>Nhật ký quyết định</h3>"
        + listing(f"{a['created_at']} · {a['actor']} · {a['action']} · {a['detail']}" for a in logs)
        + "</section>"
    )


def iso_page(
    user,
    companies,
    company,
    workflow,
    revisions,
    slots,
    agent_id,
    csrf,
    assigned_model=None,
    management=((), (), (), ()),
    employees=(),
    company_builds=(),
    company_departments=(),
    custom_readiness=None,
    custom_runs=(),
):
    company_id = h(company["id"])

    def assignment(slot):
        choices = [
            a
            for a in employees
            if a["role_id"] == slot["role_id"] and a["status"] == "active" and not a["system_key"]
        ]
        if len(choices) < 2:
            return h(slot["assignee_name"] or "Chờ phân công")
        options = "".join(
            f'<option value="{h(a["id"])}" {"selected" if a["id"] == slot["assignee_id"] else ""}>{h(a["name"])}</option>'
            for a in choices
        )
        return (
            f'<form method="post" action="/companies/{company_id}/iso/{h(slot["id"])}/assign">{csrf_input(csrf)}'
            f'<input type="hidden" name="previous" value="{h(slot["assignee_id"] or "")}">'
            f'<select aria-label="Người giữ vị trí" name="employee">{options}</select><button>Phân công</button></form>'
        )

    assigned = "".join(
        f"<tr><td>{h(slot['department_name'])}</td><td>{h(slot['role_title'])}</td>"
        f"<td>{assignment(slot)}</td></tr>"
        for slot in slots
        if slot["stable_role_key"] != "iso.workflow_manager"
    )
    history = "".join(
        f"<li>Revision {revision['revision_no']} · {h(revision['state'])} · "
        f"{h(revision['created_at'])} · {h(revision['spec_hash'][:12])}</li>"
        for revision in revisions
    )
    active = next((r for r in revisions if r["id"] == workflow["active_revision_id"]), None)
    body = f"""<a class="breadcrumb" href="/companies/{company_id}">← {h(company["name"])}</a>
<header><span class="eyebrow">PHÒNG ISO</span><h1>Quy trình công ty</h1>
</header>
<section class="panel"><h2>Trạng thái</h2><p>Mã quy trình: <code>{h(workflow["workflow_id"])}</code></p>
<p>Runner: <strong>{h(workflow["execution_owner"])}</strong> · Nhận việc: <strong>{h(workflow["admission_state"])}</strong> · Revision áp dụng: <strong>{active["revision_no"] if active else "Chưa có"}</strong></p>
<p>Model văn bản cho công việc ISO: <strong>{h(assigned_model["name"]) if assigned_model else "Chưa gán"}</strong> · <a href="/companies/{company_id}/settings#departments">Gán model cho Phòng ISO →</a></p></section>
<section class="panel"><h2>Phân công theo vị trí</h2>
<div class="table-scroll"><table><thead><tr><th>Phòng</th><th>Vị trí</th><th>Người phụ trách</th></tr></thead>
<tbody>{assigned or '<tr><td colspan="3">Chưa có vị trí sản xuất.</td></tr>'}</tbody></table></div></section>
<section class="panel"><h2>Lịch sử revision</h2><ul>{history or "<li>Chưa có revision ISO.</li>"}</ul></section>"""
    if company["template"] == "empty":
        cards = []
        for plan in company_builds:
            spec = plan["spec"]
            departments_text = "".join(
                f'<li><strong>{h(d["name"])}</strong>: {h(d["responsibilities"])}'
                '<ul>' + ''.join(f'<li>{h(r["agent_name"])} · {h(r["title"])}: {h(r["responsibilities"])}'
                f'<details><summary>Skill nhân sự</summary><pre>{h(r["agent_skill"])}</pre></details></li>'
                for r in d["roles"]) + '</ul>'
                f'<details><summary>Skill phòng</summary><pre>{h(d["skill"])}</pre></details></li>'
                for d in spec["departments"])
            steps_text = ''.join(f'<li>{h(s["name"])} · {h(s["role_key"])} · '
                f'đầu vào: {h(s["input"])} · đầu ra: {h(s["output"])} · '
                f'sau: {h(", ".join(s["depends_on"]) or "bắt đầu")} · '
                f'{"chủ duyệt" if s["review"] else "tự chuyển"}</li>' for s in spec["steps"])
            connector_text = ''.join(f'<li>{h(c["name"])} · {h(c["purpose"])} · '
                f'cần: {h(c["needed_from_user"])}</li>' for c in spec["connectors"])
            actions = ''
            if plan["state"] == "draft":
                actions = ''.join(
                    f'<form method="post" action="/companies/{company_id}/iso/company-builds/{h(plan["id"])}/{op}">'
                    f'{csrf_input(csrf)}<input type="hidden" name="hash" value="{h(plan["spec_hash"])}">'
                    f'<button>{label}</button></form>' for op,label in
                    (("apply","Duyệt và tạo tổ chức"),("reject","Từ chối đề án")))
            if plan['state'] == 'applied':
                remote = plan.get('n8n_release')
                if remote and remote['state'] == 'active' and custom_readiness and custom_readiness['ready']:
                    actions = (f'<p>Workflow n8n đã bật: <code>{h(remote["workflow_id"])}</code>. '
                        'Mỗi node giao đúng một bước cho agent theo role slot hiện tại; backend chờ duyệt '
                        'các bước phụ thuộc trước khi chạy tiếp.</p>'
                        f'<form method="post" action="/companies/{company_id}/iso/run-custom" class="stack">'
                        f'{csrf_input(csrf)}<input type="hidden" name="request_id" value="{uuid4()}">'
                        '<label>Mô tả lượt công việc<textarea name="brief" minlength="10" maxlength="6000" required></textarea></label>'
                        '<button>Chạy workflow custom qua n8n</button></form>')
                else:
                    actions = (f'<p>n8n: {h(remote["state"] if remote else "chưa phát hành")}. '
                        'Xem các điều kiện còn thiếu ở bảng khả năng vận hành bên dưới.</p>')
            cards.append(f'<article class="panel"><h3>Đề án {h(plan["state"])} · {h(plan["created_at"])}</h3>'
                f'<p><strong>Mục tiêu:</strong> {h(spec["goal"])}</p><h4>Phòng ban và nhân sự</h4><ul>{departments_text}</ul>'
                f'<h4>Bước và bàn giao</h4><ol>{steps_text}</ol><h4>Kết nối cần cấp</h4>'
                f'<ul>{connector_text or "<li>Không yêu cầu kết nối ngoài.</li>"}</ul>'
                f'<p>SHA-256 <code>{h(plan["spec_hash"])}</code></p>{actions}</article>')
        body += (f'<section id="iso-company-builds"><h2>Đề án công ty custom</h2>'
                 '<p>Liêm ISO soạn đề án để bạn duyệt. Sau khi duyệt, hệ thống tạo phòng, nhân sự, skill và '
                 'bước công việc local. Gán model phòng ban, sau đó admin phát hành graph n8n cho đề án đủ điều kiện.</p>'
                 + ''.join(cards) + '</section>')
        if custom_readiness:
            step_rows = ''.join(f'<tr><td>{h(step["name"])}</td><td>{h(step["agent"] or "Chưa gán")}</td>'
                f'<td>{h(step["model"] or "Chưa gán")}</td>'
                f'<td>{h("; ".join(step["issues"]) or "Sẵn sàng theo cấu hình local")}</td></tr>'
                for step in custom_readiness['steps'])
            issues = ''.join(f'<li>{h(issue)}</li>' for issue in custom_readiness['issues'])
            body += (f'<section class="panel" id="iso-readiness"><h2>Khả năng vận hành</h2>'
                f'<p>Tổ chức: {"Đã dựng" if any(plan["state"] == "applied" for plan in company_builds) else "Chờ duyệt đề án"}. '
                f'n8n: {h(custom_readiness["release"])}. '
                f'Nhận lượt mới: <strong>{"Sẵn sàng" if custom_readiness["ready"] else "Đang chờ cấu hình"}</strong>.</p>'
                f'<ul>{issues or "<li>Không có điều kiện local còn thiếu.</li>"}</ul>'
                f'<p><a href="/companies/{company_id}/settings#departments">Gán model cho phòng ban</a>. '
                'Bảng này kiểm cấu hình; backend kiểm lại graph n8n và model khi nhận mỗi lượt.</p>'
                f'<div class="table-scroll"><table><thead><tr><th>Bước</th><th>Nhân sự</th><th>Model</th><th>Điều kiện</th></tr></thead>'
                f'<tbody>{step_rows or "<tr><td colspan=\"4\">Chưa có bước đã duyệt.</td></tr>"}</tbody></table></div></section>')
        if custom_runs:
            rows = ''.join(f'<tr><td><code>{h(run["id"])}</code></td>'
                f'<td>{h(run["state"])} · {run["opened_steps"]}/{run["total_steps"]} bước có biên nhận</td>'
                f'<td>{h(run["created_at"])}</td><td>'
                + (f'<form method="post" action="/companies/{company_id}/iso/custom-runs/{h(run["id"])}/reconcile">'
                   f'{csrf_input(csrf)}<button>Đối soát biên nhận</button></form>'
                   if run['state'] in ('dispatching','uncertain') else '') + '</td></tr>' for run in custom_runs)
            body += (f'<section class="panel" id="iso-custom-runs"><h2>Lượt n8n custom gần đây</h2>'
                     '<p>Lượt chưa rõ kết quả không tự chạy lại. Đối soát chỉ mở việc khi tất cả node đã có callback.</p>'
                     f'<div class="table-scroll"><table><thead><tr><th>Run ID</th><th>Trạng thái</th><th>Tạo lúc</th><th></th></tr></thead><tbody>{rows}</tbody></table></div></section>')
    else:
        body += release_panel(company_id, workflow, csrf, management, slots, user["role"] == "admin")
    linked = {r["revision_id"] for r in management[0]}
    for old in revisions:
        if old["id"] not in linked and old["change_state"] in ("draft", "admin_review"):
            body += (
                f'<form class="panel" method="post" action="/companies/{company_id}/iso/{h(old["id"])}/reject">'
                f'{csrf_input(csrf)}<input type="hidden" name="hash" value="{h(old["spec_hash"])}">'
                f"<p>{h(old['prompt_snapshot'])}</p><button>Đóng bản nháp cũ {old['revision_no']}</button></form>"
            )
    body += f'''<section class="panel iso-chat" data-company="{company_id}" data-agent="{h(agent_id)}">
<h2>Trao đổi với Liêm ISO</h2>
<p class="muted">{'Trao đổi mục tiêu, phòng ban, nhân sự, skill và workflow rồi xem đề án trước khi duyệt. Không dán API key hoặc mật khẩu vào chat.' if company['template'] == 'empty' else 'Mô tả thay đổi để Liêm ISO soạn bản nháp. Xem diff, mô phỏng và duyệt trong mục Đề xuất và phát hành.'}</p>
<div class="iso-chat-log" id="iso-chat-log" role="log" aria-live="polite"></div>
<div class="iso-suggestions" aria-label="Gợi ý yêu cầu">
<button type="button" class="secondary-button" data-iso-suggestion="Thêm duyệt trước phòng Quay, nếu từ chối trả gói prompt về Kỹ thuật">Thêm duyệt gói prompt trước khi quay</button>
<button type="button" class="secondary-button" data-iso-suggestion="Chạy kiểm tra workflow n8n">Chạy kiểm tra workflow n8n</button>
{'<button type="button" class="secondary-button" data-iso-suggestion="Tôi muốn xây dựng công ty custom. Hãy hỏi tôi về mục tiêu, khách hàng, phòng ban, nhân sự, skill và kết nối cần thiết; sau đó soạn đề án để tôi duyệt.">Thiết kế công ty custom</button>' if company['template'] == 'empty' else '<button type="button" class="secondary-button" data-iso-suggestion="Tôi muốn thiết kế quy trình mới cho công ty. Hãy hỏi tôi thông tin cần thiết.">Thiết kế quy trình mới</button>'}
<button type="button" class="secondary-button" data-iso-suggestion="Hãy giải thích quy trình và người phụ trách hiện tại.">Xem quy trình hiện tại</button>
<button type="button" class="secondary-button" data-iso-suggestion="Tôi muốn thay đổi người phụ trách một vị trí trong quy trình.">Đổi người phụ trách</button>
<button type="button" class="secondary-button" data-iso-suggestion="Tôi muốn lên kế hoạch bảo trì hoặc tạm dừng nhận việc mới.">Bảo trì quy trình</button>
</div>
<form id="iso-chat-form" class="stack">{csrf_input(csrf)}
<label for="iso-chat-message">Chọn gợi ý rồi sửa nội dung, hoặc nhập yêu cầu riêng</label>
<textarea id="iso-chat-message" name="message" maxlength="2000" rows="3" required placeholder="Ví dụ: Khi khách gửi brief, giao An tiếp nhận rồi chuyển Minh viết cốt truyện…"></textarea>
<button type="submit">Gửi cho Liêm ISO</button></form>
<p id="iso-chat-status" role="status" aria-live="polite"></p></section>'''
    return layout(
        "Phòng ISO",
        body,
        workspace_nav(user, companies, csrf, selected=company["id"]),
        scripts='<script type="module" src="/static/iso.js"></script>',
    )
