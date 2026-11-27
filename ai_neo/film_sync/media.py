"""Seedream and video stay in Film Studio; scenery/props use the assigned image API."""

import json
import math
from urllib.parse import urlsplit
from .protocol import FilmWait, object_result, project_result

SEEDANCE_MINI = 'dreamina-seedance-2-0-mini-260615'


def generate_seedance_mini(store, client, op):
    """Use Film Studio's approved shot pack before sending one paid take."""
    target = op['payload']['packet']['filmTarget']
    if target.get('paidConfirmed') is not True:
        raise FilmWait('Đã xác định shot; xác nhận tạo video có phí ngay trong công việc tại Liêm Studio.', 'waiting_review')
    shot_id = target['shotId']
    project_id = op['film_project_id']
    request = target['request']
    options = request['options']
    args = dict(projectId=project_id, shotId=shot_id)
    pack = project_result(client.call('film_prepare_shot_seedance_mini', args), project_id)
    if pack.get('shotId') != shot_id or pack.get('providerModel') != SEEDANCE_MINI:
        raise ValueError('Gói prompt video không khớp shot hoặc model Seedance Mini đã chọn.')
    missing = pack.get('missingPrerequisites')
    if not isinstance(missing, list) or any(not isinstance(value, str) for value in missing):
        raise ValueError('Film Studio trả điều kiện tạo video chưa hợp lệ.')
    if missing or not pack.get('scriptVersionId'):
        raise FilmWait('Chờ kịch bản và ảnh đã duyệt cho shot: ' + ', '.join(missing or ['phiên bản kịch bản']), 'waiting_review')
    images = pack.get('submissionImageIds')
    available = pack.get('availableImageIds')
    if (not isinstance(images, list) or not images or any(not isinstance(value, str) or not value for value in images)
            or len(set(images)) != len(images) or not isinstance(available, list)
            or any(value not in available for value in images)):
        raise FilmWait('Shot chưa có bộ ảnh đã duyệt hợp lệ để gửi tạo video.', 'waiting_review')
    if pack.get('providerConfigured') is not True or pack.get('paidEnabled') is not True:
        raise FilmWait('Film Studio chưa bật hoặc cấu hình Seedance Mini cho tài khoản đang kết nối.', 'waiting_review')
    prompt = pack.get('prompt')
    if not isinstance(prompt, str) or not prompt.strip():
        raise FilmWait('Shot chưa có prompt video hợp lệ.', 'waiting_review')
    # The Mini tool has no enforceable USD cap. A finite plan cap must pause
    # before the paid call, as it does for the existing plan media endpoint.
    if json.loads(op['budgets'])['video'] is not None:
        raise FilmWait('Ngân sách USD hữu hạn chưa được Film Studio thực thi khi tạo video có phí.', 'waiting_review')
    submit = dict(args, idempotencyKey=op['id'], confirmPaid=True, prompt=prompt,
                  expectedScriptVersionId=pack['scriptVersionId'],
                  imageVersionIds=images, durationSec=options['durationSec'],
                  resolution=options['resolution'], generateAudio=options['generateAudio'],
                  watermark=options['watermark'])
    client.require('film_get_generation_job', ('projectId', 'jobId'))
    client.require('film_generate_shot_seedance_mini', submit)
    store.reserve_film_media(op, 'video')
    with store.connect() as c:
        changed = c.execute("UPDATE studio_film_operations SET request_sent=1 WHERE id=? AND claim_token=? AND status='running'",
                            (op['id'], op['claim_token']))
        if changed.rowcount != 1:
            raise ValueError('Lượt video đã mất quyền xử lý.')
    receipt = project_result(client.call('film_generate_shot_seedance_mini', submit, write=True), project_id)
    if receipt.get('shotId') != shot_id or not isinstance(receipt.get('jobId'), str) or not receipt['jobId']:
        raise ValueError('Film Studio chưa xác nhận job video của đúng shot.')
    return dict(receipt, status='running', approvedImageVersionIds=images,
                scriptVersionId=pack['scriptVersionId'])


