"""Shared constants and helpers for social world."""

from datetime import datetime
from datetime import timedelta
from difflib import SequenceMatcher
import random
import re
from zoneinfo import ZoneInfo


VN = ZoneInfo('Asia/Ho_Chi_Minh')


RNG = random.SystemRandom()


TRAITS = ('sociability', 'curiosity', 'frugality', 'patience')


SCHEMA = '''
CREATE TABLE IF NOT EXISTS office_businesses (
 company_id TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE, place INTEGER NOT NULL,
 balance INTEGER NOT NULL DEFAULT 0 CHECK(balance>=0), quality INTEGER NOT NULL DEFAULT 78,
 service_seconds INTEGER NOT NULL DEFAULT 18, ready_at INTEGER NOT NULL DEFAULT 0,
 discount INTEGER NOT NULL DEFAULT 0, promo_until INTEGER NOT NULL DEFAULT 0,
 next_review INTEGER NOT NULL DEFAULT 0, lease TEXT NOT NULL DEFAULT '',
 decision TEXT NOT NULL DEFAULT 'Chờ quan sát khách và doanh thu.', PRIMARY KEY(company_id,place));
CREATE TABLE IF NOT EXISTS office_menu (
 company_id TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE, slot INTEGER NOT NULL,
 place INTEGER NOT NULL, name TEXT NOT NULL, price INTEGER NOT NULL, hunger INTEGER NOT NULL,
 mood INTEGER NOT NULL, created_at INTEGER NOT NULL, PRIMARY KEY(company_id,slot));
CREATE TABLE IF NOT EXISTS business_ledger (
 id TEXT PRIMARY KEY, company_id TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
 place INTEGER NOT NULL, kind TEXT NOT NULL, amount INTEGER NOT NULL, note TEXT NOT NULL,
 visit_id TEXT, created_at INTEGER NOT NULL, UNIQUE(visit_id,kind));
CREATE TABLE IF NOT EXISTS office_receipts (
 visit_id TEXT PRIMARY KEY REFERENCES office_visits(id) ON DELETE CASCADE,
 company_id TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
 agent_id TEXT NOT NULL REFERENCES agents(id), place INTEGER NOT NULL, item_name TEXT NOT NULL,
 price INTEGER NOT NULL, quality INTEGER NOT NULL, wait_seconds INTEGER NOT NULL,
 rating INTEGER NOT NULL, complaint TEXT NOT NULL, created_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS business_decisions (
 id TEXT PRIMARY KEY,company_id TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
 place INTEGER NOT NULL,action TEXT NOT NULL,reason TEXT NOT NULL,source TEXT NOT NULL,created_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS office_schedules (
 id TEXT PRIMARY KEY,company_id TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
 title TEXT NOT NULL,brief TEXT NOT NULL DEFAULT '',kind TEXT NOT NULL,
 agent_id TEXT REFERENCES agents(id),cadence TEXT NOT NULL,interval_minutes INTEGER NOT NULL DEFAULT 1440,
 local_time TEXT NOT NULL DEFAULT '09:00',next_run INTEGER NOT NULL,enabled INTEGER NOT NULL DEFAULT 1,
 builtin_key TEXT, UNIQUE(company_id,builtin_key));
CREATE TABLE IF NOT EXISTS office_schedule_runs (
 id TEXT PRIMARY KEY,schedule_id TEXT NOT NULL REFERENCES office_schedules(id) ON DELETE CASCADE,
 due_at INTEGER NOT NULL,task_id TEXT REFERENCES tasks(id),status TEXT NOT NULL,detail TEXT NOT NULL,
 created_at INTEGER NOT NULL,UNIQUE(schedule_id,due_at));
CREATE INDEX IF NOT EXISTS schedule_due ON office_schedules(enabled,next_run);
CREATE INDEX IF NOT EXISTS receipts_company ON office_receipts(company_id,created_at);
CREATE TABLE IF NOT EXISTS coin_economy_policies (
 company_id TEXT PRIMARY KEY REFERENCES companies(id) ON DELETE CASCADE,
 interest_bps INTEGER NOT NULL DEFAULT 60 CHECK(interest_bps BETWEEN 0 AND 1000),
 updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS coin_interest_events (
 id TEXT PRIMARY KEY, company_id TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
 agent_id TEXT NOT NULL REFERENCES agents(id), amount INTEGER NOT NULL,
 interest_bps INTEGER NOT NULL, periods INTEGER NOT NULL,
 charged_on TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
'''


def text_key(text):
    return ' '.join(re.sub(r'[^\w\s]', ' ', text.casefold()).split())


def repeats(line, recent):
    key = text_key(line)
    return bool(key) and any(key == text_key(old) or
        (len(key.split()) >= 6 and SequenceMatcher(None,key,text_key(old)).ratio() > .86) for old in recent)


def next_occurrence(cadence, interval, local_time, now):
    if cadence == 'interval':
        return now + interval * 60
    hour, minute = map(int, local_time.split(':'))
    candidate = datetime.fromtimestamp(now,VN).replace(hour=hour,minute=minute,second=0,microsecond=0)
    if candidate.timestamp() <= now: candidate += timedelta(days=1)
    return int(candidate.timestamp())
