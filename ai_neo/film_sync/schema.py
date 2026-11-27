"""Durable, per-plan Film Studio operations. No credentials are stored in payloads."""

SCHEMA = '''
CREATE TABLE IF NOT EXISTS studio_film_operations (
 id TEXT PRIMARY KEY, company_id TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
 plan_id TEXT NOT NULL REFERENCES studio_plans(id) ON DELETE CASCADE,
 job_id TEXT REFERENCES workflow_jobs(id) ON DELETE CASCADE,
 run_id TEXT REFERENCES workflow_runs(id) ON DELETE CASCADE,
 kind TEXT NOT NULL, revision INTEGER NOT NULL, operation_key TEXT NOT NULL UNIQUE,
 payload TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'queued', error_text TEXT NOT NULL DEFAULT '',
 result_json TEXT NOT NULL DEFAULT '{}', remote_job_id TEXT NOT NULL DEFAULT '',
 attempts INTEGER NOT NULL DEFAULT 0, next_at INTEGER NOT NULL DEFAULT 0,
 claim_token TEXT NOT NULL DEFAULT '', mail_id TEXT NOT NULL DEFAULT '',
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS studio_film_pending ON studio_film_operations(status,next_at);
CREATE TABLE IF NOT EXISTS studio_film_targets (
 job_id TEXT NOT NULL REFERENCES workflow_jobs(id) ON DELETE CASCADE,
 revision INTEGER NOT NULL, project_id TEXT NOT NULL, target_json TEXT NOT NULL,
 PRIMARY KEY(job_id,revision)
);
'''

LABELS = {
    'queued': 'Chờ đồng bộ', 'running': 'Đang liên hệ Film Studio',
    'waiting_connection': 'Cần kết nối Film Studio', 'waiting_project': 'Chờ dự án / đầu vào đồng bộ',
    'waiting_capability': 'Film Studio cần bổ sung công cụ', 'waiting_review': 'Chờ duyệt / bổ sung cấu hình',
    'polling': 'Film Studio đang tạo media', 'succeeded': 'Đã nhận xác nhận từ Film Studio',
    'uncertain': 'Cần kiểm tra lượt gửi trước', 'error': 'Cần xử lý đồng bộ',
    'cancelled': 'Đã hủy', 'superseded': 'Phiên bản cũ',
}

MEDIA_ROUTES = {'characters': 'seedream', 'environment': 'department_image',
                'package': 'asset_mapping', 'takes': 'film_video', 'master': 'film_render'}
