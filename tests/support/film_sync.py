"""Film Studio mock gateway and isolated plan helpers; no test cases live here."""

import base64
import json
from unittest.mock import patch

from ai_neo.film_sync.worker import film_sync_once
from ai_neo.workers.jobs import workflow_once
from support.studio import StudioPipelineCase


TOOL_FIELDS = {
    'film_create_project': 'name brief sourcePlanId idempotencyKey',
    'film_get_project': 'projectId',
    'film_get_episode_work': 'projectId episodeId',
    'film_get_shot_work': 'shotId',
    'film_list_timeline_versions': 'projectId',
    'film_update_project': 'projectId name brief scope sourcePlanId sourceRevision idempotencyKey',
    'film_sync_plan_artifact': 'projectId sourcePlanId sourceJobId sourceRunId inputRevision kind content internalReview idempotencyKey',
    'film_get_script_transfer': 'projectId',
    'film_get_asset_catalog': 'projectId',
    'film_preview_episode_import': 'projectId document mode autoMapAssets',
    'film_import_episodes': 'projectId document mode autoMapAssets',
    'film_generate_character_images': 'projectId sourcePlanId sourceJobId inputRevision input idempotencyKey budgetUsd provider',
    'film_create_video': 'projectId sourcePlanId sourceJobId inputRevision input idempotencyKey budgetUsd',
    'film_prepare_shot_seedance_mini': 'projectId shotId',
    'film_generate_shot_seedance_mini': 'projectId shotId idempotencyKey confirmPaid prompt expectedScriptVersionId imageVersionIds durationSec resolution generateAudio watermark',
    'film_render_project': 'projectId sourcePlanId sourceJobId inputRevision input idempotencyKey budgetUsd',
    'film_get_generation_job': 'projectId jobId',
    'film_begin_png_upload': 'projectId catalogCode variant prompt description size sha256 idempotencyKey',
    'film_append_png_chunk': 'uploadId index base64',
    'film_finish_png_upload': 'uploadId',
    'film_get_import_item_media': 'projectId itemId',
    'film_get_image_prompt_catalog': 'projectId',
    'film_compose_image_prompt': 'projectId code',
    'film_preview_asset_mapping': 'projectId',
    'film_map_script_assets': 'projectId expectedRevision',
}
TOOLS = [dict(name=name, inputSchema=dict(type='object', properties={k: {} for k in fields.split()}, required=fields.split()))
         for name, fields in TOOL_FIELDS.items()]
PNG = 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+a5xkAAAAASUVORK5CYII='


