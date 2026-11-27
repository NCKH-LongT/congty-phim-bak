"""Input expansion requires a scoped owner decision and never replays a blocked call."""

from unittest.mock import patch

from ai_neo.errors import NotFound
from ai_neo.studio_pipeline.input_limits import MAX_INPUT_BYTES
from ai_neo.views.studio_requests import recovery_panel
from ai_neo.workers.jobs import workflow_once
from support.studio import StudioPipelineCase


class StudioInputLimitTests(StudioPipelineCase):
    def prepare_large_brief(self, length=82_000):
        job = self.jobs()['brief']
        with self.store.connect() as db:
            db.execute('UPDATE workflow_jobs SET brief=? WHERE id=?', ('x' * length, job['id']))
        return job['id']

    def blocked(self, length=82_000):
        job_id = self.prepare_large_brief(length)
        with patch('ai_neo.workers.transport.request_json') as api:
            self.assertTrue(workflow_once(self.store))
            api.assert_not_called()
        job = self.jobs()['brief']
        review = self.store.studio_input_review(self.owner, self.company, job_id)
        self.assertEqual(job['budget_block_reason'], 'input_review' if length < MAX_INPUT_BYTES else 'input_rejected')
        self.assertEqual(review['status'], 'pending' if length < MAX_INPUT_BYTES else 'rejected')
        request = self.store.studio_job_requests(self.owner, self.company, job_id)[0]
        self.assertEqual((request['status'], request['failure_kind'], request['actual_usd']),
                         ('not_sent', 'input_limit', 0))
        self.assertEqual(recovery_panel([request], job['input_revision']), '')
        self.assertEqual(self.store.studio_attempt_policy(self.owner, self.company, job_id)['used'], 0)
        return job_id, review

    def test_owner_approval_is_specific_to_content_model_and_revision(self):
        job_id, review = self.blocked()
        with self.assertRaises(ValueError):
            self.store.retry_workflow_job(self.owner, self.company, job_id)
        with self.assertRaises(ValueError):
            self.store.decide_studio_input_review(self.owner, self.company, job_id, 1, 'wrong', 'approved')
        self.store.decide_studio_input_review(self.owner, self.company, job_id, 1, review['fingerprint'], 'approved')
        self.assertEqual(self.jobs()['brief']['status'], 'queued')
        with patch('ai_neo.workers.transport.request_json', side_effect=self.fake_api) as api:
            self.assertTrue(workflow_once(self.store))
            api.assert_called_once()
        self.assertEqual(self.jobs()['brief']['status'], 'review')
        self.assertEqual(self.store.studio_attempt_policy(self.owner, self.company, job_id)['used'], 1)

    def test_rejection_and_hard_cap_do_not_call_model(self):
        job_id, review = self.blocked()
        self.store.decide_studio_input_review(self.owner, self.company, job_id, 1, review['fingerprint'], 'rejected')
        self.assertEqual(self.jobs()['brief']['budget_block_reason'], 'input_rejected')
        with self.assertRaises(ValueError):
            self.store.retry_workflow_job(self.owner, self.company, job_id)
        self.assertFalse(workflow_once(self.store))

    def test_changed_content_requires_new_review(self):
        job_id, review = self.blocked()
        self.store.decide_studio_input_review(self.owner, self.company, job_id, 1, review['fingerprint'], 'approved')
        with self.store.connect() as db:
            db.execute('UPDATE workflow_jobs SET brief=? WHERE id=?', ('y' * 82_000, job_id))
        with patch('ai_neo.workers.transport.request_json') as api:
            self.assertTrue(workflow_once(self.store))
            api.assert_not_called()
        self.assertEqual(self.store.studio_input_review(self.owner, self.company, job_id)['status'], 'pending')

    def test_active_admin_can_decide_another_owners_review(self):
        job_id, review = self.blocked()
        stranger = self.store.register('stranger@movie.test', 'a long test password')
        with self.assertRaises(NotFound):
            self.store.decide_studio_input_review(stranger, self.company, job_id, 1, review['fingerprint'], 'approved')
        with self.store.connect() as db:
            db.execute("UPDATE users SET role='admin' WHERE id=?", (stranger,))
        self.assertEqual(len(self.store.admin_studio_input_reviews(stranger)), 1)
        self.store.decide_studio_input_review(stranger, self.company, job_id, 1, review['fingerprint'], 'approved')
        self.assertEqual(self.jobs()['brief']['status'], 'queued')

    def test_hard_cap_cannot_be_approved(self):
        job_id, review = self.blocked(MAX_INPUT_BYTES + 1)
        self.assertEqual(review['status'], 'rejected')
        with self.assertRaises(ValueError):
            self.store.decide_studio_input_review(self.owner, self.company, job_id, 1, review['fingerprint'], 'approved')
