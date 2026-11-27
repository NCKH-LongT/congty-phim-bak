"""Scoped PNG transfer: durable local bytes, bounded MCP chunks, draft receipts."""

import base64
import hashlib
import json
from ai_neo import film_mcp
from .protocol import FilmWait, object_result, project_result


UPLOAD_CONTRACTS = {
    'film_begin_png_upload': 'projectId catalogCode variant prompt description size sha256 idempotencyKey',
    'film_append_png_chunk': 'uploadId index base64',
    'film_finish_png_upload': 'uploadId',
    'film_get_import_item_media': 'projectId itemId',
}


def checkpoint(store, op, progress):
    with store.connect() as c:
        changed = c.execute('''UPDATE studio_film_operations SET progress_json=?
            WHERE id=? AND claim_token=? AND status='running' ''',
            (json.dumps(progress, ensure_ascii=False), op['id'], op['claim_token']))
        if changed.rowcount != 1:
            raise ValueError('Đã mất quyền xử lý lượt tạo ảnh; không tiếp tục gọi provider.')


def upload_png(store, client, op, entry, progress):
    asset = next((dict(a) for a in store.asset_versions(op['owner_id'], op['company_id'], op['job_id'])
                  if a['id'] == entry['asset_id']), None)
    if not asset or not asset['file_name'] or not asset['sha256']:
        raise ValueError('Không tìm thấy phiên bản PNG đã lưu; cần quản lý kiểm tra, không tự tạo lại.')
    path = store.artifact(op['owner_id'], op['company_id'], asset['file_name'])
    if not 8 <= path.stat().st_size <= 50 * 1048576:
        raise ValueError('PNG phải có kích thước từ 8 byte đến 50 MiB.')
    content = path.read_bytes()
    digest = hashlib.sha256(content).hexdigest()
    if digest != asset['sha256'] or not content.startswith(b'\x89PNG\r\n\x1a\n'):
        raise ValueError('PNG đã thay đổi hoặc sai định dạng; không gửi phiên bản khác.')
    try:
        # A fresh upload session may safely reuse the same bytes and idempotency key.
        # If finish timed out, the API returns the original draft, never a new image.
        if not entry.get('receipt'):
            session = object_result(client.call('film_begin_png_upload', dict(
                projectId=op['film_project_id'], catalogCode=entry['code'], variant='default',
                prompt=entry['prompt'][:10000], description='Liêm Studio asset ' + asset['id'],
                size=len(content), sha256=digest, idempotencyKey=op['id'] + ':' + entry['code']), write=True))
            size, upload_id = session.get('chunkBytes'), session.get('uploadId')
            if type(size) is not int or not 1 <= size <= 192 * 1024 or not isinstance(upload_id, str) or not upload_id:
                raise ValueError('Film Studio trả phiên/kích thước chunk PNG không hợp lệ.')
            for index, offset in enumerate(range(0, len(content), size)):
                ack = object_result(client.call('film_append_png_chunk', dict(uploadId=upload_id, index=index,
                    base64=base64.b64encode(content[offset:offset + size]).decode()), write=True))
                if ack.get('uploadId') != upload_id or ack.get('nextIndex') != index + 1:
                    raise ValueError('Film Studio chưa xác nhận đúng thứ tự chunk PNG.')
            receipt = object_result(client.call('film_finish_png_upload', {'uploadId': upload_id}, write=True))
            if not isinstance(receipt.get('itemId'), str) or not receipt['itemId'] or receipt.get('mediaState') != 'READY':
                raise ValueError('Film Studio chưa xác nhận đã lưu PNG nháp.')
            # Keep the local PNG digest for the later approval preflight. The
            # Inbox item ID alone does not describe its catalog code or bytes.
            entry['receipt'] = dict(receipt, localSha256=digest)
            checkpoint(store, op, progress)
        media = project_result(client.call('film_get_import_item_media',
            dict(projectId=op['film_project_id'], itemId=entry['receipt']['itemId'])), op['film_project_id'])
        if media.get('itemId') != entry['receipt']['itemId']:
            raise ValueError('Biên nhận PNG không khớp ảnh đã tải lên.')
    except (film_mcp.FilmMCPError, TimeoutError, ConnectionError, OSError) as error:
        raise FilmWait('Đã giữ PNG cục bộ. Sẽ thử tiếp upload/đọc biên nhận, không gọi model lại: ' + str(error),
                       'waiting_connection') from error
    return dict(url=media.get('url'), kind='png', asset_id=media['itemId'], version='draft', catalogCode=entry['code'])
