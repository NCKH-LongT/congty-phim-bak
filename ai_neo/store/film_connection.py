"""Film Studio OAuth state and project connections."""

import time
from ai_neo.store.common import NotFound
from .film_refresh import FilmRefreshMixin


class FilmConnectionMixin(FilmRefreshMixin):
    def film_connection(self, owner_id, company_id):
        with self.connect() as connection:
            self._owned(connection, owner_id, company_id)
            return connection.execute(
                "SELECT * FROM film_connections WHERE company_id = ?", (company_id,)
            ).fetchone()

    def save_film_oauth_pending(self, owner_id, company_id, state, verifier, client_id, redirect_uri):
        with self.connect() as connection:
            self._owned(connection, owner_id, company_id)
            connection.execute("DELETE FROM film_oauth_pending WHERE expires_at < ?", (int(time.time()),))
            connection.execute(
                """INSERT INTO film_oauth_pending
                   (state, company_id, owner_id, verifier, client_id, redirect_uri, expires_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (state, company_id, owner_id, verifier, client_id, redirect_uri, int(time.time()) + 600),
            )

    def consume_film_oauth_pending(self, owner_id, state):
        with self.connect() as connection:
            connection.execute('BEGIN IMMEDIATE')
            pending = connection.execute(
                """SELECT * FROM film_oauth_pending WHERE state = ? AND owner_id = ?
                   AND expires_at >= ?""",
                (state, owner_id, int(time.time())),
            ).fetchone()
            if pending is None:
                raise NotFound
            connection.execute("DELETE FROM film_oauth_pending WHERE state = ?", (state,))
            return dict(pending)

    def save_film_tokens(self, owner_id, company_id, client_id, tokens):
        with self.connect() as connection:
            connection.execute('BEGIN IMMEDIATE')
            self._owned(connection, owner_id, company_id)
            previous = connection.execute(
                "SELECT project_id, refresh_token, client_id FROM film_connections WHERE company_id = ?",
                (company_id,),
            ).fetchone()
            refresh = tokens.get("refresh_token") or (
                previous["refresh_token"] if previous and previous["client_id"] == client_id else "")
            project_id = previous["project_id"] if previous else ""
            connection.execute(
                """INSERT INTO film_connections
                   (company_id, client_id, access_token, refresh_token, expires_at, project_id)
                   VALUES (?, ?, ?, ?, ?, ?)
                   ON CONFLICT(company_id) DO UPDATE SET client_id = excluded.client_id,
                   access_token = excluded.access_token, refresh_token = excluded.refresh_token,
                   expires_at = excluded.expires_at, auth_error='', refresh_lease='', refresh_until=0""",
                (company_id, client_id, tokens["access_token"], refresh,
                 int(time.time()) + int(tokens.get("expires_in", 3600)), project_id),
            )
            # New consent clears an old account's health; refresh retains the
            # observation until the ensuing MCP call verifies the new token.
            if not previous or previous['client_id'] != client_id:
                connection.execute('DELETE FROM film_connection_health WHERE company_id=?', (company_id,))
            # Only operations known to be waiting for consent resume. Unknown
            # writes/receipts keep their reconciliation guard.
            # Older releases stored preflight OAuth rejection as a plain error.
            connection.execute("""UPDATE studio_film_operations SET status='waiting_connection'
                WHERE company_id=? AND status='error' AND error_text LIKE '%invalid_grant%'
                AND request_sent=0 AND remote_job_id='' AND reserved_usd IS NULL AND progress_json='{}'""", (company_id,))
            connection.execute("""UPDATE workflow_jobs SET error_text='Đã kết nối lại Film Studio. Đang chờ tiếp tục công việc.'
                WHERE company_id=? AND status='waiting_tool' AND EXISTS (
                    SELECT 1 FROM studio_film_operations o WHERE o.job_id=workflow_jobs.id
                    AND o.revision=workflow_jobs.input_revision AND o.status='waiting_connection')""", (company_id,))
            connection.execute("UPDATE studio_film_operations SET next_at=0 WHERE company_id=? AND status='waiting_connection'", (company_id,))

    def set_film_project(self, owner_id, company_id, project_id):
        with self.connect() as connection:
            self._owned(connection, owner_id, company_id)
            cursor = connection.execute(
                "UPDATE film_connections SET project_id = ? WHERE company_id = ?",
                (project_id, company_id),
            )
            if cursor.rowcount != 1:
                raise NotFound

    def save_film_srt(self, owner_id, company_id, project_id, take_id, job_id, srt):
        if not isinstance(srt, str) or len(srt) > 500000:
            raise ValueError('SRT không hợp lệ hoặc quá lớn.')
        with self.connect() as connection:
            self._owned(connection, owner_id, company_id)
            current = connection.execute('SELECT project_id FROM film_connections WHERE company_id=?', (company_id,)).fetchone()
            if not current or current['project_id'] != project_id:
                raise NotFound
            connection.execute('''INSERT INTO film_srt_exports(company_id,project_id,take_id,job_id,srt)
                VALUES (?,?,?,?,?) ON CONFLICT(company_id,job_id) DO UPDATE SET srt=excluded.srt''',
                (company_id, project_id, take_id, job_id, srt))

    def film_srt_exports(self, owner_id, company_id, project_id):
        with self.connect() as connection:
            self._owned(connection, owner_id, company_id)
            return connection.execute('''SELECT company_id,project_id,take_id,job_id,created_at
                FROM film_srt_exports WHERE company_id=? AND project_id=? ORDER BY created_at DESC LIMIT 100''',
                (company_id, project_id)).fetchall()

    def film_srt_export(self, owner_id, company_id, job_id):
        with self.connect() as connection:
            self._owned(connection, owner_id, company_id)
            row = connection.execute('SELECT * FROM film_srt_exports WHERE company_id=? AND job_id=?',
                                     (company_id, job_id)).fetchone()
            if row is None:
                raise NotFound
            return row

    def film_local_shots(self, owner_id, company_id):
        with self.connect() as connection:
            self._owned(connection, owner_id, company_id)
            return connection.execute('''SELECT s.id,s.number,e.number AS episode_number,
                e.title AS episode_title,l.job_id AS srt_job_id FROM shots s
                JOIN episodes e ON e.id=s.episode_id
                LEFT JOIN film_srt_shot_links l ON l.shot_id=s.id
                WHERE s.company_id=? ORDER BY e.number,s.number''', (company_id,)).fetchall()

    def link_film_srt_to_shot(self, owner_id, company_id, shot_id, job_id):
        with self.connect() as connection:
            self._owned(connection, owner_id, company_id)
            if not connection.execute('SELECT 1 FROM shots WHERE id=? AND company_id=?', (shot_id, company_id)).fetchone():
                raise NotFound
            if not connection.execute('SELECT 1 FROM film_srt_exports WHERE company_id=? AND job_id=?', (company_id, job_id)).fetchone():
                raise NotFound
            connection.execute('''INSERT INTO film_srt_shot_links(shot_id,company_id,job_id)
                VALUES (?,?,?) ON CONFLICT(shot_id) DO UPDATE SET job_id=excluded.job_id''',
                (shot_id, company_id, job_id))
