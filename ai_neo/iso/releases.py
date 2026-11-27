"""Company-owned draft, approval, deployment and routing transactions."""

import json

from ai_neo.errors import NotFound
from ai_neo.store.common import new_id
from .spec import VERSION, apply_patch, baseline, canonical, digest, simulate


def slots(db, company):
    return {
        r[0]
        for r in db.execute(
            """SELECT s.id FROM workflow_role_slots s JOIN roles r ON r.id=s.role_id
        WHERE s.company_id=? AND r.archived=0 AND r.system_key=''""",
            (company,),
        )
    }


def active(db, company):
    return db.execute("SELECT * FROM company_workflows WHERE company_id=?", (company,)).fetchone()


def source(db, company, revision):
    if not revision:
        return baseline(db, company)
    row = db.execute(
        "SELECT spec_json FROM workflow_revisions WHERE company_id=? AND id=?", (company, revision)
    ).fetchone()
    if not row:
        raise NotFound
    return json.loads(row[0])


def audit(db, company, rev, actor, action, detail=""):
    db.execute(
        "INSERT INTO iso_audit(company_id,revision_id,actor,action,detail) VALUES(?,?,?,?,?)",
        (company, rev, actor, action, detail),
    )


def enable_pilot(store, admin, company):
    with store.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        store._require_admin(db, admin)
        company_row = db.execute("SELECT template,studio_profile FROM companies WHERE id=?", (company,)).fetchone()
        if not company_row:
            raise NotFound
        if not company_row['studio_profile'] and not db.execute(
            "SELECT 1 FROM iso_company_builds WHERE company_id=? AND state='applied'", (company,)
        ).fetchone():
            raise ValueError("Pilot cần công ty đã duyệt và áp dụng đề án tổ chức hoặc quy trình phim.")
        if db.execute(
            "INSERT OR IGNORE INTO iso_pilots(company_id,enabled_by) VALUES(?,?)", (company, admin)
        ).rowcount:
            audit(db, company, None, admin, "pilot_enabled")


def assign(store, owner, company, slot, employee, previous):
    with store.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        store._owned(db, owner, company)
        candidate = db.execute(
            """SELECT a.id FROM agents a JOIN workflow_role_slots s ON s.role_id=a.role_id
            JOIN roles r ON r.id=s.role_id WHERE s.company_id=? AND s.id=? AND a.id=? AND a.company_id=s.company_id
            AND a.status='active' AND a.system_key='' AND r.archived=0 AND r.system_key=''""",
            (company, slot, employee),
        ).fetchone()
        if not candidate:
            raise NotFound
        current = db.execute(
            "SELECT agent_id FROM workflow_role_assignments WHERE role_slot_id=? AND ended_at IS NULL",
            (slot,),
        ).fetchone()
        if (current[0] if current else "") != previous:
            raise ValueError("Vị trí đã có thay đổi. Tải lại để chọn người.")
        if employee == previous:
            return
        db.execute(
            "UPDATE workflow_role_assignments SET ended_at=CURRENT_TIMESTAMP WHERE role_slot_id=? AND ended_at IS NULL",
            (slot,),
        )
        db.execute(
            "INSERT INTO workflow_role_assignments(id,company_id,role_slot_id,agent_id) VALUES(?,?,?,?)",
            (new_id(), company, slot, employee),
        )
        from .runtime import emit_assignment_change
        emit_assignment_change(db, company, slot)
        audit(
            db,
            company,
            None,
            owner,
            "assign",
            canonical({"role_slot_id": slot, "previous": previous, "agent_id": employee}),
        )


