"""One company governance graph for ISO, IT and the deputy in local n8n."""

import hashlib
import hmac
import json
import os
import time
from uuid import NAMESPACE_URL, uuid5

from ai_neo.n8n import client
from ai_neo.n8n.template import template_mcp_url


SCHEMA = '''
CREATE TABLE IF NOT EXISTS system_workflow_provisions (
 company_id TEXT PRIMARY KEY REFERENCES companies(id) ON DELETE CASCADE,
 workflow_id TEXT NOT NULL DEFAULT '', credential_id TEXT NOT NULL DEFAULT '',
 state TEXT NOT NULL DEFAULT 'pending' CHECK(state IN ('pending','provisioning','active','uncertain')),
 last_error TEXT NOT NULL DEFAULT '', retry_after INTEGER NOT NULL DEFAULT 0,
 claimed_at INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
'''

ROOMS = (
    ('iso', 'liem_iso', 'Liêm ISO · Quy trình'),
    ('it', 'liem_it', 'Liêm IT · Guardrail'),
    ('deputy', 'liem_deputy', 'Liêm Phó Giám Đốc · Skill'),
)


def ensure_system_workflow(db, company_id):
    db.execute('INSERT OR IGNORE INTO system_workflow_provisions(company_id) VALUES (?)', (company_id,))


def _key(company_id):
    secret = os.environ.get('N8N_RUN_SIGNING_KEY', '').strip()
    try:
        raw = bytes.fromhex(secret)
    except ValueError:
        raw = b''
    if len(raw) < 32:
        raise ValueError('Chưa cấu hình khóa chạy n8n an toàn.')
    return hmac.new(raw, ('system-workflow:' + company_id).encode(), hashlib.sha256).hexdigest()


def compile_system_workflow(company_id, agents, credential_id):
    base = template_mcp_url().removesuffix('/mcp')
    nodes = [{
        'id': str(uuid5(NAMESPACE_URL, company_id + '/system/trigger')), 'name': 'Lịch điều hành',
        'type': 'n8n-nodes-base.scheduleTrigger', 'typeVersion': 1.2,
        'position': [0, 0], 'parameters': {'rule': {'interval': [{'field': 'minutes', 'minutesInterval': 15}]}},
    }]
    connections = {}
    previous = 'Lịch điều hành'
    for index, (room, system_key, label) in enumerate(ROOMS):
        agent_id = agents[system_key]
        nodes.append({
            'id': str(uuid5(NAMESPACE_URL, company_id + '/system/' + room)), 'name': label,
            'type': 'n8n-nodes-base.httpRequest', 'typeVersion': 4.2,
            'position': [(index + 1) * 300, 0],
            'notes': json.dumps({'company_id': company_id, 'agent_id': agent_id,
                                 'department': room}, ensure_ascii=False),
            'parameters': {'method': 'POST',
                           'url': f'{base}/internal/system-workflow/{company_id}/{room}',
                           'authentication': 'genericCredentialType', 'genericAuthType': 'httpHeaderAuth',
                           'options': {}},
            'credentials': {'httpHeaderAuth': {'id': credential_id,
                                              'name': 'Liêm Studio system · ' + company_id}},
        })
        connections[previous] = {'main': [[{'node': label, 'type': 'main', 'index': 0}]]}
        previous = label
    return {'name': 'Liêm Studio · Điều hành 3 phòng · ' + company_id,
            'nodes': nodes, 'connections': connections, 'settings': {'executionOrder': 'v1'}}


def system_step(store, company_id, room, token):
    if room not in {entry[0] for entry in ROOMS} or not hmac.compare_digest(token, _key(company_id)):
        raise ValueError('Khóa workflow hệ thống không hợp lệ.')
    with store.connect() as db:
        row = db.execute('''SELECT p.state,a.id,a.name FROM system_workflow_provisions p
            JOIN agents a ON a.company_id=p.company_id AND a.system_key=? AND a.status='active'
            WHERE p.company_id=?''',
            (dict((key, agent) for key, agent, _ in ROOMS)[room], company_id)).fetchone()
        if not row or row['state'] != 'active':
            raise ValueError('Workflow hệ thống chưa hoạt động cho công ty này.')
        if room == 'iso':
            count = db.execute('''SELECT COUNT(*) FROM workflow_change_requests
                WHERE company_id=? AND state IN ('draft','admin_review')''', (company_id,)).fetchone()[0]
            count += db.execute('''SELECT COUNT(*) FROM iso_company_builds
                WHERE company_id=? AND state='draft' ''', (company_id,)).fetchone()[0]
        elif room == 'it':
            count = db.execute('''SELECT COUNT(*) FROM guardrail_events
                WHERE company_id=? AND decision<>'allow' AND created_at>=datetime('now','-1 day')''',
                (company_id,)).fetchone()[0]
        else:
            count = db.execute('''SELECT COUNT(*) FROM skill_improvements
                WHERE company_id=? AND status IN ('queued','running','received','draft','conflict','uncertain')''',
                (company_id,)).fetchone()[0]
        return {'company_id': company_id, 'department': room, 'agent_id': row['id'],
                'agent_name': row['name'], 'items_requiring_attention': count}


