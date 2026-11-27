"""Catalog recovery through the durable worker; all model/MCP calls are fake."""
import json
from unittest.mock import patch

from ai_neo.film_sync.worker import film_sync_once
from ai_neo.film_sync.catalog_document import catalog_document, quote_options
from support.film_sync import FilmSyncCase, PNG


class FilmCatalogTests(FilmSyncCase):
    def setUp(self):
        super().setUp()
        self.catalog_status = 'READY'
        self.document = ''
        self.catalog_entries = [dict(code='B01',name='Núi tuyết'),dict(code='P01',name='Thanh kiếm')]
        self.context_overrides = {}
        self.lose_submit = self.lose_approve = False
        self.qc = dict(approved=True,feedback='Đủ bối cảnh và đạo cụ, khớp đầu vào đã duyệt.')
        for name, fields in {
            'film_submit_image_prompt_catalog':'projectId text idempotencyKey',
            'film_get_review_context':'jobId',
            'film_review_generated_content':'jobId action',
        }.items():
            self.advertised.append(dict(name=name,inputSchema=dict(type='object',properties={f:{} for f in fields.split()},required=fields.split())))
        self.job = self.prepare_scenery()
        with self.store.connect() as c:
            c.execute("UPDATE workflow_jobs SET review_override='auto' WHERE id=?", (self.job['id'],))
        self.provider = patch('ai_neo.workers.transport.request_json',side_effect=self.model_response).start()

    def remote(self, store, owner, company, name, args):
        if name not in ('film_get_image_prompt_catalog','film_submit_image_prompt_catalog','film_get_review_context','film_review_generated_content'):
            return super().remote(store,owner,company,name,args)
        self.calls.append((name,args))
        if name == 'film_get_image_prompt_catalog':
            data = dict(revision=1,entries=self.catalog_entries) if self.catalog_status=='APPROVED' else dict(configured=False)
        elif name == 'film_submit_image_prompt_catalog':
            self.document = args['text']
            if self.lose_submit:
                self.lose_submit = False
                raise TimeoutError('lost catalog receipt')
            data = dict(jobId='catalog-draft',status='READY')
        elif name == 'film_get_review_context':
            data = dict(id='catalog-draft',projectId='remote-'+self.plan,workflow='image_prompt_catalog',
                        status=self.catalog_status,input=dict(baseRevision=0),result=dict(text=self.document)) | self.context_overrides
        else:
            self.catalog_status = 'APPROVED'
            if self.lose_approve:
                self.lose_approve = False
                raise TimeoutError('lost review receipt')
            data = dict(status='APPROVED')
        return {'structuredContent':data}

    def model_response(self,url,payload,*args,**kwargs):
        if url.endswith('/images/generations'):
            return {'data':[{'b64_json':PNG}]}
        data = json.loads(payload['messages'][-1]['content'])
        if 'document' in data:
            answer = self.qc
        else:
            source = data['inputs'][0]
            answer = dict(style='Điện ảnh chân thực',entries=[dict(kind=k,name=n,prompt=p,
                source_job_id=source['id'],source_quote=source['result_text']) for k,n,p in (
                ('B','Núi tuyết','Ngọn núi tuyết rộng, không có người.'),('P','Thanh kiếm','Thanh kiếm samurai riêng biệt trên nền trắng.'))])
        return dict(id='receipt',choices=[dict(message=dict(content=json.dumps(answer)),finish_reason='stop')],
                    usage=dict(prompt_tokens=20,completion_tokens=40,total_tokens=60))

    def resume(self):
        with self.store.connect() as c:
            c.execute('UPDATE studio_film_operations SET next_at=0 WHERE job_id=?',(self.job['id'],))
        film_sync_once(self.store)

    def images(self):
        return [c for c in self.provider.call_args_list if c.args[0].endswith('/images/generations')]

    def test_auto_manager_prepares_checks_approves_then_generates_png_and_records_usage(self):
        film_sync_once(self.store)
        op=self.media_op(self.job)
        self.assertEqual(op['status'],'succeeded',op['error_text'])
        self.assertEqual(len(self.images()),2)
        self.assertEqual(self.jobs()['environment']['status'],'review')  # images still reviewed separately
        self.assertEqual(self.store.catalog_work(self.owner,self.company,self.job['id'])['state'],'approved')
        names=[n for n,_ in self.calls]
        self.assertLess(names.index('film_review_generated_content'),names.index('film_begin_png_upload'))
        with self.store.connect() as c:
            purposes=[r[0] for r in c.execute('SELECT purpose FROM studio_requests WHERE job_id=?',(self.job['id'],))]
        self.assertEqual(len(purposes),2)
        self.assertIn('catalog:prepare',purposes)
        self.assertTrue(any(p.startswith('catalog:qc:') for p in purposes))

    def test_manual_preview_and_owner_decision_resume_without_second_preparation(self):
        with self.store.connect() as c:
            c.execute("UPDATE workflow_jobs SET review_override='manual' WHERE id=?",(self.job['id'],))
        film_sync_once(self.store)
        draft=self.store.catalog_work(self.owner,self.company,self.job['id'])
        self.assertEqual(draft['state'],'review')
        self.assertEqual(self.images(),[])
        self.assertFalse(any(n=='film_review_generated_content' for n,_ in self.calls))
        with self.assertRaises(ValueError):
            self.store.decide_catalog(self.owner,self.company,self.job['id'],1,'stale','approve')
        self.store.decide_catalog(self.owner,self.company,self.job['id'],1,draft['digest'],'approve')
        film_sync_once(self.store)
        self.assertEqual(len(self.images()),2)
        self.assertEqual(self.provider.call_count,3)  # one text, two images, explicit user approval

    def test_future_auto_does_not_approve_an_existing_manual_catalog(self):
        with self.store.connect() as c:
            c.execute("UPDATE workflow_jobs SET review_override='inherit' WHERE id=?",(self.job['id'],))
        self.store.set_studio_policy(self.owner,self.company,'project-A','manual')
        film_sync_once(self.store)
        self.assertEqual(self.store.catalog_work(self.owner,self.company,self.job['id'])['state'],'review')
        self.store.set_future_project_review(self.owner,self.company,self.job['id'],1,'auto')
        self.assertEqual(self.store.catalog_work(self.owner,self.company,self.job['id'])['reviewer'],'user')
        self.resume()
        self.assertEqual(self.media_op(self.job)['status'],'waiting_review')
        self.assertFalse(any(name=='film_review_generated_content' for name,_ in self.calls))
        self.assertEqual(self.images(),[])

    def test_qc_failure_waits_without_images_and_keeps_feedback(self):
        self.qc=dict(approved=False,feedback='Đạo cụ chưa khớp kịch bản đã chốt.')
        film_sync_once(self.store)
        self.assertEqual(self.media_op(self.job)['status'],'waiting_review')
        self.assertEqual(self.images(),[])
        draft=self.store.catalog_work(self.owner,self.company,self.job['id'])
        self.assertEqual(draft['state'],'needs_user')
        self.resume()
        self.assertEqual(self.provider.call_count,2)
        self.assertEqual(self.images(),[])

    def test_wrong_project_or_revision_never_approved(self):
        self.context_overrides=dict(projectId='wrong-project',input=dict(baseRevision=4))
        film_sync_once(self.store)
        self.assertEqual(self.media_op(self.job)['status'],'waiting_review')
        self.assertFalse(any(n=='film_review_generated_content' for n,_ in self.calls))
        self.assertEqual(self.images(),[])

    def test_submit_timeout_reuses_exact_key_document_and_cached_text(self):
        self.lose_submit=True
        film_sync_once(self.store)
        self.assertEqual(self.media_op(self.job)['status'],'waiting_review')
        self.assertEqual(self.images(),[])
        self.resume()
        submitted=[a for n,a in self.calls if n=='film_submit_image_prompt_catalog']
        self.assertEqual(len(submitted),2)
        self.assertEqual(submitted[0],submitted[1])
        self.assertEqual(self.provider.call_count,4)
        self.assertEqual(self.media_op(self.job)['status'],'succeeded')

    def test_approve_timeout_reads_receipt_before_images_and_never_approves_twice(self):
        self.lose_approve=True
        film_sync_once(self.store)
        self.assertEqual(self.images(),[])
        self.resume()
        self.assertEqual(sum(n=='film_review_generated_content' for n,_ in self.calls),1)
        self.assertEqual(len(self.images()),2)

    def test_crashed_catalog_worker_recovers_durable_receipt(self):
        self.lose_approve=True
        film_sync_once(self.store)
        with self.store.connect() as c:
            c.execute("UPDATE studio_film_operations SET status='running',next_at=0 WHERE job_id=?",(self.job['id'],))
        film_sync_once(self.store)
        self.assertEqual(self.media_op(self.job)['status'],'succeeded')
        self.assertEqual(len(self.images()),2)

    def test_image_budget_zero_prevents_png_after_catalog(self):
        with self.store.connect() as c:
            c.execute("UPDATE studio_plans SET budgets=json_set(budgets,'$.image',0) WHERE id=?",(self.plan,))
        film_sync_once(self.store)
        self.assertEqual(self.images(),[])
        self.assertIn('Ngân sách media',self.media_op(self.job)['error_text'])
        self.assertEqual(self.media_op(self.job)['status'],'waiting_review')

    def test_uncertain_text_billing_blocks_crash_recovery(self):
        self.lose_approve=True
        film_sync_once(self.store)
        with self.store.connect() as c:
            c.execute("UPDATE studio_film_operations SET status='running',next_at=0 WHERE job_id=?",(self.job['id'],))
            c.execute("UPDATE studio_requests SET status='uncertain' WHERE job_id=?",(self.job['id'],))
        film_sync_once(self.store)
        self.assertEqual(self.media_op(self.job)['status'],'uncertain')
        self.assertEqual(self.images(),[])
        self.assertEqual(self.provider.call_count,2)

    def test_existing_catalog_without_bp_is_never_overwritten(self):
        self.catalog_status='APPROVED'
        self.catalog_entries=[dict(code='C01',name='Kenji')]
        film_sync_once(self.store)
        self.provider.assert_not_called()
        self.assertFalse(any(n=='film_submit_image_prompt_catalog' for n,_ in self.calls))
        self.assertIn('giữ nguyên',self.media_op(self.job)['error_text'])

    def test_unavailable_review_tool_stops_before_qc_and_images(self):
        self.advertised=[t for t in self.advertised if t['name']!='film_review_generated_content']
        film_sync_once(self.store)
        self.assertEqual(self.media_op(self.job)['status'],'waiting_capability')
        self.assertEqual(self.provider.call_count,1)
        self.assertEqual(self.images(),[])

    def test_invalid_source_quote_or_references_cannot_create_catalog(self):
        source=dict(id='input',result_text='Trên ngọn núi tuyết.')
        item=dict(kind='B',name='Núi',prompt='Núi tuyết không người.',source_job_id='input',source_quote='ngọn núi tuyết')
        document,entries=catalog_document(dict(style='Điện ảnh',entries=[item]),[source],'Film')
        self.assertIn('B01 | Núi',document)
        for extra in (dict(source_quote='Bịa đầu vào'),dict(source_job_id=[]),dict(prompt='Dùng C01'),dict(kind='C')):
            with self.subTest(extra=extra),self.assertRaises(ValueError):
                catalog_document(dict(style='Điện ảnh',entries=[item|extra]),[source],'Film')

    def test_quote_id_resolves_exact_approved_text_and_rejects_other_sources(self):
        sources = [dict(id='story', result_text=json.dumps({'output':'**Bối cảnh:** Bến cảng lúc hoàng hôn.\n- Đạo cụ: đèn dầu.'}, ensure_ascii=False)),
                   dict(id='other', result_text='Một khu rừng xanh.')]
        options = quote_options(sources)
        item = dict(kind='B', name='Bến cảng', prompt='Bến cảng vắng lúc hoàng hôn.',
                    source_job_id='story', source_quote_id=options[0]['id'])
        _, entries = catalog_document(dict(style='Điện ảnh', entries=[item]), sources, 'Film')
        self.assertEqual(entries[0]['source_quote'], '**Bối cảnh:** Bến cảng lúc hoàng hôn.')
        for change in ({'source_quote_id': 'Q999'}, {'source_job_id': 'other'}, {'source_quote_id': options[-1]['id']}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                catalog_document(dict(style='Điện ảnh', entries=[item | change]), sources, 'Film')

    def test_quote_is_checked_against_decoded_approved_handoff(self):
        approved = '**Bối cảnh:** 1900s Meiji era, dense forest beneath Mount Fuji.\n- Một cây cầu gỗ.'
        source = dict(id='story', result_text=json.dumps({'output':approved},ensure_ascii=False))
        item = dict(kind='B',name='Forest',prompt='Misty forest.',source_job_id='story',
                    source_quote='Bối cảnh: 1900s Meiji era, dense forest beneath Mount Fuji.')
        _, entries = catalog_document(dict(style='Điện ảnh',entries=[item]),[source],'Film')
        self.assertIn(entries[0]['source_quote'], approved)
        self.assertIn('1900s Meiji era', entries[0]['source_quote'])
        with self.assertRaises(ValueError):
            catalog_document(dict(style='Điện ảnh',entries=[item|{'source_quote':'Bối cảnh: 2000s Meiji era, dense forest beneath Mount Fuji.'}]),[source],'Film')
