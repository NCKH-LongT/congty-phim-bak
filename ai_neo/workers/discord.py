"""Discord notifications, commands and message polling."""

from datetime import datetime, timezone
import json
import os
import re
from urllib.request import Request, urlopen
from ai_neo.store import NotFound
from ai_neo.workers import transport


def send_discord(review, webhook, base_url, store):
    path = (review["review_url"] if "review_url" in review.keys() else
            f"/companies/{review['company_id']}/workflow/jobs/{review['id']}")
    link = base_url.rstrip("/") + path
    label = 'cần bạn bổ sung thông tin' if 'status' in review.keys() and review['status'] == 'waiting_input' else 'cần kiểm duyệt'
    message = (f"🎬 **Liêm's Studio {label}**\n**{review['title']}** · {review['step_name']}\n"
               f"{review['result_text'][:350]}\n{link}")
    image_match = re.match(r"Ảnh đã tạo: (/companies/([a-f0-9-]{36})/artifacts/([a-f0-9-]+_[a-f0-9-]+\.(?:png|jpg)))", review["result_text"])
    if image_match and image_match[2] == review["company_id"]:
        path = store.path.parent / "artifacts" / image_match[2] / image_match[3]
        if path.is_file() and path.stat().st_size <= 8_000_000:
            boundary = "neo" + os.urandom(12).hex()
            payload = json.dumps({"content": message[:1900], "allowed_mentions": {"parse": []}}).encode()
            body = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"payload_json\"\r\n\r\n".encode()
                    + payload + b"\r\n"
                    + f"--{boundary}\r\nContent-Disposition: form-data; name=\"files[0]\"; filename=\"{image_match[3]}\"\r\nContent-Type: image/{'png' if path.suffix == '.png' else 'jpeg'}\r\n\r\n".encode()
                    + path.read_bytes() + f"\r\n--{boundary}--\r\n".encode())
            with urlopen(Request(webhook, data=body, headers={"Content-Type": f"multipart/form-data; boundary={boundary}"}), timeout=20):
                return
    transport.request_json(webhook, {"content": message[:1900], "allowed_mentions": {"parse": []}}, timeout=15)


def discord_api(token, method, path, payload=None):
    data = json.dumps(payload, ensure_ascii=False).encode() if payload is not None else None
    headers = {"Authorization": f"Bot {token}", "Accept": "application/json"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    with urlopen(Request("https://discord.com/api/v10" + path, data=data, headers=headers, method=method), timeout=15) as response:
        body = response.read(250_000)
        return json.loads(body) if body else {}


def discord_command(store, account, content, message_id=''):
    parts = content.strip().split(maxsplit=3)
    if len(parts) < 2 or parts[0].casefold() != "!neo":
        return None
    action = parts[1].casefold()
    if action == "trangthai":
        counts = store.discord_status(account["user_id"])
        return "Trạng thái công việc: " + (", ".join(f"{row['status']}: {row['count']}" for row in counts) or "chưa có việc")
    if action in ("duyet", "sua", "tuchoi"):
        if len(parts) < 3 or not re.fullmatch(r"[a-f0-9-]{36}", parts[2]):
            return "Cú pháp: !neo duyet JOB_ID hoặc !neo sua JOB_ID góp ý"
        feedback = parts[3].strip() if len(parts) > 3 else ""
        if action == "sua" and not feedback:
            return "Cần ghi góp ý sau JOB_ID."
        try:
            store.discord_review(account["user_id"], parts[2], action == "duyet", feedback[:2000], decision="rejected" if action == "tuchoi" else None)
            return "Đã duyệt và chuyển bước tiếp." if action == "duyet" else "Đã từ chối và dừng." if action == "tuchoi" else "Đã trả việc để làm lại."
        except NotFound:
            return "Không tìm thấy việc đang chờ duyệt trong tài khoản của bạn."
    if action == "hoi":
        if len(parts) < 4 or not re.fullmatch(r"[a-f0-9-]{36}", parts[2]):
            return "Cú pháp: !neo hoi AGENT_ID câu hỏi"
        try:
            agent = store.discord_agent_context(account["user_id"], parts[2])
        except NotFound:
            return "Không tìm thấy nhân sự trong tài khoản của bạn."
        if agent["modality"] != "text":
            return "Nhân sự này chưa được gán model văn bản."
        from ai_neo.agent_chat import respond_to_agent
        result = respond_to_agent(store, account['user_id'], agent['company_id'], agent['agent_id'], parts[3][:2000],
                                  'discord-' + message_id if message_id else '', source='discord')
        answer = result['answer']
        store.record_discord_conversation(account["user_id"], agent["agent_id"], parts[3], answer)
        return f"{agent['agent_name']}: {answer[:1600]}"
    return "Lệnh: !neo duyet JOB_ID, !neo sua JOB_ID góp ý, !neo hoi AGENT_ID câu hỏi, !neo trangthai"


def poll_discord(store):
    for account in store.discord_accounts():
        try:
            channel = account["channel_id"]
            after = account["last_message_id"]
            suffix = f"?after={after}&limit=20" if after else "?limit=20"
            messages = discord_api(account["bot_token"], "GET", f"/channels/{channel}/messages{suffix}")
            for message in sorted(messages, key=lambda item: int(item["id"])):
                store.set_last_discord_message(account["user_id"], message["id"])
                fresh = bool(after) or (datetime.fromisoformat(message["timestamp"].replace("Z", "+00:00")) >=
                                        datetime.fromisoformat(account["configured_at"]).replace(tzinfo=timezone.utc))
                if not fresh or message.get("author", {}).get("id") != account["owner_discord_id"]:
                    continue
                try:
                    answer = discord_command(store, account, message.get("content", ""), message['id'])
                except Exception as error:
                    print(f"Lỗi lệnh Discord cho user {account['user_id']}: {error}", flush=True)
                    answer = "Không xử lý được yêu cầu. Hãy kiểm tra cấu hình model và log worker."
                if answer:
                    discord_api(account["bot_token"], "POST", f"/channels/{channel}/messages",
                                {"content": answer[:1900], "allowed_mentions": {"parse": []},
                                 "message_reference": {"message_id": message["id"]}})
        except Exception as error:
            print(f"Lỗi đồng bộ Discord cho user {account['user_id']}: {error}", flush=True)
