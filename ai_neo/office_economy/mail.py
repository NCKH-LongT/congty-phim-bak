"""Threaded office mail, work links and report delivery."""

import json
from uuid import uuid4


class OfficeMailMixin:
    @staticmethod
    def _mail(connection, company_id, sender_id, kind, subject, body, parent_id=None,
              recipient_agent_id=None, task_id=None, report=None, job_id=None, run_id=None, options=None):
        mail_id = str(uuid4())
        connection.execute(
            """INSERT INTO office_mail(id,company_id,sender_agent_id,kind,subject,body,
               parent_id,recipient_agent_id,task_id,report_json,job_id,run_id,options_json) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (mail_id, company_id, sender_id, kind, subject[:160], body[:4000], parent_id,
             recipient_agent_id, task_id, json.dumps(report, ensure_ascii=False) if report else "", job_id, run_id,
             json.dumps(options or [], ensure_ascii=False)),
        )
        return mail_id

    def office_mailbox(self, owner_id, company_id, limit=60):
        with self.connect() as connection:
            self._owned(connection, owner_id, company_id)
            mails = [dict(row) for row in connection.execute(
                """SELECT m.*,COALESCE(a.name,'Hệ thống') AS sender,a.status AS sender_status,
                          CASE WHEN t.status='done' THEN 'done' ELSE o.status END AS task_status,
                          o.error_text AS task_error,j.status AS workflow_status,
                          wr.review_decision AS workflow_decision FROM office_mail m
                   LEFT JOIN agents a ON a.id=m.sender_agent_id
                   LEFT JOIN tasks t ON t.id=m.task_id LEFT JOIN task_outputs o ON o.task_id=t.id
                   LEFT JOIN workflow_jobs j ON j.id=m.job_id LEFT JOIN workflow_runs wr ON wr.id=m.run_id
                   WHERE m.company_id=? AND m.parent_id IS NULL
                   ORDER BY COALESCE((SELECT MAX(c.rowid) FROM office_mail c WHERE c.parent_id=m.id),m.rowid) DESC
                   LIMIT ?""", (company_id, limit),
            )]
            if not mails:
                return mails
            by_id = {mail["id"]: mail for mail in mails}
            for mail in mails:
                mail["replies"] = []
                mail["report"] = json.loads(mail.pop("report_json")) if mail["report_json"] else None
                mail["options"] = json.loads(mail.pop("options_json"))
            placeholders = ",".join("?" for _ in mails)
            for row in connection.execute(
                f"""SELECT m.*,CASE WHEN m.kind='owner_reply' THEN 'Bạn'
                    ELSE COALESCE(a.name,'Hệ thống') END AS sender,
                    CASE WHEN t.status='done' THEN 'done' ELSE o.status END AS task_status,o.error_text AS task_error
                    FROM office_mail m LEFT JOIN agents a ON a.id=m.sender_agent_id
                    LEFT JOIN tasks t ON t.id=m.task_id
                    LEFT JOIN task_outputs o ON o.task_id=m.task_id
                    WHERE m.company_id=? AND m.parent_id IN ({placeholders})
                    ORDER BY m.created_at,m.rowid""", (company_id, *by_id),
            ):
                item = dict(row)
                item.pop("report_json", None)
                item.pop("options_json", None)
                by_id[item["parent_id"]]["replies"].append(item)
            return mails

    def mark_office_mail_read(self, owner_id, company_id, mail_id):
        with self.connect() as connection:
            self._owned(connection, owner_id, company_id)
            root = connection.execute("SELECT id FROM office_mail WHERE id=? AND company_id=? AND parent_id IS NULL",
                                      (mail_id, company_id)).fetchone()
            if not root:
                from ai_neo.store import NotFound
                raise NotFound
            connection.execute("UPDATE office_mail SET is_read=1 WHERE company_id=? AND (id=? OR parent_id=?)",
                               (company_id, mail_id, mail_id))

    def delete_read_office_mail(self, owner_id, company_id, mail_id):
        """Remove a read thread while preserving linked tasks and workflow receipts."""
        from ai_neo.store import NotFound
        with self.connect() as connection:
            connection.execute('BEGIN IMMEDIATE')
            self._owned(connection, owner_id, company_id)
            root = connection.execute('SELECT id FROM office_mail WHERE id=? AND company_id=? AND parent_id IS NULL',
                                      (mail_id, company_id)).fetchone()
            if not root:
                raise NotFound
            unread = connection.execute('SELECT 1 FROM office_mail WHERE company_id=? AND (id=? OR parent_id=?) AND is_read=0 LIMIT 1',
                                        (company_id, mail_id, mail_id)).fetchone()
            if unread:
                raise ValueError('Chỉ xóa được chuỗi thư đã đọc hết.')
            connection.execute('DELETE FROM office_mail WHERE company_id=? AND parent_id=?', (company_id, mail_id))
            connection.execute('DELETE FROM office_mail WHERE company_id=? AND id=?', (company_id, mail_id))

    def reply_office_mail(self, owner_id, company_id, mail_id, body):
        body = body.strip()
        if not body or len(body) > 4000:
            raise ValueError("Nội dung trả lời phải có từ 1 đến 4000 ký tự")
        with self.connect() as connection:
            connection.execute('BEGIN IMMEDIATE')
            self._owned(connection, owner_id, company_id)
            mail = connection.execute(
                """SELECT m.subject,m.body,m.report_json,m.sender_agent_id,m.kind,m.job_id,m.run_id,m.task_id,a.name
                   FROM office_mail m LEFT JOIN agents a ON a.id=m.sender_agent_id AND a.status='active'
                   WHERE m.id=? AND m.company_id=? AND m.parent_id IS NULL""",
                (mail_id, company_id),
            ).fetchone()
            if not mail:
                from ai_neo.store import NotFound
                raise NotFound
            if mail['kind'] == 'request_recovery':
                raise ValueError('Báo cáo giám sát được cập nhật tự động. Mở công việc để xem tiến độ hoặc bổ sung bằng chứng.')
            if not mail["sender_agent_id"] or not mail["name"]:
                raise ValueError("Thư này không có nhân sự đang hoạt động để nhận trả lời")
            if mail['kind'] == 'clarification' and mail['job_id']:
                run = connection.execute('SELECT input_revision FROM workflow_runs WHERE id=? AND job_id=?',
                                         (mail['run_id'], mail['job_id'])).fetchone()
                if not run:
                    raise ValueError('Không còn câu hỏi để trả lời. Hãy mở công việc hiện tại.')
                job_id = self._answer_studio_questions(connection, company_id, mail['job_id'],
                                                       run['input_revision'], mail['run_id'], body)
                return {'job_id': job_id}
            if mail['kind'] == 'internal_clarification' and mail['task_id']:
                task = connection.execute('''SELECT t.id,t.agent_id FROM tasks t JOIN task_outputs o ON o.task_id=t.id
                    WHERE t.id=? AND t.company_id=? AND t.status='doing' AND o.status='waiting_input' ''',
                    (mail['task_id'],company_id)).fetchone()
                if not task:
                    raise ValueError('Câu hỏi này đã được xử lý hoặc công việc không còn chờ trả lời.')
                connection.execute('UPDATE tasks SET brief=brief||? WHERE id=?',
                                   ('\n\nChủ công ty đã làm rõ: ' + body[:4000],task['id']))
                connection.execute("UPDATE task_outputs SET status='queued',error_text='',updated_at=CURRENT_TIMESTAMP WHERE task_id=?", (task['id'],))
                self._mail(connection, company_id, None, 'owner_reply', 'Làm rõ: ' + mail['subject'], body,
                           parent_id=mail_id, recipient_agent_id=task['agent_id'], task_id=task['id'])
                connection.execute('UPDATE office_mail SET is_read=1 WHERE id=?', (mail_id,))
                self._sync_work_activity(connection, task['agent_id'])
                return {'task_id': task['id']}
            if mail['kind'] == 'draft' and mail['job_id']:
                raise ValueError('Mở công việc trong thư để duyệt hoặc yêu cầu sửa đúng phiên bản workflow.')
            task_id = str(uuid4())
            title = f"Phản hồi thư: {mail['subject']}"[:180]
            history = connection.execute(
                "SELECT kind,body FROM office_mail WHERE parent_id=? ORDER BY created_at,rowid", (mail_id,),
            ).fetchall()[-10:]
            thread_context = "\n".join(
                f"{'Người điều hành' if item['kind'] == 'owner_reply' else 'Nhân viên'}: {item['body'][:1800]}"
                for item in history
            )
            brief = (f"Thư trước của bạn ({mail['subject']}):\n{mail['body']}\n\n"
                     + (f"Số liệu báo cáo:\n{mail['report_json']}\n\n" if mail["report_json"] else "")
                     + (f"Lịch sử trao đổi:\n{thread_context}\n\n" if thread_context else "")
                     + f"Người điều hành trả lời và giao việc:\n{body}\n\n"
                     "Hãy thực hiện yêu cầu cụ thể trong thư; nếu là câu hỏi, trả lời đúng trọng tâm. "
                     "Gửi bản nháp kết quả về Mailbox để người điều hành kiểm duyệt.")
            connection.execute(
                "INSERT INTO tasks(id,company_id,agent_id,title,brief) VALUES (?,?,?,?,?)",
                (task_id, company_id, mail["sender_agent_id"], title, brief),
            )
            connection.execute("INSERT INTO task_outputs(task_id) VALUES (?)", (task_id,))
            self._sync_work_activity(connection, mail['sender_agent_id'])
            self._mail(connection, company_id, None, "owner_reply", f"Trả lời: {mail['subject']}", body,
                       parent_id=mail_id, recipient_agent_id=mail["sender_agent_id"], task_id=task_id)
            connection.execute("UPDATE office_mail SET is_read=1 WHERE id=?", (mail_id,))
            return task_id

    def _publish_office_result(self, connection, task):
        task_id = task['id']
        failed = task['status'] == 'error'
        kind = 'task_error' if failed else 'draft'
        source = connection.execute(
            "SELECT parent_id FROM office_mail WHERE task_id=? AND kind='owner_reply'", (task_id,),
        ).fetchone()
        prefix = 'Công việc gặp lỗi' if failed else ('Bản nháp phản hồi' if source else 'Bản nháp cần duyệt')
        subject = f"{prefix}: {task['title']}"[:160]
        body = task['error_text'] if failed else task['result_text']
        if len(body) > 4000:
            body = body[:3900] + '\n\nMở “Xem toàn bộ và duyệt công việc” để đọc đầy đủ.'
        previous = connection.execute(
            "SELECT id,kind,body,subject FROM office_mail WHERE task_id=? AND kind IN ('draft','task_error') LIMIT 1",
            (task_id,),
        ).fetchone()
        if previous:
            if (previous['kind'], previous['body'], previous['subject']) != (kind, body, subject):
                connection.execute(
                    "UPDATE office_mail SET kind=?,subject=?,body=?,is_read=0,created_at=CURRENT_TIMESTAMP WHERE id=?",
                    (kind, subject, body, previous['id']),
                )
        else:
            self._mail(connection, task['company_id'], task['agent_id'], kind, subject, body,
                       parent_id=source['parent_id'] if source else None, task_id=task_id)

    def repair_completed_work_mail(self):
        """Link legacy completion receipts only when their work can be identified uniquely."""
        with self.connect() as connection:
            connection.execute('BEGIN IMMEDIATE')
            mails = connection.execute(
                "SELECT * FROM office_mail WHERE kind='work' AND task_id IS NULL AND job_id IS NULL"
            ).fetchall()
            for mail in mails:
                note, separator, _ = mail['body'].removeprefix('Đã hoàn tất: ').partition('. Khách hàng đánh giá ')
                if not mail['body'].startswith('Đã hoàn tất: ') or not separator:
                    continue
                tasks = connection.execute(
                    """SELECT id FROM tasks WHERE company_id=? AND agent_id=? AND title=? AND status='done'
                       AND ABS(strftime('%s',completed_at)-strftime('%s',?))<=2""",
                    (mail['company_id'], mail['sender_agent_id'], note, mail['created_at']),
                ).fetchall()
                runs = connection.execute(
                    """SELECT r.id,r.job_id FROM workflow_runs r
                       JOIN workflow_jobs j ON j.id=r.job_id JOIN workflow_steps s ON s.id=r.step_id
                       WHERE j.company_id=? AND r.agent_id=? AND r.created_at<=?
                       AND (s.name=? OR (?='Kịch bản duyệt qua MCP' AND s.kind='script'))""",
                    (mail['company_id'], mail['sender_agent_id'], mail['created_at'], note, note),
                ).fetchall()
                if len(tasks) + len(runs) != 1:
                    continue
                connection.execute('UPDATE office_mail SET task_id=?,job_id=?,run_id=? WHERE id=?',
                                   (tasks[0]['id'] if tasks else None, runs[0]['job_id'] if runs else None,
                                    runs[0]['id'] if runs else None, mail['id']))

    def repair_office_task_mail(self):
        """Backfill old notification-only drafts without running models or approving work."""
        with self.connect() as connection:
            connection.execute('BEGIN IMMEDIATE')
            tasks = connection.execute(
                """SELECT t.id,t.company_id,t.agent_id,t.title,o.status,o.result_text,o.error_text FROM tasks t JOIN task_outputs o ON o.task_id=t.id
                   WHERE t.status='doing' AND o.status IN ('review','error')"""
            ).fetchall()
            for row in tasks:
                task = dict(row)
                subject = f"Bản nháp cần duyệt: {task['title']}"[:160]
                matches = [item for item in tasks if item['company_id'] == task['company_id']
                           and item['agent_id'] == task['agent_id']
                           and f"Bản nháp cần duyệt: {item['title']}"[:160] == subject]
                if len(matches) == 1 and not connection.execute(
                        "SELECT 1 FROM office_mail WHERE task_id=? AND kind IN ('draft','task_error')", (task['id'],),
                ).fetchone():
                    legacy = connection.execute(
                        """SELECT id FROM office_mail WHERE company_id=? AND sender_agent_id=?
                           AND kind='draft' AND task_id IS NULL AND parent_id IS NULL AND subject=?""",
                        (task['company_id'], task['agent_id'], subject),
                    ).fetchall()
                    if len(legacy) == 1:
                        connection.execute('UPDATE office_mail SET task_id=? WHERE id=?', (task['id'], legacy[0]['id']))
                self._publish_office_result(connection, task)
