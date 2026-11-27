"""The deployed app must keep AI Film retired even alongside historical fixtures."""

import os
import unittest
from unittest.mock import patch

from ai_neo.film_mcp.config import FilmMCPError, legacy_film_enabled
from ai_neo.film_mcp.transport import http_json, mcp_request
from ai_neo.film_sync.worker import film_sync_once
from support.http import CompanyCase


class RetiredFilmTests(unittest.TestCase):
    def test_environment_cannot_enable_the_retired_gateway(self):
        for value in ('true', '1', 'false', ''):
            with self.subTest(value=value), patch.dict(os.environ, {'FILM_MCP_ENABLED': value}):
                self.assertFalse(legacy_film_enabled())

    def test_retired_transport_and_worker_never_call_the_gateway(self):
        with patch.dict(os.environ, {'FILM_MCP_ENABLED': 'true'}), \
                patch('ai_neo.film_mcp.transport.urlopen') as network:
            with self.assertRaises(FilmMCPError):
                http_json('https://ai-film.example.test/mcp')
            with self.assertRaises(FilmMCPError):
                mcp_request('fixture-token', 'tools/list')
            self.assertFalse(film_sync_once(None))
            network.assert_not_called()


class RetiredFilmHTTPTests(CompanyCase):
    def test_legacy_plan_creation_stays_blocked_and_creates_no_jobs(self):
        _, _, root = self.owner.create_company('Retired studio', 'liem_movie_v1')
        company = root.rsplit('/', 1)[1]
        store = self.server.store
        owner = store.check_credentials('owner@example.com', 'a long test password')
        with patch.dict(os.environ, {'FILM_MCP_ENABLED': 'true'}):
            with self.assertRaisesRegex(ValueError, 'ngừng nhận việc'):
                store.create_studio_plan(owner, company, 'Old film', 'Brief')
            status, html, _ = self.owner.post(root + '/studio/plans', title='Old film', brief='Brief')
        self.assertEqual(status, 400)
        self.assertIn('Dựng phim trực tiếp', html)
        with store.connect() as db:
            self.assertEqual(db.execute('SELECT count(*) FROM studio_plans WHERE company_id=?', (company,)).fetchone()[0], 0)
            self.assertEqual(db.execute('SELECT count(*) FROM workflow_jobs WHERE company_id=?', (company,)).fetchone()[0], 0)

    def test_retired_gateway_routes_remain_unavailable(self):
        _, _, root = self.owner.create_company('Retired gateway', 'liem_movie_v1')
        with patch.dict(os.environ, {'FILM_MCP_ENABLED': 'true'}), \
                patch('ai_neo.film_mcp.transport.urlopen') as network:
            self.assertEqual(self.owner.request(root + '/film')[0], 404)
            self.assertEqual(self.owner.post(root + '/film/connect')[0], 404)
            network.assert_not_called()
