"""Authenticated company health and operational history endpoints."""

import json
import re
from urllib.parse import parse_qs, urlsplit
from ai_neo.views.activity import activity_page
from ai_neo.web.patterns import ID
from ai_neo.web.validation import InvalidRequest


ACTIVITY = re.compile(fr'/companies/({ID})/logs')
HEALTH = re.compile(fr'/companies/({ID})/film/health.json')
CHECK = re.compile(fr'/companies/({ID})/film/check')
CANCEL = re.compile(fr'/companies/({ID})/logs/([0-9]+)/cancel')


class ActivityRoutes:
    def read_activity(self, user):
        match = HEALTH.fullmatch(self.path_only) or ACTIVITY.fullmatch(self.path_only)
        if not match:
            return False
        if not user:
            self.redirect('/login')
            return True
        store, company_id = self.server.store, match[1]
        if HEALTH.fullmatch(self.path_only):
            self.respond(json.dumps(store.film_health(user['id'], company_id), ensure_ascii=False).encode(),
                         content_type='application/json; charset=utf-8')
        else:
            company, _ = store.company(user['id'], company_id)
            query = parse_qs(urlsplit(self.path).query)
            options = {key: query.get(key, [''])[0] for key in ('agent', 'source', 'status', 'start', 'end')}
            try:
                logs = store.agent_work_logs(user['id'], company_id, **options, page=query.get('page', [1])[0])
            except ValueError as error:
                raise InvalidRequest(str(error)) from error
            self.html(activity_page(user, store.companies(user['id']), company, self.csrf, logs))
        return True

    def write_activity(self, user, form):
        cancel = CANCEL.fullmatch(self.path_only)
        if cancel:
            try:
                self.server.store.cancel_queued_work(user['id'], cancel[1], int(cancel[2]))
            except ValueError as error:
                raise InvalidRequest(str(error)) from error
            self.redirect(f'/companies/{cancel[1]}/logs?status=cancelled')
            return True
        match = CHECK.fullmatch(self.path_only)
        if not match:
            return False
        raise InvalidRequest('Kiểm tra AI Film đã ngừng. Dùng Dựng phim trực tiếp.',400)
        return True
