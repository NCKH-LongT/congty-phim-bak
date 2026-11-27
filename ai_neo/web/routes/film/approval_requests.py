"""Create passcode approval requests for legacy local video jobs."""

from ai_neo.store import NotFound
from ai_neo.web.patterns import REEL_JOB_REQUEST_PATH, REEL_TAKE_REQUEST_PATH
from ai_neo.web.validation import InvalidRequest


class FilmApprovalRequestRoutes:
    def write_film_approval_request(self, user, form):
        path = self.path_only
        store = self.server.store
        reel_job = REEL_JOB_REQUEST_PATH.fullmatch(path)
        reel_take = REEL_TAKE_REQUEST_PATH.fullmatch(path)
        if reel_job or reel_take:
            company_id, job_id = (reel_job or reel_take).group(1, 2)
            store.workflow_job(user["id"], company_id, job_id)
            kind = ("script_approve" if reel_job[3] == "script" else "video_render") if reel_job else "take_approve"
            target = job_id if reel_job else reel_take[3]
            if reel_take:
                take = store.video_take(user["id"], company_id, target)
                if take["job_id"] != job_id:
                    raise NotFound
            try:
                request_id = store.mcp_request(user["id"], company_id, kind, target)
            except ValueError as error:
                raise InvalidRequest(str(error))
            self.redirect(f"/account/mcp/requests/{request_id}")
            return True
        return False
