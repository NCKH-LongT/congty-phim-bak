"""Promote the exact reviewed candidate and reconcile acknowledged approvals."""

from .protocol import FilmWait, object_result, project_result
from .png_upload import checkpoint


def asset_catalog(client, project_id):
    data = project_result(client.call('film_get_asset_catalog', {'projectId': project_id}), project_id)
    if not isinstance(data.get('assets'), list):
        raise ValueError('Film Studio chưa trả catalog asset hợp lệ.')
    return data


def approved_version(catalog, entry, *, candidate=False):
    if any(a.get('logicalId') == entry['code'] and (a.get('type') != 'CHARACTER' or
           a.get('name','').strip().casefold() != entry['name'].strip().casefold()) for a in catalog['assets']):
        raise FilmWait('Mã nhân vật đã được dùng cho một hồ sơ khác trên Film Studio; cần kiểm tra tên/mã trước khi tiếp tục.', 'waiting_review')
    assets = [a for a in catalog['assets'] if a.get('type') == 'CHARACTER' and a.get('logicalId') == entry['code']
              and a.get('name','').strip().casefold() == entry['name'].strip().casefold()]
    if len(assets) > 1:
        raise ValueError('Mã nhân vật bị trùng trên Film Studio.')
    for asset in assets:
        for version in sorted(asset.get('versions', []), key=lambda v: v.get('versionNo', 0), reverse=True):
            metadata = version.get('metadata') or {}
            receipt = entry.get('approval_receipt') or {}
            matches_receipt = receipt.get('assetId') == asset['id'] and receipt.get('versionNo') == version.get('versionNo')
            if version.get('versionId') and version.get('mediaPath') and (not candidate or matches_receipt or
                    isinstance(metadata, dict) and metadata.get('generationJobId') == entry['remote_job_id']):
                return asset, version
    return None


def matching_import(client, op, entry):
    batches = client.call('film_get_import_status', {'projectId': op['film_project_id']})
    if not isinstance(batches, list):
        raise ValueError('Danh sách Review Inbox chưa hợp lệ.')
    matches = []
    for batch in batches:
        if batch.get('projectId') != op['film_project_id']:
            continue
        for item in batch.get('items', []):
            metadata = item.get('normalizedData') or {}
            if (isinstance(metadata, dict) and metadata.get('generationJobId') == entry['remote_job_id']
                    and item.get('logicalId') == entry['code'] and item.get('type') == 'CHARACTER'):
                matches.append(item)
    if len(matches) > 1:
        raise FilmWait('Có nhiều ảnh Inbox cho cùng lượt tạo; cần kiểm tra trước khi duyệt.', 'waiting_review')
    return matches[0] if matches else None


def approve_candidate(client, op, entry, progress):
    """Read before every write, so a lost response never approves a different image."""
    if any(name not in client.tools for name in ('film_get_review_context','film_review_generated_content','film_review_import_image')):
        raise FilmWait('Kết nối lại Film Studio trong Model & nhân sự để cấp quyền duyệt ảnh, rồi bấm tiếp tục.', 'waiting_connection')
    existing = approved_version(asset_catalog(client, op['film_project_id']), entry, candidate=True)
    if existing:
        return existing
    item = matching_import(client, op, entry)
    if not item:
        context = object_result(client.call('film_get_review_context', {'jobId': entry['remote_job_id']}))
        if context.get('projectId') != op['film_project_id'] or context.get('workflow') != 'asset_image':
            raise ValueError('Ảnh cần duyệt không thuộc đúng dự án hoặc không phải ảnh nhân vật.')
        if context.get('status') != 'READY':
            raise FilmWait('Ảnh đã đổi trạng thái trên Film Studio; kiểm tra Review Inbox trước khi tiếp tục.', 'waiting_review')
        client.call('film_review_generated_content', {'jobId':entry['remote_job_id'], 'action':'approve'}, write=True)
        item = matching_import(client, op, entry)
    if not item:
        raise FilmWait('Film Studio chưa trả đúng ảnh trong Review Inbox. Tiếp tục kiểm tra biên nhận cũ.', 'waiting_review')
    if item.get('reviewStatus') == 'PENDING' and item.get('mediaState') == 'READY':
        receipt = object_result(client.call('film_review_import_image', {'itemId': item['id'], 'action':'approve', 'supersedeNewer':False}, write=True))
        if not isinstance(receipt.get('assetId'), str) or type(receipt.get('versionNo')) is not int:
            raise ValueError('Film Studio chưa trả biên nhận phiên bản ảnh đã duyệt.')
        entry['approval_receipt'] = receipt
        checkpoint(client.store, op, progress)
    elif item.get('reviewStatus') != 'APPROVED':
        raise FilmWait('Ảnh trong Review Inbox bị từ chối hoặc chưa có file; cần xử lý trên Film Studio.', 'waiting_review')
    approved = approved_version(asset_catalog(client, op['film_project_id']), entry, candidate=True)
    if not approved:
        raise FilmWait('Chờ Film Studio xác nhận asset/version của đúng ảnh vừa duyệt.', 'waiting_review')
    return approved
