import json
import re

from support.http import Browser, CompanyCase


class MailboxNavigationTests(CompanyCase):
    def test_company_badges_and_counts_are_scoped_to_owner(self):
        store = self.server.store
        with store.connect() as db:
            owner_id = db.execute("SELECT id FROM users WHERE email='owner@example.com'").fetchone()[0]
        first = store.create_company(owner_id, 'Công ty Một', 'empty')
        second = store.create_company(owner_id, 'Công ty Hai', 'empty')
        other = self.visitor('other-mail@example.com')
        with store.connect() as db:
            other_id = db.execute("SELECT id FROM users WHERE email='other-mail@example.com'").fetchone()[0]
        private = store.create_company(other_id, 'Công ty Riêng', 'empty')
        with store.connect() as db:
            root = store._mail(db, first, None, 'work', 'Thư đầu', 'Nội dung')
            store._mail(db, first, None, 'draft', 'Thư mới', 'Nội dung')
            store._mail(db, second, None, 'work', 'Thư công ty hai', 'Nội dung')
            store._mail(db, private, None, 'work', 'Thư riêng', 'Nội dung')
        store.mark_office_mail_read(owner_id, first, root)
        with store.connect() as db:
            store._mail(db, first, None, 'owner_reply', 'Tôi trả lời', 'Nội dung', parent_id=root)
            store._mail(db, first, None, 'draft', 'Nhân viên phản hồi', 'Nội dung', parent_id=root)
        counts = json.loads(self.owner.request('/account/mailbox-counts.json')[1])['counts']
        self.assertEqual(counts, {first: 2, second: 1})
        status, html, _ = self.owner.request(f'/companies/{first}')
        self.assertEqual(status, 200)
        self.assertIn(f'href="/companies/{first}#mailbox"', html)
        self.assertIn('src="/static/mailbox-nav.js"', html)
        self.assertRegex(html, rf'data-mailbox-count="{re.escape(first)}"[^>]*>2</span>')
        self.assertRegex(html, rf'data-mailbox-count="{re.escape(second)}"[^>]*>1</span>')
        self.assertNotIn(private, html)
        self.assertEqual(json.loads(other.request('/account/mailbox-counts.json')[1])['counts'], {private: 1})
        self.assertEqual(Browser(self.base).request('/account/mailbox-counts.json')[0], 401)

        store.mark_office_mail_read(owner_id, first, root)
        counts = json.loads(self.owner.request('/account/mailbox-counts.json')[1])['counts']
        self.assertEqual(counts[first], 1)
