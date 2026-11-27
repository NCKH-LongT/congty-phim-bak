from legacy_fixture import create_legacy_company
import base64
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from ai_neo.store import NotFound, Store
from ai_neo.workers.models import model_token, prompt_for, run_model
from ai_neo.workers.npc import npc_once
from ai_neo.workers.jobs import work_once


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.folder = TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.store = Store(Path(self.folder.name) / "studio.sqlite3")
        self.owner = self.store.register("owner@studio.test", "a long test password")
        self.company = create_legacy_company(self.store, self.owner, "Test Studio", "film_studio_v1")
        self.steps, _ = self.store.workflow(self.owner, self.company)
        self.agents, _ = self.store.company_team(self.owner, self.company)

    def test_four_stage_handoff_and_review(self):
        text_model = self.store.add_model(self.owner, self.company, "Writer", "http://127.0.0.1:1/v1", "writer", "text", "")
        image_model = self.store.add_model(self.owner, self.company, "Artist", "http://127.0.0.1:1/v1", "artist", "image", "")
        for step in self.steps:
            agent = next(a for a in self.agents if a["role_id"] == step["role_id"])
            self.store.set_department_model(self.owner, self.company, agent["department_id"],
                                            text_model if step["kind"] == "script" else image_model)
        job_id = self.store.add_workflow_job(self.owner, self.company, "Tập thử", "Một nhân vật khám phá thành phố.")
        png = b"\x89PNG\r\n\x1a\n" + b"fake-image-for-test"
        calls = []

        def fake_api(url, payload, token="", timeout=120):
            calls.append((url, payload))
            if url.endswith("/chat/completions"):
                return {"choices": [{"message": {"content": "Kịch bản thử với hai cảnh."}}],
                        "usage": {"prompt_tokens": 12, "completion_tokens": 8, "total_tokens": 20}}
            return {"data": [{"b64_json": base64.b64encode(png).decode()}]}

        with patch("ai_neo.workers.transport.request_json", side_effect=fake_api):
            for index, step in enumerate(self.steps):
                self.assertTrue(work_once(self.store))
                job, runs = self.store.workflow_job(self.owner, self.company, job_id)
                self.assertEqual(job["status"], "review")
                self.assertEqual(job["step_id"], step["id"])
                self.assertEqual(len(runs), index + 1)
                if step["kind"] != "script":
                    self.assertTrue(Path(self.folder.name, "artifacts", self.company).is_dir())
                self.store.review_workflow_job(self.owner, self.company, job_id, True)
                receipt = next(mail for mail in self.store.office_mailbox(self.owner, self.company)
                               if mail['kind'] == 'work' and mail['run_id'] == runs[-1]['id'])
                self.assertEqual(receipt['job_id'], job_id)
                job, _ = self.store.workflow_job(self.owner, self.company, job_id)
                self.assertEqual(job["status"], "done" if index == 3 else "queued")
        self.assertEqual(len(calls), 4)
        self.assertIn("kịch bản", calls[1][1]["prompt"].lower())
        self.assertEqual(sum(row["tokens"] for row in self.store.insights(self.owner, self.company)[0]), 20)
        with self.store.connect() as connection:
            connection.execute("UPDATE office_mail SET job_id=NULL,run_id=NULL,is_read=1 WHERE kind='work'")
        Store(self.store.path)
        self.store.repair_completed_work_mail()
        receipts = [mail for mail in self.store.office_mailbox(self.owner, self.company) if mail['kind'] == 'work']
        self.assertEqual(len(receipts), 4)
        self.assertEqual({mail['run_id'] for mail in receipts}, {run['id'] for run in runs})
        self.assertTrue(all(mail['job_id'] == job_id and mail['is_read'] == 1 for mail in receipts))

    def test_custom_step_prompt_names_current_task_and_keeps_shot_fallback(self):
        job = {"title": "Phim thử", "brief": "Một cảnh tại quán trà sữa",
               "step_name": "Biên tập kịch bản", "step_kind": "custom", "error_text": "",
               "previous": [{"step_name": "Kịch bản", "result_text": "Bản nháp cảnh 1"}]}
        prompt = prompt_for(job)
        self.assertIn("Thực hiện đúng bước 'Biên tập kịch bản'", prompt)
        self.assertIn("Bản nháp cảnh 1", prompt)
        shot_part = {key: value for key, value in job.items() if key != "step_name"}
        shot_part["step_kind"] = "script"
        self.assertIn("Bước hiện tại: Công việc chuyên môn", prompt_for(shot_part))

    def test_local_npc_updates_character_and_keeps_personality(self):
        candidate = self.store.npc_candidate()
        self.assertIsNotNone(candidate)
        profile = self.store.daily_context(candidate['id'])['profile']
        result = {"personality": "Tỉ mỉ và thân thiện", "activity": "Đang trao đổi kế hoạch",
                  "speech": "Tôi sẽ kiểm tra cảnh này.", "place": 2}
        with patch("ai_neo.workers.transport.request_json", return_value={"response": __import__("json").dumps(result, ensure_ascii=False),
                                                               "prompt_eval_count": 20, "eval_count": 12}) as api:
            self.assertTrue(npc_once(self.store))
        self.assertEqual(api.call_args.args[0], "http://ollama:11434/api/generate")
        agent = next(a for a in self.store.company_team(self.owner, self.company)[0] if a["id"] == candidate["id"])
        # Generated lines no longer replace the employee's persistent personality.
        self.assertEqual(agent["npc_personality"], profile['personality'])
        self.assertEqual(agent["npc_speech"], "Tôi sẽ kiểm tra cảnh này.")
        self.assertEqual(agent["npc_place"], None if candidate["active_task"] else 2)
        with self.store.connect() as connection:
            usage = connection.execute("SELECT source,total_tokens FROM model_usage WHERE agent_id = ?", (candidate["id"],)).fetchone()
        self.assertEqual((usage["source"], usage["total_tokens"]), ("npc", 32))
        self.assertEqual(model_token({"api_key": "pasted", "secret_env": "MISSING_TEST_KEY"}), "pasted")

    def test_grok_image_url_with_null_base64(self):
        job = {"api_key": "pasted", "secret_env": "", "base_url": "https://api.x.ai/v1",
               "model_name": "grok-imagine-image-2.0", "modality": "image", "title": "Thử ảnh",
               "brief": "Một nhân vật", "previous": [], "error_text": "", "step_kind": "character"}
        with patch("ai_neo.workers.transport.request_json", return_value={"data": [
                {"b64_json": None, "url": "https://imgen.x.ai/example.jpeg"}]}) as api:
            result, _ = run_model(self.store, job)
        self.assertIn("https://imgen.x.ai/example.jpeg", result)
        self.assertNotIn("response_format", api.call_args.args[1])

    def test_wait_for_model_rejection_and_ownership(self):
        job_id = self.store.add_workflow_job(self.owner, self.company, "Chờ model", "Brief thử")
        self.assertFalse(work_once(self.store))
        self.assertEqual(self.store.workflow_job(self.owner, self.company, job_id)[0]["status"], "waiting_model")
        other = self.store.register("other@studio.test", "a long test password")
        with self.assertRaises(NotFound):
            self.store.workflow_job(other, self.company, job_id)
        with self.assertRaises(NotFound):
            self.store.review_workflow_job(self.owner, self.company, job_id, True)

    def test_discord_review_and_revision(self):
        step = self.steps[0]
        agent = next(a for a in self.agents if a["role_id"] == step["role_id"])
        model = self.store.add_model(self.owner, self.company, "Writer", "http://127.0.0.1:1/v1", "writer", "text", "")
        self.store.set_department_model(self.owner, self.company, agent["department_id"], model)
        job_id = self.store.add_workflow_job(self.owner, self.company, "Bản nháp", "Viết mở đầu")
        self.store.save_discord_settings(self.owner, "https://discord.test/webhook", "", "", "")
        requests = []

        def fake_api(url, payload, token="", timeout=120):
            requests.append((url, payload))
            return {"choices": [{"message": {"content": "Kịch bản bản 1"}}]} if url.endswith("/chat/completions") else {}

        from ai_neo.workers.notifications import send_pending_discord
        with patch.dict(os.environ, {"PUBLIC_BASE_URL": "https://neo.test"}), \
             patch("ai_neo.workers.transport.request_json", side_effect=fake_api):
            self.assertTrue(work_once(self.store))
            send_pending_discord(self.store)
            self.assertEqual(len(self.store.unsent_reviews()), 0)
            notice = next(payload for url, payload in requests if url == "https://discord.test/webhook")
            self.assertIn(f"https://neo.test/companies/{self.company}/workflow/jobs/{job_id}", notice["content"])
            self.assertEqual(notice["allowed_mentions"], {"parse": []})
            self.store.review_workflow_job(self.owner, self.company, job_id, False, "Sửa lời thoại")
            self.assertTrue(work_once(self.store))
            revised_prompt = [payload for url, payload in requests if url.endswith("/chat/completions")][-1]
            self.assertIn("Sửa lời thoại", revised_prompt["messages"][1]["content"])
            self.assertEqual(self.store.workflow_job(self.owner, self.company, job_id)[0]["status"], "review")

    def test_discord_notification_waits_for_webhook_and_retries_failure(self):
        from ai_neo.workers.notifications import send_pending_discord
        job_id = self.store.add_workflow_job(self.owner, self.company, "Bản nháp", "Brief")
        with self.store.connect() as connection:
            connection.execute("UPDATE workflow_jobs SET status='review',result_text='Đã hoàn tất' WHERE id=?", (job_id,))
        with patch("ai_neo.workers.transport.request_json") as send:
            send_pending_discord(self.store)
        send.assert_not_called()
        self.store.save_discord_settings(self.owner, "https://discord.test/webhook", "", "", "")
        with patch("ai_neo.workers.transport.request_json", side_effect=RuntimeError("temporary")):
            send_pending_discord(self.store)
        self.assertEqual(len(self.store.unsent_reviews()), 1)
        with patch("ai_neo.workers.transport.request_json", return_value={}) as send:
            send_pending_discord(self.store)
        self.assertEqual(send.call_count, 1)
        self.assertEqual(self.store.unsent_reviews(), [])

    def test_job_can_advance_without_review(self):
        step = self.steps[0]
        agent = next(a for a in self.agents if a["role_id"] == step["role_id"])
        model = self.store.add_model(self.owner, self.company, "Writer", "http://127.0.0.1:1/v1", "writer", "text", "")
        self.store.set_department_model(self.owner, self.company, agent["department_id"], model)
        job_id = self.store.add_workflow_job(self.owner, self.company, "Tự chuyển", "Brief", review_enabled=False)
        with patch("ai_neo.workers.transport.request_json", return_value={"choices": [{"message": {"content": "Bản nháp"}}]}):
            self.assertTrue(work_once(self.store))
        job, runs = self.store.workflow_job(self.owner, self.company, job_id)
        self.assertEqual(job["step_id"], self.steps[1]["id"])
        self.assertEqual(job["status"], "queued")
        self.assertEqual(len(runs), 1)
        self.assertEqual(len(self.store.unsent_reviews()), 0)


if __name__ == "__main__":
    unittest.main()
