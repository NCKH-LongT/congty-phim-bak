"""Employee personalities and daily journal context."""

from datetime import datetime, timedelta, timezone
import json
import time
import unicodedata
from uuid import uuid4
from .common import INTERESTS, VN


class EmployeeProfilesMixin:
    @staticmethod
    def _profile(connection, agent_id):
        row = connection.execute('SELECT * FROM agent_profiles WHERE agent_id=?', (agent_id,)).fetchone()
        if not row:
            from ai_neo.office_economy import persona_hint
            agent = connection.execute('SELECT npc_personality,npc_wish FROM agents WHERE id=?', (agent_id,)).fetchone()
            interests, style = INTERESTS[sum(agent_id.encode()) % len(INTERESTS)]
            connection.execute('INSERT OR IGNORE INTO agent_profiles(agent_id,personality,interests,speaking_style,wish) VALUES (?,?,?,?,?)',
                               (agent_id, agent['npc_personality'] or persona_hint(agent_id), interests, style,
                                agent['npc_wish'] or 'Làm tốt nghề, có khoản tiết kiệm và thời gian cho sở thích'))
            row = connection.execute('SELECT * FROM agent_profiles WHERE agent_id=?', (agent_id,)).fetchone()
        return dict(row)

    def employee_memory(self, owner_id, company_id, agent_id, day=''):
        day = day or datetime.now(VN).date().isoformat()
        try:
            start = datetime.strptime(day, '%Y-%m-%d').replace(tzinfo=VN).astimezone(timezone.utc)
        except ValueError:
            raise ValueError('Ngày nhật ký không hợp lệ.')
        with self.connect() as connection:
            self._owned(connection, owner_id, company_id)
            self._chat_agent(connection, company_id, agent_id)
            profile = self._profile(connection, agent_id)
            profile['name'] = connection.execute('SELECT name FROM agents WHERE id=?', (agent_id,)).fetchone()[0]
            profile["traits"] = self._traits(connection, agent_id)
            events = [dict(r) for r in connection.execute('''SELECT * FROM agent_journal
                WHERE company_id=? AND agent_id=? AND created_at>=? AND created_at<? ORDER BY created_at,rowid''',
                (company_id, agent_id, start.strftime('%Y-%m-%d %H:%M:%S'),
                 (start + timedelta(days=1)).strftime('%Y-%m-%d %H:%M:%S')))]
            counts = {key: sum(e['kind'] == key for e in events) for key in ('assigned','approved','review','finance','chat')}
            return {'profile': profile, 'date': day, 'timezone': 'Asia/Ho_Chi_Minh', 'events': events, 'counts': counts}

    def update_employee_profile(self, owner_id, company_id, agent_id, values):
        keys = ('personality','interests','speaking_style','wish')
        with self.connect() as connection:
            connection.execute('BEGIN IMMEDIATE')
            self._owned(connection, owner_id, company_id)
            self._chat_agent(connection, company_id, agent_id)
            if any(not isinstance(values.get(k), str) or not values[k].strip() or len(values[k]) > 240 for k in keys):
                raise ValueError('Điền tính cách, sở thích, cách nói và mong ước (mỗi mục tối đa 240 ký tự).')
            self._profile(connection, agent_id)
            if 'name' in values:
                name = values['name'].strip() if isinstance(values['name'], str) else ''
                if not 1 <= len(name) <= 80 or any(unicodedata.category(char).startswith('C') for char in name):
                    raise ValueError('Tên nhân viên từ 1–80 ký tự, không chứa ký tự điều khiển.')
                old_name = connection.execute('SELECT name FROM agents WHERE id=?', (agent_id,)).fetchone()[0]
                connection.execute('UPDATE agents SET name=? WHERE id=?', (name, agent_id))
                if old_name != name:
                    connection.execute('INSERT INTO agent_journal(id,company_id,agent_id,kind,detail) VALUES (?,?,?,?,?)',
                                       (str(uuid4()), company_id, agent_id, 'profile', f'Đổi tên từ {old_name} thành {name}'))
            from ai_neo.social_world import TRAITS
            traits=self._traits(connection,agent_id)
            for key in (*TRAITS,'favorite_place'):
                if key in values:
                    value=int(values[key])
                    if not 0<=value<=(3 if key=='favorite_place' else 100): raise ValueError('Chỉ số tính cách không hợp lệ.')
                    traits[key]=value
            connection.execute('UPDATE agent_profiles SET traits_json=? WHERE agent_id=?',(json.dumps(traits),agent_id))
            connection.execute('''UPDATE agent_profiles SET personality=?,interests=?,speaking_style=?,wish=?,
                updated_at=CURRENT_TIMESTAMP WHERE agent_id=?''', (*[values[k].strip() for k in keys], agent_id))
            connection.execute('UPDATE agents SET npc_personality=?,npc_wish=? WHERE id=?',
                               (values['personality'].strip(),values['wish'].strip(),agent_id))

    def randomize_employee_profile(self, owner_id, company_id, agent_id):
        from .personas import random_profile
        self.update_employee_profile(owner_id, company_id, agent_id, random_profile())

    def daily_context(self, agent_id):
        with self.connect() as connection:
            profile = self._profile(connection, agent_id)
            profile["traits"] = self._traits(connection, agent_id)
            events = [dict(r) for r in connection.execute('''SELECT kind,detail,created_at FROM agent_journal
                WHERE agent_id=? AND date(created_at,'+7 hours')=date('now','+7 hours')
                AND kind NOT IN ('thought','conversation') ORDER BY created_at DESC,rowid DESC LIMIT 10''', (agent_id,))][::-1]
            for event in events:
                event['detail'] = event['detail'][:400]
            last = connection.execute("SELECT MAX(created_at) FROM agent_journal WHERE agent_id=? AND kind='thought'", (agent_id,)).fetchone()[0]
            recent = last and datetime.fromisoformat(last).replace(tzinfo=timezone.utc).timestamp() > time.time() - 1800
            return {'profile': profile, 'today': events, 'may_reflect': not recent}
