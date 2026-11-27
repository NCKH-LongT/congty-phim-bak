import os
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4
from cryptography.fernet import Fernet

from ai_neo.direct_film import WorkflowVault
from ai_neo.direct_film import providers
from ai_neo.direct_film.secrets import reveal
from ai_neo.direct_film.runtime import callback as direct_callback
from ai_neo.direct_film.agent_worker import run_once as direct_agent_once
from ai_neo.direct_film.agent_worker import _prompt as direct_prompt
from ai_neo.direct_film.agent_worker import recover_running as recover_direct_agents
from ai_neo.direct_film.manager_worker import _review as manager_review
from ai_neo.direct_film.whisper_worker import run_once as whisper_once
from ai_neo.direct_film.clarifications import run_once as internal_film_once
from ai_neo.direct_film.media_worker import _advance as advance_direct_media
from ai_neo.direct_film.billing import hold as hold_direct_charge, reconcile_once as reconcile_direct_charge
from ai_neo.direct_film.archive import backup_revision, restore_revision, verify_archive
from ai_neo.direct_film.postproduction import combine_shot_subtitles, video_size
from ai_neo.iso.spec import baseline, digest
from ai_neo.film_sync.worker import film_sync_once
from ai_neo.store import Store, NotFound


class WorkflowVaultTests(unittest.TestCase):
    def test_upgrade_v9_vault_adds_category_without_changing_existing_run(self):
        with tempfile.TemporaryDirectory() as root:
            company, revision, run = (str(uuid4()) for _ in range(3))
            vault = WorkflowVault(root, company, revision)
            vault.prepare('fixture')
            vault.create_run(run, 'Phim cũ', 'Brief cũ', ('brief','story','episode','shots','characters',
                'environment','package','takes','edit','music','master'))
            with vault.connect() as db:
                db.execute('ALTER TABLE runs DROP COLUMN content_category')
                db.execute('PRAGMA user_version=9')
            manifest = vault.folder / 'manifest.json'
            saved = json.loads(manifest.read_text(encoding='utf-8'))
            saved['schema_version'] = 9
            manifest.write_text(json.dumps(saved), encoding='utf-8')
            vault.upgrade()
            self.assertEqual(vault.run(run)[0]['content_category'], '')
            self.assertEqual(vault.run(run)[0]['brief'], 'Brief cũ')

    def test_direct_category_routing_is_pinned_and_requires_owner_choice(self):
        with tempfile.TemporaryDirectory() as root:
            store = Store(Path(root)/'main.sqlite3')
            owner = store.register('routes@test.local','long safe password')
            company = store.create_company(owner,'Direct Studio','liem_movie_v1')
            revision = str(uuid4())
            with store.connect() as db:
                flow = db.execute('SELECT workflow_id FROM company_workflows WHERE company_id=?',(company,)).fetchone()[0]
                spec = baseline(db,company)
                product = spec['steps'][0]['role_slot_id']
                news = next(s['role_slot_id'] for s in spec['steps'] if s['role_slot_id'] != product)
                spec['steps'][0]['category_role_slots'] = {'product':product, 'news':news}
                agents = {key:db.execute('SELECT agent_id FROM workflow_role_assignments WHERE role_slot_id=? AND ended_at IS NULL',(slot,)).fetchone()[0]
                          for key,slot in [('product',product),('news',news)]}
                db.execute('''INSERT INTO workflow_revisions
                    (id,company_id,workflow_id,revision_no,spec_json,spec_hash,state,created_by)
                    VALUES(?,?,?,?,?,?,?,?)''', (revision,company,flow,1,json.dumps(spec),digest(spec),'approved',owner))
                db.execute("INSERT INTO iso_releases(revision_id,company_id,base_epoch,phase,compiler,remote_id) VALUES(?,?,0,'active','test','n8n-fixture')",(revision,company))
                db.execute("UPDATE company_workflows SET execution_owner='n8n',active_revision_id=? WHERE company_id=?",(revision,company))
            with self.assertRaisesRegex(ValueError, 'loại nội dung'):
                store.create_direct_film_run(owner,company,'Phim','Brief')
            for category in ('product', 'news'):
                _, run = store.create_direct_film_run(owner,company,'Phim','Brief',content_category=category)
                vault = store.direct_film_vault(owner,company,revision)
                with vault.connect() as db:
                    event = db.execute('SELECT id FROM events WHERE run_id=?',(run,)).fetchone()[0]
                command = f'{run}/brief/0/assign'
                direct_callback(store,revision,{'event_id':event,'company_id':company,'revision_id':revision,
                    'run_id':run,'execution_id':'1','commands':[{'step_key':'brief','attempt':0,'command_id':command}]})
                self.assertEqual(vault.step(run,'brief')['agent_id'], agents[category])
                self.assertEqual(vault.run(run)[0]['content_category'], category)

    def test_direct_workflow_uses_approved_fallback_when_primary_unavailable(self):
        with tempfile.TemporaryDirectory() as root:
            store = Store(Path(root)/'main.sqlite3')
            owner = store.register('fallback@test.local','long safe password')
            company = store.create_company(owner,'Direct Studio','liem_movie_v1')
            revision = str(uuid4())
            with store.connect() as db:
                flow = db.execute('SELECT workflow_id FROM company_workflows WHERE company_id=?',(company,)).fetchone()[0]
                spec = baseline(db,company)
                main = spec['steps'][0]['role_slot_id']
                backup = next(s['role_slot_id'] for s in spec['steps'] if s['role_slot_id'] != main)
                spec['steps'][0]['fallback_role_slot_id'] = backup
                primary = db.execute('SELECT agent_id FROM workflow_role_assignments WHERE role_slot_id=? AND ended_at IS NULL',(main,)).fetchone()[0]
                backup_agent = db.execute('SELECT agent_id FROM workflow_role_assignments WHERE role_slot_id=? AND ended_at IS NULL',(backup,)).fetchone()[0]
                db.execute('''INSERT INTO workflow_revisions
                    (id,company_id,workflow_id,revision_no,spec_json,spec_hash,state,created_by)
                    VALUES(?,?,?,?,?,?,?,?)''', (revision,company,flow,1,json.dumps(spec),digest(spec),'approved',owner))
                db.execute("INSERT INTO iso_releases(revision_id,company_id,base_epoch,phase,compiler,remote_id) VALUES(?,?,0,'active','test','n8n-fixture')",(revision,company))
                db.execute("UPDATE company_workflows SET execution_owner='n8n',active_revision_id=? WHERE company_id=?",(revision,company))
                db.execute("UPDATE agents SET status='fired' WHERE id=?", (primary,))
            _, run = store.create_direct_film_run(owner,company,'Phim','Brief')
            vault = store.direct_film_vault(owner,company,revision)
            with vault.connect() as db:
                event = db.execute('SELECT id FROM events WHERE run_id=?',(run,)).fetchone()[0]
            command = f'{run}/brief/0/assign'
            receipt = direct_callback(store,revision,{'event_id':event,'company_id':company,'revision_id':revision,
                'run_id':run,'execution_id':'1','commands':[{'step_key':'brief','attempt':0,'command_id':command}]})
            self.assertEqual(receipt['commands'], [command])
            self.assertEqual(vault.step(run,'brief')['agent_id'], backup_agent)

    def test_manager_media_uses_pinned_shot_order_and_approved_image(self):
        with tempfile.TemporaryDirectory() as root:
            store = Store(Path(root)/'main.sqlite3')
            owner = store.register('film-auto@test.local','long safe password')
            company = store.create_company(owner,'Film','liem_movie_v1')
            vault = WorkflowVault(root,company,str(uuid4()))
            vault.prepare('fixture')
            run = str(uuid4())
            vault.create_run(run,'Phim','Brief',('brief','story','episode','shots','characters',
                'environment','package','takes','edit','music','master'),1,review_mode='manager')
            with vault.connect() as db:
                db.execute("UPDATE steps SET state='queued' WHERE run_id=? AND step_key IN ('shots','takes')",(run,))
            shot_id,_ = vault.save_artifact(run,'shots','shots',b'{}','json','application/json')
            vault.review_step(run,'shots',{'artifact_id':shot_id,'shots':[
                {'key':'S01','prompt':'Cảnh thứ nhất tại ngôi nhà xanh','seconds':5},
                {'key':'S02','prompt':'Cảnh thứ hai tại ngôi nhà xanh','seconds':6}]})
            vault.approve_step(run,'shots',reviewer_id='test-manager',reason='Đủ shot')
            image_id,_ = vault.save_artifact(run,'characters','images',b'png','png','image/png',
                                             metadata={'approved':True})
            with patch.object(store,'_direct_profile',return_value={'provider':'code'}), \
                 patch.object(store,'render_direct_code_shot') as render:
                self.assertTrue(advance_direct_media(store,vault,run,'takes',owner,vault.revision_id))
                self.assertEqual(render.call_args.args[-1],'S01')
                self.assertEqual(render.call_args.args[4],image_id)
            self.assertEqual(vault.step(run,'takes')['state'],'queued')

    def test_direct_film_charge_uses_actual_receipt_once(self):
        with tempfile.TemporaryDirectory() as root, patch.dict(os.environ,{'DIRECT_FILM_CREDITS_PER_USD':'1000'}):
            store = Store(Path(root)/'main.sqlite3')
            owner = store.register('film-charge@test.local','long safe password')
            company = store.create_company(owner,'Film','liem_movie_v1')
            vault = WorkflowVault(root,company,str(uuid4()))
            vault.prepare('fixture')
            run = str(uuid4())
            vault.create_run(run,'Phim','Brief',('brief','story','episode','shots','characters',
                'environment','package','takes','edit','music','master'),1)
            with store.connect() as db:
                db.execute('BEGIN IMMEDIATE')
                store._credit_event(db,owner,'test-topup',1000,0,'Test')
            request = vault.reserve_provider_request(run,'review_brief','fixture','model',{},0.1)
            hold_direct_charge(store,owner,vault,run,request)
            vault.update_provider_request(run,request,'succeeded',receipt={'usage':{}},actual_usd=0.04)
            with patch.dict(os.environ,{'DIRECT_FILM_CREDITS_PER_USD':'2000'}):
                self.assertTrue(reconcile_direct_charge(store))
            self.assertFalse(reconcile_direct_charge(store))
            with store.connect() as db:
                charge = db.execute('SELECT * FROM direct_film_charges WHERE request_id=?',(request,)).fetchone()
            self.assertEqual((charge['credits'],charge['charged_credits'],charge['actual_usd']),
                             (100,40,0.04))
            wallet = store.credit_wallet(owner)
            self.assertEqual((wallet['balance'],wallet['held']), (960,0))

    def test_office_presence_reads_only_direct_film_step_metadata(self):
        with tempfile.TemporaryDirectory() as root:
            store = Store(Path(root)/'main.sqlite3')
            owner = store.register('presence-film@test.local','long safe password')
            company = store.create_company(owner,'Film','liem_movie_v1')
            worker = next(a for a in store.agents_all(owner,company) if a['studio_key']=='An')
            vault = WorkflowVault(root,company,str(uuid4()))
            vault.prepare('fixture')
            run = str(uuid4())
            vault.create_run(run,'Phim riêng','Nội dung bí mật',('brief','story','episode','shots',
                'characters','environment','package','takes','edit','music','master'))
            with store.connect() as db:
                db.execute('INSERT INTO workflow_vaults(company_id,revision_id,relative_path) VALUES(?,?,?)',
                           (company,vault.revision_id,str(vault.folder.relative_to(Path(root)))))
            with vault.connect() as db:
                db.execute("UPDATE steps SET state='running',agent_id=? WHERE run_id=? AND step_key='brief'",
                           (worker['id'],run))
            team,_ = store.company_team(owner,company)
            person = next(a for a in team if a['id']==worker['id'])
            self.assertEqual(person['work']['kind'],'direct_film')
            self.assertTrue(person['busy'])
            self.assertNotIn('Nội dung bí mật',json.dumps(person['work'],ensure_ascii=False))

    def test_direct_film_internal_worker_answers_with_saved_receipt(self):
        with tempfile.TemporaryDirectory() as root:
            store = Store(Path(root)/'main.sqlite3')
            owner = store.register('film-question@test.local','long safe password')
            company = store.create_company(owner,'Film','liem_movie_v1')
            vault = WorkflowVault(root,company,str(uuid4()))
            vault.prepare('fixture')
            run = str(uuid4())
            vault.create_run(run,'Phim','Brief',('brief','story','episode','shots','characters',
                'environment','package','takes','edit','music','master'),10)
            with store.connect() as db:
                db.execute('INSERT INTO workflow_vaults(company_id,revision_id,relative_path) VALUES(?,?,?)',
                           (company,vault.revision_id,str(vault.folder.relative_to(Path(root)))))
            with vault.connect() as db:
                db.execute("UPDATE steps SET state='running' WHERE run_id=? AND step_key='story'",(run,))
            question,_ = vault.ask_question(run,'story','Địa điểm quay được chốt ở đâu?',
                                            ['Hà Nội','Huế'],'dept-test','agent-test')
            model = {'id':str(uuid4()),'base_url':'http://ollama:11434/v1','model_name':'fixture',
                     'modality':'text','pricing_confirmed':1,'output_token_limit':1024,
                     'input_cost_per_million':0,'output_cost_per_million':0}
            response = {'id':'receipt-test','choices':[{'message':{'content':json.dumps(
                {'type':'result','result':'Quay tại Huế theo brief đã chốt.'},ensure_ascii=False)}}],
                'usage':{'prompt_tokens':10,'completion_tokens':10}}
            with patch('ai_neo.direct_film.agent_worker._model',return_value=(model,{})), \
                 patch('ai_neo.direct_film.clarifications.model_token',return_value='token'), \
                 patch('ai_neo.direct_film.clarifications.request_json',return_value=response) as api, \
                 patch.object(store,'_hold_direct_request'):
                self.assertTrue(internal_film_once(store))
                api.assert_called_once()
            self.assertEqual(vault.questions(run)[0]['status'],'answered')
            self.assertEqual(vault.step(run,'story')['state'],'queued')
            with vault.connect() as db:
                receipt = db.execute('SELECT receipt_json FROM provider_requests WHERE id=?',
                                     (vault.questions(run)[0]['provider_request_id'],)).fetchone()[0]
            self.assertIn('Huế',receipt)

    def test_internal_question_waits_for_room_then_owner_and_preserves_answer(self):
        with tempfile.TemporaryDirectory() as root:
            vault = WorkflowVault(root,str(uuid4()),str(uuid4()))
            vault.prepare('fixture')
            run = str(uuid4())
            vault.create_run(run,'Phim','Brief',('brief','story','episode','shots','characters',
                'environment','package','takes','edit','music','master'))
            with vault.connect() as db:
                db.execute("UPDATE steps SET state='running' WHERE run_id=? AND step_key='story'",(run,))
            question,status = vault.ask_question(run,'story','Bối cảnh ở thành phố nào?',
                ['Hà Nội','Đà Nẵng'],'department-test','agent-test')
            self.assertEqual(status,'pending')
            with vault.connect() as db:
                db.execute("UPDATE film_questions SET status='running' WHERE id=?",(question,))
            vault.answer_question(run,question,'Hà Nội')
            self.assertEqual(vault.step(run,'story')['state'],'queued')
            packet = json.loads(vault.step(run,'story')['request_json'])
            self.assertEqual(packet['clarifications'][0]['source'],'internal')
            with vault.connect() as db:
                db.execute("UPDATE steps SET state='running' WHERE run_id=? AND step_key='story'",(run,))
            question,status = vault.ask_question(run,'story','Khách muốn tỷ lệ khung hình nào?',
                ['9:16','16:9'],'','')
            self.assertEqual(status,'waiting_owner')
            vault.answer_question(run,question,'9:16',owner=True)
            self.assertEqual(vault.step(run,'story')['state'],'queued')
            self.assertEqual(len(json.loads(vault.step(run,'story')['request_json'])['clarifications']),2)

    def test_shot_manifest_blocks_missing_duplicate_and_wrong_order(self):
        with tempfile.TemporaryDirectory() as root:
            vault = WorkflowVault(root,str(uuid4()),str(uuid4()))
            vault.prepare('fixture')
            run = str(uuid4())
            keys = ('brief','story','episode','shots','characters','environment',
                    'package','takes','edit','music','master')
            vault.create_run(run,'Phim hai shot','Brief',keys)
            with vault.connect() as db:
                db.execute("UPDATE steps SET state='queued' WHERE run_id=? AND step_key='shots'",(run,))
            shot_artifact,_ = vault.save_artifact(run,'shots','shots',b'{}','json','application/json')
            manifest = [{'key':'S01','prompt':'Khung hình đầu tiên ở sân vườn','seconds':5},
                        {'key':'S02','prompt':'Khung hình thứ hai ở sân vườn','seconds':6}]
            vault.review_step(run,'shots',{'artifact_id':shot_artifact,'shots':manifest})
            vault.approve_step(run,'shots')
            self.assertEqual([item['shot_key'] for item in vault.shot_manifest(run)],['S01','S02'])
            with vault.connect() as db:
                db.execute("UPDATE steps SET state='queued' WHERE run_id=? AND step_key='takes'",(run,))
            first,_ = vault.save_artifact(run,'takes','takes',b'clip-1','mp4','video/mp4',
                                          metadata={'shot_key':'S01'})
            vault.review_step(run,'takes',{'artifact_id':first})
            with self.assertRaisesRegex(ValueError,'đúng một asset'):
                vault.approve_step(run,'takes')
            second,_ = vault.save_artifact(run,'takes','takes',b'clip-2','mp4','video/mp4',
                                           metadata={'shot_key':'S01'})
            vault.review_step(run,'takes',{'artifact_id':second})
            with self.assertRaisesRegex(ValueError,'đúng một asset'):
                vault.approve_step(run,'takes')
            with vault.connect() as db:
                db.execute("UPDATE artifacts SET metadata_json=? WHERE id=?",
                           (json.dumps({'shot_key':'S02'}),second))
            vault.approve_step(run,'takes')
            self.assertEqual(vault.step(run,'takes')['state'],'done')

    def test_owner_replaces_one_shot_draft_without_erasing_other_shots(self):
        with tempfile.TemporaryDirectory() as root:
            vault = WorkflowVault(root,str(uuid4()),str(uuid4()))
            vault.prepare('fixture')
            run = str(uuid4())
            vault.create_run(run,'Phim','Brief',('brief','story','episode','shots','characters',
                'environment','package','takes','edit','music','master'))
            with vault.connect() as db:
                db.execute("UPDATE steps SET state='queued' WHERE run_id=? AND step_key='takes'",(run,))
            first,_ = vault.save_artifact(run,'takes','takes',b'first','mp4','video/mp4',
                                          metadata={'shot_key':'S01'})
            second,_ = vault.save_artifact(run,'takes','takes',b'second','mp4','video/mp4',
                                           metadata={'shot_key':'S02'})
            vault.review_step(run,'takes',{'artifact_id':first})
            vault.review_step(run,'takes',{'artifact_id':second})
            vault.remove_shot_draft(run,'takes',first)
            result = json.loads(vault.step(run,'takes')['result_json'])
            self.assertEqual(result['artifact_ids'],[second])
            self.assertTrue(json.loads(vault.artifact(run,first)[0]['metadata_json'])['superseded'])
            replacement,_ = vault.save_artifact(run,'takes','takes',b'replacement','mp4','video/mp4',
                                                metadata={'shot_key':'S01'})
            vault.review_step(run,'takes',{'artifact_id':replacement})
            self.assertEqual(json.loads(vault.step(run,'takes')['result_json'])['artifact_ids'],
                             [second,replacement])

    def test_manager_receipt_reconciles_without_calling_model_again(self):
        with tempfile.TemporaryDirectory() as root:
            vault = WorkflowVault(root,str(uuid4()),str(uuid4()))
            vault.prepare('fixture')
            run = str(uuid4())
            vault.create_run(run,'Phim','Brief',('brief','story','episode','shots','characters',
                'environment','package','takes','edit','music','master'),10,review_mode='manager')
            with vault.connect() as db:
                db.execute("UPDATE steps SET state='queued' WHERE run_id=? AND step_key='brief'",(run,))
            artifact,_ = vault.save_artifact(run,'brief','brief',b'{}','json','application/json')
            vault.review_step(run,'brief',{'artifact_id':artifact})
            request = vault.reserve_provider_request(run,'review_brief','fixture','model',{},0)
            vault.update_provider_request(run,request,'succeeded',receipt={
                'decision':'approved','reason':'Đủ thông tin','reviewer_id':'manager-fixture'})
            self.assertEqual(vault.reconcile_manager_review(run,'brief'),'approved')
            self.assertEqual(vault.reconcile_manager_review(run,'brief'),'already_applied')
            self.assertEqual(len(vault.review_decisions(run)),1)

    def test_manager_review_is_audited_and_step_six_prompt_is_bounded(self):
        with tempfile.TemporaryDirectory() as root:
            store = Store(Path(root)/'main.sqlite3')
            owner = store.register('manager-fixture@test.local','long safe password')
            company = store.create_company(owner,'Studio','liem_movie_v1')
            vault = WorkflowVault(root,company,str(uuid4()))
            vault.prepare('n8n-fixture')
            run = str(uuid4())
            keys = ('brief','story','episode','shots','characters','environment',
                    'package','takes','edit','music','master')
            vault.create_run(run,'Phim','B'*12000,keys,10,review_mode='manager')
            with vault.connect() as db:
                for key in ('shots','characters','environment'):
                    db.execute("UPDATE steps SET state='done',review_state='approved',result_json=? WHERE run_id=? AND step_key=?",
                               (json.dumps({'text':'N'*25000,'artifact_id':str(uuid4())}),run,key))
                db.executemany('''INSERT INTO shot_manifest(run_id,shot_key,prompt,seconds,source_attempt,position)
                    VALUES (?,?,?,?,?,?)''',[(run,'S01','Cảnh đầu ngoài trời.',5,0,0),
                                             (run,'S02','Cảnh cuối trong nhà.',6,0,1)])
                db.execute("UPDATE steps SET state='queued',agent_id=? WHERE run_id=? AND step_key='package'",
                           (str(uuid4()),run))
            prompt = direct_prompt(vault,run,'package',{'role_title':'Phối cảnh',
                'department_name':'Mỹ thuật'}, {'version':1,'content':'S'*12000})
            self.assertLess(len(prompt.encode()),50000)
            self.assertIn('S01',prompt)
            self.assertIn('S02',prompt)
            artifact,_ = vault.save_artifact(run,'package','script',b'{"text":"OK"}','json','application/json')
            vault.review_step(run,'package',{'artifact_id':artifact,'text':'Gói prompt hợp lệ'})
            with self.assertRaises(ValueError):
                vault.approve_step(run,'package')
            reviewer = str(uuid4())
            model = {'id':str(uuid4()),'base_url':'https://example.test/v1','model_name':'test-model',
                     'output_token_limit':512,'input_cost_per_million':0,'output_cost_per_million':0}
            answer = {'choices':[{'message':{'content':'{"decision":"approve","reason":"Đủ chứng cứ"}'}}],
                      'usage':{'prompt_tokens':100,'completion_tokens':20}}
            with patch('ai_neo.direct_film.manager_worker._reviewer',return_value=(
                    {'id':reviewer,'name':'Trưởng phòng','department_name':'Mỹ thuật'},model,owner)), \
                 patch('ai_neo.direct_film.manager_worker.model_token',return_value='token'), \
                 patch('ai_neo.direct_film.manager_worker.request_json',return_value=answer), \
                 patch.object(store,'_hold_direct_request'):
                manager_review(store,vault,{'run_id':run,'step_key':'package','agent_id':str(uuid4())})
            self.assertEqual(vault.step(run,'package')['state'],'done')
            self.assertEqual(vault.review_decisions(run)[0]['reviewer_id'],reviewer)
            self.assertGreater(vault.live_revision(),0)

            rejected_run = str(uuid4())
            vault.create_run(rejected_run,'Phim khác','Brief',keys,10,review_mode='manager')
            with vault.connect() as db:
                db.execute("UPDATE steps SET state='queued' WHERE run_id=? AND step_key='brief'",(rejected_run,))
            rejected_artifact,_ = vault.save_artifact(rejected_run,'brief','brief',b'{}','json','application/json')
            vault.review_step(rejected_run,'brief',{'artifact_id':rejected_artifact})
            vault.manager_decide(rejected_run,'brief',reviewer,'rejected','Thiếu phạm vi')
            vault.retry_waiting_step(rejected_run,'brief')
            self.assertEqual(vault.step(rejected_run,'brief')['attempt'],1)
            self.assertEqual(vault.step(rejected_run,'brief')['state'],'queued')
            with store.connect() as db:
                db.execute("INSERT INTO workflow_vaults(company_id,revision_id,relative_path) VALUES(?,?,?)",
                           (company,vault.revision_id,str(vault.folder.relative_to(Path(root)))))
            with vault.connect() as db:
                db.execute("UPDATE steps SET state='waiting_model',error='Phiếu model quá lớn.' WHERE run_id=? AND step_key='brief'",
                           (rejected_run,))
            recover_direct_agents(store)
            self.assertEqual(vault.step(rejected_run,'brief')['state'],'queued')

    def test_existing_revision_gains_aspect_ratio_without_losing_run(self):
        with tempfile.TemporaryDirectory() as root:
            vault = WorkflowVault(root,str(uuid4()),str(uuid4()))
            vault.prepare('n8n-fixture')
            run = str(uuid4())
            vault.create_run(run,'Phim cũ','Brief',('brief','story','episode','shots','characters',
                'environment','package','takes','edit','music','master'))
            with vault.connect() as db:
                db.execute('ALTER TABLE runs DROP COLUMN aspect_ratio')
            manifest = vault.folder/'manifest.json'
            content = json.loads(manifest.read_text())
            content['schema_version'] = 5
            manifest.write_text(json.dumps(content))
            vault.prepare('n8n-fixture')
            self.assertEqual(vault.run(run)[0]['aspect_ratio'],'16:9')
            vault.set_aspect_ratio(run,'9:16')
            self.assertEqual(vault.run(run)[0]['aspect_ratio'],'9:16')
            vault.save_artifact(run,'takes','takes',b'mp4-fixture','mp4','video/mp4')
            with self.assertRaises(ValueError):
                vault.set_aspect_ratio(run,'16:9')

    def test_vertical_film_dimensions(self):
        self.assertEqual(video_size('9:16'),(720,1280))
        self.assertEqual(video_size('16:9'),(1280,720))
        with self.assertRaises(ValueError):
            video_size('1:1')

    def test_shot_subtitles_shift_to_master_timeline(self):
        with tempfile.TemporaryDirectory() as root:
            first, second = Path(root)/'one.srt',Path(root)/'two.srt'
            first.write_text('1\n00:00:00,100 --> 00:00:00,800\nXin chào\n')
            second.write_text('1\n00:00:00,200 --> 00:00:00,900\nTạm biệt\n')
            merged = combine_shot_subtitles([first,second],[1.0,1.0])
            self.assertIn('00:00:01,200 --> 00:00:01,900',merged)
            self.assertIn('Tạm biệt',merged)

    def test_multiple_shots_are_reviewed_as_one_step(self):
        with tempfile.TemporaryDirectory() as root:
            vault = WorkflowVault(root,str(uuid4()),str(uuid4()))
            vault.prepare('n8n-fixture')
            run = str(uuid4())
            vault.create_run(run,'Phim','Brief',('brief','story','episode','shots','characters',
                'environment','package','takes','edit','music','master'))
            with vault.connect() as db:
                db.execute("UPDATE steps SET state='queued' WHERE run_id=? AND step_key='takes'",(run,))
            assets = []
            for number in (1,2):
                artifact,_ = vault.save_artifact(run,'takes','takes',f'clip-{number}'.encode(),
                    'mp4','video/mp4')
                vault.review_step(run,'takes',{'artifact_id':artifact})
                assets.append(artifact)
            self.assertEqual(json.loads(vault.step(run,'takes')['result_json'])['artifact_ids'],assets)
            pending = vault.reserve_provider_request(run,'takes','test','model',{},0)
            with self.assertRaises(ValueError):
                vault.approve_step(run,'takes')
            vault.update_provider_request(run,pending,'failed',actual_usd=0)
            vault.approve_step(run,'takes')
            for artifact in assets:
                self.assertTrue(json.loads(vault.artifact(run,artifact)[0]['metadata_json'])['approved'])

    def test_revision_isolation_and_artifact_integrity(self):
        with tempfile.TemporaryDirectory() as root:
            company, first, second, run = (str(uuid4()) for _ in range(4))
            one = WorkflowVault(root, company, first)
            two = WorkflowVault(root, company, second)
            one.prepare('n8n-1')
            two.prepare('n8n-2')
            one.create_run(run, 'Một phim', 'Brief riêng',
                           ('brief','story','episode','shots','characters','environment',
                            'package','takes','edit','music','master'))
            asset_id, path = one.save_artifact(run,'characters','images',b'\x89PNG\r\n\x1a\nfixture','png','image/png')
            self.assertEqual(one.artifact_path(run,asset_id),path)
            with self.assertRaises(ValueError):
                two.artifact_path(run,asset_id)
            with self.assertRaises(ValueError):
                one.save_artifact(run,'characters','../other',b'data','png','image/png')
            with self.assertRaises(ValueError):
                WorkflowVault(root,'../company',first)
            backup = one.backup(Path(root)/'backup.sqlite3')
            with closing(sqlite3.connect(backup)) as db:
                self.assertEqual(db.execute('SELECT brief FROM runs').fetchone()[0],'Brief riêng')
            archive = Path(root)/'revision-backup'
            backup_revision(root,company,first,archive)
            self.assertEqual(len(verify_archive(archive)['files']),3)
            restored = restore_revision(archive,Path(root)/'restored-data')
            self.assertTrue((restored/'workflow.sqlite3').is_file())
            with self.assertRaises(ValueError):
                restore_revision(archive,Path(root)/'restored-data')
            path.write_bytes(b'changed')
            with self.assertRaises(ValueError):
                one.artifact_path(run,asset_id)


