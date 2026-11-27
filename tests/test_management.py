from legacy_fixture import create_legacy_company
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from ai_neo.store import NotFound, Store
from ai_neo.workers.discord import discord_command


class ManagementTests(unittest.TestCase):
    def setUp(self):
        self.folder = TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.store = Store(Path(self.folder.name) / "neo.db")
        with self.store.connect() as connection:
            self.admin = connection.execute("SELECT id FROM users WHERE role = 'admin'").fetchone()[0]

    def test_admin_provisioning_and_permissions(self):
        credentials = (Path(self.folder.name) / "admin-credentials.txt").read_text()
        self.assertIn("Password:", credentials)
        user = self.store.create_user_by_admin(self.admin, "worker@example.test", "long secure password", "user")
        self.assertEqual(len(self.store.admin_users(self.admin)), 2)
        with self.assertRaises(NotFound):
            self.store.admin_users(user)
        with self.assertRaises(ValueError):
            self.store.update_user_by_admin(self.admin, self.admin, "user", False)
        self.store.update_user_by_admin(self.admin, user, "user", False)
        self.assertIsNone(self.store.check_credentials("worker@example.test", "long secure password"))

    def test_fire_recruit_handoff_and_usage(self):
        company = create_legacy_company(self.store, self.admin, "Studio", "film_studio_v1")
        agents, _ = self.store.company_team(self.admin, company)
        self.assertEqual(len(agents), 26)
        target = next(agent for agent in agents if agent["role_title"] == "Biên kịch")
        self.store.ensure_workflow(self.admin, company)
        job_id = self.store.add_workflow_job(self.admin, company, "Tập 1", "Viết mở đầu")
        self.store.fire_agent(self.admin, company, target["id"])
        job, _ = self.store.workflow_job(self.admin, company, job_id)
        self.assertEqual(job["status"], "waiting_model")
        self.assertIsNone(job["agent_id"])
        request = self.store.create_recruitment(self.admin, company, target["role_id"],
                                                "NEO Mới", 3, "Thiếu cấu trúc", "Kịch bản rõ cảnh")
        proposal = self.store.recruitments(self.admin, company)[0]
        self.assertIn("Thiếu cấu trúc", proposal["proposed_prompt"])
        self.store.update_recruitment(self.admin, company, request, "Viết kịch bản có cảnh và lời thoại")
        self.store.hire_recruitment(self.admin, company, request)
        job, _ = self.store.workflow_job(self.admin, company, job_id)
        self.assertEqual(job["status"], "queued")
        new_agent = next(a for a in self.store.agents_all(self.admin, company) if a["name"] == "NEO Mới")
        self.assertEqual(new_agent["prompt"], "Viết kịch bản có cảnh và lời thoại")
        model = self.store.add_model(self.admin, company, "Local", "http://host.docker.internal:11434/v1",
                                     "test", "text", "", 1.5, 2.0)
        self.store.record_usage({"company_id": company, "agent_id": new_agent["id"],
                                 "department_id": target["department_id"], "model_id": model,
                                 "input_cost_per_million": 1.5, "output_cost_per_million": 2.0},
                                {"prompt_tokens": 100, "completion_tokens": 50})
        by_agent, by_department, _ = self.store.insights(self.admin, company)
        self.assertEqual(next(row for row in by_agent if row["name"] == "NEO Mới")["tokens"], 150)
        self.assertEqual(next(row for row in by_department if row["name"] == target["department_name"])["tokens"], 150)
        self.store.generate_reports()
        self.store.generate_reports()
        self.assertEqual(len(self.store.insights(self.admin, company)[2]), 10)

    def test_discord_review_is_owner_scoped(self):
        company = create_legacy_company(self.store, self.admin, "Studio", "film_studio_v1")
        self.store.ensure_workflow(self.admin, company)
        job_id = self.store.add_workflow_job(self.admin, company, "Tập 1", "Viết mở đầu")
        with self.store.connect() as connection:
            connection.execute("UPDATE workflow_jobs SET status = 'review' WHERE id = ?", (job_id,))
        account = {"user_id": self.admin}
        self.assertIn("Đã duyệt", discord_command(self.store, account, f"!neo duyet {job_id}"))
        self.assertEqual(self.store.workflow_job(self.admin, company, job_id)[0]["status"], "queued")

    def test_discord_conversation_uses_local_model(self):
        company = create_legacy_company(self.store, self.admin, "Studio", "film_studio_v1")
        agents, _ = self.store.company_team(self.admin, company)
        agent = agents[0]
        paid = self.store.add_model(self.admin, company, "Paid", "https://api.example.test/v1",
                                    "paid-model", "text", "", input_cost=10, output_cost=10)
        self.store.set_department_model(self.admin, company, agent["department_id"], paid)
        with patch("ai_neo.workers.transport.request_json", return_value={
            "message": {"content": "Tôi đang nghỉ một chút."}, "prompt_eval_count": 12, "eval_count": 8,
        }) as call:
            answer = discord_command(self.store, {"user_id": self.admin}, f"!neo hoi {agent['id']} Bạn đang làm gì?")
        self.assertIn("Tôi đang nghỉ", answer)
        self.assertTrue(call.call_args.args[0].endswith("/api/chat"))
        self.assertEqual(call.call_args.args[1]["model"], "qwen3:1.7b")
        with self.store.connect() as connection:
            usage = connection.execute("SELECT model_id,estimated_cost_usd FROM model_usage WHERE source='discord'").fetchone()
        self.assertEqual(tuple(usage), (None, 0))

    def test_legacy_agent_models_are_consolidated_by_department(self):
        company = create_legacy_company(self.store, self.admin, "Studio chung model", "film_studio_v1")
        agents, _ = self.store.company_team(self.admin, company)
        first, second = agents[0], next(a for a in agents if a["department_id"] != agents[0]["department_id"])
        shared = self.store.add_model(self.admin, company, "Phòng", "http://ollama:11434/v1", "shared", "text", "")
        old = self.store.add_model(self.admin, company, "Cá nhân", "http://ollama:11434/v1", "old", "text", "")
        self.store.set_department_model(self.admin, company, first["department_id"], shared)
        with self.store.connect() as connection:
            connection.execute("UPDATE agents SET model_id=? WHERE id IN (?,?)", (old, first["id"], second["id"]))
        Store(self.store.path)
        with self.store.connect() as connection:
            self.assertEqual(connection.execute("SELECT model_id FROM departments WHERE id=?",
                                                (first["department_id"],)).fetchone()[0], shared)
            self.assertEqual(connection.execute("SELECT model_id FROM departments WHERE id=?",
                                                (second["department_id"],)).fetchone()[0], old)
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM agents WHERE company_id=? AND model_id IS NOT NULL",
                                                (company,)).fetchone()[0], 0)
        with self.assertRaises(ValueError):
            self.store.update_agent(self.admin, company, first["id"], first["role_id"], old)


if __name__ == "__main__":
    unittest.main()
