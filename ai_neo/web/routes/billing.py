"""Authenticated credit pages and the separately signed payOS webhook."""

import json
from ai_neo.errors import NotFound
from ai_neo.web.validation import InvalidRequest
from ai_neo.billing import views
from ai_neo.billing.payos import PaymentError, SignatureError


class BillingRoutes:
    def handle_payos_webhook(self):
        try:
            size=int(self.headers.get('Content-Length','0'))
            if self.headers.get_content_type()!='application/json' or not 0<size<=65536:
                raise ValueError('Webhook không hợp lệ.')
            self.server.store.payos_webhook(json.loads(self.rfile.read(size)))
        except SignatureError:
            self.respond(b'{"success":false}',400,content_type='application/json')
            return
        except PaymentError:
            self.respond(b'{"success":false}',503,content_type='application/json')
            return
        except (ValueError,TypeError,KeyError):
            self.respond(b'{"success":false}',400,content_type='application/json')
            return
        self.respond(b'{"success":true}',content_type='application/json')

    def read_billing(self,user):
        if self.path_only not in ('/account/credits','/account/credits/status','/admin/billing'):
            return False
        if not user:
            self.redirect('/login')
            return True
        store=self.server.store
        if self.path_only=='/admin/billing':
            data=store.billing_admin_data(user['id'])
            self.html(views.admin_page(user,store.companies(user['id']),self.csrf,store.image_price(),data))
        elif self.path_only.endswith('/status'):
            wallet=store.credit_wallet(user['id'])
            self.respond(json.dumps(wallet,ensure_ascii=False).encode(),content_type='application/json; charset=utf-8')
        else:
            self.html(views.wallet_page(user,store.companies(user['id']),self.csrf,store.image_price(),store.credit_wallet(user['id'])))
        return True

    def write_billing(self,user,form):
        path=self.path_only
        if path not in ('/account/credits/topup','/account/credits/check','/account/credits/close','/admin/billing/price','/admin/billing/sync','/admin/billing/resolve'):
            return False
        store=self.server.store
        try:
            if path.endswith('/topup'):
                store.create_credit_topup(user['id'],form.get('amount',''),form.get('intent',''))
            elif path.endswith('/check'):
                store.check_credit_topup(user['id'],form.get('order_id',''))
            elif path.endswith('/close'):
                store.close_credit_topup(user['id'],form.get('order_id',''))
            elif path.endswith('/price'):
                store.configure_image_price(user['id'],int(form.get('revision','0')),form.get('sale_usd',''),form.get('exchange_vnd',''),form.get('enabled')=='1')
            elif path.endswith('/sync'):
                store.sync_image_price(user['id'],form.get('company_id',''))
            elif path.endswith('/resolve'):
                if form.get('confirmed')!='1':
                    raise ValueError('Cần xác nhận đã kiểm tra lượt ảnh tại Film Studio.')
                store.resolve_image_credit(user['id'],form.get('purchase_id',''),form.get('note',''))
        except ValueError as error:
            raise InvalidRequest(str(error)) from error
        self.redirect('/admin/billing' if path.startswith('/admin/') else '/account/credits')
        return True
