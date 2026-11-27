"""Conversation candidates and visible dialogue history."""

import time
from uuid import uuid4
from ai_neo.office_economy.common import VENDOR_NAMES


class DialoguesMixin:
    def conversation_candidate(self, now=None):
        """Reserve a short local-model conversation for one company."""
        from ai_neo.resource_limits import resource_gate
        now = int(time.time()) if now is None else now
        with self.connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            company = connection.execute(
                f"""SELECT c.id,COALESCE(s.turn_count,0) AS turn_count FROM companies c
                   LEFT JOIN office_dialogue_state s ON s.company_id=c.id
                   WHERE COALESCE(s.next_at,0)<=? AND {resource_gate('c.id', job=False)} AND EXISTS
                     (SELECT 1 FROM agents a WHERE a.company_id=c.id AND a.status='active')
                   ORDER BY COALESCE(s.next_at,0),c.rowid LIMIT 1""", (now,),
            ).fetchone()
            if not company:
                return None
            connection.execute(
                """INSERT INTO office_dialogue_state(company_id,next_at,turn_count) VALUES (?,?,?)
                   ON CONFLICT(company_id) DO UPDATE SET next_at=excluded.next_at,
                   turn_count=excluded.turn_count""",
                (company["id"], now + 75, company["turn_count"] + 1),
            )
            agents = [dict(row) for row in connection.execute(
                """SELECT a.id,a.name,a.npc_personality,a.npc_activity,a.npc_plan,a.npc_place,
                          r.title AS role_title,d.id AS department_id,d.name AS department_name,
                          COALESCE(f.balance,0) AS balance,COALESCE(f.debt,0) AS debt,
                          COALESCE(f.hunger,35) AS hunger,COALESCE(f.mood,'bình thường') AS mood,
                          (EXISTS(SELECT 1 FROM tasks t WHERE t.agent_id=a.id AND t.status='doing')
                           OR EXISTS(SELECT 1 FROM workflow_jobs j WHERE j.agent_id=a.id
                                     AND j.status IN ('queued','running'))) AS busy
                   FROM agents a JOIN roles r ON r.id=a.role_id
                   JOIN departments d ON d.id=r.department_id
                   LEFT JOIN agent_finances f ON f.agent_id=a.id
                   WHERE a.company_id=? AND a.status='active'
                   AND NOT EXISTS(SELECT 1 FROM office_visits v WHERE v.agent_id=a.id AND v.status='traveling')
                   ORDER BY a.rowid""",
                (company["id"],),
            )]
            for agent in agents:
                agent['busy'] = self._presence_busy(connection, agent['id'])
        if not agents:
            return None
        from ai_neo.social_world import RNG
        turn = company["turn_count"]
        idle = [agent for agent in agents if not agent["busy"]]
        at_shops = [agent for agent in idle if agent["npc_place"] in range(5)]
        def choose_speaker(people):
            with self.connect() as connection:
                weights=[]
                for person in people:
                    self._profile(connection,person['id'])
                    weights.append(20+self._traits(connection,person['id'])['sociability'])
            return RNG.choices(people,weights=weights,k=1)[0]
        if turn % 2 == 0 and at_shops or len(idle) == 1 and at_shops:
            agent = choose_speaker(at_shops)
            vendor_index = agent["npc_place"] if agent["npc_place"] in range(5) else 0
            return {"company_id": company["id"], "agent": agent, "partner": None,
                    "vendor_index": vendor_index, "vendor_name": VENDOR_NAMES[vendor_index],
                    "turn": turn}
        if len(idle) < 2:
            return None
        agent = choose_speaker(idle)
        peers = [peer for peer in idle if peer["id"] != agent["id"]
                 and peer["npc_place"] is not None and peer["npc_place"] == agent["npc_place"]]
        if not peers:
            peers = [peer for peer in idle if peer["id"] != agent["id"]
                     and peer["department_id"] == agent["department_id"]]
        if not peers:
            peers = [peer for peer in idle if peer["id"] != agent["id"]]
        partner = RNG.choice(peers)
        return {"company_id": company["id"], "agent": agent, "partner": partner,
                "vendor_index": None, "vendor_name": None, "turn": turn}

    def save_office_dialogue(self, candidate, first, reply, now=None):
        from ai_neo.social_world import repeats
        if not first.strip() or not reply.strip(): return False
        now = int(time.time()) if now is None else now
        company_id = candidate["company_id"]
        agent = candidate["agent"]
        partner = candidate["partner"]
        vendor_index = candidate["vendor_index"]
        turn_id = str(uuid4())
        target = partner["name"] if partner else candidate["vendor_name"]
        with self.connect() as connection:
            connection.execute('BEGIN IMMEDIATE')
            recent=self._recent_speech(connection,company_id)
            if repeats(first,recent) or repeats(reply,recent): return False
            ids = [agent["id"]] + ([partner["id"]] if partner else [])
            count = connection.execute(
                f"SELECT COUNT(*) FROM agents WHERE company_id=? AND status='active' AND id IN ({','.join('?' for _ in ids)})",
                (company_id, *ids),
            ).fetchone()[0]
            if count != len(ids):
                return False
            if any(self._presence_busy(connection, agent_id) for agent_id in ids):
                return False
            for kind, speaker_id, name, target_name, line in (
                ("agent", agent["id"], agent["name"], target, first),
                ("agent" if partner else "vendor", partner["id"] if partner else str(vendor_index),
                 target, agent["name"], reply),
            ):
                connection.execute(
                    """INSERT INTO office_dialogues(id,company_id,turn_id,speaker_kind,speaker_id,
                       speaker_name,target_name,text,created_at) VALUES (?,?,?,?,?,?,?,?,?)""",
                    (str(uuid4()), company_id, turn_id, kind, speaker_id, name, target_name,
                     line[:180], now),
                )
            connection.execute("DELETE FROM office_dialogues WHERE created_at<?", (now - 86400,))
        return True

    def recent_office_dialogues(self, owner_id, company_id, now=None):
        now = int(time.time()) if now is None else now
        with self.connect() as connection:
            self._owned(connection, owner_id, company_id)
            return [dict(row) for row in connection.execute(
                """SELECT turn_id,speaker_kind,speaker_id,speaker_name,target_name,text,created_at
                   FROM office_dialogues WHERE company_id=? AND created_at>=?
                   ORDER BY created_at DESC,rowid DESC LIMIT 8""",
                (company_id, now - 70),
            ).fetchall()][::-1]
