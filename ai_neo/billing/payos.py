"""Minimal payOS v2 client. Only verified server responses can fund a wallet."""

import hashlib
import hmac
import json
import os
import urllib.request
import urllib.error
from urllib.parse import urlsplit


class PaymentError(ValueError):
    pass


class SignatureError(PaymentError):
    pass


def configured():
    return all(os.environ.get(k,'').strip() for k in ('PAYOS_CLIENT_ID','PAYOS_API_KEY','PAYOS_CHECKSUM_KEY'))


def signature(data, key=None):
    key = key if key is not None else os.environ.get('PAYOS_CHECKSUM_KEY','')
    if not key:
        raise PaymentError('PayOS chưa được cấu hình trên server.')
    def value(v):
        if v is None or isinstance(v,str) and v in ('null','undefined','NULL'):
            return ''
        if isinstance(v,(list,dict)):
            return json.dumps(v,sort_keys=True,ensure_ascii=False,separators=(',',':'))
        if isinstance(v,bool):
            return str(v).lower()
        return str(v)
    message = '&'.join(f'{k}={value(data[k])}' for k in sorted(data))
    return hmac.new(key.encode(),message.encode(),hashlib.sha256).hexdigest()


def verified(envelope):
    if not isinstance(envelope,dict) or not isinstance(envelope.get('data'),dict):
        raise SignatureError('Dữ liệu PayOS không hợp lệ.')
    supplied = envelope.get('signature')
    if not isinstance(supplied,str) or not hmac.compare_digest(signature(envelope['data']),supplied):
        raise SignatureError('Chữ ký PayOS không hợp lệ.')
    return envelope['data']


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        return None


def request(path, payload=None):
    if not configured():
        raise PaymentError('Chưa cấu hình PayOS. Liên hệ admin để bật nạp credit.')
    headers = {'Content-Type':'application/json','x-client-id':os.environ['PAYOS_CLIENT_ID'],
               'x-api-key':os.environ['PAYOS_API_KEY']}
    req = urllib.request.Request('https://api-merchant.payos.vn/v2/payment-requests'+path,
        data=json.dumps(payload).encode() if payload is not None else None,headers=headers)
    try:
        with urllib.request.build_opener(NoRedirect()).open(req,timeout=15) as response:
            raw = response.read(262145)
            if len(raw)>262144:
                raise PaymentError('Phản hồi PayOS quá lớn.')
            result = json.loads(raw)
    except (urllib.error.URLError,TimeoutError,OSError,ValueError) as error:
        raise PaymentError('Chưa xác nhận được phản hồi PayOS. Dùng Kiểm tra thanh toán cho đơn hiện tại.') from None
    if result.get('code') != '00':
        raise PaymentError('PayOS chưa xác nhận yêu cầu. Hãy kiểm tra lại đơn hiện tại.')
    return verified(result)


def create_link(order):
    origin = os.environ.get('PUBLIC_BASE_URL','http://127.0.0.1:18080').rstrip('/')
    p = urlsplit(origin)
    if (p.scheme != 'https' and not (p.scheme=='http' and p.hostname in ('localhost','127.0.0.1'))) or p.username or p.password or p.path or p.query or p.fragment:
        raise PaymentError('PUBLIC_BASE_URL phải là origin HTTPS hợp lệ (hoặc localhost khi phát triển).')
    payload = dict(orderCode=order['order_code'],amount=order['amount'],description='LIEM'+str(order['order_code'])[-5:],
        returnUrl=origin+'/account/credits',cancelUrl=origin+'/account/credits')
    payload['signature'] = signature(payload)
    return request('',payload)


def payment_info(order_code):
    return request('/'+str(int(order_code)))
