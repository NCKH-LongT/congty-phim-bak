"""Transactional bridge between immutable n8n revisions and Studio film jobs."""

import hmac
import json
from uuid import uuid4

from ai_neo.errors import NotFound
from ai_neo.n8n.client import run_header_value
from .releases import active, release, source, slots
from .spec import simulate


def key_for(rev):
    return run_header_value("iso-callback/" + rev)


def emit(db, rev, plan, kind, step=None, attempt=None, ref=None):
    event = str(uuid4())
    db.execute(
        """INSERT INTO iso_events(id,revision_id,plan_id,kind,step_key,attempt,payload_ref)
        VALUES(?,?,?,?,?,?,?)""",
        (event, rev, plan, kind, step, attempt, ref),
    )
    return event


def emit_assignment_change(db, company, slot):
    """Wake waiting legacy runs for either the primary or approved backup slot."""
    for row in db.execute('''SELECT w.plan_id,w.step_key,w.role_slot_id,i.revision_id,v.spec_json
        FROM iso_waiting w JOIN iso_plan_runs i USING(plan_id)
        JOIN workflow_revisions v ON v.id=i.revision_id WHERE v.company_id=?''', (company,)).fetchall():
        step = next((s for s in json.loads(row['spec_json'])['steps'] if s['step_key'] == row['step_key']), {})
        if slot in (row['role_slot_id'], step.get('fallback_role_slot_id')):
            emit(db, row['revision_id'], row['plan_id'], 'assignment.changed', row['step_key'])


def pin(db, company, plan):
    flow = active(db, company)
    if not flow or flow["execution_owner"] != "n8n":
        return None
    if flow["admission_state"] != "open":
        raise ValueError("Phòng ISO đã tạm dừng nhận kế hoạch mới.")
    rev = flow["active_revision_id"]
    if release(db, company, rev)["phase"] != "active":
        raise ValueError("Deployment chưa sẵn sàng.")
    spec = source(db, company, rev)
    simulate(spec, slots(db, company))
    if any(s.get('category_role_slots') for s in spec['steps']):
        raise ValueError('Nhánh theo loại nội dung chỉ hỗ trợ run Dựng phim trực tiếp.')
    db.execute("INSERT INTO iso_plan_runs VALUES(?,?)", (plan, rev))
    emit(db, rev, plan, "run.started", ref=plan)
    return {s["step_key"]: s for s in spec["steps"]}


def run_steps(db, plan):
    return {
        r["node_key"]: dict(r)
        for r in db.execute(
            """SELECT j.id,j.node_key,j.status,j.input_revision,
        (SELECT count(*) FROM iso_reworks c WHERE c.plan_id=j.plan_id AND c.step_key=j.node_key) AS rework,
        (SELECT review_decision FROM workflow_runs w WHERE w.job_id=j.id AND w.input_revision=j.input_revision
         ORDER BY w.rowid DESC LIMIT 1) decision FROM workflow_jobs j WHERE j.plan_id=?""",
            (plan,),
        )
    }


def snapshot(db, event):
    rows = run_steps(db, event["plan_id"])
    policies = {s["step_key"]: s for s in source(db, event["company_id"], event["revision_id"])["steps"]}
    states = {
        k: {"state": r["status"], "attempt": r["input_revision"], "rework": r["rework"]}
        for k, r in rows.items()
    }
    for k, r in rows.items():
        states[k]["ready"] = r["status"] == "done" and r["decision"] in (
            ["approved"] if policies[k]["review"] == "owner" else ["approved", "auto_passed"]
        )
    return {
        "event_id": event["id"],
        "event_type": event["kind"],
        "company_id": event["company_id"],
        "revision_id": event["revision_id"],
        "run_id": event["plan_id"],
        "steps": states,
        "step_key": event["step_key"],
        "attempt": event["attempt"],
        "payload_ref": event["payload_ref"],
        "timestamp": event["created_at"],
    }


def step_policy(db, plan, key):
    if not plan:
        return None
    row = db.execute(
        """SELECT v.spec_json FROM iso_plan_runs i JOIN workflow_revisions v ON v.id=i.revision_id
        WHERE i.plan_id=?""",
        (plan,),
    ).fetchone()
    return next(s for s in json.loads(row[0])["steps"] if s["step_key"] == key) if row else None


def owner_review(db, job):
    policy = step_policy(db, job["plan_id"], job["node_key"])
    return bool(policy and policy["review"] == "owner")


