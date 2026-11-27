import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request

from ai_neo.iso.system_workflow import compile_system_workflow, system_step, _key
from ai_neo.n8n.client import N8nAccessDenied
from ai_neo.store import Store
from support.http import CompanyCase


class SystemWorkflowAndWagesTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / 'test.db'
        self.store = Store(self.path)
        self.owner = self.store.register('system-owner@example.test', 'a long test password')
        self.company = self.store.create_company(self.owner, 'Công ty ba phòng', 'empty')

    def test_three_system_agents_have_workflow_slots_and_exact_minute_wages(self):
        with self.store.connect() as db:
            employees = db.execute('''SELECT a.id,a.system_key,s.stable_role_key,x.agent_id AS assigned
                FROM agents a JOIN workflow_role_slots s ON s.role_id=a.role_id
                JOIN workflow_role_assignments x ON x.role_slot_id=s.id AND x.ended_at IS NULL
                WHERE a.company_id=? AND a.system_key<>'' ORDER BY a.system_key''', (self.company,)).fetchall()
            clocks = db.execute('SELECT agent_id,paid_through_minute FROM system_wage_clocks WHERE company_id=?',
                                (self.company,)).fetchall()
        self.assertEqual({row['system_key'] for row in employees}, {'liem_iso','liem_it','liem_deputy'})
        self.assertTrue(all(row['id'] == row['assigned'] for row in employees))
        self.assertEqual(len(clocks), 3)
        first_minute = clocks[0]['paid_through_minute']
        self.assertTrue(all(row['paid_through_minute'] == first_minute for row in clocks))
        self.assertFalse(self.store.system_wages_once(now=first_minute*60+59))
        for _ in range(3):
            self.assertTrue(self.store.system_wages_once(now=(first_minute+1)*60))
        self.assertFalse(self.store.system_wages_once(now=(first_minute+1)*60))
        self.store = Store(self.path)
        for _ in range(3):
            self.assertTrue(self.store.system_wages_once(now=(first_minute+5)*60))
        self.assertFalse(self.store.system_wages_once(now=(first_minute+5)*60))
        finances = self.store.office_finances(self.owner,self.company)
        self.assertEqual({finances[row['id']]['balance'] for row in employees}, {5})
        self.assertEqual({finances[row['id']]['earned'] for row in employees}, {5})
        with self.store.connect() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM coin_ledger WHERE company_id=? AND kind='system_salary'",
                                        (self.company,)).fetchone()[0], 6)
        self.assertEqual(self.store.system_workflow_status(self.owner,self.company)['state'], 'pending')

    def test_auto_provision_graph_and_scoped_callback(self):
        agents = {row['system_key']: row['id'] for row in self.store.agents_all(self.owner,self.company)
                  if row['system_key']}
        with patch.dict('os.environ', {'N8N_RUN_SIGNING_KEY': 'a'*64}), \
             patch('ai_neo.n8n.client._configuration', return_value=('http://n8n:5678','key')), \
             patch('ai_neo.n8n.client._request', return_value={'data': []}) as preflight, \
             patch('ai_neo.iso.system_workflow.template_mcp_url', return_value='http://web:8000/mcp'), \
             patch('ai_neo.n8n.client.create_header_credential', return_value='system-cred') as credential, \
             patch('ai_neo.n8n.client.create_workflow', return_value='system-workflow') as create, \
             patch('ai_neo.n8n.client.publish_workflow', return_value={'activeVersionId':'v1'}) as publish:
            self.assertTrue(self.store.provision_system_workflow_once())
            preflight.assert_called_once_with('GET', '/api/v1/workflows', query={'limit': 1})
            self.assertFalse(self.store.provision_system_workflow_once())
            credential.assert_called_once()
            publish.assert_called_once_with('system-workflow')
            graph = create.call_args.args[0]
            self.assertEqual(len(graph['nodes']), 4)
            self.assertEqual([n['type'] for n in graph['nodes'][1:]], ['n8n-nodes-base.httpRequest']*3)
            self.assertEqual(graph['nodes'][0]['parameters']['rule']['interval'][0]['minutesInterval'],15)
            self.assertEqual([json.loads(n['notes'])['agent_id'] for n in graph['nodes'][1:]],
                             [agents[key] for key in ('liem_iso','liem_it','liem_deputy')])
            self.assertEqual(list(graph['connections']), ['Lịch điều hành','Liêm ISO · Quy trình',
                                                           'Liêm IT · Guardrail'])
            for room in ('iso','it','deputy'):
                self.assertEqual(system_step(self.store,self.company,room,_key(self.company))['department'],room)
            with self.assertRaises(ValueError):
                system_step(self.store,self.company,'iso','wrong')
        status = self.store.system_workflow_status(self.owner,self.company)
        self.assertEqual((status['state'],status['workflow_id'],status['credential_id']),
                         ('active','system-workflow','system-cred'))
        with patch('ai_neo.store.company_deletion._remove_remote') as remove:
            self.store.delete_company(self.owner,self.company,'Công ty ba phòng')
        self.assertIn((('workflows','system-workflow'),{'iso':False}), remove.call_args_list)
        self.assertIn((('credentials','system-cred'),{'iso':False}), remove.call_args_list)
        with self.store.connect() as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM system_wage_clocks WHERE company_id=?',
                                        (self.company,)).fetchone()[0],0)
            self.assertEqual(db.execute('PRAGMA foreign_key_check').fetchall(),[])

    def test_api_access_denied_keeps_workflow_pending_without_duplicate(self):
        with patch.dict('os.environ', {'N8N_RUN_SIGNING_KEY':'a'*64}), \
             patch('ai_neo.n8n.client._configuration', return_value=('http://n8n:5678','key')), \
             patch('ai_neo.n8n.client._request', side_effect=N8nAccessDenied('n8n trả HTTP 403')), \
             patch('ai_neo.iso.system_workflow.template_mcp_url', return_value='http://web:8000/mcp'), \
             patch('ai_neo.n8n.client.create_header_credential') as credential:
            self.assertFalse(self.store.provision_system_workflow_once(now=120))
            credential.assert_not_called()
        state = self.store.system_workflow_status(self.owner,self.company)
        self.assertEqual((state['state'],state['retry_after']),('pending',180))
        self.assertIn('403',state['last_error'])


