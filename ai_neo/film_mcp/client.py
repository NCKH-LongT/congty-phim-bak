"""Tool sessions, paginated discovery and JSON result envelopes."""

import json
from .config import FilmMCPError
from .oauth import access_token
from .transport import mcp_request
from .health import observe_connection


def call_tool(store, owner_id, company_id, name, arguments):
    from ai_neo.billing.generation import billable_tool
    return billable_tool(store,owner_id,company_id,name,arguments,
        lambda: _remote_call_tool(store,owner_id,company_id,name,arguments))


def _remote_call_tool(store, owner_id, company_id, name, arguments):
    with observe_connection(store, owner_id, company_id):
        token = access_token(store, owner_id, company_id)
        _, session = mcp_request(token, "initialize", {
            "protocolVersion": "2025-03-26", "capabilities": {},
            "clientInfo": {"name": "ai-neo-studio", "version": "0.2"},
        })
        mcp_request(token, "notifications/initialized", session=session)
        result, _ = mcp_request(token, "tools/call", {"name": name, "arguments": arguments}, session)
    # Tool-level validation/budget errors do not mean the gateway is offline.
    if result.get("isError"):
        raise FilmMCPError(str(result.get("content", "MCP tool báo lỗi"))[:1200])
    return result


def result_data(result):
    """Decode MCP data without treating a successful HTTP status as tool success."""
    if result.get("isError"):
        raise FilmMCPError(str(result.get("content", "MCP tool báo lỗi"))[:1200])
    structured = result.get("structuredContent")
    if isinstance(structured, (dict, list)):
        return structured
    for block in result.get("content", []):
        if block.get("type") == "text":
            try:
                return json.loads(block["text"])
            except (ValueError, KeyError, TypeError):
                continue
    raise FilmMCPError("Film Studio chưa trả dữ liệu JSON xác nhận hợp lệ.")


def tool_data(store, owner_id, company_id, name, arguments=None):
    """Decode the JSON envelope returned by Film Studio tools."""
    result = call_tool(store, owner_id, company_id, name, arguments or {})
    return result_data(result)


def list_tools(store, owner_id, company_id):
    """Read the connected server's schemas, including paginated tool lists."""
    with observe_connection(store, owner_id, company_id):
        return _list_tools(store, owner_id, company_id)


def _list_tools(store, owner_id, company_id):
    token = access_token(store, owner_id, company_id)
    _, session = mcp_request(token, "initialize", {
        "protocolVersion": "2025-03-26", "capabilities": {},
        "clientInfo": {"name": "liem-movie-studio", "version": "1.0"},
    })
    mcp_request(token, "notifications/initialized", session=session)
    tools, cursor, seen = [], None, set()
    for _ in range(30):
        page, _ = mcp_request(token, "tools/list", {"cursor": cursor} if cursor else {}, session)
        tools.extend(tool for tool in page.get("tools", []) if isinstance(tool, dict) and tool.get("name"))
        cursor = page.get("nextCursor")
        if not cursor:
            return tools
        if cursor in seen:
            raise FilmMCPError("MCP trả cursor lặp khi đọc schema công cụ.")
        seen.add(cursor)
    raise FilmMCPError("MCP trả quá nhiều trang công cụ.")
