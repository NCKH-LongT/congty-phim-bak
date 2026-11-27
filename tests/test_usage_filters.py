import unittest
from ai_neo.store import NotFound
from ai_neo.usage_periods import usage_window
from support.studio import StudioPipelineCase
from support.usage import record_at


class UsagePeriodTests(unittest.TestCase):
    def test_calendar_boundaries_are_converted_from_vietnam_time(self):
        for period, anchor, start, end in (
            ('day', '2026-11-17', '2026-11-16 17:00:00', '2026-11-17 17:00:00'),
            ('week', '2026-11-22', '2026-11-15 17:00:00', '2026-11-22 17:00:00'),
            ('week', '2026-01-01', '2025-12-28 17:00:00', '2026-01-04 17:00:00'),
            ('month', '2024-02-29', '2024-01-31 17:00:00', '2024-02-29 17:00:00'),
            ('month', '2026-12-31', '2026-11-30 17:00:00', '2026-12-31 17:00:00'),
        ):
            with self.subTest(period=period, anchor=anchor):
                window = usage_window(period, anchor)
                self.assertEqual((window['start'], window['end']), (start, end))
        self.assertIsNone(usage_window('all', '2026-11-17')['start'])

    def test_invalid_calendar_inputs_are_rejected(self):
        for period, anchor in (('year', '2026-11-17'), ('day', '2026-02-29'), ('week', '20261117'),
                               ('month', '2026-13-01'), ('day', '0001-01-01'), ('week', '9999-12-31'),
                               ('day', '<script>'), ('all', 'not-a-date')):
            with self.subTest(period=period, anchor=anchor), self.assertRaises(ValueError):
                usage_window(period, anchor)


class UsageFilterTests(StudioPipelineCase):
    def test_day_filters_all_billing_groups_and_legacy_personnel_tables(self):
        with self.store.connect() as db:
            agent = db.execute('SELECT a.id,r.department_id FROM agents a JOIN roles r ON r.id=a.role_id '
                               'WHERE a.company_id=? LIMIT 1', (self.company,)).fetchone()
        context = dict(agent_id=agent['id'], department_id=agent['department_id'])
        record_at(self.store, self.company, '2026-11-16 16:59:59', 10000, 1000, **context)
        record_at(self.store, self.company, '2026-11-16 17:00:00', **context)
        record_at(self.store, self.company, '2026-11-17 16:59:59', 900, 100, 'local', **context)
        record_at(self.store, self.company, '2026-11-17 12:00:00', 7, 3, 'free', **context)
        record_at(self.store, self.company, '2026-11-17 13:00:00', None, kind='unknown', **context)
        record_at(self.store, self.company, '2026-11-17 17:00:00', 10000, 1000, **context)
        result = self.store.model_usage_summary(self.owner, self.company, 'day', '2026-11-17')
        self.assertEqual((result['total']['calls'], result['total']['input_tokens'], result['total']['output_tokens']), (4, 1007, 123))
        self.assertAlmostEqual(result['billing']['paid']['total']['cost'], .00014)
        self.assertEqual(result['billing']['local']['total']['tokens'], 1000)
        self.assertEqual(result['billing']['unknown']['total']['unknown_calls'], 1)
        for key in ('models', 'agents', 'departments'):
            self.assertEqual(sum(row['tokens'] for row in result[key]), 1130)
        agents, departments, _ = self.store.insights(self.owner, self.company, 'day', '2026-11-17')
        for rows in (agents, departments):
            self.assertEqual(sum(row['tokens'] for row in rows), 1130)
        empty = self.store.model_usage_summary(self.owner, self.company, 'day', '2020-01-01')
        self.assertEqual(empty['total']['calls'], 0)
        self.assertEqual(empty['billing']['paid']['total']['cost'], 0)

    def test_week_and_month_include_last_second_but_exclude_next_period(self):
        for stamp in ('2026-10-31 16:59:59', '2026-10-31 17:00:00',
                      '2026-11-15 16:59:59', '2026-11-15 17:00:00',
                      '2026-11-22 16:59:59', '2026-11-22 17:00:00',
                      '2026-11-30 16:59:59', '2026-11-30 17:00:00'):
            record_at(self.store, self.company, stamp)
        for period, count in (('week', 2), ('month', 6), ('all', 8)):
            with self.subTest(period=period):
                result = self.store.model_usage_summary(self.owner, self.company, period, '2026-11-17')
                self.assertEqual(result['total']['calls'], count)
                self.assertEqual(result['total']['tokens'], count * 120)

    def test_admin_user_filters_include_all_owned_companies_without_duplicate_usage(self):
        with self.store.connect() as db:
            admin = db.execute("SELECT id FROM users WHERE role='admin'").fetchone()[0]
        other = self.store.register('another-owner@usage.test', 'a long test password')
        company2 = self.store.create_company(self.owner, 'Second studio', 'empty')
        other_company = self.store.create_company(other, 'Other studio', 'empty')
        record_at(self.store, self.company, '2026-11-17 00:00:00')
        record_at(self.store, company2, '2026-11-17 00:00:00', 900, 100, 'local')
        record_at(self.store, other_company, '2026-11-17 00:00:00', 700, 300)
        record_at(self.store, company2, '2026-11-18 00:00:00', 10000, 1000)
        all_users = self.store.user_usage_summary(admin, period='day', on_date='2026-11-17')
        self.assertEqual(all_users['total']['tokens'], 2120)
        self.assertEqual(sum(row['tokens'] for row in all_users['users']), 2120)
        selected = self.store.user_usage_summary(admin, self.owner, 'day', '2026-11-17')
        own = self.store.user_usage_summary(self.owner, period='day', on_date='2026-11-17')
        self.assertEqual(own['total'], selected['total'])
        self.assertEqual(own['total']['tokens'], 1120)
        self.assertEqual(len(own['companies']), 2)
        self.assertFalse(own['accounts'])
        self.assertNotIn('users', own)
        for role, target in ((self.owner, other), (admin, 'missing'), (self.owner, "' OR 1=1 --")):
            with self.assertRaises(NotFound):
                self.store.user_usage_summary(role, target)
        with self.assertRaises(NotFound):
            self.store.model_usage_summary(other, self.company, 'month', '2026-11-17')
        with self.store.connect() as db:
            db.execute('UPDATE users SET is_active=0 WHERE id=?', (other,))
        self.assertEqual(self.store.user_usage_summary(admin, other, 'day', '2026-11-17')['total']['tokens'], 1000)
        with self.assertRaises(NotFound):
            self.store.user_usage_summary(other)
