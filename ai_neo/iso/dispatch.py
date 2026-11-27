"""n8n deployment and durable delivery. Never retry an ambiguous create."""

import json
import time
from urllib.error import HTTPError
from urllib.request import Request, build_opener, ProxyHandler

from ai_neo.n8n import client
from .graph import compile_graph, editor_patch, graph_hash, workflow_name
from .releases import active, audit, draft, release
from .runtime import emit, key_for, snapshot
from .spec import VERSION, digest


class DeploymentBlocked(ValueError):
    """The candidate has not been written, so retrying preflight is safe."""


def readback(row, *, published=True, check_editor=True):
    remote = client.fetch_workflow_data(row["remote_id"], iso=True)
    settings = remote.get("settings") or {}
    if (
        (check_editor and graph_hash(remote) != row["compiled_hash"])
        or settings.get("executionOrder") != "v1"
        or (check_editor and set(settings) - {"executionOrder", "binaryMode"})
        or (check_editor and settings.get("binaryMode") not in (None, "separate"))
        or remote["name"] != workflow_name(row["company_id"], row["revision_id"])
    ):
        raise ValueError("Graph trên n8n khác bản đã duyệt.")
    if published:
        live = remote.get("activeVersion") or {}
        if (
            not remote.get("activeVersionId")
            or live.get("versionId") != remote["activeVersionId"]
            or (row["remote_version"] and row["remote_version"] != live["versionId"])
            or graph_hash(live) != row["compiled_hash"]
        ):
            raise ValueError("Bản n8n đang bật khác revision đã duyệt.")
    return remote


def post_event(store, event_id):
    with store.connect() as db:
        event = db.execute(
            """SELECT e.*,d.company_id FROM iso_events e JOIN iso_releases d USING(revision_id)
            WHERE e.id=?""",
            (event_id,),
        ).fetchone()
        row = release(db, event["company_id"], event["revision_id"])
        body = snapshot(db, event)
    readback(row, check_editor=False)
    base, _ = client._configuration(iso=True)
    rev = event["revision_id"]
    request = Request(
        base + "/webhook/iso-" + rev,
        data=json.dumps(body).encode(),
        headers={
            "Content-Type": "application/json",
            "X-ISO-Service": client.run_header_value("iso-event/" + rev),
        },
    )
    with build_opener(ProxyHandler({}), client.NoRedirect()).open(request, timeout=30) as response:
        result = json.loads(response.read(4096))
    with store.connect() as db:
        receipt = db.execute("SELECT receipt FROM iso_events WHERE id=?", (event_id,)).fetchone()[0]
    if not receipt or result != json.loads(receipt):
        raise ValueError("Chưa xác nhận biên nhận callback của n8n.")


def saved(store, company, revision):
    with store.connect() as db:
        return release(db, company, revision)


def inspect(store, owner, company, rev):
    with store.connect() as db:
        store._owned(db, owner, company)
        row = release(db, company, rev)
        event = db.execute(
            """SELECT execution_id FROM iso_events WHERE revision_id=? AND receipt IS NOT NULL
            ORDER BY rowid DESC LIMIT 1""",
            (rev,),
        ).fetchone()
    try:
        remote = readback(row)
        detail = "Graph khớp · version " + remote["activeVersionId"]
        if event and event[0]:
            try:
                execution = client._request("GET", "/api/v1/executions/" + event[0], iso=True)
                if (
                    str(execution.get("workflowId")) != row["remote_id"]
                    or str(execution.get("id")) != event[0]
                ):
                    raise ValueError("Sai workflow.")
                detail += f" · execution {event[0]}: {execution.get('status', '')}"
            except ValueError:
                detail += f" · execution {event[0]} có biên nhận Studio, API chưa xác nhận trạng thái."
    except (ValueError, KeyError, OSError, RuntimeError):
        detail = "Chưa xác minh được graph đang bật. Kiểm tra API, version và thay đổi trong editor."
    with store.connect() as db:
        audit(db, company, rev, owner, "inspect", detail)


def switch(db, company, rev, owner, epoch, reason):
    current = active(db, company)
    if current["row_version"] != epoch:
        raise ValueError("Revision nhận việc đã đổi.")
    db.execute("UPDATE iso_releases SET phase='retained' WHERE company_id=? AND phase='active'", (company,))
    db.execute("UPDATE iso_releases SET phase='active',error='' WHERE revision_id=?", (rev,))
    db.execute(
        """UPDATE company_workflows SET execution_owner='n8n',active_revision_id=?,row_version=row_version+1
        WHERE company_id=?""",
        (rev, company),
    )
    audit(db, company, rev, owner, "active", reason)


