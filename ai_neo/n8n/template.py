"""A company-scoped, read-only workflow that can be imported into n8n."""

import json
import hashlib
import os
from copy import deepcopy
from uuid import uuid4
from urllib.parse import urlsplit


def template_mcp_url():
    """Return the address n8n can reach, not the browser's loopback URL."""
    override = os.environ.get('N8N_STUDIO_MCP_URL', '').strip()
    try:
        if override:
            candidate = override
        else:
            public = os.environ.get('PUBLIC_BASE_URL', 'http://127.0.0.1:8000').strip().rstrip('/')
            public_parts = urlsplit(public)
            candidate = ('http://web:8000/mcp' if public_parts.hostname in ('127.0.0.1', 'localhost', '::1')
                         else public + '/mcp')
        parsed = urlsplit(candidate)
        port = parsed.port
    except ValueError:
        raise ValueError('Địa chỉ MCP cho n8n chưa hợp lệ.') from None
    if (len(candidate) > 2048 or parsed.scheme not in ('http', 'https') or not parsed.hostname
            or parsed.username or parsed.password or parsed.path != '/mcp' or parsed.query or parsed.fragment
            or (port is not None and not 1 <= port <= 65535)
            or any(char in candidate for char in "\r\n\t '<>\";`")):
        raise ValueError('Địa chỉ MCP cho n8n chưa hợp lệ.')
    return candidate


def company_template(company):
    mcp_url = template_mcp_url()
    body = json.dumps({'jsonrpc':'2.0','id':1,'method':'tools/call',
                       'params':{'name':'neo_list_jobs','arguments':{'company_id':company['id']}}}, ensure_ascii=False)
    return {
        'id': uuid4().hex[:16],
        'name': 'Liêm Studio · Theo dõi công việc · ' + company['name'],
        'nodes': [
            {'parameters':{}, 'id':'manual', 'name':'Bắt đầu kiểm tra',
             'type':'n8n-nodes-base.manualTrigger', 'typeVersion':1, 'position':[0,0]},
            {'parameters':{'httpMethod':'POST', 'path':uuid4().hex,
                           'authentication':'headerAuth', 'responseMode':'lastNode',
                           'responseData':'firstEntryJson', 'options':{}},
             'id':'webhook', 'webhookId':str(uuid4()), 'name':'Yêu cầu từ Liêm Studio',
             'type':'n8n-nodes-base.webhook', 'typeVersion':2.2, 'position':[0,-180]},
            {'parameters':{'method':'POST', 'url':mcp_url, 'authentication':'genericCredentialType',
                           'genericAuthType':'httpHeaderAuth', 'sendBody':True, 'contentType':'json',
                           'specifyBody':'json', 'jsonBody':body, 'options':{}},
             'id':'jobs', 'name':'Lấy công việc công ty', 'type':'n8n-nodes-base.httpRequest',
             'typeVersion':4.2, 'position':[260,0]},
            {'parameters':{'content':'## Mẫu theo dõi Liêm Studio\n1. Tạo HTTP Header Auth trong n8n: Authorization = Bearer <token MCP>.\n2. Chọn credential ở node Lấy công việc công ty.\n3. Kiểm tra URL /mcp có thể truy cập từ container n8n rồi bấm Execute workflow.\nKết quả liệt kê trạng thái; mẫu không duyệt hoặc tạo ảnh/video.\nQuy trình: An → Minh → Linh → Khôi; Vy/Sơn → Mai → Hải → Thảo/Nam → Quân.', 'height':260, 'width':520},
             'id':'help', 'name':'Hướng dẫn', 'type':'n8n-nodes-base.stickyNote',
             'typeVersion':1, 'position':[0,220]},
        ],
        'connections':{
            'Bắt đầu kiểm tra':{'main':[[{'node':'Lấy công việc công ty','type':'main','index':0}]]},
            'Yêu cầu từ Liêm Studio':{'main':[[{'node':'Lấy công việc công ty','type':'main','index':0}]]},
        },
        'settings':{'executionOrder':'v1'}, 'active':False,
    }


