"""Public FilmRoutes mixin; keep handler dispatch and URL contracts stable."""

from .connection import FilmConnectionRoutes
from .workspace import FilmWorkspaceRoutes
from .media import FilmMediaRoutes
from .actions import FilmActionRoutes
from .approval_requests import FilmApprovalRequestRoutes


class FilmRoutes(FilmConnectionRoutes, FilmWorkspaceRoutes, FilmMediaRoutes,
                 FilmActionRoutes, FilmApprovalRequestRoutes):
    def read_film(self, user):
        from ai_neo.film_mcp.config import legacy_film_enabled
        if not legacy_film_enabled():
            return False
        return (self.read_film_connection(user) or self.read_film_workspace(user)
                or self.read_film_media(user))

    def write_film(self, user, form):
        from ai_neo.film_mcp.config import legacy_film_enabled
        if not legacy_film_enabled():
            return False
        return (self.write_film_action(user, form) or self.write_film_approval_request(user, form)
                or self.write_film_connection(user, form))


__all__ = ['FilmRoutes']
