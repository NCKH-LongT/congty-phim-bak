"""Browser review actions stay scoped to the selected Film Studio project."""

import base64
import json
from urllib.error import HTTPError
from urllib.request import Request
from unittest.mock import patch
from support.http import Browser, CompanyCase


class FilmWorkspaceTests(CompanyCase):
    def setUp(self):
        super().setUp()
        _, _, path = self.owner.create_company('Liêm Movie')
        self.company_id = path.rsplit('/', 1)[-1]
        self.project_id = '11111111-1111-1111-1111-111111111111'
        self.item_id = '22222222-2222-2222-2222-222222222222'
        self.take_id = '33333333-3333-3333-3333-333333333333'
        with self.server.store.connect() as connection:
            connection.execute('''INSERT INTO film_connections(company_id,client_id,access_token,project_id,expires_at)
                VALUES (?,?,?,?,?)''', (self.company_id, 'client', 'token', self.project_id, 9999999999))

    def test_review_forms_require_current_project_item_and_take(self):
        calls = []
        def fake_tool(_store, _owner, _company, name, args=None):
            calls.append((name, args or {}))
            data = {
                'film_get_account': {'memberships': [{'workspaceId': '44444444-4444-4444-4444-444444444444', 'workspace': {'name': 'Studio'}}]},
                'film_get_project': {'id': self.project_id, 'name': 'Phim', 'episodes': []},
                'film_list_jobs': [],
                'film_get_import_status': [{'items': [{'id': self.item_id, 'name': 'Ảnh', 'reviewStatus': 'PENDING', 'mediaState': 'READY'}]}],
                'film_get_project_takes': [{'id': self.take_id, 'status': 'PENDING', 'durationSec': 5, 'shot': {'stableId': 'SH01'}}],
                'film_review_import_image': {'status': 'APPROVED'},
                'film_review_take': {'status': 'APPROVED'},
            }
            return data[name]
        base = f'/companies/{self.company_id}/film'
        with patch('ai_neo.film_mcp.list_projects', return_value=[{'id': self.project_id, 'name': 'Phim'}]), \
             patch('ai_neo.film_mcp.tool_data', side_effect=fake_tool):
            status, page, _ = self.owner.request(base)
            self.assertEqual(status, 200)
            self.assertIn('Ảnh chờ kiểm duyệt', page)
            self.assertIn('Take và phụ đề shot', page)
            self.assertEqual(self.owner.post(base + '/manage/review-image', item_id=self.item_id, action='approve')[0], 200)
            self.assertIn(('film_review_import_image', {'itemId': self.item_id, 'action': 'approve'}), calls)
            count = len([name for name, _ in calls if name == 'film_review_import_image'])
            self.assertEqual(self.owner.post(base + '/manage/review-image', item_id='55555555-5555-5555-5555-555555555555', action='approve')[0], 400)
            self.assertEqual(len([name for name, _ in calls if name == 'film_review_import_image']), count)
            self.assertEqual(self.owner.post(base + '/manage/review-take', take_id=self.take_id, action='approve')[0], 200)
            self.assertIn(('film_review_take', {'takeId': self.take_id, 'action': 'approve'}), calls)

    def test_episode_review_shows_work_before_approval(self):
        episode_id = '66666666-6666-6666-6666-666666666666'
        foreign_id = '77777777-7777-7777-7777-777777777777'
        calls = []
        def fake_tool(_store, _owner, _company, name, args=None):
            calls.append((name, args or {}))
            if name == 'film_get_project':
                return {'id': self.project_id, 'episodes': [{'id': episode_id, 'number': 1, 'title': 'Mở đầu'}]}
            if name == 'film_get_episode_work':
                return {'id': episode_id, 'scenes': [{'title': 'Bến tàu', 'shots': [{'content': {'dialogue': 'Xin chào'}}]}]}
            if name == 'film_approve_episode_script':
                return {'status': 'APPROVED'}
            if name == 'film_get_account':
                return {'memberships': []}
            if name in ('film_list_jobs', 'film_get_import_status', 'film_get_project_takes'):
                return []
            raise AssertionError(name)
        base = f'/companies/{self.company_id}/film'
        with patch('ai_neo.film_mcp.list_projects', return_value=[{'id': self.project_id, 'name': 'Phim'}]), \
             patch('ai_neo.film_mcp.tool_data', side_effect=fake_tool):
            status, page, _ = self.owner.request(base + '/episodes/' + episode_id)
            self.assertEqual(status, 200)
            self.assertIn('Bến tàu', page)
            self.assertIn('Xin chào', page)
            self.assertEqual(self.owner.request(base + '/episodes/' + foreign_id)[0], 404)
            self.assertEqual(self.owner.post(base + '/manage/approve-episode', episode_id=episode_id)[0], 200)
            self.assertIn(('film_approve_episode_script', {'episodeId': episode_id}), calls)

    def test_media_exports_require_ownership_and_preserve_video_ranges(self):
        base = f'/companies/{self.company_id}/film'
        calls = []
        content = b'\x00\xff\x01\xfe'

        def fake_tool(_store, _owner, _company, name, args=None):
            calls.append((name, args))
            if name == 'film_get_script_transfer':
                return {'projectId': self.project_id, 'title': 'Bến tàu'}
            if name == 'film_get_import_status':
                return [{'items': [{'id': self.item_id}]}]
            if name == 'film_get_image_preview':
                return {'base64': base64.b64encode(content).decode(), 'mimeType': 'image/png'}
            if name == 'film_get_project_takes':
                return [{'id': self.take_id}]
            if name == 'film_get_take_video_chunk':
                return {'base64': base64.b64encode(content).decode(), 'total': 100}
            raise AssertionError(name)

        paths = [base + '/script.json', base + f'/imports/{self.item_id}/preview.webp',
                 base + f'/takes/{self.take_id}.mp4']
        outsider = self.visitor('media-outsider@example.test')
        with patch('ai_neo.film_mcp.tool_data', side_effect=fake_tool):
            for path in paths:
                with self.subTest(path=path):
                    self.assertEqual(outsider.request(path)[0], 404)
                    self.assertTrue(Browser(self.base).request(path)[2].endswith('/login'))
            self.assertFalse(calls)
            status, body, _ = self.owner.request(paths[0])
            self.assertEqual(status, 200)
            self.assertEqual(json.loads(body)['title'], 'Bến tàu')
            with self.owner.opener.open(self.base + paths[1], timeout=5) as response:
                self.assertEqual(response.headers['Content-Type'], 'image/png')
                self.assertEqual(response.read(), content)
            request = Request(self.base + paths[2], headers={'Range': 'bytes=4-7'})
            with self.owner.opener.open(request, timeout=5) as response:
                self.assertEqual(response.status, 206)
                self.assertEqual(response.headers['Content-Range'], 'bytes 4-7/100')
                self.assertEqual(response.headers['Cache-Control'], 'private, no-store')
                self.assertEqual(response.read(), content)
            self.assertEqual(calls[-1], ('film_get_take_video_chunk',
                                        {'takeId': self.take_id, 'offset': 4, 'length': 4}))
            chunk_count = sum(name == 'film_get_take_video_chunk' for name, _ in calls)
            request = Request(self.base + paths[2], headers={'Range': 'bytes=8-3'})
            with self.assertRaises(HTTPError) as error:
                self.owner.opener.open(request, timeout=5)
            self.assertEqual(error.exception.code, 400)
            error.exception.close()
            self.assertEqual(self.owner.request(base + f'/takes/{self.item_id}.mp4')[0], 404)
            self.assertEqual(sum(name == 'film_get_take_video_chunk' for name, _ in calls), chunk_count)

    def test_script_preview_escapes_content_and_import_requires_confirmation_and_csrf(self):
        base = f'/companies/{self.company_id}/film'
        document = json.dumps({'title': '</textarea><script>unsafe()</script>', 'baseRevision': 'a' * 64})
        calls = []

        def fake_tool(_store, _owner, _company, name, args=None):
            calls.append((name, args))
            if name == 'film_preview_episode_import':
                return {'summary': '<script>unsafe()</script>'}
            if name == 'film_get_account':
                return {'memberships': []}
            if name == 'film_get_project':
                return {'id': self.project_id, 'name': 'Phim', 'episodes': []}
            if name in ('film_list_jobs', 'film_get_import_status', 'film_get_project_takes'):
                return []
            if name == 'film_import_episodes':
                return {'imported': True}
            raise AssertionError(name)

        with patch('ai_neo.film_mcp.tool_data', side_effect=fake_tool), \
             patch('ai_neo.film_mcp.list_projects', return_value=[]):
            self.assertEqual(self.owner.request(base + '/manage/preview-script',
                                               {'document': document, 'mode': 'merge'})[0], 403)
            self.assertFalse(calls)
            status, page, _ = self.owner.post(base + '/manage/preview-script', document=document, mode='merge')
            self.assertEqual(status, 200)
            self.assertIn('Áp dụng bản đã xem trước', page)
            self.assertIn('&lt;script&gt;', page)
            self.assertNotIn('<script>unsafe()', page)
            self.assertEqual([name for name, _ in calls], ['film_preview_episode_import'])
            self.assertEqual(self.owner.post(base + '/manage/import-script', document=document, mode='merge')[0], 200)
            imported = [args for name, args in calls if name == 'film_import_episodes']
            self.assertEqual(imported, [{'projectId': self.project_id, 'document': json.loads(document),
                                        'mode': 'merge', 'autoMapAssets': True}])

    def test_job_review_page_never_approves_or_exposes_another_project(self):
        base = f'/companies/{self.company_id}/film'
        context = {'projectId': self.project_id, 'status': 'READY', 'workflow': 'film_plan',
                   'text': '<script>unsafe()</script>'}
        with patch('ai_neo.film_mcp.tool_data', return_value=context) as api:
            status, page, _ = self.owner.request(base + '/jobs/' + self.item_id)
            self.assertEqual(status, 200)
            self.assertIn('Duyệt', page)
            self.assertIn('Từ chối', page)
            self.assertIn('&lt;script&gt;', page)
            self.assertNotIn('<script>unsafe()', page)
            self.assertEqual(api.call_count, 1)
            self.assertEqual(api.call_args.args[3], 'film_get_review_context')
            context['projectId'] = 'another-project'
            self.assertEqual(self.owner.request(base + '/jobs/' + self.item_id)[0], 404)
            self.assertEqual(self.owner.post(base + '/manage/review-job', job_id=self.item_id, action='approve')[0], 400)
            self.assertTrue(all(call.args[3] == 'film_get_review_context' for call in api.call_args_list))

