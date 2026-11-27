"""Behavioral checks for the six-room template, shot handoff and office plan."""
from legacy_fixture import create_legacy_company

import json
from subprocess import CompletedProcess
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from uuid import uuid4

from ai_neo.production import SPECIALISTS
from ai_neo.store import NotFound, Store
from ai_neo.video import render_timeline
from ai_neo.workers.jobs import work_once


class ProductionLayoutTests(unittest.TestCase):
    def setUp(self):
        self.folder = TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.store = Store(Path(self.folder.name) / "studio.db")
        self.owner = self.store.register("owner@studio.test", "a long test password")
        self.company = create_legacy_company(self.store, self.owner, "Studio Sáu Phòng", "film_studio_v2")

    def test_six_room_shot_workflow_and_revision_gate(self):
        _, departments = self.store.company(self.owner, self.company)
        self.assertEqual([item[0]["name"] for item in departments],
                         ["Trao đổi với user", "Kịch bản", "Vẽ ảnh", "Kỹ thuật", "Quay", "Hậu kỳ"])
        model_id = self.store.add_model(self.owner, self.company, "Mock text", "http://example.test/v1", "mock", "text", "")
        self.store.set_department_model(self.owner, self.company, departments[1][0]["id"], model_id)
        episode = self.store.create_episode(self.owner, self.company, "Tập 1", "Câu chuyện tại bến tàu", 5)
        shots = [self.store.create_shot(self.owner, self.company, episode, f"Shot {n}", 6, "16:9") for n in range(1, 4)]
        self.assertTrue(work_once(self.store))
        self.assertEqual(self.store.shot_detail(self.owner, self.company, shots[0])[1]["scene"]["status"], "blocked_budget")
        self.store.setup_mcp(self.owner, "private-passcode")
        self.assertTrue(self.store.approve_episode_budget(self.owner, self.company, episode, 5, "private-passcode"))
        with patch("ai_neo.workers.transport.request_json", return_value={"choices":[{"message":{"content":"Bản nháp có thể dựng"}}],"usage":{}}):
            for _ in range(18):
                self.assertTrue(work_once(self.store))
        for shot_id in shots:
            shot, parts, history = self.store.shot_detail(self.owner, self.company, shot_id)
            self.assertEqual(shot["status"], "review")
            self.assertEqual({parts[kind]["status"] for kind in SPECIALISTS}, {"done"})
            self.assertEqual(parts["lead"]["status"], "review")
            self.assertEqual(len(history), 6)
        shot, parts, _ = self.store.shot_detail(self.owner, self.company, shots[0])
        self.assertFalse(self.store.approve_shot(self.owner, self.company, shots[0], shot["revision"], "wrong"))
        self.assertTrue(self.store.approve_shot(self.owner, self.company, shots[0], shot["revision"], "private-passcode"))
        with self.assertRaises(ValueError):
            self.store.approve_shot(self.owner, self.company, shots[0], shot["revision"], "private-passcode")
        next_revision = self.store.save_shot_part(self.owner, self.company, shots[0], "dialogue", "Sửa lời thoại", shot["revision"])
        updated, updated_parts, _ = self.store.shot_detail(self.owner, self.company, shots[0])
        self.assertEqual(updated["status"], "draft")
        self.assertEqual(updated["revision"], next_revision)
        self.assertEqual(updated_parts["lead"]["status"], "queued")
        self.assertEqual(updated_parts["scene"]["revision"], parts["scene"]["revision"])
        with self.assertRaises(ValueError):
            self.store.save_shot_part(self.owner, self.company, shots[0], "camera", "Stale", shot["revision"])

    def test_layout_draft_publish_conflict_and_ownership(self):
        other = self.store.register("other@studio.test", "a long test password")
        with self.assertRaises(NotFound):
            self.store.office_layout(other, self.company)
        initial = self.store.office_layout(self.owner, self.company)
        self.assertEqual(len(initial["draft"]["objects"]), 6)
        draft = json.loads(json.dumps(initial["draft"]))
        draft["objects"][0]["x"] = -14.5
        draft["objects"].append({"id":"desk-extra", "type":"desk", "department_id":"",
                                 "x":0, "z":0, "rotation":0, "width":1.7, "depth":.9})
        self.assertEqual(self.store.save_office_layout(self.owner, self.company, draft, 0), 1)
        self.assertNotEqual(self.store.office_layout(self.owner, self.company)["published"], draft)
        with self.assertRaises(ValueError):
            self.store.save_office_layout(self.owner, self.company, draft, 0)
        self.store.publish_office_layout(self.owner, self.company, 1)
        self.assertEqual(self.store.office_layout(self.owner, self.company)["published"]["objects"][-1]["id"], "desk-extra")
        with self.assertRaises(ValueError):
            self.store.publish_office_layout(self.owner, self.company, 0)
        draft["objects"][1]["x"] = -14.5
        with self.assertRaises(ValueError):
            self.store.save_office_layout(self.owner, self.company, draft, 1)
        old = create_legacy_company(self.store, self.owner, "Studio Cũ", "film_studio_v1")
        _, old_departments = self.store.company(self.owner, old)
        self.assertEqual(len(old_departments), 8)
        self.assertEqual(len(self.store.office_layout(self.owner, old)["draft"]["objects"]), 8)

    def test_timeline_only_uses_approved_shot_and_take_snapshot(self):
        episode = self.store.create_episode(self.owner, self.company, "Tập dựng", "Hai cảnh")
        shot_ids = [self.store.create_shot(self.owner, self.company, episode, f"Cảnh {n}", 6, "16:9")
                    for n in (1, 2)]
        self.store.setup_mcp(self.owner, "private-passcode")
        self.store.ensure_workflow(self.owner, self.company)
        job = self.store.add_workflow_job(self.owner, self.company, "Nguồn take", "Ảnh nháp")
        with self.assertRaises(ValueError):
            self.store.prepare_episode_export(self.owner, self.company, episode)

        for number, shot_id in enumerate(shot_ids, 1):
            revision = 0
            for kind in SPECIALISTS:
                revision = self.store.save_shot_part(self.owner, self.company, shot_id, kind, f"{kind} {number}", revision)
            revision = self.store.save_shot_part(self.owner, self.company, shot_id, "lead", "Prompt tổng hợp", revision)
            self.assertTrue(self.store.approve_shot(self.owner, self.company, shot_id, revision, "private-passcode"))
            take_id = f"00000000-0000-4000-8000-{number:012d}"
            folder = Path(self.folder.name) / "videos" / self.company
            folder.mkdir(parents=True, exist_ok=True)
            (folder / f"{take_id}.mp4").write_bytes(f"take {number}".encode())
            with self.store.connect() as connection:
                connection.execute("""INSERT INTO video_takes(id,company_id,job_id,status,file_name)
                                      VALUES (?,?,?,'approved',?)""", (take_id, self.company, job, f"{take_id}.mp4"))
            self.store.link_shot_take(self.owner, self.company, shot_id, take_id)
            self.store.save_shot_editing(self.owner, self.company, shot_id, f"Lời cảnh {number}",
                                         "Nhạc nhẹ có bản quyền", "Tiếng bước chân")
        with self.store.connect() as connection:
            connection.execute('''INSERT INTO film_connections(company_id,client_id,access_token,project_id,expires_at)
                VALUES (?,?,?,?,?)''', (self.company, 'client', 'token', 'project-1', 9999999999))
        self.store.save_film_srt(self.owner, self.company, 'project-1', 'remote-take', 'remote-job',
                                 '1\n00:00:00,500 --> 00:00:01,500\nXin chào\n\n'
                                 '2\n00:00:02,000 --> 00:00:03,000\nHẹn gặp lại\n')
        self.store.link_film_srt_to_shot(self.owner, self.company, shot_ids[0], 'remote-job')
        export_id = self.store.prepare_episode_export(self.owner, self.company, episode)
        self.assertEqual(self.store.prepare_episode_export(self.owner, self.company, episode), export_id)
        claimed = self.store.claim_timeline_export()
        self.assertEqual(claimed["id"], export_id)

        def fake_run(command, **kwargs):
            if command[0] == "ffprobe":
                return CompletedProcess(command, 0, stdout='{"format":{"duration":"5.4"}}')
            Path(command[-1]).write_bytes(b"final mp4")
            return CompletedProcess(command, 0)
        with patch("ai_neo.video.subprocess.run", side_effect=fake_run):
            file_name, srt_name, cue_name, duration = render_timeline(self.store, claimed)
        self.assertEqual(duration, 10.8)
        srt = (Path(self.folder.name) / "exports" / self.company / srt_name).read_text()
        self.assertIn('00:00:00,500 --> 00:00:01,500\nXin chào', srt)
        self.assertIn('00:00:02,000 --> 00:00:03,000\nHẹn gặp lại', srt)
        self.assertNotIn('Lời cảnh 1', srt)
        self.assertIn("00:00:05,400 --> 00:00:10,800", srt)
        self.assertIn("Lời cảnh 2", srt)
        self.store.finish_timeline_export(export_id, file_name, srt_name, cue_name, duration)
        self.assertTrue(self.store.approve_timeline_export(self.owner, self.company, export_id, "private-passcode"))
        with self.assertRaises(ValueError):
            self.store.approve_timeline_export(self.owner, self.company, export_id, "private-passcode")
        updated = self.store.shot_detail(self.owner, self.company, shot_ids[0])[0]
        self.store.save_shot_part(self.owner, self.company, shot_ids[0], "dialogue", "Lời mới", updated["revision"])
        with self.assertRaises(ValueError):
            self.store.prepare_episode_export(self.owner, self.company, episode)

    def test_convert_old_studio_preserves_roles_agents_and_workflow(self):
        old_company = create_legacy_company(self.store, self.owner, "Studio Tám Phòng", "film_studio_v1")
        self.store.ensure_workflow(self.owner, old_company)
        job_id = self.store.add_workflow_job(self.owner, old_company, "Việc đang chạy", "Giữ nguyên việc")
        _, original_departments = self.store.company(self.owner, old_company)
        with self.store.connect() as connection:
            for department, body in ((original_departments[1][0], "Báo cáo nội dung"),
                                     (original_departments[2][0], "Báo cáo đạo diễn")):
                connection.execute(
                    """INSERT INTO insight_reports(id,company_id,kind,department_id,report_day,body)
                       VALUES (?,?,'manager',?,'2026-11-16',?)""",
                    (str(uuid4()), old_company, department["id"], body),
                )
        original_roles = {role["id"] for _, roles in original_departments for role in roles}
        original_agents = {agent["id"] for agent in self.store.agents_all(self.owner, old_company)}
        old_job, _ = self.store.workflow_job(self.owner, old_company, job_id)
        plan = self.store.office_layout(self.owner, old_company)["draft"]
        self.store.save_office_layout(self.owner, old_company, plan, 0)
        self.store.publish_office_layout(self.owner, old_company, 1)
        self.store.convert_company_six_room(self.owner, old_company)
        company, new_departments = self.store.company(self.owner, old_company)
        self.assertEqual(company["organization_variant"], "six_room")
        self.assertEqual(len(new_departments), 6)
        self.assertTrue(original_roles.issubset({role["id"] for _, roles in new_departments for role in roles}))
        self.assertTrue(original_agents.issubset({agent["id"] for agent in self.store.agents_all(self.owner, old_company)}))
        new_job, _ = self.store.workflow_job(self.owner, old_company, job_id)
        self.assertEqual((new_job["step_id"], new_job["status"]), (old_job["step_id"], old_job["status"]))
        self.assertEqual(len([item for item in self.store.office_layout(self.owner, old_company)["published"]["objects"]
                              if item["type"] == "room"]), 6)
        with self.store.connect() as connection:
            reports = connection.execute(
                "SELECT body FROM insight_reports WHERE company_id=? AND kind='manager' AND report_day='2026-11-16'",
                (old_company,),
            ).fetchall()
        self.assertEqual(len(reports), 1)
        self.assertIn("Báo cáo nội dung", reports[0]["body"])
        self.assertIn("Báo cáo đạo diễn", reports[0]["body"])


if __name__ == "__main__":
    unittest.main()
