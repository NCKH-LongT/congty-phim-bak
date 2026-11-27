"""Load page data and render the HTML views."""

import os
from urllib.parse import parse_qs, urlsplit
from ai_neo import views
from ai_neo.web.validation import InvalidRequest


class PagesMixin:
    def show_companies(self, user, message="", name="", template="liem_movie_v1", creation=None):
        store = self.server.store
        companies = store.companies(user["id"])
        self.html(views.company_list(user, companies, self.csrf, message, name, template,
            resources=store.user_resources(user['id']),
            accounts=store.admin_users(user['id']) if user['role'] == 'admin' else (), creation=creation), 400 if message else 200)

    def show_company(self, user, company_id, message=""):
        store = self.server.store
        company, departments = store.company(user["id"], company_id)
        companies = store.companies(user["id"])
        agents, tasks = store.company_team(user["id"], company_id)
        preview = parse_qs(urlsplit(self.path).query).get("layout_preview") == ["1"]
        from ai_neo.iso.custom_runner import readiness
        custom_readiness = readiness(store, user['id'], company_id) if company['template'] == 'empty' else None
        system_workflow = store.system_workflow_status(user['id'], company_id)
        self.html(views.company_page(user, companies, company, departments, agents, tasks,
                                     self.csrf, message, preview, custom_readiness, system_workflow), 400 if message else 200)

    def show_office_layout(self, user, company_id):
        store = self.server.store
        company, departments = store.company(user["id"], company_id)
        plan = store.office_layout(user["id"], company_id)
        self.html(views.office_layout_page(user, store.companies(user["id"]), company, departments, plan, self.csrf))

    def show_production(self, user, company_id):
        store = self.server.store
        company, _ = store.company(user["id"], company_id)
        episodes, shots = store.production(user["id"], company_id)
        exports = {episode["id"]: store.episode_exports(user["id"], company_id, episode["id"])
                   for episode in episodes}
        self.html(views.production_page(user, store.companies(user["id"]), company,
                                        episodes, shots, exports, self.csrf))

    def show_shot(self, user, company_id, shot_id):
        store = self.server.store
        company, _ = store.company(user["id"], company_id)
        shot, parts, history = store.shot_detail(user["id"], company_id, shot_id)
        refs = store.shot_assets(user["id"], company_id, shot_id)
        assets = store.asset_versions(user["id"], company_id)
        takes = store.approved_takes(user["id"], company_id)
        linked_take = store.shot_take(user["id"], company_id, shot_id)
        editing = store.shot_editing(user["id"], company_id, shot_id)
        self.html(views.shot_page(user, store.companies(user["id"]), company,
                                  shot, parts, history, refs, assets, takes, linked_take, editing, self.csrf))

    def show_settings(self, user, company_id):
        store = self.server.store
        company, departments = store.company(user["id"], company_id)
        store.department_skills(user["id"],company_id)
        agents = store.agents_all(user["id"], company_id)
        models = store.models(user["id"], company_id)
        film_connection = store.film_connection(user["id"], company_id)
        companies = store.companies(user["id"])
        recruitments = store.recruitments(user["id"], company_id)
        self.html(views.settings_page(user, companies, company, departments, agents, models,
                                      film_connection, recruitments, self.csrf, resources=store.user_resources(user['id']),catalog=store.model_catalog(),
                                      social_model=store.social_model_for_company(user['id'], company_id),
                                      npc_model=os.environ.get('NEO_NPC_MODEL', 'qwen3:1.7b')))

    def show_admin_users(self, user):
        users = self.server.store.admin_users(user["id"])
        self.html(views.admin_users_page(user, self.server.store.companies(user["id"]), users, self.csrf,
                                       self.server.store.admin_studio_attempt_requests(user['id']),
                                       self.server.store.admin_studio_input_reviews(user['id'])))

    def show_discord(self, user):
        settings = self.server.store.discord_settings(user["id"])
        sent = parse_qs(urlsplit(self.path).query).get('test') == ['sent']
        self.html(views.discord_page(user, self.server.store.companies(user["id"]), settings, self.csrf, sent))

    def show_mcp(self, user, token=""):
        store = self.server.store
        self.html(views.mcp_account_page(user, store.companies(user["id"]), store.mcp_enabled(user["id"]),
                                         store.mcp_approvals(user["id"]), token, self.csrf))

    def show_mcp_approval(self, user, request_id):
        store = self.server.store
        approval = store.mcp_approval(user["id"], request_id)
        job = None
        take = None
        if approval["kind"] == "take_approve":
            take = store.video_take(user["id"], approval["company_id"], approval["target_id"])
        else:
            job, _ = store.workflow_job(user["id"], approval["company_id"], approval["target_id"])
        self.html(views.mcp_approval_page(user, store.companies(user["id"]), approval, job, take, self.csrf))

    def show_insights(self, user, company_id):
        store = self.server.store
        company, _ = store.company(user["id"], company_id)
        query = parse_qs(urlsplit(self.path).query)
        period, on_date = query.get('period', ['all'])[0], query.get('date', [''])[0]
        try:
            usage = store.model_usage_summary(user['id'], company_id, period, on_date)
        except ValueError as error:
            raise InvalidRequest(str(error)) from error
        self.html(views.insights_page(user, store.companies(user["id"]), company,
                                      *store.insights(user["id"], company_id, period, on_date), self.csrf, usage))

    def show_account_usage(self, user):
        store = self.server.store
        query = parse_qs(urlsplit(self.path).query)
        try:
            usage = store.user_usage_summary(user['id'], query.get('user_id', [''])[0],
                                             query.get('period', ['all'])[0], query.get('date', [''])[0])
        except ValueError as error:
            raise InvalidRequest(str(error)) from error
        self.html(views.account_usage_page(user, store.companies(user['id']), usage, self.csrf))

    def show_workflow(self, user, company_id):
        store = self.server.store
        company, departments = store.company(user["id"], company_id)
        if company['studio_profile']:
            self.redirect(f'/companies/{company_id}/studio')
            return
        steps, jobs = store.workflow(user["id"], company_id)
        companies = store.companies(user["id"])
        from ai_neo.iso.custom_runner import readiness
        custom_readiness = readiness(store, user['id'], company_id) if company['template'] == 'empty' else None
        self.html(views.workflow_page(user, companies, company, departments, steps, jobs, self.csrf,
                                      custom_readiness))

    def show_job(self, user, company_id, job_id, *, answer_values=None, answer_error='', status=200):
        store = self.server.store
        company, _ = store.company(user["id"], company_id)
        job, runs = store.workflow_job(user["id"], company_id, job_id)
        film_connection = store.film_connection(user["id"], company_id)
        companies = store.companies(user["id"])
        takes = store.video_takes(user["id"], company_id, job_id)
        assets = store.asset_versions(user["id"], company_id, job_id)
        self.html(views.workflow_job_page(user, companies, company, job, runs,
                                          film_connection, self.csrf, takes, assets,
                                          store.studio_attempt_policy(user['id'], company_id, job_id),
                                          answer_values=answer_values, answer_error=answer_error,
                                          embedded=parse_qs(urlsplit(self.path).query).get('office_popup') == ['1'],
                                          scenery_work=store.scenery_work(user['id'],company_id,job_id) if job['node_key']=='environment' else None,
                                          catalog_work=store.catalog_work(user['id'],company_id,job_id) if job['node_key']=='environment' else None,
                                          film_target=store.film_target_job(user['id'],company_id,job_id)[1] if job['plan_id'] and job['node_key']=='takes' else None,
                                          character_work=store.character_work(user['id'], company_id, job_id) if job['plan_id'] and job['node_key']=='characters' else None,
                                          provider_requests=store.studio_job_requests(user['id'], company_id, job_id),
                                          input_review=store.studio_input_review(user['id'], company_id, job_id) if job['plan_id'] else None), status)