def require_target(client, op):
    target = op['payload']['packet'].get('filmTarget')
    route = op['payload']['route']
    field = {'seedream': 'catalogCode', 'film_video': 'shotId', 'film_render': 'timelineVersionId'}[route]
    if not isinstance(target, dict) or not target.get(field):
        raise FilmWait('Mở kế hoạch → Chọn đích xử lý để chọn nhân vật / shot / timeline trên Film Studio.', 'waiting_review')
    if route == 'film_video':
        if not isinstance(target.get('request'), dict) or not target['request'].get('provider'):
            raise FilmWait('Chọn lại cấu hình video cho Hải trong kế hoạch.', 'waiting_review')
        work = object_result(client.call('film_get_shot_work', {'shotId': target['shotId']}))
        if work.get('scene', {}).get('episode', {}).get('projectId') != op['film_project_id']:
            raise ValueError('Shot không thuộc dự án đã liên kết; chưa gọi tạo video.')
    else:
        from .targets import target_options
        if target[field] not in {key for key, _ in target_options(client.call, op['film_project_id'], op['payload']['node'])}:
            raise FilmWait('Đích đã chọn không còn trong catalog/timeline đã duyệt. Mở kế hoạch để chọn lại.', 'waiting_review')


def media_manifest(result, op):
    result = project_result(result, op['film_project_id'])
    files = result.get('files')
    if not isinstance(files, list) or not files or len(files) > 100:
        raise ValueError('Film Studio chưa trả file media thật.')
    expected = 'png' if op['payload']['node'] in ('characters', 'environment') else 'mp4'
    if op['payload']['node'] == 'characters' and result.get('provider') != 'seedream':
        raise ValueError('Ảnh nhân vật chưa có xác nhận tạo bằng Seedream.')
    for item in files:
        if not isinstance(item, dict) or not all(item.get(k) for k in ('url','asset_id','version','kind')):
            raise ValueError('File media thiếu URL/asset/version/kind.')
        url = urlsplit(item['url'])
        if url.scheme != 'https' or not url.hostname or url.username or url.password or item['kind'] != expected:
            raise ValueError('Đường dẫn hoặc loại media chưa đúng yêu cầu.')
    if expected == 'mp4' and (type(result.get('actual_duration')) not in (int,float) or
            not math.isfinite(result['actual_duration']) or result['actual_duration'] <= 0):
        raise ValueError('Video chưa có thời lượng thực tế hợp lệ.')
    if not result.get('jobId'):
        raise ValueError('Film Studio chưa trả mã job media.')
    if op['remote_job_id'] and result['jobId'] != op['remote_job_id']:
        raise ValueError('Biên nhận media không khớp job Film Studio đang theo dõi.')
    return dict(result, provider_job_id=result['jobId'])


