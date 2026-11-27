"""A director's explicit request operates on owned, current workflow revisions."""

import json
import re
import time
from ai_neo.agent_memory.common import normalized
from ai_neo.film_sync.character_store import policy as character_policy
from ai_neo.film_sync.character_recovery import restricted_byteplus_error, released_failure_receipt


def supervision_intent(question):
    text = normalized(question.strip())
    if re.match(r'^(neu|gia su|tai sao|lam sao|co the|ban co the)\b', text):
        return False
    if re.search(r'\b(dung|khong|chua|khoan)\s+(kiem tra|hoi thuc|don doc|duyet)', text):
        return False
    return bool(re.search(r'\b(kiem tra|hoi thuc|don doc|thuc day|theo doi)\b', text)
                and re.search(r'\b(nhan vien|workflow|cong viec|du an|ke hoach|phim)\b', text))


def supervise(store, c, company, director, question):
    """Delegate reviews and queue one bounded prompt repair for confirmed failures."""
    agent = c.execute("SELECT 1 FROM agents WHERE id=? AND company_id=? AND status='active' AND studio_key='studio_director'", (director, company)).fetchone()
    if not agent or not supervision_intent(question):
        raise ValueError('Yêu cầu giám sát không hợp lệ.')
    text = normalized(question)
    urge = bool(re.search(r'\b(hoi thuc|don doc|thuc day)\b', text))
    allow_review = not re.search(r'\b(dung|khong|chua|khoan)\s+(?:tu\s+|tu dong\s+|cho\s+|giao\s+)?duyet\b|\bchi\s+(?:kiem tra|bao cao)\b', text)
    plans = c.execute('SELECT id,title FROM studio_plans WHERE company_id=?', (company,)).fetchall()
    named = [p for p in plans if normalized(p['title']).strip() and normalized(p['title']).strip() in text]
    if len(named) > 1:
        return {'answer': 'Có nhiều kế hoạch trùng tên; hãy cho biết kế hoạch cụ thể để tôi kiểm tra đúng.', 'delegated': [], 'issues': []}
    # If a specific film is named but not found, do not silently act on every project.
    scope = re.search(r'\b(?:phim|du an|ke hoach)\s+(.+)', text)
    generic = r'^(?:cua|dang|trong|hien|nay|do|va|hoac|can|chua|tat ca|moi|cac|nhan vien|workflow|cong viec)\b'
    if not named and scope and not re.match(generic, scope[1]):
        return {'answer': 'Tôi chưa xác định được dự án này; hãy cho biết đúng tên kế hoạch.', 'delegated': [], 'issues': []}
    staff = c.execute("SELECT id,name FROM agents WHERE company_id=? AND status='active' AND studio_key<>'' AND studio_key<>'studio_director'", (company,)).fetchall()
    staff_text = re.sub(re.escape(named[0]['title']), '', question, flags=re.I) if named else question
    selected = [a for a in staff if re.search(r'(?<!\w)' + re.escape(a['name']) + r'(?!\w)', staff_text)]
    sql = """SELECT j.*,a.name AS agent_name FROM workflow_jobs j LEFT JOIN agents a ON a.id=j.agent_id
        WHERE j.company_id=? AND j.plan_id IS NOT NULL AND j.status NOT IN ('done','rejected','cancelled','archived')"""
    args = [company]
    if named:
        sql += ' AND j.plan_id=?'
        args.append(named[0]['id'])
    if selected:
        sql += ' AND j.agent_id IN (' + ','.join('?' for _ in selected) + ')'
        args.extend(a['id'] for a in selected)
    jobs = c.execute(sql + ' ORDER BY j.updated_at,j.id', args).fetchall()
    delegated, issues, active, urged, blocked = [], [], 0, 0, 0
    for job in jobs:
        label = f"{job['title']} ({job['agent_name'] or 'chưa có nhân viên'})"
        link = f"/companies/{company}/workflow/jobs/{job['id']}"
        if job['status'] == 'blocked':
            blocked += 1
            continue
        if job['status'] in ('queued', 'running'):
            store._sync_workflow_office(c, job['id'])
            active += 1
            if urge and job['status'] == 'queued':
                c.execute('''INSERT INTO studio_urged_jobs(job_id,revision,requested_at) VALUES(?,?,?)
                    ON CONFLICT(job_id) DO UPDATE SET revision=excluded.revision,requested_at=excluded.requested_at''',
                    (job['id'],job['input_revision'],int(time.time())))
                urged += 1
            continue
        op = c.execute("SELECT * FROM studio_film_operations WHERE job_id=? AND revision=? AND kind='media' ORDER BY rowid DESC LIMIT 1", (job['id'],job['input_revision'])).fetchone()
        if op and op['status'] not in ('running','uncertain','error','succeeded','superseded'):
            progress = json.loads(op['progress_json'] or '{}')
            entries = progress.get('entries', [])
            if (allow_review and job['node_key'] == 'characters' and progress.get('workflow') == 'characters_v2'
                    and any(e.get('state') == 'review' and not e.get('needs_user') for e in entries)
                    and all(e.get('state') in ('review','failed','approved','reused') for e in entries)):
                current = character_policy(c, job['id'])
                revisions = current['max_revisions'] if current['reviewer'] == 'manager' else 0
                store._configure_character_review(c, company, job['id'], job['input_revision'], 'manager', current['criteria'], revisions)
                delegated.append({'title':label, 'url':link, 'action':'Giao quản lý kiểm ảnh và đồng bộ quyết định với Film Studio'})
            draft = c.execute('SELECT * FROM studio_catalog_drafts WHERE op_id=?', (op['id'],)).fetchone()
            if allow_review and draft and draft['state'] in ('prepared','review') and job['status'] == 'waiting_tool':
                c.execute("UPDATE studio_catalog_drafts SET state='review',reviewer='manager',decision_actor=?,feedback='' WHERE op_id=?", ('director:'+director,op['id']))
                c.execute("UPDATE studio_film_operations SET status='queued',next_at=0,error_text='' WHERE id=?", (op['id'],))
                delegated.append({'title':label, 'url':link, 'action':'Giao quản lý kiểm danh mục'})
            failed = [e for e in entries if e.get('state') == 'failed' or e.get('needs_user')]
            repair_codes = []
            requested_codes = set(re.findall(r'\bc\d{2}\b', text, flags=re.I))
            if (job['node_key'] == 'characters' and progress.get('workflow') == 'characters_v2'
                    and op['status'] == 'waiting_review' and job['status'] in ('waiting_tool','review')):
                for e in failed:
                    if (restricted_byteplus_error(e.get('error')) and released_failure_receipt(c, op, e)
                            and not e.get('provider_repair_attempted')
                            and (not requested_codes or str(e.get('code','')).casefold() in requested_codes)):
                        e['state'] = 'repair_pending'
                        repair_codes.append(str(e['code']))
                if repair_codes:
                    c.execute("UPDATE studio_film_operations SET progress_json=?,status='queued',next_at=0,error_text='' WHERE id=?",
                              (json.dumps(progress, ensure_ascii=False), op['id']))
                    c.execute("UPDATE workflow_jobs SET status='waiting_tool',error_text=? WHERE id=?",
                              ('Phó giám đốc đang đánh giá và sửa prompt BytePlus cho ' + ', '.join(repair_codes), job['id']))
                    store._sync_workflow_office(c, job['id'])
                    delegated.append({'title':label, 'url':link,
                                      'action':'Phó giám đốc sửa prompt BytePlus cho '+', '.join(repair_codes)+' trước khi thử lại'})
            for e in failed:
                if str(e.get('code','')) in repair_codes:
                    continue
                reason = str(e.get('error') or 'Cần bạn kiểm tra ảnh hoặc đầu vào.')[:600]
                issues.append({'title':label+' · '+str(e.get('code','')), 'url':link, 'reason':reason})
        if not any(item['url'] == link for item in delegated) and not any(item['url'] == link for item in issues):
            reason = job['error_text'] or (op['error_text'] if op else '') or ('Bản nháp cần người dùng duyệt.' if job['status'] == 'review' else 'Cần kiểm tra trạng thái công việc.')
            issues.append({'title':label, 'url':link, 'reason':reason[:600]})
    lines = [f'Đã kiểm tra {len(jobs)} công việc; {active} công việc đang chạy hoặc chờ worker.']
    if blocked:
        lines.append(f'{blocked} bước đang đợi đầu vào từ các bước trước.')
    if urged:
        lines.append(f'Đã ưu tiên {urged} công việc đang xếp hàng trong 5 phút; worker vẫn kiểm tra model, ngân sách và đầu vào.')
    lines += [f"• {x['title']}: {x['action']}. {x['url']}" for x in delegated]
    lines += [f"• Cần xử lý: {x['title']}: {x['reason']} {x['url']}" for x in issues[:20]]
    if len(issues)>20:
        lines.append(f'Còn {len(issues)-20} việc cần xem trong Công việc & kết quả.')
    lines.append('Ảnh và danh mục đủ điều kiện có thể giao quản lý kiểm thực tế; BytePlus 400 về bản quyền chỉ được sửa prompt và thử thêm một lượt khi giữ đúng yêu cầu, quyền và ngân sách. Lỗi khác vẫn cần xử lý riêng.')
    answer = '\n'.join(lines)
    store._mail(c, company, director, 'director_workflow', 'Phó giám đốc kiểm tra workflow', answer)
    return {'answer':answer, 'delegated':delegated, 'issues':issues, 'active':active, 'urged':urged, 'blocked':blocked}
