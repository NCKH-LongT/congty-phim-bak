from unittest.mock import patch
from support.http import CompanyCase


class FilmRetryHTTPTests(CompanyCase):
    def test_waiting_tool_retry_is_owned_csrf_protected_and_reuses_operation(self):
        _, _, root = self.owner.create_company('Media retry', 'liem_movie_v1')
        company = root.rsplit('/', 1)[-1]
        store = self.server.store
        with store.connect() as c:
            owner = c.execute('SELECT owner_id FROM companies WHERE id=?', (company,)).fetchone()[0]
        pid = store.create_studio_plan(owner, company, 'Retry', 'Một phim ngắn', film_sync=False)
        with store.connect() as c:
            c.execute("UPDATE studio_plans SET film_sync_enabled=1,film_project_id='remote-project' WHERE id=?", (pid,))
            plan = c.execute('SELECT * FROM studio_plans WHERE id=?', (pid,)).fetchone()
            job = c.execute("SELECT * FROM workflow_jobs WHERE plan_id=? AND node_key='environment'", (pid,)).fetchone()
            store._film_enqueue(c, plan, 'media', {'node': 'environment', 'route': 'department_image'}, job=job)
            c.execute("UPDATE studio_film_operations SET status='waiting_review',error_text='Cần sửa model' WHERE job_id=?", (job['id'],))
            c.execute("UPDATE workflow_jobs SET status='waiting_tool',error_text='Cần sửa model' WHERE id=?", (job['id'],))
        detail = root + '/workflow/jobs/' + job['id']
        status, html, _ = self.owner.request(detail)
        self.assertEqual(status, 200)
        self.assertIn('Làm lại / tiếp tục công cụ', html)
        self.assertIn('Gemini Image', html)
        self.assertEqual(self.owner.request(detail + '/retry', {'csrf_token': 'invalid'})[0], 403)
        stranger = self.visitor('other-retry@test.test')
        self.assertEqual(stranger.post(detail + '/retry')[0], 404)
        with patch('ai_neo.film_mcp.call_tool') as remote, patch('ai_neo.workers.transport.request_json') as provider:
            self.assertEqual(self.owner.post(detail + '/retry')[0], 200)
            self.assertEqual(self.owner.post(detail + '/retry')[0], 200)
            remote.assert_not_called()
            provider.assert_not_called()
        with store.connect() as c:
            ops = c.execute("SELECT * FROM studio_film_operations WHERE job_id=? AND kind='media'", (job['id'],)).fetchall()
            self.assertEqual(len(ops), 1)
            self.assertEqual((ops[0]['status'], ops[0]['next_at'], ops[0]['attempts']), ('queued', 0, 0))
            c.execute("UPDATE studio_film_operations SET status='uncertain',request_sent=1 WHERE id=?", (ops[0]['id'],))
        status, html, _ = self.owner.post(detail + '/retry')
        self.assertEqual(status, 400)
        self.assertIn('đối soát', html)
