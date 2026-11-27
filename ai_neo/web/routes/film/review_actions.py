"""Human review decisions with project and resource checks."""

from ai_neo import film_mcp
from ai_neo.web.validation import InvalidRequest, field


class FilmReviewActions:
    def _film_review_actions(self, user, company_id, project_id, action, form):
        store = self.server.store
        def tool(name, args):
            return film_mcp.tool_data(store, user['id'], company_id, name, args)
        if action == 'send-image-to-inbox':
            job_id = field(form,'job_id',100)
            jobs = tool('film_list_jobs', {'projectId': project_id})
            if not any(job['id'] == job_id and job.get('status') == 'READY' and job.get('title') == 'Tạo ảnh' for job in jobs):
                raise InvalidRequest('Ảnh không còn sẵn sàng để đưa vào hộp duyệt.')
            tool('film_review_generated_content', {'jobId': job_id, 'action': 'approve'})
        elif action == 'review-job':
            job_id = field(form,'job_id',100)
            decision = form.get('action')
            if decision not in ('approve','reject'):
                raise InvalidRequest('Quyết định không hợp lệ.')
            context = tool('film_get_review_context', {'jobId': job_id})
            if context.get('projectId') != project_id or context.get('status') != 'READY' or context.get('workflow') not in ('film_plan','image_prompt_catalog'):
                raise InvalidRequest('Nội dung không còn chờ duyệt trong dự án.')
            tool('film_review_generated_content', {'jobId': job_id, 'action': decision})
        elif action == 'approve-episode':
            episode_id = field(form,'episode_id',100)
            _, project = self.film_project_data(user, company_id)
            if episode_id not in {episode['id'] for episode in project.get('episodes', [])}:
                raise InvalidRequest('Tập không thuộc dự án.')
            tool('film_approve_episode_script', {'episodeId': episode_id})
        elif action == 'review-image':
            item_id = field(form,'item_id',100)
            batches = tool('film_get_import_status', {'projectId': project_id})
            if not any(item['id'] == item_id and item.get('reviewStatus') == 'PENDING' for batch in batches for item in batch.get('items', [])):
                raise InvalidRequest('Ảnh không còn chờ duyệt trong dự án.')
            decision = form.get('action')
            if decision not in ('approve','reject'):
                raise InvalidRequest('Quyết định không hợp lệ.')
            tool('film_review_import_image', {'itemId': item_id, 'action': decision})
        elif action in ('review-take', 'transcribe-take'):
            take_id = field(form,'take_id',100)
            takes = tool('film_get_project_takes', {'projectId': project_id})
            take = next((take for take in takes if take['id'] == take_id), None)
            if not take:
                raise InvalidRequest('Take không thuộc dự án.')
            if action == 'review-take':
                decision = form.get('action')
                if decision not in ('approve','reject') or take['status'] != 'PENDING':
                    raise InvalidRequest('Take không còn chờ duyệt.')
                tool('film_review_take', {'takeId': take_id, 'action': decision})
            else:
                if take['status'] != 'APPROVED':
                    raise InvalidRequest('Take cần được duyệt trước khi trích xuất SRT.')
                tool('film_start_shot_transcription', {'projectId': project_id, 'takeId': take_id, 'durationSec': take['durationSec']})
