"""HTTP JSON and MCP wire transport, including SSE responses."""

import json
import secrets
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from .config import FilmMCPError, mcp_url, require_legacy_film


def http_json(url, data=None, headers=None, form=False):
    require_legacy_film()
    headers = dict(headers or {})
    if data is not None:
        content = urlencode(data).encode() if form else json.dumps(data).encode()
        headers["Content-Type"] = "application/x-www-form-urlencoded" if form else "application/json"
    else:
        content = None
    try:
        with urlopen(Request(url, data=content, headers=headers), timeout=20) as response:
            body = response.read(8_000_000)
            return (json.loads(body) if body else {}), dict(response.headers)
    except HTTPError as error:
        detail = error.read(1200).decode("utf-8", "replace")
        raise FilmMCPError(f"Film Studio HTTP {error.code}: {detail}") from error
    except URLError as error:
        raise FilmMCPError(f"Không kết nối được Film Studio: {error.reason}") from error


def mcp_request(token, method, params=None, session=""):
    require_legacy_film()
    headers = {
        "Authorization": f"Bearer {token}", "Accept": "application/json, text/event-stream",
        "MCP-Protocol-Version": "2025-03-26", "Mcp-Method": method,
    }
    if session:
        headers["Mcp-Session-Id"] = session
    if method == "tools/call":
        headers["Mcp-Name"] = params["name"]
    payload = {"jsonrpc": "2.0", "method": method}
    if params is not None:
        payload["params"] = params
    if method != "notifications/initialized":
        payload["id"] = secrets.randbelow(1_000_000)
    content = json.dumps(payload, ensure_ascii=False).encode()
    headers["Content-Type"] = "application/json"
    try:
        with urlopen(Request(mcp_url(), data=content, headers=headers), timeout=130) as response:
            raw = response.read(8_000_000).decode("utf-8", "replace")
            session_id = response.headers.get("Mcp-Session-Id", session)
            if not raw:
                return {}, session_id
            if response.headers.get("Content-Type", "").startswith("text/event-stream"):
                events = [json.loads(line[5:].strip()) for line in raw.splitlines() if line.startswith("data:")]
                result = next((event for event in events if event.get("id") == payload.get("id")), {})
            else:
                result = json.loads(raw)
            if "error" in result:
                raise FilmMCPError(f"MCP: {result['error']}")
            return result.get("result", {}), session_id
    except HTTPError as error:
        detail = error.read(1200).decode("utf-8", "replace")
        raise FilmMCPError(f"MCP HTTP {error.code}: {detail}") from error
    except URLError as error:
        raise FilmMCPError(f"Không kết nối được MCP: {error.reason}") from error
