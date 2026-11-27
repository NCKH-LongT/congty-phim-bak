"""Deliver queued Discord notices independently from paid workflow jobs."""

import os

from ai_neo.workers import transport
from ai_neo.workers.discord import send_discord


def send_pending_discord(store):
    base_url = os.environ.get("PUBLIC_BASE_URL", "http://127.0.0.1:8000").rstrip("/")
    for review in store.unsent_reviews():
        webhook = review["webhook_url"]
        if not webhook:
            continue
        try:
            send_discord(review, webhook, base_url, store)
            store.mark_discord_notified(review["id"])
        except Exception as error:
            print(f"Không gửi được Discord cho {review['id']}: {error}", flush=True)
    for review in store.unsent_shot_reviews():
        try:
            send_discord(review, review["webhook_url"], base_url, store)
            store.mark_shot_review_notified(review["id"])
        except Exception as error:
            print(f"Không gửi được Discord cho shot {review['id']}: {error}", flush=True)
    for approval in store.unsent_mcp_approvals():
        try:
            labels = {"script_approve": "duyệt kịch bản", "video_render": "dựng video nháp", "take_approve": "duyệt take"}
            link = base_url + "/account/mcp/requests/" + approval["id"]
            transport.request_json(approval["webhook_url"], {
                "content": f"🎬 **Liêm's Studio · {approval['company_name']}** cần bạn xác nhận {labels[approval['kind']]}: {link}\nĐăng nhập và nhập passcode trên trang Liêm's Studio.",
                "allowed_mentions": {"parse": []},
            }, timeout=15)
            store.mark_mcp_discord_notified(approval["id"])
        except Exception as error:
            print(f"Không gửi được yêu cầu MCP qua Discord {approval['id']}: {error}", flush=True)
    reports = {}
    for report in store.unsent_reports():
        reports.setdefault(report["company_id"], []).append(report)
    for company_id, items in reports.items():
        try:
            lines = [f"📊 **Báo cáo Liêm's Studio · {items[0]['company_name']}**"]
            for item in items:
                label = item["department_name"] or ("Phó giám đốc" if item["kind"] == "director" else "Thống kê token")
                lines.append(f"**{label}:** {item['body']}")
            lines.append(f"Xem chi tiết: {base_url}/companies/{company_id}/insights")
            transport.request_json(items[0]["webhook_url"], {"content": "\n".join(lines)[:1900],
                                                   "allowed_mentions": {"parse": []}}, timeout=15)
            store.mark_reports_notified([item["id"] for item in items])
        except Exception as error:
            print(f"Không gửi được báo cáo Discord cho {company_id}: {error}", flush=True)
