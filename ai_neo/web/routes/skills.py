"""Skill forms reuse authentication, company ownership and CSRF protection."""

import re
from ai_neo.views.skills import skills_page
from ai_neo.web.patterns import ID
from ai_neo.web.validation import InvalidRequest

PAGE = re.compile(fr'/companies/({ID})/skills')
ACTION = re.compile(fr'/companies/({ID})/skills/(?:(director)|({ID})/(save|improve)|requests/({ID})/decision)')
AGENT_ACTION = re.compile(fr'/companies/({ID})/skills/agents/({ID})/(save|improve)')


class SkillsRoutes:
    def read_skills(self, user):
        if self.path_only == '/admin/system-skills':
            if not user:
                self.redirect('/login')
                return True
            from ai_neo.views.governance import system_skills_page
            store = self.server.store
            self.html(system_skills_page(user, store.companies(user['id']), store.system_skills(user['id']), self.csrf))
            return True
        guard = re.fullmatch(fr'/companies/({ID})/guardrails', self.path_only)
        if guard:
            if not user:
                self.redirect('/login')
                return True
            from ai_neo.views.governance import company_guardrails_page
            store, cid = self.server.store, guard[1]
            company, _ = store.company(user['id'], cid)
            self.html(company_guardrails_page(user, store.companies(user['id']), company,
                                             store.company_guardrails(user['id'], cid), self.csrf))
            return True
        match = PAGE.fullmatch(self.path_only)
        if not match:
            return False
        if not user:
            self.redirect('/login')
            return True
        store, cid = self.server.store, match[1]
        company, _ = store.company(user['id'], cid)
        self.html(skills_page(user, store.companies(user['id']), company, store.models(user['id'], cid),
                             store.agents_all(user['id'], cid), store.department_skills(user['id'], cid), self.csrf))
        return True

    def write_skills(self, user, form):
        individual = AGENT_ACTION.fullmatch(self.path_only)
        if individual:
            cid,agent_id,action = individual.groups()
            store = self.server.store
            try:
                if action=='save':
                    store.edit_agent_skill(user['id'],cid,agent_id,form.get('version',''),
                        form.get('content',''),form.get('reason',''),form.get('restore_version'))
                else:
                    with store.connect() as db:
                        row = db.execute('''SELECT r.department_id FROM agents a JOIN roles r ON r.id=a.role_id
                            WHERE a.id=? AND a.company_id=?''',(agent_id,cid)).fetchone()
                    if not row:
                        from ai_neo.errors import NotFound
                        raise NotFound
                    store.request_skill_improvement(user['id'],cid,row['department_id'],
                        form.get('version',''),form.get('instruction',''),form.get('acknowledge')=='1',
                        target_agent_id=agent_id)
            except ValueError as error:
                raise InvalidRequest(str(error)) from error
            self.redirect(f'/companies/{cid}/skills#{agent_id}')
            return True
        shared = re.fullmatch(r'/admin/system-skills/(iso|it|deputy)/save', self.path_only)
        if shared:
            try:
                self.server.store.publish_system_skill(user['id'], shared[1], form.get('version','0'),
                    form.get('content',''), form.get('reason',''), form.get('restore_version'))
            except ValueError as error:
                raise InvalidRequest(str(error)) from error
            self.redirect('/admin/system-skills#' + shared[1])
            return True
        match = ACTION.fullmatch(self.path_only)
        if not match:
            return False
        cid, director, dept, action, request = match.groups()
        store = self.server.store
        try:
            if director:
                store.configure_skill_director(user['id'], cid, form.get('model_id',''), form.get('agent_id',''),
                    form.get('auto_improve') == '1', form.get('auto_apply') == '1', form.get('budget',''))
            elif request:
                if form.get('decision') not in ('accept','dismiss'):
                    raise ValueError('Chọn duyệt hoặc đóng đề xuất.')
                store.decide_skill_improvement(user['id'], cid, request, form['decision']=='accept')
            elif action == 'save':
                store.edit_department_skill(user['id'], cid, dept, form.get('version',''), form.get('content',''),
                    form.get('reason',''), form.get('restore_version'))
            else:
                store.request_skill_improvement(user['id'], cid, dept, form.get('version',''), form.get('instruction',''),
                                               form.get('acknowledge') == '1')
        except ValueError as error:
            raise InvalidRequest(str(error)) from error
        self.redirect(f'/companies/{cid}/skills' + (f'#{dept}' if dept else ''))
        return True