def callback(store, revision, token, payload):
    if (
        not token.isascii()
        or not hmac.compare_digest(key_for(revision), token)
        or not isinstance(payload, dict)
    ):
        raise NotFound
    with store.connect() as db:
        legacy_event = db.execute("SELECT 1 FROM iso_events WHERE id=? AND revision_id=?",
                                  (payload.get("event_id"),revision)).fetchone()
    if not legacy_event:
        from ai_neo.direct_film.runtime import callback as direct_callback
        return direct_callback(store,revision,payload)
    with store.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        event = db.execute(
            """SELECT e.*,d.company_id,d.phase FROM iso_events e JOIN iso_releases d USING(revision_id)
            WHERE e.id=? AND e.revision_id=?""",
            (payload.get("event_id"), revision),
        ).fetchone()
        if not event or (payload.get("company_id"), payload.get("revision_id"), payload.get("run_id")) != (
            event["company_id"],
            revision,
            event["plan_id"],
        ):
            raise NotFound
        if event["receipt"]:
            return json.loads(event["receipt"])
        commands = payload.get("commands")
        if (
            not str(payload.get("execution_id", "")).isascii()
            or not str(payload.get("execution_id", "")).isdigit()
        ):
            raise ValueError("Thiếu mã execution n8n.")
        if not isinstance(commands, list) or len(commands) > 11:
            raise ValueError("Lệnh n8n không hợp lệ.")
        plan, company = event["plan_id"], event["company_id"]
        issued_commands = []
        if plan:
            if event["phase"] not in ("active", "retained"):
                raise ValueError("Revision chưa được triển khai.")
            cancelled = db.execute(
                """SELECT p.cancelled_at,p.frozen_at FROM studio_plans p JOIN iso_plan_runs i ON i.plan_id=p.id
                   WHERE p.id=? AND p.company_id=? AND i.revision_id=?""",
                (plan, company, revision),
            ).fetchone()
            if not cancelled:
                raise NotFound
            spec = source(db, company, revision)
            policies = {s["step_key"]: s for s in spec["steps"]}
            states = run_steps(db, plan)
            for command in commands if not (cancelled[0] or cancelled[1]) else []:
                if (
                    not isinstance(command, dict)
                    or set(command) != {"step_key", "attempt", "command_id"}
                    or type(command["attempt"]) != int
                ):
                    raise ValueError("Sai schema lệnh mở bước.")
                target = command["step_key"]
                if not isinstance(target, str) or target not in policies:
                    raise ValueError("Bước ngoài revision.")
                if (
                    states[target]["status"] in ("blocked", "rejected")
                    and states[target]["input_revision"] == command["attempt"]
                ):
                    number = command["attempt"] + int(states[target]["status"] == "rejected")
                    if command["command_id"] != f"{plan}/{target}/{number}/assign":
                        if (
                            command["command_id"] == f"{plan}/{target}/{command['attempt']}/assign"
                            and number != command["attempt"]
                        ):
                            continue
                        raise ValueError("Mã lệnh không khớp phiên bản.")
                if issue(store, db, plan, target, command["attempt"], policies, states, company):
                    issued_commands.append(command["command_id"])
            store._sync_studio_office(db, plan)
        elif (
            commands
            or event["kind"] != "smoke"
            or event["phase"] not in ("deploying", "reconciling", "uncertain")
        ):
            raise ValueError("Smoke không được tạo việc.")
        receipt = {
            "event_id": event["id"],
            "execution_id": str(payload["execution_id"])[:100],
            "commands": issued_commands,
            "ok": True,
        }
        db.execute(
            "UPDATE iso_events SET receipt=?,execution_id=?,state='delivered',error='' WHERE id=?",
            (json.dumps(receipt), receipt["execution_id"], event["id"]),
        )
        return receipt


def issue(store, db, plan, key, attempt, policies, states, company):
    step, job = policies[key], states[key]
    if job["input_revision"] != attempt or job["status"] not in ("blocked", "rejected"):
        return
    if any(
        states[k]["status"] != "done"
        or states[k]["decision"]
        not in (["approved"] if policies[k]["review"] == "owner" else ["approved", "auto_passed"])
        for k in step["all_of"]
    ):
        return
    rework = job["status"] == "rejected"
    if rework and job["rework"] >= step["max_rework"]:
        return
    attempt += int(rework)
    store.sync_iso_role_slots(db, company)
    slot = step["role_slot_id"]
    def assigned(slot_id):
        return db.execute(
        """SELECT a.id FROM workflow_role_assignments x JOIN agents a ON a.id=x.agent_id
        JOIN workflow_role_slots s ON s.id=x.role_slot_id JOIN roles r ON r.id=s.role_id
        WHERE x.role_slot_id=? AND x.company_id=? AND x.ended_at IS NULL AND a.role_id=s.role_id
        AND r.archived=0 AND a.status='active'""",
        (slot_id, company),
        ).fetchone()
    person = assigned(slot)
    fallback = step.get('fallback_role_slot_id', '')
    if not person and fallback:
        person = assigned(fallback)
    if not person:
        db.execute("INSERT OR IGNORE INTO iso_waiting VALUES(?,?,?)", (plan, key, slot))
        return
    issued = db.execute(
        "INSERT OR IGNORE INTO iso_commands VALUES(?,?,?,?,?)", (plan, key, attempt, person[0], job["id"])
    )
    if issued.rowcount:
        if rework:
            db.execute("INSERT INTO iso_reworks VALUES(?,?,?)", (plan, key, attempt))
        db.execute(
            """UPDATE workflow_jobs SET status='queued',agent_id=?,input_revision=?,
            result_text='',review_snapshot='',error_text='',discord_notified=0,updated_at=CURRENT_TIMESTAMP WHERE id=?""",
            (person[0], attempt, job["id"]),
        )
        db.execute("DELETE FROM iso_waiting WHERE plan_id=? AND step_key=?", (plan, key))
        contract = step["contract"]
        inputs = (
            ", ".join(i["step_key"] + " (" + i["artifact"] + ")" for i in contract["inputs"])
            or "brief của chủ công ty"
        )
        from ai_neo.studio_pipeline.contracts import NODE_MAP

        targets = ", ".join(k for k, s in policies.items() if key in s["all_of"]) or "chủ công ty"
        store._mail(
            db,
            company,
            None,
            "work",
            NODE_MAP[key][1],
            f"Nhận từ {inputs}. Đầu ra cần giao: {contract['output_schema']}. "
            f"Bàn giao tới {targets} sau khi đủ đầu vào và quyết định duyệt. Lượt {attempt}.",
            job_id=job["id"],
            recipient_agent_id=person[0],
        )
        return True
