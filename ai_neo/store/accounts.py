"""Accounts, authentication and session persistence."""

import hmac
import os
import secrets
import time
from ai_neo.resource_limits import validate_limits, DEFAULT_WORKERS, DEFAULT_JOBS
from ai_neo.store.common import SESSION_DURATION, new_id, password_digest, token_digest, NotFound


class AccountsMixin:
    def register(self, email, password):
        salt = secrets.token_bytes(16)
        digest = password_digest(password, salt)
        user_id = new_id()
        with self.connect() as connection:
            connection.execute(
                "INSERT INTO users (id,email,password_salt,password_digest,role) VALUES (?, ?, ?, ?, 'user')",
                (user_id, email, salt, digest),
            )
        return user_id

    def bootstrap_admin(self):
        generated = None
        with self.connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            if connection.execute("SELECT 1 FROM users WHERE role = 'admin' LIMIT 1").fetchone():
                return
            first = connection.execute("SELECT id FROM users ORDER BY rowid LIMIT 1").fetchone()
            if first:
                connection.execute("UPDATE users SET role = 'admin', is_active = 1 WHERE id = ?", (first["id"],))
                return
            email = os.environ.get("NEO_ADMIN_EMAIL", "admin@ai-neo.local").strip().casefold()
            password = os.environ.get("NEO_ADMIN_PASSWORD", "")
            if not password:
                password = secrets.token_urlsafe(24)
                generated = (email, password)
            if len(password) < 12 or len(password) > 128 or "@" not in email:
                raise ValueError("NEO_ADMIN_EMAIL hoặc NEO_ADMIN_PASSWORD chưa hợp lệ")
            salt = secrets.token_bytes(16)
            connection.execute(
                """INSERT INTO users (id,email,password_salt,password_digest,role)
                   VALUES (?,?,?,?, 'admin')""",
                (new_id(), email, salt, password_digest(password, salt)),
            )
        if generated:
            credentials = self.path.parent / "admin-credentials.txt"
            credentials.write_text(f"Email: {generated[0]}\nPassword: {generated[1]}\n", encoding="utf-8")
            credentials.chmod(0o600)

    def admin_users(self, admin_id):
        with self.connect() as connection:
            self._require_admin(connection, admin_id)
            return connection.execute("SELECT * FROM user_resource_usage ORDER BY email").fetchall()

    @staticmethod
    def _require_admin(connection, admin_id):
        if connection.execute("SELECT 1 FROM users WHERE id = ? AND role = 'admin' AND is_active = 1", (admin_id,)).fetchone() is None:
            raise NotFound

    def create_user_by_admin(self, admin_id, email, password, role, workers=DEFAULT_WORKERS, jobs=DEFAULT_JOBS):
        if role not in ("admin", "user"):
            raise ValueError("Vai trò tài khoản chưa hợp lệ")
        salt = secrets.token_bytes(16)
        user_id = new_id()
        with self.connect() as connection:
            self._require_admin(connection, admin_id)
            workers, jobs = validate_limits(workers, jobs)
            connection.execute(
                "INSERT INTO users (id,email,password_salt,password_digest,role,worker_limit,job_limit) VALUES (?,?,?,?,?,?,?)",
                (user_id, email, salt, password_digest(password, salt), role, workers, jobs),
            )
        return user_id

    def update_user_by_admin(self, admin_id, user_id, role, is_active):
        if role not in ("admin", "user"):
            raise ValueError("Vai trò tài khoản chưa hợp lệ")
        with self.connect() as connection:
            self._require_admin(connection, admin_id)
            target = connection.execute("SELECT role FROM users WHERE id = ?", (user_id,)).fetchone()
            if target is None:
                raise NotFound
            if target["role"] == "admin" and (role != "admin" or not is_active):
                count = connection.execute("SELECT COUNT(*) FROM users WHERE role = 'admin' AND is_active = 1").fetchone()[0]
                if count <= 1:
                    raise ValueError("Phải giữ ít nhất một admin hoạt động")
            connection.execute("UPDATE users SET role = ?, is_active = ? WHERE id = ?", (role, int(is_active), user_id))

    def check_credentials(self, email, password):
        with self.connect() as connection:
            account = connection.execute(
                "SELECT * FROM users WHERE email = ? AND is_active = 1", (email,)
            ).fetchone()
        salt = account["password_salt"] if account else bytes(16)
        digest = password_digest(password, salt)
        if account and hmac.compare_digest(digest, account["password_digest"]):
            return account["id"]
        return None

    def consume_turnstile_token(self, token):
        """Persist one-use protection across web processes, without keeping raw tokens."""
        now = int(time.time())
        with self.connect() as connection:
            connection.execute('BEGIN IMMEDIATE')
            connection.execute('DELETE FROM turnstile_redemptions WHERE expires_at<=?', (now,))
            return connection.execute('INSERT OR IGNORE INTO turnstile_redemptions VALUES (?,?)',
                                      (token_digest(token), now + 600)).rowcount == 1

    def start_session(self, user_id):
        token = secrets.token_urlsafe(32)
        now = int(time.time())
        with self.connect() as connection:
            connection.execute("DELETE FROM sessions WHERE expires_at <= ?", (now,))
            connection.execute(
                "INSERT INTO sessions(token_digest,user_id,expires_at) VALUES (?, ?, ?)",
                (token_digest(token), user_id, now + SESSION_DURATION),
            )
        return token

    def grant_n8n_editor(self, token, user_id):
        now = int(time.time())
        with self.connect() as connection:
            return connection.execute(
                """UPDATE sessions SET n8n_editor_verified_until=?
                   WHERE token_digest=? AND user_id=? AND expires_at>?""",
                (now + 600, token_digest(token), user_id, now),
            ).rowcount == 1

    def n8n_editor_granted(self, token, user_id):
        if not token:
            return False
        with self.connect() as connection:
            return connection.execute(
                """SELECT 1 FROM sessions WHERE token_digest=? AND user_id=?
                   AND expires_at>? AND n8n_editor_verified_until>?""",
                (token_digest(token), user_id, int(time.time()), int(time.time())),
            ).fetchone() is not None

    def session_user(self, token):
        if not token:
            return None
        with self.connect() as connection:
            return connection.execute(
                """SELECT users.id, users.email, users.role FROM users
                   JOIN sessions ON sessions.user_id = users.id
                   WHERE token_digest = ? AND expires_at > ? AND users.is_active = 1""",
                (token_digest(token), int(time.time())),
            ).fetchone()

    def end_session(self, token):
        with self.connect() as connection:
            connection.execute(
                "DELETE FROM sessions WHERE token_digest = ?", (token_digest(token),)
            )
