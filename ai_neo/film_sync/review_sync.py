"""Replicate an already recorded local approval, never make a review decision."""

import copy
import json
import re

from .png_upload import checkpoint
from .protocol import FilmWait, object_result, project_result


def require_review(client, name, fields):
    if name not in client.tools:
        raise FilmWait('Cần kết nối lại Film Studio để cấp film:review, hoặc triển khai công cụ '+name+'. Quyết định duyệt đã được lưu; không cần tạo lại nội dung.', 'waiting_capability')
    client.require(name, fields)


def approve_images(store, client, op, progress):
    require_review(client,'film_review_import_image',('itemId','action','supersedeNewer'))
    entries=op['payload']['media'].get('entries') or []
    if not entries or any(not e.get('receipt',{}).get('itemId') for e in entries):
        raise FilmWait('Chưa có biên nhận upload của đúng bộ ảnh đã duyệt; cần kiểm tra đồng bộ ảnh.', 'waiting_review')
    approved=progress.setdefault('approved_images',{})
    # Check the whole reviewed batch before the first remote approval. Film
    # Studio gives each uploaded item a MIMG_* logicalId; its B/P catalog code
    # lives in normalizedData and becomes the approved asset logicalId.
    batches=client.call('film_get_import_status',{'projectId':op['film_project_id']})
    if not isinstance(batches,list):
        raise ValueError('Film Studio chưa trả Review Inbox hợp lệ.')
    items={}
    for batch in batches:
        if not isinstance(batch,dict) or batch.get('projectId')!=op['film_project_id']:
            continue
        for item in batch.get('items',[]):
            if not isinstance(item,dict) or not item.get('id'):
                continue
            if item['id'] in items:
                raise ValueError('Film Studio trả trùng mã ảnh trong Review Inbox.')
            items[item['id']]=item
    checked={}
    for entry in entries:
        item_id=entry['receipt']['itemId']
        if item_id in approved:
            continue
        if item_id in checked:
            raise ValueError('Biên nhận bộ ảnh có mã ảnh trùng.')
        item=items.get(item_id)
        if not item:
            raise FilmWait('Không tìm thấy đúng ảnh '+entry['code']+' trong dự án đã liên kết.', 'waiting_review')
        metadata=item.get('normalizedData')
        metadata=metadata if isinstance(metadata,dict) else {}
        expected_type='LOCATION' if entry['code'].startswith('B') else 'PROP'
        code=metadata.get('catalogCode') or item.get('logicalId')
        digest=entry['receipt'].get('localSha256')
        storage=item.get('storageKey')
        file_name=metadata.get('fileName')
        if (code!=entry['code'] or metadata.get('groupLogicalId',entry['code'])!=entry['code']
                or item.get('type')!=expected_type or item.get('mediaState')!='READY'
                or metadata.get('catalogCode') and (not isinstance(file_name,str) or not file_name.lower().endswith('.png'))
                or digest and storage and (not isinstance(storage,str) or storage.rsplit('/',1)[-1]!=digest)):
            raise ValueError('Mã/loại/file của ảnh '+entry['code']+' đã thay đổi. Chưa duyệt ảnh khác.')
        if item.get('reviewStatus') not in ('PENDING','APPROVED'):
            raise FilmWait('Ảnh '+entry['code']+' đã bị từ chối trên Film Studio; cần kiểm tra quyết định.', 'waiting_review')
        checked[item_id]=(entry,item,expected_type)
    for item_id,(entry,item,expected_type) in checked.items():
        receipt=None
        if item.get('reviewStatus')=='PENDING':
            receipt=object_result(client.call('film_review_import_image',dict(itemId=item_id,action='approve',supersedeNewer=False),write=True))
        # Reconcile a lost response from the exact source item/checksum, not just
        # the newest image bearing the same character/location code.
        catalog=project_result(client.call('film_get_asset_catalog',{'projectId':op['film_project_id']}),op['film_project_id'])
        versions=[dict(assetId=asset['id'],versionId=v['versionId'],versionNo=v['versionNo'])
                  for asset in catalog.get('assets',[]) if asset.get('logicalId')==entry['code'] and asset.get('type')==expected_type
                  for v in asset.get('versions',[]) if v.get('versionId') and v.get('mediaPath') and (
                      receipt and receipt.get('assetId')==asset['id'] and receipt.get('versionNo')==v.get('versionNo')
                      or v.get('sourceItemId')==item_id or item.get('contentSha') and v.get('sha256')==item['contentSha'])]
        if len(versions)!=1:
            raise FilmWait('Chờ xác nhận đúng asset/version của '+entry['code']+'. Hệ thống chỉ đọc lại biên nhận, không tạo ảnh mới.', 'waiting_review')
        approved[item_id]=dict(versions[0],catalogCode=entry['code'])
        checkpoint(store,op,progress)
    return dict(projectId=op['film_project_id'],status='APPROVED',images=list(approved.values()))


