"""Slow inference must not hold HTTP open or duplicate a user's work."""

import json
import sqlite3
import time
from threading import Event, Thread
from unittest.mock import Mock, patch
from uuid import uuid4

from ai_neo.agent_memory import ChatBusy
from ai_neo.agent_memory.chat_queue import CHAT_LEASE_SECONDS, QUEUE_WAIT_SECONDS
from ai_neo.resource_limits import ResourceLimitError
from ai_neo.store import Store
from ai_neo.workers.chat import chat_once
from support.http import Browser, CompanyCase


class ChatQueueTests(CompanyCase):
    def setUp(self):
        super().setUp()
        _, _, self.root = self.owner.create_company('Chat nền', 'liem_movie_v1')
        self.company = self.root.rsplit('/', 1)[-1]
        self.store = self.server.store
        self.user = self.store.check_credentials('owner@example.com', 'a long test password')
        self.agent = self.store.company_team(self.user, self.company)[0][0]['id']
        self.path = self.root + '/agents/' + self.agent
        self.request_id = str(uuid4())
        self.key = (self.user, self.company, self.agent, self.request_id)
        self.reply = {'message': {'content': json.dumps({'reply': 'Mình nhớ yêu cầu của bạn.', 'intent': 'chat', 'tasks': []})}}

    def enqueue(self, question='Bạn có nhớ tôi không?'):
        status, body, _ = self.owner.post(self.path + '/chat', message=question, request_id=self.request_id)
        self.assertEqual(status, 202, body)
        return json.loads(body)

    def receipt(self):
        status, body, _ = self.owner.request(self.path + '/chat/requests/' + self.request_id + '.json')
        self.assertEqual(status, 200, body)
        return json.loads(body)

    def test_slow_inference_scene_and_duplicate_post(self):
        self.enqueue('Viết giúp tôi kịch bản một phút')
        entered, release = Event(), Event()
        def slow_model(*args, **kwargs):
            entered.set()
            if not release.wait(10):
                raise TimeoutError('Test failed to release inference')
            return {'message': {'content': json.dumps({'reply': 'Được', 'intent': 'assign', 'tasks': [
                {'agent_id': self.agent, 'title': 'Kịch bản một phút', 'brief': 'Viết kịch bản một phút.'}]})}}
        api = Mock(side_effect=slow_model)
        worker = Thread(target=chat_once, args=(self.store, api), daemon=True)
        worker.start()
        try:
            self.assertTrue(entered.wait(3))
            self.assertEqual(self.receipt()['status'], 'pending')
            started = time.monotonic()
            self.assertEqual(self.owner.request(self.root + '/scene.json')[0], 200)
            self.assertEqual(self.owner.request('/healthz')[0], 200)
            self.enqueue('Viết giúp tôi kịch bản một phút')
            self.assertLess(time.monotonic() - started, 2)
            self.assertFalse(chat_once(self.store, api))
            api.assert_called_once()
        finally:
            release.set()
            worker.join(5)
        self.assertFalse(worker.is_alive())
        result = self.receipt()
        self.assertEqual(result['status'], 'complete')
        self.assertEqual(len(result['actions']), 1)
        status, body, _ = self.owner.post(self.path + '/chat', message='Viết giúp tôi kịch bản một phút', request_id=self.request_id)
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body), result)
        self.assertEqual(len(self.store.chat_history(*self.key[:3])['history']), 1)
        with self.store.connect() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM tasks WHERE title='Kịch bản một phút'").fetchone()[0], 1)

    def test_queue_survives_restart_is_private_and_validates_replays(self):
        self.enqueue()
        self.assertEqual(self.owner.post(self.path + '/chat', message='Nội dung khác', request_id=self.request_id)[0], 400)
        self.assertEqual(self.owner.post(self.path + '/chat', message='Lượt khác', request_id=str(uuid4()))[0], 409)
        self.assertEqual(self.owner.post(self.path + '/chat', message='Lượt khác', request_id='!')[0], 400)
        self.assertEqual(self.owner.request(self.path + '/chat', {'message': 'Sai CSRF'})[0], 403)
        receipt = self.path + '/chat/requests/' + self.request_id + '.json'
        stranger = self.visitor('queue-stranger@example.test')
        self.assertEqual(stranger.request(receipt)[0], 404)
        self.assertEqual(stranger.post(self.path + '/chat', message='X', request_id=self.request_id)[0], 404)
        self.assertEqual(Browser(self.base).request(receipt)[0], 401)
        reopened = Store(self.store.path)
        api = Mock(return_value=self.reply)
        self.assertTrue(chat_once(reopened, api))
        self.assertEqual(self.receipt()['status'], 'complete')
        self.assertFalse(chat_once(self.store, api))
        api.assert_called_once()

    def test_timeout_is_a_saved_safe_error_and_explicit_retry_uses_same_id(self):
        self.enqueue()
        self.assertTrue(chat_once(self.store, Mock(side_effect=TimeoutError('secret-provider-key'))))
        result = self.receipt()
        self.assertEqual(result['status'], 'error')
        self.assertIn('quá chậm', result['error'])
        self.assertNotIn('secret-provider-key', json.dumps(result))
        self.assertFalse(chat_once(self.store, Mock(side_effect=AssertionError('No automatic retry'))))
        self.enqueue()
        self.assertTrue(chat_once(self.store, Mock(return_value=self.reply)))
        self.assertEqual(self.receipt()['status'], 'complete')
        self.assertEqual(len(self.store.chat_history(*self.key[:3])['history']), 1)

    def test_expired_lease_never_creates_duplicate_task_or_retries_inference(self):
        self.enqueue()
        old = self.store.claim_chat()
        with self.store.connect() as db:
            db.execute('UPDATE agent_chat_requests SET updated_at=?', (int(time.time()) - CHAT_LEASE_SECONDS - 1,))
        self.assertEqual(self.receipt()['status'], 'error')
        api = Mock(side_effect=AssertionError('Interrupted request must wait for explicit retry'))
        self.assertFalse(chat_once(self.store, api))
        self.enqueue()
        new = self.store.claim_chat()
        with self.assertRaises(ChatBusy):
            self.store.finish_chat(*self.key, old['lease'], 'Old answer', [], [], '')
        self.store.fail_chat(*self.key, old['lease'], TimeoutError())
        self.assertEqual(self.receipt()['status'], 'pending')
        self.store.finish_chat(*self.key, new['lease'], 'New answer', [], [], '')
        self.assertEqual(self.receipt()['answer'], 'New answer')

    def test_worker_quota_and_claim_race_defer_without_losing_message(self):
        self.enqueue()
        with self.store.connect() as db:
            db.execute("UPDATE users SET role='user',worker_limit=0,job_limit=0 WHERE id=?", (self.user,))
        api = Mock(return_value=self.reply)
        self.assertFalse(chat_once(self.store, api))
        self.assertEqual(self.receipt()['status'], 'queued')
        with self.store.connect() as db:
            db.execute("UPDATE users SET role='admin' WHERE id=?", (self.user,))
        with patch.object(self.store, 'background_worker', side_effect=ResourceLimitError('Quota race')):
            self.assertTrue(chat_once(self.store, api))
        api.assert_not_called()
        self.assertEqual(self.receipt()['status'], 'queued')
        with self.store.connect() as db:
            db.execute('UPDATE agent_chat_requests SET next_at=0')
        self.assertTrue(chat_once(self.store, api))
        self.assertEqual(self.receipt()['status'], 'complete')

    def test_queued_without_worker_expires_with_actionable_error(self):
        self.enqueue()
        with self.store.connect() as db:
            db.execute('UPDATE agent_chat_requests SET queued_at=?', (int(time.time()) - QUEUE_WAIT_SECONDS - 1,))
        result = self.receipt()
        self.assertEqual(result['status'], 'error')
        self.assertIn('worker', result['error'])
        self.assertFalse(chat_once(self.store, Mock(side_effect=AssertionError('Expired queue'))))

    def test_warm_scene_is_read_only_even_during_writer_transaction(self):
        self.assertEqual(self.owner.request(self.root + '/scene.json')[0], 200)
        with self.store.connect() as writer:
            writer.execute('BEGIN IMMEDIATE')
            started = time.monotonic()
            self.assertEqual(self.owner.request(self.root + '/scene.json')[0], 200)
            self.assertLess(time.monotonic() - started, 2)

    def test_scene_handles_staff_change_and_db_failure_without_closed_socket(self):
        finances = self.store.office_finances(self.user, self.company)
        finances.pop(self.agent)
        with patch.object(self.store, 'office_finances', return_value=finances):
            status, body, _ = self.owner.request(self.root + '/scene.json')
        self.assertEqual(status, 200)
        self.assertNotIn(self.agent, [a['id'] for a in json.loads(body)['agents']])
        with patch.object(self.store, 'office_finances', side_effect=sqlite3.OperationalError('database is locked')):
            with self.assertLogs(level='ERROR'):
                status, body, _ = self.owner.request(self.root + '/scene.json')
        self.assertEqual(status, 503)
        self.assertIn('error', json.loads(body))
        self.assertNotIn('database is locked', body)
        self.assertEqual(self.owner.request('/healthz')[0], 200)
