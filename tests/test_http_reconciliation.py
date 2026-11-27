from unittest.mock import patch
from ai_neo.store import NotFound
from ai_neo.workers.jobs import workflow_once
from support.http import CompanyCase


class ReconciliationHTTPTests(CompanyCase):
    def fixture(self):
        _, _, root = self.owner.create_company('Film test', 'liem_movie_v1')
        store = self.server.store
        with store.connect() as db:
            owner = db.execute("SELECT id FROM users WHERE email='owner@example.com'").fetchone()[0]
        company = root.rsplit('/', 1)[-1]
        store.create_studio_plan(owner, company, 'Samurai', 'Phim một phút')
        model = store.add_model(owner, company, 'Local', 'http://ollama:11434/v1', 'tiny', 'text', '')
        for department, _ in store.company(owner, company)[1]:
            store.set_department_model(owner, company, department['id'], model)
        job = store.claim_workflow_job()
        store.studio_request_result(job, error='Worker khởi động lại <script>unsafe</script>')
        store.fail_workflow_job(job['id'], 'Lượt gọi chưa rõ kết quả')
        return store, owner, company, root, job

    def test_uncertainty_details_owner_validation_and_explicit_retry(self):
        store, owner, company, root, job = self.fixture()
        path = root + '/workflow/jobs/' + job['id']
        status, html, _ = self.owner.request(path)
        self.assertEqual(status, 200)
        self.assertIn('Cần đối soát lượt gọi', html)
        self.assertIn('Worker khởi động lại &lt;script&gt;unsafe&lt;/script&gt;', html)
        self.assertNotIn('<script>unsafe</script>', html)
        self.assertIn('id="request-' + job['request_id'] + '"', html)
        self.assertNotIn('>Chạy lại</button>', html)
        self.assertIn('tiny', html)
        self.assertIn('giờ Việt Nam', html)
        _, dashboard, _ = self.owner.request(root + '/studio')
        self.assertIn('Nhận từ: Linh · Phụ trách: Khôi', dashboard)
        self.assertIn(path + '#request-' + job['request_id'], dashboard)
        endpoint = root + '/studio/reconcile'
        fields = dict(request_id=job['request_id'], provider_job_id='verified-receipt', cost='0.01922625')
        outsider = self.visitor('outsider@reconcile.test')
        self.assertEqual(outsider.request(path)[0], 404)
        self.assertEqual(outsider.post(endpoint, **fields)[0], 404)
        self.assertEqual(self.owner.request(endpoint, fields)[0], 403)
        for invalid in ('', '-1', 'nan', 'inf'):
            self.assertEqual(self.owner.post(endpoint, **(fields | dict(cost=invalid)))[0], 400)
        self.assertEqual(self.owner.post(endpoint, **(fields | dict(provider_job_id='')))[0], 400)
        with patch('ai_neo.workers.transport.request_json') as api:
            status, html, url = self.owner.post(endpoint, **fields)
            self.assertEqual(status, 200)
            self.assertTrue(url.endswith(path))
            self.assertIn('Đã đối soát lượt gọi cũ', html)
            self.assertIn('>Chạy lại</button>', html)
            self.assertFalse(workflow_once(store))
            api.assert_not_called()
        requests = store.studio_job_requests(owner, company, job['id'])
        self.assertEqual(len(requests), 1)
        self.assertEqual(requests[0]['status'], 'reconciled')
        self.assertAlmostEqual(requests[0]['actual_usd'], .01922625)
        self.assertEqual(self.owner.post(endpoint, **fields)[0], 400)
        self.assertEqual(self.owner.post(path + '/retry')[0], 200)
        self.assertEqual(store.claim_workflow_job()['id'], job['id'])

    def test_uncertain_request_older_than_dashboard_limit_is_still_accessible(self):
        store, owner, company, root, job = self.fixture()
        with store.connect() as db:
            for attempt in range(2, 53):
                db.execute('''INSERT INTO studio_requests(id,job_id,revision,attempt,provider,model_name,request_key,status,reserved_usd)
                    VALUES (?,?,1,?,'ollama','tiny',?,'succeeded',0)''',
                    (f'request-{attempt}', job['id'], attempt, f'key-{attempt}'))
        self.assertNotIn(job['request_id'], {r['id'] for r in store.studio_dashboard(owner, company)['requests']})
        _, html, _ = self.owner.request(root + '/workflow/jobs/' + job['id'])
        self.assertIn('id="request-' + job['request_id'] + '"', html)
        self.assertNotIn('>Chạy lại</button>', html)
        with self.assertRaises(NotFound):
            store.studio_job_requests(owner, company, 'unknown-job')
