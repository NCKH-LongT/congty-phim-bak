from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import patch
from uuid import uuid4

from legacy_fixture import create_legacy_company, legacy_film_fixture
from ai_neo.resource_limits import ResourceLimitError
from ai_neo.store import Store, NotFound
from ai_neo.workers.npc import npc_once
from ai_neo.workers.dialogues import conversation_once
from ai_neo.workers.business import business_once
from ai_neo.workers.social_chat import run_social_chat


class ResourceLimitsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = Store(Path(self.tmp.name) / 'quota.db')
        with self.store.connect() as db:
            self.admin = db.execute("SELECT id FROM users WHERE role='admin'").fetchone()[0]
        self.user = self.store.create_user_by_admin(self.admin, 'quota@example.test', 'long secure password', 'user')

    def company(self, owner=None, *, legacy=False):
        owner = owner or self.user
        company = (create_legacy_company(self.store, owner, 'Legacy', 'film_studio_v2') if legacy else
                   self.store.create_company(owner, 'Studio', 'liem_movie_v1'))
        model = self.store.add_model(owner, company, 'Local', 'http://ollama:11434/v1', 'tiny', 'text', '')
        for dept, _ in self.store.company(owner, company)[1]:
            self.store.set_department_model(owner, company, dept['id'], model)
        return company

    def task(self, company, owner=None):
        with self.store.connect() as db:
            agent = db.execute("SELECT id FROM agents WHERE company_id=? AND system_key='' LIMIT 1", (company,)).fetchone()[0]
        return self.store.add_task(owner or self.user, company, agent, 'Viết bản nháp')

    def test_default_migration_permissions_and_admin_role_bypass(self):
        self.assertEqual((self.store.user_resources(self.user)['worker_limit'], self.store.user_resources(self.user)['job_limit']), (4, 2))
        with self.assertRaises(NotFound):
            self.store.update_user_resources(self.user, self.user, 12, 12)
        for bad in ((-1, 0), (1, 2), (257, 1), ('1.5', 1), (True, 0), ('', 0)):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.store.update_user_resources(self.admin, self.user, *bad)
        self.store.update_user_resources(self.admin, self.user, 0, 0)
        self.store = Store(self.store.path)
        self.assertEqual(self.store.user_resources(self.user)['worker_limit'], 0)
        company = self.company()
        self.task(company)
        self.assertIsNone(self.store.claim_office_task())
        self.store.update_user_by_admin(self.admin, self.user, 'admin', True)
        job = self.store.claim_office_task()
        self.assertIsNotNone(job)
        leases = [self.store.acquire_background_worker(company, 'test') for _ in range(6)]
        self.assertTrue(all(leases))
        for lease in leases:
            self.store.release_background_worker(lease)
        self.store.finish_office_task(job['task_id'], 'Bản nháp')
        self.store.update_user_by_admin(self.admin, self.user, 'user', True)
        self.task(company)
        self.assertIsNone(self.store.claim_office_task())
        with self.store.connect() as db:
            self.assertEqual(db.execute('PRAGMA foreign_key_check').fetchall(), [])

    def test_shared_across_companies_and_job_types_other_user_not_starved(self):
        legacy_film_fixture(self)
        self.store.update_user_resources(self.admin, self.user, 3, 1)
        first, second = self.company(), self.company()
        plan = self.store.create_studio_plan(self.user, first, 'Film', 'Brief', 'project')
        task = self.task(second)
        job = self.store.claim_workflow_job()
        self.assertEqual(job['plan_id'], plan)
        self.assertIsNone(self.store.claim_office_task())
        other = self.store.create_user_by_admin(self.admin, 'other@example.test', 'long secure password', 'user', 1, 1)
        other_company = self.company(other)
        other_task = self.task(other_company, other)
        self.assertEqual(self.store.claim_office_task()['task_id'], other_task)
        self.store.finish_workflow_job(job['id'], 'Bản nháp chờ duyệt')
        self.assertEqual(self.store.claim_office_task()['task_id'], task)
        self.assertEqual(self.store.user_resources(self.user)['active_jobs'], 1)

    def test_parallel_claims_never_exceed_quota_and_release_on_failure(self):
        self.store.update_user_resources(self.admin, self.user, 2, 2)
        first, second = self.company(), self.company()
        for company in (first, second):
            for _ in range(4):
                self.task(company)
        another_worker = Store(self.store.path)
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(lambda i: (self.store if i % 2 else another_worker).claim_office_task(), range(8)))
        jobs = [job for job in results if job]
        self.assertEqual(len(jobs), 2)
        self.assertEqual(len({job['task_id'] for job in jobs}), 2)
        self.store.update_user_resources(self.admin, self.user, 1, 1)
        self.assertIsNone(self.store.claim_office_task())
        self.store.finish_office_task(jobs[0]['task_id'], '', 'API failed')
        self.assertIsNone(self.store.claim_office_task())
        self.store.finish_office_task(jobs[1]['task_id'], 'Done')
        self.assertIsNotNone(self.store.claim_office_task())

    def test_background_slots_share_worker_limit_but_not_job_limit(self):
        company = self.company()
        self.store.update_user_resources(self.admin, self.user, 2, 1)
        self.task(company)
        leases = [self.store.acquire_background_worker(company, 'test') for _ in range(2)]
        self.assertTrue(all(leases))
        self.assertIsNone(self.store.claim_office_task())
        self.store.release_background_worker(leases[0])
        self.assertIsNotNone(self.store.claim_office_task())
        self.assertIsNone(self.store.acquire_background_worker(company, 'npc'))
        usage = self.store.user_resources(self.user)
        self.assertEqual((usage['active_workers'], usage['active_jobs']), (2, 1))
        self.store.release_background_worker(leases[1])
        with self.assertRaises(RuntimeError):
            with self.store.background_worker(company, 'chat') as granted:
                self.assertTrue(granted)
                raise RuntimeError('Failed API')
        self.assertEqual(self.store.user_resources(self.user)['active_workers'], 1)
        stale = self.store.acquire_background_worker(company, 'crashed')
        with self.store.connect() as db:
            db.execute('UPDATE background_worker_slots SET expires_at=? WHERE id=?', (int(time.time()) - 1, stale))
        self.assertIsNotNone(self.store.acquire_background_worker(company, 'next'))

    def test_zero_workers_and_inactive_admin_never_call_models(self):
        company = self.company()
        self.store.update_user_resources(self.admin, self.user, 0, 0)
        with patch('ai_neo.workers.transport.request_json') as api:
            for work in (npc_once, conversation_once, business_once):
                self.assertFalse(work(self.store))
            with self.assertRaises(ResourceLimitError):
                run_social_chat(self.store, {'company_id':company}, [])
            api.assert_not_called()
        self.store.update_user_by_admin(self.admin, self.user, 'admin', False)
        self.task(company)
        self.assertIsNone(self.store.claim_office_task())
        self.assertIsNone(self.store.acquire_background_worker(company, 'chat'))

    def test_job_zero_allows_social_but_media_and_shots_share_job_cap(self):
        company = self.company(legacy=True)
        self.store.ensure_workflow(self.user, company)
        job = self.store.add_workflow_job(self.user, company, 'Film', 'Brief')
        episode = self.store.create_episode(self.user, company, 'Tập', 'Brief')
        self.store.create_shot(self.user, company, episode, 'Shot', 5, '16:9')
        take, export = str(uuid4()), str(uuid4())
        with self.store.connect() as db:
            db.execute('INSERT INTO video_takes(id,company_id,job_id) VALUES (?,?,?)', (take, company, job))
            db.execute('INSERT INTO timeline_exports(id,company_id,episode_id,revision,manifest_json) VALUES (?,?,?,1,?)',
                       (export, company, episode, '{}'))
        self.store.update_user_resources(self.admin, self.user, 2, 0)
        self.assertIsNone(self.store.claim_video_take())
        self.assertIsNone(self.store.claim_timeline_export())
        self.assertIsNone(self.store.claim_shot_part())
        with self.store.background_worker(company, 'npc') as granted:
            self.assertTrue(granted)
        self.store.update_user_resources(self.admin, self.user, 2, 1)
        self.assertEqual(self.store.claim_video_take()['id'], take)
        self.assertIsNone(self.store.claim_timeline_export())
        self.assertIsNone(self.store.claim_shot_part())
        self.assertIsNone(self.store.claim_workflow_job())
        self.store.finish_video_take(take, error_text='Failed render')
        self.assertEqual(self.store.claim_timeline_export()['id'], export)
        self.assertIsNone(self.store.claim_shot_part())
        self.store.finish_timeline_export(export, error='Failed render')
        self.assertIsInstance(self.store.claim_shot_part(), dict)
        self.assertEqual(self.store.user_resources(self.user)['active_jobs'], 1)

    def test_admin_company_creation_sets_owner_limits_atomically(self):
        with self.assertRaises(NotFound):
            self.store.create_company(self.user, 'Escalation', 'empty', workers=100, jobs=100)
        before = len(self.store.companies(self.user))
        with self.assertRaises(ValueError):
            self.store.create_company(self.user, 'Invalid', 'empty', admin_id=self.admin, workers=1, jobs=2)
        self.assertEqual(len(self.store.companies(self.user)), before)
        company = self.store.create_company(self.user, 'Created by admin', 'liem_movie_v1', admin_id=self.admin, workers=3, jobs=1)
        self.assertEqual(self.store.company(self.user, company)[0]['owner_id'], self.user)
        self.store.create_company(self.user, 'Another company', 'empty')
        self.assertEqual((self.store.user_resources(self.user)['worker_limit'], self.store.user_resources(self.user)['job_limit']), (3, 1))
