"""Tasks HTTP routes; return True after handling a request."""

from ai_neo.web.patterns import (
    AGENT_PATH,
    SEED_PATH,
    TASK_PATH,
    TASK_DONE_PATH,
    TASK_REVIEW_PATH,
    TASK_RETRY_PATH,
    TASK_CANCEL_PATH,
)
from ai_neo.web.validation import InvalidRequest, field


class TasksRoutes:
    def write_tasks(self, user, form):
        path = self.path_only
        store = self.server.store
        seed_match = SEED_PATH.fullmatch(path)
        agent_match = AGENT_PATH.fullmatch(path)
        task_review = TASK_REVIEW_PATH.fullmatch(path)
        if task_review:
            try:
                store.review_office_task(user['id'], task_review[1], task_review[2],
                    'rejected' if task_review[3] == 'reject' else 'changes_requested', form.get('feedback','')[:2000], form.get('expected',''))
            except ValueError as error:
                raise InvalidRequest(str(error))
            self.respond(b'{"ok":true}', content_type='application/json')
            return True
        task_match = TASK_PATH.fullmatch(path)
        done_match = TASK_DONE_PATH.fullmatch(path)
        retry_match = TASK_RETRY_PATH.fullmatch(path)
        cancel_match = TASK_CANCEL_PATH.fullmatch(path)
        if cancel_match:
            try:
                store.cancel_office_task(user['id'], cancel_match[1], cancel_match[2])
            except ValueError as error:
                raise InvalidRequest(str(error)) from error
            if 'application/json' in self.headers.get('Accept', ''):
                self.respond(b'{"ok":true}', content_type='application/json')
            else:
                self.redirect(f'/companies/{cancel_match[1]}/tasks/{cancel_match[2]}')
            return True
        if seed_match:
            store.seed_agents(user["id"], seed_match[1])
            store.seed_demo_tasks(user["id"], seed_match[1])
            self.redirect(f"/companies/{seed_match[1]}#team")
            return True
        if agent_match:
            name = field(form, "name", 80)
            role_id = field(form, "role_id", 36)
            appearance = form.get("appearance", "0")
            if appearance not in tuple(str(i) for i in range(8)):
                raise InvalidRequest("Hình nhân vật chưa hợp lệ.")
            store.add_agent(user["id"], agent_match[1], role_id, name, int(appearance))
            self.redirect(f"/companies/{agent_match[1]}#team")
            return True
        if task_match:
            title = field(form, "title", 180)
            agent_id = field(form, "agent_id", 36)
            store.add_task(user["id"], task_match[1], agent_id, title)
            self.redirect(f"/companies/{task_match[1]}#tasks")
            return True
        if done_match:
            try:
                rating = int(form.get("rating", "4"))
                store.complete_task(user["id"], done_match[1], done_match[2], rating)
            except ValueError as error:
                raise InvalidRequest(str(error))
            if 'application/json' in self.headers.get('Accept', ''):
                self.respond(b'{"ok":true}', content_type='application/json')
            else:
                self.redirect(f"/companies/{done_match[1]}#tasks")
            return True
        if retry_match:
            try:
                store.retry_office_task(user["id"], retry_match[1], retry_match[2])
            except ValueError as error:
                raise InvalidRequest(str(error))
            if 'application/json' in self.headers.get('Accept', ''):
                self.respond(b'{"ok":true}', content_type='application/json')
            else:
                self.redirect(f"/companies/{retry_match[1]}#tasks")
            return True
        return False