class FilmSyncCase(StudioPipelineCase):
    def setUp(self):
        super().setUp()
        self.store.save_film_tokens(self.owner, self.company, 'test-client', {'access_token':'fake-token','expires_in':3600})
        self.store.set_film_project(self.owner, self.company, 'unrelated-company-project')
        self.store.enable_film_sync(self.owner, self.company, self.plan)
        self.advertised = list(TOOLS)
        self.calls = []
        self.poll_result = None
        self.unresolved = []
        self.shots_without_images = 0
        self.mapped_document = None
        self.uploads = {}
        self.addCleanup(patch.stopall)
        patch('ai_neo.film_mcp.list_tools', side_effect=lambda *a: self.advertised).start()
        patch('ai_neo.film_mcp.call_tool', side_effect=self.remote).start()


    def remote(self, store, owner, company, name, args):
        self.assertEqual((owner, company), (self.owner, self.company))
        self.calls.append((name, args))
        project = args.get('projectId', 'remote-' + args.get('sourcePlanId', self.plan))
        data = dict(projectId=project, receiptId=args.get('idempotencyKey','receipt'))
        if name == 'film_create_project':
            data['name'] = args['name']
        elif name == 'film_get_project':
            data['episodes'] = [dict(id='ep1', number=1)]
        elif name == 'film_get_episode_work':
            data['scenes'] = [dict(title='Núi tuyết', shots=[dict(id='shot1', stableId='S1')])]
        elif name == 'film_get_shot_work':
            data['scene'] = dict(episode=dict(projectId=project))
        elif name == 'film_prepare_shot_seedance_mini':
            data.update(shotId=args['shotId'],providerModel='dreamina-seedance-2-0-mini-260615',
                        scriptVersionId='approved-script',prompt='Camera follows the approved scene',
                        submissionImageIds=['approved-image'],availableImageIds=['approved-image'],
                        missingPrerequisites=[],providerConfigured=True,paidEnabled=True)
        elif name == 'film_generate_shot_seedance_mini':
            data.update(shotId=args['shotId'],status='QUEUED',jobId='remote-job-' + self.jobs()['takes']['id'])
        elif name == 'film_list_timeline_versions':
            data['versions'] = [dict(id='timeline1', versionNo=1, status='APPROVED'), dict(id='draft1', versionNo=2, status='DRAFT')]
        elif name in ('film_generate_character_images','film_create_video','film_render_project'):
            data.update(status='running', jobId='remote-job-' + args['sourceJobId'])
        elif name == 'film_get_generation_job':
            data = self.poll_result or dict(data, status='running', jobId=args['jobId'])
        elif name == 'film_get_script_transfer':
            data = self.mapped_document or dict(schemaVersion='1.0', projectId=project, projectName='Film', exportedAt='', baseRevision='a'*64,
                        episodes=[{'number':1,'title':'Tập 1','scenes':[{'stableId':'s1','content':{},'shots':[{'stableId':'sh1','content':{}}]}]}])
        elif name == 'film_get_asset_catalog':
            data['assets'] = [dict(logicalId='C01',type='CHARACTER',name='Liêm',masterVersionId='approved-c01',
                                   versions=[dict(versionId='approved-c01',versionNo=1,mediaPath='/media/c01'),
                                             dict(versionId='approved-c01-side',versionNo=2,mediaPath='/media/c01-side')])]
        elif name in ('film_preview_episode_import', 'film_preview_asset_mapping'):
            data = dict(revisionMatches=True,currentRevision='a'*64,
                        assetMapping=dict(unresolved=self.unresolved,unresolvedCount=len(self.unresolved),shotsWithoutImages=self.shots_without_images))
        elif name == 'film_map_script_assets':
            data['assetMapping'] = dict(unresolved=[],unresolvedCount=0,shotsWithoutImages=0)
            self.mapped_document = dict(schemaVersion='1.0', projectId=project, projectName='Film', exportedAt='', baseRevision='b'*64,
                        episodes=[{'number':1,'title':'Tập 1','scenes':[{'stableId':'s1','content':{},'shots':[{'stableId':'sh1','content':{},'assets':[dict(logicalId='C01',versionId='approved-c01',role='character')]}]}]}])
        elif name == 'film_import_episodes' and args.get('mode') == 'override':
            self.mapped_document = dict(args['document'], baseRevision='b'*64)
        elif name == 'film_get_image_prompt_catalog':
            data = dict(revision=1, entries=[{'code':'C01'},{'code':'B01'},{'code':'P01'}])
        elif name == 'film_compose_image_prompt':
            data = dict(prompt='Vẽ ' + args['code'], references=[])
        elif name == 'film_begin_png_upload':
            upload_id = 'upload-' + str(len(self.uploads))
            self.uploads[upload_id] = dict(args, chunks=[])
            data = dict(uploadId=upload_id, chunkBytes=192 * 1024)
        elif name == 'film_append_png_chunk':
            self.uploads[args['uploadId']]['chunks'].append(base64.b64decode(args['base64']))
            data = dict(uploadId=args['uploadId'], nextIndex=args['index'] + 1)
        elif name == 'film_finish_png_upload':
            import hashlib
            upload = self.uploads[args['uploadId']]
            content = b''.join(upload['chunks'])
            self.assertEqual(len(content), upload['size'])
            self.assertEqual(hashlib.sha256(content).hexdigest(), upload['sha256'])
            data = dict(itemId=upload['catalogCode'], mediaState='READY', reviewStatus='PENDING')
        elif name == 'film_get_import_item_media':
            data.update(itemId=args['itemId'], url='https://media.test/'+args['itemId']+'.png')
        return {'content':[{'type':'text','text':json.dumps(data)}]}


    def initialize_project(self):
        self.assertTrue(film_sync_once(self.store))
        self.assertTrue(film_sync_once(self.store))
        return self.store.studio_dashboard(self.owner, self.company)['plans'][0]['film_project_id']


    def ready_media(self, node, *, select_target=True):
        job = self.jobs()[node]
        if select_target and node in ('characters', 'takes', 'master'):
            self.store.save_film_target(self.owner, self.company, job['id'], job['input_revision'],
                {'characters':'C01','takes':'shot1','master':'timeline1'}[node],
                {'confirm_paid':'1'} if node == 'takes' else None)
        with self.store.connect() as c:
            c.execute("UPDATE workflow_jobs SET status='blocked' WHERE plan_id=? AND status='queued'", (self.plan,))
            plan = c.execute('SELECT * FROM studio_plans WHERE id=?',(self.plan,)).fetchone()
            for dep in c.execute('SELECT j.* FROM workflow_jobs j JOIN studio_dependencies d ON d.requires_id=j.id WHERE d.job_id=?',(job['id'],)).fetchall():
                c.execute("UPDATE workflow_jobs SET status='done',result_text='Đầu vào đã duyệt' WHERE id=?", (dep['id'],))
                self.store._film_enqueue(c,plan,'sync_output',{'node':dep['node_key'],'content':'approved','internal_review':'approved'},job=dep)
            c.execute("UPDATE studio_film_operations SET status='succeeded' WHERE plan_id=? AND kind='sync_output'",(self.plan,))
            c.execute("UPDATE workflow_jobs SET status='queued' WHERE id=?",(job['id'],))
        with patch('ai_neo.workers.transport.request_json') as model:
            workflow_once(self.store)
            model.assert_not_called()
        self.assertEqual(self.jobs()[node]['status'],'waiting_tool')
        return job


    def media_op(self, job):
        return next(o for o in self.store.film_operations(self.owner,self.company) if o['job_id']==job['id'] and o['kind']=='media')


    def prepare_scenery(self):
        self.initialize_project()
        image = self.store.add_model(self.owner,self.company,'Images','https://image.test/v1','image-model','image','',api_key='image-private-key')
        self.store.update_image_price(self.owner,self.company,image,.04)
        with self.store.connect() as c:
            dept=c.execute('SELECT r.department_id FROM agents a JOIN roles r ON r.id=a.role_id WHERE a.id=?',(self.jobs()['environment']['agent_id'],)).fetchone()[0]
        self.store.set_department_model(self.owner,self.company,dept,image)
        return self.ready_media('environment')
