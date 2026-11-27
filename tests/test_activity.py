"""Work history survives retries; connection health cannot leak across owners."""

import json
import time
from unittest.mock import patch
from ai_neo import film_mcp
from ai_neo.film_mcp import client
from ai_neo.store import NotFound, Store
from support.http import Browser, CompanyCase
from support.studio import StudioPipelineCase


class WorkLogTests(StudioPipelineCase):
    def test_cancel_current_workflow_event_blocks_claim_and_rejects_stale_event(self):
        job = self.jobs()['brief']
        logs = self.store.agent_work_logs(self.owner, self.company, source='workflow')
        event = next(row for row in logs['events'] if row['target_id'] == job['id'])
        self.assertTrue(event['can_cancel'])
        with self.store.connect() as db:
            db.execute("UPDATE workflow_jobs SET status='error',error_text='Thử lại' WHERE id=?", (job['id'],))
            db.execute("UPDATE workflow_jobs SET status='queued',error_text='' WHERE id=?", (job['id'],))
        with self.assertRaises(ValueError):
            self.store.cancel_queued_work(self.owner, self.company, event['id'])
        latest = next(row for row in self.store.agent_work_logs(self.owner, self.company, source='workflow')['events']
                      if row['target_id'] == job['id'])
        self.store.cancel_queued_work(self.owner, self.company, latest['id'])
        with self.store.connect() as db:
            self.assertEqual(db.execute('SELECT status FROM workflow_jobs WHERE id=?', (job['id'],)).fetchone()[0], 'cancelled')
        self.assertFalse(self.store.agent_work_logs(self.owner, self.company, source='workflow')['events'][0]['can_cancel'])
        with self.assertRaises(ValueError):
            self.store.cancel_queued_work(self.owner, self.company, latest['id'])

    def test_cancel_queued_task_film_and_skill_work(self):
        agent = self.jobs()['brief']['agent_id']
        task = self.store.add_task(self.owner, self.company, agent, 'Việc đang chờ')
        with self.store.connect() as db:
            department = db.execute('''SELECT r.department_id FROM agents a JOIN roles r ON r.id=a.role_id
                WHERE a.id=?''', (agent,)).fetchone()[0]
            db.execute("INSERT OR IGNORE INTO department_skills(department_id,company_id,content) VALUES (?,?,?)",
                       (department, self.company, 'Skill thử'))
            db.execute('''INSERT INTO skill_improvements(id,company_id,department_id,base_version,instruction,evidence)
                VALUES ('skill-cancel',?,?,1,'Thử yêu cầu','{}')''', (self.company, department))
            db.execute('''INSERT INTO studio_film_operations(id,company_id,plan_id,kind,revision,operation_key,payload)
                VALUES ('film-cancel',?,?,'create_project',1,'film-cancel','{}')''', (self.company, self.plan))
        for source, target in (('task', task), ('skill', 'skill-cancel'), ('film', 'film-cancel')):
            event = next(row for row in self.store.agent_work_logs(self.owner, self.company, source=source)['events']
                         if row['target_id'] == target)
            self.assertTrue(event['can_cancel'], source)
            self.store.cancel_queued_work(self.owner, self.company, event['id'])
        with self.store.connect() as db:
            self.assertEqual(db.execute('SELECT status FROM tasks WHERE id=?', (task,)).fetchone()[0], 'cancelled')
            self.assertEqual(db.execute('SELECT status FROM task_outputs WHERE task_id=?', (task,)).fetchone()[0], 'cancelled')
            self.assertEqual(db.execute("SELECT status FROM skill_improvements WHERE id='skill-cancel'").fetchone()[0], 'cancelled')
            self.assertEqual(db.execute("SELECT status FROM studio_film_operations WHERE id='film-cancel'").fetchone()[0], 'cancelled')
            self.assertTrue(db.execute("SELECT 1 FROM agent_journal WHERE agent_id=? AND kind='cancelled' AND detail='Việc đang chờ'",
                                       (agent,)).fetchone())
        self.assertIsNone(self.store.claim_office_task())
        self.assertIsNone(self.store.claim_skill_improvement())

    def test_film_operation_with_sent_request_cannot_be_cancelled(self):
        with self.store.connect() as db:
            db.execute('''INSERT INTO studio_film_operations(id,company_id,plan_id,kind,revision,operation_key,payload,request_sent)
                VALUES ('film-sent',?,?,'create_project',1,'film-sent','{}',1)''', (self.company, self.plan))
        event = self.store.agent_work_logs(self.owner, self.company, source='film')['events'][0]
        self.assertFalse(event['can_cancel'])
        with self.assertRaises(ValueError):
            self.store.cancel_queued_work(self.owner, self.company, event['id'])

    def test_cancel_media_queue_also_releases_waiting_workflow_job(self):
        job = self.jobs()['brief']
        with self.store.connect() as db:
            db.execute("UPDATE workflow_jobs SET status='waiting_tool' WHERE id=?", (job['id'],))
            db.execute('''INSERT INTO studio_film_operations(id,company_id,plan_id,job_id,kind,revision,operation_key,payload)
                VALUES ('media-cancel',?,?,?,'media',?,'media-cancel','{}')''',
                (self.company, self.plan, job['id'], job['input_revision']))
        event = self.store.agent_work_logs(self.owner, self.company, source='film')['events'][0]
        self.assertTrue(event['can_cancel'])
        self.store.cancel_queued_work(self.owner, self.company, event['id'])
        with self.store.connect() as db:
            self.assertEqual(db.execute('SELECT status FROM workflow_jobs WHERE id=?', (job['id'],)).fetchone()[0], 'cancelled')
            self.assertEqual(db.execute("SELECT status FROM studio_film_operations WHERE id='media-cancel'").fetchone()[0], 'cancelled')

    def test_history_keeps_failures_after_retry_and_links_to_actual_work(self):
        job = self.jobs()['brief']
        with self.store.connect() as db:
            db.execute("UPDATE workflow_jobs SET status='running' WHERE id=?", (job['id'],))
            db.execute("UPDATE workflow_jobs SET status='error',error_text=? WHERE id=?",
                       ('Timeout; api_key=secret-value Bearer bearer-value <script>bad()</script>', job['id']))
            db.execute("UPDATE workflow_jobs SET status='queued',error_text='' WHERE id=?", (job['id'],))
        logs = self.store.agent_work_logs(self.owner, self.company, agent=job['agent_id'], status='error')
        self.assertEqual(logs['total'], 1)
        event = logs['events'][0]
        self.assertTrue(event['href'].endswith('/workflow/jobs/' + job['id']))
        self.assertIn('Timeout', event['detail'])
        self.assertNotIn('secret-value', event['detail'])
        self.assertNotIn('bearer-value', event['detail'])
        old_count = self.store.agent_work_logs(self.owner, self.company)['total']
        reopened = Store(self.store.path)
        self.assertEqual(reopened.agent_work_logs(self.owner, self.company)['total'], old_count)
        with self.store.connect() as db:
            # A heartbeat that changes only updated_at must not flood history.
            db.execute('UPDATE workflow_jobs SET updated_at=CURRENT_TIMESTAMP WHERE id=?', (job['id'],))
        self.assertEqual(self.store.agent_work_logs(self.owner, self.company)['total'], old_count)

    def test_task_logs_survive_rename_and_completion(self):
        agent = self.jobs()['brief']['agent_id']
        task = self.store.add_task(self.owner, self.company, agent, 'Bản nháp mới')
        self.store.finish_office_task(task, 'Nội dung hoàn chỉnh')
        self.store.complete_task(self.owner, self.company, task)
        logs = self.store.agent_work_logs(self.owner, self.company, source='task')
        self.assertEqual(logs['events'][0]['status'], 'done')
        self.assertTrue(all(row['href'].endswith('/tasks/' + task) for row in logs['events']))
        self.assertIn('review', {row['status'] for row in logs['events']})
        name = logs['events'][0]['agent_name']
        with self.store.connect() as db:
            db.execute("UPDATE agents SET name='Tên mới' WHERE id=?", (agent,))
        self.assertEqual(self.store.agent_work_logs(self.owner, self.company, source='task')['events'][0]['agent_name'], name)

    def test_filters_use_vietnam_day_and_paginate_without_losing_tied_timestamps(self):
        job = self.jobs()['brief']
        with self.store.connect() as db:
            db.execute('DELETE FROM agent_work_events WHERE company_id=?', (self.company,))
            for index in range(53):
                db.execute('''INSERT INTO agent_work_events(company_id,agent_id,agent_name,source,target_id,
                    job_id,title,status,event,created_at) VALUES (?,?,?,'workflow',?,?,?,'error','changed',?)''',
                    (self.company, job['agent_id'], 'An', job['id'], job['id'], f'Thử {index}', '2026-11-16 17:00:00'))
            db.execute('''INSERT INTO agent_work_events(company_id,agent_id,agent_name,source,target_id,
                title,status,event,created_at) VALUES (?,?,?,'workflow',?,?,'error','changed',?)''',
                (self.company, job['agent_id'], 'An', job['id'], 'Ngày trước', '2026-11-16 16:59:59'))
        query = dict(agent=job['agent_id'], source='workflow', status='error', start='2026-11-17', end='2026-11-17')
        first = self.store.agent_work_logs(self.owner, self.company, **query)
        second = self.store.agent_work_logs(self.owner, self.company, **query, page=2)
        self.assertEqual((first['total'], len(first['events']), len(second['events'])), (53, 50, 3))
        self.assertFalse({r['id'] for r in first['events']} & {r['id'] for r in second['events']})
        self.assertTrue(first['events'][0]['time_local'].startswith('17/11/2026'))
        for invalid in (dict(start='invalid'), dict(start='2026-11-18', end='2026-11-17'), dict(status="' OR 1=1"), dict(page=0)):
            with self.assertRaises(ValueError):
                self.store.agent_work_logs(self.owner, self.company, **invalid)
        outsider = self.store.register('other@log.test', 'a long test password')
        with self.assertRaises(NotFound):
            self.store.agent_work_logs(outsider, self.company)

    def test_existing_database_snapshot_is_marked_and_backfilled_once(self):
        # Simulate an upgrade with real existing jobs and no new history yet.
        with self.store.connect() as db:
            db.execute('DELETE FROM agent_work_events')
            db.execute('DELETE FROM work_log_migrations')
        reopened = Store(self.store.path)
        logs = reopened.agent_work_logs(self.owner, self.company)
        self.assertGreater(logs['total'], 0)
        self.assertTrue(all(row['event'] == 'snapshot' for row in logs['events']))
        self.assertEqual(Store(self.store.path).agent_work_logs(self.owner, self.company)['total'], logs['total'])

    def test_sync_issues_are_distinct_from_connection_health(self):
        self.store.save_film_tokens(self.owner, self.company, 'test-client', {'access_token': 'opaque-token'})
        self.store.record_film_health(self.owner, self.company)
        with self.store.connect() as db:
            db.execute('''INSERT INTO studio_film_operations(id,company_id,plan_id,kind,revision,operation_key,payload,status,error_text)
                VALUES ('operation-1',?,?,'create_project',1,'operation-1','{}','waiting_project','Chưa chọn dự án')''',
                (self.company, self.plan))
        health = self.store.film_health(self.owner, self.company)
        self.assertEqual((health['state'], health['issue_count']), ('healthy', 1))
        logs = self.store.agent_work_logs(self.owner, self.company, source='film')
        self.assertEqual(logs['events'][0]['detail'], 'Chưa chọn dự án')
        self.assertTrue(logs['events'][0]['href'].endswith('/studio'))
        with self.store.connect() as db:
            db.execute("UPDATE studio_film_operations SET status='succeeded',error_text='' WHERE id='operation-1'")
        self.assertEqual(self.store.film_health(self.owner, self.company)['issue_count'], 0)
        self.assertEqual(self.store.agent_work_logs(self.owner, self.company, source='film')['total'], 2)


