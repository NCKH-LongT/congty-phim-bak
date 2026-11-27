"""Recurring office work and atomic scheduled task creation."""

from datetime import datetime
import re
import time
from uuid import uuid4
from ai_neo.social_world.common import VN
from ai_neo.social_world.common import next_occurrence


class SchedulesMixin:
    def ensure_world_defaults(self, now=None):
        now=int(time.time()) if now is None else now
        with self.connect() as connection:
            for row in connection.execute('SELECT id FROM companies').fetchall():
                self._ensure_businesses(connection,row['id'],now)
                connection.execute('''INSERT OR IGNORE INTO office_schedules
                    (id,company_id,title,kind,cadence,next_run,builtin_key) VALUES (?,?,?,'finance','daily',?,'daily-finance')''',
                    (str(uuid4()),row['id'],'Kiểm kê Liem Coin hằng ngày',next_occurrence('daily',1440,'09:00',now)))

    def save_schedule(self, owner_id, company_id, values, now=None):
        self.check_guardrail(owner_id, company_id, 'schedule', [values.get('title',''), values.get('brief','')])
        now=int(time.time()) if now is None else now
        title=values.get('title','').strip();brief=values.get('brief','').strip()
        kind=values.get('kind');cadence=values.get('cadence');agent_id=values.get('agent_id') or None
        interval=int(values.get('interval_minutes') or 60);local_time=values.get('local_time') or '09:00'
        if not 1<=len(title)<=180 or len(brief)>6000 or kind not in ('work','finance') or cadence not in ('daily','interval'):
            raise ValueError('Tên, loại việc hoặc lịch chưa hợp lệ.')
        if not 15<=interval<=43200 or not re.fullmatch(r'(?:[01]\d|2[0-3]):[0-5]\d',local_time):
            raise ValueError('Khoảng lặp từ 15 phút đến 30 ngày; giờ hằng ngày dạng HH:MM.')
        if kind=='work' and (not agent_id or not brief): raise ValueError('Chọn nhân viên và nội dung công việc định kỳ.')
        with self.connect() as connection:
            connection.execute('BEGIN IMMEDIATE')
            self._owned(connection,owner_id,company_id)
            if kind=='work':
                self._work_agent(connection,company_id,agent_id)
            else: agent_id=None
            schedule_id=values.get('id') or str(uuid4())
            existing=connection.execute('SELECT * FROM office_schedules WHERE id=? AND company_id=?',(schedule_id,company_id)).fetchone()
            if values.get('id') and not existing:
                from ai_neo.store import NotFound
                raise NotFound
            next_run=next_occurrence(cadence,interval,local_time,now)
            connection.execute('''INSERT INTO office_schedules(id,company_id,title,brief,kind,agent_id,cadence,interval_minutes,local_time,next_run)
                VALUES (?,?,?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET title=excluded.title,brief=excluded.brief,
                kind=excluded.kind,agent_id=excluded.agent_id,cadence=excluded.cadence,interval_minutes=excluded.interval_minutes,
                local_time=excluded.local_time,next_run=excluded.next_run''',
                (schedule_id,company_id,title,brief,kind,agent_id,cadence,interval,local_time,next_run))
        return schedule_id

    def toggle_schedule(self, owner_id, company_id, schedule_id, enabled, now=None):
        now=int(time.time()) if now is None else now
        with self.connect() as connection:
            connection.execute('BEGIN IMMEDIATE');self._owned(connection,owner_id,company_id)
            row=connection.execute('SELECT * FROM office_schedules WHERE id=? AND company_id=?',(schedule_id,company_id)).fetchone()
            if not row:
                from ai_neo.store import NotFound
                raise NotFound
            next_run=next_occurrence(row['cadence'],row['interval_minutes'],row['local_time'],now) if enabled else row['next_run']
            connection.execute('UPDATE office_schedules SET enabled=?,next_run=? WHERE id=?',(int(enabled),next_run,schedule_id))

    def scheduled_work_once(self, now=None):
        now=int(time.time()) if now is None else now
        with self.connect() as connection:
            connection.execute('BEGIN IMMEDIATE')
            row=connection.execute('SELECT * FROM office_schedules WHERE enabled=1 AND next_run<=? ORDER BY next_run LIMIT 1',(now,)).fetchone()
            if not row: return False
            # A late/restarted worker runs at most once. No backfill of paid jobs for every missed interval.
            connection.execute('UPDATE office_schedules SET next_run=? WHERE id=?',
                (next_occurrence(row['cadence'],row['interval_minutes'],row['local_time'],now),row['id']))
            if connection.execute('SELECT 1 FROM office_schedule_runs WHERE schedule_id=? AND due_at=?',(row['id'],row['next_run'])).fetchone(): return True
            task_id=None;status='reported';detail='Đã gửi kiểm kê xu vào Mailbox; không gọi model.'
            if row['kind']=='finance':
                cash=self._cash_report(connection,row['company_id'])
                self._mail(connection,row['company_id'],None,'finance',row['title'],
                    f"Đã phát hành {cash['issued']} xu; đang lưu thông {cash['circulating']}; trở về hệ thống {cash['returned']}. "
                    f"Dư nợ {cash['debt']} xu. Chênh lệch đối soát {cash['difference']} xu.",report={'type':'economy','cash':cash})
            else:
                agent=connection.execute('''SELECT a.status,m.modality FROM agents a JOIN roles r ON r.id=a.role_id
                    JOIN departments d ON d.id=r.department_id LEFT JOIN model_connections m ON m.id=d.model_id AND m.enabled=1
                    WHERE a.id=? AND a.company_id=?''',(row['agent_id'],row['company_id'])).fetchone()
                if not agent or agent['status']!='active': status,detail='skipped','Nhân viên đã nghỉ; chọn lại người phụ trách.'
                elif self._busy(connection,row['agent_id']): status,detail='skipped','Nhân viên đang có việc hoặc bản nháp chờ duyệt; không giao trùng.'
                elif agent['modality']!='text': status,detail='skipped','Phòng ban chưa có model văn bản phù hợp.'
                else:
                    task_id=str(uuid4());status='queued';detail='Đã giao việc; kết quả vẫn cần người dùng duyệt để nhận lương.'
                    stamp=datetime.fromtimestamp(now,VN).strftime('%d/%m %H:%M')
                    connection.execute('INSERT INTO tasks(id,company_id,agent_id,title,brief) VALUES (?,?,?,?,?)',
                        (task_id,row['company_id'],row['agent_id'],(row['title']+' · '+stamp)[:180],row['brief']))
                    connection.execute('INSERT INTO task_outputs(task_id) VALUES (?)',(task_id,))
                    self._sync_work_activity(connection,row['agent_id'])
            connection.execute('INSERT INTO office_schedule_runs VALUES (?,?,?,?,?,?,?)',
                (str(uuid4()),row['id'],row['next_run'],task_id,status,detail,now))
        return True
