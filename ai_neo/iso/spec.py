"""Versioned film actions. The model can edit data, never n8n nodes or expressions."""

from copy import deepcopy
from hashlib import sha256
import json

from ai_neo.studio_pipeline.contracts import NODES, NODE_MAP

VERSION = "studio-film/1"
FIELDS = {"role_slot_id", "all_of", "review", "max_rework"}
OPTIONAL_FIELDS = {"fallback_role_slot_id", "category_role_slots"}
# Media workers read these concrete artifacts irrespective of the display order.
REQUIRED = {key: set(parents) for key, _, _, _, parents, _ in NODES}
REQUIRED["music"] = {"takes"}
EVENT_SCHEMA = {"type": "run.started", "issuer": "company_owner", "deduplicate_by": "event_id"}


def contract(key, parents, company):
    output = NODE_MAP[key][5]
    return {
        "task_type": "studio_job",
        "output_schema": output,
        "inputs": [
            {"step_key": k, "artifact": NODE_MAP[k][5], "decision": ["approved", "auto_passed"]}
            for k in sorted(parents)
        ],
        "on_failed": "hold_for_reconciliation",
        "on_rejected": "rework_same_slot_or_stop",
        "deadline_policy": "studio_worker_timeout",
        "retry_policy": "studio_plan_budget_and_attempts",
        "connector": {"company_id": company, "kind": "company_film_connection_or_manual_evidence"},
    }


def canonical(data):
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"), sort_keys=True)


def digest(data):
    return sha256(canonical(data).encode()).hexdigest()


def baseline(db, company):
    slots = dict(
        db.execute(
            """SELECT w.studio_key,s.id FROM workflow_steps w JOIN workflow_role_slots s
        ON s.role_id=w.role_id AND s.company_id=w.company_id
        WHERE w.company_id=? AND w.studio_key<>''""",
            (company,),
        )
    )
    return {
        "version": VERSION,
        "trigger": EVENT_SCHEMA.copy(),
        "company_id": company,
        "steps": [
            {
                "step_key": key,
                "action": key,
                "role_slot_id": slots.get(key, ""),
                "all_of": sorted(REQUIRED[key]),
                "review": "inherit",
                "max_rework": 0,
                "contract": contract(key, REQUIRED[key], company),
            }
            for key, _, person, _, _, _ in NODES
        ],
    }


def simulate(spec, slots):
    if (
        not isinstance(spec, dict)
        or set(spec) != {"version", "trigger", "steps", "company_id"}
        or (spec["version"] != VERSION or spec["trigger"] != EVENT_SCHEMA)
    ):
        raise ValueError("WorkflowSpec hoặc trigger chưa hỗ trợ.")
    steps = spec["steps"]
    if not isinstance(steps, list) or len(steps) != len(NODES):
        raise ValueError("Quy trình phim cần đủ 11 bước trong catalog.")
    pending = {}
    for step in steps:
        if (not isinstance(step, dict) or not FIELDS | {"action", "step_key", "contract"} <= set(step)
                or set(step) - (FIELDS | OPTIONAL_FIELDS | {"action", "step_key", "contract"})):
            raise ValueError("Bước chứa trường ngoài catalog.")
        key = step["step_key"]
        if not isinstance(key, str) or key not in NODE_MAP or step["action"] != key or key in pending:
            raise ValueError(f"Bước {key}: hành động không hợp lệ hoặc trùng.")
        deps = step["all_of"]
        if (
            not isinstance(deps, list)
            or not all(isinstance(k, str) and k in NODE_MAP for k in deps)
            or (len(deps) != len(set(deps)) or not REQUIRED[key].issubset(deps))
        ):
            raise ValueError(f"Bước {key}: thiếu tài liệu đầu vào bắt buộc hoặc sai bước nguồn.")
        if not isinstance(step["role_slot_id"], str) or step["role_slot_id"] not in slots:
            raise ValueError(f"Bước {key}: vị trí không thuộc công ty hoặc đã lưu trữ.")
        fallback = step.get('fallback_role_slot_id', '')
        if not isinstance(fallback, str) or (fallback and (fallback not in slots or fallback == step['role_slot_id'])):
            raise ValueError(f"Bước {key}: vị trí dự phòng không hợp lệ hoặc trùng vị trí chính.")
        routes = step.get('category_role_slots', {})
        if (not isinstance(routes, dict) or set(routes) not in (set(), {'product', 'news'})
                or any(not isinstance(value, str) or value not in slots for value in routes.values())):
            raise ValueError(f"Bước {key}: cần vị trí hợp lệ cho cả sản phẩm và tin tức.")
        if step["contract"] != contract(key, deps, spec["company_id"]):
            raise ValueError(f"Bước {key}: hợp đồng bàn giao khác catalog.")
        if (
            step["review"] not in ("owner", "inherit")
            or type(step["max_rework"]) is not int
            or not 0 <= step["max_rework"] <= 5
        ):
            raise ValueError(f"Bước {key}: chính sách duyệt hoặc số lần làm lại không hợp lệ.")
        pending[key] = set(deps)
    waves = []
    while pending:
        ready = sorted(key for key, deps in pending.items() if not deps)
        if not ready:
            raise ValueError("Chu trình phụ thuộc tại: " + ", ".join(sorted(pending)))
        waves.append(ready)
        for key in ready:
            del pending[key]
        for deps in pending.values():
            deps.difference_update(ready)
    return waves


def apply_patch(base, changes, slots):
    if not isinstance(changes, list) or not 1 <= len(changes) <= 32:
        raise ValueError("Cần 1–32 thay đổi bước.")
    result = deepcopy(base)
    indexed = {s["step_key"]: s for s in result["steps"]}
    for change in changes:
        if not isinstance(change, dict) or set(change) != {"step_key", "set"}:
            raise ValueError("Patch cần step_key và set.")
        fields = change["set"]
        key = change["step_key"]
        if (
            not isinstance(key, str)
            or key not in indexed
            or not isinstance(fields, dict)
            or not fields
            or set(fields) - (FIELDS | OPTIONAL_FIELDS)
        ):
            raise ValueError(f"Bước {key}: thay đổi ngoài catalog.")
        indexed[key].update(fields)
        if (
            "all_of" in fields
            and isinstance(fields["all_of"], list)
            and all(isinstance(k, str) and k in NODE_MAP for k in fields["all_of"])
        ):
            indexed[key]["contract"] = contract(key, fields["all_of"], base["company_id"])
    simulate(result, slots)
    return result