def import_editor(store, owner, company, rev):
    with store.connect() as db:
        store._owned(db, owner, company)
        row = release(db, company, rev)
        if row["phase"] != "active":
            raise ValueError("Chọn revision đang áp dụng.")
    remote = readback(row, check_editor=False)
    observed = graph_hash(remote)
    return draft(
        store,
        owner,
        company,
        rev,
        editor_patch(remote, json.loads(row["spec_json"])),
        "Nhập thay đổi vị trí, duyệt và bàn giao từ ghi chú của editor n8n.",
        "editor/" + rev + "/" + observed,
        editor_hash=observed,
    )


def verify_base(store, company, row):
    if not row["base_revision_id"]:
        return
    with store.connect() as db:
        imported = db.execute(
            "SELECT observed_hash FROM iso_editor_imports WHERE revision_id=?", (row["revision_id"],)
        ).fetchone()
    base = saved(store, company, row["base_revision_id"])
    remote = readback(base, check_editor=not imported)
    if imported and graph_hash(remote) != imported[0]:
        raise ValueError("Editor đã đổi sau khi soạn đề xuất. Đối chiếu lại.")


def deploy(store, company, rev, reconcile=False):
    row = saved(store, company, rev)
    spec = json.loads(row["spec_json"])
    if row["approved_hash"] != digest(spec) or row["compiler"] != VERSION:
        raise ValueError("Bản đã duyệt khác spec hoặc compiler hiện tại.")
    if spec.get("company_id") != company:
        raise ValueError("Đặc tả thuộc công ty khác.")
    try:
        client._configuration(iso=True)
        key_for(rev)
        verify_base(store, company, row)
    except ValueError as error:
        if not reconcile and not row["credential_id"] and not row["remote_id"]:
            raise DeploymentBlocked(str(error)) from error
        raise
    credential = row["credential_id"]
    if not credential:
        if reconcile:
            raise ValueError("Chưa có biên nhận tạo credential. Kiểm tra credential ISO trong editor.")
        try:
            credential = client.create_header_credential(
                f"ISO {rev}", "X-ISO-Service", client.run_header_value("iso-event/" + rev), iso=True
            )
        except client.N8nAccessDenied as error:
            raise DeploymentBlocked(str(error)) from error
        with store.connect() as db:
            db.execute("UPDATE iso_releases SET credential_id=? WHERE revision_id=?", (credential, rev))
    with store.connect() as db:
        callback_credential = db.execute(
            "SELECT remote_id FROM iso_callback_credentials WHERE revision_id=?", (rev,)
        ).fetchone()
    if callback_credential:
        callback_credential = callback_credential[0]
    elif reconcile:
        raise ValueError(
            "Chưa có biên nhận credential callback. Đối chiếu trong editor trước khi phát hành lại."
        )
    else:
        callback_credential = client.create_header_credential(
            "ISO callback " + rev, "X-ISO-Service", key_for(rev), iso=True
        )
        with store.connect() as db:
            db.execute("INSERT INTO iso_callback_credentials VALUES(?,?)", (rev, callback_credential))
    graph = compile_graph(company, rev, spec, credential, callback_credential)
    if not row["remote_id"]:
        if reconcile:
            found = client._request("GET", "/api/v1/workflows", query={"name": graph["name"], "limit": "2"}, iso=True)
            matches = [r["id"] for r in found["data"] if r["name"] == graph["name"]]
            if len(matches) != 1 or found.get("nextCursor"):
                raise ValueError(
                    "Không tìm thấy duy nhất candidate theo mã revision. Cần kiểm tra trong editor."
                )
            remote_id = matches[0]
        else:
            remote_id = client.create_workflow(graph, iso=True)
        with store.connect() as db:
            db.execute(
                "UPDATE iso_releases SET remote_id=?,compiled_hash=? WHERE revision_id=?",
                (remote_id, graph_hash(graph), rev),
            )
    row = saved(store, company, rev)
    candidate = readback(row, published=False)
    if not candidate.get("activeVersionId"):
        client.publish_workflow(row["remote_id"], iso=True)
    remote = readback(row)
    with store.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        smoke = row["smoke_id"] or emit(db, rev, None, "smoke")
        db.execute("UPDATE iso_releases SET smoke_id=? WHERE revision_id=?", (smoke, rev))
    for delay in (0, 1, 2, 4):
        if delay:
            time.sleep(delay)
        try:
            post_event(store, smoke)
            break
        except HTTPError as error:
            if delay == 4 or error.code not in (404, 502, 503, 504):
                raise ValueError(f"Webhook smoke trả HTTP {error.code}; kiểm tra execution n8n.") from error
    readback(row)
    verify_base(store, company, row)
    from ai_neo.direct_film import WorkflowVault
    vault = WorkflowVault(store.path.parent, company, rev)
    vault.prepare(row["remote_id"])
    with store.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        if release(db, company, rev)["phase"] not in ("deploying", "reconciling"):
            raise ValueError("Đợt phát hành đã thay đổi.")
        db.execute(
            "UPDATE iso_releases SET remote_version=? WHERE revision_id=?", (remote["activeVersionId"], rev)
        )
        db.execute("""INSERT OR IGNORE INTO workflow_vaults(company_id,revision_id,relative_path)
            VALUES(?,?,?)""", (company,rev,str(vault.folder.relative_to(store.path.parent))))
        switch(db, company, rev, row["approved_by"], row["base_epoch"], "publish " + row["approved_hash"])


