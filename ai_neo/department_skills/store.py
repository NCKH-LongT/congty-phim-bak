"""Owned editing, immutable history and per-execution skill snapshots."""

import json
import math
import unicodedata
from xml.sax.saxutils import escape as xml_escape
from uuid import uuid4
from ai_neo.errors import NotFound
from .defaults import seed_skill, SKILL_BOUNDARY, SYSTEM_CAPABILITIES
from .schema import SCHEMA


def skill_content(content):
    if not isinstance(content, str) or not 40 <= len(content.strip()) <= 12000 or '\x00' in content:
        raise ValueError('Skill cần từ 40 đến 12.000 ký tự, gồm quy trình, kiểm tra chất lượng và bàn giao.')
    if any((unicodedata.category(char) in ('Cc', 'Cf', 'Cs') and char not in '\n\r\t')
           for char in content):
        raise ValueError('Skill chứa ký tự điều khiển hoặc ký tự ẩn không được phép.')
    return content.strip()


class SkillsStoreMixin:
    @staticmethod
    def init_department_skills(c):
        c.executescript(SCHEMA)
        # Older installations could automatically publish model output. All new
        # deputy proposals now require an explicit owner review.
        c.execute('UPDATE skill_director_settings SET auto_apply=0 WHERE auto_apply<>0')
        from .prompts import ARCHIVE_SCHEMA
        c.executescript(ARCHIVE_SCHEMA)
        columns = {row['name'] for row in c.execute('PRAGMA table_info(skill_executions)')}
        if 'content_snapshot' not in columns:
            c.execute("ALTER TABLE skill_executions ADD COLUMN content_snapshot TEXT NOT NULL DEFAULT ''")
        for name,definition in (('agent_id',"TEXT NOT NULL DEFAULT ''"),
                                ('agent_skill_version','INTEGER NOT NULL DEFAULT 0'),
                                ('agent_skill_snapshot',"TEXT NOT NULL DEFAULT ''")):
            if name not in columns:
                c.execute(f'ALTER TABLE skill_executions ADD COLUMN {name} {definition}')
        if 'target_agent_id' not in {row['name'] for row in c.execute('PRAGMA table_info(skill_improvements)')}:
            c.execute("ALTER TABLE skill_improvements ADD COLUMN target_agent_id TEXT NOT NULL DEFAULT ''")
        c.execute('''UPDATE skill_executions SET content_snapshot=(
            SELECT content FROM department_skill_versions v
            WHERE v.department_id=skill_executions.department_id AND v.version=skill_executions.version)
            WHERE content_snapshot='' AND EXISTS (SELECT 1 FROM department_skill_versions v
            WHERE v.department_id=skill_executions.department_id AND v.version=skill_executions.version)''')
        for row in c.execute('SELECT department_id FROM department_skills').fetchall():
            SkillsStoreMixin._prune_skill_versions(c, row['department_id'])
        for row in c.execute('SELECT agent_id FROM agent_skills').fetchall():
            SkillsStoreMixin._prune_agent_skill_versions(c, row['agent_id'])

    @staticmethod
    def _prune_skill_versions(c, department_id):
        c.execute('''DELETE FROM department_skill_versions WHERE department_id=? AND version NOT IN
            (SELECT version FROM department_skill_versions WHERE department_id=? ORDER BY version DESC LIMIT 3)''',
            (department_id, department_id))

    @staticmethod
    def _prune_agent_skill_versions(c, agent_id):
        c.execute('''DELETE FROM agent_skill_versions WHERE agent_id=? AND version NOT IN
            (SELECT version FROM agent_skill_versions WHERE agent_id=? ORDER BY version DESC LIMIT 3)''',
            (agent_id,agent_id))

    @staticmethod
    def _ensure_agent_skill(c, company_id, agent_id):
        row = c.execute('''SELECT a.name,r.title,r.responsibilities,r.department_id
            FROM agents a JOIN roles r ON r.id=a.role_id JOIN departments d ON d.id=r.department_id
            WHERE a.id=? AND a.company_id=? AND a.status='active' AND a.system_key='' AND d.system_key='' ''',
            (agent_id,company_id)).fetchone()
        if not row:
            raise NotFound
        content = (f"# Skill cá nhân {row['name']}\n## Mục tiêu\n{row['title']}\n"
                   f"## Quy trình\n{row['responsibilities']}\n"
                   "## Kiểm tra chất lượng\nĐối chiếu đầu ra với yêu cầu và skill phòng ban.\n"
                   "## Bàn giao\nNêu sản phẩm, giới hạn và việc cần duyệt.")[:12000]
        c.execute('''INSERT OR IGNORE INTO agent_skills(agent_id,company_id,department_id,content)
            VALUES (?,?,?,?)''',(agent_id,company_id,row['department_id'],content))
        c.execute('''INSERT OR IGNORE INTO agent_skill_versions(agent_id,version,content,author,reason)
            SELECT agent_id,version,content,'Hệ thống','Khởi tạo theo vai trò' FROM agent_skills WHERE agent_id=?''',
            (agent_id,))
        return c.execute('SELECT * FROM agent_skills WHERE agent_id=?',(agent_id,)).fetchone()

    @staticmethod
    def _ensure_department_skills(c, company_id):
        c.execute('INSERT OR IGNORE INTO skill_director_settings(company_id) VALUES (?)', (company_id,))
        c.execute('''UPDATE skill_director_settings SET agent_id=(SELECT id FROM agents
            WHERE company_id=? AND system_key='liem_deputy' AND status='active')
            WHERE company_id=? AND agent_id IS NULL''', (company_id, company_id))
        from ai_neo.guardrails.store import GovernanceMixin
        GovernanceMixin.sync_system_skills(c, company_id)
        initial=set()
        for d in c.execute("SELECT * FROM departments WHERE company_id=? AND system_key=''", (company_id,)).fetchall():
            if c.execute('SELECT 1 FROM department_skills WHERE department_id=?', (d['id'],)).fetchone():
                continue
            roles = c.execute('SELECT title,responsibilities FROM roles WHERE department_id=? AND archived=0 ORDER BY position',
                              (d['id'],)).fetchall()
            initial.add(d['id'])
            content = seed_skill(d['name'], roles)[:12000].strip()
            c.execute('INSERT INTO department_skills(department_id,company_id,content) VALUES (?,?,?)', (d['id'], company_id, content))
            c.execute('INSERT INTO department_skill_versions(department_id,version,content,author,reason) VALUES (?,1,?,?,?)',
                      (d['id'], content, 'Hệ thống', 'Skill khởi tạo theo chuyên môn phòng ban'))

        from .prompts import migrate_prompts
        migrate_prompts(c,company_id,initial)
        for department_id in (row['id'] for row in c.execute("SELECT id FROM departments WHERE company_id=? AND system_key=''",(company_id,))):
            SkillsStoreMixin._prune_skill_versions(c, department_id)

    def department_skills(self, owner_id, company_id):
        with self.connect() as c:
            c.execute('BEGIN IMMEDIATE')
            self._owned(c, owner_id, company_id)
            self._ensure_department_skills(c, company_id)
            departments = []
            for d in c.execute('''SELECT s.*,d.name FROM department_skills s JOIN departments d ON d.id=s.department_id
                WHERE s.company_id=? AND d.system_key='' ORDER BY d.position''', (company_id,)).fetchall():
                item = dict(d)
                item['prompt_archive'] = [dict(r) for r in c.execute('SELECT content,skill_version,created_at FROM agent_prompt_archive WHERE department_id=? ORDER BY rowid DESC',(d['department_id'],))]
                item['history'] = [dict(r) for r in c.execute('SELECT * FROM department_skill_versions WHERE department_id=? ORDER BY version DESC', (d['department_id'],))]
                item['requests'] = [dict(r) for r in c.execute('''SELECT * FROM skill_improvements WHERE department_id=? AND target_agent_id=''
                    ORDER BY rowid DESC LIMIT 10''', (d['department_id'],))]
                departments.append(item)
            personal = []
            for agent in c.execute('''SELECT a.id,a.name,r.department_id FROM agents a JOIN roles r ON r.id=a.role_id
                JOIN departments d ON d.id=r.department_id WHERE a.company_id=? AND a.status='active'
                AND a.system_key='' AND d.system_key='' ORDER BY a.name''',(company_id,)).fetchall():
                skill = self._ensure_agent_skill(c,company_id,agent['id'])
                item = dict(agent) | dict(skill)
                item['history'] = [dict(r) for r in c.execute('''SELECT * FROM agent_skill_versions
                    WHERE agent_id=? ORDER BY version DESC''',(agent['id'],))]
                item['requests'] = [dict(r) for r in c.execute('''SELECT * FROM skill_improvements
                    WHERE target_agent_id=? ORDER BY rowid DESC LIMIT 10''',(agent['id'],))]
                personal.append(item)
            settings = dict(c.execute('SELECT * FROM skill_director_settings WHERE company_id=?', (company_id,)).fetchone())
            spent = c.execute('''SELECT COALESCE(SUM(COALESCE(actual_usd,reserved_usd)),0) FROM skill_improvements
                WHERE company_id=? AND date(started_at)=date('now')''', (company_id,)).fetchone()[0]
            system = [dict(row) for row in c.execute('''SELECT d.id AS department_id,d.name,d.system_key,
                s.version,s.content FROM departments d JOIN
                (SELECT key,version,content FROM system_skills UNION ALL
                 SELECT key,version,content FROM deputy_system_skills) s ON s.key=d.system_key
                WHERE d.company_id=? ORDER BY d.position''', (company_id,))]
            for item in system:
                item['history'] = [dict(row) for row in c.execute('''SELECT * FROM department_skill_versions
                    WHERE department_id=? ORDER BY version DESC''', (item['department_id'],))]
            return dict(departments=departments, agent_skills=personal, system_skills=system, settings=settings, spent=spent)

    def configure_skill_director(self, owner_id, company_id, model_id, agent_id, auto_improve, auto_apply, budget):
        budget = float(budget)
        if not math.isfinite(budget) or not 0 <= budget <= 1000:
            raise ValueError('Ngân sách cải tiến mỗi ngày cần từ 0 đến 1.000 USD.')
        with self.connect() as c:
            c.execute('BEGIN IMMEDIATE')
            self._owned(c, owner_id, company_id)
            self._ensure_department_skills(c, company_id)
            if model_id and not c.execute("SELECT 1 FROM model_connections WHERE id=? AND company_id=? AND enabled=1 AND modality='text'", (model_id, company_id)).fetchone():
                raise ValueError('Chọn model văn bản thuộc công ty này cho phó giám đốc.')
            deputy = c.execute("SELECT id FROM agents WHERE company_id=? AND system_key='liem_deputy' AND status='active'", (company_id,)).fetchone()
            if not deputy or (agent_id and agent_id != deputy['id']):
                raise ValueError('Chỉ Liêm Phó Giám Đốc của công ty được phụ trách cải tiến.')
            if auto_improve and not model_id:
                raise ValueError('Chọn model cho phó giám đốc trước khi bật tự cải tiến.')
            c.execute('''UPDATE skill_director_settings SET model_id=?,agent_id=?,auto_improve=?,auto_apply=0,daily_budget_usd=?
                WHERE company_id=?''', (model_id or None, deputy['id'], bool(auto_improve), budget, company_id))

    @staticmethod
    def _save_department_skill(c, company_id, department_id, base_version, content, author, reason):
        content = skill_content(content)
        if c.execute("SELECT 1 FROM departments WHERE id=? AND company_id=? AND system_key<>''", (department_id, company_id)).fetchone():
            raise ValueError('Skill ISO/IT dùng chung chỉ được admin phát hành tại quản trị hệ thống.')
        from ai_neo.guardrails.store import GovernanceMixin
        result = GovernanceMixin.guardrail_in_transaction(c, company_id, 'skill_improvement', content)
        if result['decision'] == 'blocked':
            raise ValueError('Liêm IT: ' + result['message'])
        current = c.execute('SELECT * FROM department_skills WHERE department_id=? AND company_id=?', (department_id, company_id)).fetchone()
        if not current:
            raise NotFound
        if current['version'] != int(base_version):
            raise ValueError('Skill đã có phiên bản mới. Hãy xem lại và hợp nhất thay đổi trước khi lưu.')
        if content == current['content']:
            return current['version']
        version = current['version'] + 1
        c.execute('UPDATE department_skills SET version=?,content=? WHERE department_id=?', (version, content, department_id))
        c.execute('INSERT INTO department_skill_versions(department_id,version,content,author,reason) VALUES (?,?,?,?,?)',
                  (department_id, version, content, author, reason[:1000]))
        SkillsStoreMixin._prune_skill_versions(c, department_id)
        return version

    def edit_department_skill(self, owner_id, company_id, department_id, base_version, content, reason, restore_version=None):
        with self.connect() as c:
            c.execute('BEGIN IMMEDIATE')
            system_skill = c.execute("SELECT system_key FROM departments WHERE id=? AND company_id=? AND system_key<>''", (department_id, company_id)).fetchone()
            if system_skill:
                self._require_admin(c, owner_id)
                self._ensure_department_skills(c, company_id)
            else:
                self._owned(c, owner_id, company_id)
            if restore_version:
                old = c.execute('''SELECT v.content FROM department_skill_versions v JOIN department_skills s USING(department_id)
                    WHERE s.company_id=? AND v.department_id=? AND v.version=?''', (company_id, department_id, int(restore_version))).fetchone()
                if not old:
                    raise NotFound
                content, reason = old[0], f'Khôi phục nội dung phiên bản {int(restore_version)}'
            if system_skill:
                from ai_neo.guardrails.store import GovernanceMixin
                previous = c.execute('SELECT version FROM department_skills WHERE department_id=?', (department_id,)).fetchone()
                if not previous or previous['version'] != int(base_version):
                    raise ValueError('Skill đã đổi. Tải lại trang trước khi phát hành bản chung.')
                key = system_skill['system_key']
                table = 'deputy_system_skills' if key == 'deputy' else 'system_skills'
                shared = c.execute(f'SELECT version FROM {table} WHERE key=?', (key,)).fetchone()
                GovernanceMixin._publish_system_skill(c, key, shared['version'], content, owner_id,
                                                     reason or 'Admin cập nhật skill chung')
                return c.execute('SELECT version FROM department_skills WHERE department_id=?', (department_id,)).fetchone()[0]
            result = self.guardrail_in_transaction(c, company_id, 'department_skill', content, owner_id)
            if result['decision'] == 'blocked':
                raise ValueError('Liêm IT: ' + result['message'])
            author = 'Chủ công ty'
            return self._save_department_skill(c, company_id, department_id, base_version, content, author, reason or author+' chỉnh sửa')

    @staticmethod
    def _save_agent_skill(c, company_id, agent_id, base_version, content, author, reason):
        content = skill_content(content)
        from ai_neo.guardrails.store import GovernanceMixin
        result = GovernanceMixin.guardrail_in_transaction(c,company_id,'skill_improvement',content)
        if result['decision']=='blocked':
            raise ValueError('Liêm IT: ' + result['message'])
        current = SkillsStoreMixin._ensure_agent_skill(c,company_id,agent_id)
        if current['version'] != int(base_version):
            raise ValueError('Skill nhân sự đã đổi; đọc phiên bản mới trước khi duyệt.')
        if content == current['content']:
            return current['version']
        version = current['version']+1
        c.execute('UPDATE agent_skills SET version=?,content=? WHERE agent_id=?',(version,content,agent_id))
        c.execute('''INSERT INTO agent_skill_versions(agent_id,version,content,author,reason)
            VALUES (?,?,?,?,?)''',(agent_id,version,content,author,reason[:1000]))
        SkillsStoreMixin._prune_agent_skill_versions(c,agent_id)
        return version

    def edit_agent_skill(self, owner_id, company_id, agent_id, base_version, content, reason, restore_version=None):
        with self.connect() as c:
            c.execute('BEGIN IMMEDIATE')
            self._owned(c,owner_id,company_id)
            self._ensure_agent_skill(c,company_id,agent_id)
            if restore_version:
                old = c.execute('SELECT content FROM agent_skill_versions WHERE agent_id=? AND version=?',
                                (agent_id,int(restore_version))).fetchone()
                if not old:
                    raise NotFound
                content,reason = old[0],f'Khôi phục nội dung v{int(restore_version)}'
            return self._save_agent_skill(c,company_id,agent_id,base_version,content,
                                          'Chủ công ty',reason or 'Chủ công ty chỉnh sửa')

    def work_skill(self, job, purpose='work'):
        """Pin the playbook to this execution; never change a request already in flight."""
        if not job.get('agent_id') and not job.get('department_id'):
            return ''
        work_id = job.get('request_id') or job.get('skill_execution_id') or str(uuid4())
        job['skill_execution_id'] = work_id
        with self.connect() as c:
            c.execute('BEGIN IMMEDIATE')
            self._ensure_department_skills(c, job['company_id'])
            result = self.guardrail_in_transaction(c, job['company_id'], 'work_input',
                [job.get('title',''), job.get('brief','')],
                provider=job.get('base_url','') + ' ' + job.get('model_name',''))
            if result['decision'] == 'blocked':
                raise ValueError('Liêm IT: ' + result['message'])
            dept = job.get('department_id')
            if not dept:
                row = c.execute('SELECT r.department_id FROM agents a JOIN roles r ON r.id=a.role_id WHERE a.id=? AND a.company_id=?', (job['agent_id'], job['company_id'])).fetchone()
                dept = row[0] if row else None
            row = c.execute('SELECT * FROM department_skills WHERE department_id=? AND company_id=?', (dept, job['company_id'])).fetchone()
            if not row:
                return ''
            individual = None
            if job.get('agent_id') and c.execute("SELECT 1 FROM agents WHERE id=? AND company_id=? AND system_key=''",(job['agent_id'],job['company_id'])).fetchone():
                individual = self._ensure_agent_skill(c,job['company_id'],job['agent_id'])
            c.execute('''INSERT OR IGNORE INTO skill_executions(id,company_id,department_id,version,work_id,source_work_id,purpose,content_snapshot,agent_id,agent_skill_version,agent_skill_snapshot)
                VALUES (?,?,?,?,?,?,?,?,?,?,?)''', (str(uuid4()), job['company_id'], dept, row['version'], work_id,
                    job.get('task_id') or job.get('id') or job.get('shot_id') or '', purpose, row['content'],
                    job.get('agent_id') or '',individual['version'] if individual else 0,
                    individual['content'] if individual else ''))
            saved = c.execute('''SELECT x.version,x.content_snapshot AS content,x.agent_skill_version,x.agent_skill_snapshot FROM skill_executions x
                WHERE x.company_id=? AND x.work_id=? AND x.purpose=?''',
                (job['company_id'], work_id, purpose)).fetchone()
            if c.execute("SELECT 1 FROM departments WHERE id=? AND system_key=''", (dept,)).fetchone():
                result = self.guardrail_in_transaction(c, job['company_id'], 'work_skill',
                    [saved['content'], job.get('agent_prompt','')],
                    provider=job.get('base_url','') + ' ' + job.get('model_name',''))
                if result['decision'] == 'blocked':
                    raise ValueError('Liêm IT: ' + result['message'])
            guard = self.guardrail_snapshot(c, job['company_id'], work_id, purpose)
            return (guard + f"\n{SKILL_BOUNDARY}\n{SYSTEM_CAPABILITIES}"
                    f"\n<department_skill version=\"{saved['version']}\">\n{xml_escape(saved['content'])}\n</department_skill>\n"
                    + (f"<agent_skill version=\"{saved['agent_skill_version']}\">\n{xml_escape(saved['agent_skill_snapshot'])}\n</agent_skill>\n"
                       if saved['agent_skill_version'] else ''))

    def decide_skill_improvement(self, owner_id, company_id, request_id, accept):
        with self.connect() as c:
            c.execute('BEGIN IMMEDIATE')
            self._owned(c, owner_id, company_id)
            request = c.execute("SELECT * FROM skill_improvements WHERE id=? AND company_id=? AND status IN ('draft','conflict','queued')", (request_id, company_id)).fetchone()
            if not request:
                raise ValueError('Đề xuất không còn ở trạng thái chờ xử lý.')
            if accept:
                if request['target_agent_id']:
                    self._save_agent_skill(c,company_id,request['target_agent_id'],request['base_version'],
                        request['proposed_content'],'Phó giám đốc · chủ công ty duyệt',request['summary'])
                else:
                    self._save_department_skill(c, company_id, request['department_id'], request['base_version'], request['proposed_content'],
                                                'Phó giám đốc · chủ công ty duyệt', request['summary'])
            c.execute('UPDATE skill_improvements SET status=? WHERE id=?', ('applied' if accept else 'dismissed', request_id))
            self._skill_report(c, request, 'Đã áp dụng skill' if accept else 'Đã đóng đề xuất skill')

    def _skill_report(self, c, request, message):
        request = dict(request)
        department = c.execute('SELECT name FROM departments WHERE id=?', (request['department_id'],)).fetchone()
        person = c.execute('SELECT name FROM agents WHERE id=?',(request.get('target_agent_id') or '',)).fetchone()
        label = (person[0] + ' · ' if person else '') + department[0]
        self._mail(c, request['company_id'], request['agent_id'], 'director', f"Skill · {label} · {message}",
                   message + '\n' + (request['summary'] or request['error_text']) +
                   f"\nXem và chỉnh sửa: /companies/{request['company_id']}/skills#{request.get('target_agent_id') or request['department_id']}",
                   report=dict(type='department_skill', department_id=request['department_id'], department=department[0],
                               target_agent_id=request.get('target_agent_id') or '',
                               label=message, base_version=request['base_version'], model=request['model_name']))
