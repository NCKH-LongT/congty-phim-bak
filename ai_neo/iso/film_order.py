"""Submit the approved production work order through Liêm ISO's normal chat and review APIs."""

import argparse
import json
import os

from ai_neo.store import Store
from ai_neo.agent_chat import respond_to_agent
from ai_neo.iso import releases
from ai_neo.iso.chat import FILM_DRAFT_REQUEST
from ai_neo.iso.spec import digest


COMPANY = "70601289-aa7d-4f8c-b64e-0ac576a924e9"
ORDER = "liem-iso-film-6rooms-20261119"
PILOT_REVISION_HASH = "14ac2f2a5d9b4b8fb9b6ffb38af4800404bf37265c623f34944d463c2a777f1e"


def submit(store, owner, company):
    agent = store.iso_agent_id(owner, company)
    workflow, _, slots = store.iso_workflow_context(owner, company)
    departments = {slot["id"]: slot["department_id"] for slot in slots}
    with store.connect() as db:
        spec = releases.source(db, company, workflow["active_revision_id"])
        steps = spec["steps"]
        if len(steps) != 11 or len({departments[s["role_slot_id"]] for s in steps}) != 6:
            raise ValueError("Quy trình hiện hành chưa có đủ 11 bước thuộc sáu phòng.")
        existing = db.execute(
            "SELECT revision_id FROM iso_releases WHERE company_id=? AND request_key=?", (company, ORDER)
        ).fetchone()
        if not existing and db.execute(
            "SELECT 1 FROM workflow_change_requests WHERE company_id=? AND state IN ('draft','admin_review')",
            (company,),
        ).fetchone():
            raise ValueError("Liêm Studio đã có đề xuất chờ duyệt. Cần đối chiếu với chủ công ty.")

    respond_to_agent(store, owner, company, agent, FILM_DRAFT_REQUEST, ORDER)
    with store.connect() as db:
        result = db.execute(
            """SELECT d.revision_id FROM agent_chat_requests c JOIN iso_releases d
               ON d.company_id=c.company_id AND d.request_key=c.request_id
               WHERE c.company_id=? AND c.user_id=? AND c.agent_id=? AND c.request_id=?
               AND c.status='complete' AND c.question=?""",
            (company, owner, agent, ORDER, FILM_DRAFT_REQUEST),
        ).fetchone()
        if not result:
            raise ValueError("Chưa tìm thấy bản nháp có biên nhận của Liêm ISO.")
        row = releases.release(db, company, result["revision_id"])
        if digest(json.loads(row["spec_json"])) != row["spec_hash"]:
            raise ValueError("Hash bản nháp không khớp.")
    if row["phase"] == "validated":
        releases.decide(store, owner, company, row["revision_id"], row["spec_hash"], "simulate")
    with store.connect() as db:
        saved = releases.release(db, company, row["revision_id"])
        if not existing and (saved["phase"] != "awaiting_approval" or saved["remote_id"]):
            raise ValueError("Chưa xác nhận được bản nháp chờ duyệt.")
        return saved["revision_id"], saved["phase"], saved["spec_hash"]


def enable_for_reviewed_film(store, admin, company, fingerprint):
    with store.connect() as db:
        store._require_admin(db, admin)
        store._owned(db, admin, company)
        reviewed = db.execute(
            """SELECT r.id, r.spec_json FROM workflow_revisions r
               JOIN iso_releases d ON d.revision_id=r.id AND d.company_id=r.company_id
               WHERE r.company_id=? AND r.spec_hash=? AND d.approved_hash=? AND d.approved_by IS NOT NULL
               ORDER BY r.revision_no DESC LIMIT 1""",
            (company, fingerprint, fingerprint),
        ).fetchone()
        if not reviewed or digest(json.loads(reviewed["spec_json"])) != fingerprint:
            raise ValueError("Không tìm thấy bản đã duyệt khớp SHA-256 trong công ty.")
    releases.enable_pilot(store, admin, company)
    workflow, _, _ = store.iso_workflow_context(admin, company)
    if not workflow["pilot_enabled"]:
        raise ValueError("Chưa đọc lại được quyền phát hành của công ty.")
    print(f"ISO pilot enabled, company {company}, revision {reviewed['id']}, SHA-256 {fingerprint}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--enable-reviewed-pilot", action="store_true")
    args = parser.parse_args()
    if os.environ.get("PUBLIC_BASE_URL", "").rstrip("/") != "https://congty.tiemnet.fun":
        raise SystemExit("Sai môi trường của yêu cầu Liêm Studio.")
    store = Store("/data/ai-neo.sqlite3")
    owner = store.check_credentials(os.environ["NEO_ADMIN_EMAIL"].strip().casefold(), os.environ["NEO_ADMIN_PASSWORD"])
    if not owner:
        raise SystemExit("Chưa xác thực được tài khoản vận hành.")
    if args.enable_reviewed_pilot:
        enable_for_reviewed_film(store, owner, COMPANY, PILOT_REVISION_HASH)
        return
    with store.connect() as db:
        store._require_admin(db, owner)
        store._owned(db, owner, COMPANY)
    revision, phase, fingerprint = submit(store, owner, COMPANY)
    print(f"ISO request {ORDER}, company {COMPANY}, revision {revision}, state {phase}, SHA-256 {fingerprint}")


if __name__ == "__main__":
    main()
