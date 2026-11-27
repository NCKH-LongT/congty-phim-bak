"""Workflow HTTP routes; return True after handling a request."""

import re
from ai_neo.web.patterns import (
    ID,
    WORKFLOW_PATH,
    STEP_PATH,
    STEP_UPDATE_PATH,
    STEP_ORDER_PATH,
    JOB_PATH,
    JOB_DETAIL_PATH,
    JOB_ACTION_PATH,
)
from ai_neo.web.validation import InvalidRequest, field


class WorkflowRoutes:
    def read_workflow(self, user):
        path = self.path_only
        workflow_match = WORKFLOW_PATH.fullmatch(path)
        if workflow_match:
            if not user:
                self.redirect("/login")
                return True
            self.show_workflow(user, workflow_match[1])
            return True
        detail_match = JOB_DETAIL_PATH.fullmatch(path)
        if detail_match:
            if not user:
                self.redirect("/login")
                return True
            self.show_job(user, detail_match[1], detail_match[2])
            return True
        return False

    def write_workflow(self, user, form):
        path = self.path_only
        store = self.server.store
        scenery_match = re.fullmatch(rf'/companies/({ID})/workflow/jobs/({ID})/scenery/retry', path)
        if scenery_match:
            store.retry_scenery_image(user['id'],scenery_match[1],scenery_match[2],int(form.get('revision','0')),
                field(form,'code',3),field(form,'digest',64),form.get('accept_cost')=='1')
            self.redirect(f'/companies/{scenery_match[1]}/workflow/jobs/{scenery_match[2]}')
            return True
        catalog_match = re.fullmatch(rf'/companies/({ID})/workflow/jobs/({ID})/catalog/decision', path)
        if catalog_match:
            store.decide_catalog(user['id'],catalog_match[1],catalog_match[2],int(form.get('revision','0')),
                                 field(form,'digest',64),form.get('decision',''),form.get('feedback','').strip())
            self.redirect(f'/companies/{catalog_match[1]}/workflow/jobs/{catalog_match[2]}')
            return True
        step_match = STEP_PATH.fullmatch(path)
        step_update_match = STEP_UPDATE_PATH.fullmatch(path)
        step_order_match = STEP_ORDER_PATH.fullmatch(path)
        job_match = JOB_PATH.fullmatch(path)
        job_action_match = JOB_ACTION_PATH.fullmatch(path)
        if step_match:
            name = field(form, "name", 80)
            kind = form.get("kind", "")
            if kind not in ("script", "character", "background", "prop", "custom"):
                raise InvalidRequest("Loại bước chưa hợp lệ.")
            role_id = form.get("role_id", "")
            store.add_workflow_step(user["id"], step_match[1], name, kind, role_id, form.get("review_required") == "1")
            self.redirect(f"/companies/{step_match[1]}/workflow")
            return True
        if step_update_match:
            store.update_workflow_step(user["id"], step_update_match[1], step_update_match[2],
                                       form.get("role_id", ""), form.get("review_required") == "1")
            self.redirect(f"/companies/{step_update_match[1]}/workflow")
            return True
        if step_order_match:
            order = field(form, "order", 2000).split(",")
            if not all(re.fullmatch(ID, item) for item in order):
                raise InvalidRequest("Thứ tự bước chưa hợp lệ.")
            store.reorder_workflow_steps(user["id"], step_order_match[1], order)
            self.respond(b"ok", content_type="text/plain; charset=utf-8")
            return True
        if job_match:
            title = field(form, "title", 180)
            brief = field(form, "brief", 6000)
            project_id = form.get("project_id", "").strip()
            if len(project_id) > 100:
                raise InvalidRequest("Mã dự án quá dài.")
            store.ensure_workflow(user["id"], job_match[1])
            try:
                job_id = store.add_workflow_job(user["id"], job_match[1], title, brief, project_id,
                                                form.get("review_enabled") == "1")
            except ValueError as error:
                raise InvalidRequest(str(error)) from error
            self.redirect(f"/companies/{job_match[1]}/workflow/jobs/{job_id}")
            return True
        if job_action_match:
            company_id, job_id, action = job_action_match.groups()
            if action == "move":
                store.move_workflow_job(user["id"], company_id, job_id, field(form, "step_id", 36))
                self.respond(b"ok", content_type="text/plain; charset=utf-8")
            elif action == "review-mode":
                store.set_workflow_review_mode(user["id"], company_id, job_id, form.get("mode", "inherit"))
                self.redirect(f"/companies/{company_id}/workflow/jobs/{job_id}")
            elif action in ("approve", "reject", "decline"):
                feedback = form.get("feedback", "").strip()
                if len(feedback) > 2000:
                    raise InvalidRequest("Góp ý quá dài.")
                try:
                    rating = int(form.get("rating", "4"))
                    store.review_workflow_job(user["id"], company_id, job_id, action == "approve", feedback, rating,
                        decision="rejected" if action == "decline" else None, expected_run=form.get("run_id", ""))
                except ValueError as error:
                    raise InvalidRequest(str(error))
                self.redirect(f"/companies/{company_id}/workflow/jobs/{job_id}")
            else:
                try:
                    store.retry_workflow_job(user["id"], company_id, job_id)
                except ValueError as error:
                    raise InvalidRequest(str(error))
                self.redirect(f"/companies/{company_id}/workflow/jobs/{job_id}")
            return True
        return False
