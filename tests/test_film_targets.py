from unittest.mock import patch

from ai_neo.film_sync.worker import film_sync_once
from ai_neo.film_sync.targets import automatic_target, target_selection
from ai_neo.film_sync.targets import video_request
from ai_neo.film_sync.protocol import FilmWait
from ai_neo.store import NotFound
from support.film_sync import FilmSyncCase


class FilmTargetTests(FilmSyncCase):
    def test_video_target_requires_paid_confirmation_and_mini_limits(self):
        self.initialize_project()
        job = self.jobs()['takes']
        with self.assertRaisesRegex(ValueError, 'Xác nhận lượt tạo video'):
            self.store.save_film_target(self.owner, self.company, job['id'], job['input_revision'], 'shot1')
        with self.assertRaisesRegex(ValueError, '4–15 giây'):
            video_request({'model':'dreamina-seedance-2-0-mini-260615', 'duration':'16'})

    def test_missing_targets_explain_the_specific_prerequisite(self):
        cases = (
            ('characters', {'configured': False, 'entries': [{'code': 'C01'}]}, 'chưa thiết lập'),
            ('characters', {'configured': True, 'entries': [{'code': 'B01'}]}, 'chưa có nhân vật'),
            ('takes', {'id': 'remote-plan', 'episodes': []}, 'chưa có shot'),
            ('master', {'projectId': 'remote-plan', 'versions': [{'id': 'draft', 'status': 'DRAFT'}]}, 'timeline đã duyệt'),
        )
        for node, response, message in cases:
            with self.subTest(node=node, response=response):
                result = target_selection(lambda name, args: response, 'remote-plan', node)
                self.assertEqual(result.choices, [])
                self.assertIn(message, result.missing)

    def test_unique_character_target_is_selected_from_linked_project(self):
        project = self.initialize_project()
        job = self.ready_media('characters', select_target=False)
        film_sync_once(self.store)
        self.assertEqual(self.calls[-1][1]['input']['filmTarget'], {'catalogCode':'C01'})
        self.assertEqual(self.calls[-1][1]['projectId'], project)
        with self.assertRaisesRegex(ValueError, 'Lượt media'):
            self.store.save_film_target(self.owner, self.company, job['id'], job['input_revision'], 'C01')

    def test_auto_shot_uses_scoped_episode_and_shot_and_requires_paid_confirmation(self):
        project = self.initialize_project()
        job = self.ready_media('takes', select_target=False)
        with self.store.connect() as c:
            row = c.execute("SELECT id,payload FROM studio_film_operations WHERE job_id=? AND kind='media'", (job['id'],)).fetchone()
            import json
            payload = json.loads(row['payload'])
            payload['packet'].update(episode='1', shot='1')
            c.execute('UPDATE studio_film_operations SET payload=? WHERE id=?', (json.dumps(payload),row['id']))
        film_sync_once(self.store)
        self.assertEqual(self.media_op(job)['status'], 'waiting_review')
        _, target = self.store.film_target_job(self.owner, self.company, job['id'])
        self.assertEqual(target['shotId'], 'shot1')
        self.assertFalse(target['paidConfirmed'])
        self.assertFalse(any(n == 'film_generate_shot_seedance_mini' for n, _ in self.calls))
        self.assertEqual(target['label'], 'Tập 1 · S1')
        self.assertEqual(project, 'remote-' + self.plan)
        self.store.save_film_target(self.owner, self.company, job['id'], job['input_revision'],
                                    target['shotId'], {'confirm_paid': '1'})
        film_sync_once(self.store)
        self.assertEqual(sum(n == 'film_generate_shot_seedance_mini' for n, _ in self.calls), 1)

    def test_ambiguous_or_foreign_project_never_guesses_shot(self):
        def read(name, args):
            if name == 'film_get_project':
                return {'id': 'p', 'episodes': [{'id': 'e', 'number': 1}]}
            if name == 'film_get_episode_work':
                return {'projectId': 'p', 'scenes': [{'shots': [{'id':'a','stableId':'S01'}, {'id':'b','stableId':'shot_01'}]}]}
            raise AssertionError(name)
        with self.assertRaisesRegex(FilmWait, '2 shot'):
            automatic_target(read, 'p', 'takes', {'episode':'1','shot':'1'})
        with self.assertRaises(ValueError):
            automatic_target(read, 'another', 'takes', {'episode':'1','shot':'1'})

    def test_auto_render_selects_latest_approved_version_only(self):
        versions = [{'id':'old','status':'APPROVED','versionNo':1},
                    {'id':'new','status':'APPROVED','versionNo':2},
                    {'id':'draft','status':'DRAFT','versionNo':3}]
        self.assertEqual(automatic_target(lambda name,args: {'projectId':'p','versions':versions}, 'p', 'master', {}),
                         {'timelineVersionId':'new'})


    def test_target_ownership_and_revision_are_checked(self):
        self.initialize_project()
        job = self.jobs()['characters']
        other = self.store.register('outsider@target.test', 'a long password')
        with self.assertRaises(NotFound):
            self.store.save_film_target(other, self.company, job['id'], 1, 'C01')
        with self.assertRaisesRegex(ValueError, 'Phiên bản'):
            self.store.save_film_target(self.owner, self.company, job['id'], 99, 'C01')
        with self.assertRaisesRegex(ValueError, 'Đích không'):
            self.store.save_film_target(self.owner, self.company, job['id'], job['input_revision'], 'C99')
        self.store.save_film_target(self.owner, self.company, job['id'], job['input_revision'], 'C01')
        with self.store.connect() as c:
            c.execute('UPDATE workflow_jobs SET input_revision=input_revision+1 WHERE id=?', (job['id'],))
            new = c.execute('SELECT * FROM workflow_jobs WHERE id=?', (job['id'],)).fetchone()
            packet, _ = self.store.studio_job_context(c, new)
        self.assertNotIn('filmTarget', packet)


    def test_only_approved_timeline_and_same_project_shot_can_be_used(self):
        self.initialize_project()
        job = self.jobs()['master']
        with self.assertRaises(ValueError):
            self.store.save_film_target(self.owner, self.company, job['id'], job['input_revision'], 'draft1')
        job = self.ready_media('takes')
        def wrong_project(store, owner, company, name, args):
            if name == 'film_get_shot_work':
                return {'structuredContent':dict(scene=dict(episode=dict(projectId='foreign')))}
            return self.remote(store, owner, company, name, args)
        with patch('ai_neo.film_mcp.call_tool', side_effect=wrong_project):
            film_sync_once(self.store)
        self.assertEqual(self.media_op(job)['status'], 'error')
        self.assertFalse(any(n == 'film_create_video' for n, _ in self.calls))


    def test_render_sends_the_selected_approved_timeline(self):
        self.initialize_project()
        job = self.ready_media('master')
        film_sync_once(self.store)
        self.assertEqual(self.calls[-1][0], 'film_render_project')
        self.assertEqual(self.calls[-1][1]['input']['filmTarget'], {'timelineVersionId': 'timeline1'})
        self.assertEqual(self.media_op(job)['status'], 'polling')
