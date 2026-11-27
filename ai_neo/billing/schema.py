"""Real credit accounting, independent of office coins; integer VND and micro-USD."""

SCHEMA = '''
CREATE TABLE IF NOT EXISTS billing_prices (
 model TEXT PRIMARY KEY, provider_usd INTEGER NOT NULL CHECK(provider_usd>=0),
 sale_usd INTEGER CHECK(sale_usd>=0), exchange_vnd INTEGER NOT NULL DEFAULT 0 CHECK(exchange_vnd>=0),
 enabled INTEGER NOT NULL DEFAULT 0, revision INTEGER NOT NULL DEFAULT 1,
 source_url TEXT NOT NULL, source_checked TEXT NOT NULL, synced_at TEXT,
 source_json TEXT NOT NULL DEFAULT '{}', updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS billing_price_audit (
 id INTEGER PRIMARY KEY, actor_id TEXT NOT NULL REFERENCES users(id), action TEXT NOT NULL,
 snapshot TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS credit_accounts (
 user_id TEXT PRIMARY KEY REFERENCES users(id), balance INTEGER NOT NULL DEFAULT 0 CHECK(balance>=0),
 held INTEGER NOT NULL DEFAULT 0 CHECK(held>=0 AND held<=balance)
);
CREATE TABLE IF NOT EXISTS credit_ledger (
 id INTEGER PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id), event_key TEXT UNIQUE NOT NULL,
 amount INTEGER NOT NULL, held_delta INTEGER NOT NULL, balance_after INTEGER NOT NULL,
 held_after INTEGER NOT NULL, description TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS credit_topups (
 id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id), intent TEXT NOT NULL,
 order_code INTEGER UNIQUE NOT NULL, amount INTEGER NOT NULL CHECK(amount>0),
 status TEXT NOT NULL DEFAULT 'creating', payment_link_id TEXT UNIQUE, checkout_url TEXT NOT NULL DEFAULT '',
 error TEXT NOT NULL DEFAULT '', next_at INTEGER NOT NULL DEFAULT 0,
 paid_amount INTEGER NOT NULL DEFAULT 0, receipt_json TEXT NOT NULL DEFAULT '{}',
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, paid_at TEXT,
 UNIQUE(user_id,intent)
);
CREATE TABLE IF NOT EXISTS billing_image_purchases (
 id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id), company_id TEXT NOT NULL REFERENCES companies(id),
 project_id TEXT NOT NULL, request_key TEXT NOT NULL, request_hash TEXT NOT NULL,
 op_id TEXT REFERENCES studio_film_operations(id), model TEXT NOT NULL,
 sale_usd INTEGER NOT NULL, provider_usd INTEGER NOT NULL, exchange_vnd INTEGER NOT NULL,
 credits INTEGER NOT NULL, admin_exempt INTEGER NOT NULL, price_revision INTEGER NOT NULL,
 status TEXT NOT NULL DEFAULT 'held', remote_job_id TEXT, response_json TEXT,
 actual_provider_usd INTEGER, next_at INTEGER NOT NULL DEFAULT 0, note TEXT NOT NULL DEFAULT '',
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, settled_at TEXT,
 UNIQUE(company_id,project_id,request_key), UNIQUE(company_id,project_id,remote_job_id)
);
CREATE INDEX IF NOT EXISTS billing_image_poll ON billing_image_purchases(status,next_at);
'''
