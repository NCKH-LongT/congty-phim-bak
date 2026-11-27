import base64
import json
from unittest.mock import patch

from ai_neo.film_sync.worker import film_sync_once
from ai_neo.store import Store
from support.film_sync import FilmSyncCase, TOOLS, PNG


class FilmMediaSyncTests(FilmSyncCase):
    def test_characters_use_seedream_then_manual_review_and_do_not_use_gemini(self):
        project = self.initialize_project()
        job = self.ready_media('characters')
        with patch('ai_neo.workers.transport.request_json') as model:
            film_sync_once(self.store)
            model.assert_not_called()
        name,args = self.calls[-1]
        self.assertEqual((name,args['provider']),('film_generate_character_images','seedream'))
        self.poll_result = dict(projectId=project,jobId='remote-job-'+job['id'],provider='seedream',status='succeeded',actualCostUsd=.08,
            files=[dict(url='https://media.test/C01.png',kind='png',asset_id='C01',version='1')])
        with self.store.connect() as c:
            c.execute('UPDATE studio_film_operations SET next_at=0 WHERE job_id=?',(job['id'],))
        film_sync_once(self.store)
        self.assertEqual(self.jobs()['characters']['status'],'review')
        self.assertEqual(self.jobs()['package']['status'],'blocked')
        self.assertEqual(sum(n=='film_generate_character_images' for n,_ in self.calls),1)


    def test_video_receipt_has_real_preview_and_manual_review(self):
        project = self.initialize_project()
        self.store.set_studio_policy(self.owner,self.company,'project-A','auto')
        job = self.ready_media('takes')
        film_sync_once(self.store)
        names = [name for name, _ in self.calls]
        self.assertLess(names.index('film_prepare_shot_seedance_mini'), names.index('film_generate_shot_seedance_mini'))
        sent = next(args for name, args in self.calls if name == 'film_generate_shot_seedance_mini')
        self.assertEqual(sent['projectId'], project)
        self.assertEqual(sent['shotId'], 'shot1')
        self.assertEqual(sent['imageVersionIds'], ['approved-image'])
        self.assertEqual(sent['expectedScriptVersionId'], 'approved-script')
        self.assertEqual(sent['prompt'], 'Camera follows the approved scene')
        self.poll_result = dict(projectId=project,jobId='remote-job-'+job['id'],status='succeeded',actual_duration=6,
            files=[dict(url='https://media.test/take.mp4',kind='mp4',asset_id='take1',version='1')])
        with self.store.connect() as c:
            c.execute('UPDATE studio_film_operations SET next_at=0 WHERE job_id=?',(job['id'],))
        film_sync_once(self.store)
        job = self.jobs()['takes']
        self.assertEqual((job['status'],job['review_snapshot']),('review','manual'))
        from ai_neo.views.workflow import result_block
        self.assertIn('<video controls',result_block(job['result_text']))
        self.assertEqual(self.jobs()['edit']['status'],'blocked')


    def test_scenery_uses_department_image_key_budget_and_uploads_real_png(self):
        job = self.prepare_scenery()
        with patch('ai_neo.workers.transport.request_json',return_value={'data':[{'b64_json':PNG}]}) as provider:
            film_sync_once(self.store)
        self.assertEqual(provider.call_count,2)
        for call in provider.call_args_list:
            self.assertEqual(call.args[0],'https://image.test/v1/images/generations')
            self.assertEqual(call.args[1]['model'],'image-model')
            self.assertEqual(call.args[2],'image-private-key')
        self.assertEqual(self.jobs()['environment']['status'],'review')
        self.assertEqual(len(self.store.asset_versions(self.owner,self.company,job['id'])),2)
        self.assertNotIn('image-private-key',self.media_op(job)['result_json'])

    def test_explicit_future_auto_approves_verified_worker_media(self):
        initial=self.jobs()['environment']
        self.store.set_future_project_review(self.owner,self.company,initial['id'],1,'auto')
        job=self.prepare_scenery()
        with patch('ai_neo.workers.transport.request_json',return_value={'data':[{'b64_json':PNG}]}) as provider:
            film_sync_once(self.store)
        self.assertEqual(provider.call_count,2)
        self.assertEqual(self.jobs()['environment']['status'],'done')
        _,runs=self.store.workflow_job(self.owner,self.company,job['id'])
        self.assertEqual(runs[-1]['review_decision'],'auto_passed')
        self.assertTrue(any(op['kind']=='sync_review' and op['job_id']==job['id'] for op in self.store.film_operations(self.owner,self.company)))

    def test_future_auto_keeps_manually_supplied_files_for_review(self):
        job=self.jobs()['environment']
        self.store.set_future_project_review(self.owner,self.company,job['id'],1,'auto')
        with self.store.connect() as c:
            c.execute("UPDATE workflow_jobs SET status='waiting_tool' WHERE id=?",(job['id'],))
        manifest={'provider_job_id':'manual-receipt','files':[dict(url='https://media.test/B01.png',kind='png',asset_id='B01',version='1')]}
        self.store.supply_studio_evidence(self.owner,self.company,job['id'],1,manifest)
        self.assertEqual(self.jobs()['environment']['status'],'review')

    def test_enabling_future_auto_does_not_approve_a_queued_media_operation(self):
        job=self.prepare_scenery()
        self.store.set_future_project_review(self.owner,self.company,job['id'],1,'auto')
        with patch('ai_neo.workers.transport.request_json',return_value={'data':[{'b64_json':PNG}]}):
            film_sync_once(self.store)
        self.assertEqual(self.jobs()['environment']['status'],'review')
        _,runs=self.store.workflow_job(self.owner,self.company,job['id'])
        self.assertEqual(runs[-1]['review_decision'],'pending')


    def test_video_budget_zero_or_missing_capability_never_calls_generation(self):
        self.initialize_project()
        job = self.ready_media('takes')
        with self.store.connect() as c:
            c.execute("UPDATE studio_plans SET budgets=json_set(budgets,'$.video',0) WHERE id=?",(self.plan,))
        film_sync_once(self.store)
        self.assertEqual(self.media_op(job)['status'],'waiting_review')
        self.assertFalse(any(n=='film_generate_shot_seedance_mini' for n,_ in self.calls))


    def test_remote_job_polls_at_full_user_quota_and_failure_is_terminal(self):
        project = self.initialize_project()
        job = self.ready_media('takes')
        with self.store.connect() as c:
            c.execute("UPDATE users SET role='user',worker_limit=1,job_limit=1 WHERE id=?",(self.owner,))
        film_sync_once(self.store)
        self.assertEqual(self.store.user_resources(self.owner)['active_jobs'],1)
        self.poll_result = dict(projectId=project,jobId='remote-job-'+job['id'],status='failed',error='provider rejected',actualCostUsd=0)
        with self.store.connect() as c:
            c.execute('UPDATE studio_film_operations SET next_at=0 WHERE job_id=?',(job['id'],))
        film_sync_once(self.store)
        self.assertEqual(self.media_op(job)['status'],'error')
        self.assertEqual(self.media_op(job)['actual_usd'],0)
        self.assertEqual(self.store.user_resources(self.owner)['active_jobs'],0)
        self.store.enable_film_sync(self.owner,self.company,self.plan)
        film_sync_once(self.store)
        self.assertEqual(sum(n=='film_generate_shot_seedance_mini' for n,_ in self.calls),1)

    def test_video_waits_for_approved_shot_images_before_paid_mcp(self):
        self.initialize_project()
        job = self.ready_media('takes')
        original = self.remote
        def missing(store, owner, company, name, args):
            if name == 'film_prepare_shot_seedance_mini':
                return {'structuredContent': dict(projectId=args['projectId'], shotId=args['shotId'],
                    providerModel='dreamina-seedance-2-0-mini-260615', scriptVersionId='approved-script',
                    prompt='Motion', submissionImageIds=[], availableImageIds=[],
                    missingPrerequisites=['ảnh đã duyệt trong dự án'], providerConfigured=True, paidEnabled=True)}
            return original(store, owner, company, name, args)
        with patch('ai_neo.film_mcp.call_tool', side_effect=missing):
            film_sync_once(self.store)
        self.assertEqual(self.media_op(job)['status'], 'waiting_review')
        self.assertEqual(self.media_op(job)['request_sent'], 0)
        self.assertFalse(any(name == 'film_generate_shot_seedance_mini' for name, _ in self.calls))


    def test_specific_gateway_wait_reason_reaches_job_mail_without_spending_reservation(self):
        project = self.initialize_project()
        job = self.ready_media('characters')
        reason = 'Cần hạn mức USD được thực thi ở provider trước khi tạo ảnh có phí.'
        def waiting(store, owner, company, name, args):
            if name == 'film_generate_character_images':
                return {'structuredContent':dict(projectId=project, status='waiting_review', error=reason)}
            return self.remote(store, owner, company, name, args)
        with patch('ai_neo.film_mcp.call_tool', side_effect=waiting):
            film_sync_once(self.store)
        op = self.media_op(job)
        self.assertEqual(op['error_text'], reason)
        self.assertEqual(op['request_sent'], 0)
        self.assertIsNone(op['reserved_usd'])
        self.assertEqual(self.jobs()['characters']['error_text'], reason)
        self.assertTrue(any(reason in m['body'] for m in self.store.office_mailbox(self.owner, self.company)))


    def test_large_png_chunks_and_finish_timeout_resume_without_regeneration(self):
        import hashlib
        import struct
        import zlib
        job = self.prepare_scenery()
        original = base64.b64decode(PNG)
        data = b'Description\0' + b'x' * (2 * 1048576)
        chunk = b'tEXt' + data
        content = original[:-12] + struct.pack('>I', len(data)) + chunk + struct.pack('>I', zlib.crc32(chunk)) + original[-12:]
        encoded = base64.b64encode(content).decode()
        failed = False
        def timeout_after_finish(store, owner, company, name, args):
            nonlocal failed
            result = self.remote(store, owner, company, name, args)
            if name == 'film_finish_png_upload' and not failed:
                failed = True
                raise TimeoutError('lost finish response')
            return result
        with patch('ai_neo.workers.transport.request_json', return_value={'data':[{'b64_json':encoded}]}) as provider:
            with patch('ai_neo.film_mcp.call_tool', side_effect=timeout_after_finish):
                film_sync_once(self.store)
            self.assertEqual(provider.call_count, 1)
            self.assertEqual(self.media_op(job)['status'], 'waiting_connection')
            self.store = Store(self.store.path)
            with self.store.connect() as c:
                c.execute('UPDATE studio_film_operations SET next_at=0 WHERE job_id=?', (job['id'],))
            film_sync_once(self.store)
            self.assertEqual(provider.call_count, 2)  # B01 once, P01 once
        self.assertEqual(self.jobs()['environment']['status'], 'review')
        begins = [a for n, a in self.calls if n == 'film_begin_png_upload' and a['catalogCode'] == 'B01']
        self.assertEqual(len(begins), 2)
        self.assertEqual(begins[0], begins[1])
        self.assertEqual(begins[0]['sha256'], hashlib.sha256(content).hexdigest())
        for name, args in self.calls:
            self.assertLess(len(json.dumps(args).encode()), 300000)
            if name == 'film_append_png_chunk':
                self.assertLessEqual(len(base64.b64decode(args['base64'])), 196608)


    def test_missing_chunk_receipt_tool_stops_before_calling_image_model(self):
        job = self.prepare_scenery()
        self.advertised = [t for t in TOOLS if t['name'] != 'film_get_import_item_media']
        with patch('ai_neo.workers.transport.request_json') as provider:
            film_sync_once(self.store)
            provider.assert_not_called()
        self.assertEqual(self.media_op(job)['status'], 'waiting_capability')


    def test_expired_upload_worker_resumes_durable_png_without_new_image_call(self):
        job = self.prepare_scenery()
        def broken_upload(store, owner, company, name, args):
            if name == 'film_append_png_chunk':
                raise TimeoutError('upload disconnected')
            return self.remote(store, owner, company, name, args)
        with patch('ai_neo.workers.transport.request_json', return_value={'data':[{'b64_json':PNG}]}) as provider:
            with patch('ai_neo.film_mcp.call_tool', side_effect=broken_upload):
                film_sync_once(self.store)
            self.assertEqual(provider.call_count, 1)
            with self.store.connect() as c:
                c.execute("UPDATE studio_film_operations SET status='running',next_at=0 WHERE job_id=?", (job['id'],))
            film_sync_once(self.store)
            self.assertEqual(provider.call_count, 2)
        self.assertEqual(self.jobs()['environment']['status'], 'review')


    def test_image_provider_timeout_is_not_automatically_repeated(self):
        job = self.prepare_scenery()
        with patch('ai_neo.workers.transport.request_json', side_effect=TimeoutError('unknown result')) as provider:
            film_sync_once(self.store)
            self.assertEqual(self.media_op(job)['status'], 'uncertain')
            self.store.enable_film_sync(self.owner, self.company, self.plan)
            film_sync_once(self.store)
            self.assertEqual(provider.call_count, 1)