def execute_media(store, client, op):
    if not op['remote_job_id']:
        with store.connect() as c:
            pending = c.execute('''SELECT j.node_key,s.name FROM studio_dependencies d JOIN workflow_jobs j ON j.id=d.requires_id
                JOIN workflow_steps s ON s.id=j.step_id
                WHERE d.job_id=? AND (NOT EXISTS (SELECT 1 FROM studio_film_operations o
                    WHERE o.job_id=j.id AND o.revision=j.input_revision AND o.kind='sync_output' AND o.status='succeeded')
                OR EXISTS (SELECT 1 FROM studio_film_operations review
                    WHERE review.job_id=j.id AND review.revision=j.input_revision AND review.kind='sync_review' AND review.status<>'succeeded'))''',
                (op['job_id'],)).fetchone()
        if pending:
            raise FilmWait('Chờ Film Studio xác nhận đầu vào đã duyệt của ' + pending['name'] +
                           '. Mở công việc đó để xem trạng thái đồng bộ.', 'waiting_project')
    route = op['payload']['route']
    progress = json.loads(op['progress_json'])
    if route == 'seedream' and not op['remote_job_id'] and (
            progress.get('workflow') == 'characters_v2' or not op['request_sent'] and 'film_generate_image' in client.tools):
        from .characters import run_characters
        run_characters(store, client, op)
        return
    if route == 'asset_mapping':
        args = {'projectId': op['film_project_id']}
        from .mapping import prepare_mapping
        catalog = project_result(client.call('film_get_asset_catalog', args), op['film_project_id'])
        document = object_result(client.call('film_get_script_transfer', args))
        if document.get('projectId') != op['film_project_id'] or not document.get('baseRevision'):
            raise ValueError('Kịch bản Film Studio không khớp dự án hoặc thiếu revision.')
        if not any(scene.get('shots') for ep in document.get('episodes', []) for scene in ep.get('scenes', [])):
            raise FilmWait('Chưa có tập và shot trên Film Studio; chờ đồng bộ trước khi gắn ảnh.', 'waiting_review')
        preview = object_result(client.call('film_preview_asset_mapping', args))
        mapping = preview.get('assetMapping') or {}
        if preview.get('revisionMatches') is not True or preview.get('currentRevision') != document['baseRevision']:
            raise FilmWait('Kịch bản Film Studio đã đổi trong khi Mai xem trước; cần đọc lại revision.', 'waiting_review')
        if mapping.get('unresolved') != [] or mapping.get('unresolvedCount') != 0:
            raise FilmWait('Ảnh tham chiếu có mã/tên thiếu hoặc trùng trên Film Studio; cần sửa trước khi gắn.', 'waiting_review')
        draft = None
        if mapping.get('shotsWithoutImages') == 0:
            result = object_result(client.call('film_map_script_assets', dict(args, expectedRevision=preview['currentRevision']), write=True))
        else:
            draft = prepare_mapping(store, op, document, catalog)
            request = dict(args, document=draft, mode='override', autoMapAssets=False)
            check = object_result(client.call('film_preview_episode_import', request))
            if check.get('revisionMatches') is not True or check.get('currentRevision') != document['baseRevision']:
                raise FilmWait('Kịch bản Film Studio đã đổi trong khi Mai chuẩn bị ảnh; cần xem lại bản nháp.', 'waiting_review')
            result = object_result(client.call('film_import_episodes', request, write=True))
        mapped = result.get('assetMapping') or {}
        if mapped.get('unresolved') not in (None, []) or mapped.get('unresolvedCount') not in (None, 0) or mapped.get('shotsWithoutImages') not in (None, 0):
            raise ValueError('Ánh xạ vẫn còn ảnh chưa xác định; chưa chuyển sang video.')
        from .png_upload import checkpoint
        snapshot = project_result(client.call('film_get_script_transfer', args), op['film_project_id'])
        if any(not shot.get('assets') for ep in snapshot.get('episodes', []) for scene in ep.get('scenes', []) for shot in scene.get('shots', [])):
            raise ValueError('Film Studio chưa lưu đủ liên kết ảnh cho mọi shot; cần đối soát bản nháp.')
        if draft is not None:
            expected = {(ep['number'], scene['stableId'], shot['stableId']):
                        {(link['logicalId'], link['versionId'], link['role']) for link in shot['assets']}
                        for ep in draft['episodes'] for scene in ep['scenes'] for shot in scene['shots']}
            actual = {(ep['number'], scene['stableId'], shot['stableId']):
                      {(link['logicalId'], link['versionId'], link['role']) for link in shot.get('assets', [])}
                      for ep in snapshot.get('episodes', []) for scene in ep['scenes'] for shot in scene['shots']}
            if expected != actual:
                raise ValueError('Film Studio lưu liên kết ảnh khác bản Mai đã gửi; cần đối soát trước khi duyệt.')
        checkpoint(store,op,{'review_document': snapshot})
        store.finish_film_mapping(op, dict(result,reviewedScript=snapshot))
        store.finish_film_operation(op, 'succeeded', result)
        return
    if route == 'department_image':
        from .scenery import generate_scenery
        result = generate_scenery(store, client, op)
    elif op['remote_job_id']:
        result = project_result(client.call('film_get_generation_job',
            dict(projectId=op['film_project_id'], jobId=op['remote_job_id'])), op['film_project_id'])
    else:
        if not op['payload']['packet'].get('filmTarget'):
            from .targets import automatic_target, persist_automatic_target
            target = automatic_target(client.call, op['film_project_id'], op['payload']['node'], op['payload']['packet'])
            persist_automatic_target(store, op, target)
        require_target(client, op)
        if route == 'film_video' and op['payload']['packet']['filmTarget']['request'].get('model') == SEEDANCE_MINI:
            result = generate_seedance_mini(store, client, op)
        else:
            result = execute_legacy_media(store, client, op, route)
    if result.get('status') in ('queued','running'):
        if not isinstance(result.get('jobId'), str) or not result['jobId']:
            raise ValueError('Tác vụ Film Studio thiếu jobId để theo dõi.')
        store.finish_film_operation(op, 'polling', result, remote_job_id=result['jobId'])
    elif result.get('status') == 'waiting_review':
        if not result.get('jobId') and not op['remote_job_id']:
            # The gateway explicitly refused before creating a job. No paid replay.
            with store.connect() as c:
                c.execute('''UPDATE studio_film_operations SET request_sent=0,reserved_usd=NULL,cost_category=''
                    WHERE id=? AND claim_token=? AND status='running' ''', (op['id'], op['claim_token']))
        reason = str(result.get('error') or 'Chờ đồng bộ quyết định duyệt kịch bản và ảnh sang Film Studio.')
        store.finish_film_operation(op, 'waiting_review', result, reason,
                                    remote_job_id=result.get('jobId', ''))
    elif result.get('status') == 'succeeded':
        manifest = media_manifest(result, op)
        # Existing handoff always creates a manual local review, even for auto plans.
        store.supply_studio_evidence(op['owner_id'], op['company_id'], op['job_id'], op['revision'], manifest,
                                     auto_verified_op=op if op['payload']['packet'].get('auto_media_review') is True else None)
        store.finish_film_operation(op, 'succeeded', result, remote_job_id=result['jobId'])
    elif result.get('status') == 'failed':
        store.finish_film_operation(op, 'error', result,
                                    'Film Studio báo thất bại: ' + str(result.get('error', 'Chưa có nguyên nhân.')))
    else:
        raise ValueError('Film Studio báo media chưa thành công: ' + str(result.get('error') or result.get('status')))


