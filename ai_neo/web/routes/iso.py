"""Company-scoped ISO overview routes."""

import re

from ai_neo.views.iso import iso_page
from ai_neo.iso import releases, dispatch
from ai_neo.web.patterns import ID
from ai_neo.web.validation import InvalidRequest

ISO_PATH = re.compile(rf"/companies/({ID})/iso")


class IsoRoutes:
    def read_iso(self, user):
        match = ISO_PATH.fullmatch(self.path_only)
        if not match:
            return False
        if not user:
            self.redirect("/login")
            return True
        store = self.server.store
        company, departments = store.company(user["id"], match[1])
        workflow, revisions, slots = store.iso_workflow_context(user["id"], match[1])
        iso_department = next(
            department for department, _ in departments if department["system_key"] == "iso"
        )
        models = {model["id"]: model for model in store.models(user["id"], match[1])}
        assigned_model = models.get(iso_department["model_id"])
        if assigned_model and (assigned_model["modality"] != "text" or not assigned_model["enabled"]):
            assigned_model = None
        from ai_neo.iso.custom_runner import readiness, recent_runs
        custom_readiness = readiness(store, user['id'], match[1]) if company['template'] == 'empty' else None
        custom_runs = recent_runs(store, user['id'], match[1]) if company['template'] == 'empty' else ()
        self.html(
            iso_page(
                user,
                store.companies(user["id"]),
                company,
                workflow,
                revisions,
                slots,
                store.iso_agent_id(user["id"], match[1]),
                self.csrf,
                assigned_model=assigned_model,
                management=releases.dashboard(store, user["id"], match[1]),
                employees=store.agents_all(user["id"], match[1]),
                company_builds=store.company_builds(user["id"],match[1]) if company["template"] == "empty" else (),
                company_departments=departments,
                custom_readiness=custom_readiness,
                custom_runs=custom_runs,
            )
        )
        return True

    def write_iso(self, user, form):
        reconcile_custom = re.fullmatch(rf'/companies/({ID})/iso/custom-runs/({ID})/reconcile', self.path_only)
        if reconcile_custom:
            from ai_neo.iso.custom_runner import reconcile_run
            try:
                result = reconcile_run(self.server.store,user['id'],reconcile_custom[1],reconcile_custom[2])
            except ValueError as error:
                raise InvalidRequest(str(error)) from error
            if result['state'] != 'dispatched':
                raise InvalidRequest(f'n8n còn {result["missing"]} bước chưa có callback; kiểm execution trước khi đối soát lại.')
            self.redirect('/companies/' + reconcile_custom[1] + '/iso#iso-custom-runs')
            return True
        run = re.fullmatch(rf'/companies/({ID})/iso/run-custom', self.path_only)
        if run:
            from ai_neo.iso.custom_runner import start
            try:
                start(self.server.store,user['id'],run[1],form.get('brief',''),form.get('request_id',''))
            except ValueError as error:
                raise InvalidRequest(str(error)) from error
            self.redirect('/companies/' + run[1] + '/iso#iso-company-builds')
            return True
        build = re.fullmatch(rf"/companies/({ID})/iso/company-builds/({ID})/(apply|reject)", self.path_only)
        if build:
            try:
                self.server.store.decide_company_build(user["id"],build[1],build[2],
                    form.get("hash",""),build[3])
            except ValueError as error:
                raise InvalidRequest(str(error)) from error
            self.redirect("/companies/" + build[1] + "/iso#iso-company-builds")
            return True
        match = re.fullmatch(
            rf"/companies/({ID})/iso/({ID})/(simulate|approve|reject|publish|pause|resume|reconcile|repair|close|rollback|inspect|import|assign)",
            self.path_only,
        )
        if not match:
            return False
        company, rev, action = match.groups()
        store, owner = self.server.store, user["id"]
        try:
            self.iso_action(store, owner, company, rev, action, form)
        except ValueError as error:
            raise InvalidRequest(str(error)) from error
        self.redirect("/companies/" + company + "/iso#iso-releases")
        return True

    @staticmethod
    def iso_action(store, owner, company, rev, action, form):
        if action == "assign":
            releases.assign(store, owner, company, rev, form.get("employee", ""), form.get("previous", ""))
        elif action in ("pause", "resume"):
            releases.admission(store, owner, company, rev, action == "pause")
        elif action == "rollback":
            dispatch.rollback(
                store, owner, company, rev, int(form.get("epoch", "-1")), form.get("reason", "")
            )
        elif action == "reconcile":
            dispatch.reconcile(store, owner, company, rev)
        elif action == "repair":
            dispatch.repair_candidate(store, owner, company, rev, form.get("hash", ""))
        elif action == "close":
            dispatch.close_missing_candidate(store, owner, company, rev, form.get("reason", ""))
        elif action == "inspect":
            dispatch.inspect(store, owner, company, rev)
        elif action == "import":
            dispatch.import_editor(store, owner, company, rev)
        else:
            releases.decide(store, owner, company, rev, form.get("hash", ""), action, form.get("reason", ""))
