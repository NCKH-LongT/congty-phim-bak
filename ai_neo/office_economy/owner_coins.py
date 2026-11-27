"""Owner rewards and escrow for explicitly hired office work."""

from uuid import UUID, uuid4
from ai_neo.errors import NotFound


class OwnerCoinsMixin:
    @staticmethod
    def init_owner_coins(db):
        db.execute('''CREATE TABLE IF NOT EXISTS owner_coin_wallets (
            owner_id TEXT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
            balance INTEGER NOT NULL DEFAULT 0 CHECK(balance>=0),
            remainder INTEGER NOT NULL DEFAULT 0 CHECK(remainder BETWEEN 0 AND 999),
            earned INTEGER NOT NULL DEFAULT 0)''')
        db.execute('''CREATE TABLE IF NOT EXISTS owner_coin_ledger (
            id TEXT PRIMARY KEY, owner_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            company_id TEXT, usage_id TEXT UNIQUE, task_id TEXT, kind TEXT NOT NULL,
            tokens INTEGER NOT NULL DEFAULT 0, amount INTEGER NOT NULL,
            balance_after INTEGER NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)''')
        db.execute('''CREATE TABLE IF NOT EXISTS owner_coin_hires (
            task_id TEXT PRIMARY KEY REFERENCES tasks(id) ON DELETE CASCADE,
            owner_id TEXT NOT NULL REFERENCES users(id), company_id TEXT NOT NULL,
            request_id TEXT NOT NULL, agent_id TEXT NOT NULL, amount INTEGER NOT NULL CHECK(amount>0),
            status TEXT NOT NULL CHECK(status IN ('held','paid','refunded')),
            UNIQUE(owner_id,request_id))''')

    @staticmethod
    def _reward_owner(db, company_id, usage_id, tokens):
        owner = db.execute('SELECT owner_id FROM companies WHERE id=?', (company_id,)).fetchone()
        if not owner or tokens <= 0:
            return
        oid = owner['owner_id']
        db.execute('INSERT OR IGNORE INTO owner_coin_wallets(owner_id) VALUES(?)', (oid,))
        wallet = db.execute('SELECT * FROM owner_coin_wallets WHERE owner_id=?', (oid,)).fetchone()
        reward, remainder = divmod(wallet['remainder'] + tokens, 1000)
        balance = wallet['balance'] + reward
        db.execute('UPDATE owner_coin_wallets SET balance=?,remainder=?,earned=earned+? WHERE owner_id=?',
                   (balance, remainder, reward, oid))
        db.execute('''INSERT INTO owner_coin_ledger(id,owner_id,company_id,usage_id,kind,tokens,amount,balance_after)
            VALUES(?,?,?,?,?,?,?,?)''', (str(uuid4()),oid,company_id,usage_id,'model_reward',tokens,reward,balance))

    def owner_coin_summary(self, owner_id):
        with self.connect() as db:
            wallet = db.execute('SELECT balance,remainder,earned FROM owner_coin_wallets WHERE owner_id=?', (owner_id,)).fetchone()
            held = db.execute("SELECT COALESCE(SUM(amount),0) FROM owner_coin_hires WHERE owner_id=? AND status='held'", (owner_id,)).fetchone()[0]
            return dict(wallet) | {'held': held} if wallet else dict(balance=0,remainder=0,earned=0,held=held)

    def hire_with_coins(self, owner_id, company_id, agent_id, title, brief, amount, request_id):
        title, brief = title.strip(), brief.strip()
        try:
            UUID(request_id)
        except (ValueError, TypeError, AttributeError):
            raise ValueError('Mã giao việc chưa hợp lệ; hãy tải lại trang.') from None
        if not 1 <= len(title) <= 180 or len(brief) > 10000 or type(amount) is not int or not 1 <= amount <= 1000000:
            raise ValueError('Tên việc, yêu cầu hoặc số xu chưa hợp lệ.')
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            self._owned(db, owner_id, company_id)
            old = db.execute('''SELECT h.*,t.title,t.brief FROM owner_coin_hires h JOIN tasks t ON t.id=h.task_id
                WHERE h.owner_id=? AND h.request_id=?''', (owner_id,request_id)).fetchone()
            if old:
                if (old['company_id'],old['agent_id'],old['title'],old['brief'],old['amount']) != (company_id,agent_id,title,brief,amount):
                    raise ValueError('Mã giao việc đã được dùng cho yêu cầu khác.')
                return old['task_id']
            if not db.execute("SELECT 1 FROM agents WHERE id=? AND company_id=? AND status='active'", (agent_id,company_id)).fetchone():
                raise NotFound
            debit = db.execute('UPDATE owner_coin_wallets SET balance=balance-? WHERE owner_id=? AND balance>=?', (amount,owner_id,amount))
            if debit.rowcount != 1:
                raise ValueError('Ví của bạn không đủ Liem Coin để giao việc.')
            task_id = str(uuid4())
            db.execute('INSERT INTO tasks(id,company_id,agent_id,title,brief) VALUES(?,?,?,?,?)', (task_id,company_id,agent_id,title,brief))
            db.execute('INSERT INTO task_outputs(task_id) VALUES(?)', (task_id,))
            db.execute("INSERT INTO owner_coin_hires VALUES(?,?,?,?,?,?, 'held')", (task_id,owner_id,company_id,request_id,agent_id,amount))
            balance = db.execute('SELECT balance FROM owner_coin_wallets WHERE owner_id=?',(owner_id,)).fetchone()[0]
            db.execute('''INSERT INTO owner_coin_ledger(id,owner_id,company_id,task_id,kind,amount,balance_after)
                VALUES(?,?,?,?,?,?,?)''', (str(uuid4()),owner_id,company_id,task_id,'hire_hold',-amount,balance))
            self._sync_work_activity(db, agent_id)
            return task_id

    @staticmethod
    def _refund_hire(db, task_id):
        hire = db.execute("SELECT * FROM owner_coin_hires WHERE task_id=? AND status='held'", (task_id,)).fetchone()
        if not hire:
            return
        db.execute("UPDATE owner_coin_hires SET status='refunded' WHERE task_id=? AND status='held'", (task_id,))
        db.execute('UPDATE owner_coin_wallets SET balance=balance+? WHERE owner_id=?', (hire['amount'],hire['owner_id']))
        balance = db.execute('SELECT balance FROM owner_coin_wallets WHERE owner_id=?',(hire['owner_id'],)).fetchone()[0]
        db.execute('''INSERT INTO owner_coin_ledger(id,owner_id,company_id,task_id,kind,amount,balance_after)
            VALUES(?,?,?,?,?,?,?)''', (str(uuid4()),hire['owner_id'],hire['company_id'],task_id,'hire_refund',hire['amount'],balance))
