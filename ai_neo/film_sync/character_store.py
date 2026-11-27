"""Owner choices and audited character image handoffs, independent of HTTP/MCP."""

import json
import math
from uuid import uuid4
from ai_neo.errors import NotFound


DEFAULT_CRITERIA = 'Đúng nhân vật và phục trang theo kịch bản; rõ gương mặt; cơ thể hợp lý; không chữ hoặc watermark.'
SCHEMA = '''
CREATE TABLE IF NOT EXISTS studio_character_policy (
 job_id TEXT PRIMARY KEY REFERENCES workflow_jobs(id) ON DELETE CASCADE,
 reviewer TEXT NOT NULL DEFAULT 'user', criteria TEXT NOT NULL,
 max_revisions INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS studio_character_feedback (
 id TEXT PRIMARY KEY, job_id TEXT NOT NULL REFERENCES workflow_jobs(id) ON DELETE CASCADE,
 revision INTEGER NOT NULL, code TEXT NOT NULL, attempt INTEGER NOT NULL,
 decision TEXT NOT NULL, feedback TEXT NOT NULL, actor TEXT NOT NULL,
 candidate_id TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
'''


def policy(c, job_id):
    row = c.execute('SELECT * FROM studio_character_policy WHERE job_id=?', (job_id,)).fetchone()
    job = c.execute('SELECT * FROM workflow_jobs WHERE id=?', (job_id,)).fetchone()
    from ai_neo.iso.runtime import owner_review
    if job and owner_review(c, job):
        return dict(reviewer='user', criteria=row['criteria'] if row else DEFAULT_CRITERIA,
                    max_revisions=row['max_revisions'] if row else 1)
    if row:
        return dict(row)
    mode = job['review_override'] if job else 'manual'
    if job and mode == 'inherit' and job['plan_id']:
        plan = c.execute('SELECT * FROM studio_plans WHERE id=?', (job['plan_id'],)).fetchone()
        selected = c.execute('''SELECT mode FROM studio_review_policies WHERE company_id=? AND project_id=?
            AND (episode='' OR episode=?) AND (shot_group='' OR shot_group=?) AND (shot='' OR shot=?)
            ORDER BY (shot<>'') DESC,(shot_group<>'') DESC,(episode<>'') DESC LIMIT 1''',
            (job['company_id'],plan['project_id'],plan['episode'],plan['shot_group'],plan['shot'])).fetchone()
        from ai_neo.studio_pipeline.contracts import NODE_MAP
        mode = selected['mode'] if selected else NODE_MAP['characters'][3]
    opted_in = bool(job and job['plan_id'] and c.execute('''SELECT 1 FROM studio_plans p
        JOIN studio_auto_media_review a ON a.company_id=p.company_id AND a.project_id=p.project_id
        WHERE p.id=?''', (job['plan_id'],)).fetchone())
    return dict(reviewer='manager' if mode == 'auto' and opted_in else 'user', criteria=DEFAULT_CRITERIA, max_revisions=1)


def audit(c, op, entry, decision, feedback, actor):
    c.execute('INSERT INTO studio_character_feedback(id,job_id,revision,code,attempt,decision,feedback,actor,candidate_id) VALUES(?,?,?,?,?,?,?,?,?)',
              (str(uuid4()), op['job_id'], op['revision'], entry['code'], entry['attempt'], decision,
               feedback, actor, entry.get('remote_job_id', '')))


