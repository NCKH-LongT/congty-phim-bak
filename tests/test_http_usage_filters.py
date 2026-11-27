from support.http import CompanyCase, Browser
from support.usage import record_at


class UsageFilterHTTPTests(CompanyCase):
    def fixture(self):
        admin_browser, admin, owner = self.quota_admin()
        _, _, root = self.owner.create_company('Token report', 'liem_movie_v1')
        company = root.rsplit('/', 1)[-1]
        other_browser = self.visitor('other-token@usage.test')
        _, _, other_root = other_browser.create_company('Private company', 'empty')
        other_company = other_root.rsplit('/', 1)[-1]
        with self.server.store.connect() as db:
            other = db.execute('SELECT owner_id FROM companies WHERE id=?', (other_company,)).fetchone()[0]
        record_at(self.server.store, company, '2026-11-16 17:00:00', 100, 20)
        record_at(self.server.store, company, '2026-11-18 00:00:00', 8000, 2000)
        record_at(self.server.store, other_company, '2026-11-17 00:00:00', 90000, 10000)
        return root, owner, other, admin_browser

    def test_company_and_account_pages_apply_and_preserve_period_selection(self):
        root, owner, other, admin = self.fixture()
        for path in (root + '/insights', '/account/usage'):
            status, html, _ = self.owner.request(path + '?period=day&date=2026-11-17')
            self.assertEqual(status, 200)
            self.assertIn('value="day" selected', html)
            self.assertIn('value="2026-11-17"', html)
            self.assertIn('Ngày 17/11/2026', html)
            self.assertIn('UTC+7', html)
            self.assertIn('120 token.', html)
            self.assertIn('$0.000140', html)
            self.assertNotIn('name="user_id"', html)
            self.assertNotIn('other-token@usage.test', html)
        status, html, _ = admin.request('/account/usage?period=day&date=2026-11-17&user_id=' + owner)
        self.assertEqual(status, 200)
        self.assertIn(f'value="{owner}" selected', html)
        self.assertIn('120 token.', html)
        self.assertIn('User × model', html)
        self.assertIn('name="user_id"', html)
        status, html, _ = admin.request('/account/usage?period=day&date=2026-11-17')
        self.assertEqual(status, 200)
        self.assertIn('100,120 token.', html)
        self.assertIn('Tất cả tài khoản', html)
        self.assertEqual(self.owner.request('/account/usage?user_id=' + other)[0], 404)
        self.assertEqual(admin.request('/account/usage?user_id=missing')[0], 404)
        self.assertIn('/login', Browser(self.base).request('/account/usage')[2])

    def test_invalid_dates_return_400_and_week_month_empty_periods_are_readable(self):
        root, owner, other, admin = self.fixture()
        for suffix in ('?period=year', '?period=day&date=2026-02-29', '?date=invalid', '?date=9999-12-31'):
            for path in (root + '/insights', '/account/usage'):
                self.assertEqual(self.owner.request(path + suffix)[0], 400)
        for period, label in (('week', '16/11/2026 – 22/11/2026'), ('month', '01/11/2026 – 30/11/2026')):
            status, html, _ = self.owner.request('/account/usage?period=' + period + '&date=2026-11-17')
            self.assertEqual(status, 200)
            self.assertIn(label, html)
            self.assertIn('10,120 token.', html)
        status, html, _ = self.owner.request('/account/usage?period=month&date=2020-01-01')
        self.assertEqual(status, 200)
        self.assertIn('0 lượt · 0 token.', html)
        self.assertIn('Chưa có lượt gọi thuộc nhóm này.', html)
