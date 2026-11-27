"""Compile reviewed catalog steps to native n8n Edit Fields + HTTP nodes."""

import json
from uuid import NAMESPACE_URL, uuid5

from .spec import FIELDS, OPTIONAL_FIELDS, VERSION, canonical, digest


def workflow_name(company, revision):
    return f"ISO · {company} · {revision}"


def compile_graph(company, revision, spec, credential, callback_credential):
    nodes, connections = [], {}
    auth = {"httpHeaderAuth": {"id": credential, "name": f"ISO {revision}"}}

    def node(name, kind, version, params, **extra):
        if nodes:
            connections[nodes[-1]["name"]] = {"main": [[{"node": name, "type": "main", "index": 0}]]}
        nodes.append(
            {
                "id": str(uuid5(NAMESPACE_URL, revision + "/" + name)),
                "name": name,
                "type": "n8n-nodes-base." + kind,
                "typeVersion": version,
                "position": [len(nodes) * 240, 0],
                "parameters": params,
                **extra,
            }
        )

    node(
        "Event",
        "webhook",
        2.1,
        {
            "httpMethod": "POST",
            "path": "iso-" + revision,
            "authentication": "headerAuth",
            "responseMode": "lastNode",
            "responseData": "firstEntryJson",
            "options": {},
        },
        webhookId=revision,
        credentials=auth,
    )
    for step in spec["steps"]:
        key = step["step_key"]
        parents = canonical(step["all_of"])
        # Only enumerated catalog keys and bounded integers enter expressions.
        attempt = f"$json.body.steps.{key}"
        predicate = (
            f"{attempt} && ({attempt}.state === 'blocked' || "
            f"({attempt}.state === 'rejected' && {attempt}.rework < {step['max_rework']})) && "
            f"{parents}.every(k => $json.body.steps[k].ready === true)"
        )
        node(
            key,
            "set",
            3.4,
            {
                "assignments": {
                    "assignments": [
                        {
                            "id": key,
                            "name": "open_" + key,
                            "type": "boolean",
                            "value": "={{ !!(" + predicate + ") }}",
                        }
                    ]
                },
                "includeOtherFields": True,
                "options": {},
            },
            notes=canonical({field: step[field] for field in FIELDS | OPTIONAL_FIELDS if field in step}),
        )
    node(
        "Giao việc",
        "httpRequest",
        4.2,
        {
            "method": "POST",
            "url": "http://web:8000/internal/iso/" + revision,
            "authentication": "genericCredentialType",
            "genericAuthType": "httpHeaderAuth",
            "sendBody": True,
            "specifyBody": "json",
            "jsonBody": "={{ JSON.stringify({event_id:$json.body.event_id,company_id:$json.body.company_id,"
            "revision_id:$json.body.revision_id,run_id:$json.body.run_id,execution_id:$execution.id,"
            "commands:Object.keys($json).filter(k=>k.startsWith('open_') && $json[k]===true)"
            ".map(k=>({step_key:k.slice(5),attempt:$json.body.steps[k.slice(5)].attempt,"
            "command_id:[$json.body.run_id,k.slice(5),$json.body.steps[k.slice(5)].attempt+"
            "($json.body.steps[k.slice(5)].state==='rejected'?1:0),'assign'].join('/')}))}) }}",
            "options": {},
        },
        credentials={"httpHeaderAuth": {"id": callback_credential, "name": "ISO callback " + revision}},
    )
    return {
        "name": workflow_name(company, revision),
        "nodes": nodes,
        "connections": connections,
        "settings": {"executionOrder": "v1"},
    }


def editor_patch(remote, spec):
    """Extract catalog notes only. An edited executable node can never be imported."""
    published = {node["id"]: node for node in remote["activeVersion"]["nodes"]}
    steps = {s["step_key"]: s for s in spec["steps"]}
    changes = []
    restored = []
    for node in remote["nodes"]:
        original = published.get(node["id"])
        if not original:
            raise ValueError("Editor có node ngoài catalog.")
        if node["name"] in steps and node.get("notes") != original.get("notes"):
            try:
                fields = json.loads(node.get("notes", ""))
            except (ValueError, TypeError):
                raise ValueError(f"Ghi chú của {node['name']} cần là JSON.") from None
            if not isinstance(fields, dict) or not FIELDS <= set(fields) or set(fields) - (FIELDS | OPTIONAL_FIELDS):
                raise ValueError("Ghi chú phải giữ đúng các trường của catalog.")
            changes.append({"step_key": node["name"], "set": fields})
            node = dict(node, notes=original["notes"])
        restored.append(node)
    if graph_hash(dict(remote, nodes=restored)) != graph_hash(remote["activeVersion"]):
        raise ValueError(
            "Editor đã đổi node, biểu thức hoặc cạnh. Khôi phục graph rồi đề xuất thay đổi bằng ISO."
        )
    if not changes:
        raise ValueError("Chưa có thay đổi trong ghi chú bước để soạn bản nháp.")
    return changes


def graph_hash(graph):
    # n8n adds non-executable editor metadata, but every node and its full
    # executable configuration is covered, including unexpected properties.
    return digest(
        {
            "compiler": VERSION,
            "nodes": sorted(graph["nodes"], key=lambda n: n["id"]),
            "connections": graph["connections"],
        }
    )
