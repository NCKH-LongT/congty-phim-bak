"""n8n event bridge for private film runs. n8n opens steps; media stays in the vault."""

import json
import time
from urllib.request import Request, build_opener, ProxyHandler

from ai_neo.errors import NotFound
from ai_neo.iso import dispatch
from ai_neo.iso.releases import release, source
from ai_neo.n8n import client
from .vault import WorkflowVault


def _registered(store, company, revision):
    with store.connect() as db:
        row = db.execute("""SELECT r.*,v.relative_path FROM iso_releases r
            JOIN workflow_vaults v ON v.revision_id=r.revision_id
            WHERE r.company_id=? AND r.revision_id=?""",(company,revision)).fetchone()
    if not row or row["phase"] not in ("active","retained"):
        raise NotFound
    vault = WorkflowVault(store.path.parent,company,revision)
    if row["relative_path"].replace('\\', '/') != vault.folder.relative_to(store.path.parent).as_posix():
        raise NotFound
    return vault,row


def snapshot(vault, event):
    with vault.connect() as db:
        steps = {row["step_key"]: dict(row) for row in db.execute(
            "SELECT step_key,state,attempt,review_state FROM steps WHERE run_id=?",(event["run_id"],))}
    states = {key:{"state":row["state"],"attempt":row["attempt"],"rework":0,
                   "ready":row["state"]=="done" and row["review_state"]=="approved"}
              for key,row in steps.items()}
    payload = json.loads(event["payload_json"])
    return {"event_id":event["id"],"event_type":event["kind"],"company_id":vault.company_id,
            "revision_id":vault.revision_id,"run_id":event["run_id"],"steps":states,
            "step_key":payload.get("step_key"),"attempt":payload.get("attempt"),
            "payload_ref":payload.get("artifact_id"),"timestamp":event["created_at"]}


def callback(store, revision, payload):
    company, run_id, event_id = payload.get("company_id"),payload.get("run_id"),payload.get("event_id")
    vault,row = _registered(store,company,revision)
    if payload.get("revision_id") != revision or not isinstance(payload.get("commands"),list):
        raise NotFound
    if not str(payload.get("execution_id","")).isdigit() or len(payload["commands"])>11:
        raise ValueError("Sai execution hoặc lệnh n8n.")
    with vault.connect() as db:
        run = db.execute('SELECT content_category FROM runs WHERE id=?', (run_id,)).fetchone()
        if not run:
            raise NotFound
        category = run['content_category']
    with store.connect() as central:
        policies = {step["step_key"]:step for step in source(central,company,revision)["steps"]}
        assigned = {}
        for key,step in policies.items():
            routes = step.get('category_role_slots', {})
            if routes and category not in routes:
                raise ValueError('Run chưa chọn loại nội dung cần thiết cho phân nhánh.')
            selected_slot = routes.get(category, step['role_slot_id'])
            person = central.execute("""SELECT a.id FROM workflow_role_assignments x
                JOIN agents a ON a.id=x.agent_id AND a.status='active'
                WHERE x.company_id=? AND x.role_slot_id=? AND x.ended_at IS NULL""",
                (company,selected_slot)).fetchone()
            if not person and step.get('fallback_role_slot_id'):
                person = central.execute("""SELECT a.id FROM workflow_role_assignments x
                    JOIN agents a ON a.id=x.agent_id AND a.status='active'
                    JOIN workflow_role_slots s ON s.id=x.role_slot_id AND s.company_id=x.company_id
                    JOIN roles r ON r.id=s.role_id AND r.archived=0
                    WHERE x.company_id=? AND x.role_slot_id=? AND x.ended_at IS NULL AND a.role_id=s.role_id""",
                    (company, step['fallback_role_slot_id'])).fetchone()
            assigned[key] = person[0] if person else ""
    with vault.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        event = db.execute("SELECT * FROM events WHERE id=? AND run_id=?",(event_id,run_id)).fetchone()
        if not event:
            raise NotFound
        if event["receipt_json"]:
            return json.loads(event["receipt_json"])
        steps = {item["step_key"]:dict(item) for item in db.execute("SELECT * FROM steps WHERE run_id=?",(run_id,))}
        issued = []
        for command in payload["commands"]:
            if not isinstance(command,dict) or set(command)!={"step_key","attempt","command_id"}:
                raise ValueError("Sai schema lệnh n8n.")
            key,attempt = command["step_key"],command["attempt"]
            if key not in policies or type(attempt)!=int or attempt!=steps[key]["attempt"]:
                raise ValueError("Lệnh n8n không khớp bước và phiên bản.")
            expected = f"{run_id}/{key}/{attempt}/assign"
            if command["command_id"] != expected:
                raise ValueError("Mã lệnh n8n không khớp.")
            if steps[key]["state"] != "blocked":
                continue
            if any(steps[parent]["state"]!="done" or steps[parent]["review_state"]!="approved"
                   for parent in policies[key]["all_of"]):
                continue
            if not assigned[key]:
                continue
            if db.execute("INSERT OR IGNORE INTO commands(command_id,run_id,step_key,attempt,agent_id) VALUES(?,?,?,?,?)",
                          (expected,run_id,key,attempt,assigned[key])).rowcount:
                db.execute("""UPDATE steps SET state='queued',agent_id=?,updated_at=CURRENT_TIMESTAMP
                    WHERE run_id=? AND step_key=?""",(assigned[key],run_id,key))
                issued.append(expected)
        receipt = {"event_id":event_id,"execution_id":str(payload["execution_id"])[:100],
                   "commands":issued,"ok":True}
        db.execute("UPDATE events SET state='delivered',receipt_json=? WHERE id=?",
                   (json.dumps(receipt),event_id))
        return receipt


