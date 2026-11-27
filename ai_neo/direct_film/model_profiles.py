"""Admin-owned film model profiles; no run content or media in the global DB."""

import math
import os
from urllib.parse import urlsplit
from uuid import uuid4

from ai_neo.errors import NotFound
from .secrets import protect, upgrade_legacy_keys


SCHEMA = """
CREATE TABLE IF NOT EXISTS film_model_profiles (
 id TEXT PRIMARY KEY, company_id TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
 provider TEXT NOT NULL, modality TEXT NOT NULL, name TEXT NOT NULL,
 model_name TEXT NOT NULL, base_url TEXT NOT NULL, api_key TEXT NOT NULL DEFAULT '',
 price_usd REAL NOT NULL DEFAULT 0, price_unit TEXT NOT NULL,
 price_confirmed INTEGER NOT NULL DEFAULT 0, enabled INTEGER NOT NULL DEFAULT 0,
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS film_model_assignments (
 company_id TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
 step_key TEXT NOT NULL, profile_id TEXT NOT NULL REFERENCES film_model_profiles(id) ON DELETE CASCADE,
 PRIMARY KEY(company_id,step_key)
);
"""

PRESETS = {
    "byteplus": {"label": "BytePlus Seedance", "modality": "video",
        "model": "", "base_url": "https://ark.ap-southeast.bytepluses.com/api/v3",
        "price": None, "unit": "second", "source": "https://docs.byteplus.com/en/docs/modelark/model-pricing"},
    "vertex_veo": {"label": "Vertex AI Veo", "modality": "video",
        "model": "veo-3.1-lite-generate-001", "base_url": "https://aiplatform.googleapis.com/v1",
        "price": 0.05, "unit": "second", "source": "https://cloud.google.com/model-garden/pricing"},
    "custom_video": {"label": "Video API tùy chỉnh", "modality": "video",
        "model": "", "base_url": "", "price": None, "unit": "second", "source": ""},
    "lyria": {"label": "Google Lyria", "modality": "music",
        "model": "lyria-3.5", "base_url": "https://generativelanguage.googleapis.com/v1beta",
        "price": 0.08, "unit": "request", "source": "https://ai.google.dev/gemini-api/docs/pricing"},
    "code": {"label": "FFmpeg dựng bằng code", "modality": "video",
        "model": "ffmpeg", "base_url": "local://ffmpeg", "price": 0.0,
        "unit": "second", "source": ""},
}
ASSIGNABLE = {"takes": "video", "music": "music", "master": "video"}


def validate_profile(provider, name, model_name, base_url, price):
    preset = PRESETS.get(provider)
    if not preset or not 1 <= len(name.strip()) <= 80 or not 1 <= len(model_name.strip()) <= 120:
        raise ValueError("Nhà cung cấp, tên hoặc model ID chưa hợp lệ.")
    if provider == "code":
        if model_name != "ffmpeg" or base_url != "local://ffmpeg" or price != 0:
            raise ValueError("Dựng bằng code không dùng API key hoặc phí API.")
    else:
        parsed = urlsplit(base_url)
        if (parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password
                or parsed.query or parsed.fragment or parsed.port not in (None,443) or len(base_url) > 500):
            raise ValueError("Endpoint model phải là HTTPS hợp lệ.")
        if provider == "lyria" and parsed.hostname != "generativelanguage.googleapis.com":
            raise ValueError("Lyria cần endpoint Gemini API chính thức.")
        if provider == "vertex_veo" and parsed.hostname != "aiplatform.googleapis.com":
            raise ValueError("Veo cần endpoint Vertex AI chính thức.")
        if provider == "byteplus" and parsed.hostname != "ark.ap-southeast.bytepluses.com":
            raise ValueError("BytePlus cần endpoint ModelArk chính thức.")
    if not math.isfinite(price) or not 0 <= price <= 1000:
        raise ValueError("Giá USD phải từ 0 đến 1.000 theo đơn vị đã chọn.")
    return preset


