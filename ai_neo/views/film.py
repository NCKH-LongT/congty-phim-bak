"""Navigate to OAuth consent without redirecting a cross-origin form submission."""

from html import escape as h
from ai_neo.views.layout import layout, csrf_input, workspace_nav


def film_connect_page(company_id, authorization_url):
    return layout('Kết nối Film Studio', f'''<section class="panel">
<h1>Đang mở Film Studio…</h1>
<p>Bạn sẽ đăng nhập và cho phép kết nối bằng tài khoản Film Studio.</p>
<p>Nếu trang không tự chuyển, bấm <a id="film-authorize" href="{h(authorization_url)}" rel="noreferrer">Tiếp tục sang Film Studio →</a>.</p>
<p><a href="/companies/{h(company_id)}/settings#film-studio">← Quay lại cấu hình</a></p>
</section>''', scripts='<script src="/static/film-connect.js" defer></script>')


def film_workspace_page(user, companies, company, csrf, account, projects, project, jobs, imports, takes, local_assets=(), exports=(), local_shots=(), message="", image_price=None):
    """Human-operated Film Studio production console inside Liêm Studio."""
    company_id = company["id"]
    base = f"/companies/{company_id}/film"
    token = csrf_input(csrf)
    import secrets
    from ai_neo.billing.views import price_card
    image_pricing=price_card(image_price,user['role']=='admin') if image_price else ''
    def form(action, fields, label, *, css=""):
        return f'<form method="post" action="{base}/manage/{action}" class="stack {css}">{token}{fields}<button>{h(label)}</button></form>'
    workspaces = account.get("memberships", []) if isinstance(account, dict) else []
    workspace_options = ''.join(f'<option value="{h(row["workspaceId"])}">{h(row.get("workspace", {}).get("name", row["workspaceId"]))}</option>' for row in workspaces)
    project_options = ''.join(f'<option value="{h(row["id"])}" {"selected" if project and row["id"] == project["id"] else ""}>{h(row["name"])}</option>' for row in projects)
    create_fields = (f'<label>Workspace<select name="workspace_id" required>{workspace_options}</select></label>'
                     '<label>Tên phim<input name="name" maxlength="120" required></label>'
                     '<label>Tóm tắt<textarea name="synopsis" maxlength="5000"></textarea></label>'
                     '<label>Thể loại<input name="genre" maxlength="120"></label>'
                     '<label>Thời lượng mục tiêu (phút)<input name="duration" type="number" min="1" max="600" value="60"></label>'
                     '<label>Tỉ lệ<select name="aspect"><option>16:9</option><option>9:16</option></select></label>')
    project_fields = ''
    project_sections = ''
    if project:
        project_fields = (f'<label>Tên phim<input name="name" maxlength="120" value="{h(project.get("name", ""))}" required></label>'
                          f'<label>Tóm tắt<textarea name="synopsis" maxlength="5000">{h(project.get("synopsis", ""))}</textarea></label>'
                          f'<label>Thể loại<input name="genre" maxlength="120" value="{h(project.get("genre", ""))}"></label>'
                          f'<label>Phong cách hình ảnh<input name="visual_style" maxlength="500" value="{h(project.get("visualStyle", ""))}"></label>'
                          f'<label>Thời lượng (phút)<input name="duration" type="number" min="1" max="600" value="{h(str(project.get("targetDurationMin", 60)))}"></label>')
        image_fields = ('<label>Nhà cung cấp<select name="provider"><option value="mock">Mock (thử nghiệm)</option><option value="byteplus">BytePlus Seedream</option></select></label>'
                        '<label>Mã asset<input name="logical_id" maxlength="80" required placeholder="C01_MASTER"></label>'
                        '<label>Tên asset<input name="asset_name" maxlength="120" required></label>'
                        '<label>Loại<select name="type"><option>CHARACTER</option><option>PROP</option><option>LOCATION</option><option>COSTUME</option><option>IMAGE</option></select></label>'
                        '<label>Prompt<textarea name="prompt" maxlength="2000" required></textarea></label>'
                        '<label><input type="checkbox" name="confirm_paid" value="1"> Xác nhận chi phí nếu dùng BytePlus</label>')
        image_fields+=f'<input type="hidden" name="request_key" value="{secrets.token_urlsafe(24)}"><input type="hidden" name="price_revision" value="{image_price["revision"] if image_price else 0}">'
        local_png_options = ''.join(f'<option value="{h(row["id"])}">{h(row["kind"])} · {h(row["file_name"])} · v{h(str(row["version"]))}</option>' for row in local_assets if row['file_name'] and row['file_name'].lower().endswith('.png'))
        project_sections = f'''<section class="panel"><h2>Thông tin dự án</h2>{form('update-project', project_fields, 'Lưu thay đổi')}</section>
<section class="panel"><h2>Kịch bản</h2><p>Gửi kịch bản BytePlus thành bản nháp để duyệt.</p>
{form('submit-script', '<label>Kịch bản<textarea name="script" maxlength="100000" rows="12" required></textarea></label>', 'Gửi bản nháp')}
<details><summary>Nhập hoặc sửa tập, cảnh, shot bằng JSON</summary><p>Đọc bản export để lấy baseRevision, sửa JSON rồi xem trước trước khi áp dụng.</p>
<a href="{base}/script.json">Tải bản script JSON hiện tại</a>
{form('preview-script', '<label>Script transfer JSON<textarea name="document" maxlength="180000" rows="12" required></textarea></label><label>Chế độ<select name="mode"><option value="merge">merge</option><option value="override">override</option></select></label>', 'Xem trước thay đổi')}
</details></section>
{image_pricing}<section class="panel"><h2>Tạo ảnh</h2><p><a href="/account/credits">Ví credit / Nạp PayOS</a></p>{form('generate-image', image_fields, 'Tạo ảnh')}</section>
<section class="panel"><h2>Chuyển ảnh Liêm Studio sang ai-film</h2><p>Chọn ảnh PNG đã tạo trong Liêm Studio và mã C/P/B/F từ catalog đã duyệt. Ảnh chuyển qua MCP vào Review Inbox, sau đó bạn duyệt ở danh sách bên dưới.</p>
{form('upload-local-image', f'<label>Ảnh PNG<select name="asset_id" required>{local_png_options}</select></label><label>Mã catalog<input name="catalog_code" pattern="[CPBF][0-9]{{2}}" placeholder="C01" required></label><label>Biến thể<input name="variant" maxlength="110" value="default" required></label>', 'Gửi PNG qua MCP') if local_png_options else '<p>Chưa có PNG cục bộ.</p>'}</section>
<section class="panel"><h2>Quay shot</h2><p>Đọc shot và dùng đúng yêu cầu provider. Với dịch vụ có phí, JSON cần confirmPaid=true.</p>
{form('generate-video', '<label>Shot ID<input name="shot_id" required></label><label>Yêu cầu video JSON<textarea name="request" rows="6" maxlength="12000" required placeholder="{&quot;provider&quot;:&quot;mock&quot;,&quot;model&quot;:&quot;mock-video&quot;,&quot;prompt&quot;:&quot;...&quot;,&quot;durationSec&quot;:5}"></textarea></label>', 'Tạo take')}</section>'''
        job_rows = []
        for job in jobs[:40]:
            jid, status, title = str(job.get('id','')), str(job.get('status','')), str(job.get('title',''))
            if not jid:
                continue
            controls = ''
            if status == 'READY' and job.get('kind') == 'generation' and title == 'Tạo ảnh':
                controls = f'<img src="{base}/jobs/{h(jid)}/preview.webp" alt="Ảnh AI chờ xem" width="160" loading="lazy">' + form('send-image-to-inbox', f'<input type="hidden" name="job_id" value="{h(jid)}">', 'Đưa ảnh vào hộp duyệt')
            elif status == 'READY' and job.get('kind') == 'generation' and title in ('Tạo kịch bản', 'Bộ prompt ảnh'):
                controls = f'<a href="{base}/jobs/{h(jid)}">Xem nội dung và duyệt</a>'
            if job.get('kind') == 'generation' and title == 'Nhận dạng phụ đề từ âm thanh':
                controls = (f'<a href="{base}/srt/{h(jid)}.srt">Tải SRT shot</a>' + form('save-srt', f'<input type="hidden" name="job_id" value="{h(jid)}">', 'Lưu SRT vào Liêm Studio')) if status == 'READY' else ''
            job_rows.append(f'<li><strong>{h(title)}</strong> · {h(status)} · {h(jid)} {controls}</li>')
        image_rows = []
        for batch in imports[:30]:
            for item in batch.get('items', []):
                if item.get('reviewStatus') != 'PENDING':
                    continue
                iid = str(item['id'])
                preview = f'<img src="{base}/imports/{h(iid)}/preview.webp" alt="Ảnh chờ duyệt {h(item.get("name", ""))}" width="160" loading="lazy">' if item.get('mediaState') == 'READY' else '<span>Chưa có ảnh</span>'
                controls = ''.join(form('review-image', f'<input type="hidden" name="item_id" value="{h(iid)}"><input type="hidden" name="action" value="{action}">', label) for action, label in [('approve','Duyệt ảnh'),('reject','Từ chối')])
                image_rows.append(f'<li>{preview}<strong>{h(item.get("name", iid))}</strong> · {h(item.get("mediaState", ""))}{controls}</li>')
        take_rows = []
        for take in takes[:40]:
            tid, status = str(take.get('id','')), str(take.get('status',''))
            if not tid:
                continue
            shot = take.get('shot') or {}
            controls = ''
            if status == 'PENDING':
                controls = ''.join(form('review-take', f'<input type="hidden" name="take_id" value="{h(tid)}"><input type="hidden" name="action" value="{action}">', label) for action, label in [('approve','Duyệt take'),('reject','Từ chối')])
            elif status == 'APPROVED':
                controls = form('transcribe-take', f'<input type="hidden" name="take_id" value="{h(tid)}"><input type="hidden" name="duration" value="{h(str(take.get("durationSec", 0)))}">', 'Trích xuất SRT shot')
            take_rows.append(f'<li><strong>{h(shot.get("stableId", tid))}</strong> · {h(status)} · {h(tid)}<video controls preload="none" width="320" src="{base}/takes/{h(tid)}.mp4"></video>{controls}</li>')
        shot_options = ''.join(f'<option value="{h(row["id"])}">Tập {h(str(row["episode_number"]))} · shot {h(str(row["number"]))} · {h(row["episode_title"])}</option>' for row in local_shots)
        saved_srt_rows = ''.join(
            f'<li>Take {h(row["take_id"])} · {h(row["created_at"])} · <a href="{base}/srt/saved/{h(row["job_id"])}.srt">Mở SRT</a>'
            + (form('link-srt-shot', f'<input type="hidden" name="job_id" value="{h(row["job_id"])}"><label>Dùng cho shot Liêm Studio<select name="shot_id">{shot_options}</select></label>', 'Gắn SRT vào shot') if shot_options else '')
            + '</li>' for row in exports)
        project_sections += f'''<section class="panel"><h2>Ảnh chờ kiểm duyệt</h2><ul>{''.join(image_rows) or '<li>Không có ảnh chờ duyệt.</li>'}</ul></section>
<section class="panel"><h2>Duyệt kịch bản tập</h2><ul>{''.join(f'<li>Tập {h(str(ep["number"]))}: {h(ep["title"])} · <a href="{base}/episodes/{h(ep["id"])}">Xem cảnh, shot và duyệt</a></li>' for ep in project.get('episodes', [])) or '<li>Chưa có tập.</li>'}</ul></section>
<section class="panel"><h2>Take và phụ đề shot</h2><ul>{''.join(take_rows) or '<li>Chưa có take.</li>'}</ul></section>
<section class="panel"><h2>Tác vụ gần đây</h2><ul>{''.join(job_rows) or '<li>Chưa có tác vụ.</li>'}</ul></section>
<section class="panel"><h2>SRT đã lưu trong Liêm Studio</h2><p>Gắn SRT vào một shot nội bộ để bản dựng tập dùng đúng thời gian từng câu thoại.</p><ul>{saved_srt_rows or '<li>Chưa lưu SRT shot.</li>'}</ul></section>
<section class="panel"><h2>SRT bản dựng</h2><p>Nhập render ID đã hoàn tất để tải SRT của cả bản phim.</p>
<form method="get" action="{base}/render-srt"><label>Render ID<input name="render_id" required></label><button>Tải SRT</button></form></section>'''
    content = f'''<a class="breadcrumb" href="/companies/{company_id}/settings#film-studio">← Cấu hình Film Studio</a>
<header><h1>Film Studio trong Liêm Studio</h1><p>{h(company['name'])}</p></header>
{f'<p class="panel" role="status">{h(message)}</p>' if message else ''}
<section class="panel"><h2>Dự án</h2>{form('create-project', create_fields, 'Tạo dự án')}
{form('select-project', f'<label>Chọn dự án<select name="project_id" required>{project_options}</select></label>', 'Mở dự án') if projects else '<p>Chưa có dự án.</p>'}</section>
{project_sections}'''
    return layout('Film Studio', content, workspace_nav(user, companies, csrf, selected=company_id))


