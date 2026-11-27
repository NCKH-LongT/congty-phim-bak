"""Budget reservations, request accounting and verified evidence."""

import hashlib
import json
import math
from urllib.parse import urlsplit
from ai_neo.errors import NotFound
from ai_neo.model_limits import MAX_RESPONSE_CHARS
from ai_neo.model_pricing import text_cost
from ai_neo.studio_pipeline.contracts import NODE_MAP, uid
from ai_neo.studio_pipeline.attempts import unlimited_attempts
from ai_neo.studio_pipeline.handoff import parse_handoff
from ai_neo.studio_pipeline.input_limits import DEFAULT_INPUT_BYTES


class StudioRequestsMixin:
    def studio_request_rejected(self, job, message, *, film_operation=False):
        """Record an explicit provider rejection without treating it as an unknown timeout."""
        with self.connect() as connection:
            connection.execute('BEGIN IMMEDIATE')
            changed = connection.execute("""UPDATE studio_requests SET status='rejected',actual_usd=0,
                failure_kind='provider_rejected',recovery_state='closed',error_text=?
                WHERE id=? AND job_id=? AND status='running'""", (message[:1000],job['request_id'],job['id']))
            if changed.rowcount and not film_operation:
                connection.execute("""UPDATE workflow_jobs SET status='waiting_model',error_text=?,updated_at=CURRENT_TIMESTAMP
                    WHERE id=? AND input_revision=? AND status='running'""", (message[:1000],job['id'],job['input_revision']))
                self._sync_workflow_office(connection,job['id'])

    def cancel_studio_request_before_send(self, job, message):
        """Local validation failed before HTTP; release cost without scheduling DNS recovery."""
        with self.connect() as connection:
            connection.execute("""UPDATE studio_requests SET status='not_sent',actual_usd=0,
                failure_kind='validation',recovery_state='closed',retry_at='',error_text=?
                WHERE id=? AND job_id=? AND status='running'""", (message[:1000], job['request_id'], job['id']))

    def reserve_studio_request(self, connection, job):
        """Reserve worst-case text token cost BEFORE a call; one durable key per attempt."""
        plan = connection.execute('SELECT * FROM studio_plans WHERE id=?', (job['plan_id'],)).fetchone()
        purpose = job.get('request_purpose', 'work')
        attempts = connection.execute("SELECT COUNT(*) FROM studio_requests WHERE job_id=? AND revision=? AND purpose=? AND status<>'not_sent'", (job['id'], job['input_revision'], purpose)).fetchone()[0]
        sequence = connection.execute('SELECT COALESCE(MAX(attempt),0)+1 FROM studio_requests WHERE job_id=? AND revision=?',
                                      (job['id'], job['input_revision'])).fetchone()[0]
        reason = ''
        block_reason = ''
        local = urlsplit(job['base_url']).hostname in ('ollama', 'localhost', '127.0.0.1', 'host.docker.internal')
        in_rate, out_rate = job['input_cost_per_million'], job['output_cost_per_million']
        if not local and not (job['pricing_confirmed'] or in_rate + out_rate > 0):
            block_reason = 'missing_pricing'
            reason = (f"Model {job['model_name']} chưa có đơn giá vào/ra. Mở Model & nhân sự → Cập nhật đơn giá; "
                      "nếu dùng gói miễn phí, xác nhận 0/0. Lưu giá hoặc đổi model sẽ kiểm tra lại công việc.")
        # Reserve the exact output allowance sent on this attempt (including reasoning).
        output_tokens = job['output_tokens']
        grant = connection.execute('''SELECT approved_bytes FROM studio_input_reviews
            WHERE job_id=? AND revision=? AND model_id=? AND status='approved' ''',
            (job['id'], job['input_revision'], job['model_id'])).fetchone()
        # Byte count bounds the input estimate conservatively when an exact model tokenizer is unavailable.
        reserve = text_cost(job, max(80_000, grant['approved_bytes'] if grant else DEFAULT_INPUT_BYTES), output_tokens)
        spent = connection.execute('''SELECT COALESCE(SUM(COALESCE(q.actual_usd,q.reserved_usd)),0) FROM studio_requests q
            JOIN workflow_jobs j ON j.id=q.job_id JOIN studio_plans p ON p.id=j.plan_id WHERE p.company_id=? AND p.project_id=?''', (job['company_id'], plan['project_id'])).fetchone()[0]
        text_limit = json.loads(plan['budgets'])['text']
        if text_limit is not None and spent + reserve > float(text_limit) + 1e-9:
            block_reason = 'budget_limit'
            reason = 'Vượt ngân sách văn bản còn lại; cần chủ studio điều chỉnh hạn mức.'
        if attempts >= plan['max_attempts'] and not unlimited_attempts(connection, job['company_id']):
            block_reason = 'attempt_limit'
            reason = 'Đã hết số lần thử được phép cho phiên bản này.'
        if connection.execute("SELECT 1 FROM studio_requests WHERE job_id=? AND status='uncertain'", (job['id'],)).fetchone():
            block_reason = 'uncertain'
            reason = 'Chưa xác nhận được kết quả lượt gọi trước. Mở công việc để xem nguyên nhân và đối soát trước khi gọi lại.'
        if reason:
            connection.execute("UPDATE workflow_jobs SET status='blocked_budget',error_text=?,budget_block_reason=? WHERE id=?", (reason, block_reason, job['id']))
            self._report_token_gate(connection, job['id'])
            self._report_output_repair_gate(connection, job, reason)
            return None
        request_id = uid()
        previous = connection.execute('SELECT * FROM studio_requests WHERE job_id=? AND revision=? ORDER BY attempt DESC LIMIT 1',
                                      (job['id'], job['input_revision'])).fetchone()
        if previous and previous['status'] == 'not_sent' and previous['failure_kind'] == 'dns' and previous['recovery_state'] != 'retrying':
            self._recovery_report(connection, previous['id'], 'retrying')
        key = hashlib.sha256(f"{job['id']}:{job['input_revision']}:{sequence}:{job['model_name']}".encode()).hexdigest()
        connection.execute('''INSERT INTO studio_requests(id,job_id,revision,attempt,provider,model_name,request_key,status,reserved_usd,output_tokens,model_id)
            VALUES (?,?,?,?,?,?,?,'running',?,?,?)''', (request_id, job['id'], job['input_revision'], sequence, urlsplit(job['base_url']).hostname,
            job['model_name'], key, reserve, output_tokens, job['model_id']))
        connection.execute('UPDATE studio_requests SET purpose=? WHERE id=?', (purpose, request_id))
        return request_id

    def studio_request_result(self, job, usage=None, error='', provider_job_id='', response_text='', finish_reason=''):
        """Commit the response and token accounting once, in the same transaction."""
        cost = None
        if usage and any(usage.get(key) is not None for key in ('prompt_tokens', 'completion_tokens', 'total_tokens')):
            prompt = max(0, int(usage.get('prompt_tokens') or 0))
            output = max(0, int(usage.get('completion_tokens') or 0), int(usage.get('total_tokens') or 0) - prompt)
            cost = text_cost(job, prompt, output)
        with self.connect() as connection:
            connection.execute('BEGIN IMMEDIATE')
            cursor = connection.execute('''UPDATE studio_requests SET status=?,actual_usd=?,error_text=?,provider_job_id=?,response_text=?,finish_reason=?
                WHERE id=? AND status='running' ''', ('uncertain' if error else 'succeeded', cost, error[:1000],
                provider_job_id, response_text[:MAX_RESPONSE_CHARS], str(finish_reason or '')[:80], job['request_id']))
            if cursor.rowcount and not error:
                self._record_usage(connection, job, usage or {})
            if cursor.rowcount:
                self._finish_studio_recovery(connection, job, succeeded=not error)
                if error:
                    self._recovery_report(connection, job['request_id'], 'needs_review')

    def studio_job_requests(self, owner_id, company_id, job_id):
        with self.connect() as connection:
            self._owned(connection, owner_id, company_id)
            if not connection.execute('SELECT 1 FROM workflow_jobs WHERE id=? AND company_id=?', (job_id, company_id)).fetchone():
                raise NotFound
            return connection.execute('''SELECT q.*,g.to_tokens AS granted_tokens FROM studio_requests q
                LEFT JOIN studio_token_grants g ON g.request_id=q.id WHERE q.job_id=? ORDER BY q.rowid DESC''', (job_id,)).fetchall()

    def reconcile_studio_request(self, owner_id, company_id, request_id, provider_job_id, cost):
        if not provider_job_id.strip() or not math.isfinite(cost) or cost < 0:
            raise ValueError('Ghi mã job/biên nhận và chi phí đã kiểm từ nhà cung cấp.')
        with self.connect() as connection:
            connection.execute('BEGIN IMMEDIATE')
            self._owned(connection, owner_id, company_id)
            request = connection.execute('''SELECT q.job_id FROM studio_requests q JOIN workflow_jobs j ON j.id=q.job_id
                WHERE q.id=? AND j.company_id=? AND q.status='uncertain' ''', (request_id, company_id)).fetchone()
            if not request:
                raise ValueError('Lượt gọi không còn chờ đối soát.')
            cursor = connection.execute('''UPDATE studio_requests SET status='reconciled',provider_job_id=?,actual_usd=?
                WHERE id=? AND status='uncertain' AND job_id IN (SELECT id FROM workflow_jobs WHERE company_id=?)''',
                (provider_job_id[:200], cost, request_id, company_id))
            if cursor.rowcount != 1:
                raise ValueError('Lượt gọi không còn chờ đối soát.')
            self._recovery_report(connection, request_id, 'closed')
            job_id = request['job_id']
            if not connection.execute("SELECT 1 FROM studio_requests WHERE job_id=? AND status='uncertain'", (job_id,)).fetchone():
                connection.execute("""UPDATE workflow_jobs SET status='error',budget_block_reason='',
                    error_text='Đã đối soát lượt gọi cũ. Bấm Chạy lại để tạo lượt mới; lượt mới có thể phát sinh chi phí.',
                    updated_at=CURRENT_TIMESTAMP WHERE id=? AND status IN ('error','blocked_budget')""", (job_id,))
                self._sync_workflow_office(connection, job_id)
            return job_id

    def studio_job_context(self, connection, job):
        plan = connection.execute('SELECT * FROM studio_plans WHERE id=?', (job['plan_id'],)).fetchone()
        inputs = connection.execute('''SELECT p.id,p.input_revision,p.result_text,s.name AS step_name
            FROM studio_dependencies d JOIN workflow_jobs p ON p.id=d.requires_id JOIN workflow_steps s ON s.id=p.step_id
            WHERE d.job_id=? AND p.status='done' ORDER BY s.position''', (job['id'],)).fetchall()
        packet = {'task_id': job['id'], 'project_id': plan['project_id'], 'episode': plan['episode'], 'shot_group': plan['shot_group'],
                  'shot': plan['shot'], 'input_revision': job['input_revision'], 'inputs': [dict(row) for row in inputs],
                  'review_mode': self._workflow_review_mode(connection, job), 'budgets_usd': json.loads(plan['budgets']),
                  'clarifications': []}
        if job['node_key']=='shots' and inputs:
            from ai_neo.film_sync.review_sync import script_episodes
            from ai_neo.film_sync.protocol import FilmWait
            try:
                packet['approved_script_episodes']=script_episodes({'title':plan['title'],'payload':{
                    'node':'episode','content':inputs[0]['result_text'],'episode':plan['episode']}})
            except FilmWait:
                pass  # Existing output validation reports missing/ambiguous scope.
        target = connection.execute('''SELECT target_json FROM studio_film_targets
            WHERE job_id=? AND revision=? AND project_id=?''',
            (job['id'], job['input_revision'], plan['film_project_id'])).fetchone()
        if target:
            packet['filmTarget'] = json.loads(target[0])
        repair = self.output_repair_context(connection, job)
        if repair:
            packet['output_repair'] = repair
        proposals = {}
        for run in connection.execute("SELECT result_text,feedback,input_revision FROM workflow_runs "
            "WHERE job_id=? AND review_decision='answered' ORDER BY rowid", (job['id'],)):
            original = parse_handoff(run['result_text'], dict(job) | {'input_revision': run['input_revision']})
            proposal = original['output']
            item = {'revision': run['input_revision'], 'questions': original['missing'], 'answer': run['feedback']}
            if proposal in proposals:
                item['proposal_revision'] = proposals[proposal]
            else:
                item['proposal'] = proposal
                proposals[proposal] = run['input_revision']
            packet['clarifications'].append(item)
        # Answers and review notes from completed prerequisites belong to the film brief,
        # not only to the agent who asked. Direct descendants and later departments need them.
        guidance = []
        history = connection.execute('''WITH RECURSIVE lineage(id) AS (
            SELECT ? UNION SELECT d.requires_id FROM studio_dependencies d JOIN lineage l ON d.job_id=l.id
        ) SELECT r.result_text,r.feedback,r.input_revision,r.review_decision,j.id AS source_job_id,
            j.project_id,j.status,s.name AS step_name,r.created_at
          FROM workflow_runs r JOIN workflow_jobs j ON j.id=r.job_id
          JOIN workflow_steps s ON s.id=r.step_id
          WHERE j.id IN (SELECT id FROM lineage) AND (j.id=? OR j.status='done')
            AND r.review_decision IN ('answered','approved','auto_passed')
          ORDER BY r.rowid''', (job['id'], job['id'])).fetchall()
        from ai_neo.studio_pipeline.questions import clarification_questions
        for item in history:
            if not (item['feedback'] or '').strip():
                continue
            if item['review_decision'] == 'answered':
                source = {'id': item['source_job_id'], 'project_id': item['project_id'],
                          'input_revision': item['input_revision']}
                original = parse_handoff(item['result_text'], source)
                questions = [entry['question'] for entry in clarification_questions(original)]
                guidance.append((item['created_at'], {'step': item['step_name'], 'kind': 'answer',
                                                      'questions': questions, 'text': item['feedback']}))
            else:
                guidance.append((item['created_at'], {'step': item['step_name'], 'kind': 'review_note',
                                                      'questions': [], 'text': item['feedback']}))
        directives = connection.execute('''WITH RECURSIVE lineage(id) AS (
            SELECT ? UNION SELECT d.requires_id FROM studio_dependencies d JOIN lineage l ON d.job_id=l.id
        ) SELECT d.kind,d.text,d.created_at,s.name AS step_name
          FROM studio_user_directives d JOIN workflow_jobs j ON j.id=d.job_id
          JOIN workflow_steps s ON s.id=j.step_id
          WHERE d.job_id IN (SELECT id FROM lineage) AND (j.id=? OR j.status='done')
            AND d.plan_revision=? ORDER BY d.rowid''',
            (job['id'], job['id'], plan['revision'])).fetchall()
        for item in directives:
            guidance.append((item['created_at'], {'step': item['step_name'], 'kind': item['kind'],
                                                  'questions': [], 'text': item['text']}))
        packet['user_guidance'] = [item for _, item in sorted(guidance, key=lambda entry: entry[0])]
        return packet, [dict(row) for row in inputs]

    def finish_studio_preparation(self, job, result):
        """No configured media executor: save an immutable packet and stop with an actionable reason."""
        needed = NODE_MAP[job['node_key']][5]
        reasons = {
            'image': 'Cần PNG thật, catalog ID/variant/model/job từ MCP Seedream hoặc model ảnh đã cấp.',
            'mapping': 'Cần preview mapping hết unresolved, revision mới nhất và xác nhận duyệt asset trên Liêm AI Maker.',
            'video': 'Cần adapter video được cấp, take MP4 thật, job ID, actual_duration và QC.',
            'edit': 'Cần take được chọn, timeline đã khóa, track lời và SRT/VTT từ audio thật khi bật phụ đề.',
            'music': 'Cần nhạc có quyền dùng, cue sheet và track nhạc đã cắt theo timeline khóa.',
            'master': 'Cần MP4 đã render và QC, đúng timeline/nhạc/phụ đề. Không tự phát hành.',
        }
        with self.connect() as connection:
            current = connection.execute("SELECT * FROM workflow_jobs WHERE id=? AND status='running' AND input_revision=?", (job['id'], job['input_revision'])).fetchone()
            if not current:
                return
            connection.execute('''INSERT INTO workflow_runs(id,job_id,step_id,agent_id,result_text,review_mode,review_decision,input_revision)
                VALUES (?,?,?,?,?,?,'prepared',?)''', (uid(), job['id'], job['step_id'], job['agent_id'], result, current['review_snapshot'], job['input_revision']))
            connection.execute("UPDATE workflow_jobs SET status='waiting_tool',result_text=?,error_text=?,updated_at=CURRENT_TIMESTAMP WHERE id=?",
                               (result, reasons[needed], job['id']))
            self._sync_workflow_office(connection, job['id'])

    def supply_studio_evidence(self, owner_id, company_id, job_id, revision, manifest, *, auto_verified_op=None):
        """Owner-attested external handoff: remains manual even when internal policy is auto.

        No automatic claim is made about remote files or external approvals. This
        fallback explicitly asks the owner to inspect the source and review it.
        """
        if not isinstance(manifest, dict) or not manifest.get('files') or not manifest.get('provider_job_id'):
            raise ValueError('Manifest cần files và provider_job_id; không dùng câu trả lời văn bản thay file.')
        files = manifest['files']
        if not isinstance(files, list) or len(files) > 100:
            raise ValueError('Danh sách file không hợp lệ.')
        for item in files:
            if not isinstance(item, dict) or not all(item.get(key) for key in ('url', 'version', 'asset_id', 'kind')):
                raise ValueError('Mỗi file cần url, version, asset_id và kind.')
            if not isinstance(item['url'], str) or urlsplit(item['url']).scheme != 'https':
                raise ValueError('Đường dẫn file ngoài phải dùng HTTPS.')
        with self.connect() as connection:
            connection.execute('BEGIN IMMEDIATE')
            self._owned(connection, owner_id, company_id)
            job = connection.execute('SELECT * FROM workflow_jobs WHERE id=? AND company_id=? AND plan_id IS NOT NULL', (job_id, company_id)).fetchone()
            if not job or job['status'] != 'waiting_tool' or job['input_revision'] != revision:
                raise ValueError('Phiên bản hoặc trạng thái đã thay đổi.')
            if auto_verified_op is not None:
                op = connection.execute("SELECT payload FROM studio_film_operations WHERE id=? AND job_id=? AND revision=? AND claim_token=? AND status='running'",
                    (auto_verified_op['id'],job_id,revision,auto_verified_op['claim_token'])).fetchone()
                if not op or json.loads(op['payload']).get('packet', {}).get('auto_media_review') is not True:
                    raise ValueError('Chưa có quyền tự duyệt media cho đúng lượt đang chạy.')
            required = NODE_MAP[job['node_key']][5]
            kinds = {item['kind'] for item in files}
            if required == 'image' and kinds != {'png'} or required in ('video', 'master') and 'mp4' not in kinds:
                raise ValueError('Thiếu PNG/MP4 theo sản phẩm bàn giao của bước.')
            if required in ('video', 'master') and (not isinstance(manifest.get('actual_duration'), (float, int)) or not math.isfinite(manifest['actual_duration']) or manifest['actual_duration'] <= 0):
                raise ValueError('Cần actual_duration dương của clip thật.')
            if required == 'mapping' and (manifest.get('unresolved') != [] or not manifest.get('external_revision') or manifest.get('external_approval') != 'approved'):
                raise ValueError('Mapping cần unresolved rỗng, external_revision và external_approval=approved đã kiểm trên web.')
            if required == 'edit' and not manifest.get('locked_timeline') or required == 'music' and not manifest.get('license'):
                raise ValueError('Thiếu timeline khóa hoặc giấy phép nhạc.')
            packet = json.dumps(manifest, ensure_ascii=False, indent=2)
            if len(packet) > 50000:
                raise ValueError('Manifest quá dài.')
            connection.execute('INSERT INTO studio_evidence(id,job_id,revision,manifest,verified_by) VALUES (?,?,?,?,?)',
                               (uid(), job_id, revision, packet, owner_id))
            from ai_neo.iso.runtime import owner_review
            automatic = auto_verified_op is not None and not owner_review(connection,job)
            result = ('Bàn giao từ nguồn ngoài — hệ thống đã kiểm tra biên nhận và tự duyệt:\n' if automatic else
                      'Bàn giao từ nguồn ngoài — chờ chủ studio kiểm tra file và duyệt:\n') + packet
            connection.execute('''INSERT INTO workflow_runs(id,job_id,step_id,agent_id,result_text,review_mode,review_decision,input_revision)
                VALUES (?,?,?,?,?,?,?,?)''', (uid(), job_id, job['step_id'], job['agent_id'], result,
                  'auto' if automatic else 'manual', 'auto_passed' if automatic else 'pending', revision))
            connection.execute("UPDATE workflow_jobs SET status='review',result_text=?,review_snapshot=?,error_text='',discord_notified=0 WHERE id=?",
                               (result, 'auto' if automatic else 'manual', job_id))
            if automatic:
                self._pay_agent(connection, company_id, job['agent_id'], 4, 'Tự duyệt media có biên nhận', job_id=job_id)
                self._advance(connection, job)
            self._sync_workflow_office(connection, job_id)
