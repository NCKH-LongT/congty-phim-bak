"""Encrypt film provider keys outside the per-workflow vault."""

import os

from cryptography.fernet import Fernet, InvalidToken


PREFIX = "fernet:v1:"
ENV_NAME = "DIRECT_FILM_KEY_ENCRYPTION_KEY"


def _cipher():
    raw = os.environ.get(ENV_NAME, "").strip()
    if not raw:
        raise ValueError(f"Cần đặt {ENV_NAME} trên server trước khi lưu hoặc dùng API key phim.")
    try:
        return Fernet(raw.encode("ascii"))
    except (ValueError, UnicodeEncodeError) as error:
        raise ValueError(f"{ENV_NAME} không phải Fernet key hợp lệ.") from error


def protect(value):
    return PREFIX + _cipher().encrypt(value.encode("utf-8")).decode("ascii") if value else ""


def reveal(value):
    if not value:
        return ""
    if not value.startswith(PREFIX):
        raise ValueError("API key phim chưa được mã hóa; cần đặt khóa server và khởi động lại ứng dụng.")
    try:
        return _cipher().decrypt(value[len(PREFIX):].encode("ascii")).decode("utf-8")
    except (InvalidToken, UnicodeError) as error:
        raise ValueError("Không giải mã được API key phim; kiểm tra khóa mã hóa của server.") from error


def upgrade_legacy_keys(connection):
    """Convert keys saved before encryption was introduced, once a server key exists."""
    if not os.environ.get(ENV_NAME, "").strip():
        return
    rows = connection.execute("SELECT id,api_key FROM film_model_profiles WHERE api_key<>''").fetchall()
    for row in rows:
        if not row["api_key"].startswith(PREFIX):
            connection.execute("UPDATE film_model_profiles SET api_key=? WHERE id=?",
                               (protect(row["api_key"]),row["id"]))
