"""Execute one durable Film Studio operation outside SQLite transactions."""

import json
from ai_neo.film_mcp.config import FilmAuthError, legacy_film_enabled
from .protocol import FilmClient, FilmWait, object_result, project_result


def sync_output(client, op):
    payload = op['payload']
    try:
        packet = json.loads(payload['content'])
    except ValueError:
        packet = {}
    episodes = packet.get('episodes') if isinstance(packet, dict) else None
    if payload['node'] == 'shots' and episodes and not payload.get('review_sync'):
        # The server validates the complete import document and approved references.
        # Keep its revision in the request; never turn a conflict into an override.
        current = object_result(client.call('film_get_script_transfer', {'projectId': op['film_project_id']}))
        client.call('film_get_asset_catalog', {'projectId': op['film_project_id']})
        if current.get('projectId') != op['film_project_id'] or not current.get('baseRevision'):
            raise ValueError('Script transfer không khớp dự án hoặc thiếu revision.')
        document = dict(current, episodes=episodes)
        args = dict(projectId=op['film_project_id'], document=document, mode='merge', autoMapAssets=True)
        preview = object_result(client.call('film_preview_episode_import', args))
        if preview.get('revisionMatches') is not True:
            raise FilmWait('Kịch bản ngoài đã đổi. Quản lý chờ kiểm tra revision trước khi nhập shot.', 'waiting_review')
        mapping = preview.get('assetMapping') or {}
        if mapping.get('unresolved') != [] or mapping.get('unresolvedCount') != 0:
            raise FilmWait('Cần duyệt đủ ảnh tham chiếu trên Film Studio trước khi nhập shot.', 'waiting_review')
        return client.call('film_import_episodes', args, write=True)
    # General plan artifacts require the extension documented in update.md.
    # Sending arbitrary prose to the screenplay parser would lose structure.
    args = dict(projectId=op['film_project_id'], sourcePlanId=op['plan_id'],
                sourceJobId=op['job_id'], sourceRunId=op['run_id'], inputRevision=op['revision'],
                kind='script' if payload['node'] == 'episode' else payload['node'], content=payload['content'],
                internalReview=payload['internal_review'], idempotencyKey=op['id'])
    return project_result(client.call('film_sync_plan_artifact', args, write=True), op['film_project_id'])


def film_sync_once(store):
    if not legacy_film_enabled():
        return False
    op = store.claim_film_operation()
    if not op:
        return False
    client = None
    try:
        client = FilmClient(store, op)
        if op['kind'] == 'create_project':
            # A local Project ID or company-wide selection is never an external ID.
            result = object_result(client.call('film_create_project', dict(name=op['payload']['title'],
                brief=op['payload']['brief'], sourcePlanId=op['plan_id'], idempotencyKey=op['id']), write=True))
            project_id = result.get('projectId')
            if not isinstance(project_id, str) or not project_id.strip() or len(project_id) > 100:
                raise ValueError('Film Studio không trả projectId hợp lệ; cần kiểm tra trước khi tạo lại.')
            store.finish_film_operation(op, 'succeeded', result, project=result)
        elif not op['film_project_id']:
            with store.connect() as connection:
                store._film_request_missing_project(connection, op['plan_id'])
            raise FilmWait('Chờ quản lý tạo dự án Film Studio cho kế hoạch này.', 'waiting_project')
        elif op['kind'] == 'check_project':
            result = object_result(client.call('film_get_project', {'projectId': op['film_project_id']}))
            if result.get('id', result.get('projectId')) != op['film_project_id']:
                raise ValueError('Không tìm thấy đúng dự án đã liên kết. Quản lý cần kiểm tra quyền truy cập hoặc dự án bị xóa trên Film Studio.')
            store.finish_film_operation(op, 'succeeded', result)
        elif op['kind'] == 'sync_plan':
            result = project_result(client.call('film_update_project', dict(projectId=op['film_project_id'],
                name=op['payload']['title'], brief=op['payload']['brief'], scope={k: op['payload'][k] for k in ('episode','shot_group','shot')},
                sourcePlanId=op['plan_id'], sourceRevision=op['revision'], idempotencyKey=op['id']), write=True), op['film_project_id'])
            store.finish_film_operation(op, 'succeeded', result, project=result)
        elif op['kind'] == 'sync_output':
            result = sync_output(client, op)
            store.finish_film_operation(op, 'succeeded', result)
        elif op['kind'] == 'sync_review':
            from .review_sync import sync_review
            result = sync_review(store, client, op)
            store.finish_film_operation(op, 'succeeded', result)
        elif op['kind'] == 'media':
            from .media import execute_media
            execute_media(store, client, op)
        else:
            raise ValueError('Loại đồng bộ chưa được hỗ trợ.')
    except FilmWait as error:
        store.finish_film_operation(op, error.status, error=str(error))
    except FilmAuthError as error:
        status = 'uncertain' if op['kind'] != 'sync_review' and client and client.write_started and not op['remote_job_id'] else 'waiting_connection'
        store.finish_film_operation(op, status, error=str(error))
    except ValueError as error:
        store.finish_film_operation(op, 'uncertain' if client and client.write_started else 'error', error=str(error))
    except Exception as error:
        # A timeout after a write may already have charged/created a remote object.
        # Retain the receipt, never generate again merely because a poll failed.
        status = 'waiting_review' if op['kind'] == 'sync_review' else 'polling' if op['remote_job_id'] else 'uncertain' if client and client.write_started else 'error'
        store.finish_film_operation(op, status, error=str(error))
    return True
