"""Studio HTTP routes; return True after handling a request."""

import json
from urllib.parse import parse_qs, urlsplit
from ai_neo import film_mcp, studio_views
from ai_neo.film_mcp.config import legacy_film_enabled
from ai_neo.studio_pipeline import CATEGORIES
from ai_neo.web.patterns import STUDIO_PATH, STUDIO_ACTION_PATH, STUDIO_JOB_PATH
from ai_neo.web.validation import InvalidRequest, field


class StudioRoutes:
    def read_studio(self, user):
        path = self.path_only
        store = self.server.store
        studio = STUDIO_PATH.fullmatch(path)
        if studio:
            if not user:
                self.redirect('/login')
                return True
            store = self.server.store
            company, _ = store.company(user['id'], studio[1])
            if not company['studio_profile']:
                self.redirect(f'/companies/{studio[1]}/workflow')
                return True
            query = parse_qs(urlsplit(self.path).query)
            if query.get('target_job') and legacy_film_enabled():
                from ai_neo.film_sync.targets import project_reader, target_selection
                from ai_neo.film_sync.target_views import target_page
                from ai_neo.views.layout import workspace_nav
                job, selected = store.film_target_job(user['id'], studio[1], query['target_job'][0])
                choices, error, missing = [], '', ''
                if job['film_project_id']:
                    try:
                        selection = target_selection(project_reader(store, user['id'], studio[1]),
                                                     job['film_project_id'], job['node_key'])
                        choices, missing = selection.choices, selection.missing
                    except (ValueError, film_mcp.FilmMCPError) as exc:
                        error = str(exc)
                self.html(target_page(job, selected, choices, self.csrf, error, missing=missing,
                    sidebar=workspace_nav(user, store.companies(user['id']), self.csrf, studio[1])))
                return True
            capabilities = film_mcp.list_tools(store, user['id'], studio[1]) if legacy_film_enabled() and parse_qs(urlsplit(self.path).query).get('tools') == ['1'] else None
            self.html(studio_views.studio_page(user, store.companies(user['id']), company,
                store.studio_dashboard(user['id'], studio[1]), self.csrf, capabilities))
            return True
        return False

    def write_studio(self, user, form):
        path = self.path_only
        store = self.server.store
        studio_action = STUDIO_ACTION_PATH.fullmatch(path)
        studio_job = STUDIO_JOB_PATH.fullmatch(path)
        if studio_action or studio_job:
            company_id = (studio_action or studio_job)[1]
            try:
                store.require_workflow(user['id'], company_id, 'film')
                if studio_action:
                    action = studio_action[2]
                    if not legacy_film_enabled() and action != 'setup':
                        raise ValueError('Kế hoạch Film Studio cũ chỉ còn xem lịch sử. Mở Dựng phim trực tiếp để tạo run mới.')
                    if action == 'setup':
                        store.apply_studio_blueprint(user['id'], company_id)
                    elif action == 'cancel':
                        store.cancel_studio_plan(user['id'], company_id, field(form,'plan_id',36), int(form.get('revision','0')))
                    elif action == 'film-sync':
                        store.enable_film_sync(user['id'], company_id, field(form, 'plan_id', 36))
                    elif action == 'film-project':
                        store.request_film_project(user['id'], company_id, field(form, 'plan_id', 36))
                    elif action == 'film-target':
                        store.save_film_target(user['id'], company_id, field(form, 'job_id', 36),
                            int(form.get('revision', '0')), field(form, 'target_id', 100), form)
                    elif action in ('plans','budget'):
                        budgets = {key: (float(form[key]) if form.get(key,'').strip() else None) for key in CATEGORIES}
                        attempts = int(form.get('max_attempts','2'))
                        if action == 'plans':
                            store.create_studio_plan(user['id'], company_id, field(form,'title',180), field(form,'brief',12000),
                                form.get('project_id',''), form.get('episode',''), form.get('shot_group',''), form.get('shot',''), budgets, attempts)
                        else:
                            store.update_studio_budget(user['id'], company_id, field(form,'plan_id',36), budgets, attempts)
                    elif action == 'edit':
                        store.edit_studio_plan(user['id'], company_id, field(form,'plan_id',36), field(form,'title',180),
                            field(form,'brief',12000), form.get('episode',''), form.get('shot_group',''), form.get('shot',''),
                            int(form.get('revision','0')), form.get('restart') == '1')
                    elif action == 'policy':
                        store.set_studio_policy(user['id'], company_id, field(form,'project_id',100), form.get('mode',''),
                            form.get('episode',''), form.get('shot_group',''), form.get('shot',''))
                    else:
                        job_id = store.reconcile_studio_request(user['id'], company_id, field(form,'request_id',36),
                            field(form,'provider_job_id',200), float(field(form,'cost',100)))
                        self.redirect(f'/companies/{company_id}/workflow/jobs/{job_id}')
                        return True
                    self.redirect(f'/companies/{company_id}/studio')
                else:
                    job_id, action = studio_job.group(2, 3)
                    if action == 'revise':
                        store.revise_studio_job(user['id'], company_id, job_id, field(form,'feedback',2000))
                    elif action == 'cancel':
                        store.cancel_studio_job(user['id'], company_id, job_id, int(form.get('revision','0')))
                    elif action == 'sync-review':
                        store.retry_film_review(user['id'],company_id,job_id,int(form.get('revision','0')))
                    elif action == 'character-policy':
                        store.configure_character_review(user['id'], company_id, job_id, int(form.get('revision','0')),
                            form.get('reviewer',''), field(form,'criteria',2000), int(form.get('max_revisions','1')))
                    elif action == 'character-review':
                        store.decide_character_image(user['id'], company_id, job_id, int(form.get('revision','0')),
                            field(form,'code',80), field(form,'candidate_id',160), form.get('decision',''), form.get('feedback',''))
                    elif action == 'answer':
                        try:
                            if form.get('answer_mode', '') not in ('', 'choices'):
                                raise ValueError('Chế độ trả lời không hợp lệ. Hãy tải lại công việc.')
                            store.answer_studio_questions(user['id'], company_id, job_id, int(form.get('revision', '0')),
                                field(form, 'run_id', 36), form.get('answer', ''),
                                choice_fields=form if form.get('answer_mode') == 'choices' else None)
                        except ValueError as error:
                            self.show_job(user, company_id, job_id, answer_values=form, answer_error=str(error), status=400)
                            return True
                    elif action in ('attempts-increase', 'attempts-request'):
                        job, _ = store.workflow_job(user['id'], company_id, job_id)
                        if action == 'attempts-increase':
                            store.increase_studio_attempts(user['id'], company_id, job['plan_id'], form.get('limit', ''))
                        else:
                            store.request_studio_attempts(user['id'], company_id, job['plan_id'],
                                                          form.get('limit', ''), form.get('reason', ''))
                    elif action == 'input-review':
                        store.decide_studio_input_review(user['id'], company_id, job_id,
                            int(form.get('revision', '0')), field(form, 'fingerprint', 64),
                            form.get('decision', ''), form.get('note', ''))
                    elif action == 'future-review':
                        store.set_future_project_review(user['id'], company_id, job_id,
                            int(form.get('revision', '0')), form.get('mode', ''))
                    else:
                        store.supply_studio_evidence(user['id'], company_id, job_id, int(form.get('revision','0')), (json.loads(field(form,'manifest',50000)) if form.get('manifest','').strip() else {
                                'provider_job_id': field(form,'provider_job_id',200), 'model_name': form.get('model_name',''),
                                'files': [{'url': field(form,'media_url',2000), 'kind': field(form,'kind',20), 'asset_id': field(form,'asset_id',100), 'version': field(form,'version',100)}],
                                'actual_duration': float(form.get('actual_duration') or '0'), 'external_revision': form.get('external_revision',''),
                                'external_approval': form.get('external_approval','pending'), 'unresolved': [] if form.get('mapping_clear') == '1' else ['Chưa kiểm'],
                                'locked_timeline': form.get('locked_timeline',''), 'license': form.get('license',''), 'qc_notes': form.get('qc_notes','')}))
                    self.redirect(f'/companies/{company_id}/workflow/jobs/{job_id}')
            except (ValueError, TypeError) as error:
                raise InvalidRequest(str(error))
            return True
        return False