def execute_legacy_media(store, client, op, route):
    """Keep existing character, custom video model, and render handoffs."""
    tool = {'seedream': 'film_generate_character_images', 'film_video': 'film_create_video',
            'film_render': 'film_render_project'}[route]
    category = 'image' if route == 'seedream' else 'video' if route == 'film_video' else 'post'
    # The remote service must enforce this cap atomically and respect approved references.
    # Until that contract is available, do not send an uncapped generation request.
    args = dict(projectId=op['film_project_id'], sourcePlanId=op['plan_id'],
        sourceJobId=op['job_id'], inputRevision=op['revision'],
        input=op['payload']['packet'], idempotencyKey=op['id'],
        budgetUsd=None)
    if route == 'seedream':
        args['provider'] = 'seedream'
    client.require('film_get_generation_job', ('projectId', 'jobId'))
    client.require(tool, args)
    args['budgetUsd'] = store.reserve_film_media(op, category)
    with store.connect() as c:
        changed = c.execute("UPDATE studio_film_operations SET request_sent=1 WHERE id=? AND claim_token=? AND status='running'",
                            (op['id'], op['claim_token']))
        if changed.rowcount != 1:
            raise ValueError('Lượt media đã mất quyền xử lý.')
    result = project_result(client.call(tool, args, write=True), op['film_project_id'])
    return result
