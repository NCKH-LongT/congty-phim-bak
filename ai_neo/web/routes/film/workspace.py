"""Film Studio workspace and human review pages."""

from urllib.parse import parse_qs, urlsplit
from ai_neo import film_mcp
from ai_neo.store import NotFound
from ai_neo.views.film import film_workspace_page
from ai_neo.views.film_review import film_episode_review_page, film_job_review_page
from .patterns import FILM_PAGE, FILM_EPISODE_REVIEW, FILM_REVIEW_JOB


class FilmWorkspaceRoutes:
    def film_project_data(self, user, company_id):
        store = self.server.store
        project_id = film_mcp.selected_project(store, user['id'], company_id)
        return project_id, film_mcp.tool_data(store, user['id'], company_id, 'film_get_project', {'projectId': project_id})

    def read_film_workspace(self, user):
        path = self.path_only
        page = FILM_PAGE.fullmatch(path)
        episode_review = FILM_EPISODE_REVIEW.fullmatch(path)
        review_job = FILM_REVIEW_JOB.fullmatch(path)
        if not (page or episode_review or review_job):
            return False
        if not user:
            self.redirect('/login')
            return True
        company_id = (page or episode_review or review_job)[1]
        store = self.server.store
        company, _ = store.company(user['id'], company_id)
        if episode_review:
            project_id, project = self.film_project_data(user, company_id)
            if episode_review[2] not in {episode['id'] for episode in project.get('episodes', [])}:
                raise NotFound
            data = film_mcp.tool_data(store, user['id'], company_id, 'film_get_episode_work', {'projectId': project_id, 'episodeId': episode_review[2]})
            self.html(film_episode_review_page(company_id, episode_review[2], data, self.csrf))
            return True
        if review_job:
            project_id = film_mcp.selected_project(store, user['id'], company_id)
            context = film_mcp.tool_data(store, user['id'], company_id, 'film_get_review_context', {'jobId': review_job[2]})
            if context.get('projectId') != project_id or context.get('status') != 'READY':
                raise NotFound
            self.html(film_job_review_page(company_id, review_job[2], context, self.csrf))
            return True
        account = film_mcp.tool_data(store, user['id'], company_id, 'film_get_account')
        projects = film_mcp.list_projects(store, user['id'], company_id)
        connection = store.film_connection(user['id'], company_id)
        project = None
        jobs, imports, takes, local_assets, exports, local_shots = [], [], [], [], [], []
        if connection and connection['project_id']:
            project_id, project = self.film_project_data(user, company_id)
            jobs = film_mcp.tool_data(store, user['id'], company_id, 'film_list_jobs', {'projectId': project_id})
            imports = film_mcp.tool_data(store, user['id'], company_id, 'film_get_import_status', {'projectId': project_id})
            takes = film_mcp.tool_data(store, user['id'], company_id, 'film_get_project_takes', {'projectId': project_id})
            local_assets = store.asset_versions(user['id'], company_id)
            exports = store.film_srt_exports(user['id'], company_id, project_id)
            local_shots = store.film_local_shots(user['id'], company_id)
        message = parse_qs(urlsplit(self.path).query).get('message', [''])[0][:300]
        self.html(film_workspace_page(user, store.companies(user['id']), company, self.csrf, account, projects, project, jobs, imports, takes, local_assets, exports, local_shots, message,image_price=store.image_price()))
        return True
