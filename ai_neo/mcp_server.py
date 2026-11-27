"""Stateless Streamable HTTP MCP tools for human-gated film work."""

import json
import os
import re

from .store import NotFound


UUID = re.compile(r"[a-f0-9-]{36}\Z")
PROTOCOL = "2025-06-18"


def obj(properties, required=()):
    return {"type": "object", "properties": properties, "required": list(required), "additionalProperties": False}


ID = {"type": "string", "description": "UUID trong Liêm's Studio Studio"}
TOOLS = [
    {"name": "neo_list_companies", "description": "Liệt kê công ty của tài khoản MCP.", "inputSchema": obj({}),
     "annotations": {"readOnlyHint": True}},
    {"name": "neo_list_jobs", "description": "Liệt kê công việc và bước đang chờ duyệt trong công ty.",
     "inputSchema": obj({"company_id": ID}, ("company_id",)), "annotations": {"readOnlyHint": True}},
    {"name": "neo_list_takes", "description": "Liệt kê video take của một công việc và trạng thái dựng/duyệt.",
     "inputSchema": obj({"company_id": ID, "job_id": ID}, ("company_id", "job_id")), "annotations": {"readOnlyHint": True}},
    {"name": "neo_request_script_approval", "description": "Xin người dùng duyệt kịch bản đang chờ trong workflow. Chưa duyệt khi gọi tool; cần nhập passcode trên trang Liêm's Studio.",
     "inputSchema": obj({"company_id": ID, "job_id": ID}, ("company_id", "job_id"))},
    {"name": "neo_request_video_render", "description": "Xin dựng video MP4 nháp từ các ảnh AI cục bộ của công việc. Chỉ xếp hàng dựng sau khi người dùng nhập passcode xác nhận.",
     "inputSchema": obj({"company_id": ID, "job_id": ID}, ("company_id", "job_id"))},
    {"name": "neo_request_take_approval", "description": "Xin người dùng duyệt take MP4 đã dựng xong. Chưa duyệt khi gọi tool; cần nhập passcode trên trang Liêm's Studio.",
     "inputSchema": obj({"company_id": ID, "take_id": ID}, ("company_id", "take_id"))},
    {"name": "neo_get_request_status", "description": "Xem yêu cầu đã được người dùng duyệt hay từ chối và kết quả.",
     "inputSchema": obj({"request_id": ID}, ("request_id",)), "annotations": {"readOnlyHint": True}},
]
TOOL_MAP = {item["name"]: item for item in TOOLS}


def uuid_arg(args, key):
    value = args.get(key)
    if not isinstance(value, str) or not UUID.fullmatch(value):
        raise ValueError(f"{key} phải là UUID hợp lệ.")
    return value


def request_result(request_id):
    base = os.environ.get("PUBLIC_BASE_URL", "http://127.0.0.1:8000").rstrip("/")
    return {"request_id": request_id, "status": "pending", "approval_url": f"{base}/account/mcp/requests/{request_id}",
            "message": "Chờ người dùng đăng nhập và nhập passcode trên trang xác nhận."}


def invoke(store, user_id, name, args):
    if name == "neo_list_companies":
        return [{"id": row["id"], "name": row["name"]} for row in store.companies(user_id)]
    if name == "neo_list_jobs":
        company_id = uuid_arg(args, "company_id")
        jobs = store.mcp_list_jobs(user_id, company_id)
        return [{"id": row["id"], "title": row["title"], "status": row["status"],
                 "step_kind": row["step_kind"], "step_id": row["step_id"]} for row in jobs]
    if name == "neo_list_takes":
        company_id, job_id = uuid_arg(args, "company_id"), uuid_arg(args, "job_id")
        return [{"id": row["id"], "status": row["status"], "error": row["error_text"],
                 "preview_url": f"{os.environ.get('PUBLIC_BASE_URL', 'http://127.0.0.1:8000').rstrip('/')}/companies/{company_id}/video/takes/{row['id']}.mp4" if row["file_name"] else ""}
                for row in store.video_takes(user_id, company_id, job_id)]
    if name == "neo_request_script_approval":
        return request_result(store.mcp_request(user_id, uuid_arg(args, "company_id"), "script_approve", uuid_arg(args, "job_id")))
    if name == "neo_request_video_render":
        return request_result(store.mcp_request(user_id, uuid_arg(args, "company_id"), "video_render", uuid_arg(args, "job_id")))
    if name == "neo_request_take_approval":
        return request_result(store.mcp_request(user_id, uuid_arg(args, "company_id"), "take_approve", uuid_arg(args, "take_id")))
    if name == "neo_get_request_status":
        row = store.mcp_approval(user_id, uuid_arg(args, "request_id"))
        return {"request_id": row["id"], "kind": row["kind"], "status": row["status"], "result": row["result_text"]}
    raise ValueError("Tool không tồn tại.")


def dispatch(store, user_id, payload, *, allowed_tools=None, scope_company=None):
    if not isinstance(payload, dict) or payload.get("jsonrpc") != "2.0" or not isinstance(payload.get("method"), str):
        return {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Invalid Request"}}
    if "id" not in payload:
        return None
    request_id = payload["id"]
    if not isinstance(request_id, (int, str)) or isinstance(request_id, bool):
        return {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Invalid Request"}}
    method = payload["method"]
    try:
        if method == "initialize":
            result = {"protocolVersion": PROTOCOL, "capabilities": {"tools": {"listChanged": False}},
                      "serverInfo": {"name": "ai-neo-film", "version": "1.0.0"}}
        elif method == "ping":
            result = {}
        elif method == "tools/list":
            result = {"tools": [tool for tool in TOOLS if allowed_tools is None or tool['name'] in allowed_tools]}
        elif method == "tools/call":
            params = payload.get("params", {})
            if not isinstance(params, dict) or params.get("name") not in TOOL_MAP:
                raise ValueError("Tool không tồn tại.")
            args = params.get("arguments", {})
            if not isinstance(args, dict):
                raise ValueError("arguments phải là object.")
            if allowed_tools is not None and params['name'] not in allowed_tools:
                raise ValueError('Tool không được cấp quyền cho workflow n8n.')
            if scope_company is not None and args.get('company_id') != scope_company:
                raise ValueError('Workflow n8n không được truy cập công ty này.')
            schema = TOOL_MAP[params["name"]]["inputSchema"]
            if set(args) - set(schema["properties"]) or set(schema["required"]) - set(args):
                raise ValueError("Thiếu hoặc thừa tham số tool.")
            value = invoke(store, user_id, params["name"], args)
            result = {"content": [{"type": "text", "text": json.dumps(value, ensure_ascii=False)}],
                      "structuredContent": {"result": value}, "isError": False}
        else:
            return {"jsonrpc": "2.0", "id": request_id, "error": {"code": -32601, "message": "Method not found"}}
        return {"jsonrpc": "2.0", "id": request_id, "result": result}
    except (ValueError, NotFound) as error:
        return {"jsonrpc": "2.0", "id": request_id,
                "result": {"content": [{"type": "text", "text": str(error) if isinstance(error, ValueError) else "Không tìm thấy dữ liệu."}], "isError": True}}
