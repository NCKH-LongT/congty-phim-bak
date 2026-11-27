"""Versioned office plans, independent of agents and production tasks."""

import json
import math
from uuid import uuid4


OBJECT_TYPES = {"room", "desk", "chair", "wall", "screen", "reel", "sign"}
DEFAULT_X = (-13.5, -4.5, 4.5, 13.5)


def default_layout(departments):
    return {"schemaVersion": 1, "objects": [
        {"id": f"room-{department['id']}", "type": "room",
         "department_id": department["id"], "x": DEFAULT_X[index % 4],
         "z": -6 + index // 4 * 11.5, "rotation": 0, "width": 8.2, "depth": 6.5}
        for index, department in enumerate(departments)
    ]}


def validate_layout(value, departments):
    if not isinstance(value, dict) or value.get("schemaVersion") != 1:
        raise ValueError("Phiên bản sơ đồ văn phòng chưa hợp lệ")
    objects = value.get("objects")
    if not isinstance(objects, list) or len(objects) > 100:
        raise ValueError("Sơ đồ chỉ được chứa tối đa 100 vật thể")
    expected = {department["id"] for department in departments}
    seen_ids, rooms = set(), {}
    clean = []
    for item in objects:
        if not isinstance(item, dict) or item.get("type") not in OBJECT_TYPES:
            raise ValueError("Loại vật thể trong sơ đồ chưa hợp lệ")
        object_id = item.get("id")
        if not isinstance(object_id, str) or not 1 <= len(object_id) <= 80 or object_id in seen_ids:
            raise ValueError("Mã vật thể trùng hoặc không hợp lệ")
        seen_ids.add(object_id)
        kind = item["type"]
        coords = {}
        for key in ("x", "z", "rotation", "width", "depth"):
            number = item.get(key)
            if isinstance(number, bool) or not isinstance(number, (float, int)) or not math.isfinite(number):
                raise ValueError(f"Tọa độ {key} chưa hợp lệ")
            coords[key] = round(float(number), 2)
        if not (-18 <= coords["x"] <= 18 and -10 <= coords["z"] <= 20):
            raise ValueError("Vật thể nằm ngoài khuôn viên")
        if not (-360 <= coords["rotation"] <= 360 and .2 <= coords["width"] <= 10 and .2 <= coords["depth"] <= 8):
            raise ValueError("Kích thước hoặc góc xoay chưa hợp lệ")
        if kind == "room":
            department_id = item.get("department_id")
            if department_id not in expected or department_id in rooms:
                raise ValueError("Mỗi phòng ban phải có đúng một phòng")
            if coords["width"] != 8.2 or coords["depth"] != 6.5 or coords["rotation"] != 0:
                raise ValueError("Kích thước phòng ban hiện cố định 8,2 × 6,5")
            if abs(coords["x"]) > 15.8:
                raise ValueError("Phòng ban vượt mép sàn văn phòng")
            if coords["z"] > 8:
                raise ValueError("Phòng ban quá gần khu sinh hoạt")
            rooms[department_id] = coords
        else:
            department_id = item.get("department_id", "")
            if department_id and department_id not in expected:
                raise ValueError("Vật thể tham chiếu phòng ban không tồn tại")
        clean.append({"id": object_id, "type": kind, "department_id": department_id,
                      **coords})
    if set(rooms) != expected:
        raise ValueError("Sơ đồ cần một phòng cho mỗi phòng ban")
    room_values = list(rooms.values())
    for index, room in enumerate(room_values):
        for other in room_values[index + 1:]:
            if abs(room["x"] - other["x"]) < 8.3 and abs(room["z"] - other["z"]) < 6.6:
                raise ValueError("Hai phòng ban đang chồng lên nhau")
    return {"schemaVersion": 1, "objects": clean}


class OfficeLayoutMixin:
    def office_layout(self, owner_id, company_id):
        with self.connect() as connection:
            self._owned(connection, owner_id, company_id)
            departments = connection.execute(
                "SELECT id,name FROM departments WHERE company_id=? ORDER BY position,rowid", (company_id,)
            ).fetchall()
            row = connection.execute("SELECT * FROM office_layouts WHERE company_id=?", (company_id,)).fetchone()
        base = default_layout(departments)
        if not row:
            return {"draft": base, "published": base, "revision": 0, "published_revision": 0}
        draft = json.loads(row["draft_json"])
        published = json.loads(row["published_json"]) if row["published_json"] else base
        # New departments get a room even when an older draft is loaded.
        for plan in (draft, published):
            existing = {item.get("department_id") for item in plan["objects"] if item["type"] == "room"}
            plan["objects"].extend(item for item in base["objects"] if item["department_id"] not in existing)
        return {"draft": draft, "published": published,
                "revision": row["revision"], "published_revision": row["published_revision"]}

    def save_office_layout(self, owner_id, company_id, plan, expected_revision):
        with self.connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            self._owned(connection, owner_id, company_id)
            departments = connection.execute(
                "SELECT id,name FROM departments WHERE company_id=? ORDER BY position,rowid", (company_id,)
            ).fetchall()
            clean = validate_layout(plan, departments)
            row = connection.execute("SELECT revision FROM office_layouts WHERE company_id=?", (company_id,)).fetchone()
            current = row["revision"] if row else 0
            if current != expected_revision:
                raise ValueError("Sơ đồ đã được sửa ở nơi khác. Hãy tải lại trang.")
            value = json.dumps(clean, ensure_ascii=False, separators=(",", ":"))
            if row:
                connection.execute("UPDATE office_layouts SET draft_json=?,revision=?,updated_at=CURRENT_TIMESTAMP WHERE company_id=?",
                                   (value, current + 1, company_id))
            else:
                connection.execute("INSERT INTO office_layouts (company_id,draft_json,revision) VALUES (?,?,1)",
                                   (company_id, value))
            return current + 1

    def publish_office_layout(self, owner_id, company_id, expected_revision):
        with self.connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            self._owned(connection, owner_id, company_id)
            row = connection.execute("SELECT draft_json,revision FROM office_layouts WHERE company_id=?", (company_id,)).fetchone()
            if not row or row["revision"] != expected_revision:
                raise ValueError("Hãy lưu bản nháp mới nhất trước khi xuất bản.")
            connection.execute("UPDATE office_layouts SET published_json=draft_json,published_revision=revision WHERE company_id=?",
                               (company_id,))
            connection.execute("INSERT INTO office_layout_history (id,company_id,revision,layout_json) VALUES (?,?,?,?)",
                               (str(uuid4()), company_id, row["revision"], row["draft_json"]))
            return row["revision"]
