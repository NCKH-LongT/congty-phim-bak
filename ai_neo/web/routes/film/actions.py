"""Dispatch authenticated workspace actions to their feature modules."""

from ai_neo import film_mcp
from ai_neo.store import NotFound
from ai_neo.web.patterns import FILM_MANAGE_PATH
from .project_actions import FilmProjectActions
from .media_actions import FilmMediaActions
from .review_actions import FilmReviewActions


ACTION_HANDLERS = {
    'create-project': '_film_project_actions',
    'select-project': '_film_project_actions',
    'update-project': '_film_project_actions',
    'submit-script': '_film_project_actions',
    'preview-script': '_film_project_actions',
    'import-script': '_film_project_actions',
    'generate-image': '_film_media_actions',
    'upload-local-image': '_film_media_actions',
    'generate-video': '_film_media_actions',
    'save-srt': '_film_media_actions',
    'link-srt-shot': '_film_media_actions',
    'send-image-to-inbox': '_film_review_actions',
    'review-job': '_film_review_actions',
    'approve-episode': '_film_review_actions',
    'review-image': '_film_review_actions',
    'review-take': '_film_review_actions',
    'transcribe-take': '_film_review_actions',
}


class FilmActionRoutes(FilmProjectActions, FilmMediaActions, FilmReviewActions):
    def write_film_action(self, user, form):
        match = FILM_MANAGE_PATH.fullmatch(self.path_only)
        if not match:
            return False
        company_id, action = match.groups()
        store = self.server.store
        store.company(user['id'], company_id)
        project_id = '' if action in ('create-project', 'select-project') else film_mcp.selected_project(store, user['id'], company_id)
        if action not in ACTION_HANDLERS:
            raise NotFound
        handler = getattr(self, ACTION_HANDLERS[action])
        if not handler(user, company_id, project_id, action, form):
            self.redirect(f'/companies/{company_id}/film')
        return True