def draft(store, owner, company, base, changes, summary, request_key, *, editor_hash=None):
    with store.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        store._owned(db, owner, company)
        previous = db.execute(
            "SELECT revision_id FROM iso_releases WHERE company_id=? AND request_key=?",
            (company, request_key),
        ).fetchone()
        if previous:
            return previous[0]
        flow = active(db, company)
        if base != flow["active_revision_id"]:
            raise ValueError("Revision gốc đã thay đổi. Đọc lại quy trình trước khi sửa.")
        if db.execute(
            "SELECT 1 FROM workflow_change_requests WHERE company_id=? AND state IN ('draft','admin_review')",
            (company,),
        ).fetchone():
            raise ValueError("Đã có đề xuất mở. Xử lý đề xuất đó trước.")
        spec = apply_patch(source(db, company, base), changes, slots(db, company))
        number = db.execute(
            "SELECT COALESCE(MAX(revision_no),0)+1 FROM workflow_revisions WHERE company_id=?", (company,)
        ).fetchone()[0]
        rev = new_id()
        db.execute(
            """INSERT INTO workflow_revisions
            (id,company_id,workflow_id,revision_no,base_revision_id,spec_json,spec_hash,prompt_snapshot,state,created_by)
            VALUES(?,?,?,?,?,?,?,?,'draft',?)""",
            (
                rev,
                company,
                flow["workflow_id"],
                number,
                base,
                canonical(spec),
                digest(spec),
                summary[:2000],
                owner,
            ),
        )
        db.execute(
            """INSERT INTO workflow_change_requests(id,company_id,base_revision_id,draft_revision_id,actor_id)
            VALUES(?,?,?,?,?)""",
            (new_id(), company, base, rev, owner),
        )
        db.execute(
            """INSERT INTO iso_releases(revision_id,company_id,base_epoch,phase,compiler,request_key)
            VALUES(?,?,?,'validated',?,?)""",
            (rev, company, flow["row_version"], VERSION, request_key),
        )
        audit(db, company, rev, owner, "draft", canonical(changes))
        if editor_hash:
            db.execute("INSERT INTO iso_editor_imports VALUES(?,?)", (rev, editor_hash))
            audit(db, company, rev, owner, "editor_import", editor_hash)
        return rev


def release(db, company, rev):
    row = db.execute(
        """SELECT d.*,r.spec_json,r.spec_hash,r.base_revision_id,r.revision_no,r.prompt_snapshot
        FROM iso_releases d JOIN workflow_revisions r ON r.id=d.revision_id
        WHERE d.company_id=? AND d.revision_id=?""",
        (company, rev),
    ).fetchone()
    if not row:
        raise NotFound
    return row


def decide(store, owner, company, rev, expected_hash, operation, reason=""):
    with store.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        store._owned(db, owner, company)
        if (
            operation == "reject"
            and not db.execute("SELECT 1 FROM iso_releases WHERE revision_id=?", (rev,)).fetchone()
        ):
            old = db.execute(
                """SELECT c.id FROM workflow_change_requests c JOIN workflow_revisions r ON r.id=c.draft_revision_id
                WHERE c.company_id=? AND r.id=? AND r.spec_hash=? AND c.state IN ('draft','admin_review')""",
                (company, rev, expected_hash),
            ).fetchone()
            if not old:
                raise NotFound
            db.execute(
                "UPDATE workflow_change_requests SET state='cancelled',decision_reason=? WHERE id=?",
                (reason[:500], old[0]),
            )
            audit(db, company, rev, owner, "rejected", reason[:500])
            return
        row = release(db, company, rev)
        current = active(db, company)
        if expected_hash != row["spec_hash"] or digest(json.loads(row["spec_json"])) != expected_hash:
            raise ValueError("Hash đã thay đổi. Tải lại bản nháp.")
        if operation != "reject" and current["row_version"] != row["base_epoch"]:
            raise ValueError("Quy trình đã đổi phiên bản.")
        phase = row["phase"]
        if operation == "simulate" and phase in ("validated", "awaiting_approval"):
            waves = simulate(json.loads(row["spec_json"]), slots(db, company))
            phase = "awaiting_approval"
            audit(db, company, rev, owner, "simulated", canonical(waves))
        elif operation == "approve" and phase == "awaiting_approval":
            phase = "approved"
            db.execute("UPDATE workflow_revisions SET state='approved' WHERE id=?", (rev,))
            db.execute(
                "UPDATE iso_releases SET approved_by=?,approved_hash=? WHERE revision_id=?",
                (owner, expected_hash, rev),
            )
            db.execute(
                "UPDATE workflow_change_requests SET state='approved' WHERE draft_revision_id=?", (rev,)
            )
        elif operation == "reject" and phase in ("validated", "awaiting_approval", "approved"):
            phase = "rejected"
            db.execute(
                "UPDATE workflow_change_requests SET state='cancelled',decision_reason=? WHERE draft_revision_id=?",
                (reason[:500], rev),
            )
        elif (
            operation == "publish"
            and phase in ("approved", "failed")
            and row["approved_hash"] == expected_hash
        ):
            if not db.execute("SELECT 1 FROM iso_pilots WHERE company_id=?", (company,)).fetchone():
                raise ValueError("Admin cần bật pilot cho công ty tại Quản trị n8n trước khi phát hành.")
            if db.execute(
                "SELECT 1 FROM iso_releases WHERE company_id=? AND phase IN ('queued','deploying','uncertain','reconciling')",
                (company,),
            ).fetchone():
                raise ValueError("Đã có đợt phát hành cần hoàn tất hoặc đối soát.")
            simulate(json.loads(row["spec_json"]), slots(db, company))
            phase = "queued"
        else:
            raise ValueError("Quyết định không phù hợp trạng thái revision.")
        db.execute("UPDATE iso_releases SET phase=? WHERE revision_id=?", (phase, rev))
        audit(db, company, rev, owner, phase, expected_hash)