class FilmModelProfileTests(unittest.TestCase):
    def test_admin_configures_model_without_key_and_user_cannot_write(self):
        with tempfile.TemporaryDirectory() as root:
            store = Store(Path(root)/'main.sqlite3')
            admin = store.register('film-admin@test.local','long safe password')
            member = store.register('film-user@test.local','long safe password')
            with store.connect() as db:
                db.execute("UPDATE users SET role='admin' WHERE id=?", (admin,))
            company = store.create_company(admin,'Studio','liem_movie_v1')
            with patch.dict(os.environ, {'FILM_MCP_ENABLED':'false'}):
                profile = store.save_film_model_profile(admin,company,'byteplus','Seedance',
                    'seedance-model','https://ark.ap-southeast.bytepluses.com/api/v3',0.08)
                row = store.film_model_profiles(admin,company)[0]
                self.assertEqual(row['id'],profile)
                self.assertEqual(row['enabled'],0)
                with self.assertRaises(ValueError):
                    store.update_film_model_profile(admin,company,profile,0.08,confirmed=True,enabled=True)
                with patch.dict(os.environ, {'DIRECT_FILM_KEY_ENCRYPTION_KEY':Fernet.generate_key().decode()}):
                    store.update_film_model_profile(admin,company,profile,0.08,
                        api_key='test-key',confirmed=True,enabled=True)
                    with store.connect() as db:
                        encrypted = db.execute('SELECT api_key FROM film_model_profiles WHERE id=?',
                                               (profile,)).fetchone()[0]
                    self.assertNotIn('test-key',encrypted)
                    self.assertEqual(reveal(encrypted),'test-key')
                    store.assign_film_model_profile(admin,company,'takes',profile)
                    self.assertEqual(store._direct_profile(admin,company,'takes')['api_key'],'test-key')
                with patch.dict(os.environ, {'DIRECT_FILM_KEY_ENCRYPTION_KEY':Fernet.generate_key().decode()}):
                    with self.assertRaises(ValueError):
                        store._direct_profile(admin,company,'takes')
                self.assertEqual(store.film_model_profiles(admin,company)[0]['step_key'],'takes')
                with self.assertRaises(NotFound):
                    store.save_film_model_profile(member,company,'code','Code','ffmpeg','local://ffmpeg',0)

    def test_legacy_plaintext_key_is_upgraded_only_with_server_secret(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root)/'main.sqlite3'
            with patch.dict(os.environ, {'DIRECT_FILM_KEY_ENCRYPTION_KEY':''}):
                store = Store(path)
                admin = store.register('key-admin@test.local','long safe password')
                with store.connect() as db:
                    db.execute("UPDATE users SET role='admin' WHERE id=?",(admin,))
                company = store.create_company(admin,'Film','liem_movie_v1')
                profile = store.save_film_model_profile(admin,company,'lyria','Music',
                    'lyria-3.5','https://generativelanguage.googleapis.com/v1beta',0.08)
                with store.connect() as db:
                    db.execute("UPDATE film_model_profiles SET api_key='legacy-test-secret' WHERE id=?",
                               (profile,))
                with self.assertRaises(ValueError):
                    store.update_film_model_profile(admin,company,profile,0.08,confirmed=True,enabled=True)
            with patch.dict(os.environ, {'DIRECT_FILM_KEY_ENCRYPTION_KEY':Fernet.generate_key().decode()}):
                upgraded = Store(path)
                with upgraded.connect() as db:
                    encrypted = db.execute('SELECT api_key FROM film_model_profiles WHERE id=?',
                                           (profile,)).fetchone()[0]
                self.assertNotIn('legacy-test-secret',encrypted)
                self.assertEqual(reveal(encrypted),'legacy-test-secret')
                upgraded.update_film_model_profile(admin,company,profile,0.08,
                                                   confirmed=True,enabled=True)

    def test_disabled_gateway_freezes_existing_plan_without_losing_results(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root)/'main.sqlite3'
            with patch('ai_neo.film_mcp.config.legacy_film_enabled', return_value=True):
                store = Store(path)
                owner = store.register('owner@test.local','long safe password')
                company = store.create_company(owner,'Studio','liem_movie_v1')
                plan = store.create_studio_plan(owner,company,'Phim cũ','Brief cũ')
                with store.connect() as db:
                    db.execute("UPDATE workflow_jobs SET status='done',result_text='Kết quả đã duyệt' WHERE plan_id=? AND node_key='brief'",(plan,))
            with patch.dict(os.environ, {'FILM_MCP_ENABLED':'false'}):
                frozen = Store(path)
                with frozen.connect() as db:
                    row = db.execute('SELECT frozen_at,film_sync_enabled FROM studio_plans WHERE id=?',(plan,)).fetchone()
                    result = db.execute("SELECT result_text FROM workflow_jobs WHERE plan_id=? AND node_key='brief'",(plan,)).fetchone()[0]
                self.assertTrue(row['frozen_at'])
                self.assertEqual(row['film_sync_enabled'],0)
                self.assertEqual(result,'Kết quả đã duyệt')
                self.assertFalse(film_sync_once(frozen))


