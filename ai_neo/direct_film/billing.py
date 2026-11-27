"""Account credit holds for direct provider requests; vault remains source of receipts."""

import math
import os

from .vault import WorkflowVault


SCHEMA = """
CREATE TABLE IF NOT EXISTS direct_film_charges (
 request_id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id),
 company_id TEXT NOT NULL REFERENCES companies(id), revision_id TEXT NOT NULL,
 run_id TEXT NOT NULL, step_key TEXT NOT NULL, attempt INTEGER NOT NULL,
 reserved_usd REAL NOT NULL, credits INTEGER NOT NULL, credit_rate INTEGER,
 charged_credits INTEGER, actual_usd REAL,
 status TEXT NOT NULL DEFAULT 'held', created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 settled_at TEXT, UNIQUE(revision_id,run_id,step_key,attempt)
);
CREATE INDEX IF NOT EXISTS direct_film_charges_pending ON direct_film_charges(status,created_at);
"""


def credits_per_usd():
    raw = os.environ.get("DIRECT_FILM_CREDITS_PER_USD", "")
    if not raw.isascii() or not raw.isdigit() or not 1 <= int(raw) <= 1_000_000:
        raise ValueError("Admin cần đặt DIRECT_FILM_CREDITS_PER_USD trước khi user gọi model có phí.")
    return int(raw)


def hold(store, user_id, vault, run_id, request_id):
    request = vault.provider_request(run_id,request_id)
    with store.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        store._owned(db,user_id,vault.company_id)
        user = db.execute("SELECT role FROM users WHERE id=? AND is_active=1",(user_id,)).fetchone()
        if not user:
            raise ValueError("Tài khoản không còn hoạt động.")
        existing = db.execute("SELECT * FROM direct_film_charges WHERE request_id=?",(request_id,)).fetchone()
        if existing:
            if existing["user_id"] != user_id or existing["revision_id"] != vault.revision_id:
                raise ValueError("Mã lượt model đã dùng ở tài khoản khác.")
            return
        rate = (credits_per_usd() if user['role']!='admin' and request['reserved_usd']>0 else None)
        credits = max(1,math.ceil(request['reserved_usd']*rate)) if rate else 0
        store._credit_event(db,user_id,"direct-hold:"+request_id,0,credits,
                            "Giữ credit phim trực tiếp · " + request["step_key"])
        db.execute("""INSERT INTO direct_film_charges
            (request_id,user_id,company_id,revision_id,run_id,step_key,attempt,reserved_usd,credits,credit_rate)
            VALUES(?,?,?,?,?,?,?,?,?,?)""",(request_id,user_id,vault.company_id,vault.revision_id,
            request["run_id"],request["step_key"],request["attempt"],request["reserved_usd"],credits,rate))


def reconcile_once(store):
    with store.connect() as db:
        rows = [dict(item) for item in db.execute(
            "SELECT * FROM direct_film_charges WHERE status='held' ORDER BY rowid")]
    if not rows:
        return False
    selected = None
    for row in rows:
        vault = WorkflowVault(store.path.parent,row["company_id"],row["revision_id"])
        if not vault.db_path.is_file():
            continue
        request = vault.provider_request(row["run_id"],row["request_id"])
        if request["state"] in ("succeeded","failed"):
            selected = row,request
            break
    if not selected:
        return False
    row,request = selected
    success = request["state"] == "succeeded"
    actual_usd = request['actual_usd'] if success else 0
    if success and actual_usd is not None and (not math.isfinite(actual_usd) or actual_usd < 0):
        raise ValueError('Biên nhận provider có chi phí thực tế không hợp lệ.')
    with store.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        charge = db.execute("SELECT * FROM direct_film_charges WHERE request_id=?",(row["request_id"],)).fetchone()
        if not charge or charge["status"] != "held":
            return True
        # Never charge more than the amount reserved before the API call.
        rate = charge['credit_rate'] or 0
        charged = (charge['credits'] if success and (actual_usd is None or not rate) else
                   min(charge['credits'],math.ceil(actual_usd * rate)) if success else 0)
        store._credit_event(db,row["user_id"],"direct-settle:"+row["request_id"],
                            -charged,-row["credits"],
                            ("Thanh toán model phim trực tiếp; provider vượt dự trù" if
                             success and actual_usd is not None and actual_usd > charge['reserved_usd'] + 0.000001
                             else "Thanh toán model phim trực tiếp" if success else "Hoàn giữ credit phim trực tiếp"))
        db.execute("""UPDATE direct_film_charges SET status=?,charged_credits=?,actual_usd=?,
            settled_at=CURRENT_TIMESTAMP WHERE request_id=?""",
            ("charged" if success else "released",charged,actual_usd,row["request_id"]))
    return True
