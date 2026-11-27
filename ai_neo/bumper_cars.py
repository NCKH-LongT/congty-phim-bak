"""Durable bumper-car tickets. Rendering never owns money or ride completion."""
import json
import time

CAPACITY = 4
BOARD_SECONDS = 10
RIDE_SECONDS = 60

SCHEMA = '''
CREATE TABLE IF NOT EXISTS office_bumper_rides (
 visit_id TEXT PRIMARY KEY REFERENCES office_visits(id) ON DELETE CASCADE,
 company_id TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
 car INTEGER CHECK(car BETWEEN 0 AND 3),
 status TEXT NOT NULL DEFAULT 'queued' CHECK(status IN ('queued','active','completed','cancelled')),
 queued_at INTEGER NOT NULL, starts_at INTEGER NOT NULL DEFAULT 0,
 ends_at INTEGER NOT NULL DEFAULT 0);
CREATE UNIQUE INDEX IF NOT EXISTS bumper_car_occupied
 ON office_bumper_rides(company_id,car) WHERE status='active';
CREATE INDEX IF NOT EXISTS bumper_queue ON office_bumper_rides(company_id,status,queued_at);
'''


class BumperCarsMixin:
    def bumper_cars(self, owner_id, company_id, now=None):
        now = int(time.time()) if now is None else now
        with self.connect() as connection:
            self._owned(connection, owner_id, company_id)
            menu = self._menu(connection, company_id, now)
            rides = [dict(row) for row in connection.execute('''
                SELECT v.id AS visit_id,v.agent_id,a.name,v.arrived_at,r.car,
                  COALESCE(r.status,'traveling') AS status,r.starts_at,r.ends_at
                FROM office_visits v JOIN agents a ON a.id=v.agent_id
                LEFT JOIN office_bumper_rides r ON r.visit_id=v.id
                WHERE v.company_id=? AND v.kind='play' AND v.status='traveling'
                ORDER BY CASE WHEN v.arrived_at>0 THEN 0 ELSE 1 END,v.arrived_at,v.rowid''', (company_id,))]
            return dict(capacity=CAPACITY, boarding_seconds=BOARD_SECONDS, duration=RIDE_SECONDS,
                        server_time=now, price=next(item['sale_price'] for item in menu if item['slot'] == 4),
                        rides=rides)

    def invite_bumper_car(self, owner_id, company_id, agent_id):
        from .store import NotFound
        now = int(time.time())
        with self.connect() as connection:
            connection.execute('BEGIN IMMEDIATE')
            self._owned(connection, owner_id, company_id)
            row = connection.execute("SELECT * FROM agents WHERE id=? AND company_id=? AND status='active'",
                                     (agent_id, company_id)).fetchone()
            if not row:
                raise NotFound
            if self._presence_busy(connection, agent_id):
                raise ValueError('Nhân viên đang có công việc; hãy đợi họ bàn giao xong.')
            existing = connection.execute("SELECT id,kind FROM office_visits WHERE agent_id=? AND status='traveling'",
                                          (agent_id,)).fetchone()
            if existing:
                if existing['kind'] == 'play':
                    return existing['id']
                raise ValueError('Nhân viên đang đi ăn hoặc tới ngân hàng. Hãy đợi họ xong lượt.')
            wallet = self._wallet(connection, agent_id, company_id)
            item = self._quote_item(connection, company_id, 4, wallet, now)
            if wallet['hunger'] >= 75:
                raise ValueError('Nhân viên đang đói; cần ăn trước khi chơi.')
            if wallet['balance'] < item['charged_price']:
                raise ValueError(f"Cần {item['charged_price']} xu mua vé. Nhân viên cần kiếm xu từ công việc đã duyệt.")
            return self._plan_visit(connection, row, 'play', 4, 0, now)

    def leave_bumper_car(self, owner_id, company_id, agent_id):
        from .store import NotFound
        with self.connect() as connection:
            connection.execute('BEGIN IMMEDIATE')
            self._owned(connection, owner_id, company_id)
            if not connection.execute('SELECT 1 FROM agents WHERE id=? AND company_id=?', (agent_id,company_id)).fetchone():
                raise NotFound
            self._cancel_bumper_car(connection, agent_id)
            connection.execute("UPDATE office_visits SET status='cancelled' WHERE agent_id=? AND kind='play' AND status='traveling'", (agent_id,))
            connection.execute("UPDATE agents SET npc_place=NULL,npc_activity='Trở về bàn để trao đổi công việc',npc_speech='' WHERE id=?", (agent_id,))

    @staticmethod
    def _cancel_bumper_car(connection, agent_id):
        connection.execute("""UPDATE office_bumper_rides SET status='cancelled'
            WHERE status IN ('queued','active') AND visit_id IN
              (SELECT id FROM office_visits WHERE agent_id=?)""", (agent_id,))

    def _tick_bumper_cars(self, connection, now):
        # Complete occupied cars first, even with a long queue or no browser open.
        for ride in connection.execute("SELECT r.*,v.agent_id,v.status AS visit_status FROM office_bumper_rides r JOIN office_visits v ON v.id=r.visit_id WHERE r.status IN ('active','queued')").fetchall():
            agent = connection.execute('SELECT status,npc_activity FROM agents WHERE id=?', (ride['agent_id'],)).fetchone()
            if ride['visit_status'] != 'traveling' or not agent or agent['status'] != 'active' or self._presence_busy(connection,ride['agent_id']):
                self._cancel_bumper_car(connection, ride['agent_id'])
                connection.execute("UPDATE office_visits SET status='cancelled' WHERE id=?", (ride['visit_id'],))
            elif ride['status'] == 'active' and ride['ends_at'] <= now:
                visit = connection.execute('SELECT * FROM office_visits WHERE id=?', (ride['visit_id'],)).fetchone()
                row = connection.execute('SELECT * FROM agents WHERE id=?', (ride['agent_id'],)).fetchone()
                wallet = self._wallet(connection, row['id'],row['company_id'])
                item = json.loads(visit['item_snapshot'])
                first, reply = self._settle_shop(connection,visit,row,wallet,item,now,paid=True)
                lines = self._visit_lines(connection,visit,row,first,reply,now,':finish')
                connection.execute("UPDATE office_bumper_rides SET status='completed' WHERE visit_id=?", (visit['id'],))
                connection.execute("UPDATE office_visits SET status='completed',due_at=?,lines_json=? WHERE id=?", (now,json.dumps(lines,ensure_ascii=False),visit['id']))
                connection.execute("UPDATE agents SET npc_place=NULL,npc_activity='Vừa chơi xe điện đụng · trở về bàn',npc_speech='',npc_next_at=? WHERE id=?", (now+45,row['id']))
                connection.execute('UPDATE agent_finances SET next_leisure_at=? WHERE agent_id=?', (now+120,row['id']))
                self._refresh_mood(connection,row['id'])
            elif ride['status'] == 'active' and ride['starts_at'] <= now and agent['npc_activity'] == 'Đang lên xe điện đụng':
                connection.execute("UPDATE agents SET npc_activity='Đang chơi xe điện đụng' WHERE id=?", (ride['agent_id'],))

    def _advance_bumper_visit(self, connection, visit, row, wallet, item, now):
        ride = connection.execute('SELECT * FROM office_bumper_rides WHERE visit_id=?', (visit['id'],)).fetchone()
        if ride and ride['status'] == 'active':
            return json.loads(visit['lines_json'])
        # Visits already waiting at the old arcade migrate without a second ticket.
        if not ride:
            connection.execute('INSERT INTO office_bumper_rides(visit_id,company_id,queued_at) VALUES (?,?,?)',
                               (visit['id'],row['company_id'],visit['arrived_at'] or now))
        if not json.loads(visit['item_snapshot']):
            connection.execute('UPDATE office_visits SET item_snapshot=? WHERE id=?', (json.dumps(item,ensure_ascii=False),visit['id']))
        if not visit['arrived_at']:
            lines = self._queue_service(connection,visit,row,item,now)
            return lines
        if now < visit['service_due_at']:
            return json.loads(visit['lines_json'])
        # FIFO by arrival. BEGIN IMMEDIATE and the unique seat index protect multiple workers/tabs.
        first = connection.execute("SELECT visit_id FROM office_bumper_rides WHERE company_id=? AND status='queued' ORDER BY queued_at,rowid LIMIT 1", (row['company_id'],)).fetchone()
        occupied = {r[0] for r in connection.execute("SELECT car FROM office_bumper_rides WHERE company_id=? AND status='active'", (row['company_id'],))}
        free = next((car for car in range(CAPACITY) if car not in occupied),None)
        if free is None or first and first['visit_id'] != visit['id']:
            connection.execute('UPDATE office_visits SET service_due_at=? WHERE id=?', (now+5,visit['id']))
            connection.execute("UPDATE agents SET npc_activity='Xếp hàng chờ xe điện đụng trống',npc_speech='' WHERE id=?", (row['id'],))
            return json.loads(visit['lines_json'])
        if wallet['balance'] < item['charged_price']:
            self._cancel_bumper_car(connection,row['id'])
            connection.execute("UPDATE office_visits SET status='cancelled' WHERE id=?", (visit['id'],))
            connection.execute("UPDATE agents SET npc_place=NULL,npc_activity='Chưa đủ xu mua vé · trở về tìm việc' WHERE id=?", (row['id'],))
            return []
        starts, ends = now+BOARD_SECONDS, now+BOARD_SECONDS+RIDE_SECONDS
        self._pay_shop_visit(connection,visit,row,item,now)
        connection.execute("UPDATE office_bumper_rides SET status='active',car=?,starts_at=?,ends_at=? WHERE visit_id=?", (free,starts,ends,visit['id']))
        # service_due_at retains boarding time for accurate queue waiting/feedback.
        connection.execute('UPDATE office_visits SET service_due_at=?,due_at=? WHERE id=?', (now,ends,visit['id']))
        connection.execute("UPDATE agents SET npc_activity='Đang lên xe điện đụng',npc_speech='',npc_next_at=? WHERE id=?", (ends+30,row['id']))
        connection.execute('UPDATE agent_finances SET next_leisure_at=? WHERE agent_id=?', (ends+120,row['id']))
        lines = self._visit_lines(connection,visit,row,'Mình lấy xe này nhé, chạy một vòng cho tỉnh người!',
                                 f"Mời bạn lên xe số {free+1}, vé {item['charged_price']} xu. Thắt dây nhé, mình bắt đầu sau {BOARD_SECONDS} giây!",now,':board')
        connection.execute('UPDATE office_visits SET lines_json=? WHERE id=?', (json.dumps(lines,ensure_ascii=False),visit['id']))
        return lines