class DirectFilmRunTests(unittest.TestCase):
    def test_frozen_plan_moves_approved_text_once_without_api_call(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root)/'main.sqlite3'
            with patch('ai_neo.film_mcp.config.legacy_film_enabled', return_value=True):
                store = Store(path)
                owner = store.register('legacy-owner@test.local','long safe password')
                company = store.create_company(owner,'Legacy Studio','liem_movie_v1')
                plan_id = store.create_studio_plan(owner,company,'Phim cũ','Brief cũ')
                with store.connect() as db:
                    db.execute("UPDATE workflow_jobs SET status='done',result_text='Brief đã duyệt' "
                               "WHERE plan_id=? AND node_key='brief'",(plan_id,))
                    flow = db.execute('SELECT workflow_id FROM company_workflows WHERE company_id=?',
                                      (company,)).fetchone()[0]
                    spec = baseline(db,company)
                    revision = str(uuid4())
                    db.execute('''INSERT INTO workflow_revisions
                        (id,company_id,workflow_id,revision_no,spec_json,spec_hash,state,created_by)
                        VALUES(?,?,?,?,?,?,?,?)''',
                        (revision,company,flow,1,json.dumps(spec),digest(spec),'approved',owner))
                    db.execute('''INSERT INTO iso_releases
                        (revision_id,company_id,base_epoch,phase,compiler,remote_id)
                        VALUES(?,?,0,'active','test','n8n-fixture')''',(revision,company))
                    db.execute("UPDATE company_workflows SET execution_owner='n8n',active_revision_id=? "
                               "WHERE company_id=?",(revision,company))
            with patch.dict(os.environ, {'FILM_MCP_ENABLED':'false'}):
                store = Store(path)
                first = store.migrate_legacy_film_plan(owner,company,plan_id)
                second = store.migrate_legacy_film_plan(owner,company,plan_id)
            self.assertEqual(first,second)
            vault = store.direct_film_vault(owner,company,revision)
            self.assertEqual(vault.step(first[1],'brief')['state'],'done')
            self.assertEqual(json.loads(vault.step(first[1],'brief')['result_json'])['text'],
                             'Brief đã duyệt')
            with vault.connect() as db:
                self.assertEqual(db.execute('SELECT COUNT(*) FROM provider_requests').fetchone()[0],0)
                self.assertEqual(db.execute('SELECT COUNT(*) FROM events WHERE kind="run.started"').fetchone()[0],1)

    def test_run_content_stays_in_revision_vault_and_tenant_access_is_checked(self):
        with tempfile.TemporaryDirectory() as root:
            store = Store(Path(root)/'main.sqlite3')
            owner = store.register('run-owner@test.local','long safe password')
            stranger = store.register('run-stranger@test.local','long safe password')
            company = store.create_company(owner,'Direct Studio','liem_movie_v1')
            revision = str(uuid4())
            with store.connect() as db:
                flow = db.execute('SELECT workflow_id FROM company_workflows WHERE company_id=?',(company,)).fetchone()[0]
                spec = baseline(db,company)
                db.execute('''INSERT INTO workflow_revisions
                    (id,company_id,workflow_id,revision_no,spec_json,spec_hash,state,created_by)
                    VALUES(?,?,?,?,?,?,?,?)''',
                    (revision,company,flow,1,json.dumps(spec),digest(spec),'approved',owner))
                db.execute('''INSERT INTO iso_releases
                    (revision_id,company_id,base_epoch,phase,compiler,remote_id)
                    VALUES(?,?,0,'active','test','n8n-fixture')''',(revision,company))
                db.execute("UPDATE company_workflows SET execution_owner='n8n',active_revision_id=? WHERE company_id=?",
                           (revision,company))
            actual_revision, run_id = store.create_direct_film_run(owner,company,'Phim riêng','Brief chỉ ở vault')
            self.assertEqual(actual_revision,revision)
            image = store.upload_direct_film_asset(owner,company,revision,run_id,'characters',
                                                   b'\x89PNG\r\n\x1a\nfixture','image/png')
            run, _, artifacts = store.direct_film_run(owner,company,revision,run_id)
            self.assertEqual(run['brief'],'Brief chỉ ở vault')
            self.assertEqual(run['aspect_ratio'],'9:16')
            self.assertEqual(artifacts[0]['id'],image)
            vault = store.direct_film_vault(owner,company,revision)
            with vault.connect() as db:
                event = db.execute('SELECT id FROM events WHERE run_id=?',(run_id,)).fetchone()[0]
            command_id = f'{run_id}/brief/0/assign'
            envelope = {'event_id':event,'company_id':company,'revision_id':revision,
                        'run_id':run_id,'execution_id':'17','commands':[
                            {'step_key':'brief','attempt':0,'command_id':command_id}]}
            receipt = direct_callback(store,revision,envelope)
            self.assertEqual(receipt['commands'],[command_id])
            self.assertEqual(direct_callback(store,revision,envelope),receipt)
            self.assertEqual(vault.step(run_id,'brief')['state'],'queued')
            self.assertTrue(direct_agent_once(store))
            self.assertEqual(vault.step(run_id,'brief')['state'],'waiting_model')
            with vault.connect() as db:
                db.execute("UPDATE steps SET state='queued' WHERE run_id=? AND step_key='brief'",(run_id,))
            draft_id,_ = vault.save_artifact(run_id,'brief','brief',b'{"text":"Brief approved"}',
                                             'json','application/json')
            vault.review_step(run_id,'brief',{'artifact_id':draft_id,'text':'Brief approved'})
            vault.approve_step(run_id,'brief')
            self.assertEqual(vault.step(run_id,'brief')['state'],'done')
            with vault.connect() as db:
                next_event = db.execute("SELECT id FROM events WHERE run_id=? AND kind='step.done'",
                                        (run_id,)).fetchone()[0]
            story_id = f'{run_id}/story/0/assign'
            next_envelope = dict(envelope,event_id=next_event,execution_id='18',commands=[
                {'step_key':'story','attempt':0,'command_id':story_id}])
            self.assertEqual(direct_callback(store,revision,next_envelope)['commands'],[story_id])
            self.assertEqual(vault.step(run_id,'story')['state'],'queued')
            with vault.connect() as db:
                db.execute("UPDATE steps SET state='queued' WHERE run_id=? AND step_key='edit'",(run_id,))
            take_id,_ = vault.save_artifact(run_id,'takes','takes',b'fake mp4','mp4','video/mp4')
            subtitle_job = store.request_direct_transcription(owner,company,revision,run_id,take_id,
                                                              ['Lời chào'],caption_mode=True)
            with patch('ai_neo.direct_film.whisper_worker.probe',return_value=(2.0,{'audio','video'})):
                self.assertTrue(whisper_once(store))
            jobs = store.direct_transcription_jobs(owner,company,revision,run_id)
            self.assertEqual(jobs[0]['state'],'review')
            srt = vault.artifact_path(run_id,jobs[0]['srt_artifact_id']).read_text()
            self.assertIn('Lời chào',srt)
            approved = store.approve_direct_subtitle(owner,company,revision,run_id,subtitle_job,srt)
            self.assertEqual(vault.step(run_id,'edit')['state'],'review')
            self.assertTrue(vault.artifact(run_id,approved)[0]['metadata_json'])
            with store.connect() as db:
                self.assertFalse(db.execute("SELECT 1 FROM studio_plans WHERE brief LIKE '%Brief chỉ ở vault%'").fetchone())
                self.assertEqual(db.execute('SELECT relative_path FROM workflow_vaults WHERE revision_id=?',
                                            (revision,)).fetchone()[0],f'workflows/{company}/{revision}')
            with self.assertRaises(NotFound):
                store.direct_film_run(stranger,company,revision,run_id)
            with self.assertRaises(ValueError):
                store.upload_direct_film_asset(owner,company,revision,run_id,'music',b'not mp3','audio/mpeg')