class FilmModelProfilesMixin:
    @staticmethod
    def init_film_model_profiles(connection):
        connection.executescript(SCHEMA)
        upgrade_legacy_keys(connection)

    def film_model_profiles(self, owner_id, company_id):
        with self.connect() as db:
            self._owned(db, owner_id, company_id)
            return db.execute("""SELECT p.id,p.company_id,p.provider,p.modality,p.name,p.model_name,p.base_url,
                p.price_usd,p.price_unit,p.price_confirmed,p.enabled,p.created_at,
                (p.api_key<>'') AS key_configured,a.step_key FROM film_model_profiles p
                LEFT JOIN film_model_assignments a ON a.profile_id=p.id
                WHERE p.company_id=? ORDER BY p.created_at,p.rowid""", (company_id,)).fetchall()

    def save_film_model_profile(self, owner_id, company_id, provider, name, model_name, base_url,
                                price_usd, *, api_key="", confirmed=False, enabled=False):
        try:
            price = float(price_usd)
        except (TypeError, ValueError):
            raise ValueError("Giá USD chưa hợp lệ.") from None
        preset = validate_profile(provider, name, model_name, base_url, price)
        if api_key and (len(api_key) > 512 or any(ord(c) < 32 or ord(c) == 127 for c in api_key)):
            raise ValueError("API key chưa hợp lệ.")
        if provider in ("vertex_veo", "code") and api_key:
            raise ValueError("Veo dùng Google Cloud service account; FFmpeg không dùng API key.")
        if enabled and (not confirmed or provider not in ("code", "vertex_veo") and not api_key):
            raise ValueError("Xác nhận giá và cấu hình quyền truy cập trước khi bật model.")
        if enabled and provider != "code" and price <= 0:
            raise ValueError("Model API cần đơn giá dương đã kiểm tra; FFmpeg không có phí API.")
        if enabled and provider == "vertex_veo" and not os.environ.get("GOOGLE_APPLICATION_CREDENTIALS"):
            raise ValueError("Veo cần GOOGLE_APPLICATION_CREDENTIALS trong container.")
        profile_id = str(uuid4())
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            self._owned(db, owner_id, company_id)
            self._require_admin(db, owner_id)
            db.execute("""INSERT INTO film_model_profiles
                (id,company_id,provider,modality,name,model_name,base_url,api_key,price_usd,price_unit,price_confirmed,enabled)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
                (profile_id,company_id,provider,preset["modality"],name.strip(),model_name.strip(),base_url.rstrip("/"),
                 protect(api_key),price,preset["unit"],int(confirmed),int(enabled)))
        return profile_id

    def update_film_model_profile(self, owner_id, company_id, profile_id, price_usd, *,
                                  api_key="", clear_key=False, confirmed=False, enabled=False):
        try:
            price = float(price_usd)
        except (TypeError, ValueError):
            raise ValueError("Giá USD chưa hợp lệ.") from None
        if api_key and (len(api_key) > 512 or any(ord(c) < 32 or ord(c) == 127 for c in api_key)):
            raise ValueError("API key chưa hợp lệ.")
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            self._owned(db, owner_id, company_id)
            self._require_admin(db, owner_id)
            row = db.execute("SELECT * FROM film_model_profiles WHERE id=? AND company_id=?", (profile_id,company_id)).fetchone()
            if not row:
                raise NotFound
            validate_profile(row["provider"],row["name"],row["model_name"],row["base_url"],price)
            key = "" if clear_key else protect(api_key) if api_key else row["api_key"]
            if enabled and (not confirmed or row["provider"] not in ("code", "vertex_veo") and not key):
                raise ValueError("Xác nhận giá và cấu hình quyền truy cập trước khi bật model.")
            if enabled and key and not key.startswith("fernet:v1:"):
                raise ValueError("API key cũ chưa được mã hóa; đặt khóa server và khởi động lại trước khi bật model.")
            if enabled and row["provider"] != "code" and price <= 0:
                raise ValueError("Model API cần đơn giá dương đã kiểm tra; FFmpeg không có phí API.")
            if enabled and row["provider"] == "vertex_veo" and not os.environ.get("GOOGLE_APPLICATION_CREDENTIALS"):
                raise ValueError("Veo cần GOOGLE_APPLICATION_CREDENTIALS trong container.")
            db.execute("""UPDATE film_model_profiles SET api_key=?,price_usd=?,price_confirmed=?,enabled=?
                WHERE id=?""", (key,price,int(confirmed),int(enabled),profile_id))

    def assign_film_model_profile(self, owner_id, company_id, step_key, profile_id):
        if step_key not in ASSIGNABLE:
            raise ValueError("Bước phim không dùng loại model này.")
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            self._owned(db, owner_id, company_id)
            self._require_admin(db, owner_id)
            row = db.execute("SELECT * FROM film_model_profiles WHERE id=? AND company_id=?", (profile_id,company_id)).fetchone()
            if not row:
                raise NotFound
            if row["modality"] != ASSIGNABLE[step_key] or not row["enabled"]:
                raise ValueError("Model chưa bật hoặc không đúng loại bước.")
            if step_key == "master" and row["provider"] != "code":
                raise ValueError("Master chỉ dùng FFmpeg dựng bằng code; model video dùng cho bước Hải.")
            db.execute("""INSERT INTO film_model_assignments(company_id,step_key,profile_id)
                VALUES(?,?,?) ON CONFLICT(company_id,step_key) DO UPDATE SET profile_id=excluded.profile_id""",
                (company_id,step_key,profile_id))
