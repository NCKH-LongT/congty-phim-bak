"""OAuth, connection diagnostics and custom workflow draft submission."""

import json
import os
from urllib.parse import parse_qs, urlsplit
from ai_neo import film_mcp
from ai_neo.film_mcp.health import record_health
from ai_neo.web.validation import InvalidRequest, field
from ai_neo.views.film import film_connect_page, film_connection_page
from ai_neo.views.layout import workspace_nav
from ai_neo.web.patterns import (
    FILM_CONNECT_PATH, FILM_CONNECTION_STATUS_PATH, FILM_PROJECTS_PATH,
    FILM_SNAPSHOT_PATH, FILM_PROJECT_PATH, FILM_SUBMIT_PATH,
)


class FilmConnectionRoutes:
    def read_film_connection(self, user):
        path = self.path_only
        status_match = FILM_CONNECTION_STATUS_PATH.fullmatch(path)
        if status_match:
            if not user:
                self.redirect('/login')
                return True
            from ai_neo.film_capabilities import connection_report
            report = connection_report(self.server.store, user['id'], status_match[1])
            self.html(film_connection_page(status_match[1], report,
                workspace_nav(user, self.server.store.companies(user['id']), self.csrf, selected=status_match[1])))
            return True
        connect = FILM_CONNECT_PATH.fullmatch(path)
        if connect:
            if not user:
                self.redirect('/login')
                return True
            self.server.store.company(user['id'], connect[1])
            self.redirect(f'/companies/{connect[1]}/settings#film-studio')
            return True
        if path == "/oauth/film/callback":
            if not user:
                self.redirect("/login")
                return True
            query = parse_qs(urlsplit(self.path).query)
            if "error" in query:
                raise InvalidRequest("Film Studio từ chối kết nối: " + query["error"][0][:200])
            state = query.get("state", [""])[0]
            code = query.get("code", [""])[0]
            if not state or not code:
                raise InvalidRequest("Film Studio chưa trả mã xác thực.")
            company_id = film_mcp.complete_oauth(self.server.store, user["id"], state, code)
            self.redirect(f"/companies/{company_id}/settings#film-studio")
            return True
        projects_match = FILM_PROJECTS_PATH.fullmatch(path)
        if projects_match:
            if not user:
                self.redirect("/login")
                return True
            projects = film_mcp.list_projects(self.server.store, user["id"], projects_match[1])
            self.respond(json.dumps(projects, ensure_ascii=False).encode(), content_type="application/json; charset=utf-8")
            return True
        snapshot_match = FILM_SNAPSHOT_PATH.fullmatch(path)
        if snapshot_match:
            if not user:
                self.redirect("/login")
                return True
            snapshot = film_mcp.project_snapshot(self.server.store, user["id"], snapshot_match[1])
            self.respond(json.dumps(snapshot, ensure_ascii=False).encode(), content_type="application/json; charset=utf-8")
            return True
        return False

    def write_film_connection(self, user, form):
        store = self.server.store
        path = self.path_only
        film_connect_match = FILM_CONNECT_PATH.fullmatch(path)
        film_project_match = FILM_PROJECT_PATH.fullmatch(path)
        film_submit_match = FILM_SUBMIT_PATH.fullmatch(path)
        if film_connect_match:
            store.company(user["id"], film_connect_match[1])
            try:
                location = film_mcp.start_oauth(store, user["id"], film_connect_match[1],
                                              os.environ.get("PUBLIC_BASE_URL", "http://127.0.0.1:8000"))
            except film_mcp.FilmMCPError as error:
                record_health(store, user['id'], film_connect_match[1], error)
                raise
            # Chrome applies the originating form-action CSP to a 303 target.
            # A document navigation keeps strict CSP and the CSRF-protected POST.
            self.html(film_connect_page(film_connect_match[1], location))
            return True
        if film_project_match:
            project_id = field(form, "project_id", 100)
            projects = film_mcp.list_projects(store, user["id"], film_project_match[1])
            if project_id not in {item["id"] for item in projects}:
                raise InvalidRequest("Dự án Film Studio chưa hợp lệ.")
            store.set_film_project(user["id"], film_project_match[1], project_id)
            self.redirect(f"/companies/{film_project_match[1]}/settings#film-studio")
            return True
        if film_submit_match:
            company_id, job_id, run_id = film_submit_match.groups()
            run = store.workflow_run(user["id"], company_id, job_id, run_id)
            if run["kind"] not in ("script", "character", "background", "prop") or not run["result_text"]:
                raise InvalidRequest("Kết quả này không thể gửi tới Film Studio.")
            if run["external_status"]:
                self.redirect(f"/companies/{company_id}/workflow/jobs/{job_id}")
                return True
            film_mcp.submit_run(store, user["id"], company_id, run)
            store.mark_run_submitted(user["id"], company_id, job_id, run_id, "Đã gửi bản nháp Film Studio")
            self.redirect(f"/companies/{company_id}/workflow/jobs/{job_id}")
            return True
        return False
