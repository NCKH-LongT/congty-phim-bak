"""Custom n8n graph dispatches reviewed steps once per company/run."""

import json
from unittest.mock import patch

from ai_neo.errors import NotFound
from ai_neo.iso import custom_runner
from support.http import CompanyCase
from test_company_builder import blueprint


class _Response:
    def __init__(self, body):
        self.body = body

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def read(self, *_):
        return self.body


class CustomRunnerTests(CompanyCase):
    def setup_company(self):
        _, _, path = self.owner.create_company('Workflow custom', 'empty')
        company = path.rsplit('/', 1)[-1]
        store = self.server.store
        owner = store.check_credentials('owner@example.com', 'a long test password')
        spec = blueprint()
        spec['connectors'] = []
        spec['steps'][0]['connector_key'] = None
        build_id = store.propose_company_build(owner, company, 'run-ready', spec)
        store.decide_company_build(owner, company, build_id, store.company_builds(owner,company)[0]['spec_hash'], 'apply')
        model = store.add_model(owner,company,'Văn bản','http://ollama:11434/v1','local-text','text','')
        with store.connect() as db:
            admin = db.execute("SELECT id FROM users WHERE role='admin'").fetchone()[0]
            rooms = [row[0] for row in db.execute("SELECT id FROM departments WHERE company_id=? AND system_key=''", (company,))]
        for room in rooms:
            store.set_department_model(owner,company,room,model)
        return store, owner, admin, company, build_id

    def test_publish_and_dispatch_each_step_once(self):
        store, owner, admin, company, build_id = self.setup_company()
        before = custom_runner.readiness(store,owner,company)
        self.assertFalse(before['ready'])
        self.assertEqual(len(before['steps']),2)
        self.assertTrue(any('phát hành' in issue for issue in before['issues']))
        graph = {}

        def create(workflow, **_):
            graph.update(workflow)
            return 'custom-remote'

        def fetch(*_args, **_kwargs):
            return graph | {'id':'custom-remote','activeVersionId':'v1','activeVersion':graph}

        with patch.object(custom_runner.client,'_configuration',return_value=('http://n8n','key')), \
             patch.object(custom_runner.client,'run_header_value',return_value='signed'), \
             patch.object(custom_runner.client,'create_header_credential',side_effect=['step-cred','run-cred']), \
             patch.object(custom_runner.client,'create_workflow',side_effect=create), \
             patch.object(custom_runner.client,'fetch_workflow_data',side_effect=fetch), \
             patch.object(custom_runner.client,'publish_workflow',return_value={'id':'custom-remote'}):
            self.assertEqual(custom_runner.publish(store,admin,company),'custom-remote')
        self.assertEqual(len(graph['nodes']),3)
        self.assertEqual(set(graph['connections']),{'Start','Giao · brief'})
        self.assertEqual(custom_runner.release_status(store,owner,company)['state'],'active')
        self.assertTrue(custom_runner.readiness(store,owner,company)['ready'])
        status, page, _ = self.owner.request('/companies/' + company + '/iso')
        self.assertEqual(status,200)
        self.assertIn('Chạy workflow custom qua n8n',page)
        self.assertIn('Khả năng vận hành',page)
        self.assertIn('Nhận lượt mới: <strong>Sẵn sàng</strong>',page)

        class Opener:
            def open(self, request, timeout=0):
                run_id = json.loads(request.data)['run_id']
                custom_runner.dispatch_step(store,build_id,'brief','signed',{'run_id':run_id})
                custom_runner.dispatch_step(store,build_id,'report','signed',{'run_id':run_id})
                return _Response(json.dumps({'run_id':run_id}).encode())

        with patch.object(custom_runner.client,'_configuration',return_value=('http://n8n','key')), \
             patch.object(custom_runner.client,'run_header_value',return_value='signed'), \
             patch.object(custom_runner.client,'fetch_workflow_data',side_effect=fetch), \
             patch.object(custom_runner,'build_opener',return_value=Opener()):
            run = custom_runner.start(store,owner,company,'Lập báo cáo thị trường quý này',
                                      '8dd77b47-6d1d-436b-aadf-c755665a7961')
        with store.connect() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM task_outputs WHERE status='queued' AND task_id IN (SELECT task_id FROM custom_workflow_tasks WHERE run_id=?)", (run['id'],)).fetchone()[0],2)
            self.assertEqual(db.execute('SELECT COUNT(*) FROM office_task_dependencies').fetchone()[0],1)
        with patch.object(custom_runner.client,'run_header_value',return_value='signed'):
            with self.assertRaises(NotFound):
                custom_runner.dispatch_step(store,build_id,'brief','wrong',{'run_id':run['id']})
            first = custom_runner.dispatch_step(store,build_id,'brief','signed',{'run_id':run['id']})
            self.assertEqual(first,custom_runner.dispatch_step(store,build_id,'brief','signed',{'run_id':run['id']}))
            custom_runner.dispatch_step(store,build_id,'report','signed',{'run_id':run['id']})
        with store.connect() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM task_outputs WHERE status='queued' AND task_id IN (SELECT task_id FROM custom_workflow_tasks WHERE run_id=?)", (run['id'],)).fetchone()[0],2)
            self.assertEqual(db.execute('SELECT COUNT(*) FROM custom_workflow_tasks WHERE run_id=?', (run['id'],)).fetchone()[0],2)

    def test_webhook_ack_without_all_step_callbacks_stays_uncertain(self):
        store, owner, admin, company, build_id = self.setup_company()
        graph = {}
        def create(workflow, **_):
            graph.update(workflow)
            return 'custom-remote'
        def fetch(*_args, **_kwargs):
            return graph | {'id':'custom-remote','activeVersionId':'v1','activeVersion':graph}
        with patch.object(custom_runner.client,'_configuration',return_value=('http://n8n','key')), \
             patch.object(custom_runner.client,'run_header_value',return_value='signed'), \
             patch.object(custom_runner.client,'create_header_credential',side_effect=['step-cred','run-cred']), \
             patch.object(custom_runner.client,'create_workflow',side_effect=create), \
             patch.object(custom_runner.client,'fetch_workflow_data',side_effect=fetch), \
             patch.object(custom_runner.client,'publish_workflow',return_value={'id':'custom-remote'}):
            custom_runner.publish(store,admin,company)
            class PartialOpener:
                def open(self, request, timeout=0):
                    run_id = json.loads(request.data)['run_id']
                    custom_runner.dispatch_step(store,build_id,'brief','signed',{'run_id':run_id})
                    return _Response(json.dumps({'run_id':run_id}).encode())
            with patch.object(custom_runner,'build_opener',return_value=PartialOpener()):
                with self.assertRaisesRegex(ValueError,'Chưa xác nhận n8n'):
                    custom_runner.start(store,owner,company,'Lập báo cáo thị trường quý này',
                        'bdd77b47-6d1d-436b-aadf-c755665a7961')
        with store.connect() as db:
            run = db.execute('SELECT id,state FROM custom_workflow_runs WHERE company_id=?', (company,)).fetchone()
            self.assertEqual(run['state'],'uncertain')
            self.assertEqual(db.execute("SELECT COUNT(*) FROM custom_workflow_tasks x JOIN task_outputs o ON o.task_id=x.task_id WHERE x.run_id=? AND o.status='planned'", (run['id'],)).fetchone()[0],1)
        status, page, _ = self.owner.request('/companies/' + company + '/iso')
        self.assertEqual(status,200)
        self.assertIn('Đối soát biên nhận',page)
        self.assertIsNone(store.claim_office_task())
        self.assertEqual(custom_runner.reconcile_run(store,owner,company,run['id'])['missing'],1)
        with patch.object(custom_runner.client,'run_header_value',return_value='signed'):
            custom_runner.dispatch_step(store,build_id,'report','signed',{'run_id':run['id']})
        status, _, _ = self.owner.post('/companies/' + company + '/iso/custom-runs/' + run['id'] + '/reconcile')
        self.assertEqual(status,200)
        with store.connect() as db:
            self.assertEqual(db.execute('SELECT state FROM custom_workflow_runs WHERE id=?',(run['id'],)).fetchone()[0],
                             'dispatched')
        self.assertIsNotNone(store.claim_office_task())

    def test_readiness_blocks_missing_model_and_start_uses_same_gate(self):
        store, owner, _, company, build_id = self.setup_company()
        with store.connect() as db:
            room = db.execute("SELECT id FROM departments WHERE company_id=? AND system_key='' LIMIT 1", (company,)).fetchone()[0]
            db.execute('UPDATE departments SET model_id=NULL WHERE id=?', (room,))
            db.execute('''INSERT INTO custom_workflow_releases
                (company_id,build_id,workflow_id,webhook_path,graph_hash,state)
                VALUES(?,?,?,?,'hash','active')''', (company,build_id,'remote','path'))
        state = custom_runner.readiness(store,owner,company)
        self.assertFalse(state['ready'])
        self.assertTrue(any('chưa có model văn bản' in issue for issue in state['issues']))
        self.assertTrue(any(step['issues'] for step in state['steps']))
        status, page, _ = self.owner.request('/companies/' + company + '/iso')
        self.assertEqual(status,200)
        self.assertIn('Nhận lượt mới: <strong>Đang chờ cấu hình</strong>',page)
        self.assertNotIn('Chạy workflow custom qua n8n</button>',page)
        status, home, _ = self.owner.request('/companies/' + company)
        self.assertEqual(status,200)
        self.assertIn('Workflow custom đang chờ',home)
        self.assertIn('iso#iso-readiness',home)
        status, workflow_page, _ = self.owner.request('/companies/' + company + '/workflow')
        self.assertEqual(status,200)
        self.assertIn('Giao việc local thủ công',workflow_page)
        self.assertIn('Đang chờ cấu hình',workflow_page)
        self.assertNotIn('Mã dự án Film Studio',workflow_page)
        with patch.object(custom_runner.client,'fetch_workflow_data') as remote:
            with self.assertRaisesRegex(ValueError,'chưa có model văn bản'):
                custom_runner.start(store,owner,company,'Viết bản kế hoạch nội dung tháng này',
                    '9bb41bf8-6c43-4c7d-8399-a1fd6804aac3')
        remote.assert_not_called()

    def test_connector_step_cannot_be_published_as_plain_agent_task(self):
        _, _, path = self.owner.create_company('Workflow có CRM', 'empty')
        company = path.rsplit('/', 1)[-1]
        store = self.server.store
        owner = store.check_credentials('owner@example.com','a long test password')
        with store.connect() as db:
            admin = db.execute("SELECT id FROM users WHERE role='admin'").fetchone()[0]
        build = store.propose_company_build(owner,company,'connector',blueprint())
        store.decide_company_build(owner,company,build,store.company_builds(owner,company)[0]['spec_hash'],'apply')
        with patch.object(custom_runner.client,'_configuration',return_value=('http://n8n','key')), \
             patch.object(custom_runner.client,'run_header_value',return_value='signed'), \
             patch.object(custom_runner.client,'create_workflow') as remote:
            with self.assertRaisesRegex(ValueError,'connector'):
                custom_runner.publish(store,admin,company)
        remote.assert_not_called()

    def test_admin_publish_control_is_permissioned(self):
        store, owner, _, company, _ = self.setup_company()
        admin_browser, _, _ = self.quota_admin()
        target = '/admin/n8n/' + company
        self.assertIn('Phát hành graph custom lên n8n', admin_browser.request(target)[1])
        self.assertEqual(self.owner.post(target + '/publish-custom')[0],404)
        with patch.object(custom_runner,'publish',return_value='custom-remote') as publish:
            self.assertEqual(admin_browser.post(target + '/publish-custom')[0],200)
        self.assertEqual(publish.call_args.args[2],company)

    def test_company_deletion_cleans_managed_custom_workflow(self):
        store, owner, _, company, build_id = self.setup_company()
        with store.connect() as db:
            db.execute('''INSERT INTO custom_workflow_releases
                (company_id,build_id,workflow_id,webhook_path,callback_credential_id,run_credential_id,state)
                VALUES(?,?,?,?,?,?,'active')''',
                (company,build_id,'custom-remote','abc123','step-cred','run-cred'))
        with patch.object(custom_runner.client,'fetch_workflow_data',return_value={'id':'custom-remote','active':False}), \
             patch.object(custom_runner.client,'delete_resource') as remove:
            store.delete_company(owner,company,'Workflow custom')
        self.assertEqual({call.args[:2] for call in remove.call_args_list},
                         {('workflows','custom-remote'),('credentials','step-cred'),('credentials','run-cred')})

    def test_uncertain_release_reconciles_only_matching_published_graph(self):
        store, _, admin, company, build_id = self.setup_company()
        with store.connect() as db:
            spec = json.loads(db.execute('SELECT spec_json FROM iso_company_builds WHERE id=?', (build_id,)).fetchone()[0])
        from ai_neo.iso.custom_graph import compile_graph,graph_hash
        graph = compile_graph(company,build_id,spec,'step-cred','run-cred','abc123')
        with store.connect() as db:
            db.execute('''INSERT INTO custom_workflow_releases
                (company_id,build_id,workflow_id,webhook_path,callback_credential_id,run_credential_id,graph_hash,state)
                VALUES(?,?,?,?,?,?,?,'uncertain')''',
                (company,build_id,'custom-remote','abc123','step-cred','run-cred',graph_hash(graph)))
        with patch.object(custom_runner.client,'fetch_workflow_data',return_value=graph | {
                'id':'custom-remote','activeVersionId':'v1','activeVersion':graph}):
            self.assertEqual(custom_runner.reconcile(store,admin,company),'custom-remote')
        with store.connect() as db:
            self.assertEqual(db.execute('SELECT state FROM custom_workflow_releases WHERE company_id=?', (company,)).fetchone()[0],'active')

    def test_interrupted_preparing_release_can_be_reconciled(self):
        store, _, admin, company, build_id = self.setup_company()
        with store.connect() as db:
            spec = json.loads(db.execute('SELECT spec_json FROM iso_company_builds WHERE id=?', (build_id,)).fetchone()[0])
        from ai_neo.iso.custom_graph import compile_graph
        graph = compile_graph(company,build_id,spec,'step-cred','run-cred','abc123')
        with store.connect() as db:
            db.execute('''INSERT INTO custom_workflow_releases
                (company_id,build_id,workflow_id,webhook_path,callback_credential_id,run_credential_id,state)
                VALUES(?,?,?,?,?,?,'preparing')''',
                (company,build_id,'custom-remote','abc123','step-cred','run-cred'))
        with patch.object(custom_runner.client,'fetch_workflow_data',return_value=graph | {
                'id':'custom-remote','activeVersionId':'v1','activeVersion':graph}):
            self.assertEqual(custom_runner.reconcile(store,admin,company),'custom-remote')
