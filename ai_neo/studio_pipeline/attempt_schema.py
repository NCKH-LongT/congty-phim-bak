"""Approval history for film plan attempt increases."""

SCHEMA = """
CREATE TABLE IF NOT EXISTS studio_attempt_requests (
 id TEXT PRIMARY KEY,
 plan_id TEXT NOT NULL REFERENCES studio_plans(id) ON DELETE CASCADE,
 requested_by TEXT NOT NULL REFERENCES users(id),
 requested_limit INTEGER NOT NULL CHECK(requested_limit > 0),
 reason TEXT NOT NULL DEFAULT '',
 status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','approved','rejected')),
 granted_limit INTEGER CHECK(granted_limit > 0),
 decided_by TEXT REFERENCES users(id), decision_note TEXT NOT NULL DEFAULT '',
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, decided_at TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS studio_attempt_pending_plan
 ON studio_attempt_requests(plan_id) WHERE status='pending';
CREATE INDEX IF NOT EXISTS studio_attempt_plan ON studio_attempt_requests(plan_id);
"""
