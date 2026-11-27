"""Workflow authoring invariants and optional end-to-end test against an isolated 2.48.4 instance."""

from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from uuid import uuid4

from ai_neo.agent_chat import respond_to_agent
from ai_neo.iso import dispatch, graph, releases, runtime
from ai_neo.iso.spec import baseline
from ai_neo.store import Store, NotFound

PROMPT = "Thêm duyệt trước phòng Quay, nếu từ chối trả gói prompt về Kỹ thuật"


class WorkflowFixture:
    def setup_company(self):
        with self.store.connect() as db:
            self.owner = db.execute("SELECT id FROM users WHERE role='admin'").fetchone()[0]
        self.co = self.store.create_company(self.owner, "ISO fixture " + str(uuid4())[:8], "liem_movie_v1")
        releases.enable_pilot(self.store, self.owner, self.co)

    def propose(self, base=None, patch_data=None):
        if patch_data:
            return releases.draft(self.store, self.owner, self.co, base, patch_data, "fixture", str(uuid4()))
        response = respond_to_agent(
            self.store,
            self.owner,
            self.co,
            self.store.iso_agent_id(self.owner, self.co),
            PROMPT,
            str(uuid4()),
        )
        self.assertIn("Đã lưu bản nháp", response["answer"])
        return releases.dashboard(self.store, self.owner, self.co)[0][0]["revision_id"]

    def decide(self, rev, *operations):
        row = dispatch.saved(self.store, self.co, rev)
        for op in operations:
            releases.decide(self.store, self.owner, self.co, rev, row["spec_hash"], op)