class CharacterStoreMixin:
    def character_work(self, owner, company, job_id):
        with self.connect() as c:
            self._owned(c, owner, company)
            job = c.execute("SELECT * FROM workflow_jobs WHERE id=? AND company_id=? AND node_key='characters' AND plan_id IS NOT NULL", (job_id, company)).fetchone()
            if not job:
                raise NotFound
            op = c.execute("SELECT * FROM studio_film_operations WHERE job_id=? AND revision=? AND kind='media'", (job_id, job['input_revision'])).fetchone()
            progress = json.loads(op['progress_json']) if op else {}
            history = [dict(r) for r in c.execute('SELECT * FROM studio_character_feedback WHERE job_id=? ORDER BY rowid DESC', (job_id,))]
            return dict(policy=policy(c, job_id), progress=progress, history=history,
                        billing=self.image_price(), wallet=self.credit_wallet(owner),
                        admin=c.execute("SELECT role='admin' FROM users WHERE id=?",(owner,)).fetchone()[0],
                        busy=bool(op and op['status'] == 'running'), operation_status=op['status'] if op else '')

    def configure_character_review(self, owner, company, job_id, revision, reviewer, criteria, max_revisions):
        with self.connect() as c:
            c.execute('BEGIN IMMEDIATE')
            self._owned(c, owner, company)
            self._configure_character_review(c, company, job_id, revision, reviewer, criteria, max_revisions)

    def _configure_character_review(self, c, company, job_id, revision, reviewer, criteria, max_revisions):
        criteria = criteria.strip()
        if reviewer not in ('user', 'manager') or not 1 <= len(criteria) <= 2000 or not 0 <= max_revisions <= 3:
            raise ValueError('Chọn người duyệt, tiêu chí (tối đa 2.000 ký tự) và 0–3 lần quản lý yêu cầu sửa.')
        job = c.execute("SELECT * FROM workflow_jobs WHERE id=? AND company_id=? AND node_key='characters'", (job_id, company)).fetchone()
        if not job:
            raise NotFound
        if job['input_revision'] != revision or job['status'] in ('done','rejected','archived'):
            raise ValueError('Phiên bản/trạng thái đã thay đổi. Tải lại công việc.')
        op = c.execute("SELECT * FROM studio_film_operations WHERE job_id=? AND revision=? AND kind='media'", (job_id, revision)).fetchone()
        if op and op['status'] == 'running':
            raise ValueError('Worker đang xử lý; chờ cập nhật rồi đổi người duyệt.')
        progress = json.loads(op['progress_json']) if op else {}
        if any(e.get('state') == 'approving' for e in progress.get('entries', [])):
            raise ValueError('Quyết định duyệt đang được gửi; cần hoàn tất trước khi đổi người duyệt.')
        c.execute('INSERT INTO studio_character_policy VALUES(?,?,?,?) ON CONFLICT(job_id) DO UPDATE SET reviewer=excluded.reviewer,criteria=excluded.criteria,max_revisions=excluded.max_revisions',
                  (job_id, reviewer, criteria, max_revisions))
        if op and op['status'] not in ('uncertain','error','succeeded','superseded'):
            c.execute('UPDATE studio_film_operations SET next_at=0 WHERE id=?', (op['id'],))

    def decide_character_image(self, owner, company, job_id, revision, code, candidate_id, decision, feedback):
        feedback = feedback.strip()
        if decision not in ('approve', 'changes') or len(feedback) > 2000 or decision == 'changes' and not feedback:
            raise ValueError('Ghi rõ góp ý (tối đa 2.000 ký tự) khi yêu cầu tạo lại.')
        with self.connect() as c:
            c.execute('BEGIN IMMEDIATE')
            self._owned(c, owner, company)
            job = c.execute("SELECT * FROM workflow_jobs WHERE id=? AND company_id=? AND node_key='characters'", (job_id, company)).fetchone()
            if not job:
                raise NotFound
            op = c.execute("SELECT * FROM studio_film_operations WHERE job_id=? AND revision=? AND kind='media'", (job_id, revision)).fetchone()
            if not op or job['input_revision'] != revision or job['status'] not in ('waiting_tool','review') or op['status'] == 'running':
                raise ValueError('Ảnh đang xử lý hoặc phiên bản đã đổi. Tải lại công việc.')
            progress = json.loads(op['progress_json'])
            entry = next((e for e in progress.get('entries', []) if e['code'] == code), None)
            if (progress.get('workflow') != 'characters_v2' or not entry or
                    entry['state'] not in (('review','failed') if decision == 'changes' else ('review',)) or entry.get('remote_job_id') != candidate_id):
                raise ValueError('Ảnh không còn chờ duyệt hoặc đã có bản mới; không áp dụng quyết định cũ.')
            audit(c, op, entry, decision, feedback, 'user:' + owner)
            entry.update(state='approving' if decision == 'approve' else 'changes', decision_actor='user:' + owner)
            if feedback:
                entry.setdefault('feedback', []).append(feedback)
            c.execute("UPDATE studio_film_operations SET progress_json=?,status='queued',next_at=0,error_text='' WHERE id=?", (json.dumps(progress, ensure_ascii=False), op['id']))
            c.execute("UPDATE workflow_jobs SET status='waiting_tool',error_text='Đã nhận quyết định ảnh; nhân viên đang tiếp tục.',updated_at=CURRENT_TIMESTAMP WHERE id=?", (job_id,))
            self._sync_workflow_office(c, job_id)

    def finish_character_work(self, op, progress):
        with self.connect() as c:
            c.execute('BEGIN IMMEDIATE')
            job = c.execute("SELECT * FROM workflow_jobs WHERE id=? AND input_revision=? AND status IN ('waiting_tool','review')", (op['job_id'], op['revision'])).fetchone()
            claim = c.execute("SELECT 1 FROM studio_film_operations WHERE id=? AND claim_token=? AND status='running'", (op['id'], op['claim_token'])).fetchone()
            if not job or not claim:
                raise ValueError('Lượt công việc đã thay đổi trước khi bàn giao ảnh.')
            entries = progress['entries']
            if not entries or not all(e['state'] in ('approved','reused') and e.get('asset_id') and e.get('version_id') for e in entries):
                raise ValueError('Chưa đủ phiên bản ảnh đã duyệt; không chuyển sang video.')
            manifest = dict(projectId=op['film_project_id'], files=[dict(kind='png', code=e['code'], name=e['name'],
                asset_id=e['asset_id'], version=e['version_id'], url=e.get('preview_url',''), reused=e['state']=='reused') for e in entries])
            text = 'Ảnh nhân vật đã duyệt trên Film Studio:\n' + json.dumps(manifest, ensure_ascii=False)
            from ai_neo.iso.runtime import owner_review
            gate = owner_review(c,job)
            c.execute("INSERT INTO workflow_runs(id,job_id,step_id,agent_id,result_text,review_mode,review_decision,input_revision) VALUES(?,?,?,?,?,'manual',?,?)",
                      (str(uuid4()), job['id'], job['step_id'], job['agent_id'], text, 'pending' if gate else 'approved', op['revision']))
            c.execute('UPDATE workflow_jobs SET result_text=?,error_text=\'\' WHERE id=?', (text, job['id']))
            if gate:
                c.execute("UPDATE workflow_jobs SET status='review',review_snapshot='manual',discord_notified=0 WHERE id=?",(job['id'],))
            else:
                self._pay_agent(c, job['company_id'], job['agent_id'], 4, 'Ảnh nhân vật đã duyệt', job_id=job['id'])
                self.advance_studio(c, job)
            paid = [item for entry in entries for item in [entry, *entry.get('history', [])] if item.get('remote_job_id')]
            measured = all(type(e.get('actual_cost')) in (int,float) and math.isfinite(e['actual_cost']) and e['actual_cost'] >= 0 for e in paid)
            actual = sum(e['actual_cost'] for e in paid) if measured else None
            billed=c.execute("SELECT COUNT(*),COALESCE(SUM(CASE WHEN status='charged' THEN sale_usd ELSE 0 END),0) FROM billing_image_purchases WHERE op_id=?",(op['id'],)).fetchone()
            if billed[0]:
                actual=billed[1]/1000000  # Customer expense; provider actuals stay on individual receipts.
            c.execute("UPDATE studio_film_operations SET status='succeeded',result_json=?,actual_usd=?,error_text='',updated_at=CURRENT_TIMESTAMP WHERE id=?", (json.dumps(manifest, ensure_ascii=False), actual, op['id']))
            self._sync_workflow_office(c, job['id'])
