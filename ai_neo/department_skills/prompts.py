"""Move role playbooks into versioned skills and retain a recoverable archive."""
from uuid import uuid4

ARCHIVE_SCHEMA = '''CREATE TABLE IF NOT EXISTS agent_prompt_archive (
 id TEXT PRIMARY KEY, company_id TEXT NOT NULL, agent_id TEXT NOT NULL,
 department_id TEXT NOT NULL, skill_version INTEGER NOT NULL, content TEXT NOT NULL,
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);'''


def specialized_prompt(prompt):
    from ai_neo.studio_pipeline.contracts import BLUEPRINT
    return prompt.replace(BLUEPRINT['common'],'').strip()


def migrate_prompts(c, company_id, initial=()):
    from collections import Counter
    rows=c.execute('''SELECT a.id,a.prompt,r.department_id,r.title FROM agents a JOIN roles r ON r.id=a.role_id
        WHERE a.company_id=? AND a.status='active' AND a.system_key='' AND r.system_key=''
        AND trim(a.prompt)<>'' ORDER BY r.position,a.rowid''',(company_id,)).fetchall()
    for dept in dict.fromkeys(r['department_id'] for r in rows):
        staff=[r for r in rows if r['department_id']==dept]
        skill=c.execute('SELECT * FROM department_skills WHERE department_id=?',(dept,)).fetchone()
        if not skill: continue
        paragraphs={a['id']:[p.strip() for p in specialized_prompt(a['prompt']).split('\n\n') if p.strip()] for a in staff}
        counts=Counter(p for parts in paragraphs.values() for p in dict.fromkeys(parts))
        content=skill['content']
        shared=[p for p,count in counts.items() if count>1 and p not in content]
        if shared: content+='\n\n## Quy trình dùng chung của phòng\n'+'\n\n'.join(shared)
        for agent in staff:
            unique=[p for p in paragraphs[agent['id']] if p not in content]
            if unique: content+=f"\n\n## Hướng dẫn vai trò: {agent['title']}\n"+'\n\n'.join(unique)
        if len(content)>12000:
            continue  # Preserve originals visibly when a custom skill is too large.
        version=skill['version']+int(content!=skill['content'] and dept not in initial)
        if content!=skill['content']:
            c.execute('UPDATE department_skills SET content=?,version=? WHERE department_id=?',(content,version,dept))
            if dept in initial:
                c.execute('UPDATE department_skill_versions SET content=? WHERE department_id=? AND version=1',(content,dept))
            else:
                c.execute('INSERT INTO department_skill_versions(department_id,version,content,author,reason) VALUES (?,?,?,?,?)',
                          (dept,version,content,'Hệ thống','Hợp nhất prompt vai trò vào skill; giữ bản gốc trong lịch sử'))
        for agent in staff:
            c.execute('INSERT INTO agent_prompt_archive(id,company_id,agent_id,department_id,skill_version,content) VALUES (?,?,?,?,?,?)',
                      (str(uuid4()),company_id,agent['id'],dept,version,agent['prompt']))
            c.execute("UPDATE agents SET prompt='' WHERE id=?",(agent['id'],))


def work_instructions(job, skill):
    """Identity stays per employee; professional procedures come from one skill."""
    if not skill:
        return f"Trách nhiệm: {job.get('role_instructions','')}. {job.get('agent_prompt','')} "
    extra='\n\n'.join(p.strip() for p in specialized_prompt(job.get('agent_prompt','')).split('\n\n') if p.strip() and p.strip() not in skill)
    return (f'Bổ sung cho vai trò hiện tại (không thay thế skill): {extra}\n' if extra and extra not in skill else '')
