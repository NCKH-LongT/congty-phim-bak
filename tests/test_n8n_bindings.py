from support.http import CompanyCase
from unittest.mock import patch
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
import json
from uuid import uuid4
from pathlib import Path
from urllib.request import Request, urlopen
from support.studio import StudioPipelineCase
from ai_neo.errors import NotFound
from ai_neo.turnstile import TurnstileConfig
from support.turnstile import ENV as TURNSTILE_ENV, valid_response, http_response


class N8nBindingTests(CompanyCase):
    def test_admin_provisions_isolated_company_clone(self):
        _, _, root = self.owner.create_company('Phim khách', 'liem_movie_v1')
        _, _, other_root = self.owner.create_company('Phim khác', 'liem_movie_v1')
        cid = root.rsplit('/', 1)[1]
        other_cid = other_root.rsplit('/', 1)[1]
        owner_id = self.server.store.check_credentials('owner@example.com', 'a long test password')
        agent_id = self.server.store.agents_all(owner_id, cid)[0]['id']
        admin, _, _ = self.quota_admin()
        captured = {}
        master = json.loads(Path('ai_neo/n8n/workflows/studio-jobs-master.json').read_text())

        class FakeN8n(BaseHTTPRequestHandler):
            def do_GET(self):
                self.answer(master if self.path.endswith('/liem-studio-master') else {})
            def do_POST(self):
                data = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
                if self.path.endswith('/credentials'):
                    captured.setdefault('credentials',[]).append(data)
                    self.answer({'id':'cred-'+str(len(captured['credentials']))})
                elif self.path.endswith('/publish'):
                    captured['published'] = True
                    self.answer({'id':'clone-1','active':True})
                elif self.path.endswith('/unpublish'):
                    captured['unpublished'] = True
                    self.answer({'id':'clone-1','active':False})
                elif self.path.startswith('/webhook/'):
                    captured['run_header'] = self.headers.get('X-Liem-Run-Key')
                    captured['webhook_calls'] = captured.get('webhook_calls',0) + 1
                    self.answer({'jsonrpc':'2.0','id':1,'result':{'isError':False,
                                 'structuredContent':{'result':[{'id':'job-1'}]}}})
                else:
                    captured['workflow'] = data
                    self.answer({'id':'clone-1'})
            def do_DELETE(self):
                captured.setdefault('deleted',[]).append(self.path)
                self.answer({})
            def answer(self, data):
                body = json.dumps(data).encode()
                self.send_response(200); self.send_header('Content-Length', str(len(body)))
                self.end_headers(); self.wfile.write(body)
            def log_message(self, *args):
                pass

        fake = ThreadingHTTPServer(('127.0.0.1', 0), FakeN8n)
        thread = Thread(target=fake.serve_forever, daemon=True); thread.start()
        self.addCleanup(fake.server_close); self.addCleanup(thread.join,5); self.addCleanup(fake.shutdown)
        env = {'N8N_INTERNAL_API_URL':f'http://127.0.0.1:{fake.server_port}',
               'N8N_INTERNAL_API_KEY':'test-create-key','N8N_RUN_SIGNING_KEY':'a'*64}
        with patch.dict('os.environ', env):
            self.assertEqual(self.owner.request('/admin/n8n')[0],404)
            self.assertIn('Phim khách', admin.request('/admin/n8n')[1])
            self.assertEqual(self.owner.post(f'/admin/n8n/{cid}/provision',agent_id=agent_id)[0],404)
            self.assertEqual(admin.post(f'/admin/n8n/{cid}/provision',agent_id=agent_id)[0],200)
            self.assertEqual(admin.post(f'/admin/n8n/{cid}/provision',agent_id=agent_id)[0],400)
        http_node = next(node for node in captured['workflow']['nodes'] if node['type']=='n8n-nodes-base.httpRequest')
        webhook_node = next(node for node in captured['workflow']['nodes'] if node['type']=='n8n-nodes-base.webhook')
        self.assertEqual(http_node['credentials']['httpHeaderAuth']['id'],'cred-1')
        self.assertEqual(webhook_node['credentials']['httpHeaderAuth']['id'],'cred-2')
        body = json.loads(http_node['parameters']['jsonBody'])
        self.assertEqual(body['params']['arguments']['company_id'],cid)
        self.assertNotIn(captured['credentials'][0]['data']['value'],json.dumps(captured['workflow']))
        self.assertIn('clone-1', self.owner.request(root + '/n8n')[1])
        token = captured['credentials'][0]['data']['value'].removeprefix('Bearer ')
        scoped = self.server.store.n8n_mcp_user(token)
        self.assertEqual(scoped['company_id'],cid)
        from ai_neo.mcp_server import dispatch
        call = lambda company_id: dispatch(self.server.store, scoped['id'],
            {'jsonrpc':'2.0','id':1,'method':'tools/call','params':{'name':'neo_list_jobs',
             'arguments':{'company_id':company_id}}},allowed_tools={'neo_list_jobs'},scope_company=cid)
        self.assertIn('result',call(cid))
        self.assertTrue(call(other_cid)['result']['isError'])
        listing = dispatch(self.server.store, scoped['id'], {'jsonrpc':'2.0','id':2,'method':'tools/list'},
                           allowed_tools={'neo_list_jobs'},scope_company=cid)
        self.assertEqual([tool['name'] for tool in listing['result']['tools']], ['neo_list_jobs'])
        request = Request(self.base + '/mcp', data=json.dumps({'jsonrpc':'2.0','id':3,'method':'tools/call',
            'params':{'name':'neo_list_jobs','arguments':{'company_id':other_cid}}}).encode(),
            headers={'Authorization':'Bearer ' + token, 'Content-Type':'application/json'},method='POST')
        with urlopen(request,timeout=5) as response:
            self.assertTrue(json.load(response)['result']['isError'])
        with patch.dict('os.environ', env):
            self.assertEqual(self.owner.post(f'/admin/n8n/{cid}/publish')[0],404)
            self.assertEqual(admin.post(f'/admin/n8n/{cid}/publish')[0],200)
            binding = self.server.store.n8n_bindings(owner_id,cid)[0]
            self.assertIn('Chạy kiểm tra công việc',self.owner.request(root + '/n8n')[1])
            run_id = str(uuid4())
            self.assertEqual(self.owner.post(root + '/n8n/' + binding['id'] + '/run',request_id=run_id)[0],200)
            self.assertEqual(self.owner.post(root + '/n8n/' + binding['id'] + '/run',request_id=run_id)[0],200)
            self.assertEqual(captured['webhook_calls'],2)
            self.assertIn('thành công, 1 công việc',self.owner.request(root + '/n8n')[1])
            from ai_neo.n8n.client import run_header_value
            self.assertEqual(captured['run_header'],run_header_value(cid))
            self.assertEqual(self.owner.post(f'/admin/n8n/{cid}/revoke')[0],404)
            self.assertEqual(admin.post(f'/admin/n8n/{cid}/revoke')[0],200)
        self.assertIsNone(self.server.store.n8n_mcp_user(token))
        self.assertEqual(self.server.store.n8n_company_runs(owner_id,cid)[0]['status'],'success')
        self.assertIn('Lịch sử chạy',self.owner.request(root + '/n8n')[1])
        self.assertTrue(captured['unpublished'])
        self.assertEqual(captured['deleted'], ['/api/v1/workflows/clone-1', '/api/v1/credentials/cred-1',
                                              '/api/v1/credentials/cred-2'])

    def test_regular_owner_uses_studio_without_n8n_editor_or_template(self):
        _, _, root = self.owner.create_company('Công ty khách', 'liem_movie_v1')
        with patch.dict('os.environ', {'N8N_INTERNAL_EDITOR_URL':'http://127.0.0.1:23456'}):
            status, body, _ = self.owner.request(root + '/n8n')
            self.assertEqual(status, 200)
            self.assertNotIn('<iframe', body)
            self.assertNotIn('Thêm liên kết nháp', body)
            self.assertEqual(self.owner.request(root + '/n8n/company-template.json')[0], 404)
            self.assertEqual(self.owner.post(root + '/n8n/save', workflow_id='a', title='A', agent_id='a')[0], 404)

    def test_company_template_is_owned_read_only_and_contains_no_token(self):
        admin, _, _ = self.quota_admin()
        _, _, root = admin.create_company('Công ty mẫu', 'liem_movie_v1')
        other = self.visitor('other-template@example.test')
        path = root + '/n8n/company-template.json'
        self.assertEqual(other.request(path)[0], 404)
        status, body, _ = admin.request(path)
        self.assertEqual(status, 200)
        workflow = json.loads(body)
        self.assertFalse(workflow['active'])
        node = next(n for n in workflow['nodes'] if n['type'] == 'n8n-nodes-base.httpRequest')
        payload = json.loads(node['parameters']['jsonBody'])
        self.assertEqual(payload['params']['name'], 'neo_list_jobs')
        self.assertEqual(payload['params']['arguments']['company_id'], root.rsplit('/',1)[-1])
        self.assertEqual(node['parameters']['url'], 'http://web:8000/mcp')
        self.assertNotIn('credentials', node)

    def test_template_uses_reachable_configured_endpoint_and_rejects_invalid_url(self):
        admin, _, _ = self.quota_admin()
        _, _, root = admin.create_company('URL n8n', 'liem_movie_v1')
        path = root + '/n8n/company-template.json'
        with patch.dict('os.environ', {'N8N_STUDIO_MCP_URL':'https://studio.example.test/mcp'}):
            status, body, _ = admin.request(path)
            self.assertEqual(status, 200)
            workflow = json.loads(body)
            node = next(n for n in workflow['nodes'] if n['type'] == 'n8n-nodes-base.httpRequest')
            self.assertEqual(node['parameters']['url'], 'https://studio.example.test/mcp')
        with patch.dict('os.environ', {'N8N_STUDIO_MCP_URL':'', 'PUBLIC_BASE_URL':'https://studio.example.test'}):
            workflow = json.loads(admin.request(path)[1])
            node = next(n for n in workflow['nodes'] if n['type'] == 'n8n-nodes-base.httpRequest')
            self.assertEqual(node['parameters']['url'], 'https://studio.example.test/mcp')
        with patch.dict('os.environ', {'N8N_STUDIO_MCP_URL':'https://user:secret@studio.example.test/mcp'}):
            self.assertEqual(admin.request(path)[0], 400)

    def test_verify_workflow_uses_internal_api_and_owner_permission(self):
        requests = []
        class FakeN8n(BaseHTTPRequestHandler):
            def do_GET(self):
                requests.append((self.path, self.headers.get('X-N8N-API-KEY')))
                body = b'{"id":"abc-123","name":"Workflow test","active":true}'
                self.send_response(200); self.send_header('Content-Length', str(len(body))); self.end_headers(); self.wfile.write(body)
            def log_message(self, *args):
                pass
        fake = ThreadingHTTPServer(('127.0.0.1', 0), FakeN8n)
        thread = Thread(target=fake.serve_forever, daemon=True); thread.start()
        self.addCleanup(fake.server_close); self.addCleanup(thread.join,5); self.addCleanup(fake.shutdown)
        admin, admin_id, _ = self.quota_admin()
        _, _, root = admin.create_company('Kiểm tra n8n', 'liem_movie_v1')
        cid = root.rsplit('/',1)[1]
        store = self.server.store
        agent = store.agents_all(admin_id,cid)[0]['id']
        binding = store.save_n8n_binding(admin_id,cid,'abc-123','Dựng phim',agent)
        route = f'{root}/n8n/{binding}/verify'
        other = self.visitor('n8n-check-other@example.test')
        env = {'N8N_INTERNAL_EDITOR_URL':'http://127.0.0.1:12345',
               'N8N_INTERNAL_API_URL':f'http://127.0.0.1:{fake.server_port}', 'N8N_INTERNAL_API_KEY':'test-private-key'}
        with patch.dict('os.environ',env):
            self.assertEqual(other.post(route,revision='1')[0],404)
            self.assertEqual(admin.post(route,revision='2')[0],400)
            self.assertEqual(requests,[])
            status, body, _ = admin.post(route,revision='1')
            self.assertEqual(status,200)
            self.assertIn('Đã tìm thấy trên n8n: Workflow test',body)
            self.assertNotIn('test-private-key',body)
            self.assertEqual(requests,[('/api/v1/workflows/abc-123','test-private-key')])

    def test_internal_editor_restricted_and_csp_scoped(self):
        admin, _, _ = self.quota_admin()
        _, _, root = admin.create_company('Nội bộ', 'liem_movie_v1')
        env = {'N8N_INTERNAL_EDITOR_URL': 'http://127.0.0.1:23456'}
        with patch.dict('os.environ', env):
            self.assertIn('Editor n8n',admin.request('/admin/n8n')[1])
            with admin.opener.open(self.base + root + '/n8n') as response:
                body = response.read().decode()
                self.assertIn('src="http://127.0.0.1:23456/"', body)
                self.assertIn('frame-src http://127.0.0.1:23456', response.headers['Content-Security-Policy'])
            with admin.opener.open(self.base + '/') as response:
                self.assertNotIn('127.0.0.1:23456', response.headers['Content-Security-Policy'])
            other = self.visitor('other-internal@example.test')
            _, _, other_root = other.create_company('Khác', 'liem_movie_v1')
            self.assertNotIn('<iframe', other.request(other_root + '/n8n')[1])
        with patch.dict('os.environ', {'N8N_INTERNAL_EDITOR_URL': 'https://n8n.tiemnet.fun/'}):
            self.assertIn('cấu hình Cloudflare Turnstile', admin.request('/admin/n8n')[1])
            self.assertNotIn('<iframe', admin.request('/admin/n8n')[1])
            self.assertEqual(other.post('/admin/n8n/unlock', next='/admin/n8n',
                                        **{'cf-turnstile-response': 'fake'})[0], 404)
        self.server.turnstile = TurnstileConfig.from_env(TURNSTILE_ENV)
        with patch.dict('os.environ', {'N8N_INTERNAL_EDITOR_URL': 'https://n8n.tiemnet.fun/'}):
            with admin.opener.open(self.base + '/admin/n8n') as response:
                html = response.read().decode()
                self.assertIn('id="n8n-unlock-form"', html)
                self.assertNotIn('src="https://n8n.tiemnet.fun/"', html)
                self.assertIn('https://n8n.tiemnet.fun', response.headers['Content-Security-Policy'])
                self.assertIn('https://challenges.cloudflare.com', response.headers['Content-Security-Policy'])
            with patch('ai_neo.turnstile.urlopen', return_value=http_response(
                valid_response(admin.csrf) | {'action': 'n8n_editor'})):
                status, html, _ = admin.post('/admin/n8n/unlock', next='/admin/n8n',
                                             **{'cf-turnstile-response': 'editor-token'})
            self.assertEqual(status, 200)
            self.assertIn('src="https://n8n.tiemnet.fun/"', html)
            with patch('ai_neo.turnstile.urlopen', return_value=http_response(
                valid_response(admin.csrf) | {'action': 'n8n_editor'})):
                self.assertEqual(admin.post('/admin/n8n/unlock', next='/admin/n8n',
                                            **{'cf-turnstile-response': 'editor-token'})[0], 400)
        with patch.dict('os.environ', env | {'N8N_INTERNAL_EDITOR_URL': 'https://evil.example/;frame-src%20*'}):
            self.assertNotIn('<iframe', admin.request(root + '/n8n')[1])

    def test_draft_binding_owner_csrf_and_revision(self):
        admin, admin_id, _ = self.quota_admin()
        _, _, root = admin.create_company('Công ty A', 'liem_movie_v1')
        cid = root.rsplit('/', 1)[1]
        store = self.server.store
        agent = store.agents_all(admin_id, cid)[0]['id']
        other = self.visitor('other-n8n@example.test')
        fields = dict(title='Dựng phim', workflow_id='abc-123', agent_id=agent)
        self.assertEqual(other.post(root + '/n8n/save', **fields)[0], 404)
        self.assertEqual(admin.post(root + '/n8n/save', **(fields | {'csrf':'bad'}))[0], 403)
        self.assertEqual(admin.post(root + '/n8n/save', **fields)[0], 200)
        self.assertEqual(admin.post(root + '/n8n/save', **fields)[0], 400)
        _, _, other_root = other.create_company('Công ty B', 'liem_movie_v1')
        self.assertEqual(other.post(other_root + '/n8n/save', **fields)[0], 404)
        status, html, _ = admin.request(root + '/n8n')
        self.assertEqual(status, 200)
        self.assertIn('Chỉ admin được vào editor n8n', html)
        self.assertIn('Dựng phim', html)
        binding = store.n8n_bindings(admin_id, cid)[0]
        route = root + '/n8n/' + binding['id'] + '/remove'
        self.assertEqual(admin.post(route, revision='2')[0], 400)
        self.assertEqual(other.post(route, revision='1')[0], 404)
        self.assertEqual(admin.post(route, revision='1')[0], 200)
        self.assertEqual(store.n8n_bindings(admin_id, cid), [])


