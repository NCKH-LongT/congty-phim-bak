"""Office money supply, treasury flows and shop statistics."""

import time
from datetime import date, datetime
from uuid import uuid4
from ai_neo.office_economy import VENDOR_NAMES
from ai_neo.social_world.reviews import receipt_view


class WorldFinanceMixin:
    @staticmethod
    def _coin_interest_rate(connection, company_id):
        row = connection.execute('SELECT interest_bps FROM coin_economy_policies WHERE company_id=?', (company_id,)).fetchone()
        return row[0] if row else 60

    def set_coin_interest(self, owner_id, company_id, interest_bps):
        if type(interest_bps) is not int or not 0 <= interest_bps <= 1000:
            raise ValueError('Lãi suất cần từ 0% đến 10% mỗi 30 ngày.')
        with self.connect() as connection:
            connection.execute('BEGIN IMMEDIATE')
            self._owned(connection, owner_id, company_id)
            from ai_neo.social_world.common import VN
            today = datetime.now(VN).date().isoformat()
            wallets = connection.execute('''SELECT f.* FROM agent_finances f JOIN agents a ON a.id=f.agent_id
                WHERE f.company_id=? AND a.status='active' AND f.debt>0''', (company_id,)).fetchall()
            for wallet in wallets:
                self._accrue_coin_interest(connection, wallet, company_id, wallet['agent_id'], today)
            connection.execute('''INSERT INTO coin_economy_policies(company_id,interest_bps) VALUES(?,?)
                ON CONFLICT(company_id) DO UPDATE SET interest_bps=excluded.interest_bps,updated_at=CURRENT_TIMESTAMP''',
                (company_id, interest_bps))

    def _accrue_coin_interest(self, connection, wallet, company_id, agent_id, today):
        debt = wallet['debt']
        if not debt or not wallet['last_interest_day']:
            return debt
        elapsed = (date.fromisoformat(today) - date.fromisoformat(wallet['last_interest_day'])).days
        if elapsed < 30:
            return debt
        periods = elapsed // 30
        rate = self._coin_interest_rate(connection, company_id)
        amount = max(1, round(debt * rate / 10000)) * periods if rate else 0
        debt += amount
        connection.execute('UPDATE agent_finances SET debt=?,last_interest_day=? WHERE agent_id=?', (debt, today, agent_id))
        if amount:
            connection.execute('''INSERT INTO coin_interest_events(id,company_id,agent_id,amount,interest_bps,periods,charged_on)
                VALUES(?,?,?,?,?,?,?)''', (str(uuid4()), company_id, agent_id, amount, rate, periods, today))
        return debt

    def coin_ecosystem(self, owner_id, now=None):
        """Report only the owner's company economies from recorded transactions."""
        now = int(time.time()) if now is None else int(now)
        with self.connect() as connection:
            companies = connection.execute('SELECT id,name FROM companies WHERE owner_id=? ORDER BY name,id', (owner_id,)).fetchall()
            result = []
            for company in companies:
                shops = [dict(row) for row in connection.execute('''SELECT place,balance,
                    (SELECT COUNT(*) FROM office_receipts r WHERE r.company_id=b.company_id AND r.place=b.place) AS customers
                    FROM office_businesses b WHERE company_id=? ORDER BY place''', (company['id'],))]
                for shop in shops:
                    shop['name'] = VENDOR_NAMES[shop['place']] if 0 <= shop['place'] < len(VENDOR_NAMES) else 'Quán'
                prices = connection.execute('''SELECT place,item_name,
                    AVG(CASE WHEN created_at>=? THEN price END) AS recent_price,
                    AVG(CASE WHEN created_at<? THEN price END) AS previous_price,
                    SUM(CASE WHEN created_at<? THEN 1 ELSE 0 END) AS previous_sales
                    FROM office_receipts WHERE company_id=? AND created_at>=? AND created_at<?
                    GROUP BY place,item_name HAVING recent_price IS NOT NULL AND previous_price>0''',
                    (now-7*86400, now-7*86400, now-7*86400, company['id'], now-14*86400, now)).fetchall()
                baseline = sum(row['previous_price'] * row['previous_sales'] for row in prices)
                current = sum(row['recent_price'] * row['previous_sales'] for row in prices)
                result.append({'id': company['id'], 'name': company['name'],
                    'cash': self._cash_report(connection, company['id']), 'shops': shops,
                    'price_change': (current / baseline - 1) * 100 if baseline else None,
                    'price_items': len(prices), 'interest_bps': self._coin_interest_rate(connection, company['id']),
                    'interest_total': connection.execute('SELECT COALESCE(SUM(amount),0) FROM coin_interest_events WHERE company_id=?', (company['id'],)).fetchone()[0]})
            return result

    @staticmethod
    def _business_coin(connection, company_id, place, kind, amount, note, now, visit_id=None):
        cursor=connection.execute('UPDATE office_businesses SET balance=balance+? WHERE company_id=? AND place=? AND balance+?>=0',
                                  (amount,company_id,place,amount))
        if cursor.rowcount!=1: raise ValueError('Quán không đủ vốn.')
        connection.execute('INSERT INTO business_ledger VALUES (?,?,?,?,?,?,?,?)',
                           (str(uuid4()),company_id,place,kind,amount,note,visit_id,now))

    def _cash_report(self, connection, company_id):
        kinds={r['kind']:r['amount'] for r in connection.execute('SELECT kind,SUM(amount) AS amount FROM coin_ledger WHERE company_id=? GROUP BY kind',(company_id,))}
        issued=connection.execute("SELECT COALESCE(SUM(amount),0) FROM coin_ledger WHERE company_id=? AND amount>0 AND kind<>'refund'",(company_id,)).fetchone()[0]
        wallets=connection.execute('''SELECT COALESCE(SUM(f.balance),0),COALESCE(SUM(f.debt),0),
            COALESCE(SUM(CASE WHEN a.status='active' THEN f.balance ELSE 0 END),0)
            FROM agent_finances f JOIN agents a ON a.id=f.agent_id WHERE f.company_id=?''',(company_id,)).fetchone()
        merchant=connection.execute('SELECT COALESCE(SUM(balance),0) FROM office_businesses WHERE company_id=?',(company_id,)).fetchone()[0]
        business_net=connection.execute('SELECT COALESCE(SUM(amount),0) FROM business_ledger WHERE company_id=?',(company_id,)).fetchone()[0]
        # Before shop wallets existed, all purchases returned to the system. New shop receipts are transfers.
        employee_out=-sum(v for v in kinds.values() if v<0)
        returned=employee_out-business_net-kinds.get('refund',0)
        cash=dict(issued=issued,salary=kinds.get('salary',0)+kinds.get('hire_salary',0)+kinds.get('system_salary',0),loans=kinds.get('loan',0),
                  employee_wallets=wallets[0],active_wallets=wallets[2],archived_wallets=wallets[0]-wallets[2],
                  shop_wallets=merchant,returned=returned,debt=wallets[1],repayments=-kinds.get('repayment',0),
                  purchases=-kinds.get('food',0)-kinds.get('play',0),circulating=wallets[0]+merchant)
        cash['difference']=issued-cash['circulating']-returned
        return cash

    def world_dashboard(self, owner_id, company_id, now=None):
        now=int(time.time()) if now is None else now
        with self.connect() as connection:
            self._owned(connection,owner_id,company_id)
            menu=self._menu(connection,company_id,now)
            cash=self._cash_report(connection,company_id)
            shops=[dict(r) for r in connection.execute('''SELECT b.*,
                (SELECT COUNT(*) FROM office_receipts r WHERE r.company_id=b.company_id AND r.place=b.place) AS customers,
                (SELECT ROUND(AVG(rating),1) FROM office_receipts r WHERE r.company_id=b.company_id AND r.place=b.place) AS rating,
                (SELECT COUNT(*) FROM office_receipts r WHERE r.company_id=b.company_id AND r.place=b.place AND complaint<>'') AS complaints
                FROM office_businesses b WHERE b.company_id=? ORDER BY place''',(company_id,))]
            for shop in shops: shop.pop('lease',None);shop['name']=VENDOR_NAMES[shop['place']]
            daily=[dict(r) for r in connection.execute("""SELECT date(created_at,'+7 hours') AS day,
                SUM(CASE WHEN amount>0 AND kind<>'refund' THEN amount ELSE 0 END) AS issued,
                SUM(CASE WHEN amount<0 THEN -amount ELSE 0 END) AS spent
                FROM coin_ledger WHERE company_id=? GROUP BY day ORDER BY day DESC LIMIT 7""",(company_id,))][::-1]
            receipts=[receipt_view(r) for r in connection.execute('''SELECT r.*,a.name AS customer,v.lines_json FROM office_receipts r
                JOIN agents a ON a.id=r.agent_id JOIN office_visits v ON v.id=r.visit_id
                WHERE r.company_id=? ORDER BY r.created_at DESC,r.rowid DESC LIMIT 12''',(company_id,))]
            for receipt in receipts:
                receipt['vendor_name']=VENDOR_NAMES[receipt['place']]
            schedules=[dict(r) for r in connection.execute('''SELECT s.*,a.name AS agent_name FROM office_schedules s
                LEFT JOIN agents a ON a.id=s.agent_id WHERE s.company_id=? ORDER BY s.next_run''',(company_id,))]
            runs=[dict(r) for r in connection.execute('''SELECT r.*,s.title FROM office_schedule_runs r JOIN office_schedules s ON s.id=r.schedule_id
                WHERE s.company_id=? ORDER BY r.created_at DESC,r.rowid DESC LIMIT 15''',(company_id,))]
        return dict(cash=cash,shops=shops,menu=menu,daily=daily,receipts=receipts,schedules=schedules,runs=runs,timezone='Asia/Ho_Chi_Minh')
