"""Project metadata and script draft/import actions."""

import json
import secrets
from ai_neo.views.film_review import film_import_preview_page
from ai_neo import film_mcp
from ai_neo.web.validation import InvalidRequest, field


class FilmProjectActions:
    def _film_project_actions(self, user, company_id, project_id, action, form):
        store = self.server.store
        def tool(name, args):
            return film_mcp.tool_data(store, user['id'], company_id, name, args)
        if action == 'create-project':
            result = tool('film_create_project', {'workspaceId': field(form, 'workspace_id', 100), 'name': field(form, 'name', 120), 'synopsis': form.get('synopsis','')[:5000], 'genre': form.get('genre','')[:120], 'targetDurationMin': int(form.get('duration') or 60), 'aspectRatio': form.get('aspect','16:9')})
            store.set_film_project(user['id'], company_id, result['id'])
        elif action == 'select-project':
            project_id = field(form, 'project_id', 100)
            projects = film_mcp.list_projects(store, user['id'], company_id)
            if project_id not in {project['id'] for project in projects}:
                raise InvalidRequest('Dự án không thuộc tài khoản Film Studio.')
            store.set_film_project(user['id'], company_id, project_id)
        elif action == 'update-project':
            tool('film_update_project', {'projectId': project_id, 'changes': {'name': field(form,'name',120), 'synopsis': form.get('synopsis','')[:5000], 'genre': form.get('genre','')[:120], 'visualStyle': form.get('visual_style','')[:500], 'targetDurationMin': int(form.get('duration') or 60)}})
        elif action == 'submit-script':
            tool('film_submit_byteplus_script', {'projectId': project_id, 'text': field(form,'script',100000), 'idempotencyKey': secrets.token_urlsafe(24)})
        elif action in ('preview-script', 'import-script'):
            document = json.loads(field(form,'document',180000))
            mode = form.get('mode','merge')
            if mode not in ('merge','override') or not isinstance(document, dict):
                raise InvalidRequest('Script transfer hoặc chế độ không hợp lệ.')
            arguments = {'projectId': project_id, 'document': document, 'mode': mode, 'autoMapAssets': True}
            if action == 'preview-script':
                preview = tool('film_preview_episode_import', arguments)
                self.html(film_import_preview_page(company_id, form['document'], mode, preview, self.csrf))
                return True
            tool('film_import_episodes', arguments)