def post_event(store, vault, event):
    with store.connect() as db:
        row = release(db,vault.company_id,vault.revision_id)
    dispatch.readback(row,check_editor=False)
    base,_ = client._configuration(iso=True)
    body = snapshot(vault,event)
    request = Request(base+"/webhook/iso-"+vault.revision_id,data=json.dumps(body).encode(),
        headers={"Content-Type":"application/json",
                 "X-ISO-Service":client.run_header_value("iso-event/"+vault.revision_id)})
    with build_opener(ProxyHandler({}),client.NoRedirect()).open(request,timeout=30) as response:
        result = json.loads(response.read(4096))
    with vault.connect() as db:
        receipt = db.execute("SELECT receipt_json FROM events WHERE id=?",(event["id"],)).fetchone()[0]
    if not receipt or result != json.loads(receipt):
        raise ValueError("n8n chưa xác nhận biên nhận callback của run trực tiếp.")


def tick(store):
    now = int(time.time())
    with store.connect() as db:
        revisions = [dict(row) for row in db.execute(
            "SELECT company_id,revision_id FROM workflow_vaults ORDER BY created_at")]
    for item in revisions:
        try:
            vault,_ = _registered(store,item["company_id"],item["revision_id"])
            with vault.connect() as db:
                db.execute("BEGIN IMMEDIATE")
                event = db.execute("""SELECT * FROM events WHERE state IN ('pending','sending')
                    AND available<=? ORDER BY rowid LIMIT 1""",(now,)).fetchone()
                if not event:
                    continue
                event = dict(event)
                db.execute("UPDATE events SET state='sending',tries=tries+1,available=? WHERE id=?",
                           (now+90,event["id"]))
            try:
                post_event(store,vault,event)
            except Exception:
                with vault.connect() as db:
                    db.execute("""UPDATE events SET state='pending',available=?
                        WHERE id=? AND state<>'delivered'""",
                        (now+min(300,2**min(8,event["tries"]+1)),event["id"]))
            return True
        except (NotFound,ValueError):
            continue
    return False
