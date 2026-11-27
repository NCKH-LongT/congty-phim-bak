import json
import os
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from unittest.mock import patch
from support.http import CompanyCase
from ai_neo.billing import payos


class BillingHTTPTests(CompanyCase):
    def setUp(self):
        super().setUp()
        self.store=self.server.store
        self.admin,self.admin_id,self.user_id=self.quota_admin()
        self.addCleanup(patch.stopall)
        patch.dict(os.environ,dict(PAYOS_CLIENT_ID='test-client',PAYOS_API_KEY='test-key',PAYOS_CHECKSUM_KEY='test-checksum')).start()

    def webhook(self,data):
        req=Request(self.base+'/payments/payos/webhook',data=json.dumps(data).encode(),headers={'Content-Type':'application/json'})
        try: response=urlopen(req,timeout=5)
        except HTTPError as error: response=error
        with response: return response.status,json.loads(response.read())

    def test_admin_price_controls_and_csrf(self):
        status,html,_=self.admin.request('/admin/billing')
        self.assertEqual(status,200)
        self.assertIn('Đồng bộ giá từ MCP',html)
        self.assertIn('0.018',html)
        self.assertEqual(self.owner.request('/admin/billing')[0],404)
        fields=dict(revision='1',sale_usd='.02',exchange_vnd='25000',enabled='1')
        self.assertEqual(self.admin.request('/admin/billing/price',fields)[0],403)
        self.assertEqual(self.owner.post('/admin/billing/price',**fields)[0],404)
        status,html,_=self.admin.post('/admin/billing/price',**fields)
        self.assertEqual(status,200)
        self.assertEqual(self.store.image_price()['unit_credits'],500)
        self.assertEqual(self.admin.post('/admin/billing/price',**fields)[0],400)

    def test_signed_payment_webhook_no_session_and_return_url_cannot_credit(self):
        self.owner.request('/account/credits')
        def create(order):
            return dict(orderCode=order['order_code'],amount=order['amount'],currency='VND',paymentLinkId='link1',checkoutUrl='https://pay.payos.vn/web/link1')
        with patch('ai_neo.billing.payos.create_link',side_effect=create):
            status,html,_=self.owner.post('/account/credits/topup',amount='50000',intent='http-test-topup-intent-001')
        self.assertEqual(status,200)
        self.assertIn('Mở PayOS',html)
        self.owner.request('/account/credits?status=PAID&amount=50000&code=00')
        self.assertEqual(self.store.credit_wallet(self.user_id)['balance'],0)
        order=self.store.credit_wallet(self.user_id)['topups'][0]
        event=dict(code='00',currency='VND',orderCode=order['order_code'],paymentLinkId='link1',amount=50000)
        with patch('ai_neo.billing.payos.payment_info') as lookup:
            self.assertEqual(self.webhook(dict(data=event,signature='fake'))[0],400)
            lookup.assert_not_called()
        receipt=dict(id='link1',orderCode=order['order_code'],amount=50000,amountPaid=50000,status='PAID')
        with patch('ai_neo.billing.payos.payment_info',return_value=receipt):
            for _ in range(2): self.assertEqual(self.webhook(dict(data=event,signature=payos.signature(event)))[0],200)
        status,body,_=self.owner.request('/account/credits/status')
        self.assertEqual(status,200)
        self.assertEqual(json.loads(body)['balance'],50000)
        self.assertEqual(self.admin.post('/account/credits/check',order_id=order['id'])[0],404)
        stranger=self.visitor('billing-stranger@test.test')
        self.assertEqual(json.loads(stranger.request('/account/credits/status')[1])['balance'],0)

    def test_wallet_secrets_are_not_rendered_and_invalid_topup_rejected(self):
        status,html,_=self.owner.request('/account/credits')
        self.assertEqual(status,200)
        self.assertNotIn('test-checksum',html)
        self.assertNotIn('test-key',html)
        self.assertIn('/static/credits.js',html)
        for amount in ('-1','9999','5000001','NaN','10.5'):
            self.assertEqual(self.owner.post('/account/credits/topup',amount=amount,intent='bad-topup-intent-00001')[0],400)
