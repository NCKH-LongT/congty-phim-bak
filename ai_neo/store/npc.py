"""Persistent NPC activity and scheduling."""

import time
from ai_neo.social_world import repeats
from ai_neo.resource_limits import resource_gate
from ai_neo.store.common import new_id


class NPCStoreMixin:
    def npc_candidate(self):
        """Pick one due character across all companies without exposing credentials."""
        with self.connect() as connection:
            row = connection.execute(
                f"""SELECT a.id, a.company_id, a.name, a.npc_personality, a.npc_speech,
                          a.npc_plan,a.npc_wish,a.npc_place,a.npc_activity,
                          COALESCE(f.balance,0) AS balance,COALESCE(f.debt,0) AS debt,
                          COALESCE(f.hunger,35) AS hunger,COALESCE(f.mood,'bình thường') AS mood,
                          r.title AS role_title, d.id AS department_id, d.name AS department_name,
                          COALESCE(
                            (SELECT j.title FROM workflow_jobs j WHERE j.agent_id = a.id
                             AND j.status IN ('queued','running') ORDER BY j.rowid DESC LIMIT 1),
                            (SELECT t.title FROM tasks t WHERE t.agent_id = a.id
                             AND t.status = 'doing' ORDER BY t.rowid DESC LIMIT 1)) AS active_task
                   FROM agents a JOIN roles r ON r.id = a.role_id
                   JOIN departments d ON d.id = r.department_id
                   LEFT JOIN agent_finances f ON f.agent_id=a.id
                   WHERE a.status = 'active' AND a.npc_next_at <= ?
                   AND {resource_gate('a.company_id', job=False)}
                   AND NOT EXISTS(SELECT 1 FROM office_visits v WHERE v.agent_id=a.id AND v.status='traveling')
                   ORDER BY a.npc_next_at, a.rowid LIMIT 1""",
                (int(time.time()),),
            ).fetchone()
            if not row:
                return None
            candidate = dict(row)
            work = self._agent_work(connection, row['id'])
            busy = self._presence_busy(connection, row['id'])
            candidate['active_task'] = work['title'] if busy else None
            candidate['pending_work'] = work['activity'] if work else ''
            if busy:
                candidate['npc_activity'], candidate['npc_place'] = work['activity'], None
            return candidate

    def update_npc(self, agent_id, personality, activity, speech, place, plan="", wish="", idle=False):
        with self.connect() as connection:
            company=connection.execute('SELECT company_id FROM agents WHERE id=?',(agent_id,)).fetchone()
            if speech and company and repeats(speech,self._recent_speech(connection,company['company_id'])): speech=''
            protected = connection.execute("SELECT 1 FROM office_visits WHERE agent_id=? AND (status='traveling' OR status='completed' AND due_at>?) LIMIT 1",
                                           (agent_id, int(time.time()) - 45)).fetchone()
            work = self._agent_work(connection, agent_id)
            if self._presence_busy(connection, agent_id):
                activity, speech, place = work['activity'], '' if idle else speech, None
                idle = False
            elif protected:
                current = connection.execute('SELECT npc_activity,npc_speech,npc_place,npc_plan FROM agents WHERE id=?', (agent_id,)).fetchone()
                activity, speech, place, plan = current
            elif idle:
                current = connection.execute('SELECT npc_activity,npc_place FROM agents WHERE id=?', (agent_id,)).fetchone()
                activity, place = current  # A late model response cannot undo a simulation destination.
            profile = connection.execute('SELECT * FROM agent_profiles WHERE agent_id=?', (agent_id,)).fetchone()
            if profile:
                personality, wish = profile['personality'], profile['wish']
            if idle and speech and not self._presence_busy(connection, agent_id) and not protected:
                recent = connection.execute("SELECT 1 FROM agent_journal WHERE agent_id=? AND kind='thought' AND created_at>datetime('now','-30 minutes')", (agent_id,)).fetchone()
                if recent:
                    speech = ''
                else:
                    connection.execute('''INSERT INTO agent_journal(id,company_id,agent_id,kind,detail)
                        SELECT ?,company_id,id,'thought',? FROM agents WHERE id=?''', (new_id(),speech[:240],agent_id))
            connection.execute(
                """UPDATE agents SET npc_personality = CASE WHEN npc_personality = '' THEN ? ELSE npc_personality END,
                   npc_activity = ?, npc_speech = ?, npc_plan = ?,
                   npc_wish = CASE WHEN npc_wish = '' THEN ? ELSE npc_wish END,
                   npc_place = ?, npc_updated_at = ?, npc_next_at = ?
                   WHERE id = ? AND status = 'active'""",
                (personality[:180], activity[:180], speech[:240], plan[:240], wish[:240], place,
                 int(time.time()), int(time.time()) + (300 if idle else 900), agent_id),
            )

    def delay_npc(self, agent_id):
        with self.connect() as connection:
            connection.execute("UPDATE agents SET npc_next_at = ? WHERE id = ?",
                               (int(time.time()) + 300, agent_id))
