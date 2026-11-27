"""Production."""

from html import escape as h
from ai_neo.production import PART_ROLES
from ai_neo.views.layout import layout, csrf_input, workspace_nav


def production_page(user, companies, company, episodes, shots, exports, csrf):
    company_id = h(company["id"])
    sections = []
    for episode in episodes:
        episode_id = h(episode["id"])
        episode_shots = [shot for shot in shots if shot["episode_id"] == episode["id"]]
        ready_to_render = bool(episode_shots) and all(
            shot["status"] == "approved" and shot["revision"] == shot["shot_revision"] and
            shot["take_status"] == "approved" for shot in episode_shots)
        shot_rows = "".join(f'<a class="company-card panel" href="/companies/{company_id}/production/shots/{h(shot["id"])}">'
                            f'<span><strong>E{episode["number"]:02d}-S{shot["number"]:02d}</strong><small>{h(shot["brief"][:180])} · '
                            f'{h(shot["status"])}</small></span><span>↗</span></a>'
                            for shot in episode_shots)
        export_rows = []
        for item in exports.get(episode["id"], ()):
            export_id = h(item["id"])
            preview = (f'<video controls preload="metadata" style="max-width:100%;width:720px" '
                       f'src="/companies/{company_id}/production/exports/{export_id}.mp4"></video>'
                       f'<p><a href="/companies/{company_id}/production/exports/{export_id}.srt">Tải phụ đề SRT</a> · '
                       f'<a href="/companies/{company_id}/production/exports/{export_id}.txt">Tải cue sheet</a> · '
                       f'{item["actual_duration"]:.1f} giây</p>') if item["file_name"] else ""
            approval_form = (f'<form method="post" action="/companies/{company_id}/production/exports/{export_id}/approve">'
                             f'{csrf_input(csrf)}<label>Passcode MCP<input type="password" name="passcode" required></label>'
                             '<button>Duyệt bản dựng cuối</button></form>') if item["status"] == "review" else ""
            export_rows.append(f'<article class="history-item"><strong>Bản dựng v{item["revision"]} · {h(item["status"])}</strong>'
                               f'{preview}{approval_form}<p class="error">{h(item["error_text"])}</p></article>')
        export_rows = "".join(export_rows)
        sections.append(f"""<section class="panel settings-section"><h2>Tập {episode['number']}: {h(episode['title'])}</h2>
<p>{h(episode['brief'])}</p>
<p class="muted">Ước tính đã dùng: ${episode['spent_usd']:.4f} / trần ${episode['budget_limit_usd']:.2f} · {'Đã duyệt chi phí API ngoài' if episode['budget_approved'] else 'Chưa duyệt chi phí API ngoài'}</p>
<details><summary>{'Điều chỉnh trần chi phí' if episode['budget_approved'] else 'Duyệt trần chi phí để chạy model API ngoài'}</summary>
<form method="post" action="/companies/{company_id}/production/episodes/{episode_id}/budget" class="stack">
{csrf_input(csrf)}<label>Trần chi phí ước tính (USD)<input name="budget" type="number" min="0.01" max="1000000" step="0.01" value="{episode['budget_limit_usd'] or 1}" required></label>
<label>Passcode MCP<input type="password" name="passcode" autocomplete="off" required></label>
<button>Duyệt ngân sách tập</button></form></details>
{shot_rows or '<p class="muted">Chưa có shot.</p>'}
<details><summary>Thêm shot</summary><form class="stack" method="post" action="/companies/{company_id}/production/episodes/{episode_id}/shots">
{csrf_input(csrf)}<label>Mô tả shot<textarea name="brief" maxlength="6000" rows="3" required></textarea></label>
<label>Thời lượng dự kiến (giây)<input type="number" name="duration" min="0.5" max="180" step="0.1" value="6" required></label>
<label>Tỷ lệ khung hình<select name="aspect"><option>16:9</option><option>9:16</option><option>1:1</option><option>2.39:1</option></select></label>
<button>Thêm shot và giao cho chuyên gia</button></form></details>
<h3>Hậu kỳ</h3><p class="muted">Chọn take đã duyệt trong từng shot rồi dựng theo thứ tự. Phụ đề và cue sheet lấy từ phiếu hậu kỳ của shot.</p>
{f'<form method="post" action="/companies/{company_id}/production/episodes/{episode_id}/render">{csrf_input(csrf)}<button>Dựng bản xem trước MP4</button></form>' if ready_to_render else '<p class="muted">Duyệt mọi shot và gắn take đã duyệt vào từng shot để mở nút dựng tập.</p>'}
{export_rows or '<p class="muted">Chưa có bản dựng tập.</p>'}</section>""")
    return layout("Tập & shot", f"""
<a class="breadcrumb" href="/companies/{company_id}">← {h(company['name'])}</a>
<header><h1>Tập &amp; shot</h1><p class="muted">Mỗi shot có năm phiếu chuyên môn chạy độc lập. Shot lead tổng hợp khi đủ phần và bạn duyệt bằng passcode.</p></header>
<section class="panel settings-section"><h2>Tạo tập</h2><form method="post" action="/companies/{company_id}/production/episodes" class="stack">
{csrf_input(csrf)}<label>Tên tập<input name="title" maxlength="180" required></label>
<label>Brief / outline<textarea name="brief" maxlength="6000" rows="4"></textarea></label>
<label>Trần chi phí dự kiến (USD)<input name="budget" type="number" min="0" max="1000000" step="0.01" value="0"></label>
<button>Tạo tập</button></form><p class="muted">Model API ngoài chỉ chạy sau khi duyệt trần chi phí bằng passcode. Model local có thể chạy ngay.</p></section>
{''.join(sections) or '<p class="muted">Tạo tập đầu tiên, sau đó thêm các shot.</p>'}
""", workspace_nav(user, companies, csrf, selected=company["id"]))


