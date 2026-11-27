"""Shared constants and helpers for store."""

import hashlib
from pathlib import Path
from uuid import uuid4
from ai_neo.errors import NotFound


SESSION_DURATION = 60 * 60 * 24 * 7

SCHEMA = Path(__file__).resolve().parents[1] / "schema.sql"

FAMILY_NAMES = ("Nguyễn", "Trần", "Lê", "Phạm", "Hoàng", "Vũ", "Võ", "Đặng", "Bùi", "Đỗ", "Phan", "Hồ")

GIVEN_NAMES = (
    "Minh Anh", "Hà Linh", "Quốc Bảo", "Ngọc Mai", "Tuấn Kiệt", "Thanh Trúc",
    "Đức Huy", "Bảo Ngọc", "Khánh Vy", "Nhật Nam", "Phương Thảo", "Gia Hân",
    "Hoàng Long", "Thùy Dương", "Anh Khoa", "Quỳnh Chi", "Minh Châu", "Hải Đăng",
    "Tú Uyên", "Gia Bảo", "Lan Anh", "Quang Huy", "Diệu Linh", "Đức Minh",
)


def next_real_name(used):
    for index in range(len(FAMILY_NAMES) * len(GIVEN_NAMES)):
        name = f"{FAMILY_NAMES[index % len(FAMILY_NAMES)]} " \
               f"{GIVEN_NAMES[(index // len(FAMILY_NAMES) + index % len(FAMILY_NAMES) * 5) % len(GIVEN_NAMES)]}"
        if name not in used:
            used.add(name)
            return name
    raise ValueError("Công ty đã dùng hết tên nhân sự mẫu.")


DEMO_TASKS = (
    "Minh họa · Lập kế hoạch phim", "Minh họa · Viết outline tập 1",
    "Minh họa · Chuẩn bị storyboard", "Minh họa · Thiết kế bối cảnh",
    "Minh họa · Tạo bản render thử", "Minh họa · Dựng bản xem trước",
    "Minh họa · Kiểm tra chất lượng", "Minh họa · Chuẩn bị phát hành",
)


def new_id():
    return str(uuid4())


def password_digest(password, salt):
    return hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)


def token_digest(token):
    return hashlib.sha256(token.encode()).digest()