MASTER_ID = 'liem-studio-master'


def clone_master(master, company, credential_id, run_credential_id, webhook_path):
    """Clone only the reviewed read-only master shape for one company."""
    if master.get('id') != MASTER_ID or not isinstance(master.get('nodes'), list):
        raise ValueError('Workflow mẫu gốc trên n8n chưa hợp lệ.')
    types = {node.get('type') for node in master['nodes'] if isinstance(node, dict)}
    if len(master['nodes']) != 4 or types != {'n8n-nodes-base.manualTrigger', 'n8n-nodes-base.webhook',
                                              'n8n-nodes-base.httpRequest', 'n8n-nodes-base.stickyNote'}:
        raise ValueError('Workflow mẫu gốc đã đổi; cần admin kiểm tra lại trước khi nhân bản.')
    source = next(node for node in master['nodes'] if node['type'] == 'n8n-nodes-base.httpRequest')
    webhook_source = next(node for node in master['nodes'] if node['type'] == 'n8n-nodes-base.webhook')
    try:
        body = json.loads(source['parameters']['jsonBody'])
        if body['params']['name'] != 'neo_list_jobs' or body['params']['arguments']['company_id'] != '00000000-0000-0000-0000-000000000000':
            raise KeyError
        if (source['parameters']['method'] != 'POST' or
                source['parameters']['authentication'] != 'genericCredentialType' or
                source['parameters']['genericAuthType'] != 'httpHeaderAuth' or
                webhook_source['parameters']['httpMethod'] != 'POST' or
                webhook_source['parameters']['authentication'] != 'headerAuth' or
                webhook_source['parameters']['responseMode'] != 'lastNode' or
                webhook_source['parameters']['responseData'] != 'firstEntryJson' or
                any(node.get('credentials') for node in master['nodes']) or
                master.get('connections') != company_template(company)['connections']):
            raise KeyError
    except (KeyError, TypeError, ValueError):
        raise ValueError('Workflow mẫu gốc không còn là mẫu đọc công việc đã duyệt.') from None
    version = hashlib.sha256(json.dumps({'nodes':master['nodes'], 'connections':master.get('connections')},
                                      sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:12]
    workflow = {'name':'Liêm Studio · Theo dõi công việc · ' + company['name'],
                'nodes':[], 'connections':deepcopy(master['connections']),
                'settings':{'executionOrder':'v1'}}
    for node in master['nodes']:
        clone = {key:deepcopy(node[key]) for key in ('name','type','typeVersion','position','parameters')}
        clone['id'] = uuid4().hex
        if node['type'] == 'n8n-nodes-base.webhook':
            clone['webhookId'] = str(uuid4())
        workflow['nodes'].append(clone)
    http_node = next(node for node in workflow['nodes'] if node['type'] == 'n8n-nodes-base.httpRequest')
    webhook_node = next(node for node in workflow['nodes'] if node['type'] == 'n8n-nodes-base.webhook')
    note_node = next(node for node in workflow['nodes'] if node['type'] == 'n8n-nodes-base.stickyNote')
    body['params']['arguments']['company_id'] = company['id']
    http_node['parameters']['url'] = template_mcp_url()
    http_node['parameters']['jsonBody'] = json.dumps(body, ensure_ascii=False)
    http_node['credentials'] = {'httpHeaderAuth':{'id':credential_id,
                                                              'name':'Liêm Studio · ' + company['id']}}
    webhook_node['parameters']['path'] = webhook_path
    webhook_node['credentials'] = {'httpHeaderAuth':{'id':run_credential_id,
                                                     'name':'Liêm Studio run · ' + company['id']}}
    note_node['parameters']['content'] = (
        '## Bản sao do admin cấp · Liêm Studio\n'
        'Công ty: ' + company['name'] + '\n'
        'Credential MCP chỉ đọc đã được gắn riêng cho công ty. Chạy kiểm tra thủ công trước khi bật lịch. '
        'Không dùng workflow này để duyệt, tạo media hoặc chi tiền.')
    return workflow, version
