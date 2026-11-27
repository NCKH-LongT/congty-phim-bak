"""ISO provisioning, tenant boundaries, and protected system identities."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from ai_neo.store import NotFound, Store
from ai_neo.agent_chat import respond_to_agent
from legacy_fixture import create_legacy_company


class IsoFoundationTests(unittest.TestCase):
    def test_admin_versions_tenant_iso_skill(self):
        company = self.store.create_company(self.other, 'Tenant ISO', 'liem_movie_v1')
        with self.store.connect() as db:
            dep = db.execute("SELECT id FROM departments WHERE company_id=? AND system_key='iso'",(company,)).fetchone()[0]
        content = 'Mô tả trách nhiệm, bước duyệt và quy tắc bàn giao cho nhân sự ISO. ' * 3
        with self.assertRaises(NotFound):
            self.store.edit_department_skill(self.other,company,dep,1,content,'test')
        self.assertEqual(self.store.edit_department_skill(self.owner,company,dep,1,content,'test'),2)

    def test_iso_skill_is_versioned_snapshotted_and_excluded_from_director(self):
        company = self.store.create_company(self.owner, 'ISO skill', 'liem_movie_v1')
        agent = self.store.iso_agent_id(self.owner, company)
        first = self.store.work_skill({'company_id': company, 'agent_id': agent, 'request_id': 'snapshot-1'}, 'chat')
        self.assertIn('Skill Liêm ISO', first)
        with self.store.connect() as db:
            department = db.execute("SELECT id FROM departments WHERE company_id=? AND system_key='iso'", (company,)).fetchone()[0]
        with self.assertRaises(NotFound):
            self.store.request_skill_improvement(self.owner, company, department, 1, 'Cải tiến skill ISO')
        changed = 'Bản skill ISO mới. ' + ('Kiểm tra chất lượng và bàn giao. ' * 3)
        self.store.edit_department_skill(self.owner, company, department, 1, changed, 'Cập nhật')
        old = self.store.work_skill({'company_id': company, 'agent_id': agent, 'request_id': 'snapshot-1'}, 'chat')
        new = self.store.work_skill({'company_id': company, 'agent_id': agent, 'request_id': 'snapshot-2'}, 'chat')
        self.assertEqual(first, old)
        self.assertIn('Bản skill ISO mới', new)
        with self.store.connect() as db:
            with self.assertRaises(ValueError):
                self.store._save_department_skill(db, company, department, 2, changed + ' bổ sung', 'Phó giám đốc', 'test')

    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "studio.sqlite"
        self.store = Store(self.path)
        with self.store.connect() as db:
            self.owner = db.execute("SELECT id FROM users WHERE role='admin'").fetchone()[0]
        self.other = self.store.create_user_by_admin(
            self.owner, "other-iso@example.test", "another long password", "user"
        )

    def test_provision_once_for_film_and_existing_company(self):
        company = self.store.create_company(self.owner, "Film", "liem_movie_v1")
        workflow, revisions, slots = self.store.iso_workflow_context(self.owner, company)
        self.assertEqual((workflow["execution_owner"], workflow["admission_state"]), ("legacy", "open"))
        self.assertIsNone(workflow["active_revision_id"])
        self.assertEqual(len(revisions), 0)
        self.assertEqual(len(self.store.company(self.owner, company)[1]), 9)
        self.assertEqual(sum(slot["stable_role_key"] == "iso.workflow_manager" for slot in slots), 1)
        before = (workflow["workflow_id"], len(slots))
        self.store = Store(self.path)
        workflow, _, slots = self.store.iso_workflow_context(self.owner, company)
        self.assertEqual((workflow["workflow_id"], len(slots)), before)
        with self.store.connect() as db:
            self.assertEqual(db.execute(
                "SELECT COUNT(*) FROM agents WHERE company_id=? AND system_key='liem_iso'", (company,)
            ).fetchone()[0], 1)

    def test_backfill_keeps_user_named_iso_room(self):
        company = create_legacy_company(self.store, self.owner, "Legacy", "film_studio_v1")
        with self.store.connect() as db:
            existing = db.execute(
                "SELECT id FROM departments WHERE company_id=? ORDER BY position LIMIT 1", (company,)
            ).fetchone()[0]
            db.execute("UPDATE departments SET name='Phòng ISO' WHERE id=?", (existing,))
        self.store = Store(self.path)
        with self.store.connect() as db:
            user_room = db.execute("SELECT system_key FROM departments WHERE id=?", (existing,)).fetchone()[0]
            system_room = db.execute(
                "SELECT name FROM departments WHERE company_id=? AND system_key='iso'", (company,)
            ).fetchone()[0]
            self.assertEqual(user_room, "")
            self.assertTrue(system_room.startswith("Phòng ISO (hệ thống"))
        self.store = Store(self.path)
        with self.store.connect() as db:
            self.assertEqual(db.execute(
                "SELECT COUNT(*) FROM departments WHERE company_id=? AND system_key='iso'", (company,)
            ).fetchone()[0], 1)

    def test_system_agent_and_role_cannot_be_reassigned_or_fired(self):
        company = self.store.create_company(self.owner, "Company", "empty")
        with self.store.connect() as db:
            agent = db.execute(
                "SELECT id,role_id FROM agents WHERE company_id=? AND system_key='liem_iso'",
                (company,),
            ).fetchone()
            department = db.execute(
                "SELECT id FROM departments WHERE company_id=? AND system_key='iso'",
                (company,),
            ).fetchone()[0]
        with self.assertRaises(NotFound):
            self.store.fire_agent(self.owner, company, agent["id"])
        with self.assertRaises(NotFound):
            self.store.add_agent(self.owner, company, agent["role_id"], "Copy", 0)
        with self.assertRaises(NotFound):
            self.store.add_role(self.owner, company, department, "Copy", "No")
        with self.assertRaises(NotFound):
            self.store.add_task(self.owner, company, agent["id"], "Wrong route")
        regular = self.store.add_department(self.owner, company, "Production", "Produce")
        self.store.add_role(self.owner, company, regular, "Producer", "Produce")
        role = next(r for d, roles in self.store.company(self.owner, company)[1]
                    for r in roles if d["id"] == regular)
        with self.assertRaises(NotFound):
            self.store.update_agent(self.owner, company, agent["id"], role["id"])

    def test_drafts_are_scoped_and_only_one_is_open(self):
        company = self.store.create_company(self.owner, "Owned", "empty")
        other_company = self.store.create_company(self.other, "Other", "empty")
        request_id = self.store.iso_create_draft(
            self.owner, company, {"steps": [{"id": "brief"}]}, "Start with a brief"
        )
        workflow, revisions, _ = self.store.iso_workflow_context(self.owner, company)
        self.assertEqual(len(revisions), 1)
        self.assertEqual(revisions[0]["state"], "draft")
        self.assertEqual(revisions[0]["workflow_id"], workflow["workflow_id"])
        with self.store.connect() as db:
            self.assertEqual(db.execute(
                "SELECT draft_revision_id FROM workflow_change_requests WHERE id=?", (request_id,)
            ).fetchone()[0], revisions[0]["id"])
        with self.assertRaises(ValueError):
            self.store.iso_create_draft(self.owner, company, {"steps": []}, "duplicate")
        with self.assertRaises(NotFound):
            self.store.iso_workflow_context(self.other, company)
        with self.assertRaises(NotFound):
            self.store.iso_create_draft(self.owner, other_company, {"steps": []}, "foreign")

    def test_iso_chat_replies_without_creating_work(self):
        company = self.store.create_company(self.owner, "ISO chat", "liem_movie_v1")
        agent = self.store.iso_agent_id(self.owner, company)
        with self.store.connect() as db:
            before = db.execute('SELECT count(*) FROM tasks WHERE company_id=?', (company,)).fetchone()[0]
        answer = '{"reply":"Bạn muốn bắt đầu từ brief hay bước duyệt?","options":["Bắt đầu từ brief","Bắt đầu từ bước duyệt"]}'
        with patch('ai_neo.agent_chat.run_social_chat', return_value=answer) as model:
            result = respond_to_agent(self.store, self.owner, company, agent,
                                      'Hãy tạo quy trình mới cho phim', 'iso-test-request')
        self.assertEqual(result['actions'], [])
        self.assertIn('brief', result['answer'])
        self.assertEqual(result['suggestions'], ['Bắt đầu từ brief', 'Bắt đầu từ bước duyệt'])
        self.assertIn('chưa có quyền tạo', model.call_args.args[2][0]['content'])
        self.assertIn('Skill Liêm ISO', model.call_args.args[2][0]['content'])
        with self.store.connect() as db:
            self.assertEqual(db.execute('SELECT count(*) FROM tasks WHERE company_id=?', (company,)).fetchone()[0], before)


if __name__ == "__main__":
    unittest.main()
