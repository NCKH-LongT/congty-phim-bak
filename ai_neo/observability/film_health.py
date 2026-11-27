"""Saved MCP health observations; reading status never calls a provider."""

import time
from ai_neo.film_mcp.config import FilmMCPError, FilmAuthError, mcp_url


HEALTH_LABELS = {
    'disconnected': ('Chưa kết nối', 'Kết nối tài khoản Film Studio trong Cấu hình.'),
    'unverified': ('Đã cấp quyền · chưa kiểm tra', 'Bấm Kiểm tra để xác minh kết nối MCP.'),
    'healthy': ('Đã kết nối', 'Lần liên hệ MCP gần nhất thành công.'),
    'stale': ('Cần kiểm tra lại', 'Lần xác minh gần nhất đã quá 5 phút; trạng thái hiện tại chưa được xác minh.'),
    'auth_error': ('Cần cấp quyền lại', 'Phiên đăng nhập hết hạn hoặc bị từ chối. Hãy kết nối lại Film Studio.'),
    'permission_error': ('Không đủ quyền', 'Kiểm tra scope OAuth và quyền của tài khoản trong dự án Film Studio.'),
    'error': ('Kết nối có vấn đề', 'Không liên hệ được MCP. Kiểm tra mạng, gateway rồi thử Kiểm tra lại.'),
    'configuration_error': ('Cấu hình chưa hợp lệ', 'Kiểm tra FILM_MCP_URL trên máy chủ.'),
}
ISSUE_STATUSES = ('error', 'uncertain', 'waiting_connection', 'waiting_capability', 'waiting_project', 'waiting_review')


class FilmHealthMixin:
    def record_film_health(self, owner_id, company_id, error=None):
        """Store a safe classification, never a token or remote response body."""
        state = 'healthy'
        if error is not None:
            message = str(error).lower()
            state = 'auth_error' if isinstance(error, FilmAuthError) or any(word in message for word in (
                'http 401', 'invalid_grant', 'invalid_token', 'hết hạn')) else (
                'permission_error' if 'http 403' in message else 'error')
        try:
            endpoint = mcp_url()
        except FilmMCPError:
            state, endpoint = 'configuration_error', ''
        now = int(time.time())
        with self.connect() as db:
            self._owned(db, owner_id, company_id)
            db.execute('''INSERT INTO film_connection_health(company_id,endpoint,state,checked_at,verified_at)
                VALUES (?,?,?,?,?) ON CONFLICT(company_id) DO UPDATE SET endpoint=excluded.endpoint,
                state=excluded.state,checked_at=excluded.checked_at,
                verified_at=CASE WHEN excluded.state='healthy' THEN excluded.verified_at ELSE film_connection_health.verified_at END''',
                (company_id, endpoint, state, now, now if state == 'healthy' else 0))

    def claim_film_health_check(self, owner_id, company_id):
        """A company-wide cooldown also prevents parallel browser probes."""
        now = int(time.time())
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            self._owned(db, owner_id, company_id)
            if not db.execute('SELECT 1 FROM film_connections WHERE company_id=?', (company_id,)).fetchone():
                return False
            db.execute('''INSERT OR IGNORE INTO film_connection_health(company_id,endpoint,state,checked_at)
                VALUES (?,'','unverified',0)''', (company_id,))
            return db.execute('''UPDATE film_connection_health SET check_after=?
                WHERE company_id=? AND check_after<=?''', (now + 300, company_id, now)).rowcount == 1

    def finish_film_health_check(self, owner_id, company_id):
        with self.connect() as db:
            self._owned(db, owner_id, company_id)
            db.execute('UPDATE film_connection_health SET check_after=? WHERE company_id=?',
                       (int(time.time()) + 30, company_id))

    def film_health(self, owner_id, company_id):
        now = int(time.time())
        with self.connect() as db:
            self._owned(db, owner_id, company_id)
            account = db.execute('SELECT * FROM film_connections WHERE company_id=?', (company_id,)).fetchone()
            observation = db.execute('SELECT * FROM film_connection_health WHERE company_id=?', (company_id,)).fetchone()
            placeholders = ','.join('?' for _ in ISSUE_STATUSES)
            issues = dict(db.execute(f'''SELECT status,COUNT(*) FROM studio_film_operations
                WHERE company_id=? AND status IN ({placeholders}) GROUP BY status''', (company_id, *ISSUE_STATUSES)))
        state, checked = 'disconnected', 0
        try:
            endpoint = mcp_url()
        except FilmMCPError:
            endpoint = ''
        if account and account['access_token']:
            state = 'unverified'
            if observation and observation['endpoint'] == endpoint:
                state, checked = observation['state'], observation['checked_at']
                if state == 'healthy' and now - checked > 300:
                    state = 'stale'
            if account['auth_error'] or account['expires_at'] <= now and not account['refresh_token']:
                state = 'auth_error'
        elif observation and observation['endpoint'] == endpoint and observation['state'] in ('error', 'auth_error', 'permission_error'):
            state, checked = observation['state'], observation['checked_at']
        if not endpoint:
            state = 'configuration_error'
        label, message = HEALTH_LABELS[state]
        return dict(state=state, label=label, message=message, checked_at=checked,
                    issues=issues, issue_count=sum(issues.values()), configured=bool(account),
                    retry_after=max(0, observation['check_after'] - now) if observation else 0)
