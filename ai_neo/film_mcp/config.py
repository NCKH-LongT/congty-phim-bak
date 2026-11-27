"""Endpoint configuration and shared integration errors."""

import os
from urllib.parse import urlsplit


class FilmMCPError(Exception):
    pass


class FilmAuthError(FilmMCPError):
    """Consent must be renewed; raised before any MCP tool is submitted."""


def legacy_film_enabled():
    """The external AI Film integration is retired; historical rows remain readable."""
    return False


def require_legacy_film():
    if not legacy_film_enabled():
        raise FilmMCPError("Kết nối AI Film đã ngừng. Lịch sử được giữ để chuyển sang pipeline trực tiếp.")


RECONNECT_MESSAGE = ('Phiên Film Studio đã hết hạn, bị từ chối hoặc chưa xác minh được sau khi làm mới. '
                     'Hãy kết nối lại Film Studio để cấp quyền; tăng lượt thử hoặc đổi chế độ duyệt không sửa được phiên đăng nhập.')


def mcp_url():
    value = os.environ.get("FILM_MCP_URL", "https://ai-film.tiemnet.fun/mcp").strip().rstrip("/")
    parsed = urlsplit(value)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise FilmMCPError("FILM_MCP_URL phải là HTTPS hợp lệ.")
    return value if parsed.path else value + "/mcp"


def origin():
    parsed = urlsplit(mcp_url())
    return f"{parsed.scheme}://{parsed.netloc}"