def rollback(store, owner, company, rev, epoch, reason):
    if not reason.strip():
        raise ValueError("Nhập lý do khôi phục.")
    with store.connect() as db:
        store._owned(db, owner, company)
        row = release(db, company, rev)
        if row["phase"] != "retained" or row["compiler"] != VERSION:
            raise ValueError("Revision không còn deployment tương thích.")
    readback(row)
    with store.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        store._owned(db, owner, company)
        if db.execute(
            "SELECT 1 FROM iso_releases WHERE company_id=? AND phase IN ('queued','deploying','uncertain','reconciling')",
            (company,),
        ).fetchone():
            raise ValueError("Có deployment cần hoàn tất trước khi khôi phục.")
        switch(db, company, rev, owner, epoch, reason[:500])


def repair_candidate(store, owner, company, rev, expected_hash):
    with store.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        store._owned(db, owner, company)
        row = release(db, company, rev)
        spec = json.loads(row["spec_json"])
        callback = db.execute(
            "SELECT remote_id FROM iso_callback_credentials WHERE revision_id=?", (rev,)
        ).fetchone()
        if (
            row["phase"] != "uncertain"
            or row["remote_version"]
            or not row["remote_id"]
            or not callback
            or expected_hash != row["approved_hash"]
            or expected_hash != digest(spec)
        ):
            raise ValueError("Candidate chưa đủ biên nhận để sửa theo bản đã duyệt.")
        db.execute(
            "UPDATE iso_releases SET phase='deploying',started=? WHERE revision_id=?", (int(time.time()), rev)
        )
        audit(db, company, rev, owner, "repair_candidate", expected_hash)
    try:
        candidate = client.fetch_workflow_data(row["remote_id"], iso=True)
        if (
            candidate["name"] != workflow_name(company, rev)
            or candidate.get("active")
            or candidate.get("activeVersionId")
        ):
            raise ValueError("Chỉ sửa candidate đúng revision chưa được bật.")
        graph = compile_graph(company, rev, spec, row["credential_id"], callback[0])
        if graph_hash(graph) != row["compiled_hash"]:
            raise ValueError("Compiler khác bản đã duyệt.")
        client._request("PUT", "/api/v1/workflows/" + row["remote_id"], graph, iso=True)
        readback(row, published=False)
    finally:
        with store.connect() as db:
            db.execute(
                "UPDATE iso_releases SET phase='uncertain' WHERE revision_id=? AND phase='deploying'", (rev,)
            )
    reconcile(store, owner, company, rev)


def close_missing_candidate(store, owner, company, rev, reason):
    if not reason.strip():
        raise ValueError("Nhập lý do đóng đợt phát hành.")
    with store.connect() as db:
        store._owned(db, owner, company)
        row = release(db, company, rev)
        if row["phase"] != "uncertain" or row["remote_id"]:
            raise ValueError("Chỉ đóng đợt chưa có biên nhận workflow.")
    result = client._request(
        "GET", "/api/v1/workflows", query={"name": workflow_name(company, rev), "limit": "2"}, iso=True
    )
    if result.get("data") != [] or result.get("nextCursor"):
        raise ValueError("n8n còn candidate hoặc chưa xác nhận danh sách. Chọn đối soát.")
    with store.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        changed = db.execute(
            """UPDATE iso_releases SET phase='rejected' WHERE revision_id=? AND company_id=?
            AND phase='uncertain' AND remote_id IS NULL""",
            (rev, company),
        )
        if changed.rowcount != 1:
            raise ValueError("Đợt phát hành đã thay đổi.")
        db.execute(
            "UPDATE workflow_change_requests SET state='cancelled',decision_reason=? WHERE draft_revision_id=?",
            (reason[:500], rev),
        )
        audit(db, company, rev, owner, "closed_without_workflow", reason[:500])


