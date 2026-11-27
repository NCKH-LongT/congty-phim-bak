import unittest
import json

from ai_neo.film_sync.views import review_sync_panel
from ai_neo.film_sync.catalog_views import catalog_panel


class FilmReviewPanelTests(unittest.TestCase):
    def setUp(self):
        self.job = dict(id='job', film_sync_enabled=1, node_key='environment',
                        status='waiting_tool', input_revision=1)

    def test_waiting_tool_explains_why_there_is_no_approval(self):
        html = review_sync_panel('company', self.job, 'csrf')
        self.assertIn('Chưa có kết quả sẵn sàng để duyệt', html)
        self.assertIn('href="#current-result"', html)
        self.assertNotIn('Bấm duyệt tại đây', html)

    def test_pending_catalog_and_final_result_link_to_their_own_actions(self):
        html = review_sync_panel('company', self.job, 'csrf', {'state': 'review'})
        self.assertIn('href="#catalog-review"', html)
        self.job['status'] = 'review'
        html = review_sync_panel('company', self.job, 'csrf')
        self.assertIn('href="#review-actions"', html)

    def test_done_with_sync_error_exposes_retry_without_reapproving(self):
        self.job.update(status='done', film_review_status='error', film_review_error='Kiểm tra lại')
        html = review_sync_panel('company', self.job, 'csrf')
        self.assertIn('Kiểm tra lại', html)
        self.assertIn('/studio/sync-review', html)

    def test_catalog_shows_evidence_and_manual_approval(self):
        draft = dict(state='review', revision=1, digest='hash', document='Danh mục',
                     feedback='', qc_json='{}', entries_json=json.dumps([
                         dict(code='B01', name='Rừng', source_quote='Rừng & suối')]))
        html = catalog_panel('company', self.job, draft, 'csrf')
        self.assertIn('Duyệt danh mục B/P', html)
        self.assertIn('Rừng &amp; suối', html)
