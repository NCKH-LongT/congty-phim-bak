"""Catalog editing never copies credentials between companies."""
import math
from urllib.parse import urlsplit
from ai_neo.errors import NotFound
from uuid import uuid4
from .schema import catalog_id


def valid_key(key):
    key=key.strip()
    if len(key)>512 or any(ord(ch)<33 or ord(ch)==127 for ch in key):
        raise ValueError('API key không được có khoảng trắng hoặc ký tự điều khiển.')
    return key


class ModelRegistryMixin:
    def model_catalog(self, admin_id=None):
        with self.connect() as c:
            if admin_id:
                self._require_admin(c,admin_id)
            return [dict(r) for r in c.execute('SELECT * FROM model_catalog WHERE available=1 OR ? ORDER BY provider,name',(bool(admin_id),))]

    def save_catalog_model(self, admin_id, data, item_id=None):
        with self.connect() as c:
            self._require_admin(c,admin_id)
        endpoint=str(data.get('base_url','')).strip().rstrip('/')
        parsed=urlsplit(endpoint)
        if parsed.scheme not in ('http','https') or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment or len(endpoint)>300:
            raise ValueError('URL API chưa hợp lệ.')
        values={k:str(data.get(k,'')).strip() for k in ('provider','name','model_name','modality','note')}
        if not values['provider'] or not values['name'] or not values['model_name'] or len(values['name'])>80 or len(values['model_name'])>100 or len(values['provider'])>60 or len(values['note'])>1500 or values['modality'] not in ('text','image'):
            raise ValueError('Điền nhà cung cấp, tên, model ID và loại model hợp lệ.')
        key_url=str(data.get('key_url','')).strip()
        guide=urlsplit(key_url)
        requires_key=data.get('requires_key')=='1'
        if requires_key and (guide.scheme!='https' or not guide.hostname or guide.username or guide.password or guide.query or guide.fragment or len(key_url)>500):
            raise ValueError('Model cần API key phải có link HTTPS hướng dẫn đăng ký hợp lệ.')
        if key_url and (guide.scheme!='https' or not guide.hostname or guide.username or guide.password or guide.fragment or len(key_url)>500):
            raise ValueError('Link hướng dẫn API key chưa hợp lệ.')
        prices=[float(data.get(k,0) or 0) for k in ('input_cost','output_cost')]
        image=float(data['image_unit_cost']) if str(data.get('image_unit_cost','')).strip() else None
        if any(not math.isfinite(p) or not 0<=p<=1000000 for p in prices) or image is not None and (not math.isfinite(image) or not 0<=image<=10000):
            raise ValueError('Đơn giá phải là số hữu hạn không âm.')
        with self.connect() as c:
            c.execute('BEGIN IMMEDIATE');self._require_admin(c,admin_id)
            old=c.execute('SELECT * FROM model_catalog WHERE id=?',(item_id,)).fetchone() if item_id else None
            if item_id and (not old or old['version']!=int(data.get('version',0))):
                raise ValueError('Catalog đã đổi; tải lại trước khi lưu.')
            if old and (old['base_url'],old['model_name'],old['modality'])!=(endpoint,values['model_name'],values['modality']) and c.execute('SELECT 1 FROM model_connections WHERE catalog_id=?',(item_id,)).fetchone():
                raise ValueError('Model đã được công ty sử dụng. Hãy thêm mục mới nếu muốn đổi endpoint/model ID/loại.')
            item_id=item_id or catalog_id(endpoint,values['model_name'],values['modality'])
            source=old['source'] if old and (old['base_url'],old['model_name'],old['input_cost'],old['output_cost'])==(endpoint,values['model_name'],*prices) else 'catalog_manual'
            args=(values['provider'],values['name'],endpoint,values['model_name'],values['modality'],values['note'],int(requires_key),key_url,*prices,
                  int(data.get('pricing_confirmed')=='1'),image,source,old['checked_at'] if old else '',int(data.get('available')=='1'))
            if old:
                c.execute('''UPDATE model_catalog SET provider=?,name=?,base_url=?,model_name=?,modality=?,note=?,requires_key=?,key_url=?,
                    input_cost=?,output_cost=?,pricing_confirmed=?,image_unit_cost=?,source=?,checked_at=?,available=?,version=version+1 WHERE id=?''',(*args,item_id))
            else:
                if c.execute('SELECT 1 FROM model_catalog WHERE id=?',(item_id,)).fetchone():
                    raise ValueError('Model đã có trong catalog; hãy chỉnh dòng hiện có.')
                c.execute('''INSERT INTO model_catalog(provider,name,base_url,model_name,modality,note,requires_key,key_url,input_cost,output_cost,
                    pricing_confirmed,image_unit_cost,source,checked_at,available,id) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',(*args,item_id))
        return item_id

    def _install_catalog_model(self,c,company_id,item,api_key='',enabled=False):
        row=c.execute('''SELECT * FROM model_connections WHERE company_id=? AND rtrim(base_url,'/')=?
            AND model_name=? AND modality=? ORDER BY rowid LIMIT 1''',
            (company_id,item['base_url'],item['model_name'],item['modality'])).fetchone()
        key=api_key or (row['api_key'] if row else '')
        if enabled and item['modality']=='image':
            from ai_neo.workers.images import validate_image_model
            validate_image_model(dict(item))
        if enabled and item['requires_key'] and not key:
            raise ValueError('Dán API key riêng của công ty trước khi kích hoạt model này.')
        if row:
            c.execute("UPDATE model_connections SET catalog_id=?,enabled=?,api_key=?,secret_env=CASE WHEN ?<>'' THEN '' ELSE secret_env END WHERE id=?",
                      (item['id'],bool(enabled),key,key,row['id']))
            return row['id']
        mid=str(uuid4())
        c.execute('''INSERT INTO model_connections(id,company_id,name,base_url,model_name,modality,api_key,secret_env,enabled,catalog_id,
            input_cost_per_million,output_cost_per_million,pricing_confirmed,pricing_source,pricing_checked_at,image_unit_cost)
            VALUES (?,?,?,?,?,?,?,'',?,?,?,?,?,?,?,?)''',
            (mid,company_id,item['name'],item['base_url'],item['model_name'],item['modality'],key,bool(enabled),item['id'],
             item['input_cost'],item['output_cost'],item['pricing_confirmed'],item['source'],item['checked_at'],item['image_unit_cost']))
        return mid

    def install_catalog_model(self,owner_id,company_id,item_id,api_key='',enabled=False):
        key=valid_key(api_key)
        with self.connect() as c:
            c.execute('BEGIN IMMEDIATE');self._owned(c,owner_id,company_id)
            item=c.execute('SELECT * FROM model_catalog WHERE id=? AND available=1',(item_id,)).fetchone()
            if not item: raise NotFound
            return self._install_catalog_model(c,company_id,item,key,enabled)

    def set_model_enabled(self,owner_id,company_id,model_id,enabled):
        with self.connect() as c:
            c.execute('BEGIN IMMEDIATE');self._owned(c,owner_id,company_id)
            row=c.execute('SELECT * FROM model_connections WHERE id=? AND company_id=?',(model_id,company_id)).fetchone()
            if not row: raise NotFound
            if enabled:
                item=c.execute('SELECT * FROM model_catalog WHERE id=?',(row['catalog_id'],)).fetchone()
                admin_env=row['secret_env'] and c.execute("SELECT 1 FROM users WHERE id=? AND role='admin'",(owner_id,)).fetchone()
                from ai_neo.model_connection import connection_info
                required = dict(row) | {'catalog_requires_key': item['requires_key'] if item else False}
                if connection_info(required)['credential'] == 'missing' or item and item['requires_key'] and not row['api_key'] and not admin_env:
                    raise ValueError('Dán API key của công ty trước khi bật model.')
            c.execute('UPDATE model_connections SET enabled=? WHERE id=?',(bool(enabled),model_id))
            if enabled:
                for d in c.execute('SELECT id FROM departments WHERE company_id=? AND model_id=?',(company_id,model_id)).fetchall():
                    self._set_department_model(c,company_id,d['id'],model_id)
