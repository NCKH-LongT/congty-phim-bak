import copy
import json
import os
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from support.studio import StudioPipelineCase
from ai_neo.billing import payos
from ai_neo.billing.pricing import MODEL
from ai_neo.billing.generation import billable_tool
from ai_neo.errors import NotFound


class BillingTests(StudioPipelineCase):
    def setUp(self):
        super().setUp()
        with self.store.connect() as c:
            self.admin=c.execute("SELECT id FROM users WHERE role='admin'").fetchone()[0]
        self.store.configure_image_price(self.admin,1,'','25000',True)
        self.args=dict(projectId='remote',provider='byteplus',model=MODEL,prompt='Kenji',logicalId='C01',
                       name='Kenji',type='CHARACTER',confirmPaid=True,idempotencyKey='image-1')
        self.addCleanup(patch.stopall)
        patch.dict(os.environ,dict(PAYOS_CLIENT_ID='test-client',PAYOS_API_KEY='test-key',PAYOS_CHECKSUM_KEY='test-checksum')).start()

    def topup(self,amount=10000,intent='test-topup-intent-00001'):
        def link(order):
            return dict(orderCode=order['order_code'],amount=order['amount'],currency='VND',
                        paymentLinkId='pay-'+order['id'],checkoutUrl='https://pay.payos.vn/web/test')
        with patch('ai_neo.billing.payos.create_link',side_effect=link):
            order=self.store.create_credit_topup(self.owner,str(amount),intent)
        data=dict(id=order['payment_link_id'],orderCode=order['order_code'],amount=amount,
                  amountPaid=amount,status='PAID')
        return order,data

    def fund(self):
        order,data=self.topup()
        self.store._settle_topup(order,data)

    def test_signature_known_provider_vector_and_tamper(self):
        data=dict(orderCode=123,amount=3000,description='VQRIO123',accountNumber='12345678',reference='TF230204212323',
            transactionDateTime='2023-02-04 18:25:00',currency='VND',paymentLinkId='124c33293c43417ab7879e14c8d9eb18',
            code='00',desc='Thành công',counterAccountBankId='',counterAccountBankName='',counterAccountName='',
            counterAccountNumber='',virtualAccountName='',virtualAccountNumber='')
        key='1a54716c8f0efb2744fb28b6e38b25da7f67a925d98bc1c18bd8faaecadd7675'
        self.assertEqual(payos.signature(data,key),'412e915d2871504ed31be63c8f62a149a4410d34c4c42affc9006ef9917eaa03')
        envelope=dict(data=data,signature=payos.signature(data))
        self.assertEqual(payos.verified(envelope),data)
        bad=copy.deepcopy(envelope);bad['data']['amount']=30000
        with self.assertRaises(payos.PaymentError): payos.verified(bad)

    def test_payment_once_under_concurrent_webhook_and_reconciliation(self):
        order,data=self.topup()
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(lambda _:self.store._settle_topup(order,data),range(8)))
        self.assertEqual(self.store.credit_wallet(self.owner)['balance'],10000)
        self.assertEqual(len(self.store.credit_wallet(self.owner)['ledger']),1)
        with patch('ai_neo.billing.payos.create_link') as create:
            self.assertEqual(self.store.create_credit_topup(self.owner,'10000',order['intent'])['id'],order['id'])
            create.assert_not_called()

    def test_amount_link_currency_and_partial_payment_do_not_credit(self):
        order,data=self.topup()
        for change in (dict(amount=1),dict(id='wrong'),dict(currency='USD'),dict(amountPaid=9999),dict(orderCode=True)):
            with self.assertRaises(ValueError): self.store._settle_topup(order,data|change)
        self.assertEqual(self.store.credit_wallet(self.owner)['balance'],0)
        self.store._settle_topup(order,data|dict(status='PENDING',amountPaid=3000))
        self.assertEqual(self.store.credit_wallet(self.owner)['balance'],0)

    def test_webhook_signature_and_authoritative_payment_lookup(self):
        order,data=self.topup()
        event=dict(code='00',currency='VND',orderCode=order['order_code'],paymentLinkId=order['payment_link_id'],amount=10000)
        envelope=dict(data=event,signature=payos.signature(event))
        with patch('ai_neo.billing.payos.payment_info',return_value=data) as lookup:
            self.store.payos_webhook(envelope)
            self.store.payos_webhook(envelope)
            self.assertEqual(lookup.call_count,1)
        self.assertEqual(self.store.credit_wallet(self.owner)['balance'],10000)

    def test_user_cannot_edit_prices_or_check_another_wallet_order(self):
        order,_=self.topup()
        with self.assertRaises(NotFound): self.store.configure_image_price(self.owner,2,'1','25000',True)
        with self.assertRaises(NotFound): self.store.check_credit_topup(self.admin,order['id'])
        with self.assertRaises(NotFound): self.store.billing_admin_data(self.owner)

    def test_sync_preserves_sale_override_and_exchange_snapshot(self):
        company=self.store.create_company(self.admin,'Admin','empty')
        self.store.configure_image_price(self.admin,2,'.025','26000',True)
        data=dict(seedream=dict(model=MODEL,unit='USD/image',usdPerSuccessfulOutputImage=.02),
                  sourceUrl='https://docs.byteplus.com/en/docs/modelark/model-pricing',sourceCheckedAt='2026-11-17')
        with patch('ai_neo.film_mcp.tool_data',return_value=data): self.store.sync_image_price(self.admin,company)
        price=self.store.image_price()
        self.assertEqual((price['provider_usd'],price['sale_usd'],price['exchange_vnd'],price['unit_credits']),(20000,25000,26000,650))
        with self.assertRaises(ValueError): self.store.configure_image_price(self.admin,2,'1','25000',True)

    def test_credit_hold_concurrency_price_snapshot_and_success_only_once(self):
        self.fund()
        purchase=self.store.hold_image_credit(self.owner,self.company,self.args)
        self.assertEqual(purchase['credits'],450)
        with ThreadPoolExecutor(max_workers=4) as pool:
            ids=list(pool.map(lambda _:self.store.hold_image_credit(self.owner,self.company,self.args)['id'],range(8)))
        self.assertEqual(set(ids),{purchase['id']})
        self.assertEqual(self.store.credit_wallet(self.owner)['held'],450)
        self.store.configure_image_price(self.admin,2,'.1','30000',True)
        self.assertEqual(self.store.hold_image_credit(self.owner,self.company,self.args)['credits'],450)
        self.store.image_purchase_receipt(purchase['id'],dict(id='job1',projectId='remote'))
        result=dict(projectId='remote',jobId='job1',provider='seedream',status='succeeded',files=[dict(kind='png',url='https://media.test/a.png')])
        for _ in range(3): self.store.settle_image_credit(self.owner,self.company,'remote',result)
        wallet=self.store.credit_wallet(self.owner)
        self.assertEqual((wallet['balance'],wallet['held']),(9550,0))
        self.assertIsNone(wallet['purchases'][0]['actual_provider_usd'])

    def test_empty_wallet_blocks_before_provider_and_admin_is_exempt(self):
        with self.assertRaises(ValueError): self.store.hold_image_credit(self.owner,self.company,self.args)
        with self.store.connect() as c: c.execute("UPDATE users SET role='admin' WHERE id=?",(self.owner,))
        purchase=self.store.hold_image_credit(self.owner,self.company,self.args)
        self.assertEqual((purchase['credits'],purchase['admin_exempt']),(0,1))

    def test_independent_requests_cannot_overdraw_wallet(self):
        self.fund()
        self.store.configure_image_price(self.admin,2,'.3','25000',True)
        def reserve(i):
            try: return self.store.hold_image_credit(self.owner,self.company,self.args|dict(idempotencyKey=str(i)))['id']
            except ValueError: return None
        with ThreadPoolExecutor(max_workers=2) as pool: results=list(pool.map(reserve,range(2)))
        self.assertEqual(sum(r is not None for r in results),1)
        self.assertEqual(self.store.credit_wallet(self.owner)['available'],2500)

    def test_failed_job_refunds_hold_and_unknown_send_never_replays(self):
        self.fund()
        with patch('ai_neo.billing.generation.image_call',wraps=__import__('ai_neo.billing.generation',fromlist=['image_call']).image_call):
            def lost(): raise TimeoutError('lost')
            with self.assertRaises(TimeoutError): billable_tool(self.store,self.owner,self.company,'film_generate_image',self.args,lost)
        with self.assertRaises(ValueError): billable_tool(self.store,self.owner,self.company,'film_generate_image',self.args,lambda:self.fail('replayed'))
        purchase=self.store.credit_wallet(self.owner)['purchases'][0]
        self.assertEqual(purchase['status'],'uncertain')
        self.assertEqual(self.store.credit_wallet(self.owner)['held'],450)
        self.store.image_purchase_receipt(purchase['id'],dict(id='job1',projectId='remote'))
        self.store.settle_image_credit(self.owner,self.company,'remote',dict(projectId='remote',jobId='job1',status='failed'))
        self.assertEqual((self.store.credit_wallet(self.owner)['balance'],self.store.credit_wallet(self.owner)['held']),(10000,0))

    def test_direct_mcp_calls_are_billed_and_cached_not_sent_twice(self):
        self.fund()
        response=dict(content=[dict(type='text',text=json.dumps(dict(id='job1',projectId='remote')))])
        with patch('ai_neo.film_mcp.client._remote_call_tool',return_value=response) as remote:
            from ai_neo import film_mcp
            first=film_mcp.call_tool(self.store,self.owner,self.company,'film_generate_image',self.args)
            second=film_mcp.call_tool(self.store,self.owner,self.company,'film_generate_image',self.args)
            self.assertEqual(first,second)
            self.assertEqual(remote.call_count,1)
        with self.assertRaises(ValueError): self.store.hold_image_credit(self.owner,self.company,self.args|dict(prompt='other'))

    def test_payment_and_system_secrets_cannot_be_used_as_model_keys(self):
        from ai_neo.workers.models import model_token
        for secret in ('PAYOS_API_KEY','PAYOS_CHECKSUM_KEY','PAYOS_CLIENT_ID','NEO_ADMIN_PASSWORD','FILM_API_KEY'):
            with self.assertRaises(ValueError): model_token(dict(secret_env=secret))
            with self.assertRaises(ValueError): self.store.add_model(self.owner,self.company,'bad','https://model.test','tiny','text',secret)
            with self.assertRaises(ValueError): self.store.update_model_credentials(self.owner,self.company,self.model,'environment',secret_env=secret)
        self.assertEqual(model_token(dict(api_key='own-model-key',secret_env='PAYOS_API_KEY')),'own-model-key')

    def test_admin_refund_is_audited_and_closed_topup_can_still_settle(self):
        self.fund()
        purchase=self.store.hold_image_credit(self.owner,self.company,self.args)
        with self.assertRaises(NotFound): self.store.resolve_image_credit(self.owner,purchase['id'],'Đã kiểm tra chưa gửi sang provider.')
        self.store.resolve_image_credit(self.admin,purchase['id'],'Đã kiểm tra chưa gửi sang provider.')
        self.assertEqual(self.store.credit_wallet(self.owner)['available'],10000)
        self.assertEqual(self.store.credit_wallet(self.owner)['purchases'][0]['status'],'released')
        with self.assertRaises(ValueError): self.store.resolve_image_credit(self.admin,purchase['id'],'Đã kiểm tra chưa gửi sang provider.')
        order,data=self.topup(intent='another-topup-intent-00002')
        self.store.close_credit_topup(self.owner,order['id'])
        self.store._settle_topup(order,data)
        self.assertEqual(self.store.credit_wallet(self.owner)['balance'],20000)
