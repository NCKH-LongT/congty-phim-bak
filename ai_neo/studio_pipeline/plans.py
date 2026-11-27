"""Film plans, budgets, policies and revisions."""

import json
from contextlib import nullcontext
from urllib.parse import urlsplit
from ai_neo.model_pricing import text_cost
from ai_neo.studio_pipeline.contracts import NODES, NODE_MAP, CATEGORIES, uid, normalize_budgets
from ai_neo.studio_pipeline.attempts import attempt_number, unlimited_attempts, SELF_SERVICE_ATTEMPTS


class StudioPlansMixin:
    def cancel_studio_plan(self, owner_id, company_id, plan_id, revision, *, connection=None):
        """Stop pending local work and retain all completed records and external projects."""
        own_transaction = connection is None
        with self.connect() if own_transaction else nullcontext(connection) as connection:
            if own_transaction:
                connection.execute('BEGIN IMMEDIATE')
            self._owned(connection, owner_id, company_id)
            plan = connection.execute('SELECT * FROM studio_plans WHERE id=? AND company_id=?', (plan_id, company_id)).fetchone()
            if not plan or plan['revision'] != revision or plan['cancelled_at']:
                raise ValueError('Kế hoạch đã thay đổi hoặc đã hủy. Tải lại trang.')
            self._film_assert_idle(connection, plan_id)
            if connection.execute("SELECT 1 FROM workflow_jobs WHERE plan_id=? AND status='running'", (plan_id,)).fetchone() or connection.execute('''SELECT 1 FROM studio_requests r JOIN workflow_jobs j ON j.id=r.job_id
                WHERE j.plan_id=? AND r.status IN ('running','uncertain')''', (plan_id,)).fetchone():
                raise ValueError('Có lượt đang chạy hoặc chưa rõ kết quả; chờ hoặc đối soát trước khi hủy.')
            if connection.execute("""SELECT 1 FROM studio_film_operations WHERE plan_id=? AND request_sent=1
                AND status NOT IN ('succeeded','superseded','cancelled')""", (plan_id,)).fetchone():
                raise ValueError('Có yêu cầu Film Studio đã gửi nhưng chưa hoàn tất; cần đối soát trước khi hủy.')
            connection.execute("UPDATE studio_plans SET cancelled_at=CURRENT_TIMESTAMP,film_sync_enabled=0,revision=revision+1 WHERE id=?", (plan_id,))
            connection.execute("""UPDATE studio_film_operations SET status='superseded',error_text='Kế hoạch đã hủy'
                WHERE plan_id=? AND status IN ('queued','waiting_review','waiting_connection','waiting_project','waiting_capability') AND remote_job_id=''""", (plan_id,))
            connection.execute("""UPDATE studio_requests SET recovery_state='cancelled',retry_at=''
                WHERE job_id IN (SELECT id FROM workflow_jobs WHERE plan_id=?) AND recovery_state='scheduled'""", (plan_id,))
            connection.execute("""UPDATE studio_input_reviews SET status='rejected',decided_by=?,
                decision_note='Kế hoạch đã hủy.',decided_at=CURRENT_TIMESTAMP WHERE status='pending'
                AND job_id IN (SELECT id FROM workflow_jobs WHERE plan_id=?)""", (owner_id, plan_id))
            connection.execute("""UPDATE workflow_jobs SET status='cancelled',budget_block_reason='',
                error_text='Kế hoạch đã hủy.',updated_at=CURRENT_TIMESTAMP WHERE plan_id=? AND status NOT IN ('done','archived')""", (plan_id,))
            self._sync_studio_office(connection, plan_id)

    def cancel_studio_job(self, owner_id, company_id, job_id, revision, *, connection=None):
        own_transaction = connection is None
        with self.connect() if own_transaction else nullcontext(connection) as connection:
            if own_transaction:
                connection.execute('BEGIN IMMEDIATE')
            self._owned(connection, owner_id, company_id)
            job = connection.execute('SELECT * FROM workflow_jobs WHERE id=? AND company_id=? AND plan_id IS NOT NULL', (job_id, company_id)).fetchone()
            if not job or job['input_revision'] != revision:
                raise ValueError('Công việc hoặc phiên bản đã thay đổi. Tải lại trang.')
            if job['status'] in ('running', 'done', 'archived', 'cancelled'):
                raise ValueError('Không thể hủy bước đang chạy hoặc đã hoàn tất.')
            self._film_assert_idle(connection, job['plan_id'])
            if connection.execute("SELECT 1 FROM studio_requests WHERE job_id=? AND status IN ('running','uncertain')", (job_id,)).fetchone():
                raise ValueError('Lượt gọi đang chạy hoặc chưa rõ kết quả; cần chờ hoặc đối soát.')
            if connection.execute("""SELECT 1 FROM studio_film_operations WHERE job_id=? AND request_sent=1
                AND status NOT IN ('succeeded','superseded','cancelled')""", (job_id,)).fetchone():
                raise ValueError('Yêu cầu Film Studio đã gửi nhưng chưa hoàn tất; cần đối soát trước khi hủy.')
            connection.execute("""UPDATE studio_film_operations SET status='superseded',error_text='Bước đã hủy'
                WHERE job_id=? AND status IN ('queued','waiting_review','waiting_connection','waiting_project','waiting_capability') AND remote_job_id=''""", (job_id,))
            connection.execute("UPDATE studio_requests SET recovery_state='cancelled',retry_at='' WHERE job_id=? AND recovery_state='scheduled'", (job_id,))
            connection.execute("""UPDATE studio_input_reviews SET status='rejected',decided_by=?,
                decision_note='Công việc đã hủy.',decided_at=CURRENT_TIMESTAMP WHERE job_id=? AND status='pending'""", (owner_id, job_id))
            connection.execute("""UPDATE workflow_jobs SET status='cancelled',budget_block_reason='',
                error_text='Chủ studio đã hủy bước. Có thể tạo phiên bản mới để làm lại.',updated_at=CURRENT_TIMESTAMP WHERE id=?""", (job_id,))
            self._sync_studio_office(connection, job['plan_id'])

    def create_studio_plan(self, owner_id, company_id, title, brief, project_id='', episode='', shot_group='', shot='', budgets=None, max_attempts=2, *, film_sync=True):
        from ai_neo.film_mcp.config import legacy_film_enabled
        if not legacy_film_enabled():
            raise ValueError('Kế hoạch Film Studio cũ đã ngừng nhận việc; hãy tạo run trong Dựng phim trực tiếp.')
        film_sync = bool(film_sync)
        budgets = normalize_budgets(budgets)
        if not title.strip() or not brief.strip() or len(title) > 180 or len(brief) > 12000:
            raise ValueError('Tên và brief không hợp lệ.')
        if any(len(value) > 100 for value in (project_id, episode, shot_group, shot)):
            raise ValueError('Phạm vi tối đa 100 ký tự.')
        if shot and not episode or shot_group and not episode:
            raise ValueError('Chọn tập trước khi đặt nhóm shot hoặc shot.')
        if not 1 <= max_attempts <= 10 or set(budgets) != set(CATEGORIES):
            raise ValueError('Số lần thử hoặc các mục ngân sách không hợp lệ.')
        plan_id = uid()
        project_id = project_id.strip() or plan_id  # stable local project, never invented external project ID
        with self.connect() as connection:
            connection.execute('BEGIN IMMEDIATE')
            self._owned(connection, owner_id, company_id)
            self._require_workflow(connection, company_id, 'film')
            steps = {row['studio_key']: row for row in connection.execute("SELECT * FROM workflow_steps WHERE company_id=? AND studio_key<>''", (company_id,))}
            if set(steps) != set(NODE_MAP):
                raise ValueError('Hãy áp dụng đội 11 nhân sự trước.')
            existing = connection.execute('SELECT budgets FROM studio_plans WHERE company_id=? AND project_id=? LIMIT 1', (company_id, project_id)).fetchone()
            if existing:
                shared = json.loads(existing['budgets'])
                if any(value is not None for value in budgets.values()) and budgets != shared:
                    raise ValueError('Dự án đã có hạn mức dùng chung. Để trống toàn bộ để kế thừa hoặc chỉnh tại kế hoạch hiện có.')
                budgets = shared
            connection.execute('INSERT INTO studio_plans(id,company_id,project_id,title,brief,episode,shot_group,shot,budgets,max_attempts) VALUES (?,?,?,?,?,?,?,?,?,?)',
                               (plan_id, company_id, project_id, title.strip(), brief.strip(), episode, shot_group, shot, json.dumps(budgets), max_attempts))
            job_ids = {key: uid() for key in NODE_MAP}
            from ai_neo.iso.runtime import pin
            graph = pin(connection, company_id, plan_id)
            for key, name, person, mode, dependencies, evidence in NODES:
                agent = connection.execute("SELECT id FROM agents WHERE company_id=? AND studio_key=? AND status='active'", (company_id, person)).fetchone()
                connection.execute('''INSERT INTO workflow_jobs(id,company_id,title,brief,project_id,step_id,agent_id,status,plan_id,node_key)
                    VALUES (?,?,?,?,?,?,?,?,?,?)''', (job_ids[key], company_id, title + ' · ' + person, brief, project_id,
                    steps[key]['id'], agent['id'] if agent and not graph else None,
                    'blocked' if graph or dependencies else 'queued', plan_id, key))
            for key, _, _, _, dependencies, _ in NODES:
                if graph:
                    dependencies = graph[key]['all_of']
                connection.executemany('INSERT INTO studio_dependencies VALUES (?,?)', [(job_ids[key], job_ids[parent]) for parent in dependencies])
            connection.execute('UPDATE studio_plans SET film_sync_enabled=? WHERE id=?', (int(film_sync), plan_id))
            self._film_plan_changed(connection, plan_id)
            self._sync_studio_office(connection, plan_id)
        return plan_id

    def edit_studio_plan(self, owner_id, company_id, plan_id, title, brief, episode='', shot_group='', shot='', revision=None, restart=False):
        self.check_guardrail(owner_id, company_id, 'edit_film_plan', [title, brief])
        title, brief = title.strip(), brief.strip()
        episode, shot_group, shot = episode.strip(), shot_group.strip(), shot.strip()
        if not 1 <= len(title) <= 180 or not 1 <= len(brief) <= 12000 or any(len(v) > 100 for v in (episode, shot_group, shot)):
            raise ValueError('Tên phim, brief hoặc phạm vi chưa hợp lệ.')
        if (shot or shot_group) and not episode:
            raise ValueError('Nhóm/shot cần mã tập.')
        with self.connect() as connection:
            connection.execute('BEGIN IMMEDIATE')
            self._owned(connection, owner_id, company_id)
            self._require_workflow(connection, company_id, 'film')
            plan = connection.execute('SELECT * FROM studio_plans WHERE id=? AND company_id=?', (plan_id, company_id)).fetchone()
            if not plan:
                from ai_neo.store import NotFound
                raise NotFound
            if plan['cancelled_at']:
                raise ValueError('Kế hoạch đã hủy. Tạo kế hoạch mới để tiếp tục.')
            if revision is not None and revision != plan['revision']:
                raise ValueError('Kế hoạch đã được sửa ở nơi khác. Tải lại trang trước khi lưu.')
            changed = (brief, episode, shot_group, shot) != (plan['brief'], plan['episode'], plan['shot_group'], plan['shot'])
            if changed:
                self._film_assert_idle(connection, plan_id)
                if connection.execute("SELECT 1 FROM workflow_jobs WHERE plan_id=? AND status='running'", (plan_id,)).fetchone() or connection.execute("""SELECT 1 FROM studio_requests r JOIN workflow_jobs j ON j.id=r.job_id
                    WHERE j.plan_id=? AND r.status IN ('running','uncertain')""", (plan_id,)).fetchone():
                    raise ValueError('Chờ lượt đang chạy hoặc đối soát lượt chưa rõ kết quả trước khi đổi brief/phạm vi.')
                if not restart and connection.execute('SELECT 1 FROM workflow_runs r JOIN workflow_jobs j ON j.id=r.job_id WHERE j.plan_id=?', (plan_id,)).fetchone():
                    raise ValueError('Đổi brief/phạm vi cần đánh dấu tạo phiên bản mới cho 11 bước. Kết quả cũ được giữ trong lịch sử.')
                connection.execute("""UPDATE workflow_runs SET review_decision='superseded' WHERE job_id IN
                    (SELECT id FROM workflow_jobs WHERE plan_id=?) AND review_decision IN ('approved','auto_passed','pending','prepared','needs_input','answered')""", (plan_id,))
                connection.execute("""UPDATE workflow_jobs SET input_revision=input_revision+1,
                    status=CASE WHEN node_key='brief' THEN 'queued' ELSE 'blocked' END,result_text='',review_snapshot='',
                    error_text='',budget_block_reason='',discord_notified=0 WHERE plan_id=?""", (plan_id,))
            connection.execute('UPDATE studio_plans SET title=?,brief=?,episode=?,shot_group=?,shot=?,revision=revision+1 WHERE id=?',
                               (title, brief, episode, shot_group, shot, plan_id))
            for key, _, person, *_ in NODES:
                connection.execute('UPDATE workflow_jobs SET title=?,brief=?,updated_at=CURRENT_TIMESTAMP WHERE plan_id=? AND node_key=?',
                                   (title + ' · ' + person, brief, plan_id, key))
            if changed:
                for row in connection.execute('SELECT DISTINCT agent_id FROM workflow_jobs WHERE plan_id=?', (plan_id,)):
                    self._sync_work_activity(connection, row['agent_id'])
            self._sync_studio_office(connection, plan_id)
            self._film_plan_changed(connection, plan_id)

    def studio_budget_estimate(self, owner_id, company_id):
        """Token reserve based on configured prices; media figures are editable planning assumptions."""
        with self.connect() as connection:
            self._owned(connection, owner_id, company_id)
            rows = connection.execute("""SELECT a.name,m.base_url,m.pricing_confirmed,m.output_token_limit,
                m.input_cost_per_million,m.output_cost_per_million,m.model_name,m.pricing_source,m.pricing_checked_at
                FROM agents a JOIN roles r ON r.id=a.role_id JOIN departments d ON d.id=r.department_id
                LEFT JOIN model_connections m ON m.id=d.model_id
                WHERE a.company_id=? AND a.studio_key<>'' AND a.status='active'
                AND EXISTS(SELECT 1 FROM workflow_steps w WHERE w.company_id=a.company_id
                           AND w.role_id=a.role_id AND w.studio_key<>'')""", (company_id,)).fetchall()
        total_text_cost, unknown = 0, []
        for row in rows:
            local = urlsplit(row['base_url'] or '').hostname in ('localhost','127.0.0.1','ollama','host.docker.internal')
            if not row['base_url'] or not (local or row['pricing_confirmed'] or row['input_cost_per_million'] or row['output_cost_per_million']):
                unknown.append(row['name'])
            total_text_cost += text_cost(row, 80000, row['output_token_limit'] or 4096)
        return {'text_per_attempt': round(total_text_cost, 6), 'unknown': unknown,
                'image_per_image': self.image_price()['unit_usd']/1000000}

    def set_studio_policy(self, owner_id, company_id, project_id, mode, episode='', shot_group='', shot=''):
        if mode not in ('manual', 'auto', 'inherit') or not project_id.strip():
            raise ValueError('Chọn dự án và chế độ duyệt.')
        if shot and not episode or shot_group and not episode:
            raise ValueError('Cấu hình nhóm/shot cần mã tập.')
        with self.connect() as connection:
            connection.execute('BEGIN IMMEDIATE')
            self._owned(connection, owner_id, company_id)
            if not connection.execute('SELECT 1 FROM studio_plans WHERE company_id=? AND project_id=?', (company_id, project_id)).fetchone():
                raise ValueError('Dự án không thuộc công ty.')
            connection.execute('DELETE FROM studio_review_policies WHERE company_id=? AND project_id=? AND episode=? AND shot_group=? AND shot=?',
                               (company_id, project_id, episode, shot_group, shot))
            if mode != 'inherit':
                connection.execute('INSERT INTO studio_review_policies VALUES (?,?,?,?,?,?)', (company_id, project_id, episode, shot_group, shot, mode))

    def set_future_project_review(self, owner_id, company_id, job_id, revision, mode):
        """Change the project default for future work without deciding current drafts."""
        import json
        from ai_neo.film_sync.character_store import DEFAULT_CRITERIA, policy as character_policy
        if mode not in ('manual', 'auto', 'inherit'):
            raise ValueError('Chọn chế độ duyệt hợp lệ.')
        with self.connect() as c:
            c.execute('BEGIN IMMEDIATE')
            self._owned(c, owner_id, company_id)
            job = c.execute('SELECT * FROM workflow_jobs WHERE id=? AND company_id=? AND plan_id IS NOT NULL',
                            (job_id, company_id)).fetchone()
            if not job or job['input_revision'] != revision:
                raise ValueError('Công việc hoặc phiên bản đã thay đổi. Tải lại trước khi lưu.')
            plan = c.execute('SELECT project_id FROM studio_plans WHERE id=? AND company_id=?',
                             (job['plan_id'], company_id)).fetchone()
            if not plan:
                raise ValueError('Không tìm thấy dự án của công việc.')
            active = c.execute('''SELECT o.id AS operation_id,o.payload,j.* FROM studio_film_operations o
                JOIN workflow_jobs j ON j.id=o.job_id JOIN studio_plans p ON p.id=j.plan_id
                WHERE p.company_id=? AND p.project_id=? AND o.kind='media' AND o.revision=j.input_revision
                AND o.status NOT IN ('succeeded','superseded','cancelled') AND j.status NOT IN ('done','rejected','archived','cancelled')''',
                (company_id, plan['project_id'])).fetchall()
            for current in active:
                previous = self._workflow_review_mode(c, current)
                reviewer = 'manager' if previous == 'auto' else 'user'
                if current['node_key'] == 'characters':
                    reviewer = character_policy(c, current['id'])['reviewer']
                    c.execute('INSERT OR IGNORE INTO studio_character_policy(job_id,reviewer,criteria,max_revisions) VALUES(?,?,?,1)',
                              (current['id'], reviewer, DEFAULT_CRITERIA))
                if current['node_key'] == 'environment':
                    c.execute("UPDATE studio_catalog_drafts SET reviewer=? WHERE op_id=? AND reviewer='inherit' AND state IN ('prepared','review','needs_user')",
                              (reviewer, current['operation_id']))
                    payload = json.loads(current['payload'])
                    payload.setdefault('packet', {}).setdefault('catalog_review_frozen', reviewer)
                    c.execute('UPDATE studio_film_operations SET payload=? WHERE id=?',
                              (json.dumps(payload, ensure_ascii=False), current['operation_id']))
            c.execute("DELETE FROM studio_review_policies WHERE company_id=? AND project_id=? AND episode='' AND shot_group='' AND shot=''",
                      (company_id, plan['project_id']))
            if mode != 'inherit':
                c.execute('INSERT INTO studio_review_policies VALUES (?,?,?,?,?,?)', (company_id, plan['project_id'], '', '', '', mode))
            c.execute('DELETE FROM studio_auto_media_review WHERE company_id=? AND project_id=?', (company_id,plan['project_id']))
            if mode == 'auto':
                c.execute('INSERT INTO studio_auto_media_review(company_id,project_id) VALUES (?,?)', (company_id,plan['project_id']))

    def studio_review_mode(self, connection, job):
        plan = connection.execute('SELECT * FROM studio_plans WHERE id=?', (job['plan_id'],)).fetchone()
        rows = connection.execute('''SELECT * FROM studio_review_policies WHERE company_id=? AND project_id=?
            AND (episode='' OR episode=?) AND (shot_group='' OR shot_group=?) AND (shot='' OR shot=?)
            ORDER BY (shot<>'') DESC,(shot_group<>'') DESC,(episode<>'') DESC LIMIT 1''',
            (job['company_id'], plan['project_id'], plan['episode'], plan['shot_group'], plan['shot'])).fetchone()
        return rows['mode'] if rows else NODE_MAP[job['node_key']][3]

    def advance_studio(self, connection, job):
        self._film_output_ready(connection, job)
        connection.execute("UPDATE workflow_jobs SET status='done',error_text='',updated_at=CURRENT_TIMESTAMP WHERE id=?", (job['id'],))
        if connection.execute("SELECT 1 FROM iso_plan_runs WHERE plan_id=?", (job['plan_id'],)).fetchone():
            self._sync_studio_office(connection, job['plan_id'])
            return
        connection.execute('''UPDATE workflow_jobs SET status='queued',error_text='',updated_at=CURRENT_TIMESTAMP
            WHERE plan_id=? AND status='blocked' AND NOT EXISTS (
              SELECT 1 FROM studio_dependencies d JOIN workflow_jobs parent ON parent.id=d.requires_id
              WHERE d.job_id=workflow_jobs.id AND parent.status<>'done')''', (job['plan_id'],))
        self._sync_studio_office(connection, job['plan_id'])

    def revise_studio_job(self, owner_id, company_id, job_id, feedback):
        if not feedback.strip():
            raise ValueError('Ghi rõ phần cần sửa.')
        with self.connect() as connection:
            connection.execute('BEGIN IMMEDIATE')
            self._owned(connection, owner_id, company_id)
            job = connection.execute('SELECT * FROM workflow_jobs WHERE id=? AND company_id=? AND plan_id IS NOT NULL', (job_id, company_id)).fetchone()
            if not job or job['status'] in ('running', 'rejected'):
                raise ValueError('Công việc đang chạy hoặc đã bị từ chối; chưa thể sửa.')
            if connection.execute('SELECT cancelled_at FROM studio_plans WHERE id=?', (job['plan_id'],)).fetchone()[0]:
                raise ValueError('Kế hoạch đã hủy. Tạo kế hoạch mới để tiếp tục.')
            self._film_assert_idle(connection, job['plan_id'])
            affected = [row[0] for row in connection.execute('''WITH RECURSIVE downstream(id) AS (
                SELECT ? UNION SELECT d.job_id FROM studio_dependencies d JOIN downstream n ON d.requires_id=n.id
            ) SELECT id FROM downstream''', (job_id,))]
            for item in affected:
                state = connection.execute('SELECT status FROM workflow_jobs WHERE id=?', (item,)).fetchone()[0]
                if state == 'running' or connection.execute("SELECT 1 FROM studio_requests WHERE job_id=? AND status='uncertain'", (item,)).fetchone():
                    raise ValueError('Có bước phụ thuộc đang chạy/chưa đối soát. Đợi kết quả trước khi sửa phiên bản.')
            for item in affected:
                connection.execute("UPDATE workflow_jobs SET input_revision=input_revision+1,status=?,result_text='',error_text=?,budget_block_reason='',review_snapshot='',discord_notified=0 WHERE id=?",
                                   ('queued' if item == job_id else 'blocked', feedback if item == job_id else 'Đầu vào có phiên bản mới.', item))
                connection.execute("UPDATE workflow_runs SET review_decision='superseded' WHERE job_id=? AND review_decision IN ('pending','auto_passed','approved','needs_input')", (item,))
                agent = connection.execute('SELECT agent_id FROM workflow_jobs WHERE id=?', (item,)).fetchone()
                self._sync_work_activity(connection, agent['agent_id'])
            plan_revision = connection.execute('SELECT revision FROM studio_plans WHERE id=?', (job['plan_id'],)).fetchone()[0]
            connection.execute('''INSERT INTO studio_user_directives
                (id,plan_id,job_id,plan_revision,input_revision,kind,text) VALUES (?,?,?,?,?,'revision',?)''',
                (uid(), job['plan_id'], job_id, plan_revision, job['input_revision'] + 1, feedback.strip()[:4000]))
            self._sync_studio_office(connection, job['plan_id'])

    def update_studio_budget(self, owner_id, company_id, plan_id, budgets, max_attempts):
        budgets = normalize_budgets(budgets)
        max_attempts = attempt_number(max_attempts)
        with self.connect() as connection:
            connection.execute('BEGIN IMMEDIATE')
            plan = self._attempt_plan(connection, owner_id, company_id, plan_id)
            if plan['cancelled_at']:
                raise ValueError('Kế hoạch đã hủy. Tạo kế hoạch mới để tiếp tục.')
            if (max_attempts > max(SELF_SERVICE_ATTEMPTS, plan['max_attempts'])
                    and not unlimited_attempts(connection, company_id)):
                raise ValueError('Vượt số lượt được cấp. Hãy gửi yêu cầu tăng lượt cho admin từ trang công việc.')
            cursor = connection.execute('UPDATE studio_plans SET budgets=?,max_attempts=? WHERE id=? AND company_id=?',
                                        (json.dumps(budgets), max_attempts, plan_id, company_id))
            if cursor.rowcount != 1:
                raise ValueError('Không tìm thấy kế hoạch.')
            project = connection.execute('SELECT project_id FROM studio_plans WHERE id=?', (plan_id,)).fetchone()[0]
            connection.execute('UPDATE studio_plans SET budgets=? WHERE company_id=? AND project_id=?', (json.dumps(budgets), company_id, project))
            connection.execute("""UPDATE workflow_jobs SET status='queued',error_text='',budget_block_reason=''
                WHERE plan_id IN (SELECT id FROM studio_plans WHERE company_id=? AND project_id=? AND cancelled_at='')
                AND status='blocked_budget' AND budget_block_reason IN ('budget_limit','missing_pricing','attempt_limit')""", (company_id, project))
