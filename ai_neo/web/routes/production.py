"""Production HTTP routes; return True after handling a request."""

from http import HTTPStatus
import re
from ai_neo.web.patterns import (
    ID,
    PRODUCTION_PATH,
    EPISODE_PATH,
    EPISODE_BUDGET_PATH,
    SHOT_CREATE_PATH,
    SHOT_DETAIL_PATH,
    SHOT_PART_PATH,
    SHOT_APPROVE_PATH,
    SHOT_ASSET_PATH,
    SHOT_TAKE_PATH,
    SHOT_EDIT_PATH,
    RENDER_EXPORT_PATH,
    EXPORT_APPROVE_PATH,
)
from ai_neo.web.validation import InvalidRequest, field


class ProductionRoutes:
    def read_production(self, user):
        path = self.path_only
        production_match = PRODUCTION_PATH.fullmatch(path)
        if production_match:
            if user:
                company, _ = self.server.store.company(user['id'], production_match[1])
                if company['studio_profile']:
                    self.redirect(f"/companies/{company['id']}/studio")
                else:
                    self.show_production(user, production_match[1])
            else:
                self.redirect('/login')
            return True
        shot_match = SHOT_DETAIL_PATH.fullmatch(path)
        if shot_match:
            self.show_shot(user, shot_match[1], shot_match[2]) if user else self.redirect("/login")
            return True
        return False

    def write_production(self, user, form):
        path = self.path_only
        store = self.server.store
        episode_create = EPISODE_PATH.fullmatch(path)
        episode_budget = EPISODE_BUDGET_PATH.fullmatch(path)
        shot_create = SHOT_CREATE_PATH.fullmatch(path)
        shot_part = SHOT_PART_PATH.fullmatch(path)
        shot_approve = SHOT_APPROVE_PATH.fullmatch(path)
        if episode_create:
            try:
                budget = float(form.get("budget", "0"))
                store.create_episode(user["id"], episode_create[1], field(form, "title", 180),
                                     form.get("brief", "")[:6001], budget)
            except ValueError as error:
                raise InvalidRequest(str(error))
            self.redirect(f"/companies/{episode_create[1]}/production")
            return True
        if episode_budget:
            try:
                budget = float(form.get("budget", "0"))
                valid = store.approve_episode_budget(user["id"], episode_budget[1], episode_budget[2],
                                                     budget, form.get("passcode", ""))
            except ValueError as error:
                raise InvalidRequest(str(error))
            if not valid:
                raise InvalidRequest("Passcode không đúng.", HTTPStatus.FORBIDDEN)
            self.redirect(f"/companies/{episode_budget[1]}/production")
            return True
        if shot_create:
            try:
                duration = float(form.get("duration", "0"))
                shot_id = store.create_shot(user["id"], shot_create[1], shot_create[2],
                                            field(form, "brief", 6000), duration, form.get("aspect", ""))
            except ValueError as error:
                raise InvalidRequest(str(error))
            self.redirect(f"/companies/{shot_create[1]}/production/shots/{shot_id}")
            return True
        if shot_part:
            company_id, shot_id, kind, action = shot_part.groups()
            try:
                if action == "save":
                    revision = int(form.get("revision", "-1"))
                    store.save_shot_part(user["id"], company_id, shot_id, kind,
                                         field(form, "result_text", 20000), revision)
                else:
                    store.retry_shot_part(user["id"], company_id, shot_id, kind)
            except ValueError as error:
                raise InvalidRequest(str(error))
            self.redirect(f"/companies/{company_id}/production/shots/{shot_id}")
            return True
        if shot_approve:
            try:
                revision = int(form.get("revision", "-1"))
                valid = store.approve_shot(user["id"], shot_approve[1], shot_approve[2],
                                           revision, form.get("passcode", ""))
            except ValueError as error:
                raise InvalidRequest(str(error))
            if not valid:
                raise InvalidRequest("Passcode không đúng.", HTTPStatus.FORBIDDEN)
            self.redirect(f"/companies/{shot_approve[1]}/production/shots/{shot_approve[2]}")
            return True
        shot_asset = SHOT_ASSET_PATH.fullmatch(path)
        if shot_asset:
            company_id, shot_id, action = shot_asset.groups()
            asset_id = form.get("asset_id", "")
            if not re.fullmatch(ID, asset_id):
                raise InvalidRequest("Mã ảnh chưa hợp lệ")
            store.link_shot_asset(user["id"], company_id, shot_id, asset_id, action == "unlink")
            self.redirect(f"/companies/{company_id}/production/shots/{shot_id}")
            return True
        shot_take = SHOT_TAKE_PATH.fullmatch(path)
        if shot_take:
            company_id, shot_id = shot_take.groups()
            take_id = form.get("take_id", "")
            if not re.fullmatch(ID, take_id):
                raise InvalidRequest("Mã take chưa hợp lệ")
            try:
                store.link_shot_take(user["id"], company_id, shot_id, take_id)
            except ValueError as error:
                raise InvalidRequest(str(error))
            self.redirect(f"/companies/{company_id}/production/shots/{shot_id}")
            return True
        shot_edit = SHOT_EDIT_PATH.fullmatch(path)
        if shot_edit:
            company_id, shot_id = shot_edit.groups()
            try:
                store.save_shot_editing(user["id"], company_id, shot_id,
                                        form.get("subtitle", ""), form.get("music", ""), form.get("sfx", ""))
            except ValueError as error:
                raise InvalidRequest(str(error))
            self.redirect(f"/companies/{company_id}/production/shots/{shot_id}")
            return True
        render_export = RENDER_EXPORT_PATH.fullmatch(path)
        if render_export:
            try:
                store.prepare_episode_export(user["id"], render_export[1], render_export[2])
            except ValueError as error:
                raise InvalidRequest(str(error))
            self.redirect(f"/companies/{render_export[1]}/production")
            return True
        export_approve = EXPORT_APPROVE_PATH.fullmatch(path)
        if export_approve:
            try:
                valid = store.approve_timeline_export(user["id"], export_approve[1], export_approve[2],
                                                      form.get("passcode", ""))
            except ValueError as error:
                raise InvalidRequest(str(error))
            if not valid:
                raise InvalidRequest("Passcode không đúng.", HTTPStatus.FORBIDDEN)
            self.redirect(f"/companies/{export_approve[1]}/production")
            return True
        return False