def film_connection_page(company_id, report, sidebar=''):
    gateway = ''
    for group in report['gateway']:
        status = '✓ Có công cụ' if group['available'] else '⚠ Chưa đủ công cụ / quyền'
        missing = ', '.join(group['missing'])
        gateway += f'<tr><td>{h(group["label"])}</td><td>{status}</td><td>{h(missing)}</td></tr>'
    plans = ''
    for item in report['plans']:
        status = '✓ Schema phù hợp' if item['available'] else '⚠ ' + item['reason']
        plans += f'<tr><td>{h(item["label"])}</td><td><code>{h(item["tool"])}</code></td><td>{h(status)}</td></tr>'
    readiness = ('Gateway có các schema mà worker kế hoạch yêu cầu. Mỗi tác vụ vẫn kiểm tra quyền, đầu vào và ngân sách.'
                 if report['plan_ready'] else
                 'Đồng bộ kế hoạch tự động chưa đủ công cụ/schema. Kết nối OAuth thành công không đồng nghĩa toàn bộ workflow có thể chạy.')
    return layout('Kiểm tra Film Studio', f'''<section class="panel">
<a href="/companies/{h(company_id)}/settings#film-studio">← Model &amp; nhân sự</a>
<h1>Kết nối Film Studio</h1><p>✓ Đọc được {report['tool_count']} công cụ bằng tài khoản đã kết nối.</p>
<p>Endpoint: <code>{h(report['endpoint'])}</code></p>
<h2>Công cụ trên gateway</h2><p>Danh sách được đọc từ phiên OAuth hiện tại. <a href="/companies/{h(company_id)}/film">Mở bảng sản xuất Film Studio →</a></p>
<div class="table-wrap"><table><thead><tr><th>Chức năng</th><th>Trạng thái</th><th>Công cụ còn thiếu</th></tr></thead><tbody>{gateway}</tbody></table></div>
<p>Nếu thiếu quyền duyệt, chọn <strong>Kết nối lại Film Studio</strong> và đồng ý quyền duyệt tại trang OAuth.
Quyền này vẫn cần vai trò REVIEWER của dự án; hệ thống không tự duyệt nội dung thay bạn.</p>
<h2>Đồng bộ kế hoạch tự động</h2><p>{readiness}</p>
<div class="table-wrap"><table><thead><tr><th>Thao tác</th><th>Công cụ yêu cầu</th><th>Trạng thái</th></tr></thead><tbody>{plans}</tbody></table></div>
<p>Lần kiểm tra này chỉ đọc danh sách công cụ, không tạo dự án hay gọi model tính phí.</p>
</section>''', sidebar)
