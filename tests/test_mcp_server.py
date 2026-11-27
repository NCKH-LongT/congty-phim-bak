from legacy_fixture import create_legacy_company
import base64
import json
from pathlib import Path
import re
import sqlite3
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from unittest.mock import patch
from http.cookiejar import CookieJar
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import HTTPCookieProcessor, Request, build_opener, urlopen

from ai_neo import mcp_server
from ai_neo.server import create_server
from ai_neo.store import NotFound, Store
from ai_neo.video import render_take
from ai_neo.workers.jobs import work_once


PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/U6kAAAAASUVORK5CYII=")


class MCPTests(unittest.TestCase):
    def setUp(self):
        self.folder = TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.store = Store(Path(self.folder.name) / "studio.db")
        self.owner = self.store.register("mcp@studio.test", "a long test password")
        self.company = create_legacy_company(self.store, self.owner, "Studio", "film_studio_v1")
        self.store.ensure_workflow(self.owner, self.company)
        self.job = self.store.add_workflow_job(self.owner, self.company, "Tập một", "Cảnh thử")
        self.token = self.store.setup_mcp(self.owner, "my-private-passcode")

    def call(self, name, **arguments):
        response = mcp_server.dispatch(self.store, self.owner, {"jsonrpc": "2.0", "id": 1,
                                          "method": "tools/call", "params": {"name": name, "arguments": arguments}})
        self.assertFalse(response["result"]["isError"], response)
        return response["result"]["structuredContent"]["result"]

    def test_script_requires_passcode_and_cannot_approve_twice(self):
        with self.store.connect() as connection:
            connection.execute("UPDATE workflow_jobs SET status='review',result_text='Kịch bản thử' WHERE id=?", (self.job,))
        item = self.call("neo_request_script_approval", company_id=self.company, job_id=self.job)
        self.assertEqual(item["status"], "pending")
        self.assertIn(item["request_id"], item["approval_url"])
        self.assertEqual(self.store.workflow_job(self.owner, self.company, self.job)[0]["status"], "review")
        self.assertFalse(self.store.mcp_decide(self.owner, item["request_id"], "wrong", True))
        self.assertEqual(self.store.mcp_approval(self.owner, item["request_id"])["status"], "pending")
        self.assertTrue(self.store.mcp_decide(self.owner, item["request_id"], "my-private-passcode", True))
        self.assertEqual(self.store.workflow_job(self.owner, self.company, self.job)[0]["status"], "queued")
        with self.assertRaises(ValueError):
            self.store.mcp_decide(self.owner, item["request_id"], "my-private-passcode", True)
        other = self.store.register("other@studio.test", "a long test password")
        with self.assertRaises(NotFound):
            self.store.mcp_approval(other, item["request_id"])
        replacement = self.store.setup_mcp(self.owner, "another-passcode")
        self.assertIsNone(self.store.mcp_user(self.token))
        self.assertEqual(self.store.mcp_user(replacement)["id"], self.owner)

    def test_render_take_and_review_gate(self):
        steps, _ = self.store.workflow(self.owner, self.company)
        image_step = next(step for step in steps if step["kind"] == "character")
        path = self.store.save_artifact(self.company, self.job, PNG, "png")
        with self.store.connect() as connection:
            connection.execute("INSERT INTO workflow_runs(id,job_id,step_id,result_text) VALUES (?,?,?,?)",
                               ("image-run", self.job, image_step["id"], "Ảnh đã tạo: " + path))
        request = self.call("neo_request_video_render", company_id=self.company, job_id=self.job)
        repeated = self.call("neo_request_video_render", company_id=self.company, job_id=self.job)
        self.assertEqual(request["request_id"], repeated["request_id"])
        self.assertEqual(self.store.video_takes(self.owner, self.company, self.job), [])
        self.assertTrue(self.store.mcp_decide(self.owner, request["request_id"], "my-private-passcode", True))
        take = self.store.claim_video_take()
        self.assertEqual(take["status"], "queued")

        def fake_run(command, **kwargs):
            Path(command[-1]).write_bytes(b"mp4")
        with patch("ai_neo.video.subprocess.run", side_effect=fake_run) as runner:
            file_name = render_take(self.store, take)
        self.assertIn("ffmpeg", runner.call_args.args[0])
        self.store.finish_video_take(take["id"], file_name)
        self.assertEqual(self.store.video_take(self.owner, self.company, take["id"])["status"], "review")
        decision = self.call("neo_request_take_approval", company_id=self.company, take_id=take["id"])
        self.assertTrue(self.store.mcp_decide(self.owner, decision["request_id"], "my-private-passcode", True))
        self.assertEqual(self.store.video_take(self.owner, self.company, take["id"])["status"], "approved")

    def test_render_rejects_changed_image_after_request(self):
        steps, _ = self.store.workflow(self.owner, self.company)
        image_step = next(step for step in steps if step["kind"] == "character")
        path = self.store.save_artifact(self.company, self.job, PNG, "png")
        with self.store.connect() as connection:
            connection.execute("INSERT INTO workflow_runs(id,job_id,step_id,result_text) VALUES (?,?,?,?)",
                               ("image-snapshot", self.job, image_step["id"], "Ảnh đã tạo: " + path))
        request = self.store.mcp_request(self.owner, self.company, "video_render", self.job)
        self.assertTrue(self.store.mcp_decide(self.owner, request, "my-private-passcode", True))
        take = self.store.claim_video_take()
        (Path(self.folder.name) / "artifacts" / self.company / path.rsplit("/", 1)[-1]).write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "Ảnh đầu vào đã thay đổi"):
            render_take(self.store, take)

    def test_rejection_returns_script_for_revision_and_rejects_take(self):
        with self.store.connect() as connection:
            connection.execute("UPDATE workflow_jobs SET status='review',result_text='Bản nháp' WHERE id=?", (self.job,))
            connection.execute("INSERT INTO video_takes(id,company_id,job_id,status) VALUES (?,?,?,'review')",
                               ("take-to-reject", self.company, self.job))
        script_request = self.store.mcp_request(self.owner, self.company, "script_approve", self.job)
        take_request = self.store.mcp_request(self.owner, self.company, "take_approve", "take-to-reject")
        self.assertTrue(self.store.mcp_decide(self.owner, script_request, "my-private-passcode", False))
        self.assertEqual(self.store.workflow_job(self.owner, self.company, self.job)[0]["status"], "queued")
        self.assertTrue(self.store.mcp_decide(self.owner, take_request, "my-private-passcode", False))
        self.assertEqual(self.store.video_take(self.owner, self.company, "take-to-reject")["status"], "rejected")

    def test_discord_notifies_pending_request_without_passcode(self):
        with self.store.connect() as connection:
            connection.execute("INSERT INTO video_takes(id,company_id,job_id,status) VALUES (?,?,?,'review')",
                               ("take-to-notify", self.company, self.job))
        self.store.save_discord_settings(self.owner, "https://discord.test/webhook", "", "", "")
        request_id = self.store.mcp_request(self.owner, self.company, "take_approve", "take-to-notify")
        from ai_neo.workers.notifications import send_pending_discord
        with patch("ai_neo.workers.transport.request_json", return_value={}) as send:
            work_once(self.store)
            send_pending_discord(self.store)
        payload = next(call.args[1] for call in send.call_args_list if "/account/mcp/requests/" in call.args[1].get("content", ""))
        self.assertIn(request_id, payload["content"])
        self.assertNotIn("my-private-passcode", payload["content"])
        self.assertEqual(self.store.unsent_mcp_approvals(), [])

    def test_migrates_existing_mcp_requests_table(self):
        legacy = Path(self.folder.name) / "legacy.db"
        with sqlite3.connect(legacy) as connection:
            connection.execute("""CREATE TABLE mcp_approvals (
                id TEXT PRIMARY KEY, user_id TEXT, company_id TEXT, kind TEXT, target_id TEXT,
                snapshot TEXT, status TEXT, result_text TEXT, created_at INTEGER, decided_at INTEGER)""")
        upgraded = Store(legacy)
        with upgraded.connect() as connection:
            names = {row["name"] for row in connection.execute("PRAGMA table_info(mcp_approvals)")}
        self.assertIn("discord_notified", names)

    def test_http_mcp_auth_and_origin(self):
        server = create_server("127.0.0.1", 0, Path(self.folder.name) / "studio.db")
        self.addCleanup(server.server_close)
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 5)
        self.addCleanup(server.shutdown)
        url = f"http://127.0.0.1:{server.server_port}/mcp"
        body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}).encode()

        def post(headers):
            try:
                response = urlopen(Request(url, data=body, headers={"Content-Type": "application/json", **headers}), timeout=5)
            except HTTPError as error:
                response = error
            with response:
                return response.status, response.read()

        self.assertEqual(post({})[0], 401)
        self.assertEqual(post({"Authorization": "Bearer " + self.token, "Origin": "https://evil.test"})[0], 403)
        status, output = post({"Authorization": "Bearer " + self.token})
        self.assertEqual(status, 200)
        names = {tool["name"] for tool in json.loads(output)["result"]["tools"]}
        self.assertIn("neo_request_video_render", names)
        self.assertIn("neo_request_take_approval", names)

    def test_web_passcode_confirmation(self):
        with self.store.connect() as connection:
            connection.execute("UPDATE workflow_jobs SET status='review',result_text='Cảnh mở đầu' WHERE id=?", (self.job,))
        request_id = self.store.mcp_request(self.owner, self.company, "script_approve", self.job)
        server = create_server("127.0.0.1", 0, Path(self.folder.name) / "studio.db")
        self.addCleanup(server.server_close)
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 5)
        self.addCleanup(server.shutdown)
        base = f"http://127.0.0.1:{server.server_port}"
        browser = build_opener(HTTPCookieProcessor(CookieJar()))

        def post(path, fields):
            with browser.open(base + path, urlencode(fields).encode(), timeout=5) as response:
                return response.read().decode()

        with browser.open(base + "/login", timeout=5) as response:
            csrf = re.search(r'name="csrf" value="([^"]+)"', response.read().decode())[1]
        post("/login", {"csrf": csrf, "email": "mcp@studio.test", "password": "a long test password"})
        path = f"/account/mcp/requests/{request_id}"
        with browser.open(base + path, timeout=5) as response:
            page = response.read().decode()
        self.assertIn("Cảnh mở đầu", page)
        self.assertNotIn("my-private-passcode", page)
        csrf = re.search(r'name="csrf" value="([^"]+)"', page)[1]
        post(path, {"csrf": csrf, "passcode": "my-private-passcode", "action": "approve"})
        self.assertEqual(self.store.mcp_approval(self.owner, request_id)["status"], "approved")


if __name__ == "__main__":
    unittest.main()