class SystemWorkflowHttpTests(CompanyCase):
    def test_delete_is_visible_and_callback_requires_tenant_key(self):
        _, _, path = self.owner.create_company('Công ty cần xóa', 'empty')
        company = path.rsplit('/',1)[-1]
        home = self.owner.request(path)[1]
        self.assertIn('Workflow điều hành 3 phòng', home)
        self.assertIn(f'href="{path}/settings#delete-company"', home)
        settings = self.owner.request(path + '/settings')[1]
        self.assertIn('id="delete-company"', settings)
        self.assertIn(f'action="{path}/delete"', settings)
        endpoint = self.base + '/internal/system-workflow/' + company + '/iso'
        with self.assertRaises(HTTPError) as denied:
            self.owner.opener.open(Request(endpoint, data=b'{}', method='POST'), timeout=5)
        self.assertEqual(denied.exception.code, 403)
        self.assertEqual(self.owner.post(path + '/delete', confirmation='Công ty cần xóa')[0], 200)
        self.assertEqual(self.owner.request(path)[0], 404)

    def test_admin_can_queue_workflow_for_older_company(self):
        _, _, path = self.owner.create_company('Công ty cũ', 'empty')
        company = path.rsplit('/',1)[-1]
        with self.server.store.connect() as db:
            db.execute('DELETE FROM system_workflow_provisions WHERE company_id=?',(company,))
        admin, _, _ = self.quota_admin()
        self.assertIn('Cấp workflow ISO',admin.request('/admin/n8n/'+company)[1])
        self.assertEqual(self.owner.post('/admin/n8n/'+company+'/enable-system')[0],404)
        self.assertEqual(admin.post('/admin/n8n/'+company+'/enable-system')[0],200)
        self.assertEqual(self.server.store.system_workflow_status(
            self.server.store.check_credentials('owner@example.com','a long test password'),company)['state'],'pending')