class SystemWorkflowMixin:
    def request_system_workflow(self, admin_id, company_id):
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            self._require_admin(db,admin_id)
            if not db.execute('SELECT 1 FROM companies WHERE id=?',(company_id,)).fetchone():
                from ai_neo.errors import NotFound
                raise NotFound
            ensure_system_workflow(db,company_id)

    def system_workflow_status(self, owner_id, company_id):
        with self.connect() as db:
            self._owned(db, owner_id, company_id)
            row = db.execute('SELECT * FROM system_workflow_provisions WHERE company_id=?',
                             (company_id,)).fetchone()
            return dict(row) if row else None

    def provision_system_workflow_once(self, now=None):
        now = int(time.time()) if now is None else int(now)
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('''SELECT p.company_id FROM system_workflow_provisions p
                JOIN companies c ON c.id=p.company_id
                WHERE p.state='pending' AND p.retry_after<=? ORDER BY p.created_at,p.company_id LIMIT 1''',
                (now,)).fetchone()
            if not row:
                return False
            company_id = row['company_id']
            agents = {a['system_key']: a['id'] for a in db.execute('''SELECT id,system_key FROM agents
                WHERE company_id=? AND status='active' AND system_key IN ('liem_iso','liem_it','liem_deputy')''',
                (company_id,))}
            if len(agents) != 3:
                db.execute('''UPDATE system_workflow_provisions SET last_error=?,retry_after=?
                    WHERE company_id=?''', ('Thiếu nhân sự phòng hệ thống.',now+60,company_id))
                return False
            try:
                client._configuration()
                _key(company_id)
                template_mcp_url()
            except ValueError as error:
                db.execute('''UPDATE system_workflow_provisions SET last_error=?,retry_after=?
                    WHERE company_id=?''', (str(error)[:300],now+60,company_id))
                return False
            db.execute("UPDATE system_workflow_provisions SET state='provisioning',claimed_at=?,last_error='' WHERE company_id=?",
                       (now,company_id))
        credential_id = workflow_id = ''
        try:
            # Reject an invalid or under-scoped key before creating any remote credential.
            client._request('GET', '/api/v1/workflows', query={'limit': 1})
            credential_id = client.create_header_credential('Liêm Studio system · ' + company_id,
                                                            'X-Liem-System-Key', _key(company_id))
            with self.connect() as db:
                db.execute('UPDATE system_workflow_provisions SET credential_id=? WHERE company_id=? AND state=?',
                           (credential_id,company_id,'provisioning'))
            graph = compile_system_workflow(company_id, agents, credential_id)
            workflow_id = client.create_workflow(graph)
            with self.connect() as db:
                db.execute('UPDATE system_workflow_provisions SET workflow_id=? WHERE company_id=? AND state=?',
                           (workflow_id,company_id,'provisioning'))
            published = client.publish_workflow(workflow_id)
            if not (published.get('activeVersionId') or published.get('active')):
                raise ValueError('n8n chưa xác nhận đã bật workflow hệ thống.')
            with self.connect() as db:
                db.execute('''UPDATE system_workflow_provisions SET state='active',last_error='',retry_after=0
                    WHERE company_id=? AND state='provisioning' AND workflow_id=?''', (company_id,workflow_id))
            return True
        except client.N8nAccessDenied as error:
            with self.connect() as db:
                db.execute('''UPDATE system_workflow_provisions SET state=?,last_error=?,retry_after=?
                    WHERE company_id=? AND state='provisioning' ''',
                    ('uncertain' if credential_id or workflow_id else 'pending',
                     str(error)[:300], now+60, company_id))
            return False
        except Exception as error:
            # After an API request, its outcome can be uncertain. Never retry and duplicate a remote workflow.
            with self.connect() as db:
                db.execute("UPDATE system_workflow_provisions SET state='uncertain',last_error=? WHERE company_id=? AND state='provisioning'",
                           (str(error)[:300],company_id))
            return False
