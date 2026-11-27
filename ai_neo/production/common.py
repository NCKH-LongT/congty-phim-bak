"""Shared constants and helpers for production."""

import hashlib
from uuid import uuid4


PART_ROLES = {
    "scene": ("Bối cảnh", "Chuyên gia bối cảnh"),
    "cast": ("Nhân vật", "Chuyên gia nhân vật"),
    "dialogue": ("Lời thoại và lời dẫn", "Chuyên gia lời thoại"),
    "camera": ("Góc quay", "Chuyên gia góc quay"),
    "sound": ("Âm thanh và hiệu ứng", "Chuyên gia âm thanh"),
    "lead": ("Shot lead", "Shot lead"),
}


SPECIALISTS = tuple(kind for kind in PART_ROLES if kind != "lead")


def _id():
    return str(uuid4())


def _file_sha256(path):
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()
