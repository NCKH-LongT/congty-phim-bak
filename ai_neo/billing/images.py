"""One fixed selling price per successful image; atomic wallet and plan reservations."""

import hashlib
import json
import time
from uuid import uuid4
from .pricing import MODEL, micros, quote


def request_hash(args):
    return hashlib.sha256(json.dumps(args,sort_keys=True,ensure_ascii=False).encode()).hexdigest()


class ImageBillingMixin:
    def hold_image_credit(self,owner,company,args,op=None,expected_revision=None):
        if args.get('model')!=MODEL or args.get('provider')!='byteplus' or args.get('confirmPaid') is not True:
            raise ValueError('Cần chọn Seedream và xác nhận tạo ảnh có phí.')
        key,project=args.get('idempotencyKey'),args.get('projectId')
        if not isinstance(key,str) or not 1<=len(key)<=200 or not isinstance(project,str) or not project:
            raise ValueError('Thiếu mã lượt tạo ảnh hoặc dự án.')
        with self.connect() as c:
            c.execute('BEGIN IMMEDIATE')
            self._owned(c,owner,company)
            user=c.execute('SELECT * FROM users WHERE id=? AND is_active=1',(owner,)).fetchone()
            if not user:
                raise ValueError('Tài khoản đã ngừng hoạt động.')
            old=c.execute('SELECT * FROM billing_image_purchases WHERE company_id=? AND project_id=? AND request_key=?',
                          (company,project,key)).fetchone()
            if old:
                if old['request_hash']!=request_hash(args) or old['user_id']!=owner:
                    raise ValueError('Mã lượt tạo ảnh đã dùng cho nội dung khác.')
                if old['status']=='released':
                    raise ValueError('Lượt này đã hoàn giữ chỗ. Tạo lượt mới nếu cần ảnh khác.')
                return dict(old)
            price=quote(c.execute('SELECT * FROM billing_prices WHERE model=?',(MODEL,)).fetchone())
            if not price['enabled'] or not price['exchange_vnd']:
                raise ValueError('Admin cần công bố giá Seedream và tỷ giá USD/VND tại Bảng giá Film Studio.')
            if expected_revision is not None and price['revision']!=expected_revision:
                raise ValueError('Giá ảnh vừa thay đổi. Tải lại để xem giá trước khi xác nhận.')
            if op:
                current=c.execute("SELECT * FROM studio_film_operations WHERE id=? AND claim_token=? AND status='running'",
                                  (op['id'],op['claim_token'])).fetchone()
                if not current or current['company_id']!=company:
                    raise ValueError('Lượt xử lý đã thay đổi; không giữ thêm credit.')
                plan=c.execute('SELECT * FROM studio_plans WHERE id=?',(op['plan_id'],)).fetchone()
                if plan['company_id']!=company or plan['film_project_id']!=project:
                    raise ValueError('Dự án tạo ảnh không khớp kế hoạch.')
                # Fixed customer selling price is the image budget basis. Upstream
                # provider actuals are reported separately, never silently rebilled.
                used=c.execute('''SELECT COALESCE(SUM(b.sale_usd),0) FROM billing_image_purchases b
                    JOIN studio_film_operations o ON o.id=b.op_id JOIN studio_plans p ON p.id=o.plan_id
                    WHERE p.company_id=? AND p.project_id=? AND b.status<>'released' ''',
                    (company,plan['project_id'])).fetchone()[0]
                legacy=c.execute('''SELECT COALESCE(SUM(COALESCE(o.actual_usd,o.reserved_usd)),0)
                    FROM studio_film_operations o JOIN studio_plans p ON p.id=o.plan_id
                    WHERE p.company_id=? AND p.project_id=? AND o.cost_category='image' AND o.id<>?
                    AND NOT EXISTS(SELECT 1 FROM billing_image_purchases b WHERE b.op_id=o.id)''',
                    (company,plan['project_id'],op['id'])).fetchone()[0]
                limit=json.loads(plan['budgets'])['image']
                if limit is not None and used+micros(legacy)+price['unit_usd']>micros(limit):
                    raise ValueError('Ngân sách ảnh còn lại không đủ cho giá bán đã công bố. Điều chỉnh kế hoạch trước khi chạy lại.')
            exempt=user['role']=='admin'
            credits=0 if exempt else price['unit_credits']
            purchase_id=str(uuid4())
            self._credit_event(c,owner,'hold:'+purchase_id,0,credits,'Giữ credit tạo 1 ảnh Seedream')
            c.execute('''INSERT INTO billing_image_purchases(id,user_id,company_id,project_id,request_key,request_hash,
                op_id,model,sale_usd,provider_usd,exchange_vnd,credits,admin_exempt,price_revision)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)''', (purchase_id,owner,company,project,key,request_hash(args),
                op['id'] if op else None,MODEL,price['unit_usd'],price['provider_usd'],price['exchange_vnd'],credits,int(exempt),price['revision']))
            self._image_budget_totals(c,op['id'] if op else None)
            return dict(c.execute('SELECT * FROM billing_image_purchases WHERE id=?',(purchase_id,)).fetchone())

    @staticmethod
    def _image_budget_totals(c,op_id):
        if op_id:
            total=c.execute("SELECT COALESCE(SUM(sale_usd),0) FROM billing_image_purchases WHERE op_id=? AND status<>'released'",(op_id,)).fetchone()[0]
            c.execute("UPDATE studio_film_operations SET reserved_usd=?,actual_usd=NULL,cost_category='image' WHERE id=?",(total/1000000,op_id))

    def start_image_purchase(self,purchase_id):
        with self.connect() as c:
            c.execute('BEGIN IMMEDIATE')
            if c.execute("UPDATE billing_image_purchases SET status='sending',next_at=? WHERE id=? AND status='held'",
                         (int(time.time())+600,purchase_id)).rowcount!=1:
                raise ValueError('Lượt ảnh đã gửi hoặc đang đối soát; không gửi lại để tránh thu phí trùng.')

    def image_purchase_receipt(self,purchase_id,data,response=None):
        remote=data.get('id',data.get('jobId'))
        with self.connect() as c:
            c.execute('BEGIN IMMEDIATE')
            row=c.execute('SELECT * FROM billing_image_purchases WHERE id=?',(purchase_id,)).fetchone()
            if not row or not isinstance(remote,str) or not remote or data.get('projectId')!=row['project_id']:
                raise ValueError('Biên nhận ảnh chưa khớp dự án; cần đối soát.')
            if row['remote_job_id'] and row['remote_job_id']!=remote:
                raise ValueError('Biên nhận ảnh khác lượt đã lưu.')
            if row['status'] in ('charged','released'):
                return
            c.execute("""UPDATE billing_image_purchases SET status='submitted',remote_job_id=?,response_json=COALESCE(?,response_json),next_at=? WHERE id=?""",
                (remote,json.dumps(response) if response is not None else None,int(time.time())+15,purchase_id))

    def settle_image_credit(self,owner,company,project,data):
        remote=data.get('jobId')
        if data.get('projectId')!=project or not remote:
            raise ValueError('Biên nhận ảnh không khớp dự án.')
        with self.connect() as c:
            c.execute('BEGIN IMMEDIATE')
            self._owned(c,owner,company)
            row=c.execute('''SELECT * FROM billing_image_purchases WHERE user_id=? AND company_id=?
                AND project_id=? AND remote_job_id=?''',(owner,company,project,remote)).fetchone()
            if not row or row['status'] in ('charged','released'):
                return
            state=data.get('status')
            if state not in ('succeeded','failed'):
                return
            if state=='succeeded':
                files=data.get('files') or []
                if data.get('provider')!='seedream' or len(files)!=1 or files[0].get('kind')!='png' or not files[0].get('url'):
                    raise ValueError('Chưa xác nhận được đúng 1 ảnh PNG; giữ credit để đối soát.')
                status,delta='charged',-row['credits']
                description='Thanh toán 1 ảnh Seedream thành công'
            else:
                status,delta='released',0
                description='Hoàn giữ chỗ: Film Studio xác nhận tạo ảnh thất bại'
            self._credit_event(c,owner,'settle:'+row['id'],delta,-row['credits'],description)
            actual=data.get('actualCostUsd')
            actual=micros(actual) if type(actual) in (int,float) else None
            c.execute('''UPDATE billing_image_purchases SET status=?,actual_provider_usd=?,settled_at=CURRENT_TIMESTAMP
                WHERE id=?''',(status,actual,row['id']))
            self._image_budget_totals(c,row['op_id'])

    def resolve_image_credit(self,admin,purchase_id,note):
        """Explicit admin attestation after a lost response; never auto-refund uncertainty."""
        if not 20<=len(note.strip())<=1000:
            raise ValueError('Ghi căn cứ đối soát từ 20 đến 1.000 ký tự: đã xác nhận không có ảnh được tạo.')
        with self.connect() as c:
            c.execute('BEGIN IMMEDIATE')
            self._require_admin(c,admin)
            row=c.execute('SELECT * FROM billing_image_purchases WHERE id=?',(purchase_id,)).fetchone()
            if not row or row['status'] not in ('held','sending','uncertain') or row['next_at']>int(time.time()):
                raise ValueError('Chỉ đối soát lượt mất phản hồi đã hết thời gian xử lý.')
            if row['op_id'] and c.execute("SELECT 1 FROM studio_film_operations WHERE id=? AND status='running'",(row['op_id'],)).fetchone():
                raise ValueError('Worker còn xử lý lượt ảnh. Chờ kết thúc trước khi đối soát.')
            self._credit_event(c,row['user_id'],'settle:'+row['id'],0,-row['credits'],'Admin xác nhận chưa tạo ảnh: '+note.strip())
            c.execute("UPDATE billing_image_purchases SET status='released',note=?,settled_at=CURRENT_TIMESTAMP WHERE id=?",
                      ('admin:'+admin+' · '+note.strip(),purchase_id))
            self._image_budget_totals(c,row['op_id'])
            if row['op_id']:
                operation=c.execute('SELECT * FROM studio_film_operations WHERE id=?',(row['op_id'],)).fetchone()
                progress=json.loads(operation['progress_json'])
                changed=False
                for entry in progress.get('entries',[]):
                    if entry.get('purchase_id')==row['id'] and not entry.get('remote_job_id'):
                        entry.update(state='failed',error='Admin đã đối soát và hoàn giữ credit. Gửi góp ý để tạo lượt mới.')
                        changed=True
                if changed:
                    c.execute("UPDATE studio_film_operations SET progress_json=?,status='waiting_review',next_at=0 WHERE id=? AND status<>'running'",
                              (json.dumps(progress,ensure_ascii=False),row['op_id']))
