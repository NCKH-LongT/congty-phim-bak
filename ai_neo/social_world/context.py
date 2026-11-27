"""Social schema, traits and context for natural conversations."""

from datetime import datetime
import hashlib
import json
import secrets
import time
from ai_neo.social_world.common import VN
from ai_neo.social_world.common import RNG
from ai_neo.social_world.common import TRAITS
from ai_neo.social_world.common import SCHEMA


class SocialContextMixin:
    def init_social_world(self, connection, add_column):
        connection.executescript(SCHEMA)
        for table,name,definition in (
            ('agent_profiles','traits_json',"TEXT NOT NULL DEFAULT '{}'"),
            ('agent_finances','spirit','INTEGER NOT NULL DEFAULT 60'),
            ('agent_finances','next_social_at','INTEGER NOT NULL DEFAULT 0'),
            ('office_visits','item_snapshot',"TEXT NOT NULL DEFAULT '{}'"),
            ('office_visits','arrived_at','INTEGER NOT NULL DEFAULT 0'),
            ('office_visits','service_due_at','INTEGER NOT NULL DEFAULT 0'),
            ('office_receipts','review_text',"TEXT NOT NULL DEFAULT ''"),
            ('office_receipts','vendor_reply',"TEXT NOT NULL DEFAULT ''"),
            ('office_receipts','feedback_json',"TEXT NOT NULL DEFAULT '{}'"),
            ('office_receipts','reviewed_at','INTEGER NOT NULL DEFAULT 0'),
            ('office_receipts','business_response',"TEXT NOT NULL DEFAULT ''")):
            add_column(table,name,definition)
        connection.execute('''CREATE INDEX IF NOT EXISTS receipts_pending_review
            ON office_receipts(company_id,place,reviewed_at,created_at)''')

    @staticmethod
    def _traits(connection, agent_id):
        row=connection.execute('SELECT traits_json FROM agent_profiles WHERE agent_id=?',(agent_id,)).fetchone()
        traits=json.loads(row[0]) if row else {}
        if not traits:
            digest=hashlib.sha256(agent_id.encode()).digest()
            traits={key:20+digest[i]%71 for i,key in enumerate(TRAITS)} | {'favorite_place':digest[4]%4}
            if row: connection.execute('UPDATE agent_profiles SET traits_json=? WHERE agent_id=?',(json.dumps(traits),agent_id))
        return traits

    @staticmethod
    def _recent_speech(connection, company_id):
        return [r[0] for r in connection.execute("""SELECT text FROM (
            SELECT text,created_at AS moment FROM office_dialogues WHERE company_id=?
            UNION ALL SELECT detail,CAST(strftime('%s',created_at) AS INTEGER) FROM agent_journal
            WHERE company_id=? AND kind='thought') ORDER BY moment DESC LIMIT 100""",(company_id,company_id))]

    def social_context(self, agent_id, partner_id=None, vendor_index=None, now=None):
        now=int(time.time()) if now is None else now
        with self.connect() as connection:
            agent=connection.execute('SELECT company_id,npc_place,npc_activity FROM agents WHERE id=?',(agent_id,)).fetchone()
            profile=self._profile(connection,agent_id)
            traits=self._traits(connection,agent_id)
            wallet=dict(self._wallet(connection,agent_id,agent['company_id']))
            recent=self._recent_speech(connection,agent['company_id'])
            topic_pool=['sở thích đang muốn thử','một quan sát ngay lúc này','một dự định nhỏ','xin ý kiến về sở thích','nghỉ yên lặng']
            if wallet['hunger']>=55: topic_pool+=['chọn bữa ăn vừa túi tiền']*3
            if wallet['debt']>0: topic_pool+=['cân nhắc tiết kiệm và trả nợ']
            if wallet['spirit']<40: topic_pool+=['muốn được lắng nghe','tìm cách lấy lại tinh thần']
            result={'traits':traits,'profile':profile,'needs':{key:wallet[key] for key in ('balance','debt','hunger','spirit','mood')},
                    'time':datetime.fromtimestamp(now,VN).strftime('%H:%M'), 'activity':agent['npc_activity'],
                    'place':agent['npc_place'],'topic':RNG.choice(topic_pool),'recent_lines':recent[:30],
                    'seed':secrets.randbits(31)}
            if partner_id:
                result['partner_profile']=self._profile(connection,partner_id)
                result['partner_traits']=self._traits(connection,partner_id)
                result['shared_turns']=connection.execute('''SELECT COUNT(DISTINCT a.turn_id) FROM office_dialogues a
                    JOIN office_dialogues b ON b.turn_id=a.turn_id WHERE a.speaker_id=? AND b.speaker_id=?''',(agent_id,partner_id)).fetchone()[0]
            if vendor_index is not None:
                result['menu']=[m for m in self._menu(connection,agent['company_id'],now) if m['place']==vendor_index]
                business=connection.execute('SELECT decision,discount,promo_until,quality,service_seconds FROM office_businesses WHERE company_id=? AND place=?',(agent['company_id'],vendor_index)).fetchone()
                result['business']=dict(business) if business else {'decision':'Tư vấn hạn mức vay theo thâm niên và lương; không tự thay điều kiện.'}
                result['previous_visits']=[dict(r) for r in connection.execute('''SELECT item_name,rating,complaint,
                    review_text,vendor_reply,business_response FROM office_receipts
                    WHERE agent_id=? AND place=? ORDER BY created_at DESC,rowid DESC LIMIT 3''',(agent_id,vendor_index))]
            return result
