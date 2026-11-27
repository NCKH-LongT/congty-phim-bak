"""The ISO page exposes only the signed-in company's overview."""

import json
from unittest.mock import Mock, patch
from xml.etree import ElementTree

from ai_neo.agent_chat import respond_to_agent
from support.http import CompanyCase


class HttpIsoTests(CompanyCase):
    def test_model_patch_simulation_approval_and_pilot_gate(self):
        from ai_neo.iso.releases import dashboard
        _, _, path = self.owner.create_company('ISO draft', 'liem_movie_v1')
        company = path.rsplit('/',1)[-1]
        store = self.server.store
        owner = store.check_credentials('owner@example.com','a long test password')
        agent = store.iso_agent_id(owner,company)
        suggestion = json.dumps({'intent':'draft_change','base_revision_id':None,
            'patch':[{'step_key':'story','set':{'review':'owner'}}],'reply':'','options':[]})
        with patch('ai_neo.agent_chat.run_social_chat',return_value=suggestion):
            respond_to_agent(store,owner,company,agent,'Nếu thêm duyệt cốt truyện thì sao?', 'iso-question')
            self.assertFalse(dashboard(store,owner,company)[0])
            result = respond_to_agent(store,owner,company,agent,'Thêm duyệt cốt truyện', 'iso-proposal')
            self.assertIn('Đã lưu bản nháp',result['answer'])
        row = dashboard(store,owner,company)[0][0]
        url = path+'/iso/'+row['revision_id']+'/'
        self.assertEqual(self.visitor('iso-not-owner@example.test').post(url+'simulate',hash=row['spec_hash'])[0],404)
        self.assertEqual(self.owner.post(url+'approve',hash=row['spec_hash'])[0],400)
        status,html,_ = self.owner.post(url+'simulate',hash=row['spec_hash'])
        self.assertEqual(status,200)
        self.assertIn(row['spec_hash'],html)
        self.assertEqual(self.owner.post(url+'approve',hash='stale')[0],400)
        status, html, _ = self.owner.post(url+'approve',hash=row['spec_hash'])
        self.assertEqual(status,200)
        self.assertIn('Liên hệ quản trị viên',html)
        self.assertNotIn(f'action="{url}publish"',html)
        self.assertNotIn(f'href="/admin/n8n/{company}#iso-pilot"',html)
        start = html.index('<table aria-label="Phân công từng bước">')
        table = ElementTree.fromstring(html[start:html.index('</table>', start) + len('</table>')])
        assignments = table.findall('tbody/tr')
        self.assertEqual(len(assignments), 11)
        self.assertTrue(all(len(tr) == 4 and all(cell.text for cell in tr) for tr in assignments))
        self.assertIn('Ghép prompt', assignments[6][0].text)
        self.assertIn('Mai', assignments[6][3].text)
        self.assertEqual(self.owner.post(url+'publish',hash=row['spec_hash'])[0],400)
        pilot = '/admin/n8n/'+company+'/iso-pilot'
        self.assertEqual(self.owner.post(pilot)[0],404)
        admin, _, _ = self.quota_admin()
        self.assertEqual(admin.post(pilot)[0],200)
        self.assertIn(f'action="{url}publish"',self.owner.request(path+'/iso')[1])
        self.assertEqual(dashboard(store,owner,company)[0][0]['phase'],'approved')
        self.assertEqual(self.owner.post(url+'publish',hash=row['spec_hash'])[0],200)

    def test_iso_executes_only_explicit_company_workflow_command(self):
        _, _, path = self.owner.create_company('ISO action', 'liem_movie_v1')
        company = path.rsplit('/', 1)[-1]
        store = self.server.store
        owner = store.check_credentials('owner@example.com', 'a long test password')
        agent = store.iso_agent_id(owner, company)
        binding = {'id': 'binding', 'managed': 1, 'workflow_active': 1, 'agent_status': 'active'}
        def receipt(owner_id, company_id):
            self.assertEqual((owner_id, company_id), (owner, company))
            return [{'id': run.call_args.args[3], 'status': 'success', 'job_count': 2}]
        with patch.object(store, 'n8n_bindings', return_value=[binding]), \
             patch.object(store, 'run_n8n_binding') as run, \
             patch.object(store, 'n8n_company_runs', side_effect=receipt):
            result = respond_to_agent(store, owner, company, agent, 'Chạy kiểm tra workflow n8n', 'iso-action')
        self.assertEqual(run.call_args.args[:3], (owner, company, 'binding'))
        self.assertIn('2 công việc', result['answer'])

    def test_iso_overview_and_tenant_boundary(self):
        _, _, path = self.owner.create_company("ISO pilot", "liem_movie_v1")
        status, html, _ = self.owner.request(path + "/iso")
        self.assertEqual(status, 200)
        self.assertIn("Phòng ISO", html)
        self.assertIn("Runner:", html)
        self.assertIn("legacy", html)
        self.assertIn("Phân công theo vị trí", html)
        self.assertIn("Thiết kế quy trình mới", html)
        self.assertIn('id="iso-chat-message"', html)
        self.assertIn('Gán model cho Phòng ISO', html)
        self.assertIn('/static/iso.js', html)
        self.assertEqual(self.visitor("iso-foreign@example.test").request(path + "/iso")[0], 404)

    def test_iso_room_accepts_text_model_and_uses_it_for_chat(self):
        _, _, path = self.owner.create_company('ISO model', 'liem_movie_v1')
        company = path.rsplit('/', 1)[-1]
        store = self.server.store
        owner = store.check_credentials('owner@example.com', 'a long test password')
        department = next(d for d, _ in store.company(owner, company)[1] if d['system_key'] == 'iso')
        text_model = store.add_model(owner, company, 'ISO text', 'http://ollama:11434/v1',
                                     'qwen3:1.7b', 'text', '')
        image_model = store.add_model(owner, company, 'ISO image', 'https://api.example.test/v1',
                                      'image-model', 'image', '', api_key='image-fixture')
        settings = path + '/settings'
        status, html, _ = self.owner.request(settings)
        self.assertEqual(status, 200)
        self.assertIn(f'/departments/{department["id"]}/model', html)
        self.assertIn('Model cho Phòng ISO', html)
        self.assertEqual(self.owner.post(path + f'/departments/{department["id"]}/model', model_id=image_model)[0], 400)
        self.assertEqual(self.visitor('iso-model-other@example.test').post(
            path + f'/departments/{department["id"]}/model', model_id=text_model)[0], 404)
        self.assertEqual(self.owner.post(path + f'/departments/{department["id"]}/model', model_id=text_model)[0], 200)
        status, page, _ = self.owner.request(path + '/iso')
        self.assertEqual(status, 200)
        self.assertIn('Model văn bản cho công việc ISO: <strong>ISO text</strong>', page)
        agent = store.iso_agent_id(owner, company)
        api = Mock(return_value={'choices': [{'message': {'content': json.dumps({
            'reply': 'Bạn muốn thêm bước duyệt nào?', 'options': ['Duyệt trước quay', 'Duyệt sau quay']
        }, ensure_ascii=False)}}], 'usage': {'prompt_tokens': 10, 'completion_tokens': 8}})
        with patch('ai_neo.workers.transport.request_json', api):
            result = respond_to_agent(store, owner, company, agent, 'Tư vấn quy trình', 'iso-model-test')
        self.assertEqual(result['suggestions'], ['Duyệt trước quay', 'Duyệt sau quay'])
        self.assertEqual(result['actions'], [])
        self.assertEqual(api.call_args.args[0], 'http://ollama:11434/v1/chat/completions')
        with store.connect() as db:
            self.assertEqual(db.execute("SELECT model_id FROM model_usage WHERE company_id=? ORDER BY rowid DESC LIMIT 1",
                                        (company,)).fetchone()[0], text_model)
