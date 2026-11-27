"""Idempotent one coin per elapsed minute for the three system employees."""

import time


SYSTEM_AGENTS = ('liem_iso', 'liem_it', 'liem_deputy')


def ensure_system_wage_clocks(db, company_id, now=None):
    minute = (int(time.time()) if now is None else int(now)) // 60
    db.execute('''INSERT OR IGNORE INTO system_wage_clocks(agent_id,company_id,paid_through_minute)
        SELECT id,company_id,? FROM agents WHERE company_id=? AND status='active'
        AND system_key IN ('liem_iso','liem_it','liem_deputy')''', (minute,company_id))


class SystemWagesMixin:
    def system_wages_once(self, now=None):
        """Pay one due agent; a transaction and minute cursor prevent double pay."""
        minute = (int(time.time()) if now is None else int(now)) // 60
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('''SELECT c.agent_id,c.company_id,c.paid_through_minute
                FROM system_wage_clocks c JOIN agents a ON a.id=c.agent_id
                WHERE a.status='active' AND a.system_key IN ('liem_iso','liem_it','liem_deputy')
                AND c.paid_through_minute<? ORDER BY c.paid_through_minute,c.agent_id LIMIT 1''',
                (minute,)).fetchone()
            if not row:
                return False
            elapsed = minute - row['paid_through_minute']
            self._wallet(db,row['agent_id'],row['company_id'])
            self._coin(db,row['company_id'],row['agent_id'],'system_salary',elapsed,
                       f'Lương phòng hệ thống: {elapsed} phút × 1 xu')
            db.execute('UPDATE system_wage_clocks SET paid_through_minute=? WHERE agent_id=?',
                       (minute,row['agent_id']))
            self._refresh_mood(db,row['agent_id'])
            return True
