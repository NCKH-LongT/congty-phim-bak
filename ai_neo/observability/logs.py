"""Read paginated work events under the owning company's access boundary."""

from datetime import date, datetime, timedelta, timezone
import os
from ai_neo.errors import NotFound
from .safety import safe_detail


STATUS_GROUPS = {
    'queued': ('queued', 'doing'),
    'running': ('running', 'polling'),
    'waiting': ('review', 'waiting_input', 'waiting_tool', 'waiting_model', 'blocked', 'blocked_budget',
                'waiting_connection', 'waiting_capability', 'waiting_project', 'waiting_review'),
    'done': ('done', 'succeeded', 'applied'),
    'error': ('error', 'uncertain', 'rejected'),
    'cancelled': ('cancelled',),
    'archived': ('archived', 'superseded', 'dismissed'),
}
GROUP_LABELS = {'queued': 'Chờ chạy', 'running': 'Đang chạy', 'waiting': 'Chờ xử lý / duyệt',
                'done': 'Hoàn thành', 'error': 'Lỗi / từ chối', 'cancelled': 'Đã hủy', 'archived': 'Phiên bản cũ'}
STATUS_LABELS = {
    'doing': 'Đã giao việc', 'queued': 'Đã xếp hàng', 'running': 'Đang thực hiện', 'polling': 'Đang tạo media',
    'review': 'Chờ duyệt', 'waiting_input': 'Chờ bổ sung đầu vào', 'waiting_tool': 'Chờ công cụ',
    'waiting_model': 'Chờ model', 'blocked': 'Chờ bước trước', 'blocked_budget': 'Chờ ngân sách',
    'waiting_connection': 'Chờ kết nối', 'waiting_capability': 'Thiếu công cụ / quyền',
    'waiting_project': 'Chờ dự án / đầu vào', 'waiting_review': 'Chờ duyệt / cấu hình',
    'done': 'Hoàn thành', 'succeeded': 'Đồng bộ thành công', 'error': 'Lỗi',
    'uncertain': 'Cần đối soát', 'rejected': 'Bị từ chối', 'cancelled': 'Đã hủy',
    'archived': 'Đã lưu trữ', 'superseded': 'Phiên bản cũ',
}
SOURCE_LABELS = {'workflow': 'Workflow', 'task': 'Việc văn phòng', 'film': 'Đồng bộ Film Studio', 'skill': 'Cải tiến skill'}
STATUS_LABELS.update(draft='Skill chờ duyệt', conflict='Skill cần hợp nhất', applied='Đã áp dụng skill',
                     dismissed='Đã đóng đề xuất', received='Đã nhận đề xuất')
STATUS_GROUPS['waiting'] += ('draft', 'conflict', 'received')
PAGE_SIZE = 50
VN = timezone(timedelta(hours=7))


def date_boundary(value, *, end=False):
    if not value:
        return None
    parsed = date.fromisoformat(value)
    if end:
        parsed += timedelta(days=1)
    return datetime.combine(parsed, datetime.min.time(), VN).astimezone(timezone.utc).strftime('%Y-%m-%d %H:%M:%S')


