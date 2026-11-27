"""Integrations."""

from html import escape as h
from ai_neo.views.layout import layout, csrf_input, workspace_nav
from ai_neo.views.workflow import result_block


MCP_ACTIONS = {"script_approve": "Duyệt kịch bản và bàn giao bước tiếp theo",
               "video_render": "Dựng video MP4 nháp từ ảnh AI cục bộ",
               "take_approve": "Duyệt take MP4"}


MCP_STATUSES = {"pending": "Chờ xác nhận", "approved": "Đã xác nhận", "rejected": "Đã từ chối"}


def mcp_account_page(user, companies, enabled, approvals, token, csrf):
    rows = "".join(f'<a class="panel company-card" href="/account/mcp/requests/{h(row["id"])}">'
                   f'<span><strong>{h(MCP_ACTIONS[row["kind"]])}</strong><small>{h(row["company_name"])} · '
                   f'{h(MCP_STATUSES[row["status"]])}</small></span><span aria-hidden="true">↗</span></a>'
                   for row in approvals)
    token_block = f'<div class="panel"><strong>Token MCP mới — sao chép ngay, chỉ hiện một lần</strong><p><code>{h(token)}</code></p></div>' if token else ""
    return layout("MCP & xác nhận", f"""
<header><h1>MCP &amp; xác nhận</h1><p class="muted">AI gọi MCP để tạo yêu cầu; bạn quyết định trong trang này bằng passcode riêng.</p></header>
{token_block}
<section class="panel settings-section"><h2>{'Đổi passcode và token MCP' if enabled else 'Tạo passcode MCP'}</h2>
<p class="muted">Passcode do bạn tự đặt, tối thiểu 8 ký tự. Không đưa passcode cho AI. Mỗi lần lưu sẽ tạo token MCP mới và vô hiệu token cũ.</p>
<form method="post" action="/account/mcp" class="stack">{csrf_input(csrf)}
<label>Passcode mới<input name="passcode" type="password" minlength="8" maxlength="64" autocomplete="new-password" required></label>
<button>Lưu passcode và tạo token</button></form></section>
<section><h2>Yêu cầu gần đây</h2>{rows or '<p class="muted">Chưa có yêu cầu.</p>'}</section>
<p class="muted">Endpoint MCP: <code>/mcp</code>. Chỉ đặt token vào cấu hình Bearer của AI host; người dùng nhập passcode tại trang xác nhận.</p>
""", workspace_nav(user, companies, csrf))


def mcp_approval_page(user, companies, approval, job, take, csrf):
    kind = approval["kind"]
    source = (f'<p>Việc: <a href="/companies/{h(approval["company_id"])}/workflow/jobs/{h(job["id"])}">'
              f'{h(job["title"])}</a></p>' if job else f'<p>Take ID: <code>{h(take["id"])}</code></p>')
    script = f'<section class="panel"><h2>Nội dung kịch bản cần duyệt</h2>{result_block(job["result_text"])}</section>' if kind == "script_approve" and job else ""
    preview = (f'<section class="panel"><h2>Video take</h2><video controls preload="metadata" style="max-width:100%;width:720px" '
               f'src="/companies/{h(approval["company_id"])}/video/takes/{h(take["id"])}.mp4"></video></section>'
               if take and take["file_name"] else "")
    form = f"""<section class="panel"><h2>Xác nhận của bạn</h2><p class="muted">Nhập passcode để duyệt hoặc từ chối. AI không nhận passcode.</p>
<form method="post" action="/account/mcp/requests/{h(approval['id'])}" class="stack">{csrf_input(csrf)}
<label>Passcode<input type="password" name="passcode" autocomplete="off" required></label>
<div class="review-actions"><button name="action" value="approve">Xác nhận thực hiện</button>
<button class="secondary-button" name="action" value="reject">Từ chối</button></div></form></section>""" if approval["status"] == "pending" else ""
    return layout(MCP_ACTIONS[kind], f"""
<a class="breadcrumb" href="/account/mcp">← MCP &amp; xác nhận</a>
<header><h1>{h(MCP_ACTIONS[kind])}</h1><p class="muted">{h(approval['company_name'])} · {h(MCP_STATUSES[approval['status']])}</p></header>
{source}{script}{preview}{form}
<p>{h(approval['result_text'])}</p>
""", workspace_nav(user, companies, csrf))


def discord_page(user, companies, settings, csrf, test_sent=False):
    webhook_status = "Đã cấu hình" if settings["webhook_url"] else "Chưa cấu hình"
    bot_status = "Đã cấu hình" if settings["bot_token"] else "Chưa cấu hình"
    return layout("Discord của tôi", f"""<header><h1>Discord của tôi</h1>
<p class="muted">Mỗi chủ công ty dùng cấu hình riêng để nhận bản nháp, ảnh và duyệt qua Discord.</p></header>
<section class="panel settings-section"><h2>Kết nối Discord</h2>
{'<p role="status">Đã gửi thông báo thử đến Discord.</p>' if test_sent else ''}
<p class="muted">Webhook: {webhook_status} · Bot: {bot_status}. Để trống trường bí mật khi muốn giữ giá trị cũ.</p>
{'' if settings['webhook_url'] else '<p role="status">Chưa có webhook nên hệ thống chưa thể gửi thông báo Discord. Hãy lưu Webhook URL rồi thử gửi.</p>'}
<form method="post" action="/account/discord" class="stack">{csrf_input(csrf)}
<label>Webhook URL<input type="password" name="webhook_url" maxlength="400" autocomplete="off" placeholder="https://discord.com/api/webhooks/..."></label>
<label>Bot token<input type="password" name="bot_token" maxlength="200" autocomplete="off"></label>
<label><input type="checkbox" name="clear_webhook" value="1"> Xóa webhook đã lưu</label>
<label><input type="checkbox" name="clear_bot" value="1"> Xóa bot token đã lưu</label>
<label>Channel ID<input name="channel_id" inputmode="numeric" maxlength="22" value="{h(settings['channel_id'])}"></label>
<label>Discord User ID của chủ công ty<input name="owner_discord_id" inputmode="numeric" maxlength="22" value="{h(settings['owner_discord_id'])}"></label>
<button>Lưu cấu hình</button></form>
<form method="post" action="/account/discord/test">{csrf_input(csrf)}<button type="submit" {'disabled' if not settings['webhook_url'] else ''}>Gửi thông báo thử</button></form>
<p class="muted">Bot cần quyền đọc/gửi tin nhắn và Message Content Intent. Lệnh: <code>!neo duyet JOB_ID</code>,
<code>!neo sua JOB_ID góp ý</code>, <code>!neo trangthai</code>. Chỉ tin nhắn từ Discord User ID đã khai báo được xử lý.</p>
</section>""", workspace_nav(user, companies, csrf))
