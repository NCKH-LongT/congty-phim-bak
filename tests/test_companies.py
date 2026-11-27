from legacy_fixture import create_legacy_company
import json
import re
from ai_neo.store import Store
from support.http import CompanyCase


class CompaniesTests(CompanyCase):
    def test_seeded_and_existing_generated_names_become_real_names(self):
        _, _, path = self.owner.create_company("Studio Tên mới")
        company_id = path.rsplit("/", 1)[-1]
        with self.server.store.connect() as connection:
            agents = connection.execute("SELECT id, name FROM agents WHERE company_id = ? AND system_key=''", (company_id,)).fetchall()
            self.assertEqual(connection.execute("SELECT name FROM agents WHERE company_id=? AND system_key='liem_iso'",(company_id,)).fetchone()[0],"Liêm ISO")
            self.assertTrue(agents)
            self.assertEqual({row["name"] for row in agents}, {"An","Minh","Linh","Khôi","Vy","Sơn","Mai","Hải","Thảo","Nam","Quân","Bình"})
            self.assertEqual(len({row["name"] for row in agents}), len(agents))
            agent_id = agents[0]["id"]
            connection.execute("UPDATE agents SET name = 'NEO Minh' WHERE id = ?", (agent_id,))
        Store(self.server.store.path)
        with self.server.store.connect() as connection:
            name = connection.execute("SELECT name FROM agents WHERE id = ?", (agent_id,)).fetchone()["name"]
        self.assertFalse(name.startswith(("NEO ", "Liêm's ")))
        self.assertGreaterEqual(len(name.split()), 3)

    def test_multiple_companies_and_template_copies(self):
        status, html, first = self.owner.create_company("Studio Một")
        self.assertEqual(status, 200)
        self.assertIn("7 phòng ban · 13 vai trò", html)
        self.assertIn("Biên kịch", html)
        self.assertIn("Hoàn thiện và xuất phim", html)
        _, _, second = self.owner.create_company("Studio Hai")
        self.assertNotEqual(first, second)
        status, html, _ = self.owner.post(
            first + "/departments", name="Phòng Mới", responsibilities="Phụ trách phụ đề"
        )
        self.assertEqual(status, 200)
        self.assertIn("8 phòng ban · 13 vai trò", html)
        department = re.search(r'<article class="panel department" id="d-([^"]+)">\s*<h2><button[^>]+>Phòng Mới</button>', html)[1]
        self.assertIn(f'data-focus-department="{department}"', html)
        status, html, _ = self.owner.post(
            f"{first}/departments/{department}/roles",
            title="Biên tập phụ đề", responsibilities="Soát thời lượng hiển thị."
        )
        self.assertEqual(status, 200)
        self.assertIn("8 phòng ban · 14 vai trò", html)
        _, html, _ = self.owner.request(second)
        self.assertIn("7 phòng ban · 13 vai trò", html)
        self.assertNotIn("Phòng Mới", html)
        _, html, _ = self.owner.request("/")
        self.assertIn("Studio Một", html)
        self.assertIn("Studio Hai", html)

    def test_ownership_and_company_department_scope(self):
        _, html, first = self.owner.create_company("Studio Riêng")
        department_id = re.search(r'id="d-([^"]+)"', html)[1]
        _, _, second = self.owner.create_company("Công ty trống", "empty")
        visitor = self.visitor("visitor@example.com")
        status, html, _ = visitor.request("/")
        self.assertEqual(status, 200)
        self.assertNotIn("Studio Riêng", html)
        self.assertEqual(visitor.request(first)[0], 404)
        self.assertEqual(visitor.post(first + "/departments", name="X", responsibilities="Y")[0], 404)
        first_role_path = f"{first}/departments/{department_id}/roles"
        self.assertEqual(visitor.post(first_role_path, title="X", responsibilities="Y")[0], 404)
        other_role_path = f"{second}/departments/{department_id}/roles"
        self.assertEqual(self.owner.post(other_role_path, title="X", responsibilities="Y")[0], 404)
        self.assertIn("1 phòng ban · 1 vai trò", self.owner.request(second)[1])

    def test_model_settings_and_workflow_pages(self):
        owner = self.server.store.check_credentials("owner@example.com", "a long test password")
        company = '/companies/' + create_legacy_company(self.server.store, owner, 'Custom workflow lịch sử', 'film_studio_v1')
        self.owner.request(company)
        status, html, _ = self.owner.request(company + "/settings")
        self.assertEqual(status, 200)
        self.assertIn("Film Studio MCP", html)
        self.assertIn("Kết nối API / model", html)
        status, html, _ = self.owner.request(company + "/workflow")
        self.assertEqual(status, 200)
        self.assertIn("Kịch bản", html)
        self.assertIn("Ảnh nhân vật", html)
        self.assertIn("Bối cảnh", html)
        self.assertIn("Đạo cụ", html)
        status, html, _ = self.owner.post(company + "/workflow/jobs", title="Tập thử", brief="Một cảnh mở đầu")
        self.assertEqual(status, 200)
        self.assertIn("Tập thử", html)
        self.assertIn("Kết quả hiện tại", html)

    def test_six_room_editor_and_episode_pages(self):
        _, html, company = self.owner.create_company("Studio Mới", "film_studio_v2")
        self.assertIn("7 phòng ban", html)
        self.assertIn("Kế hoạch phim", html)
        status, html, _ = self.owner.request(company + "/office-layout")
        self.assertEqual(status, 200)
        self.assertIn("Bố trí văn phòng", html)
        plan = self.server.store.office_layout(self.server.store.check_credentials("owner@example.com", "a long test password"), company.rsplit("/", 1)[-1])
        draft = plan["draft"]
        draft["objects"][0]["x"] = -14.5
        status, body, _ = self.owner.post(company + "/office-layout/save", revision="0", layout=json.dumps(draft))
        self.assertEqual(status, 200, body)
        self.assertEqual(self.owner.post(company + "/office-layout/publish", revision="1")[0], 200)
        scene = json.loads(self.owner.request(company + "/scene.json")[1])
        self.assertEqual(scene["layout"]["objects"][0]["x"], -14.5)
        status, _, _ = self.owner.post(company + "/production/episodes", title="Tập đầu", brief="Mở đầu", budget="2")
        self.assertEqual(status, 400)  # old production writer is disabled for a film company
        status, html, url = self.owner.request(company + "/production")
        self.assertEqual(status, 200)
        self.assertTrue(url.endswith('/studio'))
        self.assertIn("Tạo kế hoạch", html)

    def test_model_catalog_and_pasted_key_are_private(self):
        _, _, company = self.owner.create_company("Model Studio")
        html = self.owner.request(company + "/settings")[1]
        self.assertIn("Gemini 3.5 Flash-Lite", html)
        self.assertIn("Grok Imagine Image 2.0", html)
        self.assertIn("Llama 3.2 1B", html)
        self.assertIn("Bộ định tuyến model miễn phí", html)
        key = "test-secret-key-keep-private"
        item = next(i for i in self.server.store.model_catalog() if i['model_name']=='gemini-3.5-flash-lite')
        self.assertEqual(self.owner.post(company + "/models/catalog/" + item['id'], api_key=key, enabled='1')[0], 200)
        owner_id = self.server.store.check_credentials("owner@example.com", "a long test password")
        models = self.server.store.models(owner_id, company.rsplit("/", 1)[1])
        self.assertEqual(models[0]["api_key"], key)
        html = self.owner.request(company + "/settings")[1]
        self.assertIn("Đã lưu trong hệ thống", html)
        self.assertNotIn(key, html)

    def test_output_escaping_and_duplicate_department(self):
        _, html, company = self.owner.create_company("<Studio>", "empty")
        self.assertIn("&lt;Studio&gt;", html)
        self.assertNotIn("<Studio>", html)
        self.assertEqual(
            self.owner.post(company + "/departments", name="Sound", responsibilities="Audio")[0], 200
        )
        self.assertEqual(
            self.owner.post(company + "/departments", name="sound", responsibilities="Audio")[0], 400
        )
