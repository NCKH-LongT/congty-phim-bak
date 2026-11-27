"""OAuth rotation across Store instances and recovery without replaying paid work."""

import time
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from unittest.mock import patch

from ai_neo.film_mcp.oauth import access_token
from ai_neo.film_mcp.config import FilmMCPError, FilmAuthError
from ai_neo.film_sync.worker import film_sync_once
from ai_neo.store import Store, NotFound
from support.studio import StudioPipelineCase


class FilmRefreshTests(StudioPipelineCase):
    def setUp(self):
        super().setUp()
        self.store.save_film_tokens(self.owner, self.company, 'client-a', {
            'access_token': 'expired-access', 'refresh_token': 'rotate-once', 'expires_in': -1})
        self.store.set_film_project(self.owner, self.company, 'keep-project')

    def test_parallel_refresh_calls_token_endpoint_once_across_stores(self):
        other = Store(self.store.path)
        entered, release = Event(), Event()
        def reply(*args, **kwargs):
            self.assertEqual(args[1]['refresh_token'], 'rotate-once')
            entered.set()
            self.assertTrue(release.wait(4))
            return {'access_token': 'new-access', 'refresh_token': 'rotated', 'expires_in': 3600}, {}
        with patch('ai_neo.film_mcp.oauth.discover', return_value={'token_endpoint': 'https://film.test/token'}), \
                patch('ai_neo.film_mcp.oauth.http_json', side_effect=reply) as api, ThreadPoolExecutor(2) as pool:
            first = pool.submit(access_token, self.store, self.owner, self.company)
            try:
                self.assertTrue(entered.wait(2))
                second = pool.submit(access_token, other, self.owner, self.company)
                # Inference/HTTP is outside the SQLite write lock.
                with other.connect() as db:
                    db.execute('BEGIN IMMEDIATE')
                release.set()
                self.assertEqual(first.result(4), 'new-access')
                self.assertEqual(second.result(4), 'new-access')
            finally:
                release.set()
            api.assert_called_once()
        saved = self.store.film_connection(self.owner, self.company)
        self.assertEqual((saved['refresh_token'], saved['project_id']), ('rotated', 'keep-project'))

    def test_invalid_grant_stays_reconnect_until_new_consent_without_retry_storm(self):
        with patch('ai_neo.film_mcp.oauth.discover', return_value={'token_endpoint': 'https://film.test/token'}), \
                patch('ai_neo.film_mcp.oauth.http_json', side_effect=FilmMCPError('Film Studio HTTP 400: {"error":"invalid_grant"}')) as api:
            for _ in range(2):
                with self.assertRaises(FilmAuthError) as failure:
                    access_token(self.store, self.owner, self.company)
                self.assertIn('kết nối lại', str(failure.exception))
            api.assert_called_once()
        self.assertEqual(self.store.film_health(self.owner, self.company)['state'], 'auth_error')
        self.store.save_film_tokens(self.owner, self.company, 'client-b', {'access_token': 'new-consent'})
        self.assertEqual(access_token(self.store, self.owner, self.company), 'new-consent')
        self.assertEqual(self.store.film_connection(self.owner, self.company)['project_id'], 'keep-project')

    def test_new_consent_cannot_be_overwritten_by_late_refresh_success_or_error(self):
        state, claim = self.store.claim_film_refresh(self.owner, self.company)
        self.assertEqual(state, 'claimed')
        self.store.save_film_tokens(self.owner, self.company, 'new-account', {'access_token': 'new-consent'})
        self.assertFalse(self.store.finish_film_refresh(self.owner, self.company, claim, {'access_token': 'stale'}))
        self.assertFalse(self.store.finish_film_refresh(self.owner, self.company, claim, error='invalid_grant'))
        saved = self.store.film_connection(self.owner, self.company)
        self.assertEqual((saved['client_id'], saved['access_token'], saved['auth_error']), ('new-account', 'new-consent', ''))

    def test_refresh_crash_and_lost_token_response_require_consent(self):
        self.store.claim_film_refresh(self.owner, self.company)
        with self.store.connect() as db:
            db.execute('UPDATE film_connections SET refresh_until=?', (int(time.time()) - 1,))
        with patch('ai_neo.film_mcp.oauth.http_json') as api:
            with self.assertRaises(FilmAuthError):
                access_token(self.store, self.owner, self.company)
            api.assert_not_called()
        self.store.save_film_tokens(self.owner, self.company, 'client-a', {
            'access_token': 'expired', 'refresh_token': 'again', 'expires_in': -1})
        with patch('ai_neo.film_mcp.oauth.discover', return_value={'token_endpoint': 'https://film.test/token'}), \
                patch('ai_neo.film_mcp.oauth.http_json', side_effect=TimeoutError('lost-reply-secret')):
            with self.assertRaises(FilmAuthError) as failure:
                access_token(self.store, self.owner, self.company)
            self.assertNotIn('secret', str(failure.exception))

    def test_discovery_failure_releases_lease_without_invalidating_refresh_token(self):
        with patch('ai_neo.film_mcp.oauth.discover', side_effect=FilmMCPError('Network unavailable')):
            with self.assertRaises(FilmMCPError):
                access_token(self.store, self.owner, self.company)
        saved = self.store.film_connection(self.owner, self.company)
        self.assertEqual((saved['refresh_lease'], saved['auth_error'], saved['refresh_token']), ('', '', 'rotate-once'))

    def test_refresh_owner_is_checked(self):
        other = self.store.register('other@refresh.test', 'a long test password')
        with self.assertRaises(NotFound):
            self.store.claim_film_refresh(other, self.company)

    def test_sync_waits_for_consent_and_reconnect_only_wakes_safe_operations(self):
        self.store.enable_film_sync(self.owner, self.company, self.plan)
        with patch('ai_neo.film_mcp.oauth.discover', return_value={'token_endpoint': 'https://film.test/token'}), \
                patch('ai_neo.film_mcp.oauth.http_json', side_effect=FilmMCPError('invalid_grant')) as api:
            self.assertTrue(film_sync_once(self.store))
            op = next(o for o in self.store.film_operations(self.owner, self.company) if o['kind'] == 'create_project')
            self.assertEqual(op['status'], 'waiting_connection')
            with self.store.connect() as db:
                db.execute("UPDATE studio_film_operations SET next_at=0 WHERE status='waiting_connection'")
                db.execute("UPDATE studio_film_operations SET status='uncertain' WHERE kind='sync_plan'")
            self.assertFalse(film_sync_once(self.store))
            api.assert_called_once()
        self.store.save_film_tokens(self.owner, self.company, 'client-new', {'access_token': 'renewed'})
        claim = self.store.claim_film_operation()
        self.assertEqual(claim['id'], op['id'])
        with self.store.connect() as db:
            self.assertEqual(db.execute("SELECT status FROM studio_film_operations WHERE kind='sync_plan'").fetchone()[0], 'uncertain')

    def test_new_consent_recovers_legacy_preflight_error_but_preserves_unknown_write(self):
        self.store.enable_film_sync(self.owner, self.company, self.plan)
        with self.store.connect() as db:
            db.execute("UPDATE studio_film_operations SET status='error',error_text='Film Studio HTTP 400: invalid_grant',next_at=9999999999")
            db.execute("UPDATE studio_film_operations SET status='uncertain',request_sent=1 WHERE kind='sync_plan'")
        self.store.save_film_tokens(self.owner, self.company, 'new-client', {'access_token': 'new-consent'})
        claim = self.store.claim_film_operation()
        self.assertEqual(claim['kind'], 'create_project')
        with self.store.connect() as db:
            self.assertEqual(db.execute("SELECT status FROM studio_film_operations WHERE kind='sync_plan'").fetchone()[0], 'uncertain')