def script_episodes(op):
    try:
        packet=json.loads(op['payload']['content'])
    except ValueError:
        packet={'output':op['payload']['content']}
    if isinstance(packet,dict) and packet.get('episodes'):
        return packet['episodes']
    if op['payload']['node']!='episode' or not isinstance(packet,dict) or not str(packet.get('output','')).strip():
        raise FilmWait('Bản thiết kế shot thiếu episodes có cấu trúc. Yêu cầu sửa ngay tại Liêm Studio rồi duyệt phiên bản mới.', 'waiting_review')
    scope=str(op['payload'].get('episode') or '1')
    if not re.fullmatch(r'[1-9]\d*',scope):
        raise FilmWait('Chốt số tập cụ thể trong kế hoạch trước khi đồng bộ kịch bản cũ.', 'waiting_review')
    # Preserve an old prose-only screenplay verbatim, without asking a model to
    # reinterpret a document the user has already approved.
    return [dict(number=int(scope),title=op['title'],scenes=[dict(stableId='scene_01',order=0,
        title='Kịch bản đã duyệt',content={'action':packet['output']},shots=[])])]


def merge_episodes(before, incoming):
    """Overlay a reviewed revision, preserving omitted scenes/shot references."""
    result=copy.deepcopy(before)
    for episode in incoming:
        old=next((e for e in result if e['number']==episode['number']),None)
        if old is None:
            result.append(copy.deepcopy(episode));continue
        old['title']=episode['title']
        for scene in episode['scenes']:
            target=next((s for s in old['scenes'] if s['stableId']==scene['stableId']),None)
            if target is None:
                old['scenes'].append(copy.deepcopy(scene));continue
            for key in ('title','order','content','assets'):
                if key in scene:
                    target[key]=copy.deepcopy(scene[key])
            for shot in scene['shots']:
                old_shot=next((s for s in target['shots'] if s['stableId']==shot['stableId']),None)
                if old_shot is None:
                    target['shots'].append(copy.deepcopy(shot))
                else:
                    for key in ('order','content','assets'):
                        if key in shot:
                            old_shot[key]=copy.deepcopy(shot[key])
    return result


def canonical(episodes):
    result=copy.deepcopy(episodes)
    for ep in result:
        for scene in ep['scenes']:
            scene.setdefault('assets',[])
            for shot in scene['shots']:
                shot.setdefault('assets',[])
            scene['shots'].sort(key=lambda s:(s['order'],s['stableId']))
        ep['scenes'].sort(key=lambda s:(s['order'],s['stableId']))
    return sorted(result,key=lambda e:e['number'])


