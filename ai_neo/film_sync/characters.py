"""Durable character preparation, reuse, generation, visual review and handoff."""

import json
import math
from urllib.parse import urlsplit
from .protocol import FilmWait, object_result, project_result
from .png_upload import checkpoint
from .character_prompts import prepare_characters, refine_prompt, repair_restricted_prompt, visual_review
from .character_review import asset_catalog, approved_version, approve_candidate
from .character_store import policy, audit
from .character_recovery import restricted_byteplus_error, released_failure_receipt, record_lesson


def resumable_characters(progress):
    return (progress.get('workflow') == 'characters_v2' and
            all(e.get('state') in ('pending','generating','review','approving','changes','refining',
                                   'repair_pending','approved','reused','failed')
                for e in progress.get('entries', [])))


def save_decision(store, op, progress, entry, result, actor):
    with store.connect() as c:
        c.execute('BEGIN IMMEDIATE')
        claim = c.execute("SELECT 1 FROM studio_film_operations WHERE id=? AND claim_token=? AND status='running'", (op['id'], op['claim_token'])).fetchone()
        if not claim:
            raise ValueError('Lượt kiểm ảnh đã thay đổi.')
        audit(c, op, entry, result['decision'], result['feedback'], actor)
        entry['qc'] = result
        entry['decision_actor'] = actor
        if result['decision'] == 'approve':
            entry['state'] = 'approving'
        elif result['decision'] == 'changes':
            entry.setdefault('feedback', []).append(result['feedback'])
            entry['state'] = 'changes'
        else:
            entry['needs_user'] = True
        c.execute('UPDATE studio_film_operations SET progress_json=? WHERE id=?', (json.dumps(progress, ensure_ascii=False), op['id']))


