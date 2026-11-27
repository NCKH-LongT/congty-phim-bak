"""Shared constants and helpers for studio pipeline."""

import json
import math
from pathlib import Path
from uuid import uuid4
from .questions import QUESTION_SCHEMA


BLUEPRINT = json.loads((Path(__file__).resolve().parents[1] / 'studio_blueprint.json').read_text())


NODES = (
    ('brief', '01 · Ý tưởng và brief', 'An', 'manual', (), 'text'),
    ('story', '02 · Cốt truyện', 'Minh', 'manual', ('brief',), 'text'),
    ('episode', '03 · Kịch bản tập', 'Linh', 'manual', ('story',), 'text'),
    ('shots', '04 · Thiết kế shot', 'Khôi', 'auto', ('episode',), 'text'),
    ('characters', '05A · Nhân vật', 'Vy', 'manual', ('story',), 'image'),
    ('environment', '05B · Bối cảnh và đạo cụ', 'Sơn', 'auto', ('story',), 'image'),
    ('package', '06 · Ghép prompt và ảnh', 'Mai', 'auto', ('shots', 'characters', 'environment'), 'mapping'),
    ('takes', '07 · Quay từng shot', 'Hải', 'manual', ('package',), 'video'),
    ('edit', '08 · Ráp, thoại và phụ đề', 'Thảo', 'auto', ('takes',), 'edit'),
    ('music', '09 · Tìm và cắt nhạc', 'Nam', 'auto', ('edit',), 'music'),
    ('master', '10 · Render và bàn giao', 'Quân', 'manual', ('edit', 'music'), 'master'),
)


NODE_MAP = {node[0]: node for node in NODES}


CATEGORIES = ('text', 'image', 'video', 'post', 'reserve')


SCHEMA = """
CREATE TABLE IF NOT EXISTS studio_plans (
 id TEXT PRIMARY KEY, company_id TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
 project_id TEXT NOT NULL, title TEXT NOT NULL, brief TEXT NOT NULL,
 episode TEXT NOT NULL DEFAULT '', shot_group TEXT NOT NULL DEFAULT '', shot TEXT NOT NULL DEFAULT '',
 budgets TEXT NOT NULL, max_attempts INTEGER NOT NULL DEFAULT 2,
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS studio_dependencies (
 job_id TEXT NOT NULL REFERENCES workflow_jobs(id) ON DELETE CASCADE,
 requires_id TEXT NOT NULL REFERENCES workflow_jobs(id) ON DELETE CASCADE,
 PRIMARY KEY(job_id,requires_id), CHECK(job_id != requires_id)
);
CREATE TABLE IF NOT EXISTS studio_urged_jobs (
 job_id TEXT PRIMARY KEY REFERENCES workflow_jobs(id) ON DELETE CASCADE,
 revision INTEGER NOT NULL, requested_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS studio_review_policies (
 company_id TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
 project_id TEXT NOT NULL, episode TEXT NOT NULL DEFAULT '', shot_group TEXT NOT NULL DEFAULT '', shot TEXT NOT NULL DEFAULT '',
 mode TEXT NOT NULL CHECK(mode IN ('manual','auto')),
 PRIMARY KEY(company_id,project_id,episode,shot_group,shot)
);
CREATE TABLE IF NOT EXISTS studio_auto_media_review (
 company_id TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
 project_id TEXT NOT NULL,
 PRIMARY KEY(company_id,project_id)
);
CREATE TABLE IF NOT EXISTS studio_requests (
 id TEXT PRIMARY KEY, job_id TEXT NOT NULL REFERENCES workflow_jobs(id) ON DELETE CASCADE,
 revision INTEGER NOT NULL, attempt INTEGER NOT NULL, provider TEXT NOT NULL, model_name TEXT NOT NULL,
 request_key TEXT NOT NULL UNIQUE, status TEXT NOT NULL, reserved_usd REAL NOT NULL,
 actual_usd REAL, provider_job_id TEXT NOT NULL DEFAULT '', error_text TEXT NOT NULL DEFAULT '',
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, UNIQUE(job_id,revision,attempt)
);
CREATE TABLE IF NOT EXISTS studio_evidence (
 id TEXT PRIMARY KEY, job_id TEXT NOT NULL REFERENCES workflow_jobs(id) ON DELETE CASCADE,
 revision INTEGER NOT NULL, manifest TEXT NOT NULL, verified_by TEXT NOT NULL REFERENCES users(id),
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS studio_user_directives (
 id TEXT PRIMARY KEY, plan_id TEXT NOT NULL REFERENCES studio_plans(id) ON DELETE CASCADE,
 job_id TEXT NOT NULL REFERENCES workflow_jobs(id) ON DELETE CASCADE,
 plan_revision INTEGER NOT NULL, input_revision INTEGER NOT NULL,
 kind TEXT NOT NULL, text TEXT NOT NULL,
 created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%f','now'))
);
CREATE INDEX IF NOT EXISTS studio_user_directives_plan ON studio_user_directives(plan_id,plan_revision,job_id);
"""


def uid():
    return str(uuid4())


def handoff_response_format(base_url, node_key=''):
    if base_url.rstrip('/') not in ('https://generativelanguage.googleapis.com/v1beta/openai', 'https://api.anthropic.com/v1'):
        return {'type': 'json_object'}
    # Gemini and direct Anthropic support JSON Schema on their compatible endpoint.
    # Still validate the actual IDs, revision and review status after generation.
    properties = {
        'task_id': {'type': 'string'},
        'project_id': {'type': 'string'},
        'input_revision': {'type': 'integer'},
        'status': {'type': 'string', 'enum': ['draft']},
        'output': {'type': 'string', 'description': 'Nội dung bàn giao đầy đủ; giải thích bằng tiếng Việt có dấu, phần sáng tác phim theo ngôn ngữ người dùng yêu cầu (ví dụ tiếng Anh cho kịch bản và prompt).'},
        'missing': {'type': 'array', 'items': {'type': 'string'},
                    'description': 'Các câu hỏi tiếng Việt có dấu, mỗi mục chỉ hỏi một quyết định thực sự còn thiếu.'},
        'questions': QUESTION_SCHEMA,
        'next_recipient': {'type': 'string'},
        'estimated_cost': {'type': 'number'},
    }
    if node_key in ('episode','shots'):
        from ai_neo.film_sync.script_schema import EPISODES
        properties['episodes'] = EPISODES
    return {'type': 'json_schema', 'json_schema': {'name': 'studio_handoff', 'strict': True,
        'schema': {'type': 'object', 'properties': properties, 'required': list(properties),
                   'additionalProperties': False}}}


def normalize_budgets(budgets):
    """None/blank is unlimited. Zero is an explicit zero-dollar cap."""
    if budgets is None:
        return dict.fromkeys(CATEGORIES)
    if set(budgets) != set(CATEGORIES):
        raise ValueError('Cần đủ năm mục ngân sách.')
    result = {}
    for key, value in budgets.items():
        number = None if value is None or str(value).strip() == '' else float(value)
        if number is not None and (not math.isfinite(number) or not 0 <= number <= 10000):
            raise ValueError('Ngân sách từ 0–10.000 USD; để trống = không giới hạn.')
        result[key] = number
    return result
