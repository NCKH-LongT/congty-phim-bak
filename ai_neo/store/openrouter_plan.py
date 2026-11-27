"""Company-scoped model recommendations and explicit activation, with no API calls."""
from ai_neo.model_pricing import ROUTER_ENDPOINT
from ai_neo.store.common import new_id
from ai_neo.model_registry.store import valid_key

DAILY_MODEL='qwen/qwen3.7-flash'
DIRECTOR_MODEL='google/gemini-3.8-flash'
DIRECTOR_CHOICES=(DIRECTOR_MODEL,'anthropic/claude-haiku-5.5','keep')
DEPARTMENT_MODELS={
    'Sản xuất và Trao đổi':'anthropic/claude-haiku-5.5',
    'Kịch bản':'qwen/qwen3-30b-a3b-instruct-2507',
    'Kỹ thuật và Tích hợp':'deepseek/deepseek-v3.2',
    'Quay và Dựng shot':DAILY_MODEL,
    'Hậu kỳ':DAILY_MODEL,
}
TEXT_DEPARTMENTS=tuple(DEPARTMENT_MODELS)
PLAN_MODELS=(*dict.fromkeys(DEPARTMENT_MODELS.values()),DIRECTOR_MODEL,
             'qwen/qwen3-235b-a22b-2507','qwen/qwen3-coder','openrouter/free')


class OpenRouterPlanMixin:
    def apply_openrouter_plan(self,owner_id,company_id,api_key='',director=DIRECTOR_MODEL):
        key=valid_key(api_key)
        if director not in DIRECTOR_CHOICES: raise ValueError('Chọn model phó giám đốc trong danh sách.')
        with self.connect() as c:
            c.execute('BEGIN IMMEDIATE');self._owned(c,owner_id,company_id)
            return self._apply_openrouter_plan(c,company_id,key,director)

    def _apply_openrouter_plan(self,c,company_id,key='',director=DIRECTOR_MODEL):
        self._require_workflow(c,company_id,'film')
        depts=c.execute('SELECT * FROM departments WHERE company_id=? ORDER BY position',(company_id,)).fetchall()
        if not set(TEXT_DEPARTMENTS).issubset(d['name'] for d in depts):
            raise ValueError('Gói này cần các phòng Liêm Movie; công ty tùy biến hãy gán từng phòng.')
        if not key:
            keys={r[0] for r in c.execute("SELECT api_key FROM model_connections WHERE company_id=? AND rtrim(base_url,'/')=? AND api_key<>'' AND enabled=1",(company_id,ROUTER_ENDPOINT))}
            if len(keys)==1: key=keys.pop()
            elif len(keys)>1: raise ValueError('Công ty có nhiều key OpenRouter; dán key muốn dùng cho gói phân bổ này.')
        ids={};changes=[]
        active=set(DEPARTMENT_MODELS.values()) | ({director} if director!='keep' else set())
        for model in PLAN_MODELS:
            item=c.execute("SELECT * FROM model_catalog WHERE base_url=? AND model_name=? AND modality='text' AND available=1",(ROUTER_ENDPOINT,model)).fetchone()
            if not item: raise ValueError('Admin cần bật model trong catalog: '+model)
            old=c.execute("SELECT enabled,api_key FROM model_connections WHERE company_id=? AND rtrim(base_url,'/')=? AND model_name=? AND modality='text' ORDER BY rowid LIMIT 1",(company_id,ROUTER_ENDPOINT,model)).fetchone()
            enabled=bool(key) and (model in active or bool(old and old['enabled']))
            ids[model]=self._install_catalog_model(c,company_id,item,key,enabled)
        for d in depts:
            if d['name'] in DEPARTMENT_MODELS:
                model=DEPARTMENT_MODELS[d['name']]
                if key: self._set_department_model(c,company_id,d['id'],ids[model])
                changes.append(f"- {d['name']}: {model}"+('' if key else ' · chờ dán API key rồi áp dụng'))
            elif d['name']=='Mỹ thuật':
                # Preserve a valid image model. Never assign a text-only router to Sơn.
                from ai_neo.workers.images import validate_image_model
                candidates=c.execute("SELECT * FROM model_connections WHERE company_id=? AND modality='image' AND enabled=1 ORDER BY (id=?) DESC,rowid DESC",(company_id,d['model_id'])).fetchall()
                image=None
                for candidate in candidates:
                    try: validate_image_model(dict(candidate))
                    except ValueError: continue
                    image=candidate;break
                if image:
                    self._set_department_model(c,company_id,d['id'],image['id'])
                    changes.append('- Mỹ thuật: '+image['model_name']+' cho Sơn; Vy dùng Film Studio.')
                else:
                    changes.append('- Mỹ thuật: cần kích hoạt model tạo ảnh; Vy dùng Film Studio.')
        self._ensure_department_skills(c,company_id)
        if key and director!='keep':
            c.execute('UPDATE skill_director_settings SET model_id=?,agent_id=COALESCE(agent_id,?) WHERE company_id=?',
                      (ids[director],self._studio_manager(c,company_id),company_id))
        c.execute("INSERT INTO office_mail(id,company_id,kind,subject,body) VALUES (?,?,'report',?,?)",
            (new_id(),company_id,'Phân bổ model theo 6 phòng ban', '\n'.join(changes)+
             '\nPhó giám đốc: '+director+'\nKey chỉ lấy từ công ty này; không kiểm tra/gọi provider khi cấu hình.'+
             '\nModel dự phòng mới được để tắt. Lượt đang chạy giữ snapshot; lượt mới dùng phân bổ mới.'))
        return ids
