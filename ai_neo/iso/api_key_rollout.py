"""One-time production repair for the approved Liêm Studio publication."""

import http.cookiejar
import json
import os
from pathlib import Path
import tempfile
import time
from urllib.request import HTTPCookieProcessor, ProxyHandler, Request, build_opener

from ai_neo.store import Store
from ai_neo.n8n import client
from . import releases
from .film_order import COMPANY, PILOT_REVISION_HASH
from .graph import workflow_name
from .spec import digest


ORIGIN = "https://n8n.tiemnet.fun"
LABEL = "Liêm Studio · ISO workflow service"
SCOPES = ["credential:create", "workflow:read", "workflow:list", "workflow:create",
          "workflow:update", "workflow:activate", "execution:read"]


def owner_request(session, path, payload=None):
    request = Request(
        ORIGIN + "/rest/" + path,
        data=json.dumps(payload).encode() if payload is not None else None,
        headers={"Accept": "application/json", "Content-Type": "application/json", "Origin": ORIGIN},
    )
    with session.open(request, timeout=12) as response:
        return json.load(response)["data"]


def install_key(session, path):
    if path.is_file():
        return
    keys = owner_request(session, "api-keys")
    if keys["counts"]["mine"] != len(keys["items"]) or any(k["label"] == LABEL for k in keys["items"]):
        raise ValueError("Kiểm tra danh sách khóa n8n trước khi cấp lại khóa ISO.")
    # Reserve the private file before issuing a key. An interrupted installation
    # with a remote key but no local receipt is never automatically repeated.
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False, mode="w", encoding="ascii") as tmp:
        name = tmp.name
        try:
            result = owner_request(session, "api-keys", {
                "label": LABEL, "expiresAt": int(time.time()) + 365 * 86400, "scopes": SCOPES,
            })
            key = result["rawApiKey"]
            if not isinstance(key, str) or not 1 <= len(key) <= 8192 or not all(33 <= ord(c) <= 126 for c in key):
                raise ValueError("n8n chưa trả khóa ISO hợp lệ.")
            tmp.write(key)
            tmp.flush()
            os.fsync(tmp.fileno())
            os.replace(name, path)
        finally:
            Path(name).unlink(missing_ok=True)


def restore(store, admin, company, rev, fingerprint, credentials):
    expected_names = {f"ISO {rev}", f"ISO callback {rev}"}
    if not isinstance(credentials, list) or any(c["name"] in expected_names for c in credentials):
        raise ValueError("Cần đối soát credential của revision trong n8n.")
    found = client._request("GET", "/api/v1/workflows", query={"name": workflow_name(company, rev), "limit": "2"}, iso=True)
    if found["data"] or found.get("nextCursor"):
        raise ValueError("Cần đối soát workflow đã tồn tại trong n8n.")
    with store.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        store._require_admin(db, admin)
        store._owned(db, admin, company)
        row = releases.release(db, company, rev)
        callback = db.execute("SELECT 1 FROM iso_callback_credentials WHERE revision_id=?", (rev,)).fetchone()
        if (row["approved_hash"] != fingerprint or digest(json.loads(row["spec_json"])) != fingerprint
                or row["phase"] not in ("uncertain", "failed", "approved")
                or row["credential_id"] or callback or row["remote_id"] or row["smoke_id"]
                or row["base_epoch"] != releases.active(db, company)["row_version"]):
            raise ValueError("Revision có thay đổi hoặc biên nhận cần đối soát.")
        if row["phase"] != "approved":
            db.execute("UPDATE iso_releases SET phase='approved',started=NULL,error='' WHERE revision_id=?", (rev,))
            releases.audit(db, company, rev, admin, "publication_access_restored", fingerprint)


def main():
    import fcntl

    if os.environ.get("PUBLIC_BASE_URL", "").rstrip("/") != "https://congty.tiemnet.fun":
        raise SystemExit("Sai môi trường cấp khóa ISO.")
    if os.environ.get("N8N_INTERNAL_API_URL", "").rstrip("/") not in (
        "http://n8n:5678", "http://liem-n8n:5678", ORIGIN,
    ):
        raise SystemExit("Kiểm tra địa chỉ API nội bộ của instance n8n production.")
    path = Path("/run/neo-iso-setup/api-key")
    worker_path = Path(os.environ["N8N_ISO_API_KEY_FILE"])
    if worker_path != Path("/run/neo-iso/api-key") or not worker_path.parent.samefile(path.parent):
        raise SystemExit("Sai volume lưu khóa ISO.")
    email, password = os.environ["NEO_ADMIN_EMAIL"], os.environ["NEO_ADMIN_PASSWORD"]
    store = Store("/data/ai-neo.sqlite3")
    admin = store.check_credentials(email.strip().casefold(), password)
    with store.connect() as db:
        store._require_admin(db, admin)
        store._owned(db, admin, COMPANY)
        revisions = db.execute("SELECT revision_id FROM iso_releases WHERE company_id=? AND approved_hash=?",
                               (COMPANY, PILOT_REVISION_HASH)).fetchall()
        if len(revisions) != 1:
            raise ValueError("Cần đúng một revision đã duyệt của Liêm Studio.")
    rev = revisions[0][0]
    session = build_opener(ProxyHandler({}), client.NoRedirect(), HTTPCookieProcessor(http.cookiejar.CookieJar()))
    user = owner_request(session, "login", {"emailOrLdapLoginId": email, "password": password})
    if user.get("email", "").casefold() != email.strip().casefold() or not user.get("id"):
        raise ValueError("Chưa xác thực tài khoản n8n.")
    with (path.parent / "provision.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        install_key(session, path)
        restore(store, admin, COMPANY, rev, PILOT_REVISION_HASH, owner_request(session, "credentials"))
    with store.connect() as db:
        row = releases.release(db, COMPANY, rev)
        print(f"Liêm Studio ISO · {rev} · {row['phase']} · {row['approved_hash']}")


if __name__ == "__main__":
    main()
