"""Publish an audited selling price while retaining upstream reference pricing."""

from decimal import Decimal, InvalidOperation, ROUND_CEILING
import json
from .schema import SCHEMA

MODEL = 'dola-seedream-5-0-flash-260915'
SOURCE = 'https://docs.byteplus.com/en/docs/modelark/model-pricing'


def micros(value):
    try:
        number = Decimal(str(value))
        if not number.is_finite() or not 0 <= number <= 10000:
            raise ValueError
        return int((number * 1000000).to_integral_value(rounding=ROUND_CEILING))
    except (ValueError, InvalidOperation):
        raise ValueError('Giá USD phải từ 0 đến 10.000.') from None


def quote(row):
    result = dict(row)
    result['unit_usd'] = result['provider_usd'] if result['sale_usd'] is None else result['sale_usd']
    result['unit_credits'] = (result['unit_usd'] * result['exchange_vnd'] + 999999) // 1000000
    return result


class PricingMixin:
    def init_billing(self, c):
        c.executescript(SCHEMA)
        columns={r['name'] for r in c.execute('PRAGMA table_info(credit_topups)')}
        for name,definition in (('paid_amount','INTEGER NOT NULL DEFAULT 0'),('receipt_json',"TEXT NOT NULL DEFAULT '{}'")):
            if name not in columns:
                c.execute(f'ALTER TABLE credit_topups ADD COLUMN {name} {definition}')
        c.execute('''INSERT OR IGNORE INTO billing_prices(model,provider_usd,source_url,source_checked)
            VALUES (?,18000,?,'2026-11-17')''', (MODEL,SOURCE))

    def image_price(self):
        with self.connect() as c:
            return quote(c.execute('SELECT * FROM billing_prices WHERE model=?',(MODEL,)).fetchone())

    def configure_image_price(self, admin, revision, sale_usd, exchange_vnd, enabled):
        sale = None if str(sale_usd).strip() == '' else micros(sale_usd)
        if not str(exchange_vnd).isascii() or not str(exchange_vnd).isdigit() or not 1 <= int(exchange_vnd) <= 1000000:
            raise ValueError('Nhập tỷ giá VND cho 1 USD, từ 1 đến 1.000.000; đây là tỷ giá admin công bố.')
        with self.connect() as c:
            c.execute('BEGIN IMMEDIATE')
            self._require_admin(c,admin)
            if c.execute('''UPDATE billing_prices SET sale_usd=?,exchange_vnd=?,enabled=?,revision=revision+1,
                updated_at=CURRENT_TIMESTAMP WHERE model=? AND revision=?''',
                (sale,int(exchange_vnd),int(enabled),MODEL,revision)).rowcount != 1:
                raise ValueError('Bảng giá đã thay đổi. Tải lại trang trước khi lưu.')
            self._price_audit(c,admin,'edit')

    def sync_image_price(self, admin, company):
        raise ValueError('Đồng bộ giá AI Film đã ngừng; chỉ còn lịch sử để đối soát.')

    @staticmethod
    def _price_audit(c,admin,action):
        snapshot = dict(c.execute('SELECT * FROM billing_prices WHERE model=?',(MODEL,)).fetchone())
        c.execute('INSERT INTO billing_price_audit(actor_id,action,snapshot) VALUES(?,?,?)',
                  (admin,action,json.dumps(snapshot,ensure_ascii=False)))

    def billing_admin_data(self, admin):
        with self.connect() as c:
            self._require_admin(c,admin)
            return dict(audit=[dict(r) for r in c.execute('''SELECT a.*,u.email FROM billing_price_audit a
                JOIN users u ON u.id=a.actor_id ORDER BY a.id DESC LIMIT 20''')],
                purchases=[dict(r) for r in c.execute('''SELECT p.*,u.email FROM billing_image_purchases p
                    JOIN users u ON u.id=p.user_id ORDER BY p.rowid DESC LIMIT 100''')],
                topups=[dict(r) for r in c.execute('''SELECT t.*,u.email FROM credit_topups t
                    JOIN users u ON u.id=t.user_id ORDER BY t.rowid DESC LIMIT 100''')])