class WorkLogsMixin:
    @staticmethod
    def _cancellable_work(db, event):
        if event['status'] not in ('queued', 'doing'):
            return False
        if db.execute('''SELECT 1 FROM agent_work_events WHERE company_id=? AND source=?
            AND target_id=? AND id>? LIMIT 1''',
            (event['company_id'], event['source'], event['target_id'], event['id'])).fetchone():
            return False
        source, target, company = event['source'], event['target_id'], event['company_id']
        if source == 'workflow':
            return bool(db.execute('''SELECT 1 FROM workflow_jobs WHERE id=? AND company_id=? AND status='queued'
                AND NOT EXISTS (SELECT 1 FROM studio_requests WHERE job_id=workflow_jobs.id
                    AND revision=workflow_jobs.input_revision AND status IN ('running','uncertain'))
                AND NOT EXISTS (SELECT 1 FROM studio_film_operations WHERE job_id=workflow_jobs.id
                    AND revision=workflow_jobs.input_revision AND status IN
                    ('queued','running','polling','uncertain','waiting_connection','waiting_capability','waiting_project','waiting_review'))''',
                (target, company)).fetchone())
        if source == 'task':
            return bool(db.execute('''SELECT 1 FROM tasks t JOIN task_outputs o ON o.task_id=t.id
                WHERE t.id=? AND t.company_id=? AND t.status='doing' AND o.status='queued' ''',
                (target, company)).fetchone())
        if source == 'film':
            return bool(db.execute('''SELECT 1 FROM studio_film_operations WHERE id=? AND company_id=?
                AND status='queued' AND remote_job_id='' AND request_sent=0
                AND NOT EXISTS (SELECT 1 FROM studio_requests WHERE job_id=studio_film_operations.job_id
                    AND revision=studio_film_operations.revision AND status IN ('running','uncertain'))''',
                (target, company)).fetchone())
        if source == 'skill':
            return bool(db.execute("SELECT 1 FROM skill_improvements WHERE id=? AND company_id=? AND status='queued'",
                                   (target, company)).fetchone())
        return False

    def cancel_queued_work(self, owner_id, company_id, event_id):
        """Cancel only the current, unclaimed work item, serialized with worker claims."""
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            self._owned(db, owner_id, company_id)
            event = db.execute('SELECT * FROM agent_work_events WHERE id=? AND company_id=?',
                               (event_id, company_id)).fetchone()
            if not event:
                raise NotFound
            if not self._cancellable_work(db, event):
                raise ValueError('Công việc đã thay đổi hoặc đã được nhận chạy. Hãy tải lại nhật ký.')
            target = event['target_id']
            message = 'Đã hủy từ Nhật ký agent trước khi chạy.'
            if event['source'] == 'workflow':
                db.execute("UPDATE workflow_jobs SET status='cancelled',error_text=?,updated_at=CURRENT_TIMESTAMP WHERE id=?",
                           (message, target))
                self._sync_workflow_office(db, target)
            elif event['source'] == 'task':
                db.execute("UPDATE tasks SET status='cancelled' WHERE id=?", (target,))
                self._refund_hire(db, target)
                db.execute("UPDATE task_outputs SET status='cancelled',error_text=?,updated_at=CURRENT_TIMESTAMP WHERE task_id=?",
                           (message, target))
                self._sync_work_activity(db, event['agent_id'])
            elif event['source'] == 'film':
                op = db.execute('SELECT job_id,kind,revision FROM studio_film_operations WHERE id=?', (target,)).fetchone()
                db.execute("UPDATE studio_film_operations SET status='cancelled',error_text=?,updated_at=CURRENT_TIMESTAMP WHERE id=?",
                           (message, target))
                if op['kind'] == 'media' and op['job_id']:
                    db.execute("UPDATE workflow_jobs SET status='cancelled',error_text=?,updated_at=CURRENT_TIMESTAMP WHERE id=? AND input_revision=? AND status='waiting_tool'",
                               (message, op['job_id'], op['revision']))
                    self._sync_workflow_office(db, op['job_id'])
            else:
                db.execute("UPDATE skill_improvements SET status='cancelled',error_text=?,finished_at=CURRENT_TIMESTAMP WHERE id=?",
                           (message, target))

    def agent_work_logs(self, owner_id, company_id, *, agent='', source='', status='', start='', end='', page=1):
        with self.connect() as db:
            self._owned(db, owner_id, company_id)
            try:
                page = int(page)
                lower, upper = date_boundary(start), date_boundary(end, end=True)
                if not 1 <= page <= 10000 or (lower and upper and lower >= upper):
                    raise ValueError
            except (ValueError, OverflowError):
                raise ValueError('Ngày hoặc số trang chưa hợp lệ.') from None
            if source and source not in SOURCE_LABELS or status and status not in STATUS_GROUPS:
                raise ValueError('Bộ lọc nhật ký chưa hợp lệ.')
            clauses, args = ['e.company_id=?'], [company_id]
            for clause, value in (('e.agent_id=?', agent), ('e.source=?', source),
                                  ('e.created_at>=?', lower), ('e.created_at<?', upper)):
                if value:
                    clauses.append(clause)
                    args.append(value)
            if status:
                statuses = STATUS_GROUPS[status]
                clauses.append('e.status IN (' + ','.join('?' for _ in statuses) + ')')
                args.extend(statuses)
                if status == 'queued':
                    clauses.append('''NOT EXISTS (SELECT 1 FROM agent_work_events newer
                        WHERE newer.company_id=e.company_id AND newer.source=e.source
                        AND newer.target_id=e.target_id AND newer.id>e.id)''')
            where = ' AND '.join(clauses)
            counts = dict(db.execute(f'SELECT status,COUNT(*) FROM agent_work_events e WHERE {where} GROUP BY status', args))
            total = sum(counts.values())
            pages = max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)
            page = min(page, pages)
            events = [dict(row) for row in db.execute(f'''SELECT e.* FROM agent_work_events e
                WHERE {where} ORDER BY e.created_at DESC,e.id DESC LIMIT ? OFFSET ?''', (*args, PAGE_SIZE, (page - 1) * PAGE_SIZE))]
            agents = [dict(row) for row in db.execute('''SELECT id,name FROM agents WHERE company_id=?
                UNION SELECT agent_id,MAX(agent_name) FROM agent_work_events WHERE company_id=?
                AND agent_id IS NOT NULL AND agent_id NOT IN (SELECT id FROM agents WHERE company_id=?)
                GROUP BY agent_id ORDER BY name''', (company_id, company_id, company_id))]
            credentials = db.execute('SELECT access_token,refresh_token FROM film_connections WHERE company_id=?', (company_id,)).fetchone()
            secrets = list(credentials) if credentials else []
            for model in db.execute('SELECT api_key,secret_env FROM model_connections WHERE company_id=?', (company_id,)):
                secrets.extend((model['api_key'], os.environ.get(model['secret_env'], '')))
            for event in events:
                event['can_cancel'] = self._cancellable_work(db, event)
        base = f'/companies/{company_id}'
        for event in events:
            event['detail'] = safe_detail(event['detail'], secrets)
            event['title'] = safe_detail(event['title'], secrets)
            event['label'] = STATUS_LABELS.get(event['status'], event['status'])
            event['group'] = next((group for group, values in STATUS_GROUPS.items() if event['status'] in values), 'waiting')
            event['href'] = (f'{base}/workflow/jobs/{event["job_id"]}' if event['job_id'] else
                             f'{base}/tasks/{event["task_id"]}' if event['task_id'] else
                             f'{base}/skills' if event['source'] == 'skill' else f'{base}/studio')
            event['time_local'] = datetime.fromisoformat(event['created_at']).replace(tzinfo=timezone.utc).astimezone(VN).strftime('%d/%m/%Y %H:%M:%S')
        return dict(events=events, agents=agents, total=total, page=page, pages=pages,
                    counts={group: sum(counts.get(state, 0) for state in states) for group, states in STATUS_GROUPS.items()},
                    filters=dict(agent=agent, source=source, status=status, start=start, end=end))
