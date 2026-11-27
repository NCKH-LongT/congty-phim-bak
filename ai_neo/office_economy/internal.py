"""Bounded company-local clarification between office agents."""

import json
from uuid import uuid4

SCHEMA = '''
CREATE TABLE IF NOT EXISTS office_internal_questions (
 id TEXT PRIMARY KEY,
 company_id TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
 parent_task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
 child_task_id TEXT UNIQUE REFERENCES tasks(id) ON DELETE CASCADE,
 target_department_id TEXT NOT NULL REFERENCES departments(id) ON DELETE CASCADE,
 question TEXT NOT NULL,
 status TEXT NOT NULL CHECK(status IN ('asked','answered','unresolved')),
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 answered_at TEXT
);
CREATE INDEX IF NOT EXISTS office_internal_parent ON office_internal_questions(parent_task_id,created_at);
'''


def parse_response(content):
    """Keep plain-text provider output compatible with older workers."""
    try:
        item = json.loads(content)
    except (ValueError, TypeError):
        return 'result', str(content), '', []
    if not isinstance(item, dict):
        return 'result', str(content), '', []
    if item.get('type') == 'clarify' and isinstance(item.get('question'), str):
        proposed = item.get('options', [])
        options = list(dict.fromkeys(value.strip() for value in proposed
            if isinstance(value,str) and 3 <= len(value.strip()) <= 120))[:3] if isinstance(proposed,list) else []
        return 'clarify', item['question'].strip()[:1000], str(item.get('department_id', '')), options
    if item.get('type') == 'result' and isinstance(item.get('result'), str):
        return 'result', item['result'].strip(), '', []
    return 'result', str(content), '', []


def ask(store, db, task, target_id, question, options=()):
    """Queue exactly one internal answer, or escalate once after bounded attempts."""
    count = db.execute('SELECT COUNT(*) FROM office_internal_questions WHERE parent_task_id=?', (task['id'],)).fetchone()[0]
    target = db.execute('''SELECT d.id,d.name,a.id AS agent_id,a.name AS agent_name FROM departments d
        JOIN roles r ON r.department_id=d.id AND r.archived=0
        JOIN agents a ON a.role_id=r.id AND a.status='active'
        JOIN model_connections m ON m.id=d.model_id AND m.company_id=d.company_id
            AND m.enabled=1 AND m.modality='text'
        WHERE d.id=? AND d.company_id=? AND a.id<>? ORDER BY a.rowid LIMIT 1''',
        (target_id, task['company_id'], task['agent_id'])).fetchone()
    if not question or len(question) < 10 or count >= 2 or not target or db.execute('''SELECT 1
        FROM office_internal_questions WHERE parent_task_id=? AND target_department_id=?''',
        (task['id'], target_id)).fetchone():
        db.execute("UPDATE task_outputs SET status='waiting_input',error_text=?,updated_at=CURRENT_TIMESTAMP WHERE task_id=?",
                   ('Các phòng liên quan chưa giải quyết được câu hỏi này.', task['id']))
        previous = db.execute("SELECT 1 FROM office_mail WHERE task_id=? AND kind='internal_clarification'", (task['id'],)).fetchone()
        if not previous:
            store._mail(db, task['company_id'], task['agent_id'], 'internal_clarification',
                'Cần bạn làm rõ: ' + task['title'],
                question + '\n\nCác phòng nội bộ chưa xác định được. Bạn có thể trả lời bằng thông tin cụ thể hoặc chọn cách làm theo giả định và ghi rõ giả định đó.',
                task_id=task['id'], options=options or [
                    'Tiếp tục theo giả định hợp lý và ghi rõ giả định.',
                    'Chỉ dùng dữ liệu đã kiểm chứng và nêu phần còn thiếu.'])
        store._sync_work_activity(db, task['agent_id'])
        return None
    child_id = str(uuid4())
    brief = (f"Câu hỏi từ {task['title']} (cùng công ty):\n{question}\n\n"
             f"Phần việc gốc (tham khảo):\n{db.execute('SELECT brief FROM tasks WHERE id=?', (task['id'],)).fetchone()[0][:2500]}\n\n"
             "Hãy trả lời bằng thông tin đã có và nêu rõ điều chưa chắc. Không hỏi người dùng; nếu không giải được, nói rõ lý do.")
    db.execute('INSERT INTO tasks(id,company_id,agent_id,title,brief) VALUES(?,?,?,?,?)',
               (child_id,task['company_id'],target['agent_id'],f"Làm rõ cho {task['title']}"[:180],brief))
    db.execute('INSERT INTO task_outputs(task_id) VALUES (?)', (child_id,))
    db.execute('''INSERT INTO office_internal_questions
        (id,company_id,parent_task_id,child_task_id,target_department_id,question,status)
        VALUES(?,?,?,?,?,?,'asked')''', (str(uuid4()),task['company_id'],task['id'],child_id,target_id,question))
    db.execute("UPDATE task_outputs SET status='waiting_internal',error_text=?,updated_at=CURRENT_TIMESTAMP WHERE task_id=?",
               ('Đang hỏi ' + target['name'] + ': ' + question[:250],task['id']))
    store._sync_work_activity(db, task['agent_id'])
    store._sync_work_activity(db, target['agent_id'])
    return child_id


def answer(store, db, child_task, result, error):
    relation = db.execute('''SELECT * FROM office_internal_questions WHERE child_task_id=? AND status='asked' ''',
                          (child_task['id'],)).fetchone()
    if not relation:
        return False
    parent = db.execute('SELECT * FROM tasks WHERE id=? AND company_id=?',
                        (relation['parent_task_id'],child_task['company_id'])).fetchone()
    if not parent or parent['status'] != 'doing':
        db.execute("UPDATE office_internal_questions SET status='unresolved',answered_at=CURRENT_TIMESTAMP WHERE id=?", (relation['id'],))
        return True
    failed = bool(error or not result.strip())
    if failed:
        db.execute("UPDATE office_internal_questions SET status='unresolved',answered_at=CURRENT_TIMESTAMP WHERE id=?", (relation['id'],))
        ask(store, db, parent, '', relation['question'])
    else:
        db.execute("UPDATE office_internal_questions SET status='answered',answered_at=CURRENT_TIMESTAMP WHERE id=?", (relation['id'],))
        db.execute('UPDATE tasks SET brief=brief||? WHERE id=?',
                   ('\n\nPhòng liên quan đã trả lời: ' + result[:4000], parent['id']))
        db.execute("UPDATE task_outputs SET status='queued',error_text='',updated_at=CURRENT_TIMESTAMP WHERE task_id=? AND status='waiting_internal'", (parent['id'],))
        store._sync_work_activity(db, parent['agent_id'])
    db.execute("UPDATE task_outputs SET status=?,result_text=?,error_text=?,updated_at=CURRENT_TIMESTAMP WHERE task_id=?",
               ('error' if failed else 'review',result[:100000],error[:2000],child_task['id']))
    db.execute("UPDATE tasks SET status=?,completed_at=CURRENT_TIMESTAMP WHERE id=?",
               ('rejected' if failed else 'done',child_task['id']))
    store._sync_work_activity(db, child_task['agent_id'])
    return True
