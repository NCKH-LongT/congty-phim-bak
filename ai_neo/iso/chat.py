"""Dispatch typed suggestions using only the authenticated company's workflow."""

import re
from . import releases

REVIEW_REQUEST = "them duyet truoc phong quay, neu tu choi tra goi prompt ve ky thuat"
FILM_DRAFT_REQUEST = (
    "Tạo bản nháp workflow dựng phim 6 phòng ban theo quy trình Liêm Studio. "
    "Sản xuất và Trao đổi nhận brief. Kịch bản viết cốt truyện, kịch bản tập và shotlist. "
    "Mỹ thuật chuẩn bị nhân vật và bối cảnh song song. Kỹ thuật và Tích hợp đợi đủ shotlist, "
    "nhân vật và bối cảnh rồi ghép gói prompt. Chủ công ty duyệt gói trước khi Quay và Dựng shot "
    "nhận việc. Khi bị từ chối, trả gói về Kỹ thuật sửa tối đa một lần. Hậu kỳ dựng và làm nhạc "
    "sau khi có take, rồi QC, render và bàn giao. Hiển thị bản nháp và thay đổi để tôi duyệt."
)
INTENTS = [
    "answer",
    "clarify",
    "draft_change",
    "request_simulation",
    "inspect_run",
    "request_pause",
    "request_resume",
    "request_rollback",
    "propose_company",
    "assign_tasks",
    "propose_skill",
]
SCHEMA = {
    "type": "object",
    "properties": {
        "intent": {"type": "string", "enum": INTENTS},
        "reply": {"type": "string"},
        "options": {"type": "array", "items": {"type": "string"}, "maxItems": 3},
        "base_revision_id": {"type": ["null", "string"]},
        "run_id": {"type": "string"},
        "target_revision_id": {"type": "string"},
        "blueprint": {"type": "object"},
        "skill_proposal": {"type": "object", "additionalProperties": False,
            "properties": {"kind": {"enum": ["department", "agent"]}, "id": {"type": "string"},
                           "base_version": {"type": "integer"}, "content": {"type": "string"},
                           "summary": {"type": "string"}},
            "required": ["kind", "id", "base_version", "content", "summary"]},
        "tasks": {"type": "array", "maxItems": 4, "items": {
            "type": "object", "additionalProperties": False,
            "properties": {"agent_id": {"type": "string"}, "title": {"type": "string"},
                           "brief": {"type": "string"}},
            "required": ["agent_id", "title", "brief"]}},
        "patch": {
            "type": "array",
            "maxItems": 32,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "step_key": {"type": "string"},
                    "set": {
                        "type": "object",
                        "additionalProperties": False,
                        "properties": {
                            "role_slot_id": {"type": "string"},
                            "fallback_role_slot_id": {"type": "string"},
                            "category_role_slots": {"type": "object", "additionalProperties": False,
                                "properties": {"product": {"type": "string"}, "news": {"type": "string"}}},
                            "all_of": {"type": "array", "items": {"type": "string"}},
                            "review": {"enum": ["inherit", "owner"]},
                            "max_rework": {"type": "integer"},
                        },
                    },
                },
                "required": ["step_key", "set"],
            },
        },
    },
    "required": ["intent", "reply", "options"],
    "additionalProperties": False,
}


def apply(store, owner, company, base, question, normalized, request_id, data):
    intent = data.get("intent")
    if intent in (None, "answer", "clarify"):
        return None
    if intent == "inspect_run":
        rows, runs, events, _ = releases.dashboard(store, owner, company)
        if data.get("run_id"):
            run = next((r for r in runs if r["id"] == data["run_id"]), None)
            if not run:
                return "Chưa tìm thấy lượt chạy này trong các kế hoạch gần đây của công ty."
            return f"{run['title']} · revision {run['revision_id']} · {run['done']}/11 bước · chờ phân công: {run['waiting'] or 'không'}."
        return (
            f"Có {len(runs)} kế hoạch gần đây qua n8n. "
            + (f"Kế hoạch {runs[0]['title']} hoàn tất {runs[0]['done']}/11 bước. " if runs else "")
            + "Xem revision, sự kiện và biên nhận trong mục Đề xuất và phát hành."
        )
    if (
        normalized.startswith(("neu ", "gia su", "gia nhu", "lieu ", "co the ", "dung ", "khoan ", "chi hoi"))
        or "?" in question
        or re.search(r"\b(khong (?:muon|can|duoc)|chua (?:can|muon)|chi (?:tu van|giai thich))\b", normalized)
    ):
        return "Đây là yêu cầu tư vấn. Khi muốn lưu đề xuất, hãy gửi yêu cầu thay đổi cụ thể."
    try:
        if intent == "propose_company":
            plan = store.propose_company_build(owner,company,request_id,data.get("blueprint"))
            return (f"Đã lưu đề án tổ chức {plan}. Mở mục Đề án công ty bên dưới để xem "
                    "phòng ban, nhân sự, skill, bước công việc và thông tin còn thiếu trước khi duyệt.")
        if intent in ("request_pause", "request_resume"):
            verbs = "tam dung|dung" if intent == "request_pause" else "mo lai|tiep tuc"
            if (
                base
                and data.get("base_revision_id") == base
                and re.fullmatch(
                    rf"(?:hay )?(?:{verbs}) nhan (?:ke hoach|viec|run) moi(?: cho cong ty)?", normalized
                )
            ):
                releases.admission(store, owner, company, base, intent == "request_pause")
                return (
                    "Đã dừng nhận kế hoạch mới."
                    if intent == "request_pause"
                    else "Đã mở lại nhận kế hoạch mới."
                )
            return "Chọn revision đang áp dụng trong mục Đề xuất và phát hành để xác nhận thay đổi nhận việc."
        if intent == "request_rollback":
            return "Chọn Khôi phục revision tại bản muốn dùng và nhập lý do. Kế hoạch đang chạy tiếp tục theo revision đã nhận."
        if intent == "draft_change":
            if not re.match(
                r"(?:xin |vui long |hay |giup toi |toi (?:muon|can) |cho toi )*(?:tao|lap|soan|thiet ke|sua|doi|them|cap nhat|chinh|chuyen|gan|bo|tang|giam|dat|yeu cau)\b",
                normalized,
            ):
                return "Hãy nêu thay đổi cần lưu vào bản nháp, gồm bước và điều kiện bàn giao."
            if "base_revision_id" not in data or base != data["base_revision_id"]:
                raise ValueError("Revision gốc đã thay đổi.")
            revision = releases.draft(store, owner, company, base, data.get("patch"), question, request_id)
            return f"Đã lưu bản nháp {revision}. Xem thay đổi, mô phỏng rồi duyệt đúng hash trong mục Đề xuất và phát hành."
        if intent == "request_simulation":
            rows, *_ = releases.dashboard(store, owner, company)
            candidates = [r for r in rows if r["phase"] in ("validated", "awaiting_approval")]
            if len(candidates) != 1:
                return "Hãy chọn một bản nháp để mô phỏng trong mục Đề xuất và phát hành."
            row = candidates[0]
            releases.decide(store, owner, company, row["revision_id"], row["spec_hash"], "simulate")
            return (
                "Đã mô phỏng revision "
                + str(row["revision_no"])
                + ". "
                + " → ".join(" + ".join(w) for w in row["waves"])
            )
    except ValueError as error:
        return str(error)
    return "Yêu cầu chưa khớp một thao tác ISO được hỗ trợ."
