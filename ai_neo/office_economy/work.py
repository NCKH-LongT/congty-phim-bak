"""Office work state, atomic claims and review actions."""

from uuid import uuid4


class OfficeWorkMixin:
    @staticmethod
    def _agent_work(connection, agent_id):
        """Execution records, never NPC prose, determine the visible work state."""
        row = connection.execute(
            """SELECT * FROM (
                 SELECT t.id,t.title,COALESCE(o.status,'manual') AS status,'task' AS kind,
                        COALESCE(o.updated_at,t.created_at) AS updated_at
                 FROM tasks t LEFT JOIN task_outputs o ON o.task_id=t.id
                 WHERE t.agent_id=? AND t.status='doing'
                 UNION ALL
                 SELECT j.id,j.title || ' · ' || s.name,j.status,'workflow',j.updated_at
                 FROM workflow_jobs j JOIN workflow_steps s ON s.id=j.step_id
                 WHERE j.agent_id=? AND j.status IN ('queued','running','review','waiting_input','waiting_tool','waiting_model','blocked_budget','error')
                 UNION ALL
                 SELECT p.shot_id,'Shot ' || s.number || ' · ' || p.kind,p.status,'shot',p.updated_at
                 FROM shot_parts p JOIN shots s ON s.id=p.shot_id
                 WHERE p.agent_id=? AND p.status='running'
               ) ORDER BY CASE status WHEN 'running' THEN 0 WHEN 'queued' THEN 1
                 WHEN 'error' THEN 2 WHEN 'review' THEN 3 ELSE 4 END,updated_at,id LIMIT 1""",
            (agent_id, agent_id, agent_id),
        ).fetchone()
        if not row:
            return None
        work = dict(row)
        if work['kind'] == 'task' and work['status'] == 'queued':
            pending = connection.execute('''SELECT t.title,t.status FROM office_task_dependencies dep
                JOIN tasks t ON t.id=dep.predecessor_id WHERE dep.task_id=? AND t.status<>'done' LIMIT 1''', (work['id'],)).fetchone()
            if pending:
                work['waiting_dependency'] = True
                work['label'] = 'Chờ duyệt việc trước' if pending['status'] != 'rejected' else 'Bị chặn vì việc trước đã từ chối'
                work['activity'] = f"{work['label']}: {pending['title']}"
                return work
        work['label'] = {'planned': 'Chờ n8n giao bước', 'queued': 'Đã nhận việc · chờ xử lý', 'running': 'Đang thực hiện',
                         'review': 'Đã gửi bản nháp · chờ bạn duyệt', 'error': 'Công việc gặp lỗi',
                         'waiting_input': 'Chờ bạn bổ sung thông tin', 'waiting_tool': 'Chờ công cụ / file bàn giao',
                         'waiting_model': 'Chờ cấu hình model', 'waiting_internal': 'Đang hỏi phòng liên quan',
                         'waiting_input': 'Chờ bạn làm rõ', 'blocked_budget': 'Cần xử lý hạn mức',
                         'manual': 'Công việc minh họa · chờ xác nhận'}[work['status']]
        work['activity'] = f"{work['label']}: {work['title']}"
        return work

    def _sync_work_activity(self, connection, agent_id):
        work = self._agent_work(connection, agent_id)
        if self._presence_busy(connection, agent_id):
            self._cancel_bumper_car(connection, agent_id)
            connection.execute("UPDATE office_visits SET status='cancelled' WHERE agent_id=? AND status='traveling'",
                               (agent_id,))
        elif self._has_recent_visit(connection, agent_id):
            return
        connection.execute(
            "UPDATE agents SET npc_activity=?,npc_place=NULL,npc_speech='',npc_next_at=0 WHERE id=?",
            (work['activity'] if work else 'Đã bàn giao công việc · sẵn sàng nhận việc mới', agent_id),
        )

    def agent_workflow_tasks(self, owner_id, company_id, agent_id):
        with self.connect() as connection:
            self._owned(connection, owner_id, company_id)
            return [dict(row) | {'kind': 'workflow'} for row in connection.execute('''
                SELECT j.id,j.title || ' · ' || s.name AS title,j.status,j.error_text AS error,
                       j.updated_at,j.input_revision,COALESCE(p.project_id,NULLIF(j.project_id,''),'') AS project_id,
                       COALESCE(p.title,NULLIF(j.project_id,''),'Việc không thuộc dự án') AS project_name
                FROM workflow_jobs j JOIN workflow_steps s ON s.id=j.step_id
                LEFT JOIN studio_plans p ON p.id=j.plan_id
                WHERE j.company_id=? AND j.agent_id=? AND j.status<>'archived'
                ORDER BY (j.status IN ('done','rejected')),j.updated_at DESC,j.rowid DESC''',
                (company_id, agent_id))]

    def office_task_detail(self, owner_id, company_id, task_id):
        """Owner-readable results remain accessible after an employee is archived."""
        with self.connect() as connection:
            self._owned(connection, owner_id, company_id)
            row = connection.execute('''SELECT t.*,a.name AS agent_name,a.status AS agent_status,
                COALESCE(o.result_text,'') AS result_text,COALESCE(o.status,'manual') AS output_status,
                COALESCE(o.error_text,'') AS error_text FROM tasks t JOIN agents a ON a.id=t.agent_id
                LEFT JOIN task_outputs o ON o.task_id=t.id WHERE t.id=? AND t.company_id=?''', (task_id,company_id)).fetchone()
            if not row:
                from ai_neo.store import NotFound
                raise NotFound
            return row

    def department_work_results(self, owner, company):
        with self.connect() as c:
            self._owned(c, owner, company)
            return [dict(r) for r in c.execute('''SELECT * FROM (
                SELECT j.id,j.title,j.status,j.updated_at,a.name AS agent_name,d.id AS department_id,
                    d.name AS department_name,'workflow' AS kind,
                    COALESCE(p.project_id,NULLIF(j.project_id,''),'') AS project_id,
                    COALESCE(p.title,NULLIF(j.project_id,''),'Việc không thuộc dự án') AS project_name FROM workflow_jobs j
                JOIN agents a ON a.id=j.agent_id JOIN roles r ON r.id=a.role_id JOIN departments d ON d.id=r.department_id
                LEFT JOIN studio_plans p ON p.id=j.plan_id
                WHERE j.company_id=? AND j.status<>'archived'
                UNION ALL
                SELECT t.id,t.title,CASE WHEN t.status='done' THEN 'done' ELSE COALESCE(o.status,'manual') END,
                    COALESCE(o.updated_at,t.created_at),a.name,d.id,d.name,'task','','Việc không thuộc dự án' FROM tasks t
                JOIN agents a ON a.id=t.agent_id JOIN roles r ON r.id=a.role_id JOIN departments d ON d.id=r.department_id
                LEFT JOIN task_outputs o ON o.task_id=t.id WHERE t.company_id=?
                ) ORDER BY (status IN ('review','waiting_input')) DESC,updated_at DESC,id''', (company,company))]

    def agent_office_tasks(self, owner_id, company_id, agent_id):
        with self.connect() as connection:
            self._owned(connection, owner_id, company_id)
            if not connection.execute("SELECT 1 FROM agents WHERE id=? AND company_id=? AND status='active'",
                                      (agent_id, company_id)).fetchone():
                from ai_neo.store import NotFound
                raise NotFound
            return [dict(row) for row in connection.execute(
                """SELECT t.id,t.title,t.created_at,t.completed_at,
                          CASE WHEN t.status='done' THEN 'done' ELSE COALESCE(o.status,'manual') END AS status,
                          COALESCE(o.result_text,'') AS result,COALESCE(o.error_text,'') AS error,
                          o.updated_at,
                          (SELECT p.title FROM office_task_dependencies dep JOIN tasks p ON p.id=dep.predecessor_id
                           WHERE dep.task_id=t.id AND p.status<>'done' LIMIT 1) AS waiting_for
                   FROM tasks t LEFT JOIN task_outputs o ON o.task_id=t.id
                   WHERE t.company_id=? AND t.agent_id=?
                   ORDER BY (t.status='done'),t.created_at DESC,t.rowid DESC""", (company_id, agent_id),
            )]

    def claim_office_task(self):
        from ai_neo.resource_limits import resource_gate
        with self.connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                f"""SELECT t.id AS task_id,t.title,t.brief,t.company_id,a.id AS agent_id,a.name AS agent_name,
                          a.prompt AS agent_prompt,a.npc_personality AS personality,
                          r.title AS role_title,r.responsibilities AS role_instructions,
                          d.id AS department_id,d.name AS department_name,o.error_text AS feedback,
                          m.id AS model_id,m.base_url,m.model_name,m.modality,m.secret_env,m.api_key,
                          m.input_cost_per_million,m.output_cost_per_million,m.pricing_confirmed,m.pricing_source,m.pricing_checked_at,
                          mc.requires_key AS catalog_requires_key
                   FROM task_outputs o JOIN tasks t ON t.id=o.task_id JOIN agents a ON a.id=t.agent_id
                   JOIN roles r ON r.id=a.role_id JOIN departments d ON d.id=r.department_id
                   LEFT JOIN model_connections m ON m.id=d.model_id AND m.enabled=1
                   LEFT JOIN model_catalog mc ON mc.id=m.catalog_id
                   WHERE o.status='queued' AND t.status='doing' AND a.status='active'
                   AND {resource_gate('t.company_id')}
                   AND NOT EXISTS (SELECT 1 FROM custom_workflow_tasks x
                       JOIN custom_workflow_runs cr ON cr.id=x.run_id
                       WHERE x.task_id=t.id AND cr.state<>'dispatched')
                   AND NOT EXISTS (SELECT 1 FROM office_task_dependencies dep JOIN tasks parent ON parent.id=dep.predecessor_id
                                   WHERE dep.task_id=t.id AND parent.status<>'done')
                   ORDER BY t.created_at,t.rowid LIMIT 1"""
            ).fetchone()
            if not row:
                return None
            result = dict(row)
            upstream = connection.execute('''SELECT t.title,o.result_text FROM office_task_dependencies dep
                JOIN tasks t ON t.id=dep.predecessor_id JOIN task_outputs o ON o.task_id=t.id
                WHERE dep.task_id=? AND t.status='done' ''', (result['task_id'],)).fetchall()
            if upstream:
                result['brief'] += '\n\nKết quả bước trước đã được người dùng duyệt:\n' + '\n'.join(
                    f"{p['title']}\n{p['result_text']}" for p in upstream)
            if result["modality"] != "text":
                explanation = 'Phòng ban cần model văn bản để làm việc này. Gán model tại Cấu hình → Phòng ban; công việc sẽ tự tiếp tục.'
                connection.execute("UPDATE task_outputs SET status='waiting_model',error_text=?,updated_at=CURRENT_TIMESTAMP WHERE task_id=?",
                                   (explanation, result['task_id']))
                self._publish_office_result(connection, result | {'id': result['task_id'], 'status': 'error',
                    'error_text': explanation, 'result_text': ''})
                self._sync_work_activity(connection, result['agent_id'])
                return None
            connection.execute("UPDATE task_outputs SET status='running',updated_at=CURRENT_TIMESTAMP WHERE task_id=?",
                               (result["task_id"],))
            result['internal_targets'] = [dict(item) for item in connection.execute('''SELECT d.id,d.name
                FROM departments d JOIN roles r ON r.department_id=d.id AND r.archived=0
                JOIN agents a ON a.role_id=r.id AND a.status='active'
                JOIN model_connections m ON m.id=d.model_id AND m.company_id=d.company_id
                    AND m.enabled=1 AND m.modality='text'
                WHERE d.company_id=? AND a.id<>? GROUP BY d.id ORDER BY d.position LIMIT 16''',
                (result['company_id'],result['agent_id']))]
            self._sync_work_activity(connection, result["agent_id"])
            return result

    def finish_office_task(self, task_id, result, error=""):
        from .internal import parse_response, ask, answer
        with self.connect() as connection:
            connection.execute('BEGIN IMMEDIATE')
            row = connection.execute("SELECT t.id,t.company_id,t.agent_id,t.title FROM tasks t WHERE t.id=? AND t.status='doing'",
                                     (task_id,)).fetchone()
            if not row:
                return
            kind, parsed, target, options = parse_response(result) if not error else ('result', '', '', [])
            if answer(self, connection, row, parsed if kind == 'result' else '', error or (
                    'Phòng liên quan chưa giải quyết được câu hỏi.' if kind == 'clarify' else '')):
                return
            if kind == 'clarify' and not error:
                ask(self, connection, row, target, parsed, options)
                return
            result = parsed if not error else result
            status = 'error' if error else 'review'
            connection.execute(
                "UPDATE task_outputs SET status=?,result_text=?,error_text=?,updated_at=CURRENT_TIMESTAMP WHERE task_id=?",
                (status, result[:100000], error[:2000], task_id),
            )
            self._publish_office_result(connection, dict(row) | {'status': status, 'result_text': result[:100000],
                                                                'error_text': error[:2000]})
            self._sync_work_activity(connection, row['agent_id'])

    def review_office_task(self, owner_id, company_id, task_id, decision, feedback='', expected=''):
        import hashlib
        if decision not in ('changes_requested', 'rejected'):
            raise ValueError('Quyết định không hợp lệ.')
        if decision == 'changes_requested' and not feedback.strip():
            raise ValueError('Ghi góp ý để nhân viên sửa đúng phần.')
        with self.connect() as connection:
            connection.execute('BEGIN IMMEDIATE')
            self._owned(connection, owner_id, company_id)
            row = connection.execute("""SELECT t.agent_id,o.result_text FROM tasks t JOIN task_outputs o ON o.task_id=t.id
                WHERE t.id=? AND t.company_id=? AND t.status='doing' AND o.status='review'""", (task_id,company_id)).fetchone()
            if not row or expected and hashlib.sha256(row['result_text'].encode()).hexdigest() != expected:
                raise ValueError('Kết quả đã thay đổi hoặc không còn chờ duyệt.')
            connection.execute('INSERT INTO task_review_history(id,task_id,result_text,decision,feedback) VALUES (?,?,?,?,?)',
                               (str(uuid4()), task_id, row['result_text'], decision, feedback))
            connection.execute("UPDATE task_outputs SET status=?,error_text=?,updated_at=CURRENT_TIMESTAMP WHERE task_id=?",
                               ('rejected' if decision == 'rejected' else 'queued', feedback, task_id))
            if decision == 'rejected':
                connection.execute("UPDATE tasks SET status='rejected' WHERE id=?", (task_id,))
                self._refund_hire(connection, task_id)
            self._sync_work_activity(connection, row['agent_id'])

    def retry_office_task(self, owner_id, company_id, task_id):
        with self.connect() as connection:
            connection.execute('BEGIN IMMEDIATE')
            self._owned(connection, owner_id, company_id)
            row = connection.execute("SELECT agent_id,status FROM tasks WHERE id=? AND company_id=? AND status IN ('doing','cancelled')",
                                     (task_id, company_id)).fetchone()
            if not row:
                from ai_neo.store import NotFound
                raise NotFound
            cursor = connection.execute(
                "UPDATE task_outputs SET status='queued',error_text='',updated_at=CURRENT_TIMESTAMP WHERE task_id=? AND status=?",
                (task_id, 'cancelled' if row['status'] == 'cancelled' else 'error'),
            )
            if cursor.rowcount != 1:
                raise ValueError('Chỉ chạy lại công việc đang gặp lỗi. Bản nháp đã xong cần bạn kiểm duyệt.')
            if row['status'] == 'cancelled':
                hire = connection.execute("SELECT * FROM owner_coin_hires WHERE task_id=? AND status='refunded'", (task_id,)).fetchone()
                if hire:
                    debit = connection.execute('UPDATE owner_coin_wallets SET balance=balance-? WHERE owner_id=? AND balance>=?',
                                               (hire['amount'],owner_id,hire['amount']))
                    if debit.rowcount != 1:
                        raise ValueError('Ví không đủ xu để giao lại công việc này.')
                    connection.execute("UPDATE owner_coin_hires SET status='held' WHERE task_id=?", (task_id,))
                    balance = connection.execute('SELECT balance FROM owner_coin_wallets WHERE owner_id=?', (owner_id,)).fetchone()[0]
                    connection.execute('''INSERT INTO owner_coin_ledger(id,owner_id,company_id,task_id,kind,amount,balance_after)
                        VALUES(?,?,?,?,?,?,?)''', (str(uuid4()),owner_id,company_id,task_id,'hire_hold',-hire['amount'],balance))
                self._chat_agent(connection, company_id, row['agent_id'])
                connection.execute("UPDATE tasks SET status='doing' WHERE id=?", (task_id,))
            self._sync_work_activity(connection, row['agent_id'])

    def cancel_office_task(self, owner_id, company_id, task_id):
        with self.connect() as connection:
            connection.execute('BEGIN IMMEDIATE')
            self._owned(connection, owner_id, company_id)
            row = connection.execute('''SELECT t.agent_id,o.status,o.result_text FROM tasks t
                JOIN task_outputs o ON o.task_id=t.id WHERE t.id=? AND t.company_id=? AND t.status='doing' ''',
                (task_id,company_id)).fetchone()
            if not row or row['status'] not in ('planned','queued','review','error','waiting_model','waiting_internal','waiting_input'):
                raise ValueError('Chỉ hủy việc đang chờ, gặp lỗi hoặc chờ duyệt; việc đang chạy cần chờ hoàn tất.')
            if row['result_text']:
                connection.execute('INSERT INTO task_review_history(id,task_id,result_text,decision,feedback) VALUES (?,?,?,?,?)',
                    (str(uuid4()), task_id, row['result_text'], 'cancelled', 'Chủ công ty hủy công việc.'))
            connection.execute("UPDATE tasks SET status='cancelled' WHERE id=?", (task_id,))
            self._refund_hire(connection, task_id)
            connection.execute("UPDATE task_outputs SET status='cancelled',error_text='Đã hủy công việc.',updated_at=CURRENT_TIMESTAMP WHERE task_id=?", (task_id,))
            self._sync_work_activity(connection, row['agent_id'])

    @staticmethod
    def _busy(connection, agent_id):
        return OfficeWorkMixin._agent_work(connection, agent_id) is not None
