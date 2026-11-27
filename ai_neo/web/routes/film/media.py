"""Authenticated image/video previews, JSON exports and subtitles."""

import json
import base64
import re
from urllib.parse import parse_qs, urlsplit
from ai_neo import film_mcp
from ai_neo.store import NotFound
from ai_neo.web.validation import InvalidRequest
from ai_neo.web.patterns import ID
from .patterns import FILM_SCRIPT, FILM_FILE, FILM_RENDER_SRT, FILM_JOB_PREVIEW, FILM_SAVED_SRT


class FilmMediaRoutes:
    def read_film_media(self, user):
        path = self.path_only
        script = FILM_SCRIPT.fullmatch(path)
        media = FILM_FILE.fullmatch(path)
        render_srt = FILM_RENDER_SRT.fullmatch(path)
        job_preview = FILM_JOB_PREVIEW.fullmatch(path)
        saved_srt = FILM_SAVED_SRT.fullmatch(path)
        if not (script or media or render_srt or job_preview or saved_srt):
            return False
        if not user:
            self.redirect('/login')
            return True
        company_id = (script or media or render_srt or job_preview or saved_srt)[1]
        store = self.server.store
        store.company(user['id'], company_id)
        if saved_srt:
            row = store.film_srt_export(user['id'], company_id, saved_srt[2])
            self.respond(row['srt'].encode(), content_type='application/x-subrip; charset=utf-8')
            return True
        if script:
            project_id = film_mcp.selected_project(store, user['id'], company_id)
            document = film_mcp.tool_data(store, user['id'], company_id, 'film_get_script_transfer', {'projectId': project_id})
            self.respond(json.dumps(document, ensure_ascii=False, indent=2).encode(), content_type='application/json; charset=utf-8')
            return True
        if job_preview:
            project_id = film_mcp.selected_project(store, user['id'], company_id)
            jobs = film_mcp.tool_data(store, user['id'], company_id, 'film_list_jobs', {'projectId': project_id})
            if not any(job['id'] == job_preview[2] and job.get('status') == 'READY' and job.get('title') == 'Tạo ảnh' for job in jobs):
                raise NotFound
            data = film_mcp.tool_data(store, user['id'], company_id, 'film_get_generated_image_preview', {'jobId': job_preview[2]})
            self.respond(base64.b64decode(data['base64'], validate=True), content_type='image/webp')
            return True
        if render_srt:
            render_id = parse_qs(urlsplit(self.path).query).get('render_id', [''])[0]
            if not re.fullmatch(ID, render_id):
                raise InvalidRequest('Render ID không hợp lệ.')
            project_id = film_mcp.selected_project(store, user['id'], company_id)
            data = film_mcp.tool_data(store, user['id'], company_id, 'film_get_render_srt', {'projectId': project_id, 'renderId': render_id})
            self.respond(data['srt'].encode(), content_type='application/x-subrip; charset=utf-8')
            return True
        if media:
            project_id = film_mcp.selected_project(store, user['id'], company_id)
            if media[3]:
                batches = film_mcp.tool_data(store, user['id'], company_id, 'film_get_import_status', {'projectId': project_id})
                if not any(item['id'] == media[3] for batch in batches for item in batch.get('items', [])):
                    raise NotFound
                data = film_mcp.tool_data(store, user['id'], company_id, 'film_get_image_preview', {'itemId': media[3]})
                self.respond(base64.b64decode(data['base64'], validate=True), content_type=data.get('mimeType', 'image/webp'))
                return True
            if media[4]:
                takes = film_mcp.tool_data(store, user['id'], company_id, 'film_get_project_takes', {'projectId': project_id})
                if not any(take['id'] == media[4] for take in takes):
                    raise NotFound
                requested = self.headers.get('Range', 'bytes=0-')
                match = re.fullmatch(r'bytes=(\d+)-(\d*)', requested)
                if not match:
                    raise InvalidRequest('Range video không hợp lệ.')
                offset = int(match[1])
                end = int(match[2]) if match[2] else offset + 262143
                if end < offset:
                    raise InvalidRequest('Range video không hợp lệ.')
                data = film_mcp.tool_data(store, user['id'], company_id, 'film_get_take_video_chunk', {'takeId': media[4], 'offset': offset, 'length': min(end - offset + 1, 262144)})
                chunk = base64.b64decode(data['base64'], validate=True)
                self.send_response(206)
                self.send_header('Content-Type', 'video/mp4')
                self.send_header('Accept-Ranges', 'bytes')
                self.send_header('Content-Range', f'bytes {offset}-{offset + len(chunk) - 1}/{data["total"]}')
                self.send_header('Content-Length', str(len(chunk)))
                self.send_header('Cache-Control', 'private, no-store')
                self.end_headers()
                self.wfile.write(chunk)
                return True
            job_id = media[5]
            data = film_mcp.tool_data(store, user['id'], company_id, 'film_get_shot_srt', {'projectId': project_id, 'jobId': job_id})
            if data.get('status') != 'READY':
                raise InvalidRequest('SRT chưa sẵn sàng. Hãy thử lại khi tác vụ hoàn tất.')
            self.respond(data['srt'].encode(), content_type='application/x-subrip; charset=utf-8')
            return True