class DirectProviderTests(unittest.TestCase):
    def test_credit_hold_and_settlement_follow_provider_receipt(self):
        with tempfile.TemporaryDirectory() as root, patch.dict(os.environ,
                {'DIRECT_FILM_CREDITS_PER_USD':'25000'}):
            store = Store(Path(root)/'main.sqlite3')
            owner = store.register('payer@test.local','long safe password')
            company = store.create_company(owner,'Billing Studio','liem_movie_v1')
            vault = WorkflowVault(root,company,str(uuid4()))
            vault.prepare('n8n-fixture')
            run = str(uuid4())
            vault.create_run(run,'Phim','Brief',('brief','story','episode','shots','characters',
                'environment','package','takes','edit','music','master'),budget_usd=1)
            with store.connect() as db:
                store._credit_event(db,owner,'test-topup',10000,0,'Nạp test')
            request = vault.reserve_provider_request(run,'takes','byteplus','model',{},0.10)
            hold_direct_charge(store,owner,vault,run,request)
            self.assertEqual(store.credit_wallet(owner)['held'],2500)
            vault.update_provider_request(run,request,'sent')
            vault.update_provider_request(run,request,'succeeded',receipt={'artifact_id':'fixture'})
            self.assertTrue(reconcile_direct_charge(store))
            wallet = store.credit_wallet(owner)
            self.assertEqual((wallet['balance'],wallet['held']),(7500,0))
            self.assertFalse(reconcile_direct_charge(store))

    def test_request_budget_is_reserved_before_network_and_failure_keeps_hold(self):
        with tempfile.TemporaryDirectory() as root:
            company, revision, run = (str(uuid4()) for _ in range(3))
            vault = WorkflowVault(root,company,revision)
            vault.prepare('n8n-fixture')
            vault.create_run(run,'Phim','Brief',('brief','story','episode','shots','characters',
                'environment','package','takes','edit','music','master'),budget_usd=0.15)
            first = vault.reserve_provider_request(run,'takes','byteplus','model',{'prompt':'shot'},0.10)
            vault.update_provider_request(run,first,'sent')
            vault.update_provider_request(run,first,'failed',error='HTTP 400')
            with self.assertRaises(ValueError):
                vault.reserve_provider_request(run,'takes','byteplus','model',{'prompt':'retry'},0.10)
            self.assertEqual(vault.provider_request(run,first)['reserved_usd'],0.10)

    def test_byteplus_vertex_and_lyria_contracts(self):
        profile = {'provider':'byteplus','model_name':'seedance-fixture',
                   'base_url':'https://ark.ap-southeast.bytepluses.com/api/v3','api_key':'test'}
        url, body, headers = providers.video_create(profile,'A quiet original scene',5,
                                                      image=b'\x89PNG',image_mime='image/png')
        self.assertTrue(url.endswith('/contents/generations/tasks'))
        self.assertEqual(body['content'][1]['role'],'first_frame')
        self.assertNotIn('test',json.dumps(body))
        with patch.object(providers,'vertex_token',return_value=('test-token','test-project')):
            vertex = dict(profile,provider='vertex_veo',model_name='veo-3.1-lite-generate-001')
            url, body, _ = providers.video_create(vertex,'A scene',8)
            self.assertIn('predictLongRunning',url)
            self.assertEqual(body['parameters']['durationSeconds'],8)
        import base64
        audio = base64.b64encode(b'ID3fixture').decode()
        self.assertEqual(providers.lyria_audio({'steps':[{'type':'model_output',
            'content':[{'type':'audio','data':audio}]}]}),b'ID3fixture')
