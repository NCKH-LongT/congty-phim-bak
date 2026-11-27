from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import patch

from ai_neo.store import Store, NotFound
from ai_neo.bumper_cars import BOARD_SECONDS, RIDE_SECONDS


class BumperCarTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = Store(Path(self.tmp.name)/'rides.db')
        self.owner = self.store.register('rides@example.test','a long test password')
        self.company = self.store.create_company(self.owner,'Sân chơi','liem_movie_v1')
        self.now = int(time.time())
        with self.store.connect() as db:
            self.agents = [r[0] for r in db.execute('SELECT id FROM agents WHERE company_id=? ORDER BY rowid',(self.company,))]
            for agent in self.agents:
                self.store._wallet(db,agent,self.company)
                self.store._coin(db,self.company,agent,'salary',30,'Lương thử trong fixture')
                db.execute('UPDATE agent_finances SET completed=1,hunger=20,spirit=40,needs_updated_at=?,next_leisure_at=? WHERE agent_id=?',(self.now,self.now+10000,agent))

    def invite(self, agent):
        with patch('ai_neo.bumper_cars.time.time',return_value=self.now):
            return self.store.invite_bumper_car(self.owner,self.company,agent)

    def arrive(self, agent, visit, now):
        with patch('ai_neo.office_economy.visits.time.time',return_value=now):
            return self.store.arrive_office_place(self.owner,self.company,agent,3,visit)

    def wallet(self, agent):
        return self.store.office_finances(self.owner,self.company)[agent]

    def test_ticket_once_completion_once_and_restart(self):
        agent=self.agents[0]; visit=self.invite(agent)
        self.assertEqual(self.invite(agent),visit)
        self.arrive(agent,visit,self.now)
        self.assertEqual(self.wallet(agent)['balance'],30)
        self.arrive(agent,visit,self.now+13)
        wallet=self.wallet(agent)
        self.assertEqual((wallet['balance'],wallet['spirit']),(24,40))
        self.assertEqual(wallet['visit']['ride_status'],'active')
        self.store=Store(self.store.path)  # restart/load page while on the ride
        for _ in range(3): self.arrive(agent,visit,self.now+15)
        self.assertEqual(self.wallet(agent)['balance'],24)
        ends=self.now+13+BOARD_SECONDS+RIDE_SECONDS
        self.store.economy_cycle(ends)
        self.store.economy_cycle(ends+1)
        self.arrive(agent,visit,ends+2)
        self.assertIsNone(self.wallet(agent)['visit'])
        with self.store.connect() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM coin_ledger WHERE agent_id=? AND kind='play'",(agent,)).fetchone()[0],1)
            self.assertEqual(db.execute('SELECT COUNT(*) FROM office_receipts WHERE visit_id=?',(visit,)).fetchone()[0],1)
            self.assertEqual(db.execute("SELECT SUM(amount) FROM business_ledger WHERE visit_id=?",(visit,)).fetchone()[0],3)
            self.assertEqual(db.execute('PRAGMA foreign_key_check').fetchall(),[])
        # Coins transfer to the shop/system; no minted coins from playing.
        cash=self.store.world_dashboard(self.owner,self.company)['cash']
        self.assertEqual(cash['issued'],30*len(self.agents))

    def test_fifo_four_seats_and_concurrent_arrival(self):
        visits=[self.invite(a) for a in self.agents[:6]]
        for i,(a,v) in enumerate(zip(self.agents,visits)): self.arrive(a,v,self.now+i)
        # Duplicate browser arrivals/worker ticks cannot sell a seat twice.
        with patch('ai_neo.office_economy.visits.time.time',return_value=self.now+100), ThreadPoolExecutor(max_workers=8) as pool:
            list(pool.map(lambda _: self.store.arrive_office_place(self.owner,self.company,self.agents[0],3,visits[0]),range(8)))
        for a,v in zip(self.agents[1:],visits[1:]): self.arrive(a,v,self.now+100)
        state=self.store.bumper_cars(self.owner,self.company,self.now+100)
        active=[r for r in state['rides'] if r['status']=='active']
        self.assertEqual({r['car'] for r in active},{0,1,2,3})
        self.assertEqual({r['agent_id'] for r in active},set(self.agents[:4]))
        self.assertEqual(self.wallet(self.agents[4])['balance'],30)
        self.store.economy_cycle(self.now+171)
        self.assertEqual(self.wallet(self.agents[4])['visit']['ride_status'],'active')
        self.assertEqual(self.wallet(self.agents[5])['balance'],30)

    def test_work_interrupts_and_releases_car_without_reward(self):
        with self.store.connect() as db:
            a=db.execute("SELECT id FROM agents WHERE company_id=? AND system_key='' ORDER BY rowid LIMIT 1",(self.company,)).fetchone()[0]
        v=self.invite(a)
        self.arrive(a,v,self.now);self.arrive(a,v,self.now+13)
        self.store.add_task(self.owner,self.company,a,'Viết kịch bản mới')
        self.assertIsNone(self.wallet(a)['visit'])
        self.store.economy_cycle(self.now+100)
        with self.store.connect() as db:
            self.assertEqual(db.execute('SELECT status FROM office_bumper_rides WHERE visit_id=?',(v,)).fetchone()[0],'cancelled')
            self.assertEqual(db.execute('SELECT COUNT(*) FROM office_receipts WHERE visit_id=?',(v,)).fetchone()[0],0)
        self.assertEqual((self.wallet(a)['balance'],self.wallet(a)['spirit']),(24,40))
        with self.assertRaises(ValueError): self.invite(a)

    def test_eligibility_owner_cancel_and_price_snapshot(self):
        a=self.agents[0]
        other=self.store.register('other@rides.test','a long test password')
        with self.assertRaises(NotFound): self.store.invite_bumper_car(other,self.company,a)
        with self.assertRaises(NotFound): self.store.leave_bumper_car(other,self.company,a)
        with self.store.connect() as db:
            db.execute('UPDATE agent_finances SET hunger=80 WHERE agent_id=?',(a,))
        with self.assertRaises(ValueError): self.invite(a)
        with self.store.connect() as db:
            db.execute('UPDATE agent_finances SET hunger=20,balance=0 WHERE agent_id=?',(a,))
        with self.assertRaises(ValueError): self.invite(a)
        with self.store.connect() as db:
            db.execute('UPDATE agent_finances SET balance=30,level=2 WHERE agent_id=?',(a,))
        v=self.invite(a)
        with self.store.connect() as db:
            db.execute('UPDATE office_menu SET price=20 WHERE company_id=? AND slot=4',(self.company,))
        self.arrive(a,v,self.now);self.arrive(a,v,self.now+13)
        self.assertEqual(self.wallet(a)['balance'],25) # quoted 6 - level 2 benefit
        self.store.leave_bumper_car(self.owner,self.company,a)
        self.assertIsNone(self.wallet(a)['visit'])

    def test_auto_play_offline_and_no_borrowing_for_tickets(self):
        a=self.agents[0]
        with self.store.connect() as db:
            db.execute('UPDATE agent_finances SET next_leisure_at=0 WHERE agent_id=?',(a,))
        # Leisure selection is probabilistic; choose the paid-play branch here.
        with patch('ai_neo.social_world.RNG.random', return_value=0):
            self.store.economy_cycle(self.now)
        self.assertEqual(self.wallet(a)['visit']['kind'],'play')
        self.store.economy_cycle(self.now+151)
        self.assertEqual(self.wallet(a)['visit']['ride_status'],'queued')
        self.store.economy_cycle(self.now+164)
        self.assertEqual(self.wallet(a)['balance'],24)
        self.store.economy_cycle(self.now+235)
        self.assertIsNone(self.wallet(a)['visit'])
        with self.store.connect() as db:
            db.execute('UPDATE agent_finances SET balance=0,next_leisure_at=0 WHERE agent_id=?',(a,))
        self.store.economy_cycle(self.now+300)
        self.assertIsNone(self.wallet(a)['visit'])
        self.assertEqual(self.wallet(a)['debt'],0)

    def test_legacy_waiting_visit_migrates_and_lost_funds_cancel(self):
        a,b=self.agents[:2]
        v=self.invite(a)
        with self.store.connect() as db:
            db.execute("UPDATE office_visits SET arrived_at=?,service_due_at=?,item_snapshot='{}' WHERE id=?", (self.now,self.now+12,v))
        self.arrive(a,v,self.now+13)
        self.arrive(a,v,self.now+14)
        self.assertEqual(self.wallet(a)['balance'],24)
        self.store.economy_cycle(self.now+84)
        self.assertIsNone(self.wallet(a)['visit'])
        v=self.invite(b);self.arrive(b,v,self.now)
        with self.store.connect() as db:
            db.execute('UPDATE agent_finances SET balance=0 WHERE agent_id=?',(b,))
        self.arrive(b,v,self.now+13)
        self.assertIsNone(self.wallet(b)['visit'])
        self.assertEqual(self.wallet(b)['balance'],0)
