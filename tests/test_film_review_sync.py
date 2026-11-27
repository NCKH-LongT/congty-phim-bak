import copy
import hashlib
import json
from unittest.mock import patch
from uuid import uuid4

from ai_neo.film_sync.worker import film_sync_once
from ai_neo.store import Store, NotFound
from support.film_sync import FilmSyncCase, PNG


class FilmReviewSyncTests(FilmSyncCase):
    def setUp(self):
        super().setUp()
        self.script=[];self.import_items={};self.approved={};self.script_approvals=0
        self.lose_image=False;self.lose_script=False
        for name,fields in (
            ('film_get_import_status','projectId'),
            ('film_review_import_image','itemId action supersedeNewer'),
            ('film_import_approved_episodes','projectId document mode autoMapAssets'),
        ):
            self.advertised.append(dict(name=name,inputSchema={'properties':{f:{} for f in fields.split()},'required':fields.split()}))

    def remote(self,store,owner,company,name,args):
        project='remote-'+self.plan
        result=None
        if name=='film_get_script_transfer':
            result=dict(schemaVersion='1.0',projectId=project,projectName='Film',exportedAt='',
                        baseRevision=hashlib.sha256(json.dumps(self.script).encode()).hexdigest(),episodes=copy.deepcopy(self.script))
        elif name=='film_preview_asset_mapping':
            result=dict(revisionMatches=True,currentRevision=hashlib.sha256(json.dumps(self.script).encode()).hexdigest(),
                        assetMapping=dict(unresolved=[],unresolvedCount=0,shotsWithoutImages=0))
        elif name=='film_get_import_status':
            result=[dict(projectId=project,items=list(self.import_items.values()))]
        elif name=='film_get_asset_catalog':
            result=dict(projectId=project,assets=[dict(id='asset-'+code,logicalId=code,type=item['type'],versions=[dict(
                versionId='version-'+code,versionNo=1,sourceItemId=item['id'],mediaPath='/media/'+code)])
                for code,item in self.import_items.items() if item['reviewStatus']=='APPROVED'])
        elif name=='film_map_script_assets':
            for episode in self.script:
                for scene in episode['scenes']:
                    for shot in scene['shots']:
                        shot['assets']=[dict(logicalId=code,versionId='version-'+code,role='character')
                                        for code in shot['content'].get('assetIds', [])]
            result=dict(projectId=project,assetMapping=dict(unresolved=[],unresolvedCount=0,shotsWithoutImages=0))
        elif name=='film_review_import_image':
            self.assertFalse(args['supersedeNewer'])
            item=next(i for i in self.import_items.values() if i['id']==args['itemId'])
            self.assertEqual(item['reviewStatus'],'PENDING')
            item['reviewStatus']='APPROVED'
            result=dict(assetId='asset-'+item['normalizedData']['catalogCode'],versionNo=1)
            if self.lose_image:
                self.lose_image=False
                self.calls.append((name,args))
                raise TimeoutError('lost image approval receipt')
        elif name=='film_import_approved_episodes':
            self.assertEqual(args['projectId'],project)
            self.assertEqual(args['document']['baseRevision'],hashlib.sha256(json.dumps(self.script).encode()).hexdigest())
            if self.script!=args['document']['episodes']:
                self.script_approvals+=1
            self.script=copy.deepcopy(args['document']['episodes'])
            result=dict(projectId=project,status='APPROVED',revision='confirmed',approvedVersions=[
                dict(episodeId='ep'+str(ep['number']),number=ep['number'],versionId='v'+str(ep['number']),versionNo=1) for ep in self.script])
            if self.lose_script:
                self.lose_script=False
                self.calls.append((name,args))
                raise TimeoutError('lost script approval receipt')
        if result is not None:
            self.calls.append((name,args))
            return {'content':[{'type':'text','text':json.dumps(result)}]}
        response=super().remote(store,owner,company,name,args)
        if name=='film_finish_png_upload':
            item=json.loads(response['content'][0]['text'])
            code=item['itemId']
            # Film Studio gives the Inbox item its own id and a MIMG logicalId;
            # the catalog code becomes the approved asset logicalId.
            item_id='item-'+code
            logical_id='MIMG_'+code
            item['itemId']=item_id
            response={'content':[{'type':'text','text':json.dumps(item)}]}
            self.import_items[code]=dict(id=item_id,logicalId=logical_id,type='LOCATION' if code.startswith('B') else 'PROP',
                mediaState='READY',reviewStatus='PENDING',storageKey='imports/'+item_id+'/'+self.uploads[args['uploadId']]['sha256'],
                normalizedData=dict(catalogCode=code,groupLogicalId=code,fileName=code+'.png',source='chatgpt-work'))
        return response

    def approve_text(self, text=None):
        self.initialize_project()
        job=self.jobs()['episode'];run=str(uuid4())
        result=text or json.dumps(dict(output='Samurai bước ra tuyết. "Ta ở lại."',missing=[]),ensure_ascii=False)
        with self.store.connect() as db:
            db.execute("UPDATE workflow_jobs SET status='review',result_text=? WHERE id=?",(result,job['id']))
            db.execute("""INSERT INTO workflow_runs(id,job_id,step_id,agent_id,result_text,input_revision,review_decision)
                VALUES(?,?,?,?,?,?,'pending')""",(run,job['id'],job['step_id'],job['agent_id'],result,job['input_revision']))
        self.store.review_workflow_job(self.owner,self.company,job['id'],True,expected_run=run)
        return job

    def review_op(self,job):
        return next(dict(o) for o in self.store.film_operations(self.owner,self.company) if o['kind']=='sync_review' and o['job_id']==job['id'])

    def test_prose_script_local_approval_imports_and_approves_once(self):
        with patch('ai_neo.workers.transport.request_json') as model:
            job=self.approve_text()
            self.assertFalse(any(name=='film_import_approved_episodes' for name,_ in self.calls))
            film_sync_once(self.store);film_sync_once(self.store)
            model.assert_not_called()
        self.assertEqual(self.review_op(job)['status'],'succeeded')
        self.assertEqual(self.script[0]['scenes'][0]['content']['action'],'Samurai bước ra tuyết. "Ta ở lại."')
        self.assertEqual(self.script_approvals,1)
        self.store.retry_film_review(self.owner,self.company,job['id'],1)
        film_sync_once(self.store)
        self.assertEqual(self.script_approvals,1)
        self.assertTrue(any('Không cần duyệt lại' in m['body'] for m in self.store.office_mailbox(self.owner,self.company)))

    def test_missing_scope_can_retry_saved_approval_without_regenerating_script(self):
        job=self.approve_text()
        tool=next(t for t in self.advertised if t['name']=='film_import_approved_episodes')
        self.advertised.remove(tool)
        film_sync_once(self.store);film_sync_once(self.store)
        self.assertEqual(self.review_op(job)['status'],'waiting_capability')
        self.assertFalse(self.script)
        self.advertised.append(tool)
        self.store.retry_film_review(self.owner,self.company,job['id'],1)
        film_sync_once(self.store)
        self.assertEqual(self.review_op(job)['status'],'succeeded')
        other=self.store.register('other-review@test.local','a long password')
        with self.assertRaises(NotFound):self.store.retry_film_review(other,self.company,job['id'],1)
        with self.assertRaises(ValueError):self.store.retry_film_review(self.owner,self.company,job['id'],2)

    def test_approved_shots_and_mapped_package_keep_the_reviewed_screenplay(self):
        episode=self.approve_text()
        film_sync_once(self.store);film_sync_once(self.store)
        self.assertEqual(self.review_op(episode)['status'],'succeeded')
        episodes=copy.deepcopy(self.script)
        action=episodes[0]['scenes'][0]['content']['action']
        episodes[0]['scenes'][0]['shots']=[dict(stableId='shot_01',order=0,content={'action':'Cận cảnh thanh kiếm.','assetIds':['C01']})]
        job=self.jobs()['shots'];run=str(uuid4())
        content=json.dumps(dict(output='Cận cảnh thanh kiếm.',episodes=episodes),ensure_ascii=False)
        with self.store.connect() as db:
            db.execute("UPDATE workflow_jobs SET status='review',result_text=? WHERE id=?",(content,job['id']))
            db.execute("""INSERT INTO workflow_runs(id,job_id,step_id,agent_id,result_text,input_revision,review_decision)
                VALUES(?,?,?,?,?,?,'pending')""",(run,job['id'],job['step_id'],job['agent_id'],content,job['input_revision']))
        self.store.review_workflow_job(self.owner,self.company,job['id'],True,expected_run=run)
        film_sync_once(self.store);film_sync_once(self.store)
        self.assertEqual(self.review_op(job)['status'],'succeeded')
        self.assertEqual(self.script[0]['scenes'][0]['content']['action'],action)
        self.assertEqual(len(self.script[0]['scenes'][0]['shots']),1)
        package=self.ready_media('package')
        film_sync_once(self.store)
        self.assertEqual(self.jobs()['package']['status'],'review')
        self.store.review_workflow_job(self.owner,self.company,package['id'],True)
        film_sync_once(self.store);film_sync_once(self.store)
        self.assertEqual(self.review_op(package)['status'],'succeeded')
        self.assertEqual(self.script_approvals,2)  # The unchanged package reuses approval.

    def test_ambiguous_script_timeout_resumes_expected_snapshot_after_restart(self):
        job=self.approve_text();self.lose_script=True
        film_sync_once(self.store);film_sync_once(self.store)
        self.assertEqual(self.review_op(job)['status'],'waiting_review')
        self.store=Store(self.store.path)
        self.store.retry_film_review(self.owner,self.company,job['id'],1)
        film_sync_once(self.store)
        self.assertEqual(self.review_op(job)['status'],'succeeded')
        self.assertEqual(self.script_approvals,1)

    def test_foreign_or_changed_script_is_never_silently_approved(self):
        job=self.approve_text();self.lose_script=True
        film_sync_once(self.store);film_sync_once(self.store)
        calls=sum(n=='film_import_approved_episodes' for n,_ in self.calls)
        self.script[0]['scenes'][0]['content']['action']='Nội dung khác do người khác sửa.'
        self.store.retry_film_review(self.owner,self.company,job['id'],1)
        film_sync_once(self.store)
        self.assertEqual(self.review_op(job)['status'],'waiting_review')
        self.assertEqual(sum(n=='film_import_approved_episodes' for n,_ in self.calls),calls)

    def test_scenery_approval_survives_lost_reply_without_paid_image_replay(self):
        job=self.prepare_scenery()
        with patch('ai_neo.workers.transport.request_json',return_value={'data':[{'b64_json':PNG}]}) as provider:
            film_sync_once(self.store)
            self.assertEqual(provider.call_count,2)
            self.assertTrue(all(i['reviewStatus']=='PENDING' for i in self.import_items.values()))
            self.store.review_workflow_job(self.owner,self.company,job['id'],True)
            self.lose_image=True
            film_sync_once(self.store);film_sync_once(self.store)
            self.assertEqual(self.review_op(job)['status'],'waiting_review')
            self.store.retry_film_review(self.owner,self.company,job['id'],1)
            film_sync_once(self.store)
            self.assertEqual(provider.call_count,2)
        self.assertEqual(self.review_op(job)['status'],'succeeded')
        self.assertEqual(sum(name=='film_review_import_image' for name,_ in self.calls),2)
        self.assertTrue(all(i['reviewStatus']=='APPROVED' for i in self.import_items.values()))

    def test_scenery_other_item_or_rejected_image_does_not_get_approved(self):
        job=self.prepare_scenery()
        with patch('ai_neo.workers.transport.request_json',return_value={'data':[{'b64_json':PNG}]}):film_sync_once(self.store)
        self.store.review_workflow_job(self.owner,self.company,job['id'],True)
        self.import_items['B01']['reviewStatus']='REJECTED'
        film_sync_once(self.store);film_sync_once(self.store)
        self.assertEqual(self.review_op(job)['status'],'waiting_review')
        self.assertFalse(any(n=='film_review_import_image' for n,_ in self.calls))

    def test_scenery_validates_every_inbox_item_before_approving_any(self):
        job=self.prepare_scenery()
        with patch('ai_neo.workers.transport.request_json',return_value={'data':[{'b64_json':PNG}]}):
            film_sync_once(self.store)
        self.import_items['P01']['normalizedData']['catalogCode']='P99'
        self.store.review_workflow_job(self.owner,self.company,job['id'],True)
        film_sync_once(self.store);film_sync_once(self.store)
        self.assertEqual(self.review_op(job)['status'],'error')
        self.assertFalse(any(name=='film_review_import_image' for name,_ in self.calls))
        self.import_items['P01']['normalizedData']['catalogCode']='P01'
        self.store.retry_film_review(self.owner,self.company,job['id'],1)
        film_sync_once(self.store)
        self.assertEqual(self.review_op(job)['status'],'succeeded')

    def test_old_metadata_error_gets_one_safe_recheck_after_restart(self):
        job=self.prepare_scenery()
        with patch('ai_neo.workers.transport.request_json',return_value={'data':[{'b64_json':PNG}]}) as provider:
            film_sync_once(self.store)
            self.store.review_workflow_job(self.owner,self.company,job['id'],True)
            self.import_items['P01']['normalizedData']['catalogCode']='P99'
            film_sync_once(self.store);film_sync_once(self.store)
            self.assertEqual(self.review_op(job)['status'],'error')
            self.import_items['P01']['normalizedData']['catalogCode']='P01'
            for item in self.import_items.values(): item['reviewStatus']='APPROVED'
            self.store=Store(self.store.path)
            self.assertEqual(self.review_op(job)['status'],'queued')
            film_sync_once(self.store)
            self.assertEqual(self.review_op(job)['status'],'succeeded')
            self.assertEqual(provider.call_count,2)
        self.assertFalse(any(name=='film_review_import_image' for name,_ in self.calls))

    def test_media_waits_for_remote_approval_even_when_local_job_is_done(self):
        job=self.prepare_scenery()
        with patch('ai_neo.workers.transport.request_json',return_value={'data':[{'b64_json':PNG}]}):film_sync_once(self.store)
        self.store.review_workflow_job(self.owner,self.company,job['id'],True)
        tool=next(t for t in self.advertised if t['name']=='film_review_import_image')
        self.advertised.remove(tool)
        film_sync_once(self.store);film_sync_once(self.store)
        package=self.ready_media('package')
        self.calls.clear()
        film_sync_once(self.store)
        self.assertEqual(self.media_op(package)['status'],'waiting_project')
        self.assertFalse(any(n=='film_map_script_assets' for n,_ in self.calls))
        self.advertised.append(tool)
        self.store.retry_film_review(self.owner,self.company,job['id'],1)
        film_sync_once(self.store)
        self.assertEqual(self.review_op(job)['status'],'succeeded')
        self.assertEqual(self.media_op(package)['next_at'],0)

    def test_expired_approval_worker_resumes_and_superseded_revision_does_not_write(self):
        job=self.approve_text()
        film_sync_once(self.store)
        op=self.store.claim_film_operation()
        self.assertEqual(op['kind'],'sync_review')
        with self.store.connect() as db:
            db.execute('UPDATE studio_film_operations SET next_at=0 WHERE id=?',(op['id'],))
        resumed=self.store.claim_film_operation()
        self.assertEqual(resumed['id'],op['id'])
        self.assertNotEqual(resumed['claim_token'],op['claim_token'])
        with self.assertRaises(ValueError):self.store.renew_film_claim(op)
        self.store.finish_film_operation(resumed,'waiting_review',error='test resume')
        with self.store.connect() as db:
            db.execute("UPDATE workflow_jobs SET input_revision=2 WHERE id=?",(job['id'],))
            db.execute('UPDATE studio_film_operations SET next_at=0 WHERE id=?',(op['id'],))
        film_sync_once(self.store)
        self.assertEqual(self.review_op(job)['status'],'superseded')
        self.assertFalse(self.script)
