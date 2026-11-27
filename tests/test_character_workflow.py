import copy
import json
from unittest.mock import patch
from ai_neo.film_sync.worker import film_sync_once
from support.film_sync import FilmSyncCase, PNG


NATIVE = {
    'film_generate_image': 'projectId provider model prompt logicalId name type confirmPaid idempotencyKey',
    'film_get_generation_job': 'projectId jobId',
    'film_get_review_context': 'jobId',
    'film_review_generated_content': 'jobId action',
    'film_get_import_status': 'projectId',
    'film_review_import_image': 'itemId action supersedeNewer',
    'film_get_generated_image_preview': 'jobId',
}


class CharacterWorkflowTests(FilmSyncCase):
    def setUp(self):
        super().setUp()
        self.advertised += [dict(name=n, inputSchema=dict(properties={k:{} for k in s.split()}, required=s.split())) for n,s in NATIVE.items()]
        self.assets, self.native_jobs, self.items = [], {}, []
        self.lost_generate = self.lost_approve = False
        self.qc = 'approve'
        self.fail_first = self.fail_all = False
        self.repair_decision = 'retry'
        self.model_calls = []
        self.project = self.initialize_project()
        self.job = self.ready_media('characters', select_target=False)
        with self.store.connect() as c:
            admin=c.execute("SELECT id FROM users WHERE role='admin'").fetchone()[0]
            self.store._credit_event(c,self.owner,'fixture:credit',10000,0,'Fixture credit')
        self.store.configure_image_price(admin,1,'','25000',True)
        patch('ai_neo.workers.transport.request_json', side_effect=self.character_model).start()

    def character_model(self, url, payload, token='', **kwargs):
        self.model_calls.append(payload)
        system = payload['messages'][0]['content']
        if 'BytePlus HTTP 400' in system:
            output = (dict(decision='retry', prompt='Kenji, nhân vật nguyên bản mặc áo giáp đỏ, toàn thân, không chữ.',
                           reason='Giữ đúng Kenji và trang phục, bỏ cách diễn đạt dễ gợi liên tưởng đến tác phẩm có bảo hộ.',
                           rights_clear=True, identity_preserved=True) if self.repair_decision == 'retry' else
                      dict(decision='needs_owner', prompt='', reason='Chưa rõ quyền sử dụng ảnh tham chiếu; cần chủ công ty xác nhận.',
                           rights_clear=False, identity_preserved=True))
        elif 'kiểm ảnh' in system:
            output = dict(decision=self.qc, feedback='Đổi áo giáp sang màu đen.' if self.qc == 'changes' else 'Ảnh đạt tiêu chí.',
                          checks=dict.fromkeys(('identity','costume','anatomy','no_text','criteria'), True))
        elif 'Sửa prompt' in system:
            data = json.loads(payload['messages'][1]['content'])
            output = dict(prompt='Kenji mặc áo giáp đen. ' + ' '.join(data['feedback']))
        else:
            output = dict(characters=[dict(code='C01', name='Kenji', prompt='Samurai Kenji, áo giáp đỏ, toàn thân, không chữ.')])
        return dict(id='text-receipt', choices=[dict(message=dict(content=json.dumps(output,ensure_ascii=False)), finish_reason='stop')],
                    usage=dict(prompt_tokens=20,completion_tokens=50,total_tokens=70))

    def test_future_project_auto_preserves_current_image_reviewer(self):
        from ai_neo.film_sync.character_store import policy
        self.store.set_studio_policy(self.owner,self.company,'project-A','auto')
        with self.store.connect() as c:
            self.assertEqual(policy(c,self.job['id'])['reviewer'],'user')
        self.store.set_future_project_review(self.owner,self.company,self.job['id'],1,'auto')
        with self.store.connect() as c:
            self.assertEqual(policy(c,self.job['id'])['reviewer'],'user')
        plan=self.store.create_studio_plan(self.owner,self.company,'Phim tiếp','Phim khác',project_id='project-A',film_sync=False)
        with self.store.connect() as c:
            future=c.execute("SELECT id FROM workflow_jobs WHERE plan_id=? AND node_key='characters'",(plan,)).fetchone()[0]
            self.assertEqual(policy(c,future)['reviewer'],'manager')
        self.tick(); self.tick()
        self.assertEqual(self.entry()['state'],'review')
        self.assertFalse(any(name.startswith('film_review_') for name,_ in self.calls))

    def remote(self, store, owner, company, name, args):
        if name not in NATIVE and name != 'film_get_asset_catalog':
            return super().remote(store, owner, company, name, args)
        self.assertEqual((owner,company), (self.owner,self.company))
        self.calls.append((name,copy.deepcopy(args)))
        project = args.get('projectId', getattr(self, 'project', 'remote-' + self.plan))
        if name == 'film_get_asset_catalog':
            data = dict(projectId=project, assets=self.assets)
        elif name == 'film_generate_image':
            jid = 'image-' + str(len(self.native_jobs)+1)
            data = dict(id=jid,projectId=project,workflow='asset_image',status='READY',input=args)
            self.native_jobs[jid] = data
            if self.lost_generate:
                raise TimeoutError('Lost generation response')
        elif name == 'film_get_generation_job':
            if self.fail_all or self.fail_first and args['jobId'] == 'image-1':
                data = dict(projectId=project,jobId=args['jobId'],provider='seedream',status='failed',
                            actualCostUsd=.019,error='BytePlus HTTP 400: The request failed because the input text may be related to copyright restrictions Request id: test-receipt')
            else:
                data = dict(projectId=project,jobId=args['jobId'],provider='seedream',status='succeeded',actualCostUsd=.02,
                            files=[dict(kind='png',url='https://media.test/'+args['jobId']+'.png',asset_id=args['jobId'],version='candidate')])
        elif name == 'film_get_generated_image_preview':
            data = dict(mimeType='image/png',base64=PNG)
        elif name == 'film_get_review_context':
            data = self.native_jobs[args['jobId']]
        elif name == 'film_get_import_status':
            data = [dict(projectId=project, items=self.items)]
        elif name == 'film_review_generated_content':
            native = self.native_jobs[args['jobId']]
            self.assertEqual(native['status'],'READY')
            native['status'] = 'REVIEW'
            self.items.append(dict(id='inbox-'+args['jobId'],type='CHARACTER',logicalId=native['input']['logicalId'],
                name=native['input']['name'],reviewStatus='PENDING',mediaState='READY',normalizedData=dict(generationJobId=native['id'])))
            data = dict(status='REVIEW',importItemId=self.items[-1]['id'])
        elif name == 'film_review_import_image':
            item = next(i for i in self.items if i['id']==args['itemId'])
            self.assertEqual(item['reviewStatus'],'PENDING')
            item['reviewStatus']='APPROVED'
            self.assets.append(dict(id='asset-'+item['id'],logicalId=item['logicalId'],name=item['name'],type='CHARACTER',
                versions=[dict(versionId='version-'+item['id'],versionNo=1,mediaPath='/approved.png',metadata=item['normalizedData'])]))
            data = dict(assetId=self.assets[-1]['id'],versionNo=1)
            if self.lost_approve:
                self.lost_approve=False
                raise TimeoutError('Approval saved but response lost')
        return {'content':[{'type':'text','text':json.dumps(data)}]}

    def tick(self):
        with self.store.connect() as c:
            c.execute("UPDATE studio_film_operations SET next_at=0 WHERE job_id=?", (self.job['id'],))
        self.assertTrue(film_sync_once(self.store))

    def entry(self):
        return json.loads(self.media_op(self.job)['progress_json'])['entries'][0]

    def decide(self, decision='approve', feedback=''):
        e = self.entry()
        self.store.decide_character_image(self.owner,self.company,self.job['id'],1,e['code'],e['remote_job_id'],decision,feedback)

    def test_prompt_to_preview_user_approval_then_unlock_dependent_work(self):
        self.tick()
        args = next(a for n,a in self.calls if n=='film_generate_image')
        self.assertEqual((args['logicalId'],args['name'],args['type'],args['provider']), ('C01','Kenji','CHARACTER','byteplus'))
        self.assertIn('áo giáp đỏ',args['prompt'])
        self.tick()
        self.assertEqual(self.entry()['state'],'review')
        self.assertTrue(self.entry()['preview_url'].startswith('https://'))
        self.assertEqual(self.jobs()['characters']['status'],'review')
        self.assertFalse(any(n.startswith('film_review_') for n,_ in self.calls))
        with self.store.connect() as c:
            c.execute("UPDATE workflow_jobs SET status='done' WHERE plan_id=? AND node_key IN ('shots','environment')", (self.plan,))
        self.decide()
        self.tick()
        self.assertEqual(self.jobs()['characters']['status'],'done')
        self.assertEqual(self.jobs()['package']['status'],'queued')
        self.assertEqual(self.entry()['state'],'approved')
        self.assertEqual(sum(n=='film_generate_image' for n,_ in self.calls),1)
        self.assertEqual(sum(n=='film_review_import_image' for n,_ in self.calls),1)
        self.assertIn('version-inbox-image-1',self.jobs()['characters']['result_text'])

    def test_byteplus_copyright_failure_gets_one_director_rewrite_and_versions_vy_skill(self):
        self.fail_first = True
        self.tick()
        with self.store.connect() as c:
            before = c.execute('''SELECT s.version FROM department_skills s JOIN roles r ON r.department_id=s.department_id
                JOIN agents a ON a.role_id=r.id WHERE a.id=?''', (self.job['agent_id'],)).fetchone()[0]
        self.tick()
        self.assertEqual(self.entry()['state'], 'repair_pending')
        with self.store.connect() as c:
            first = c.execute("SELECT status,actual_provider_usd FROM billing_image_purchases WHERE remote_job_id='image-1'").fetchone()
            self.assertEqual(first['status'], 'released')
            self.assertEqual(first['actual_provider_usd'], 19000)
        self.tick()
        self.assertEqual((self.entry()['state'], self.entry()['attempt']), ('generating', 2))
        calls = [args for name,args in self.calls if name == 'film_generate_image']
        self.assertEqual(len(calls), 2)
        self.assertNotEqual(calls[0]['prompt'], calls[1]['prompt'])
        self.assertNotEqual(calls[0]['idempotencyKey'], calls[1]['idempotencyKey'])
        self.tick()
        self.assertEqual(self.entry()['state'], 'review')
        from ai_neo.film_sync.character_views import character_panel
        panel = character_panel(self.company, self.jobs()['characters'],
                                self.store.character_work(self.owner, self.company, self.job['id']), 'csrf-test')
        self.assertIn('Lượt ảnh trước', panel)
        self.assertIn('image-1', panel)
        self.assertIn('BytePlus HTTP 400', panel)
        with self.store.connect() as c:
            skill = c.execute('''SELECT s.version,s.content FROM department_skills s JOIN roles r ON r.department_id=s.department_id
                JOIN agents a ON a.role_id=r.id WHERE a.id=?''', (self.job['agent_id'],)).fetchone()
            self.assertEqual(skill['version'], before + 1)
            self.assertIn('Vy · Lỗi bản quyền', skill['content'])
        self.assertEqual(sum('BytePlus HTTP 400' in p['messages'][0]['content'] for p in self.model_calls), 1)

    def test_byteplus_repair_asks_owner_when_rights_unknown_and_never_sends_new_image(self):
        self.fail_first = True
        self.repair_decision = 'needs_owner'
        self.tick(); self.tick(); self.tick()
        self.assertEqual(self.entry()['state'], 'failed')
        self.assertTrue(self.entry()['needs_owner'])
        self.assertIn('quyền sử dụng', self.entry()['repair_reason'])
        self.assertEqual(sum(name == 'film_generate_image' for name,_ in self.calls), 1)

    def test_byteplus_second_rejection_stops_without_another_paid_attempt(self):
        self.fail_all = True
        self.tick(); self.tick(); self.tick(); self.tick()
        self.assertEqual(self.entry()['state'], 'failed')
        self.assertEqual(self.entry()['attempt'], 2)
        self.assertEqual(sum(name == 'film_generate_image' for name,_ in self.calls), 2)
        self.assertEqual(sum('BytePlus HTTP 400' in p['messages'][0]['content'] for p in self.model_calls), 1)

    def test_approved_image_reused_even_with_zero_image_budget(self):
        self.assets=[dict(id='old-asset',logicalId='C12',name='Kenji',type='CHARACTER',
            versions=[dict(versionId='old-version',versionNo=3,mediaPath='/old.png',metadata={})])]
        with self.store.connect() as c:
            c.execute('UPDATE studio_plans SET budgets=? WHERE id=?', (json.dumps(dict(text=None,image=0,video=0,post=0,reserve=0)), self.plan))
        self.tick()
        self.assertEqual((self.entry()['state'],self.entry()['code'],self.entry()['version_id']),('reused','C12','old-version'))
        self.assertEqual(self.jobs()['characters']['status'],'done')
        self.assertFalse(any(n=='film_generate_image' for n,_ in self.calls))

    def test_iso_owner_reviews_reused_character_handoff(self):
        self.assets=[dict(id='old-asset',logicalId='C12',name='Kenji',type='CHARACTER',
            versions=[dict(versionId='old-version',versionNo=3,mediaPath='/old.png',metadata={})])]
        with patch('ai_neo.iso.runtime.owner_review',return_value=True):
            self.tick()
        job = self.jobs()['characters']
        self.assertEqual(job['status'],'review')
        _,runs=self.store.workflow_job(self.owner,self.company,job['id'])
        self.assertEqual(runs[-1]['review_decision'],'pending')
        self.store.review_workflow_job(self.owner,self.company,job['id'],True,expected_run=runs[-1]['id'])
        self.assertEqual(self.jobs()['characters']['status'],'done')
        self.assertFalse(any(n=='film_generate_image' for n,_ in self.calls))

    def test_feedback_creates_new_prompt_and_receipt_and_rejects_stale_click(self):
        self.tick(); self.tick()
        self.decide('changes','Giữ mặt, đổi áo giáp sang màu đen.')
        self.tick()
        self.assertEqual(self.entry()['attempt'],2)
        self.assertIn('màu đen',self.entry()['prompt'])
        requests=[a for n,a in self.calls if n=='film_generate_image']
        self.assertNotEqual(requests[0]['idempotencyKey'],requests[1]['idempotencyKey'])
        self.tick()
        with self.assertRaisesRegex(ValueError,'bản mới'):
            self.store.decide_character_image(self.owner,self.company,self.job['id'],1,'C01','image-1','approve','')
        data=self.store.character_work(self.owner,self.company,self.job['id'])
        self.assertIn('màu đen',data['history'][0]['feedback'])
        self.assertEqual(data['progress']['entries'][0]['history'][0]['remote_job_id'],'image-1')

    def test_explicit_manager_delegation_uses_visual_input_and_audits_decision(self):
        self.store.configure_character_review(self.owner,self.company,self.job['id'],1,'manager','Áo giáp đỏ, không chữ.',1)
        self.qc='changes'
        self.tick(); self.tick()
        self.assertEqual(self.entry()['state'],'changes')
        self.assertEqual(self.media_op(self.job)['status'],'polling')
        self.qc='approve'
        self.tick(); self.tick()
        self.assertEqual(self.jobs()['characters']['status'],'done')
        image_message=self.model_calls[-1]['messages'][1]['content']
        self.assertEqual(image_message[1]['type'],'image_url')
        self.assertTrue(image_message[1]['image_url']['url'].startswith('data:image/png;base64,'))
        data=self.store.character_work(self.owner,self.company,self.job['id'])
        self.assertTrue(data['history'][0]['actor'].startswith('manager:'))
        self.assertEqual(sum(n=='film_generate_image' for n,_ in self.calls),2)

    def test_manager_revision_limit_escalates_to_user(self):
        self.qc='changes'
        self.store.configure_character_review(self.owner,self.company,self.job['id'],1,'manager','Đúng kịch bản.',0)
        self.tick(); self.tick()
        self.assertEqual(self.entry()['state'],'review')
        self.assertTrue(self.entry()['needs_user'])
        self.assertFalse(any(n=='film_review_import_image' for n,_ in self.calls))
        count=len(self.model_calls)
        self.tick()
        self.assertEqual(len(self.model_calls),count)

    def test_lost_generation_response_never_replays_paid_call(self):
        self.lost_generate=True
        self.tick()
        self.assertEqual(self.media_op(self.job)['status'],'uncertain')
        with self.assertRaisesRegex(ValueError,'đối soát'):
            self.store.retry_workflow_job(self.owner,self.company,self.job['id'])
        self.assertEqual(len(self.native_jobs),1)

    def test_lost_approval_response_reads_approved_version_without_duplicate_write(self):
        self.tick(); self.tick(); self.decide()
        self.lost_approve=True
        self.tick()
        self.assertEqual(self.media_op(self.job)['status'],'uncertain')
        self.store.retry_workflow_job(self.owner,self.company,self.job['id'])
        self.tick()
        self.assertEqual(self.jobs()['characters']['status'],'done')
        self.assertEqual(sum(n=='film_review_import_image' for n,_ in self.calls),1)

    def test_finite_budget_reserves_fixed_customer_price_before_generation(self):
        with self.store.connect() as c:
            c.execute('UPDATE studio_plans SET budgets=? WHERE id=?', (json.dumps(dict(text=None,image=1,video=None,post=None,reserve=None)), self.plan))
        self.tick()
        self.assertTrue(any(n=='film_generate_image' for n,_ in self.calls))
        self.assertAlmostEqual(self.media_op(self.job)['reserved_usd'],.018)
        self.assertEqual(self.store.credit_wallet(self.owner)['held'],450)
        self.tick()
        self.assertEqual(self.store.credit_wallet(self.owner)['balance'],9550)
        self.assertEqual(self.store.credit_wallet(self.owner)['held'],0)

    def test_insufficient_finite_budget_blocks_before_paid_call(self):
        with self.store.connect() as c:
            c.execute('UPDATE studio_plans SET budgets=? WHERE id=?',(json.dumps(dict(text=None,image=.01,video=None,post=None,reserve=None)),self.plan))
        self.tick()
        self.assertIn('Ngân sách ảnh',self.media_op(self.job)['error_text'])
        self.assertFalse(any(n=='film_generate_image' for n,_ in self.calls))

    def test_saved_billing_receipt_recovers_crash_without_second_generation(self):
        self.tick()
        with self.store.connect() as c:
            row=c.execute('SELECT id,progress_json FROM studio_film_operations WHERE job_id=?',(self.job['id'],)).fetchone()
            progress=json.loads(row['progress_json'])
            progress['entries'][0]['state']='submitting'
            del progress['entries'][0]['remote_job_id']
            c.execute('UPDATE studio_film_operations SET progress_json=? WHERE id=?',(json.dumps(progress),row['id']))
        self.tick()
        self.assertEqual(self.entry()['state'],'review')
        self.assertEqual(sum(n=='film_generate_image' for n,_ in self.calls),1)
        self.assertEqual(self.store.credit_wallet(self.owner)['balance'],9550)

    def test_model_without_vision_escalates_instead_of_approving(self):
        self.store.configure_character_review(self.owner,self.company,self.job['id'],1,'manager','Đúng kịch bản.',1)
        self.tick()
        with patch('ai_neo.workers.transport.request_json', side_effect=ValueError('model does not support images')):
            self.tick()
        self.assertEqual(self.entry()['state'],'review')
        self.assertTrue(self.entry()['needs_user'])
        self.assertEqual(self.jobs()['characters']['status'],'review')
        self.assertFalse(any(n=='film_review_import_image' for n,_ in self.calls))

    def test_invalid_prompt_output_can_be_retried_without_reusing_bad_cache(self):
        with patch('ai_neo.workers.transport.request_json',return_value=dict(choices=[dict(message=dict(content='{"characters":[]}'),finish_reason='stop')],usage={} )):
            self.tick()
        self.assertEqual(self.media_op(self.job)['status'],'error')
        self.store.retry_workflow_job(self.owner,self.company,self.job['id'])
        self.tick()
        self.assertEqual(self.entry()['state'],'generating')
        self.assertEqual(len(self.native_jobs),1)

    def test_character_code_conflict_never_relabels_an_existing_asset(self):
        self.tick(); self.tick(); self.decide()
        self.assets=[dict(id='other',logicalId='C01',name='Nhân vật khác',type='CHARACTER',versions=[])]
        self.tick()
        self.assertIn('hồ sơ khác',self.media_op(self.job)['error_text'])
        self.assertFalse(any(n=='film_review_import_image' for n,_ in self.calls))