class N8nDirectorTests(StudioPipelineCase):
    def test_director_actions_follow_successful_run_once_and_stay_company_scoped(self):
        binding_id, request_id = str(uuid4()), str(uuid4())
        director = self.store._studio_manager
        with self.store.connect() as connection:
            manager = director(connection, self.company)
            connection.execute('''INSERT INTO n8n_workflow_bindings
                (id,company_id,workflow_id,title,agent_id,managed) VALUES (?,?,?,?,?,1)''',
                (binding_id,self.company,'test-director-flow','Giám sát',manager))
            connection.execute('''INSERT INTO n8n_workflow_runs
                (id,binding_id,company_id,workflow_id,owner_id,status,job_count)
                VALUES (?,?,?,?,?,'success',1)''',
                (request_id,binding_id,self.company,'test-director-flow',self.owner))
        with patch.object(self.store,'run_n8n_binding',return_value=request_id):
            first=self.store.run_n8n_director(self.owner,self.company,binding_id,request_id)
            second=self.store.run_n8n_director(self.owner,self.company,binding_id,request_id)
        self.assertEqual(first,second)
        with self.store.connect() as connection:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM office_mail WHERE company_id=? AND kind='director_workflow'",
                                                (self.company,)).fetchone()[0],1)
        other=self.store.register('other-director@test.local','a long test password')
        with patch.object(self.store,'run_n8n_binding',return_value=request_id):
            with self.assertRaises(NotFound):
                self.store.run_n8n_director(other,self.company,binding_id,request_id)