class WorkflowTests(WorkflowFixture, unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = Store(Path(temp.name) / "iso.sqlite")
        self.setup_company()

    def test_approved_fallback_slot_only_used_when_primary_unavailable(self):
        self.enterContext(patch('ai_neo.film_mcp.config.legacy_film_enabled', return_value=True))
        with self.store.connect() as db:
            spec = baseline(db, self.co)
            main = spec['steps'][0]['role_slot_id']
            backup = next(s['role_slot_id'] for s in spec['steps'] if s['role_slot_id'] != main)
            primary = db.execute("SELECT agent_id FROM workflow_role_assignments WHERE role_slot_id=? AND ended_at IS NULL", (main,)).fetchone()[0]
            replacement = db.execute("SELECT agent_id FROM workflow_role_assignments WHERE role_slot_id=? AND ended_at IS NULL", (backup,)).fetchone()[0]
        revision = self.propose(patch_data=[{'step_key':'brief', 'set':{'fallback_role_slot_id':backup}}])
        self.decide(revision, 'simulate', 'approve')
        plan = self.store.create_studio_plan(self.owner, self.co, 'Fallback fixture', 'Fixture', film_sync=False)
        with self.store.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            db.execute('INSERT INTO iso_plan_runs(plan_id,revision_id) VALUES(?,?)', (plan, revision))
            db.execute("UPDATE workflow_jobs SET status='blocked' WHERE plan_id=? AND node_key='brief'", (plan,))
            policies = {s['step_key']:s for s in releases.source(db,self.co,revision)['steps']}
            states = runtime.run_steps(db, plan)
            self.assertTrue(runtime.issue(self.store,db,plan,'brief',states['brief']['input_revision'],policies,states,self.co))
            self.assertEqual(db.execute("SELECT agent_id FROM iso_commands WHERE plan_id=? AND step_key='brief'", (plan,)).fetchone()[0], primary)
        plan2 = self.store.create_studio_plan(self.owner, self.co, 'Fallback fixture 2', 'Fixture', film_sync=False)
        with self.store.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            db.execute('INSERT INTO iso_plan_runs(plan_id,revision_id) VALUES(?,?)', (plan2, revision))
            db.execute("UPDATE agents SET status='fired' WHERE id=?", (primary,))
            db.execute("UPDATE workflow_jobs SET status='blocked' WHERE plan_id=? AND node_key='brief'", (plan2,))
            states = runtime.run_steps(db, plan2)
            self.assertTrue(runtime.issue(self.store,db,plan2,'brief',states['brief']['input_revision'],policies,states,self.co))
            self.assertEqual(db.execute("SELECT agent_id FROM iso_commands WHERE plan_id=? AND step_key='brief'", (plan2,)).fetchone()[0], replacement)
        other = self.store.create_company(self.owner, 'Other fallback tenant', 'liem_movie_v1')
        with self.store.connect() as db:
            foreign = baseline(db, other)['steps'][0]['role_slot_id']
            allowed = releases.slots(db, self.co)
        from ai_neo.iso.spec import apply_patch
        with self.assertRaises(ValueError):
            apply_patch(spec, [{'step_key':'brief', 'set':{'fallback_role_slot_id':foreign}}], allowed)

    def test_category_routes_are_reviewable_and_scoped_to_company(self):
        from ai_neo.iso.spec import apply_patch
        with self.store.connect() as db:
            spec = baseline(db, self.co)
            allowed = releases.slots(db, self.co)
        first = spec['steps'][0]['role_slot_id']
        second = next(s['role_slot_id'] for s in spec['steps'] if s['role_slot_id'] != first)
        routes = {'product':first, 'news':second}
        rev = self.propose(patch_data=[{'step_key':'brief', 'set':{'category_role_slots':routes}}])
        self.decide(rev, 'simulate')
        rows = releases.dashboard(self.store, self.owner, self.co)[0]
        self.assertTrue(any(field == 'category_role_slots' for _,field,_,_ in rows[0]['diff']))
        with self.assertRaises(ValueError):
            apply_patch(spec, [{'step_key':'brief', 'set':{'category_role_slots':{'product':first}}}], allowed)
        other = self.store.create_company(self.owner, 'Foreign routes', 'liem_movie_v1')
        with self.store.connect() as db:
            foreign = baseline(db, other)['steps'][0]['role_slot_id']
        with self.assertRaises(ValueError):
            apply_patch(spec, [{'step_key':'brief', 'set':{'category_role_slots':{'product':first,'news':foreign}}}], allowed)

    def test_six_department_order_creates_one_reviewable_draft_and_no_film_jobs(self):
        from ai_neo.iso.film_order import ORDER, submit

        revision, phase, fingerprint = submit(self.store, self.owner, self.co)
        self.assertEqual(phase, "awaiting_approval")
        self.assertEqual(submit(self.store, self.owner, self.co), (revision, phase, fingerprint))
        with self.store.connect() as db:
            self.assertIsNone(releases.active(db, self.co)["active_revision_id"])
            self.assertEqual(db.execute("SELECT count(*) FROM agent_chat_requests WHERE request_id=?", (ORDER,)).fetchone()[0], 1)
            self.assertEqual(db.execute("SELECT count(*) FROM iso_releases WHERE company_id=?", (self.co,)).fetchone()[0], 1)
            spec = json.loads(releases.release(db,self.co,revision)["spec_json"])
            package = next(s for s in spec["steps"] if s["step_key"] == "package")
            self.assertEqual((package["review"], package["max_rework"]), ("owner", 1))
            self.assertEqual(db.execute("SELECT count(*) FROM studio_plans WHERE company_id=?", (self.co,)).fetchone()[0], 0)

    def test_six_department_order_preserves_another_open_proposal(self):
        from ai_neo.iso.film_order import submit

        revision = self.propose()
        with self.assertRaises(ValueError):
            submit(self.store, self.owner, self.co)
        self.assertEqual(dispatch.saved(self.store,self.co,revision)["phase"], "validated")

    def test_company_pilot_requires_its_reviewed_hash_and_only_grants_permission(self):
        from ai_neo.iso.film_order import enable_for_reviewed_film, submit

        company = self.store.create_company(self.owner, "Pilot requested", "liem_movie_v1")
        rev, _, fingerprint = submit(self.store, self.owner, company)
        with self.assertRaises(ValueError):
            enable_for_reviewed_film(self.store, self.owner, company, fingerprint)
        releases.decide(self.store, self.owner, company, rev, fingerprint, "approve")
        with self.assertRaises(ValueError):
            enable_for_reviewed_film(self.store, self.owner, company, "stale")
        self.assertFalse(self.store.iso_workflow_context(self.owner, company)[0]["pilot_enabled"])
        for _ in range(2):
            enable_for_reviewed_film(self.store, self.owner, company, fingerprint)
        with self.store.connect() as db:
            self.assertEqual(releases.release(db, company, rev)["phase"], "approved")
            self.assertIsNone(releases.active(db, company)["active_revision_id"])
            self.assertEqual(db.execute(
                "SELECT COUNT(*) FROM iso_audit WHERE company_id=? AND action='pilot_enabled'", (company,)
            ).fetchone()[0], 1)

    def test_permissions_schema_hash_and_cycles(self):
        other = self.store.create_company(self.owner, "Other", "liem_movie_v1")
        with self.store.connect() as db:
            foreign = baseline(db, other)["steps"][0]["role_slot_id"]
        for change in [
            {"role_slot_id": foreign},
            {"action": "external"},
            {"all_of": ["master"]},
            {"max_rework": -1},
        ]:
            with self.assertRaises(ValueError):
                self.propose(patch_data=[{"step_key": "brief", "set": change}])
        rev = self.propose()
        with self.assertRaises(NotFound):
            dispatch.saved(self.store, other, rev)
        with self.assertRaises(NotFound):
            releases.dashboard(self.store, "foreign-owner", self.co)
        with self.assertRaises(ValueError):
            self.decide(rev, "publish")
        self.decide(rev, "simulate")
        with self.assertRaises(ValueError):
            releases.decide(self.store, self.owner, self.co, rev, "stale", "approve")
        self.decide(rev, "approve", "reject")

    def test_first_credential_denial_can_retry_but_timeout_requires_reconciliation(self):
        rev = self.propose()
        self.decide(rev, "simulate", "approve", "publish")
        with patch.dict(os.environ, N8N_INTERNAL_API_URL="http://n8n", N8N_INTERNAL_API_KEY="test",
                        N8N_RUN_SIGNING_KEY="ab" * 32), patch.object(dispatch.client, "create_header_credential") as create:
            create.side_effect = dispatch.client.N8nAccessDenied("HTTP 401")
            dispatch.tick(self.store)
            self.assertEqual(dispatch.saved(self.store, self.co, rev)["phase"], "failed")
            self.decide(rev, "publish")
            create.side_effect = TimeoutError()
            dispatch.tick(self.store)
            self.assertEqual(dispatch.saved(self.store, self.co, rev)["phase"], "uncertain")

    def test_editor_import_accepts_catalog_notes_only(self):
        with self.store.connect() as db:
            spec = baseline(db, self.co)
        old = graph.compile_graph(self.co, str(uuid4()), spec, "event-credential", "callback-credential")
        remote = dict(deepcopy(old), activeVersion=old)
        package = next(n for n in remote["nodes"] if n["name"] == "package")
        package["notes"] = json.dumps(dict(json.loads(package["notes"]), review="owner"))
        changes = graph.editor_patch(remote, spec)
        self.assertEqual(changes[0]["set"]["review"], "owner")
        remote["nodes"][-1]["parameters"]["url"] = "https://example.test/other"
        with self.assertRaises(ValueError):
            graph.editor_patch(remote, spec)

    def test_event_readback_uses_published_graph_when_editor_has_unpublished_changes(self):
        with self.store.connect() as db:
            spec = baseline(db, self.co)
        revision = str(uuid4())
        compiled = graph.compile_graph(self.co, revision, spec, "event-credential", "callback-credential")
        remote = deepcopy(compiled)
        remote["activeVersion"] = dict(deepcopy(compiled), versionId="published-version")
        remote["activeVersionId"] = "published-version"
        remote["settings"]["binaryMode"] = "separate"
        remote["nodes"][0]["parameters"].pop("responseData")
        row = dict(
            remote_id="remote-workflow", company_id=self.co, revision_id=revision,
            compiled_hash=graph.graph_hash(compiled), remote_version="published-version",
        )
        with patch.object(dispatch.client, "fetch_workflow_data", return_value=remote):
            self.assertIs(dispatch.readback(row, check_editor=False), remote)
            with self.assertRaisesRegex(ValueError, "Graph trên n8n"):
                dispatch.readback(row)
            remote["activeVersion"]["nodes"][0]["parameters"].pop("responseData")
            with self.assertRaisesRegex(ValueError, "Bản n8n đang bật"):
                dispatch.readback(row, check_editor=False)

    def test_role_assignment_requires_matching_role_and_current_assignee(self):
        with self.store.connect() as db:
            employee = db.execute(
                "SELECT id,role_id FROM agents WHERE company_id=? AND studio_key='Hải'", (self.co,)
            ).fetchone()
            slot = db.execute(
                "SELECT id FROM workflow_role_slots WHERE role_id=?", (employee["role_id"],)
            ).fetchone()[0]
        other = self.store.add_agent(self.owner, self.co, employee["role_id"], "Quay thay thế", 1)
        releases.assign(self.store, self.owner, self.co, slot, other, employee["id"])
        with self.assertRaises(ValueError):
            releases.assign(self.store, self.owner, self.co, slot, other, employee["id"])
        with self.assertRaises(NotFound):
            releases.assign(
                self.store, self.owner, self.co, slot, self.store.iso_agent_id(self.owner, self.co), other
            )
        with self.store.connect() as db:
            self.assertEqual(
                db.execute(
                    "SELECT agent_id FROM workflow_role_assignments WHERE role_slot_id=? ORDER BY rowid",
                    (slot,),
                ).fetchall()[-1][0],
                other,
            )

    def test_uncertain_publish_and_duplicate_delivery(self):
        rev = self.propose()
        self.decide(rev, "simulate", "approve", "publish")
        with (
            patch.dict(
                os.environ,
                N8N_RUN_SIGNING_KEY="ab" * 32,
                N8N_INTERNAL_API_URL="http://n8n",
                N8N_INTERNAL_API_KEY="fixture",
            ),
            patch.object(dispatch.client, "create_header_credential", return_value="cred"),
            patch.object(dispatch.client, "create_workflow", side_effect=TimeoutError) as create,
        ):
            dispatch.tick(self.store)
            self.assertEqual(dispatch.saved(self.store, self.co, rev)["phase"], "uncertain")
            with self.store.connect() as db:
                self.assertIsNone(releases.active(db, self.co)["active_revision_id"])
            dispatch.reconcile(self.store, self.owner, self.co, rev)
            with patch.object(dispatch.client, "_request", return_value={"data": []}):
                dispatch.tick(self.store)
            create.assert_called_once()
            with self.store.connect() as db:
                event = runtime.emit(db, rev, None, "smoke")
            payload = dict(
                event_id=event,
                revision_id=rev,
                company_id=self.co,
                run_id=None,
                commands=[],
                execution_id="123",
            )
            for token, body in [
                ("wrong", payload),
                (runtime.key_for(rev), dict(payload, company_id="wrong")),
            ]:
                with self.assertRaises(NotFound):
                    runtime.callback(self.store, rev, token, body)
            with ThreadPoolExecutor(max_workers=2) as pool:
                responses = list(
                    pool.map(
                        lambda _: runtime.callback(self.store, rev, runtime.key_for(rev), payload), range(2)
                    )
                )
            self.assertEqual(responses[0], responses[1])
            with patch.object(dispatch.client, "_request", return_value={"data": []}):
                dispatch.close_missing_candidate(
                    self.store, self.owner, self.co, rev, "Chưa có workflow trên n8n"
                )
            self.assertEqual(dispatch.saved(self.store, self.co, rev)["phase"], "rejected")


@unittest.skipUnless(
    os.environ.get("ISO_ISOLATED_ACCEPTANCE") == "1", "requires disposable web + n8n, no worker"
)
class DockerWorkflowTests(WorkflowFixture, unittest.TestCase):
    def setUp(self):
        self.store = Store("/data/ai-neo.sqlite3")
        self.setup_company()

    def job(self, plan, key):
        with self.store.connect() as db:
            return db.execute(
                "SELECT * FROM workflow_jobs WHERE plan_id=? AND node_key=?", (plan, key)
            ).fetchone()

    def test_repair_inactive_candidate_and_inspect_execution(self):
        rev = self.propose()
        self.decide(rev, "simulate", "approve", "publish")
        with patch.object(dispatch.client, "publish_workflow", side_effect=TimeoutError):
            dispatch.tick(self.store)
        row = dispatch.saved(self.store, self.co, rev)
        self.assertEqual(row["phase"], "uncertain")
        remote = dispatch.client.fetch_workflow_data(row["remote_id"], iso=True)
        self.assertFalse(remote.get("activeVersionId"))
        payload = {k: remote[k] for k in ("name", "nodes", "connections", "settings")}
        payload["nodes"][1]["notes"] = "{}"
        dispatch.client._request("PUT", "/api/v1/workflows/" + row["remote_id"], payload, iso=True)
        dispatch.repair_candidate(self.store, self.owner, self.co, rev, row["approved_hash"])
        dispatch.tick(self.store)
        self.assertEqual(dispatch.saved(self.store, self.co, rev)["phase"], "active")
        dispatch.inspect(self.store, self.owner, self.co, rev)
        logs = releases.dashboard(self.store, self.owner, self.co)[3]
        self.assertIn("success", logs[0]["detail"])
        with self.assertRaises(ValueError):
            dispatch.repair_candidate(self.store, self.owner, self.co, rev, row["approved_hash"])

    def test_restore_preexisting_failed_attempt_preserves_approval(self):
        from ai_neo.iso.api_key_rollout import restore

        rev = self.propose()
        self.decide(rev, "simulate", "approve", "publish")
        with patch.object(dispatch.client, "create_header_credential", side_effect=TimeoutError):
            dispatch.tick(self.store)
        row = dispatch.saved(self.store, self.co, rev)
        self.assertEqual(row["phase"], "uncertain")
        with self.assertRaises(ValueError):
            restore(self.store, self.owner, self.co, rev, row["approved_hash"], [{"name": f"ISO {rev}"}])
        restore(self.store, self.owner, self.co, rev, row["approved_hash"], [])
        saved = dispatch.saved(self.store, self.co, rev)
        self.assertEqual((saved["phase"], saved["approved_hash"], saved["remote_id"]), ("approved", row["approved_hash"], None))

    def send_latest(self, plan, *, duplicate=False):
        with self.store.connect() as db:
            event = db.execute(
                "SELECT id FROM iso_events WHERE plan_id=? ORDER BY rowid DESC LIMIT 1", (plan,)
            ).fetchone()[0]
        if duplicate:
            with ThreadPoolExecutor(max_workers=2) as pool:
                list(pool.map(lambda _: dispatch.post_event(self.store, event), range(2)))
        else:
            dispatch.post_event(self.store, event)

    def fixture(self, plan, key, *, reject=False):
        job = self.job(plan, key)
        self.assertEqual(job["status"], "queued", key)
        rev = job["input_revision"]
        with self.store.connect() as db:
            db.execute(
                "UPDATE workflow_jobs SET status=? WHERE id=?",
                ("running" if key in ("brief", "story", "episode", "shots") else "waiting_tool", job["id"]),
            )
        if key in ("brief", "story", "episode", "shots"):
            self.store.finish_workflow_job(job["id"], "Fixture " + key)
        else:
            kind = "png" if key in ("characters", "environment") else "mp4"
            manifest = dict(
                files=[dict(url="https://example.test/fixture", version=str(rev), asset_id=key, kind=kind)],
                provider_job_id="fixture-" + job["id"],
                actual_duration=10,
                unresolved=[],
                external_revision="1",
                external_approval="approved",
                locked_timeline=True,
                license="fixture",
            )
            self.store.supply_studio_evidence(self.owner, self.co, job["id"], rev, manifest)
        if self.job(plan, key)["status"] == "review":
            with self.store.connect() as db:
                run_id = db.execute(
                    "SELECT id FROM workflow_runs WHERE job_id=? AND input_revision=? ORDER BY rowid DESC LIMIT 1",
                    (job["id"], rev),
                ).fetchone()[0]
            if key == "package":
                self.send_latest(plan)
                self.assertEqual(self.job(plan, "takes")["status"], "blocked")
            self.store.review_workflow_job(self.owner, self.co, job["id"], not reject, expected_run=run_id)

    def plan(self):
        return self.store.create_studio_plan(
            self.owner, self.co, "ISO acceptance", "Fixture", film_sync=False
        )

    def publish(self, rev):
        self.decide(rev, "simulate", "approve", "publish")
        dispatch.tick(self.store)
        row = dispatch.saved(self.store, self.co, rev)
        self.assertEqual(row["phase"], "active", row["error"])

    def test_full_film_replacement_rework_and_rollback(self):
        legacy = self.plan()
        first = self.propose()
        self.decide(first, "simulate", "approve", "publish")
        create_remote = dispatch.client.create_workflow

        def lose_response(graph, *, iso):
            create_remote(graph, iso=iso)
            raise TimeoutError()

        with patch.object(dispatch.client, "create_workflow", side_effect=lose_response):
            dispatch.tick(self.store)
        self.assertEqual(dispatch.saved(self.store, self.co, first)["phase"], "uncertain")
        with self.store.connect() as db:
            self.assertIsNone(releases.active(db, self.co)["active_revision_id"])
        dispatch.reconcile(self.store, self.owner, self.co, first)
        dispatch.tick(self.store)
        recovered = dispatch.saved(self.store, self.co, first)
        self.assertEqual(recovered["phase"], "active", recovered["error"])
        plan = self.plan()
        second = self.propose(base=first, patch_data=[{"step_key": "package", "set": {"max_rework": 2}}])
        self.publish(second)
        parallel = self.plan()
        releases.admission(self.store, self.owner, self.co, second, True)
        with self.assertRaises(ValueError):
            self.plan()
        releases.admission(self.store, self.owner, self.co, second, False)
        with self.store.connect() as db:
            epoch = releases.active(db, self.co)["row_version"]
        dispatch.rollback(self.store, self.owner, self.co, first, epoch, "Verify previous approved graph")
        new = self.plan()
        with self.store.connect() as db:
            pins = dict(db.execute("SELECT plan_id,revision_id FROM iso_plan_runs"))
        self.assertNotIn(legacy, pins)
        self.assertEqual([pins[k] for k in (plan, parallel, new)], [first, second, first])
        for index, movie in enumerate([plan, parallel]):
            self.send_latest(movie)
            artwork = ("characters", "environment") if index == 0 else ("environment", "characters")
            for key in ("brief", "story", "episode", "shots", *artwork):
                self.fixture(movie, key)
                self.send_latest(movie, duplicate=key == artwork[-1])
                if key == artwork[0]:
                    self.assertEqual(self.job(movie, "package")["status"], "blocked")
            package = self.job(movie, "package")
            with self.store.connect() as db:
                self.assertEqual(
                    db.execute(
                        "SELECT count(*) FROM office_workflow_handoffs WHERE target_job_id=?",
                        (package["id"],),
                    ).fetchone()[0],
                    3,
                )
            self.fixture(movie, "package", reject=True)
            self.send_latest(movie)
            self.assertEqual(self.job(movie, "package")["input_revision"], 2)
            self.fixture(movie, "package")
            if index:
                with self.store.connect() as db:
                    original = db.execute(
                        "SELECT id,role_id FROM agents WHERE studio_key='Hải' AND company_id=?", (self.co,)
                    ).fetchone()
                self.store.fire_agent(self.owner, self.co, original[0])
                self.send_latest(movie)
                with self.store.connect() as db:
                    self.assertEqual(
                        db.execute(
                            "SELECT count(*) FROM iso_waiting WHERE plan_id=? AND step_key='takes'", (movie,)
                        ).fetchone()[0],
                        1,
                    )
                replacement = self.store.add_agent(self.owner, self.co, original[1], "Quay mới", 1)
                self.send_latest(movie)
                self.assertEqual(self.job(movie, "takes")["agent_id"], replacement)
                self.assertEqual(self.job(plan, "takes")["agent_id"], original[0])
            else:
                self.send_latest(movie)
            for key in ("takes", "music", "edit", "master"):
                self.fixture(movie, key)
                self.send_latest(movie)
            with self.store.connect() as db:
                self.assertEqual(
                    db.execute(
                        "SELECT count(*) FROM workflow_jobs WHERE plan_id=? AND status='done'", (movie,)
                    ).fetchone()[0],
                    11,
                )
                self.assertEqual(
                    db.execute("SELECT count(*) FROM iso_commands WHERE plan_id=?", (movie,)).fetchone()[0],
                    12,
                )
                self.assertEqual(
                    db.execute(
                        "SELECT count(*) FROM studio_requests r JOIN workflow_jobs j ON j.id=r.job_id WHERE j.plan_id=?",
                        (movie,),
                    ).fetchone()[0],
                    0,
                )
        self.send_latest(new)
        for key in ("brief", "story", "episode", "shots", "characters", "environment"):
            self.fixture(new, key)
            self.send_latest(new)
        for _ in range(2):
            self.fixture(new, "package", reject=True)
            self.send_latest(new, duplicate=True)
        self.assertEqual(self.job(new, "package")["status"], "rejected")
        self.assertEqual(self.job(new, "package")["input_revision"], 2)
        self.assertEqual(self.job(new, "takes")["status"], "blocked")