def reconcile(store, owner, company, rev):
    with store.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        store._owned(db, owner, company)
        if release(db, company, rev)["phase"] != "uncertain":
            raise ValueError("Chỉ đối soát đợt phát hành chưa xác nhận.")
        db.execute("UPDATE iso_releases SET phase='reconciling',started=NULL WHERE revision_id=?", (rev,))
        audit(db, company, rev, owner, "reconcile")


def tick(store):
    now = int(time.time())
    with store.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        db.execute(
            """UPDATE iso_releases SET phase='uncertain',error='Worker bị gián đoạn; cần đối soát.'
            WHERE phase IN ('deploying','reconciling') AND started<?""",
            (now - 300,),
        )
        row = db.execute("""SELECT * FROM iso_releases WHERE phase='queued' OR
            (phase='reconciling' AND started IS NULL) ORDER BY rowid LIMIT 1""").fetchone()
        if row:
            phase = "reconciling" if row["phase"] == "reconciling" else "deploying"
            db.execute(
                "UPDATE iso_releases SET started=?,phase=? WHERE revision_id=?",
                (now, phase, row["revision_id"]),
            )
        else:
            event = db.execute(
                """SELECT id,tries FROM iso_events WHERE plan_id IS NOT NULL AND
                state IN ('pending','sending') AND available<=? ORDER BY rowid LIMIT 1""",
                (now,),
            ).fetchone()
            if event:
                db.execute(
                    "UPDATE iso_events SET state='sending',available=?,tries=tries+1 WHERE id=?",
                    (now + 90, event["id"]),
                )
            else:
                waiting = db.execute("""SELECT DISTINCT w.plan_id,i.revision_id FROM iso_waiting w
                    JOIN iso_plan_runs i USING(plan_id) JOIN studio_plans p ON p.id=i.plan_id AND p.cancelled_at=''
                    JOIN workflow_role_assignments x ON x.role_slot_id=w.role_slot_id AND x.ended_at IS NULL
                    JOIN agents a ON a.id=x.agent_id AND a.status='active' WHERE NOT EXISTS(
                    SELECT 1 FROM iso_events e WHERE e.plan_id=w.plan_id AND e.state<>'delivered') LIMIT 1""").fetchone()
                if waiting:
                    emit(db, waiting["revision_id"], waiting["plan_id"], "assignment.changed")
                return bool(waiting)
    if row:
        try:
            deploy(store, row["company_id"], row["revision_id"], phase == "reconciling")
        except Exception as err:
            message = (
                str(err)[:500]
                if isinstance(err, ValueError)
                else f"API chưa xác nhận ({type(err).__name__}); cần đối soát."
            )
            phase = "failed" if isinstance(err, DeploymentBlocked) else "uncertain"
            with store.connect() as db:
                db.execute(
                    "UPDATE iso_releases SET phase=?,error=? WHERE revision_id=? AND phase IN ('deploying','reconciling')",
                    (phase, message, row["revision_id"]),
                )
                audit(db, row["company_id"], row["revision_id"], "worker", phase, message)
    else:
        try:
            post_event(store, event["id"])
        except Exception:
            with store.connect() as db:
                db.execute(
                    """UPDATE iso_events SET state='pending',error='Chưa có biên nhận; đang đối soát.',
                    available=? WHERE id=? AND receipt IS NULL""",
                    (now + min(300, 2 ** min(8, event["tries"] + 1)), event["id"]),
                )
    return True


def worker(store, stopping):
    while not stopping.is_set():
        try:
            busy = tick(store)
            from ai_neo.direct_film.runtime import tick as direct_tick
            busy = direct_tick(store) or busy
        except Exception:
            import logging

            logging.getLogger(__name__).exception("ISO worker")
            busy = False
        stopping.wait(0.1 if busy else 2)
