"""Real streaming HTTP, worker-side changes, privacy and safe rendered forms."""

import json
from urllib.request import Request
from unittest.mock import patch
from support.http import Browser, CompanyCase


class LiveUpdateTests(CompanyCase):
    def setUp(self):
        super().setUp()
        _, _, self.root = self.owner.create_company('Cập nhật trực tiếp', 'liem_movie_v1')
        self.company = self.root.rsplit('/', 1)[-1]
        self.store = self.server.store
        self.user = self.store.check_credentials('owner@example.com', 'a long test password')
        self.plan = self.store.create_studio_plan(self.user, self.company, 'Samurai', 'Một phút', 'live-project', film_sync=False)
        self.job = self.store.studio_dashboard(self.user, self.company)['jobs'][0]['id']

    @staticmethod
    def frame(response):
        event = ''
        while True:
            raw = response.readline()
            if not raw:
                raise AssertionError('Stream closed before event')
            line = raw.decode().strip()
            if line.startswith('event:'):
                event = line[6:].strip()
            if line.startswith('data:'):
                return event, json.loads(line[5:])

    def test_live_stream_delivers_job_changes_and_stops_on_logout(self):
        with patch('ai_neo.web.routes.live.CHECK_SECONDS', .02), patch('ai_neo.web.routes.live.STREAM_SECONDS', 3):
            with self.owner.opener.open(self.base + self.root + '/events', timeout=4) as response:
                self.assertIn('text/event-stream', response.headers['Content-Type'])
                self.assertEqual(response.headers['X-Accel-Buffering'], 'no')
                event, first = self.frame(response)
                self.assertEqual(event, 'change')
                with self.store.connect() as db:
                    db.execute("UPDATE workflow_jobs SET status='review',result_text='secret-result' WHERE id=?", (self.job,))
                event, changed = self.frame(response)
                self.assertEqual(event, 'change')
                self.assertGreater(changed['revision'], first['revision'])
                self.assertEqual(set(changed), {'revision'})
                self.owner.post('/logout')
                self.assertEqual(self.frame(response)[0], 'signed-out')

    def test_private_stream_and_stable_reads(self):
        self.assertEqual(Browser(self.base).request(self.root + '/events')[0], 401)
        other = self.visitor('live-other@example.test')
        self.assertEqual(other.request(self.root + '/events')[0], 404)
        self.assertEqual(other.request(self.root + '/workflow/jobs/' + self.job)[0], 404)
        before = self.store.company_live_revision(self.user, self.company)
        self.assertEqual(self.owner.request(self.root + '/studio')[0], 200)
        self.assertEqual(self.owner.request(self.root + '/workflow/jobs/' + self.job)[0], 200)
        self.assertEqual(self.store.company_live_revision(self.user, self.company), before)
        other_id = self.store.check_credentials('live-other@example.test', 'a long test password')
        other_company = self.store.create_company(other_id, 'Riêng tư', 'liem_movie_v1')
        self.store.save_film_tokens(other_id, other_company, 'private-client', {'access_token': 'must-not-leak'})
        self.assertEqual(self.store.company_live_revision(self.user, self.company), before)

    def test_auth_failure_shows_consent_action_not_attempt_increase_as_fix(self):
        with self.store.connect() as db:
            db.execute("UPDATE workflow_jobs SET status='error',error_text=? WHERE id=?", ('Film Studio HTTP 400: {"error":"invalid_grant"}', self.job))
        status, html, _ = self.owner.request(self.root + '/workflow/jobs/' + self.job)
        self.assertEqual(status, 200)
        self.assertIn('data-live-region', html)
        self.assertIn('/static/realtime.js', html)
        self.assertIn('Kết nối lại Film Studio', html)
        self.assertIn(f'action="{self.root}/film/connect"', html)
        self.assertNotIn(f'action="{self.root}/workflow/jobs/{self.job}/retry"', html)
        self.assertEqual(self.owner.post(self.root + '/film/connect', csrf='bad')[0], 403)

    def test_connection_changes_emit_revision_without_leaking_tokens(self):
        before = self.store.company_live_revision(self.user, self.company)
        self.store.save_film_tokens(self.user, self.company, 'test-client', {'access_token': 'secret-token'})
        self.assertGreater(self.store.company_live_revision(self.user, self.company), before)
        health = json.loads(self.owner.request(self.root + '/film/health.json')[1])
        self.assertNotIn('secret-token', json.dumps(health))

    def test_office_task_status_emits_revision_for_3d_roster(self):
        agent = self.store.company_team(self.user, self.company)[0][0]['id']
        task = self.store.add_task(self.user, self.company, agent, 'Viết bản nháp')
        before = self.store.company_live_revision(self.user, self.company)
        self.store.finish_office_task(task, 'Bản nháp đã có.')
        self.assertGreater(self.store.company_live_revision(self.user, self.company), before)
