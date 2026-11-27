"""Durable top-up intents and an append-only, exactly-once credit ledger."""

import secrets
import json
import time
from uuid import uuid4
from urllib.parse import urlsplit, quote as urlquote
from ai_neo.errors import NotFound
from . import payos


class WalletMixin:
    @staticmethod
    def _credit_event(c,user,event,amount,held,description):
        if c.execute('SELECT 1 FROM credit_ledger WHERE event_key=?',(event,)).fetchone():
            return
        c.execute('INSERT OR IGNORE INTO credit_accounts(user_id) VALUES(?)',(user,))
        if c.execute('''UPDATE credit_accounts SET balance=balance+?,held=held+? WHERE user_id=?
            AND balance+?>=0 AND held+?>=0 AND balance+?>=held+?''',
            (amount,held,user,amount,held,amount,held)).rowcount != 1:
            raise ValueError('Credit khả dụng không đủ. Mở Ví credit để nạp thêm qua PayOS.')
        row=c.execute('SELECT * FROM credit_accounts WHERE user_id=?',(user,)).fetchone()
        c.execute('''INSERT INTO credit_ledger(user_id,event_key,amount,held_delta,balance_after,held_after,description)
            VALUES(?,?,?,?,?,?,?)''',(user,event,amount,held,row['balance'],row['held'],description))

    def credit_wallet(self,user):
        with self.connect() as c:
            if not c.execute('SELECT 1 FROM users WHERE id=? AND is_active=1',(user,)).fetchone():
                raise NotFound
            row=c.execute('SELECT * FROM credit_accounts WHERE user_id=?',(user,)).fetchone()
            balance,held=(row['balance'],row['held']) if row else (0,0)
            return dict(balance=balance,held=held,available=balance-held,
                ledger=[dict(r) for r in c.execute('SELECT * FROM credit_ledger WHERE user_id=? ORDER BY id DESC LIMIT 100',(user,))],
                topups=[dict(r) for r in c.execute('SELECT * FROM credit_topups WHERE user_id=? ORDER BY rowid DESC LIMIT 30',(user,))],
                purchases=[dict(r) for r in c.execute('SELECT * FROM billing_image_purchases WHERE user_id=? ORDER BY rowid DESC LIMIT 30',(user,))])

    def create_credit_topup(self,user,amount,intent):
        if not str(amount).isascii() or not str(amount).isdigit() or not 10000<=int(amount)<=5000000:
            raise ValueError('Số tiền nạp từ 10.000 đến 5.000.000 VND.')
        if not isinstance(intent,str) or not 20<=len(intent)<=80 or not all(ch.isalnum() or ch in '_-' for ch in intent):
            raise ValueError('Phiên nạp không hợp lệ. Tải lại trang ví.')
        if not payos.configured():
            raise ValueError('Chưa cấu hình PayOS. Liên hệ admin để bật nạp credit.')
        with self.connect() as c:
            c.execute('BEGIN IMMEDIATE')
            if not c.execute('SELECT 1 FROM users WHERE id=? AND is_active=1',(user,)).fetchone():
                raise NotFound
            old=c.execute('SELECT * FROM credit_topups WHERE user_id=? AND intent=?',(user,intent)).fetchone()
            if old:
                if old['amount']!=int(amount):
                    raise ValueError('Số tiền của phiên nạp đã thay đổi. Tải lại trang.')
                return dict(old)
            if c.execute("SELECT COUNT(*) FROM credit_topups WHERE user_id=? AND status IN ('creating','pending','uncertain')",(user,)).fetchone()[0]>=5:
                raise ValueError('Bạn có 5 đơn nạp chưa kết thúc. Kiểm tra các đơn hiện tại trước khi tạo thêm.')
            if c.execute("SELECT COUNT(*) FROM credit_topups WHERE user_id=? AND created_at>=datetime('now','-1 minute')",(user,)).fetchone()[0]>=5:
                raise ValueError('Tối đa 5 đơn nạp mỗi phút. Vui lòng chờ trước khi tạo thêm.')
            code=max(int(time.time()*1000)*1000+secrets.randbelow(1000),
                     c.execute('SELECT COALESCE(MAX(order_code),0)+1 FROM credit_topups').fetchone()[0])
            row=dict(id=str(uuid4()),user_id=user,intent=intent,order_code=code,amount=int(amount))
            c.execute('''INSERT INTO credit_topups(id,user_id,intent,order_code,amount,next_at) VALUES(?,?,?,?,?,?)''',
                (row['id'],user,intent,code,row['amount'],int(time.time())+60))
        try:
            data=payos.create_link(row)
            if data.get('orderCode')!=code or type(data.get('amount')) is not int or data['amount']!=row['amount'] or data.get('currency')!='VND':
                raise ValueError('Biên nhận tạo link không khớp đơn nạp.')
            url=data.get('checkoutUrl','')
            parsed=urlsplit(url)
            if parsed.scheme!='https' or not parsed.hostname or not (parsed.hostname=='payos.vn' or parsed.hostname.endswith('.payos.vn')) or parsed.username or parsed.password:
                raise ValueError('Link thanh toán PayOS chưa hợp lệ.')
            link=data.get('paymentLinkId')
            if not isinstance(link,str) or not 1<=len(link)<=100:
                raise ValueError('Thiếu mã link thanh toán.')
            with self.connect() as c:
                c.execute('''UPDATE credit_topups SET payment_link_id=?,checkout_url=?,
                    status=CASE WHEN status='paid' THEN 'paid' ELSE 'pending' END,error='' WHERE id=?
                    AND (payment_link_id IS NULL OR payment_link_id=?)''',(link,url,row['id'],link))
        except (ValueError,OSError):
            with self.connect() as c:
                c.execute("UPDATE credit_topups SET status='uncertain',error='Chưa nhận được link; kiểm tra đơn hiện tại, không tạo lại tự động.' WHERE id=? AND status<>'paid'",(row['id'],))
        with self.connect() as c:
            return dict(c.execute('SELECT * FROM credit_topups WHERE id=?',(row['id'],)).fetchone())

    def check_credit_topup(self,user,order_id):
        with self.connect() as c:
            row=c.execute('SELECT * FROM credit_topups WHERE id=? AND user_id=?',(order_id,user)).fetchone()
            if not row:
                raise NotFound
            row=dict(row)
        data=payos.payment_info(row['order_code'])
        self._settle_topup(row,data)

    def close_credit_topup(self,user,order_id):
        with self.connect() as c:
            c.execute('BEGIN IMMEDIATE')
            row=c.execute('SELECT * FROM credit_topups WHERE id=? AND user_id=?',(order_id,user)).fetchone()
            if not row:
                raise NotFound
            if row['status']=='paid':
                raise ValueError('Đơn đã nạp thành công.')
            c.execute("UPDATE credit_topups SET status='closed',error='Đã ngừng theo dõi tự động. Link PayOS có thể còn hiệu lực; tiền nhận hợp lệ vẫn được đối soát.' WHERE id=?",(order_id,))

    def _settle_topup(self,order,data):
        link=data.get('id',data.get('paymentLinkId'))
        if (type(data.get('orderCode')) is not int or data['orderCode']!=order['order_code'] or
            type(data.get('amount')) is not int or data['amount']!=order['amount'] or
            data.get('currency','VND')!='VND' or not isinstance(link,str) or not 1<=len(link)<=100):
            raise ValueError('Thông tin thanh toán không khớp đơn nạp.')
        with self.connect() as c:
            c.execute('BEGIN IMMEDIATE')
            current=c.execute('SELECT * FROM credit_topups WHERE id=?',(order['id'],)).fetchone()
            if current['payment_link_id'] and current['payment_link_id']!=link:
                raise ValueError('Mã thanh toán không khớp đơn nạp.')
            if current['status']=='paid':
                return
            received=data.get('amountPaid') if type(data.get('amountPaid')) is int and data['amountPaid']>=0 else 0
            receipt={k:data[k] for k in ('id','paymentLinkId','orderCode','amount','amountPaid','amountRemaining','status','currency') if k in data}
            c.execute('UPDATE credit_topups SET paid_amount=?,receipt_json=? WHERE id=?',
                      (received,json.dumps(receipt,ensure_ascii=False),current['id']))
            if not current['checkout_url']:
                c.execute('UPDATE credit_topups SET checkout_url=? WHERE id=?',
                          ('https://pay.payos.vn/web/'+urlquote(link,safe=''),current['id']))
            state=data.get('status')
            if state=='PAID':
                if type(data.get('amountPaid')) is not int or data['amountPaid']<current['amount']:
                    raise ValueError('PayOS chưa xác nhận đủ số tiền của đơn.')
                self._credit_event(c,current['user_id'],'topup:'+current['id'],current['amount'],0,
                                   f"Nạp PayOS · đơn {current['order_code']}")
                c.execute("UPDATE credit_topups SET status='paid',payment_link_id=?,error='',paid_at=CURRENT_TIMESTAMP WHERE id=?",(link,current['id']))
            elif state in ('CANCELLED','EXPIRED'):
                c.execute('UPDATE credit_topups SET status=?,payment_link_id=?,error=? WHERE id=?',
                    (state.lower(),link,'Đơn chưa thanh toán đủ; kiểm tra với admin nếu đã chuyển khoản.',current['id']))
            else:
                c.execute("UPDATE credit_topups SET status='pending',payment_link_id=?,error='' WHERE id=?",(link,current['id']))

    def payos_webhook(self,envelope):
        data=payos.verified(envelope)
        if data.get('code')!='00' or data.get('currency')!='VND':
            raise ValueError('Webhook chưa xác nhận giao dịch VND thành công.')
        if type(data.get('orderCode')) is not int:
            raise ValueError('Mã đơn PayOS không hợp lệ.')
        with self.connect() as c:
            row=c.execute('SELECT * FROM credit_topups WHERE order_code=?',(data['orderCode'],)).fetchone()
            if not row:
                return  # Signed payOS setup test / order for another application.
            if row['payment_link_id'] and row['payment_link_id']!=data.get('paymentLinkId'):
                raise ValueError('Webhook không khớp link thanh toán.')
            if row['status']=='paid':
                return
            order=dict(row)
        # Full-order server lookup also handles partial or repeated bank transfers.
        self._settle_topup(order,payos.payment_info(order['order_code']))
