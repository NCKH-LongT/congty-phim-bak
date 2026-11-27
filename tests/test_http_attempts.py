from support.http import CompanyCase


class AttemptHTTPTests(CompanyCase):
    def fixture(self):
        admin_browser, admin, owner = self.quota_admin()
        _, _, root = self.owner.create_company('Attempt test', 'liem_movie_v1')
        company = root.rsplit('/', 1)[-1]
        store = self.server.store
        plan = store.create_studio_plan(owner, company, 'Test film', 'Brief', max_attempts=1)
        model = store.add_model(owner, company, 'Local', 'http://ollama:11434/v1', 'tiny', 'text', '')
        for dept, _ in store.company(owner, company)[1]:
            store.set_department_model(owner, company, dept['id'], model)
        job = store.claim_workflow_job()
        store.studio_request_result(job, dict(prompt_tokens=1, completion_tokens=1))
        store.fail_workflow_job(job['id'], 'Invalid JSON')
        store.retry_workflow_job(owner, company, job['id'])
        self.assertIsNone(store.claim_workflow_job())
        return admin_browser, admin, owner, root, plan, job['id']

    def test_user_increase_request_admin_approval_and_explicit_retry(self):
        admin, admin_id, owner, root, plan, job_id = self.fixture()
        path = root + '/workflow/jobs/' + job_id
        store = self.server.store
        status, html, _ = self.owner.request(path)
        self.assertEqual(status, 200)
        self.assertIn('Lượt thử: 1 / 1', html)
        self.assertIn('Tăng số lượt thử', html)
        self.assertIn('Gửi yêu cầu thêm lượt', html)
        self.assertNotIn('>Chạy lại</button>', html)
        self.assertEqual(self.owner.post(path + '/studio/attempts-increase', limit='11')[0], 400)
        status, html, _ = self.owner.post(path + '/studio/attempts-increase', limit='2')
        self.assertEqual(status, 200)
        self.assertIn('Lượt thử: 1 / 2', html)
        self.assertIn('>Chạy lại</button>', html)
        status, html, _ = self.owner.post(path + '/studio/attempts-request', limit='15', reason='<script>unsafe</script>')
        self.assertEqual(status, 200)
        self.assertIn('Đang chờ admin duyệt', html)
        self.assertNotIn('Gửi yêu cầu thêm lượt', html)
        self.assertEqual(self.owner.post(path + '/studio/attempts-request', limit='16')[0], 400)
        req = store.admin_studio_attempt_requests(admin_id)[0]
        review = '/admin/studio-attempt-requests/' + req['id'] + '/decide'
        self.assertEqual(self.owner.post(review, decision='approved', limit='15')[0], 404)
        status, html, _ = admin.request('/admin/users')
        self.assertEqual(status, 200)
        self.assertIn('&lt;script&gt;unsafe&lt;/script&gt;', html)
        self.assertIn('Duyệt tăng lượt', html)
        self.assertEqual(admin.request(review, {'csrf': 'wrong', 'decision': 'approved', 'limit': '15'})[0], 403)
        self.assertEqual(admin.post(review, decision='approved', limit='15', note='Đã cấp thêm')[0], 200)
        status, html, _ = self.owner.request(path)
        self.assertIn('Lượt thử: 1 / 15', html)
        self.assertIn('Admin đã duyệt', html)
        self.assertIn('Đã cấp thêm', html)
        self.assertEqual(store.workflow_job(owner, root.rsplit('/', 1)[-1], job_id)[0]['status'], 'blocked_budget')
        self.assertEqual(self.owner.post(path + '/retry')[0], 200)
        self.assertEqual(store.claim_workflow_job()['id'], job_id)

    def test_admin_unlimited_page_and_cross_tenant_protection(self):
        admin, admin_id, owner, root, plan, job_id = self.fixture()
        path = root + '/workflow/jobs/' + job_id
        outsider = self.visitor('outsider@attempts.test')
        self.assertEqual(outsider.request(path)[0], 404)
        self.assertEqual(outsider.post(path + '/studio/attempts-increase', limit='2')[0], 404)
        self.assertEqual(outsider.post(path + '/studio/attempts-request', limit='15')[0], 404)
        self.assertEqual(self.owner.request(path + '/studio/attempts-increase', {'csrf': 'wrong', 'limit': '2'})[0], 403)
        self.server.store.update_user_by_admin(admin_id, owner, 'admin', True)
        status, html, _ = self.owner.request(path)
        self.assertEqual(status, 200)
        self.assertIn('Admin · không giới hạn lượt thử', html)
        self.assertNotIn('Đã hết số lần thử', html)
        self.assertNotIn('Gửi yêu cầu thêm lượt', html)
        self.assertIn('>Chạy lại</button>', html)
        status, html, _ = self.owner.request(root + '/studio')
        self.assertIn('Lượt dự kiến để tính kinh phí', html)
        self.assertNotIn('Đã hết số lần thử', html)
        self.assertEqual(self.owner.post(path + '/retry')[0], 200)
        self.assertEqual(self.server.store.claim_workflow_job()['id'], job_id)