class ActivityHTTPTests(CompanyCase):
    def setUp(self):
        super().setUp()
        _, _, self.root = self.owner.create_company('Activity company', 'liem_movie_v1')
        self.cid = self.root.rsplit('/', 1)[-1]
        with self.server.store.connect() as db:
            self.uid = db.execute("SELECT id FROM users WHERE email='owner@example.com'").fetchone()[0]

    def connect(self):
        self.server.store.save_film_tokens(self.uid, self.cid, 'client',
            {'access_token': 'hidden-token', 'refresh_token': 'hidden-refresh'})

    def test_cancel_button_requires_owner_csrf_and_current_queue_state(self):
        store = self.server.store
        agent = store.company_team(self.uid, self.cid)[0][0]['id']
        task = store.add_task(self.uid, self.cid, agent, 'Việc cần hủy')
        event = store.agent_work_logs(self.uid, self.cid, source='task')['events'][0]
        path = f'{self.root}/logs/{event["id"]}/cancel'
        _, html, _ = self.owner.request(self.root + '/logs?status=queued')
        self.assertIn(path, html)
        self.assertEqual(html.count('Hủy chờ chạy'), 1)
        self.assertEqual(self.owner.request(path, {'csrf': 'bad'})[0], 403)
        outsider = self.visitor('outsider-cancel@activity.test')
        self.assertEqual(outsider.post(path)[0], 404)
        status, html, url = self.owner.post(path)
        self.assertEqual(status, 200)
        self.assertTrue(url.endswith('/logs?status=cancelled'))
        self.assertIn('Đã hủy', html)
        self.assertNotIn('Hủy chờ chạy', html)
        self.assertNotIn('Việc cần hủy', self.owner.request(self.root + '/logs?status=queued')[1])
        self.assertEqual(self.owner.post(path)[0], 400)
        with store.connect() as db:
            self.assertEqual(db.execute('SELECT status FROM tasks WHERE id=?', (task,)).fetchone()[0], 'cancelled')

    def health(self):
        status, body, _ = self.owner.request(self.root + '/film/health.json')
        self.assertEqual(status, 200)
        self.assertNotIn('hidden-token', body)
        self.assertNotIn('hidden-refresh', body)
        return json.loads(body)

    def test_header_and_scoped_log_menu_and_routes(self):
        with patch.object(film_mcp, 'list_tools') as probe:
            status, html, _ = self.owner.request(self.root)
            self.assertEqual(status, 200)
            self.assertIn('data-company-health', html)
            self.assertIn(self.root + '/logs', html)
            self.assertIn('/static/company-status.js', html)
            self.assertEqual(self.health()['state'], 'disconnected')
            self.assertEqual(self.owner.request(self.root + '/logs')[0], 200)
            probe.assert_not_called()
        outsider = self.visitor('outsider@activity.test')
        for suffix in ('/logs', '/film/health.json'):
            self.assertEqual(outsider.request(self.root + suffix)[0], 404)
            self.assertTrue(Browser(self.base).request(self.root + suffix)[2].endswith('/login'))
        with patch.object(film_mcp, 'list_tools') as probe:
            self.assertEqual(outsider.post(self.root + '/film/check')[0], 404)
            self.assertEqual(self.owner.request(self.root + '/film/check', {'csrf': 'bad'})[0], 403)
            probe.assert_not_called()
        self.assertEqual(self.owner.request(self.root + '/logs?start=bad')[0], 400)
        for asset in ('/static/company-status.js', '/static/styles/activity.css'):
            self.assertEqual(self.owner.request(asset)[0], 200)

    def test_check_probes_readonly_and_persists_safe_success_failure_and_cooldown(self):
        self.connect()
        self.assertEqual(self.health()['state'], 'unverified')
        with patch.object(film_mcp, 'list_tools', return_value=[]) as probe, patch.object(film_mcp, 'call_tool') as paid:
            status, body, _ = self.owner.post(self.root + '/film/check')
            self.assertEqual(status, 200)
            self.assertEqual(json.loads(body)['state'], 'healthy')
            self.owner.post(self.root + '/film/check')
            probe.assert_called_once()
            paid.assert_not_called()
        with self.server.store.connect() as db:
            db.execute('UPDATE film_connection_health SET check_after=0 WHERE company_id=?', (self.cid,))
        with patch.object(film_mcp, 'list_tools', side_effect=film_mcp.FilmMCPError('MCP HTTP 401 Bearer hidden-token')):
            _, body, _ = self.owner.post(self.root + '/film/check')
        self.assertNotIn('hidden-token', body)
        self.assertEqual(self.health()['state'], 'auth_error')
        with self.server.store.connect() as db:
            row = dict(db.execute('SELECT * FROM film_connection_health WHERE company_id=?', (self.cid,)).fetchone())
        self.assertNotIn('hidden-token', json.dumps(row))

    def test_refreshable_expiry_staleness_and_endpoint_changes(self):
        self.connect()
        self.server.store.record_film_health(self.uid, self.cid)
        with self.server.store.connect() as db:
            db.execute('UPDATE film_connections SET expires_at=0 WHERE company_id=?', (self.cid,))
        self.assertEqual(self.health()['state'], 'healthy')
        with self.server.store.connect() as db:
            db.execute('UPDATE film_connection_health SET checked_at=? WHERE company_id=?', (int(time.time()) - 301, self.cid))
        self.assertEqual(self.health()['state'], 'stale')
        with patch.dict('os.environ', FILM_MCP_URL='https://changed.example.test/mcp'):
            self.assertEqual(self.health()['state'], 'unverified')
        with self.server.store.connect() as db:
            db.execute("UPDATE film_connections SET refresh_token='' WHERE company_id=?", (self.cid,))
        self.assertEqual(self.health()['state'], 'auth_error')

    def test_mcp_transport_updates_status_but_tool_error_is_not_disconnect(self):
        self.connect()
        with patch.object(client, 'mcp_request', side_effect=[({}, 's'), ({}, 's'), ({'isError': True, 'content': []}, 's')]):
            with self.assertRaises(film_mcp.FilmMCPError):
                client.call_tool(self.server.store, self.uid, self.cid, 'film_read_only_test', {})
        self.assertEqual(self.health()['state'], 'healthy')
        with patch.object(client, 'mcp_request', side_effect=film_mcp.FilmMCPError('Không kết nối được MCP')):
            with self.assertRaises(film_mcp.FilmMCPError):
                client.list_tools(self.server.store, self.uid, self.cid)
        self.assertEqual(self.health()['state'], 'error')
        self.server.store.record_film_health(self.uid, self.cid, film_mcp.FilmMCPError('MCP HTTP 403'))
        self.assertEqual(self.health()['state'], 'permission_error')

    def test_error_details_are_escaped_and_configured_keys_are_masked(self):
        self.connect()
        store = self.server.store
        agent = store.company_team(self.uid, self.cid)[0][0]['id']
        task = store.add_task(self.uid, self.cid, agent, 'Việc kiểm thử')
        with store.connect() as db:
            db.execute("UPDATE task_outputs SET status='error',error_text=? WHERE task_id=?",
                       ('failed hidden-token <script>alert(1)</script>', task))
        status, html, _ = self.owner.request(self.root + '/logs?status=error')
        self.assertEqual(status, 200)
        self.assertIn('Việc kiểm thử', html)
        self.assertIn('&lt;script&gt;', html)
        self.assertNotIn('<script>alert', html)
        self.assertNotIn('hidden-token', html)
        self.assertIn(self.root + '/tasks/' + task, html)
