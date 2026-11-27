"""Company deletion keeps admin metadata and removes tenant jobs/files."""

from pathlib import Path
import json
import re
from unittest.mock import patch
from uuid import uuid4

from support.http import CompanyCase
from test_company_builder import blueprint
from ai_neo.store.company_deletion import _remove_remote
from ai_neo.store import NotFound


class CompanyDeletionTests(CompanyCase):
    def test_confirm_deletes_running_jobs_and_requires_current_preview(self):
        _, _, path = self.owner.create_company('Công ty đang chạy', 'empty')
        company = path.rsplit('/', 1)[-1]
        store = self.server.store
        owner = store.check_credentials('owner@example.com', 'a long test password')
        build = store.propose_company_build(owner, company, 'delete-running-plan', blueprint())
        store.decide_company_build(owner, company, build, store.company_builds(owner, company)[0]['spec_hash'], 'apply')
        with store.connect() as db:
            step = db.execute('SELECT id FROM workflow_steps WHERE company_id=? LIMIT 1', (company,)).fetchone()[0]
            db.execute("INSERT INTO workflow_jobs(id,company_id,title,brief,step_id,status) VALUES('running-delete-job',?,?,?,?, 'running')",
                       (company, 'Làm video', 'Không hiện nội dung bí mật', step))
            db.execute("INSERT INTO background_worker_slots VALUES('active-slot',?,'worker-test',9999999999)", (company,))
        status, page, _ = self.owner.post(path + '/delete', confirmation='Công ty đang chạy')
        self.assertEqual(status, 400)
        self.assertIn('Làm video', page)
        self.assertIn('worker-test', page)
        self.assertNotIn('Không hiện nội dung bí mật', page)
        token = re.search(r'name="confirm_active" value="([0-9a-f]{64})"', page).group(1)
        self.assertEqual(self.visitor('foreign-delete@example.test').post(path + '/delete',
            confirmation='Công ty đang chạy', confirm_active=token)[0], 404)
        with store.connect() as db:
            db.execute("INSERT INTO background_worker_slots VALUES('second-slot',?,'mới',9999999999)", (company,))
        status, changed, _ = self.owner.post(path + '/delete', confirmation='Công ty đang chạy', confirm_active=token)
        self.assertEqual(status, 400)
        self.assertIn('Danh sách đã thay đổi', changed)
        token = re.search(r'name="confirm_active" value="([0-9a-f]{64})"', changed).group(1)
        self.assertEqual(self.owner.post(path + '/delete', confirmation='Công ty đang chạy', confirm_active=token)[0], 200)
        with store.connect() as db:
            self.assertFalse(db.execute('SELECT 1 FROM companies WHERE id=?', (company,)).fetchone())
            self.assertFalse(db.execute("SELECT 1 FROM workflow_jobs WHERE id='running-delete-job'").fetchone())
            self.assertFalse(db.execute('SELECT 1 FROM background_worker_slots WHERE company_id=?', (company,)).fetchone())
        with self.assertRaises(NotFound):
            store.save_artifact(company, 'running-delete-job', b'late output', 'png')
        self.assertFalse((store.path.parent / 'artifacts' / company).exists())

    def test_confirm_deletion_preserves_pending_credit_for_admin_reconciliation(self):
        from ai_neo.direct_film.vault import WorkflowVault
        _, _, path = self.owner.create_company('Công ty giữ credit', 'empty')
        company = path.rsplit('/', 1)[-1]
        store = self.server.store
        owner = store.check_credentials('owner@example.com', 'a long test password')
        revision, run = str(uuid4()), str(uuid4())
        vault = WorkflowVault(store.path.parent, company, revision)
        vault.prepare('fixture')
        vault.create_run(run, 'Video đang tạo', 'Brief', ('brief','story','episode','shots','characters',
            'environment','package','takes','edit','music','master'), budget_usd=2)
        request = vault.reserve_provider_request(run, 'takes', 'provider-test', 'video-model', {}, 0.3)
        image_request = str(uuid4())
        with vault.connect() as db:
            db.execute("UPDATE provider_requests SET state='sent',provider_job_id='remote-job-123' WHERE id=?", (request,))
            db.execute("UPDATE steps SET state='running' WHERE run_id=? AND step_key='takes'", (run,))
        with store.connect() as db:
            db.execute('INSERT INTO workflow_vaults(company_id,revision_id,relative_path) VALUES(?,?,?)',
                       (company, revision, vault.folder.relative_to(store.path.parent).as_posix()))
            store._credit_event(db, owner, 'fixture-topup:' + request, 1000, 0, 'Nạp thử')
            store._credit_event(db, owner, 'fixture-hold:' + request, 0, 300, 'Giữ thử')
            store._credit_event(db, owner, 'fixture-hold:' + image_request, 0, 100, 'Giữ ảnh thử')
            db.execute('''INSERT INTO direct_film_charges
                (request_id,user_id,company_id,revision_id,run_id,step_key,attempt,reserved_usd,credits)
                VALUES(?,?,?,?,?,'takes',1,0.3,300)''', (request, owner, company, revision, run))
            db.execute('''INSERT INTO billing_image_purchases
                (id,user_id,company_id,project_id,request_key,request_hash,model,sale_usd,provider_usd,
                 exchange_vnd,credits,admin_exempt,price_revision,status,remote_job_id)
                VALUES(?,?,?,'project','request','hash','image-model',1,1,1,100,0,1,'submitted','image-job')''',
                (image_request, owner, company))
        status, page, _ = self.owner.post(path + '/delete', confirmation='Công ty giữ credit')
        self.assertEqual(status, 400)
        self.assertIn('Credit phim đang giữ', page)
        self.assertIn('Credit ảnh đang giữ', page)
        self.assertIn('Bước phim', page)
        token = re.search(r'name="confirm_active" value="([0-9a-f]{64})"', page).group(1)
        self.assertEqual(self.owner.post(path + '/delete', confirmation='Công ty giữ credit', confirm_active=token)[0], 200)
        self.assertEqual(store.credit_wallet(owner)['held'], 400)
        admin, admin_id, _ = self.quota_admin()
        hold_id = 'direct:' + request
        self.assertIn(hold_id, admin.request('/admin/deleted-companies')[1])
        self.assertIn('remote-job-123', admin.request('/admin/deleted-companies')[1])
        self.assertEqual(self.owner.post('/admin/deleted-company-holds/' + hold_id + '/settle', charged='200', reason='Đã đối soát với provider')[0], 404)
        self.assertEqual(admin.post('/admin/deleted-company-holds/' + hold_id + '/settle', charged='301', reason='Đã đối soát với provider')[0], 400)
        self.assertEqual(admin.post('/admin/deleted-company-holds/' + hold_id + '/settle', charged='200', reason='Đã đối soát với provider')[0], 200)
        self.assertEqual(admin.post('/admin/deleted-company-holds/' + hold_id + '/settle', charged='200', reason='Đã đối soát với provider')[0], 400)
        self.assertEqual(store.credit_wallet(owner)['held'], 100)
        image_hold = 'image:' + image_request
        self.assertEqual(admin.post('/admin/deleted-company-holds/' + image_hold + '/settle', charged='0', reason='Provider xác nhận thất bại')[0], 200)
        self.assertEqual((store.credit_wallet(owner)['balance'], store.credit_wallet(owner)['held']), (800, 0))
        with store.connect() as db:
            self.assertEqual(db.execute('SELECT status FROM deleted_company_pending_holds WHERE id=?', (hold_id,)).fetchone()[0], 'settled')

    def test_unpublish_failure_does_not_silently_orphan_workflow(self):
        missing = ValueError('Không tìm thấy workflow hoặc credential trong n8n.')
        with patch('ai_neo.n8n.client.fetch_workflow_data', return_value={'active':True}), \
             patch('ai_neo.n8n.client.unpublish_workflow', side_effect=missing), \
             patch('ai_neo.n8n.client.delete_resource') as delete:
            with self.assertRaises(ValueError):
                _remove_remote('workflows', 'remote-test')
            delete.assert_not_called()

    def test_admin_can_delete_another_users_company(self):
        _, _, path = self.owner.create_company('Công ty admin dọn', 'empty')
        company = path.rsplit('/', 1)[-1]
        admin, _, _ = self.quota_admin()
        self.assertIn('Xóa công ty và dữ liệu', admin.request('/admin/n8n/' + company)[1])
        self.assertEqual(admin.post(path + '/delete', confirmation='Công ty admin dọn')[0], 200)
        self.assertIn('company.deleted', admin.request('/admin/deleted-companies')[1])

    def test_delete_film_company_cascades_blueprint(self):
        _, _, path = self.owner.create_company('Phim tạm', 'liem_movie_v1')
        company = path.rsplit('/', 1)[-1]
        self.assertIn('Xóa công ty', self.owner.request(path + '/settings')[1])
        self.assertEqual(self.owner.post(path + '/delete', confirmation='Phim tạm')[0], 200)
        with self.server.store.connect() as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM agents WHERE company_id=?', (company,)).fetchone()[0], 0)
            self.assertEqual(db.execute('PRAGMA foreign_key_check').fetchall(), [])

    def test_custom_company_has_iso_assignee_and_pilot_after_blueprint(self):
        _, _, path = self.owner.create_company('Khách custom', 'empty')
        company = path.rsplit('/', 1)[-1]
        admin, _, owner = self.quota_admin()
        status, page, _ = admin.request('/admin/n8n/' + company)
        self.assertEqual(status, 200)
        self.assertIn('Liêm ISO', page)
        self.assertIn('Nhân sự phụ trách<select', page)
        self.assertEqual(admin.post('/admin/n8n/' + company + '/iso-pilot')[0], 400)
        store = self.server.store
        plan_id = store.propose_company_build(owner, company, 'request-iso', blueprint())
        plan = store.company_builds(owner, company)[0]
        store.decide_company_build(owner, company, plan_id, plan['spec_hash'], 'apply')
        self.assertEqual(admin.post('/admin/n8n/' + company + '/iso-pilot')[0], 200)
        self.assertEqual(self.owner.request('/admin/n8n/' + company)[0], 404)

    def test_admin_can_provision_read_only_clone_to_iso_before_staff_exists(self):
        _, _, path = self.owner.create_company('Chỉ có ISO', 'empty')
        company = path.rsplit('/', 1)[-1]
        admin, _, owner = self.quota_admin()
        store = self.server.store
        iso_agent = store.iso_agent_id(owner, company)
        master = json.loads(Path('ai_neo/n8n/workflows/studio-jobs-master.json').read_text())
        with patch.dict('os.environ', {'N8N_RUN_SIGNING_KEY': 'a' * 64}), \
             patch('ai_neo.n8n.client.fetch_workflow_data', return_value=master), \
             patch('ai_neo.n8n.client.create_credential', return_value='mcp-cred'), \
             patch('ai_neo.n8n.client.create_header_credential', return_value='run-cred'), \
             patch('ai_neo.n8n.client.create_workflow', return_value='clone-custom'):
            self.assertEqual(admin.post('/admin/n8n/' + company + '/provision', agent_id=iso_agent)[0], 200)
        binding = store.n8n_bindings(owner, company)[0]
        self.assertEqual(binding['agent_id'], iso_agent)
        self.assertEqual(binding['workflow_id'], 'clone-custom')

    def test_delete_removes_jobs_vault_and_files_but_retains_admin_log(self):
        _, _, path = self.owner.create_company('Công ty xóa thử', 'empty')
        company = path.rsplit('/', 1)[-1]
        _, _, other = self.owner.create_company('Công ty giữ lại', 'empty')
        owner = self.server.store.check_credentials('owner@example.com', 'a long test password')
        store = self.server.store
        plan_id = store.propose_company_build(owner, company, 'delete-plan', blueprint())
        plan = store.company_builds(owner, company)[0]
        store.decide_company_build(owner, company, plan_id, plan['spec_hash'], 'apply')
        with store.connect() as db:
            step = db.execute('SELECT id FROM workflow_steps WHERE company_id=? LIMIT 1', (company,)).fetchone()[0]
            agent = db.execute("SELECT id FROM agents WHERE company_id=? AND system_key='liem_iso'", (company,)).fetchone()[0]
            db.execute('''INSERT INTO workflow_jobs(id,company_id,title,brief,step_id,status)
                VALUES('test-delete-job',?,?,?,?,'queued')''', (company, 'Việc nền', 'Dữ liệu sẽ xóa', step))
            db.execute('''INSERT INTO iso_audit(company_id,revision_id,actor,action,detail)
                VALUES(?,NULL,?,'test_event','Nội dung không lưu lại')''', (company, owner))
            db.execute('''INSERT INTO character_assets(id,company_id,name,size)
                VALUES('test-avatar',?,'avatar.glb',10)''', (company,))
        data_root = Path(self.folder.name)
        vault = data_root / 'workflows' / company / 'revision'
        vault.mkdir(parents=True)
        (vault / 'workflow.sqlite3').write_bytes(b'test')
        artifact = data_root / 'artifacts' / company
        artifact.mkdir(parents=True)
        (artifact / 'sample.png').write_bytes(b'test')
        video = data_root / 'videos' / company
        video.mkdir(parents=True)
        (video / 'take.mp4').write_bytes(b'test')
        export = data_root / 'exports' / company
        export.mkdir(parents=True)
        (export / 'master.mp4').write_bytes(b'test')
        avatar = data_root / 'character-assets' / 'test-avatar.glb'
        avatar.parent.mkdir(parents=True)
        avatar.write_bytes(b'test')
        admin, _, _ = self.quota_admin()
        self.assertEqual(self.owner.post(path + '/delete', confirmation='sai tên')[0], 400)
        self.assertEqual(self.visitor('not-owner@example.test').post(path + '/delete', confirmation='Công ty xóa thử')[0], 404)
        with store.connect() as db:
            db.execute("INSERT INTO background_worker_slots VALUES('test-slot',?,'test',?)", (company, 9999999999))
        self.assertEqual(self.owner.post(path + '/delete', confirmation='Công ty xóa thử')[0], 400)
        with store.connect() as db:
            db.execute("DELETE FROM background_worker_slots WHERE id='test-slot'")
        self.assertEqual(self.owner.post(path + '/delete', confirmation='Công ty xóa thử')[0], 200)
        self.assertEqual(self.owner.request(path)[0], 404)
        self.assertEqual(self.owner.request('/admin/deleted-companies')[0], 404)
        self.assertIn('Công ty xóa thử', admin.request('/admin/deleted-companies')[1])
        self.assertNotIn('Nội dung không lưu lại', admin.request('/admin/deleted-companies')[1])
        self.assertIn('work.workflow.created', admin.request('/admin/deleted-companies')[1])
        self.assertEqual(self.owner.request(other)[0], 200)
        self.assertFalse(vault.exists())
        self.assertFalse(artifact.exists())
        self.assertFalse(video.exists())
        self.assertFalse(export.exists())
        self.assertFalse(avatar.exists())
        with store.connect() as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM workflow_jobs WHERE company_id=?', (company,)).fetchone()[0], 0)
            self.assertEqual(db.execute('SELECT COUNT(*) FROM companies WHERE id=?', (company,)).fetchone()[0], 0)
            self.assertEqual(db.execute('PRAGMA foreign_key_check').fetchall(), [])

    def test_remote_cleanup_is_required_before_local_delete(self):
        _, _, path = self.owner.create_company('Công ty n8n', 'empty')
        company = path.rsplit('/', 1)[-1]
        store = self.server.store
        owner = store.check_credentials('owner@example.com', 'a long test password')
        with store.connect() as db:
            agent = db.execute("SELECT id FROM agents WHERE company_id=? AND system_key='liem_iso'", (company,)).fetchone()[0]
            db.execute('''INSERT INTO n8n_workflow_bindings
                (id,company_id,workflow_id,title,agent_id,managed,credential_id,run_credential_id)
                VALUES('test-binding',?,'workflow-test','n8n',?,1,'cred-a','cred-b')''', (company, agent))
        with patch('ai_neo.store.company_deletion._remove_remote', side_effect=ValueError('n8n lỗi')):
            self.assertEqual(self.owner.post(path + '/delete', confirmation='Công ty n8n')[0], 400)
        self.assertEqual(self.owner.request(path)[0], 200)
        with patch('ai_neo.store.company_deletion._remove_remote') as remove:
            self.assertEqual(self.owner.post(path + '/delete', confirmation='Công ty n8n')[0], 200)
        self.assertEqual(remove.call_count, 3)
        self.assertEqual({call.args for call in remove.call_args_list},
                         {('workflows', 'workflow-test'), ('credentials', 'cred-a'), ('credentials', 'cred-b')})
