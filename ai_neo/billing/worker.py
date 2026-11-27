"""Reconcile payment and image receipts without replaying creation requests."""

import time
from . import payos


def billing_once(store):
    now=int(time.time())
    # Legacy image receipts remain held for manual reconciliation after AI Film retirement.
    order=None
    if payos.configured():
        with store.connect() as c:
            c.execute('BEGIN IMMEDIATE')
            order=c.execute("SELECT * FROM credit_topups WHERE status IN ('creating','pending','uncertain') AND next_at<=? ORDER BY next_at,rowid LIMIT 1",(now,)).fetchone()
            if order:
                order=dict(order)
                c.execute('UPDATE credit_topups SET next_at=? WHERE id=?',(now+90,order['id']))
        if order:
            try:
                store._settle_topup(order,payos.payment_info(order['order_code']))
            except Exception:
                pass  # Durable intent stays pending; never fabricate a payment.
    return bool(order)
