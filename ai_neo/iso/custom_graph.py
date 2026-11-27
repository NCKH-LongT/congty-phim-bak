"""Compile reviewed custom blueprint steps into an n8n dispatch graph."""

import hashlib
import json
from copy import deepcopy
from uuid import NAMESPACE_URL, uuid5


def graph_hash(graph):
    nodes = deepcopy(graph['nodes'])
    # n8n rewrites the display name of attached credentials on readback.
    # Credential IDs and every executable node parameter remain covered.
    for node in nodes:
        for credential in (node.get('credentials') or {}).values():
            credential.pop('name', None)
    return hashlib.sha256(json.dumps({'nodes': nodes, 'connections': graph['connections']},
        ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def compile_graph(company_id, build_id, spec, callback_credential, run_credential, webhook_path):
    names = {step['key']: 'Giao · ' + step['key'] for step in spec['steps']}
    nodes = [{
        'id': str(uuid5(NAMESPACE_URL, build_id + '/start')),
        'name': 'Start', 'type': 'n8n-nodes-base.webhook', 'typeVersion': 2.2,
        'position': [0, 0], 'webhookId': build_id,
        'parameters': {'httpMethod': 'POST', 'path': webhook_path, 'authentication': 'headerAuth',
                       'responseMode': 'lastNode', 'responseData': 'firstEntryJson', 'options': {}},
        'credentials': {'httpHeaderAuth': {'id': run_credential, 'name': 'Custom run ' + build_id}},
    }]
    depth = {}
    for step in spec['steps']:
        depth[step['key']] = 1 + max((depth[parent] for parent in step['depends_on']), default=0)
    levels = {}
    for step in spec['steps']:
        level = depth[step['key']]
        position = levels.get(level, 0)
        levels[level] = position + 1
        key = step['key']
        nodes.append({
            'id': str(uuid5(NAMESPACE_URL, build_id + '/' + key)),
            'name': names[key], 'type': 'n8n-nodes-base.httpRequest', 'typeVersion': 4.2,
            'position': [level * 300, position * 180],
            'notes': json.dumps({'department_role': step['role_key'], 'input': step['input'],
                                 'output': step['output'], 'review': step['review'],
                                 'depends_on': step['depends_on']}, ensure_ascii=False, sort_keys=True),
            'parameters': {'method': 'POST',
                           'url': 'http://web:8000/internal/custom-step/' + build_id + '/' + key,
                           'authentication': 'genericCredentialType', 'genericAuthType': 'httpHeaderAuth',
                           'sendBody': True, 'specifyBody': 'json',
                           'jsonBody': "={{ JSON.stringify({run_id: $('Start').first().json.body.run_id}) }}",
                           'options': {}},
            'credentials': {'httpHeaderAuth': {'id': callback_credential,
                                                'name': 'Custom step ' + build_id}},
        })
    edges = {'Start': []} | {name: [] for name in names.values()}
    for step in spec['steps']:
        for parent in step['depends_on'] or [None]:
            edges[names[parent] if parent else 'Start'].append(
                {'node': names[step['key']], 'type': 'main', 'index': 0})
    connections = {name: {'main': [targets]} for name, targets in edges.items() if targets}
    return {'name': f'ISO custom · {company_id} · {build_id}', 'nodes': nodes,
            'connections': connections, 'settings': {'executionOrder': 'v1'}}