def approve_script(store, client, op, progress):
    require_review(client,'film_import_approved_episodes',('projectId','document','mode','autoMapAssets'))
    current=project_result(client.call('film_get_script_transfer',{'projectId':op['film_project_id']}),op['film_project_id'])
    if not current.get('baseRevision') or not isinstance(current.get('episodes'),list):
        raise ValueError('Film Studio chưa trả revision kịch bản hợp lệ.')
    if not progress:
        if op['payload']['node']=='package':
            saved=op['payload']['media'].get('review_document')
            if not saved or saved.get('projectId')!=op['film_project_id']:
                raise FilmWait('Bản ghép cũ thiếu ảnh chụp phiên bản kịch bản. Chạy lại bước ghép rồi duyệt tại Liêm Studio.', 'waiting_review')
            if saved.get('baseRevision')!=current['baseRevision']:
                raise FilmWait('Kịch bản đã đổi sau khi ghép ảnh. Cần xem và duyệt lại bản ghép tại Liêm Studio.', 'waiting_review')
            incoming=saved['episodes']
        else:
            incoming=script_episodes(op)
        numbers={e['number'] for e in incoming}
        before=[e for e in current['episodes'] if e['number'] in numbers]
        # A current scene not present in the reviewed handoff must have come from
        # an earlier approved snapshot of this same plan.
        with store.connect() as db:
            previous=db.execute("""SELECT progress_json FROM studio_film_operations WHERE plan_id=? AND kind='sync_review'
                AND status='succeeded' AND id<>? ORDER BY rowid DESC""",(op['plan_id'],op['id'])).fetchall()
        known=[json.loads(row[0]).get('expected_episodes') for row in previous]
        if before and op['payload']['node']!='package' and canonical(before)!=canonical(incoming) and not any(
                data and canonical([e for e in data if e['number'] in numbers])==canonical(before) for data in known):
            raise FilmWait('Kịch bản Film Studio có nội dung khác bản Liêm Studio đã duyệt; cần kiểm tra xung đột.', 'waiting_review')
        expected=merge_episodes(before,incoming)
        progress.update(document=dict(current,episodes=canonical(expected)),expected_episodes=expected,
                        before_episodes=before,mode='override')
        checkpoint(store,op,progress)
    numbers={e['number'] for e in progress['expected_episodes']}
    actual=canonical([e for e in current['episodes'] if e['number'] in numbers])
    if actual not in (canonical(progress['before_episodes']),canonical(progress['expected_episodes'])):
        raise FilmWait('Kịch bản đã đổi trong lúc đồng bộ duyệt; không duyệt phiên bản khác.', 'waiting_review')
    # After an ambiguous timeout, matching expected contents allows an atomic
    # no-op import to recover the same script version (no duplicate approval).
    document=dict(progress['document'],baseRevision=current['baseRevision'])
    result=project_result(client.call('film_import_approved_episodes',dict(projectId=op['film_project_id'],document=document,
        mode=progress['mode'],autoMapAssets=False),write=True),op['film_project_id'])
    versions=result.get('approvedVersions') or []
    if result.get('status')!='APPROVED' or {v.get('number') for v in versions}!=numbers or any(not v.get('versionId') for v in versions):
        raise ValueError('Film Studio chưa xác nhận đủ phiên bản kịch bản đã duyệt.')
    return result


def sync_review(store, client, op):
    with store.connect() as db:
        run=db.execute('SELECT * FROM workflow_runs WHERE id=? AND job_id=? AND input_revision=?',
                       (op['run_id'],op['job_id'],op['revision'])).fetchone()
        if not run or run['review_decision'] not in ('approved','auto_passed') or run['result_text']!=op['payload']['content']:
            raise ValueError('Quyết định duyệt không còn khớp phiên bản công việc.')
        pending=db.execute("""SELECT 1 FROM studio_dependencies d JOIN studio_film_operations parent ON parent.job_id=d.requires_id
            JOIN workflow_jobs job ON job.id=d.requires_id WHERE d.job_id=? AND parent.kind='sync_review'
            AND parent.revision=job.input_revision AND parent.status<>'succeeded' LIMIT 1""",(op['job_id'],)).fetchone()
        if pending:
            raise FilmWait('Chờ Film Studio xác nhận duyệt đầu vào trước khi đồng bộ bước này.', 'waiting_project')
    progress=json.loads(op['progress_json'])
    return (approve_images(store,client,op,progress) if op['payload']['node']=='environment'
            else approve_script(store,client,op,progress))