def run_characters(store, client, op):
    progress = json.loads(op['progress_json'])
    if progress and progress.get('workflow') != 'characters_v2':
        raise ValueError('Bộ ảnh thuộc phiên xử lý khác; không đổi tuyến khi đang chạy.')
    if not progress:
        progress = dict(workflow='characters_v2', entries=[])
        checkpoint(store, op, progress)
    with store.connect() as c:
        settings = policy(c, op['job_id'])
        c.execute('INSERT OR IGNORE INTO studio_character_policy(job_id,reviewer,criteria,max_revisions) VALUES(?,?,?,?)',
                  (op['job_id'],settings['reviewer'],settings['criteria'],settings['max_revisions']))
        manager = store._studio_manager(c, op['company_id'])
    if not progress['entries']:
        progress['entries'] = prepare_characters(store, op, asset_catalog(client, op['film_project_id']))
        checkpoint(store, op, progress)
    # A confirmed provider rejection is assessed before unrelated image reviews.
    for entry in sorted(progress['entries'], key=lambda item: item.get('state') != 'repair_pending'):
        state = entry['state']
        if state in ('approved','reused'):
            continue
        if state == 'submitting':
            with store.connect() as c:
                receipt=c.execute('SELECT remote_job_id FROM billing_image_purchases WHERE id=? AND company_id=? AND project_id=?',
                    (entry.get('purchase_id'),op['company_id'],op['film_project_id'])).fetchone()
            if receipt and receipt['remote_job_id']:
                entry.update(state='generating',remote_job_id=receipt['remote_job_id'])
                checkpoint(store,op,progress)
                state='generating'
            else:
                client.write_started = True
                raise ValueError('Lượt tạo ảnh đã gửi nhưng chưa lưu được mã job. Cần đối soát; không tạo thêm ảnh.')
        if state == 'repair_pending':
            answer = repair_restricted_prompt(store, op, entry)
            entry['provider_repair_attempted'] = True
            entry['repair_reason'] = answer['reason']
            if answer['decision'] == 'needs_owner':
                entry['state'] = 'failed'
                entry['needs_owner'] = True
                checkpoint(store, op, progress)
                raise FilmWait('Phó giám đốc cần chủ công ty xác nhận quyền hoặc thay đổi tạo hình trước khi tạo lượt ảnh mới.', 'waiting_review')
            entry.setdefault('history', []).append({k: entry.get(k) for k in
                ('attempt','remote_job_id','prompt','error','purchase_id','price_credits','price_usd','actual_cost')})
            entry['attempt'] += 1
            entry['prompt'] = answer['prompt']
            for key in ('remote_job_id','preview_url','qc','needs_user','needs_owner','actual_cost',
                        'approval_receipt','purchase_id','price_credits','price_usd','error'):
                entry.pop(key, None)
            entry['state'] = 'pending'
            checkpoint(store, op, progress)
            state = 'pending'
        if state in ('changes','refining'):
            if state == 'changes':
                entry['history'].append({k: entry.get(k) for k in ('attempt','remote_job_id','preview_url','prompt','qc','feedback','actual_cost')})
                entry['attempt'] += 1
                entry['state'] = 'refining'
                checkpoint(store, op, progress)
            entry['prompt'] = refine_prompt(store, op, entry)
            for key in ('remote_job_id','preview_url','qc','needs_user','actual_cost','approval_receipt'):
                entry.pop(key, None)
            entry['state'] = 'pending'
            checkpoint(store, op, progress)
            state = 'pending'
        if state == 'pending':
            # Only the first version may reuse an existing approved image. A requested
            # change must produce a new candidate, never silently reuse the rejected one.
            available = approved_version(asset_catalog(client, op['film_project_id']), entry)
            existing = available if entry['attempt'] == 1 else None
            if existing:
                asset, version = existing
                entry.update(state='reused', asset_id=asset['id'], version_id=version['versionId'])
                checkpoint(store, op, progress)
                continue
            from ai_neo.studio_pipeline.attempts import unlimited_attempts
            with store.connect() as c:
                limit = c.execute('SELECT max_attempts FROM studio_plans WHERE id=?', (op['plan_id'],)).fetchone()[0]
                allowed = unlimited_attempts(c, op['company_id']) or entry['attempt'] <= limit
            if not allowed:
                raise FilmWait('Đã đạt số lần tạo ảnh được cấp. Xin tăng lượt trong công việc trước khi tiếp tục.', 'waiting_review')
            # Use the supported direct tool: explicit prompt/name/code, independent
            # of an image prompt catalog which would otherwise block character creation.
            args = dict(projectId=op['film_project_id'], provider='byteplus', model='dola-seedream-5-0-flash-260915',
                prompt=entry['prompt'], logicalId=entry['code'], name=entry['name'], type='CHARACTER',
                confirmPaid=True, idempotencyKey=f"{op['id']}:{entry['code']}:{entry['attempt']}")
            client.require('film_generate_image', args)
            client.require('film_get_generation_job', ('projectId','jobId'))
            try:
                purchase = store.hold_image_credit(op['owner_id'],op['company_id'],args,op=op)
            except ValueError as error:
                raise FilmWait(str(error),'waiting_review') from error
            entry['purchase_id'] = purchase['id']
            entry['price_credits'] = purchase['credits']
            entry['price_usd'] = purchase['sale_usd'] / 1000000
            entry['state'] = 'submitting'
            checkpoint(store, op, progress)
            with store.connect() as c:
                c.execute("UPDATE studio_film_operations SET request_sent=1 WHERE id=? AND claim_token=? AND status='running'", (op['id'],op['claim_token']))
            result = object_result(client.call('film_generate_image', args, write=True))
            if not isinstance(result.get('id'), str) or not result['id'] or result.get('projectId') != op['film_project_id']:
                raise ValueError('Film Studio chưa trả mã job ảnh của đúng dự án; không tự gọi lại.')
            store.image_purchase_receipt(purchase['id'],result)
            entry.update(state='generating', remote_job_id=result['id'])
            checkpoint(store, op, progress)
            raise FilmWait(f"Đang tạo ảnh {entry['code']} · {entry['name']} trên Film Studio.", 'polling')
        if state == 'generating':
            result = project_result(client.call('film_get_generation_job', dict(projectId=op['film_project_id'], jobId=entry['remote_job_id'])), op['film_project_id'])
            if result.get('jobId') != entry['remote_job_id']:
                raise ValueError('Biên nhận không khớp lượt tạo ảnh.')
            store.settle_image_credit(op['owner_id'],op['company_id'],op['film_project_id'],result)
            if result.get('status') == 'failed':
                entry.update(state='failed', error=str(result.get('error') or 'Tạo ảnh thất bại'))
                with store.connect() as c:
                    settled = released_failure_receipt(c, op, entry)
                if restricted_byteplus_error(entry['error']) and settled and not entry.get('provider_repair_attempted'):
                    entry['state'] = 'repair_pending'
                    checkpoint(store, op, progress)
                    raise FilmWait('BytePlus từ chối prompt; phó giám đốc sẽ đọc đầu vào đã duyệt và sửa một lần có kiểm soát.', 'polling')
                checkpoint(store, op, progress)
                raise FilmWait('Ảnh thất bại trên Film Studio; mở công việc và yêu cầu tạo bản mới.', 'waiting_review')
            if result.get('status') != 'succeeded':
                raise FilmWait(f"Film Studio đang xử lý ảnh {entry['code']}.", 'polling')
            files = result.get('files') or []
            if len(files) != 1 or files[0].get('kind') != 'png' or result.get('provider') != 'seedream':
                raise ValueError('Chưa có đúng một PNG Seedream để duyệt.')
            url = urlsplit(files[0].get('url',''))
            if url.scheme != 'https' or not url.hostname or url.username or url.password:
                raise ValueError('URL ảnh từ Film Studio không hợp lệ.')
            entry.update(state='review', preview_url=files[0]['url'])
            if type(result.get('actualCostUsd')) in (int,float) and math.isfinite(result['actualCostUsd']) and result['actualCostUsd'] >= 0:
                entry['actual_cost'] = result['actualCostUsd']
            checkpoint(store, op, progress)
            if entry.get('provider_repair_attempted'):
                record_lesson(store, op)
            state = 'review'
        if state == 'review' and settings['reviewer'] == 'manager' and not entry.get('needs_user'):
            try:
                answer = visual_review(store, client, op, entry, settings['criteria'])
            except Exception as error:
                answer = dict(decision='human', feedback=('Quản lý chuyển bạn duyệt: ' + str(error))[:2000])
            if answer['decision'] == 'changes' and entry['attempt'] > settings['max_revisions']:
                answer = dict(answer, decision='human', feedback='Đã đạt hạn mức sửa tự động. ' + answer['feedback'][:1900])
            answer['criteria'] = settings['criteria']
            save_decision(store, op, progress, entry, answer, 'manager:' + str(manager or 'An'))
            state = entry['state']
        if state == 'approving':
            asset, version = approve_candidate(client, op, entry, progress)
            entry.update(state='approved', asset_id=asset['id'], version_id=version['versionId'])
            checkpoint(store, op, progress)
    if all(e['state'] in ('approved','reused') for e in progress['entries']):
        store.finish_character_work(op, progress)
        return
    if any(e['state'] in ('changes','refining','pending','generating') for e in progress['entries']):
        raise FilmWait('Nhân viên đang tiếp tục bộ ảnh theo góp ý đã ghi nhận.', 'polling')
    if all(e['state'] in ('review','failed','approved','reused') for e in progress['entries']):
        with store.connect() as c:
            c.execute("""UPDATE workflow_jobs SET status='review',review_snapshot='manual',
                error_text='Chốt từng ảnh hoặc góp ý trong khung Ảnh nhân vật.',updated_at=CURRENT_TIMESTAMP
                WHERE id=? AND input_revision=? AND status IN ('waiting_tool','review')""", (op['job_id'],op['revision']))
            store._sync_workflow_office(c, op['job_id'])
    raise FilmWait('Ảnh nhân vật đã có bản xem trước. Chốt ảnh, giao quản lý duyệt hoặc góp ý tạo bản tiếp theo.', 'waiting_review')