def admission(store, owner, company, revision, paused):
    with store.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        store._owned(db, owner, company)
        flow = active(db, company)
        if not revision or flow["active_revision_id"] != revision:
            raise ValueError("Revision nhận việc đã thay đổi.")
        state = "paused" if paused else "open"
        db.execute("UPDATE company_workflows SET admission_state=? WHERE company_id=?", (state, company))
        audit(db, company, revision, owner, state)


def dashboard(store, owner, company):
    with store.connect() as db:
        store._owned(db, owner, company)
        rows = [
            dict(release(db, company, r[0]))
            for r in db.execute(
                "SELECT revision_id FROM iso_releases WHERE company_id=? ORDER BY rowid DESC LIMIT 30",
                (company,),
            )
        ]
        for row in rows:
            base = source(db, company, row["base_revision_id"])
            spec = json.loads(row["spec_json"])
            originals = {s["step_key"]: s for s in base["steps"]}
            row["waves"] = simulate(spec, {slot for s in spec["steps"]
                for slot in (s["role_slot_id"], s.get("fallback_role_slot_id", ""),
                             *s.get("category_role_slots", {}).values()) if slot})
            row["diff"] = [
                (s["step_key"], field, originals[s["step_key"]].get(field, ""), value)
                for s in spec["steps"]
                for field, value in s.items()
                if field != "contract" and value != originals[s["step_key"]].get(field, "")
            ]
        runs = db.execute(
            """SELECT p.id,p.title,i.revision_id,(SELECT count(*) FROM workflow_jobs j WHERE j.plan_id=p.id AND j.status='done') done,
            (SELECT group_concat(step_key || '#' || attempt || ' → ' || a.name, ', ') FROM iso_commands c JOIN agents a ON a.id=c.agent_id WHERE c.plan_id=p.id) commands,
            (SELECT group_concat(step_key) FROM iso_waiting w WHERE w.plan_id=p.id) waiting
            FROM studio_plans p JOIN iso_plan_runs i ON i.plan_id=p.id WHERE p.company_id=? ORDER BY p.rowid DESC LIMIT 30""",
            (company,),
        ).fetchall()
        events = db.execute(
            """SELECT e.* FROM iso_events e JOIN iso_releases r ON e.revision_id=r.revision_id
            WHERE r.company_id=? ORDER BY e.rowid DESC LIMIT 25""",
            (company,),
        ).fetchall()
        logs = db.execute(
            "SELECT * FROM iso_audit WHERE company_id=? ORDER BY id DESC LIMIT 15", (company,)
        ).fetchall()
        return rows, runs, events, logs
