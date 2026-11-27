import json
from pathlib import Path
import re
from unittest.mock import patch
from support.http import CompanyCase
from support.http import Browser
from ai_neo.workers.chat import chat_once


class HttpAccountsTests(CompanyCase):
    def test_coin_ecosystem_requires_login_and_limits_companies_to_owner(self):
        _, _, root = self.owner.create_company('Công ty ví của tôi')
        visitor = self.visitor('coin-other@example.test')
        visitor.create_company('Công ty ví riêng')
        status, html, _ = self.owner.request('/account/coins')
        self.assertEqual(status, 200)
        self.assertIn('Công ty ví của tôi', html)
        self.assertNotIn('Công ty ví riêng', html)
        self.assertIn('0,6%', html)
        self.assertEqual(visitor.post(root + '/coin-interest', interest_percent='1.25')[0], 404)
        self.assertEqual(self.owner.post(root + '/coin-interest', interest_percent='1.25', csrf='bad')[0], 403)
        self.assertEqual(self.owner.post(root + '/coin-interest', interest_percent='10.01')[0], 400)
        status, html, _ = self.owner.post(root + '/coin-interest', interest_percent='1.25')
        self.assertEqual(status, 200)
        self.assertIn('value="1.25"', html)
        status, login, _ = Browser(self.base).request('/account/coins')
        self.assertEqual(status, 200)
        self.assertNotIn('Công ty ví của tôi', login)

    def test_admin_resource_forms_and_company_creation_inherit_owner_quota(self):
        admin, _, owner = self.quota_admin()
        status, html, _ = admin.request('/admin/users')
        self.assertEqual(status, 200)
        self.assertIn('Worker tối đa', html)
        self.assertIn('không giới hạn theo tài khoản', html)
        self.assertEqual(admin.post('/admin/users', email='limited@example.test', password='a long test password',
                                    role='user', worker_limit='3', job_limit='1')[0], 200)
        with self.server.store.connect() as db:
            limited = db.execute("SELECT * FROM users WHERE email='limited@example.test'").fetchone()
        self.assertEqual((limited['worker_limit'], limited['job_limit']), (3, 1))
        status, html, _ = admin.request('/')
        self.assertIn('name="owner_id"', html)
        self.assertEqual(admin.post('/companies', name='Công ty admin tạo hộ', template='liem_movie_v1',
                                   owner_id=owner, worker_limit='2', job_limit='1')[0], 200)
        status, html, _ = self.owner.request('/')
        self.assertIn('Công ty admin tạo hộ', html)
        self.assertIn('0 / 2', html)
        self.assertNotIn('name="owner_id"', html)
        self.assertNotIn('name="worker_limit"', html)
        self.assertEqual(self.owner.create_company('Công ty thứ hai')[0], 200)
        usage = self.server.store.user_resources(owner)
        self.assertEqual((usage['worker_limit'], usage['job_limit'], usage['company_count']), (2, 1, 2))
        company = self.server.store.companies(owner)[0]['id']
        self.assertIn('Sử dụng tài nguyên', self.owner.request(f'/companies/{company}/settings')[1])

    def test_resource_admin_api_rejects_escalation_csrf_and_invalid_numbers(self):
        admin, _, owner = self.quota_admin()
        route = f'/admin/users/{owner}/resources'
        values = dict(worker_limit='2', job_limit='1')
        self.assertEqual(self.owner.post(route, **values)[0], 404)
        self.assertEqual(admin.request(route, values)[0], 403)
        self.assertEqual(admin.post(route, worker_limit='1', job_limit='2')[0], 400)
        self.assertEqual(admin.post(route, worker_limit='-1', job_limit='0')[0], 400)
        self.assertEqual(admin.post(route, **values)[0], 200)
        self.assertEqual(self.server.store.user_resources(owner)['job_limit'], 1)
        self.assertEqual(self.owner.post('/companies', name='Không được tự nâng', template='empty', worker_limit='99', job_limit='99')[0], 403)
        self.assertEqual(self.owner.post('/companies', name='Không được đổi chủ', template='empty', owner_id=owner)[0], 403)
        self.assertEqual(self.server.store.companies(owner), [])
        self.assertEqual(self.server.store.user_resources(owner)['worker_limit'], 2)

    def test_chat_waits_for_resource_quota_then_delivers_same_message(self):
        admin, admin_id, owner = self.quota_admin()
        _, _, path = self.owner.create_company('Giới hạn chat')
        company = path.rsplit('/', 1)[-1]
        store = self.server.store
        store.update_user_resources(admin_id, owner, 1, 1)
        with store.connect() as db:
            agent = db.execute('SELECT id FROM agents WHERE company_id=? LIMIT 1', (company,)).fetchone()[0]
        route = f'{path}/agents/{agent}/chat'
        lease = store.acquire_background_worker(company, 'test')
        with patch('ai_neo.workers.transport.request_json') as api:
            response = self.owner.post(route, message='Bạn khỏe không?', request_id='resource-message')
            self.assertEqual(response[0], 202)
            self.assertEqual(json.loads(response[1])['status'], 'queued')
            self.assertFalse(chat_once(store))
            api.assert_not_called()
        store.release_background_worker(lease)
        reply = dict(message={'content':json.dumps(dict(reply='Mình khỏe, cảm ơn bạn!', intent='chat', tasks=[]))},
                     prompt_eval_count=10, eval_count=10)
        with patch('ai_neo.workers.transport.request_json', return_value=reply) as api:
            self.assertTrue(chat_once(store))
            self.assertEqual(self.owner.post(route, message='Bạn khỏe không?', request_id='resource-message')[0], 200)
            api.assert_called_once()
        self.assertEqual(store.user_resources(owner)['active_workers'], 0)

    def test_session_and_csrf(self):
        self.assertEqual(self.owner.request("/companies", {"name": "X", "template": "empty"})[0], 403)
        status, _, path = self.owner.post("/logout")
        self.assertEqual(status, 200)
        self.assertTrue(path.endswith("/login"))
        self.assertTrue(self.owner.request("/")[2].endswith("/login"))
        self.assertEqual(
            self.owner.post("/login", email="owner@example.com", password="wrong-password")[0], 400
        )
        self.assertEqual(
            self.owner.post("/login", email="owner@example.com", password="a long test password")[2],
            self.base + "/",
        )

    def test_only_admin_can_create_accounts(self):
        self.assertEqual(self.owner.request("/register")[0], 404)
        self.assertEqual(self.owner.post("/register", email="x@example.com", password="long secure password")[0], 404)
        self.assertEqual(self.owner.request("/admin/users")[0], 404)
        credentials = (Path(self.folder.name) / "admin-credentials.txt").read_text()
        password = re.search(r"Password: (.+)", credentials)[1]
        admin = Browser(self.base)
        admin.request("/login")
        self.assertEqual(admin.post("/login", email="admin@ai-neo.local", password=password)[0], 200)
        self.assertIn("Quản lý tài khoản", admin.request("/admin/users")[1])
        self.assertEqual(admin.post("/admin/users", email="new@example.com",
                                    password="long secure password", role="user")[0], 200)
        self.assertEqual(Browser(self.base).request("/register")[0], 404)
