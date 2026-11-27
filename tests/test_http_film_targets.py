import json
from unittest.mock import patch
from support.http import CompanyCase
from support.film_sync import TOOLS


class FilmTargetHTTPTests(CompanyCase):
    def target_fixture(self, linked=True):
        _, _, root = self.owner.create_company('Samurai', 'liem_movie_v1')
        cid = root.rsplit('/', 1)[-1]
        store = self.server.store
        with store.connect() as c:
            uid = c.execute('SELECT owner_id FROM companies WHERE id=?', (cid,)).fetchone()[0]
        pid = store.create_studio_plan(uid, cid, 'Samurai', 'Phim một phút', film_sync=False)
        with store.connect() as c:
            if linked:
                c.execute("UPDATE studio_plans SET film_project_id='remote-plan',film_project_name='Phim đã liên kết' WHERE id=?", (pid,))
            job = dict(c.execute("SELECT * FROM workflow_jobs WHERE plan_id=? AND node_key='characters'", (pid,)).fetchone())
        return root, job

    def test_unconfigured_catalog_explains_missing_input_then_reload_offers_real_choices(self):
        root, job = self.target_fixture()
        url = root + '/studio?target_job=' + job['id']
        # Exact response observed on production: a connected project with no catalog.
        responses = [{'structuredContent': {'configured': False}},
                     {'structuredContent': {'configured': True, 'entries': [{'code': 'C01', 'name': 'Samurai'}]}}]
        with patch('ai_neo.film_mcp.list_tools', return_value=TOOLS), patch(
                'ai_neo.film_mcp.call_tool', side_effect=responses) as call:
            status, html, _ = self.owner.request(url)
            self.assertEqual(status, 200)
            self.assertIn('Đã liên kết:', html)
            self.assertIn('Phim đã liên kết', html)
            self.assertIn('/projects/remote-plan', html)
            self.assertIn('chưa thiết lập danh mục prompt ảnh', html)
            self.assertIn('C01, C02', html)
            self.assertIn('Đọc lại từ Film Studio', html)
            self.assertNotIn('<select name="target_id"', html)
            self.assertIn('data-company-health', html)
            self.assertNotIn('data-live-region', html)  # Realtime must not repeatedly call MCP.
            status, html, _ = self.owner.request(url)
            self.assertEqual(status, 200)
            self.assertIn('<option value="C01">', html)
            self.assertIn('Nhân vật cần tạo ảnh', html)
            self.assertNotIn('Cần bổ sung đầu vào', html)
            self.assertTrue(all(c.args[3] == 'film_get_image_prompt_catalog' for c in call.call_args_list))
        with self.server.store.connect() as c:
            self.assertEqual(c.execute('SELECT COUNT(*) FROM studio_film_targets').fetchone()[0], 0)
            self.assertEqual(c.execute('SELECT COUNT(*) FROM studio_film_operations').fetchone()[0], 0)

    def test_unlinked_plan_has_recovery_action_without_remote_calls_or_forged_target(self):
        root, job = self.target_fixture(linked=False)
        with patch('ai_neo.film_mcp.list_tools') as tools, patch('ai_neo.film_mcp.call_tool') as call:
            status, html, _ = self.owner.request(root + '/studio?target_job=' + job['id'])
            self.assertEqual(status, 200)
            self.assertIn('Chưa liên kết dự án', html)
            self.assertIn('Tạo / liên kết lại dự án', html)
            self.assertIn('/studio/film-project', html)
            self.assertNotIn('<select name="target_id"', html)
            status, _, _ = self.owner.post(root + '/studio/film-target', job_id=job['id'],
                revision=str(job['input_revision']), target_id='C01')
            self.assertEqual(status, 400)
            tools.assert_not_called()
            call.assert_not_called()
        with self.server.store.connect() as c:
            self.assertEqual(c.execute('SELECT COUNT(*) FROM studio_film_targets').fetchone()[0], 0)

    def test_catalog_read_failure_does_not_claim_the_catalog_is_missing(self):
        from ai_neo.film_mcp import FilmMCPError
        root, job = self.target_fixture()
        with patch('ai_neo.film_mcp.list_tools', return_value=TOOLS), patch(
                'ai_neo.film_mcp.call_tool', side_effect=FilmMCPError('MCP HTTP 503')):
            status, html, _ = self.owner.request(root + '/studio?target_job=' + job['id'])
        self.assertEqual(status, 200)
        self.assertIn('Chưa đọc được danh sách', html)
        self.assertNotIn('Cần bổ sung đầu vào', html)
        self.assertNotIn('<select name="target_id"', html)

    def test_choose_remote_character_save_revision_and_require_ownership_csrf(self):
        _, _, root = self.owner.create_company('Samurai', 'liem_movie_v1')
        cid = root.rsplit('/', 1)[-1]
        store = self.server.store
        with store.connect() as c:
            uid = c.execute('SELECT owner_id FROM companies WHERE id=?', (cid,)).fetchone()[0]
        pid = store.create_studio_plan(uid, cid, 'Samurai', 'Phim một phút', film_sync=False)
        with store.connect() as c:
            c.execute("UPDATE studio_plans SET film_project_id='remote-plan' WHERE id=?", (pid,))
            job = c.execute("SELECT * FROM workflow_jobs WHERE plan_id=? AND node_key='characters'", (pid,)).fetchone()
        url = root + '/studio?target_job=' + job['id']
        def read(store, owner, company, name, args):
            self.assertEqual(name, 'film_get_image_prompt_catalog')
            self.assertEqual(args, {'projectId': 'remote-plan'})
            return {'structuredContent': {'entries':[{'code':'C01', 'name':'Samurai <img onerror=alert(1)>'}]}}
        with patch('ai_neo.film_mcp.list_tools', return_value=TOOLS), patch('ai_neo.film_mcp.call_tool', side_effect=read):
            status, html, _ = self.owner.request(url)
            self.assertEqual(status, 200)
            self.assertIn('<select name="target_id"', html)
            self.assertIn('&lt;img', html)
            self.assertNotIn('<img onerror', html)
            post = root + '/studio/film-target'
            data = dict(job_id=job['id'], revision=str(job['input_revision']), target_id='C01')
            self.assertEqual(self.owner.request(post, data)[0], 403)
            self.assertEqual(self.owner.post(post, **data)[0], 200)
            with store.connect() as c:
                row = c.execute('SELECT * FROM studio_film_targets WHERE job_id=?', (job['id'],)).fetchone()
            self.assertEqual(json.loads(row['target_json']), {'catalogCode':'C01'})
            self.assertEqual(row['project_id'], 'remote-plan')
            visitor = self.visitor('stranger@targets.test')
            self.assertEqual(visitor.request(url)[0], 404)
            self.assertEqual(visitor.post(post, **data)[0], 404)
