"""Enforce credit billing at the shared MCP boundary, including manual UI calls."""

import json
from .pricing import MODEL


class BillingPreflightError(ValueError):
    """No provider request has been sent; safe to wait for a capability update."""


def image_call(store,owner,company,args,send):
    from ai_neo.film_mcp.client import result_data
    purchase=store.hold_image_credit(owner,company,args)
    if purchase['response_json']:
        return json.loads(purchase['response_json'])
    store.start_image_purchase(purchase['id'])
    try:
        response=send()
        store.image_purchase_receipt(purchase['id'],result_data(response),response)
        return response
    except Exception:
        with store.connect() as c:
            c.execute("UPDATE billing_image_purchases SET status='uncertain',note='Chưa xác nhận được biên nhận; không gửi lại tự động.' WHERE id=? AND status='sending'",(purchase['id'],))
        raise


def billable_tool(store,owner,company,name,args,send):
    if name=='film_generate_character_images':
        raise BillingPreflightError('Cần gateway có film_generate_image để chốt giá và giữ credit cho từng ảnh. Lượt cũ đã gửi vẫn được theo dõi.')
    if name=='film_generate_image' and args.get('provider')!='mock':
        return image_call(store,owner,company,args,send)
    result=send()
    if name=='film_get_generation_job':
        from ai_neo.film_mcp.client import result_data
        data=result_data(result)
        store.settle_image_credit(owner,company,args['projectId'],data)
    return result