def shot_page(user, companies, company, shot, parts, history, refs, assets, takes, linked_take, editing, csrf):
    company_id, shot_id = h(company["id"]), h(shot["id"])
    cards = []
    for kind, (label, role) in PART_ROLES.items():
        part = parts[kind]
        cards.append(f"""<section class="panel settings-section"><h2>{h(label)} <small>· {h(role)}</small></h2>
<p class="muted">Trạng thái: {h(part['status'])} · phiên bản {part['revision']}</p>
{f'<p class="error">{h(part["error_text"])}</p>' if part['error_text'] else ''}
<form method="post" action="/companies/{company_id}/production/shots/{shot_id}/parts/{kind}/save" class="stack">
{csrf_input(csrf)}<input type="hidden" name="revision" value="{shot['revision']}">
<textarea name="result_text" rows="7" maxlength="20000" aria-label="{h(label)}" required>{h(part['result_text'])}</textarea>
<button>Lưu phần này</button></form>
<form method="post" action="/companies/{company_id}/production/shots/{shot_id}/parts/{kind}/retry">
{csrf_input(csrf)}<button class="secondary-button">Chạy lại bằng model đã gán</button></form></section>""")
    approval = f"""<section class="panel settings-section"><h2>Duyệt prompt shot</h2>
<p class="muted">Chỉ bản revision {shot['revision']} được duyệt. Sửa bất kỳ phiếu nào sẽ đưa shot về bản nháp.</p>
<form method="post" action="/companies/{company_id}/production/shots/{shot_id}/approve" class="stack">
{csrf_input(csrf)}<input type="hidden" name="revision" value="{shot['revision']}">
<label>Passcode MCP<input type="password" name="passcode" autocomplete="off" required></label>
<button>Duyệt shot</button></form><p><a href="/account/mcp">Thiết lập passcode</a></p></section>""" if shot["status"] == "review" else ""
    versions = "".join(f'<li>{h(PART_ROLES[row["kind"]][0])} v{row["revision"]} · {h(row["created_at"])}</li>'
                       for row in history[:40])
    ref_ids = {row["id"] for row in refs}
    options = "".join(f'<option value="{h(row["id"])}">{h(row["kind"])} v{row["version"]} · {h(row["model_name"])} · {h(row["file_name"] or row["source_url"][:70])}</option>'
                      for row in assets if row["id"] not in ref_ids)
    linked = "".join(f'<li>{h(row["kind"])} v{row["version"]} · {h(row["file_name"] or row["source_url"][:70])}'
                     f'<form method="post" action="/companies/{company_id}/production/shots/{shot_id}/assets/unlink">'
                     f'{csrf_input(csrf)}<input type="hidden" name="asset_id" value="{h(row["id"])}"><button class="small-button">Bỏ</button></form></li>'
                     for row in refs)
    asset_section = f"""<section class="panel settings-section"><h2>Ảnh tham chiếu theo phiên bản</h2>
<ul>{linked or '<li>Chưa gắn ảnh.</li>'}</ul>
{f'<form method="post" action="/companies/{company_id}/production/shots/{shot_id}/assets/link" class="stack">{csrf_input(csrf)}<label>Chọn ảnh đã tạo<select name="asset_id">{options}</select></label><button>Gắn ảnh vào shot</button></form>' if options else '<p class="muted">Tạo ảnh trong workflow để gắn vào shot.</p>'}
</section>"""
    take_options = "".join(f'<option value="{h(take["id"])}"{(" selected" if linked_take and linked_take["id"] == take["id"] else "")}>{h(take["job_title"])} · take {h(take["id"][:8])}</option>'
                           for take in takes)
    take_status = (f'<p>Đã chọn take {h(linked_take["id"][:8])} · '
                   f'{"Đúng revision" if linked_take["shot_revision"] == shot["revision"] else "Shot đã sửa, cần gắn lại take"}</p>') if linked_take else '<p class="muted">Chưa gắn take.</p>'
    editing_section = f"""<section class="panel settings-section"><h2>Hậu kỳ cho shot</h2>{take_status}
{f'<form method="post" action="/companies/{company_id}/production/shots/{shot_id}/take" class="stack">{csrf_input(csrf)}<label>Take đã duyệt<select name="take_id">{take_options}</select></label><button>Gắn take vào shot</button></form>' if takes else '<p class="muted">Tạo và duyệt take trong cuốn phim ở trang công việc trước.</p>'}
<form method="post" action="/companies/{company_id}/production/shots/{shot_id}/editing" class="stack">
{csrf_input(csrf)}<label>Phụ đề cho shot<textarea name="subtitle" rows="3" maxlength="2000">{h(editing['subtitle_text'])}</textarea></label>
<label>Gợi ý nhạc / quyền nguồn<textarea name="music" rows="2" maxlength="2000">{h(editing['music_cue'])}</textarea></label>
<label>Hiệu ứng âm thanh<textarea name="sfx" rows="2" maxlength="2000">{h(editing['sfx_cue'])}</textarea></label>
<button>Lưu ghi chú hậu kỳ</button></form></section>"""
    return layout(f"E{shot['episode_number']:02d}-S{shot['number']:02d}", f"""
<a class="breadcrumb" href="/companies/{company_id}/production">← Tập &amp; shot</a>
<header><h1>E{shot['episode_number']:02d}-S{shot['number']:02d}</h1>
<p class="muted">{h(shot['episode_title'])} · {shot['target_duration']} giây · {h(shot['aspect_ratio'])} · revision {shot['revision']} · {h(shot['status'])}</p></header>
<section class="panel settings-section"><h2>Brief shot</h2><p>{h(shot['brief'])}</p></section>
{approval}{asset_section}{editing_section}<div class="org-grid">{''.join(cards)}</div>
<details class="panel settings-section"><summary>Lịch sử phiên bản</summary><ul>{versions or '<li>Chưa có phiên bản.</li>'}</ul></details>
""", workspace_nav(user, companies, csrf, selected=company["id"]))
