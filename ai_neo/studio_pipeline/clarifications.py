"""Persist input questions and resume the same studio job after an owner reply."""

from ai_neo.studio_pipeline.contracts import NODE_MAP, uid
from ai_neo.studio_pipeline.handoff import parse_handoff
from ai_neo.studio_pipeline.questions import choice_answer
from ai_neo.errors import NotFound


class StudioClarificationsMixin:
    def _save_studio_questions(self, connection, job, result, packet):
        run_id = uid()
        connection.execute('''INSERT INTO workflow_runs
            (id,job_id,step_id,agent_id,result_text,review_mode,review_decision,input_revision)
            VALUES (?,?,?,?,?,'manual','needs_input',?)''',
            (run_id, job['id'], job['step_id'], job['agent_id'], result, job['input_revision']))
        connection.execute('''UPDATE workflow_jobs SET status='waiting_input',result_text=?,error_text='',
            budget_block_reason='',review_snapshot='manual',discord_notified=0,updated_at=CURRENT_TIMESTAMP
            WHERE id=?''', (result, job['id']))
        questions = '\n'.join(f'{index}. {item}' for index, item in enumerate(packet['missing'], 1))
        self._mail(connection, job['company_id'], job['agent_id'], 'clarification',
                   f'Cần bạn bổ sung: {job["title"]}',
                   'Bản đề xuất đã được lưu. Vui lòng trả lời các mục sau để tiếp tục:\n\n' + questions +
                   '\n\nMở công việc để đọc bản đề xuất, bấm chọn phương án hoặc ghi Ý khác; cũng có thể trả lời thư này.',
                   job_id=job['id'], run_id=run_id)
        self._sync_workflow_office(connection, job['id'])

    def wait_for_studio_input(self, job, result):
        packet = parse_handoff(result, job)
        if not packet['missing']:
            raise ValueError('Không có câu hỏi cần bổ sung.')
        with self.connect() as connection:
            connection.execute('BEGIN IMMEDIATE')
            current = connection.execute("SELECT * FROM workflow_jobs WHERE id=? AND plan_id IS NOT NULL "
                "AND status='running' AND input_revision=?", (job['id'], job['input_revision'])).fetchone()
            if not current:
                return False
            self._save_studio_questions(connection, current, result, packet)
            return True

    def answer_studio_questions(self, owner_id, company_id, job_id, revision, run_id, answer='', *, choice_fields=None):
        with self.connect() as connection:
            connection.execute('BEGIN IMMEDIATE')
            self._owned(connection, owner_id, company_id)
            self._require_workflow(connection, company_id, 'film')
            return self._answer_studio_questions(connection, company_id, job_id, revision, run_id, answer, choice_fields=choice_fields)

    def _answer_studio_questions(self, connection, company_id, job_id, revision, run_id, answer, *, choice_fields=None):
        job = connection.execute('SELECT * FROM workflow_jobs WHERE id=? AND company_id=? AND plan_id IS NOT NULL',
                                 (job_id, company_id)).fetchone()
        if not job:
            raise NotFound
        run = connection.execute('SELECT * FROM workflow_runs WHERE id=? AND job_id=?', (run_id, job_id)).fetchone()
        if (job['status'] != 'waiting_input' or job['input_revision'] != revision or not run or
            run['input_revision'] != revision or run['review_decision'] != 'needs_input'):
            raise ValueError('Câu hỏi đã được trả lời hoặc phiên bản đã thay đổi. Hãy tải lại công việc.')
        if connection.execute("SELECT 1 FROM studio_requests WHERE job_id=? AND status IN ('running','uncertain')", (job_id,)).fetchone():
            raise ValueError('Cần đối soát lượt gọi trước trước khi tiếp tục.')
        if choice_fields is not None:
            answer = choice_answer(parse_handoff(run['result_text'], job), choice_fields)
        answer = answer.strip()
        if not 1 <= len(answer) <= 4000 or '\x00' in answer:
            raise ValueError('Câu trả lời phải có từ 1 đến 4000 ký tự.')
        connection.execute("UPDATE workflow_runs SET review_decision='answered',feedback=? WHERE id=?", (answer, run_id))
        connection.execute('''UPDATE workflow_jobs SET status='queued',input_revision=input_revision+1,
            result_text='',error_text='',budget_block_reason='',review_snapshot='',discord_notified=0,
            updated_at=CURRENT_TIMESTAMP WHERE id=?''', (job_id,))
        mail = connection.execute("SELECT id FROM office_mail WHERE company_id=? AND job_id=? AND run_id=? "
                                  "AND kind='clarification' AND parent_id IS NULL", (company_id, job_id, run_id)).fetchone()
        if mail:
            self._mail(connection, company_id, None, 'owner_reply', f'Bổ sung: {job["title"]}', answer,
                       parent_id=mail['id'], recipient_agent_id=job['agent_id'], job_id=job_id, run_id=run_id)
            connection.execute('UPDATE office_mail SET is_read=1 WHERE id=?', (mail['id'],))
        self._sync_work_activity(connection, job['agent_id'])
        return job_id

    def repair_studio_questions(self):
        """Recover only known legacy missing-input errors; never call a model or change usage."""
        with self.connect() as connection:
            connection.execute('BEGIN IMMEDIATE')
            jobs = connection.execute("SELECT * FROM workflow_jobs WHERE plan_id IS NOT NULL "
                "AND status='error' AND error_text LIKE 'Thiếu đầu vào:%'").fetchall()
            for job in jobs:
                if job['node_key'] not in NODE_MAP or NODE_MAP[job['node_key']][5] != 'text':
                    continue
                request = connection.execute('SELECT * FROM studio_requests WHERE job_id=? AND revision=? '
                    'ORDER BY attempt DESC LIMIT 1', (job['id'], job['input_revision'])).fetchone()
                if not request or request['status'] not in ('succeeded', 'reconciled') or not request['response_text']:
                    continue
                try:
                    packet = parse_handoff(request['response_text'], job)
                except ValueError:
                    continue
                if packet['missing']:
                    self._save_studio_questions(connection, job, request['response_text'], packet)
