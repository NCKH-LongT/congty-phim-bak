"""Manager requests and deliberate, idempotent project recovery."""

from ai_neo.errors import NotFound


class FilmProjectsMixin:
    def _film_request_missing_project(self, connection, plan_id):
        plan = connection.execute('SELECT * FROM studio_plans WHERE id=?', (plan_id,)).fetchone()
        if plan['film_project_id'] or not plan['film_sync_enabled']:
            return
        payload = {key: plan[key] for key in ('title', 'brief', 'episode', 'shot_group', 'shot')}
        self._film_enqueue(connection, plan, 'create_project', payload)
        op = connection.execute("SELECT * FROM studio_film_operations WHERE plan_id=? AND kind='create_project'", (plan_id,)).fetchone()
        # `error` means no write began; uncertain writes require the explicit button.
        # Keep the existing delay and cap automatic recovery to avoid a retry loop.
        if op['status'] == 'error' and op['attempts'] < 3:
            connection.execute("UPDATE studio_film_operations SET status='queued' WHERE id=?", (op['id'],))
            self._film_report(connection, dict(op) | {'title': plan['title']}, op, 'queued',
                'Quản lý sẽ thử lại kết nối trước khi tạo dự án. Lượt trước chưa gửi thao tác tạo; giữ nguyên mã yêu cầu.')
        elif not op['mail_id']:
            self._film_report(connection, dict(op) | {'title': plan['title']}, op, op['status'],
                'Nhân viên chưa có dự án Film Studio. Đã giao quản lý tạo/liên kết dự án cho kế hoạch; '
                'worker sẽ xử lý sau khi kết nối hợp lệ.')

    def request_film_project(self, owner_id, company_id, plan_id):
        """Repeat only project creation with the ORIGINAL idempotency key and payload.

        Existing bindings are checked read-only. Media calls are never replayed here.
        """
        with self.connect() as c:
            c.execute('BEGIN IMMEDIATE')
            self._owned(c, owner_id, company_id)
            plan = c.execute('SELECT * FROM studio_plans WHERE id=? AND company_id=?', (plan_id, company_id)).fetchone()
            if not plan:
                raise NotFound
            if plan['cancelled_at']:
                raise ValueError('Kế hoạch đã hủy. Tạo kế hoạch mới để tiếp tục.')
            c.execute('UPDATE studio_plans SET film_sync_enabled=1 WHERE id=?', (plan_id,))
            self._film_plan_changed(c, plan_id)
            if plan['film_project_id']:
                kind = 'check_project'
                self._film_enqueue(c, plan, kind, {'projectId': plan['film_project_id']})
                op = c.execute('''SELECT * FROM studio_film_operations WHERE plan_id=? AND kind=? AND revision=?''',
                               (plan_id, kind, plan['revision'])).fetchone()
            else:
                kind = 'create_project'
                op = c.execute('SELECT * FROM studio_film_operations WHERE plan_id=? AND kind=?', (plan_id, kind)).fetchone()
            if op['status'] == 'running':
                return
            c.execute("""UPDATE studio_film_operations SET status='queued',next_at=0,error_text='',
                         updated_at=CURRENT_TIMESTAMP WHERE id=?""", (op['id'],))
            self._film_report(c, dict(op) | {'title': plan['title']}, op, 'queued',
                'Quản lý đang kiểm tra liên kết dự án đã có.' if kind == 'check_project' else
                'Quản lý sẽ tạo/liên kết lại bằng cùng mã yêu cầu và nội dung ban đầu, để Film Studio trả dự án cũ nếu đã tạo.')
