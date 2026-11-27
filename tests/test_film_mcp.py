from legacy_fixture import create_legacy_company
from pathlib import Path
import base64
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlsplit

from ai_neo import film_mcp
from ai_neo.film_mcp import client, oauth, projects as film_projects, uploads
from ai_neo.store import Store


class FilmMCPTests(unittest.TestCase):
    def test_local_png_transfer_uses_mcp_chunks_and_detects_tampering(self):
        png = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/U6kAAAAASUVORK5CYII=')
        with TemporaryDirectory() as folder:
            store = Store(Path(folder) / 'studio.db')
            owner = store.register('film@studio.test', 'a long test password')
            company = create_legacy_company(store, owner, 'Film', 'film_studio_v1')
            with store.connect() as connection:
                connection.execute('''INSERT INTO film_connections(company_id,client_id,access_token,project_id,expires_at)
                    VALUES (?,?,?,?,?)''', (company, 'client', 'token', 'project-1', 9999999999))
            store.ensure_workflow(owner, company)
            job = store.add_workflow_job(owner, company, 'Ảnh', 'Tạo ảnh thử')
            path = store.save_artifact(company, job, png, 'png')
            asset_id = store.record_asset_version({'company_id': company, 'id': job, 'step_kind': 'character', 'model_name': 'mock'}, path, 'Chân dung')
            calls = []
            def fake_tool(_store, _owner, _company, name, args):
                calls.append((name, args))
                if name == 'film_begin_png_upload':
                    return {'uploadId': 'upload', 'chunkBytes': 16}
                return {'itemId': 'import-item'}
            with patch.object(uploads, 'tool_data', side_effect=fake_tool):
                result = film_mcp.upload_local_png(store, owner, company, asset_id, 'C01')
            self.assertEqual(result['itemId'], 'import-item')
            joined = b''.join(base64.b64decode(args['base64']) for name, args in calls if name == 'film_append_png_chunk')
            self.assertEqual(joined, png)
            for bad_size in (0, -1, 192 * 1024 + 1, True):
                with patch.object(uploads, 'tool_data', return_value={'uploadId':'upload','chunkBytes':bad_size}) as api:
                    with self.assertRaisesRegex(film_mcp.FilmMCPError, 'chunk PNG'):
                        film_mcp.upload_local_png(store, owner, company, asset_id, 'C01')
                    api.assert_called_once()
            (store.path.parent / 'artifacts' / company / path.rsplit('/', 1)[-1]).write_bytes(png + b'changed')
            with self.assertRaisesRegex(film_mcp.FilmMCPError, 'đã thay đổi'):
                film_mcp.upload_local_png(store, owner, company, asset_id, 'C01')
            (store.path.parent / 'artifacts' / company / path.rsplit('/', 1)[-1]).write_bytes(b'not-a-png-image')
            with patch.object(uploads, 'tool_data') as api:
                with self.assertRaisesRegex(film_mcp.FilmMCPError, 'định dạng PNG'):
                    film_mcp.upload_local_png(store, owner, company, asset_id, 'C01')
                api.assert_not_called()

    def test_saved_shot_srt_is_scoped_to_company_and_project(self):
        with TemporaryDirectory() as folder:
            store = Store(Path(folder) / "studio.db")
            owner = store.register("film@studio.test", "a long test password")
            other = store.register("other@studio.test", "a long test password")
            company = create_legacy_company(store, owner, "Film", "film_studio_v1")
            with store.connect() as connection:
                connection.execute("""INSERT INTO film_connections(company_id,client_id,access_token,project_id,expires_at)
                    VALUES (?,?,?,?,?)""", (company, 'client', 'token', 'project-1', 9999999999))
            store.save_film_srt(owner, company, 'project-1', 'take-1', 'job-1', '1\n00:00:00,000 --> 00:00:01,000\nXin chào\n')
            self.assertEqual(store.film_srt_export(owner, company, 'job-1')['take_id'], 'take-1')
            self.assertEqual(len(store.film_srt_exports(owner, company, 'project-1')), 1)
            with self.assertRaises(Exception):
                store.save_film_srt(owner, company, 'other-project', 'take-1', 'job-2', 'text')
            with self.assertRaises(Exception):
                store.film_srt_export(other, company, 'job-1')

    def test_invalid_redirect_reports_gateway_requirement(self):
        with TemporaryDirectory() as folder:
            store = Store(Path(folder) / "studio.db")
            owner = store.register("film@studio.test", "a long test password")
            company = create_legacy_company(store, owner, "Film", "film_studio_v1")
            auth = {"registration_endpoint": "https://ai-film.tiemnet.fun/oauth/register"}
            with patch.object(oauth, "discover", return_value=auth), \
                 patch.object(oauth, "http_json", side_effect=film_mcp.FilmMCPError(
                     'Film Studio HTTP 400: {"error":"invalid_redirect_uri"}')):
                with self.assertRaisesRegex(film_mcp.FilmMCPError, "127.0.0.1:18080/oauth/film/callback"):
                    film_mcp.start_oauth(store, owner, company, "http://127.0.0.1:18080")

    def test_oauth_projects_and_script_draft(self):
        with TemporaryDirectory() as folder:
            store = Store(Path(folder) / "studio.db")
            owner = store.register("film@studio.test", "a long test password")
            company = create_legacy_company(store, owner, "Film", "film_studio_v1")
            auth = {
                "authorization_endpoint": "https://ai-film.tiemnet.fun/oauth/authorize",
                "token_endpoint": "https://ai-film.tiemnet.fun/oauth/token",
                "registration_endpoint": "https://ai-film.tiemnet.fun/oauth/register",
                "scopes_supported": ["film:read", "film:draft", "film:review"],
            }
            with patch.object(oauth, "discover", return_value=auth), \
                 patch.object(oauth, "http_json", side_effect=[
                     ({"client_id": "client-test"}, {}),
                     ({"access_token": "access-test", "refresh_token": "refresh-test", "expires_in": 3600}, {}),
                 ]):
                url = film_mcp.start_oauth(store, owner, company, "http://127.0.0.1:8000")
                query = parse_qs(urlsplit(url).query)
                self.assertEqual(query["code_challenge_method"], ["S256"])
                self.assertEqual(query["scope"], ["film:read film:draft film:review"])
                self.assertEqual(film_mcp.complete_oauth(store, owner, query["state"][0], "code-test"), company)
            self.assertEqual(store.film_connection(owner, company)["access_token"], "access-test")
            calls = []

            def fake_mcp(token, method, params=None, session=""):
                calls.append((method, params))
                if method == "initialize":
                    return {}, "session-test"
                if method == "tools/call" and params["name"] == "film_find_projects":
                    return {"content": [{"type": "text", "text": '[{"id":"project-test","name":"Tập thử"}]'}]}, session
                if method == "tools/call" and params["name"] == "film_get_project_state":
                    return {"content": [{"type": "text", "text": '{"status":"draft"}'}]}, session
                if method == "tools/call" and params["name"] == "film_list_assets":
                    return {"content": [{"type": "text", "text": '{"assets":[],"total":0}'}]}, session
                return {"content": [{"type": "text", "text": "draft created"}]}, session

            with patch.object(client, "mcp_request", side_effect=fake_mcp):
                projects = film_mcp.list_projects(store, owner, company)
                self.assertEqual(projects, [{"id": "project-test", "name": "Tập thử"}])
                store.set_film_project(owner, company, "project-test")
                snapshot = film_mcp.project_snapshot(store, owner, company)
                self.assertEqual(snapshot["state"]["status"], "draft")
                self.assertEqual(snapshot["assets"]["total"], 0)
                store.ensure_workflow(owner, company)
                job = store.add_workflow_job(owner, company, "Kịch bản", "Viết cảnh mở đầu")
                with store.connect() as connection:
                    step = connection.execute("SELECT step_id FROM workflow_jobs WHERE id = ?", (job,)).fetchone()[0]
                    connection.execute("INSERT INTO workflow_runs (id,job_id,step_id,result_text) VALUES (?,?,?,?)",
                                       ("run-test", job, step, "Kịch bản nháp"))
                run = store.workflow_run(owner, company, job, "run-test")
                film_mcp.submit_run(store, owner, company, run)
                submitted = [params for method, params in calls if method == "tools/call"][-1]
                self.assertEqual(submitted["name"], "film_submit_byteplus_script")
                self.assertEqual(submitted["arguments"], {
                    "projectId": "project-test", "idempotencyKey": "run-test", "text": "Kịch bản nháp",
                })
                steps, _ = store.workflow(owner, company)
                with store.connect() as connection:
                    for run_id, step_row, prompt in zip(
                        ("character-run", "background-run", "prop-run"), steps[1:],
                        ("Prompt nhân vật", "Prompt bối cảnh", "Prompt đạo cụ"),
                    ):
                        connection.execute(
                            "INSERT INTO workflow_runs (id,job_id,step_id,result_text) VALUES (?,?,?,?)",
                            (run_id, job, step_row["id"], "Ảnh đã tạo: /path.png\nPrompt: " + prompt),
                        )
                image_run = store.workflow_run(owner, company, job, "prop-run")
                film_mcp.submit_run(store, owner, company, image_run)
            catalog = [params for method, params in calls if method == "tools/call"][-1]
            self.assertEqual(catalog["name"], "film_submit_image_prompt_catalog")
            self.assertIn("C-01 — NHÂN VẬT\nPrompt nhân vật", catalog["arguments"]["text"])
            self.assertIn("P-01 — ĐẠO CỤ\nPrompt đạo cụ", catalog["arguments"]["text"])
            self.assertIn("B-01 — BỐI CẢNH\nPrompt bối cảnh", catalog["arguments"]["text"])


    def test_live_schema_discovery_paginates_without_inventing_tools(self):
        pages = [({},'session'), ({},'session'),
            ({'tools':[{'name':'film_compose_seedance_portrait_prompt','inputSchema':{'type':'object'}}],'nextCursor':'page2'},'session'),
            ({'tools':[{'name':'film_upload_generated_image','inputSchema':{'type':'object'}}]},'session')]
        with patch.object(client,'access_token',return_value='fixture'),patch.object(client,'mcp_request',side_effect=pages) as api:
            store = Mock(spec=['record_film_health'])
            tools=film_mcp.list_tools(store,'owner','company')
            store.record_film_health.assert_called_once_with('owner', 'company', None)
        self.assertEqual(len(tools),2)
        self.assertEqual(api.call_args.args[2],{'cursor':'page2'})
        self.assertNotIn('seedream_generate_image',[tool['name'] for tool in tools])

    def test_reconnect_registers_current_callback_and_review_scope(self):
        with TemporaryDirectory() as folder:
            store = Store(Path(folder) / 'studio.db')
            owner = store.register('reconnect@studio.test', 'a long test password')
            company = create_legacy_company(store, owner, 'Film', 'film_studio_v1')
            store.save_film_tokens(owner, company, 'old-local-client',
                                   {'access_token': 'old-access', 'refresh_token': 'old-refresh'})
            store.set_film_project(owner, company, 'keep-project')
            auth = dict(registration_endpoint='https://ai-film.tiemnet.fun/oauth/register',
                        authorization_endpoint='https://ai-film.tiemnet.fun/oauth/authorize',
                        scopes_supported=['film:read', 'film:draft', 'film:review'])
            with patch.object(oauth, 'discover', return_value=auth), \
                 patch.object(oauth, 'http_json', return_value=({'client_id': 'production-client'}, {})) as api:
                url = film_mcp.start_oauth(store, owner, company, 'https://congty.tiemnet.fun/')
            query = parse_qs(urlsplit(url).query)
            self.assertEqual(query['client_id'], ['production-client'])
            self.assertEqual(query['scope'], ['film:read film:draft film:review'])
            self.assertEqual(api.call_args.args[1]['redirect_uris'], ['https://congty.tiemnet.fun/oauth/film/callback'])
            self.assertEqual(api.call_args.args[1]['scope'], query['scope'][0])
            self.assertEqual(store.film_connection(owner, company)['access_token'], 'old-access')
            store.save_film_tokens(owner, company, 'production-client', {'access_token': 'new-access'})
            saved = store.film_connection(owner, company)
            self.assertEqual(saved['refresh_token'], '')  # Never reuse another client's refresh token.
            self.assertEqual(saved['project_id'], 'keep-project')
            store.save_film_tokens(owner, company, 'production-client',
                                   {'access_token': 'new-access', 'refresh_token': 'new-refresh'})
            store.save_film_tokens(owner, company, 'production-client', {'access_token': 'renewed-access'})
            self.assertEqual(store.film_connection(owner, company)['refresh_token'], 'new-refresh')

    def test_endpoint_normalizes_origin_and_rejects_ambiguous_urls(self):
        with patch.dict('os.environ', FILM_MCP_URL=' https://ai-film.tiemnet.fun/ '):
            self.assertEqual(film_mcp.mcp_url(), 'https://ai-film.tiemnet.fun/mcp')
        for url in ('http://ai-film.tiemnet.fun/mcp', 'https://ai-film.tiemnet.fun/mcp?token=example',
                    'https://ai-film.tiemnet.fun/mcp#section', 'https://user:password@ai-film.tiemnet.fun/mcp'):
            with self.subTest(url=url), patch.dict('os.environ', FILM_MCP_URL=url):
                with self.assertRaises(film_mcp.FilmMCPError):
                    film_mcp.mcp_url()

    def test_project_data_envelopes_and_tool_errors(self):
        projects = [{'id': 'p1', 'name': 'Phim thử'}]
        for result in ({'structuredContent': {'projects': projects}},
                       {'content': [{'type': 'text', 'text': '[{"id":"p1","name":"Phim thử"}]'}]}):
            with patch.object(film_projects, 'call_tool', return_value=result):
                self.assertEqual(film_mcp.list_projects(None, 'owner', 'company'), projects)
        for result in ({'isError': True, 'structuredContent': {'projects': projects}},
                       {'content': [{'type': 'text', 'text': 'not JSON'}]}, {'structuredContent': {'unexpected': []}}):
            with patch.object(film_projects, 'call_tool', return_value=result):
                with self.assertRaises(film_mcp.FilmMCPError):
                    film_mcp.list_projects(None, 'owner', 'company')


if __name__ == "__main__":
    unittest.main()
