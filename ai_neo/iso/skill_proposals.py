"""Create reviewable ISO skill drafts using the existing skill approval flow."""

import re
from uuid import NAMESPACE_URL, uuid5

from ai_neo.agent_memory import normalized
from ai_neo.department_skills.store import skill_content
from ai_neo.errors import NotFound


def skill_context(store, owner, company, question):
    data = store.department_skills(owner, company)
    people = {item['agent_id']: item for item in data['agent_skills']}
    entries = [dict(kind='department', id=d['department_id'], name=d['name'],
                    department_id=d['department_id'], version=d['version'], content=d['content'])
               for d in data['departments']]
    entries += [dict(kind='agent', id=p['agent_id'], name=p['name'],
                     department_id=p['department_id'], version=p['version'], content=p['content'])
                for p in people.values()]
    text = normalized(question)
    matches = [item for item in entries if re.search(
        r'(?<!\w)' + re.escape(normalized(item['name']).strip()) + r'(?!\w)', text)]
    # Only include complete content when the person or department is unambiguous.
    selected = matches[0] if len(matches) == 1 else None
    return [dict(kind=item['kind'], id=item['id'], name=item['name'],
                 department_id=item['department_id'], version=item['version'],
                 **({'content': item['content']} if item is selected else {})) for item in entries], selected


def save(store, owner, company, request_id, question, proposal, selected):
    if not isinstance(proposal, dict) or not selected:
        raise ValueError('Hãy nêu rõ một phòng ban hoặc nhân sự cần cải tiến skill.')
    if (proposal.get('kind') != selected['kind'] or proposal.get('id') != selected['id']
            or type(proposal.get('base_version')) is not int
            or proposal['base_version'] != selected['version']):
        raise ValueError('Skill được chọn không khớp phiên bản hoặc đối tượng trong yêu cầu.')
    content = skill_content(proposal.get('content'))
    summary = proposal.get('summary')
    if not isinstance(summary, str) or not 10 <= len(summary.strip()) <= 1000:
        raise ValueError('Đề xuất skill cần tóm tắt thay đổi và tiêu chí kiểm tra.')
    store.check_guardrail(owner, company, 'skill_improvement', content)
    proposal_id = str(uuid5(NAMESPACE_URL, f'iso-skill:{company}:{owner}:{request_id}'))
    with store.connect() as db:
        db.execute('BEGIN IMMEDIATE')
        store._owned(db, owner, company)
        previous = db.execute('SELECT id FROM skill_improvements WHERE id=? AND company_id=?',
                              (proposal_id, company)).fetchone()
        if previous:
            return proposal_id
        department_id = selected['department_id']
        if selected['kind'] == 'agent':
            row = db.execute('''SELECT s.version FROM agent_skills s JOIN agents a ON a.id=s.agent_id
                JOIN departments d ON d.id=s.department_id WHERE s.agent_id=? AND s.company_id=?
                AND s.department_id=? AND a.status='active' AND a.system_key='' AND d.system_key='' ''',
                (selected['id'], company, department_id)).fetchone()
        else:
            row = db.execute('''SELECT s.version FROM department_skills s JOIN departments d ON d.id=s.department_id
                WHERE s.department_id=? AND s.company_id=? AND d.system_key='' ''', (department_id, company)).fetchone()
        if not row:
            raise NotFound
        if row['version'] != selected['version']:
            raise ValueError('Skill đã thay đổi; hãy yêu cầu ISO đọc lại bản mới trước khi đề xuất.')
        if db.execute("SELECT 1 FROM skill_improvements WHERE department_id=? AND status IN ('queued','running','received','draft','conflict')", (department_id,)).fetchone():
            raise ValueError('Phòng này đã có đề xuất hoặc lượt cải tiến đang chờ xử lý.')
        iso = db.execute("SELECT id FROM agents WHERE company_id=? AND system_key='liem_iso' AND status='active'", (company,)).fetchone()
        if not iso:
            raise NotFound
        db.execute('''INSERT INTO skill_improvements
            (id,company_id,department_id,target_agent_id,base_version,instruction,evidence,status,agent_id,
             model_name,proposed_content,summary,actual_usd,finished_at)
            VALUES (?,?,?,?,?,?,?,'draft',?,'Liêm ISO',?,?,0,CURRENT_TIMESTAMP)''',
            (proposal_id, company, department_id, selected['id'] if selected['kind'] == 'agent' else '',
             selected['version'], question[:3000], '{}', iso['id'], content, summary.strip()))
        db_store = dict(id=proposal_id, company_id=company, department_id=department_id,
                        target_agent_id=selected['id'] if selected['kind'] == 'agent' else '',
                        agent_id=iso['id'], summary=summary.strip(), error_text='', base_version=selected['version'],
                        model_name='Liêm ISO')
        store._skill_report(db, db_store, 'Liêm ISO đề xuất skill chờ duyệt')
    return proposal_id
