"""Explicit image/video generation, PNG upload and subtitle actions."""

import json
import secrets
from ai_neo import film_mcp
from ai_neo.web.validation import InvalidRequest, field


class FilmMediaActions:
    def _film_media_actions(self, user, company_id, project_id, action, form):
        store = self.server.store
        def tool(name, args):
            return film_mcp.tool_data(store, user['id'], company_id, name, args)
        if action == 'generate-image':
            provider = form.get('provider','mock')
            if provider not in ('mock','byteplus'):
                raise InvalidRequest('Provider ảnh không hợp lệ.')
            args={'projectId': project_id, 'provider': provider, 'model': 'mock-image' if provider == 'mock' else 'dola-seedream-5-0-flash-260915', 'prompt': field(form,'prompt',2000), 'logicalId': field(form,'logical_id',80), 'name': field(form,'asset_name',120), 'type': field(form,'type',20), 'confirmPaid': form.get('confirm_paid') == '1', 'idempotencyKey': field(form,'request_key',100)}
            if provider=='byteplus':
                try:
                    store.hold_image_credit(user['id'],company_id,args,expected_revision=int(form.get('price_revision','0')))
                except ValueError as error:
                    raise InvalidRequest(str(error)) from error
            tool('film_generate_image',args)
        elif action == 'upload-local-image':
            film_mcp.upload_local_png(store, user['id'], company_id, field(form,'asset_id',100), field(form,'catalog_code',3), field(form,'variant',110))
        elif action == 'generate-video':
            request = json.loads(field(form,'request',12000))
            if not isinstance(request, dict):
                raise InvalidRequest('Yêu cầu video phải là JSON object.')
            request.setdefault('idempotencyKey', secrets.token_urlsafe(24))
            shot_id = field(form,'shot_id',100)
            shot = tool('film_get_shot_work', {'shotId': shot_id})
            if shot.get('scene', {}).get('episode', {}).get('projectId') != project_id:
                raise InvalidRequest('Shot không thuộc dự án đang chọn.')
            tool('film_generate_shot_video', {'shotId': shot_id, 'request': request})
        elif action == 'save-srt':
            job_id = field(form,'job_id',100)
            data = tool('film_get_shot_srt', {'projectId': project_id, 'jobId': job_id})
            if data.get('status') != 'READY' or not data.get('takeId'):
                raise InvalidRequest('SRT chưa sẵn sàng.')
            store.save_film_srt(user['id'], company_id, project_id, data['takeId'], job_id, data['srt'])
        elif action == 'link-srt-shot':
            job_id = field(form,'job_id',100)
            shot_id = field(form,'shot_id',100)
            saved = store.film_srt_export(user['id'], company_id, job_id)
            if saved['project_id'] != project_id:
                raise InvalidRequest('SRT không thuộc dự án đang chọn.')
            store.link_film_srt_to_shot(user['id'], company_id, shot_id, job_id)
