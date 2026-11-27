"""Cross-process OAuth refresh ownership; never hold SQLite during HTTP."""

import time
from uuid import uuid4


class FilmRefreshMixin:
    @staticmethod
    def init_film_refresh(add_column):
        add_column('film_connections', 'refresh_lease', "TEXT NOT NULL DEFAULT ''")
        add_column('film_connections', 'refresh_until', 'INTEGER NOT NULL DEFAULT 0')
        add_column('film_connections', 'auth_error', "TEXT NOT NULL DEFAULT ''")

    def claim_film_refresh(self, owner, company):
        now = int(time.time())
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            self._owned(db, owner, company)
            row = db.execute('SELECT * FROM film_connections WHERE company_id=?', (company,)).fetchone()
            if not row:
                return 'disconnected', None
            if row['auth_error']:
                return 'reconnect', dict(row)
            if row['expires_at'] > now + 60:
                return 'ready', dict(row)
            if row['refresh_lease']:
                if row['refresh_until'] > now:
                    return 'wait', None
                # The provider might have rotated the token before a worker died.
                db.execute("UPDATE film_connections SET auth_error='refresh_interrupted',refresh_lease='',refresh_until=0 WHERE company_id=?", (company,))
                return 'reconnect', None
            if not row['refresh_token']:
                db.execute("UPDATE film_connections SET auth_error='missing_refresh' WHERE company_id=?", (company,))
                return 'reconnect', None
            lease = str(uuid4())
            db.execute('UPDATE film_connections SET refresh_lease=?,refresh_until=? WHERE company_id=?', (lease, now + 90, company))
            return 'claimed', dict(row) | {'refresh_lease': lease}

    def finish_film_refresh(self, owner, company, claim, tokens=None, *, error=''):
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            self._owned(db, owner, company)
            key = (company, claim['refresh_lease'], claim['client_id'], claim['refresh_token'])
            guard = 'company_id=? AND refresh_lease=? AND client_id=? AND refresh_token=?'
            if tokens:
                return db.execute(f'''UPDATE film_connections SET access_token=?,refresh_token=?,expires_at=?,
                    refresh_lease='',refresh_until=0,auth_error='' WHERE {guard}''',
                    (tokens['access_token'], tokens.get('refresh_token') or claim['refresh_token'],
                     int(time.time()) + int(tokens.get('expires_in', 3600)), *key)).rowcount == 1
            return db.execute(f"UPDATE film_connections SET refresh_lease='',refresh_until=0,auth_error=? WHERE {guard}",
                              (error, *key)).rowcount == 1
