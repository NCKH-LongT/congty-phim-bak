"""Transfer local PNG assets to the selected Film Studio project."""

import base64
import hashlib
from .config import FilmMCPError
from .client import tool_data
from .projects import selected_project


def upload_local_png(store, owner_id, company_id, asset_id, catalog_code, variant='default'):
    """Transfer a locally generated asset over MCP without a public file URL."""
    import re
    project_id = selected_project(store, owner_id, company_id)
    if not re.fullmatch(r'[CPBF]\d{2}', catalog_code.upper()) or not 1 <= len(variant) <= 110:
        raise FilmMCPError('Mã catalog hoặc biến thể không hợp lệ.')
    asset = next((row for row in store.asset_versions(owner_id, company_id) if row['id'] == asset_id), None)
    if not asset or not asset['file_name'] or not re.fullmatch(r'[a-f0-9-]{36}_[a-f0-9-]{36}\.png', asset['file_name']):
        raise FilmMCPError('Ảnh PNG cục bộ không tồn tại trong thư viện Liêm Studio.')
    directory = (store.path.parent / 'artifacts' / company_id).resolve()
    path = (directory / asset['file_name']).resolve()
    if path.parent != directory or not path.is_file():
        raise FilmMCPError('Không tìm thấy file PNG cục bộ.')
    size = path.stat().st_size
    if not 8 <= size <= 50 * 1048576:
        raise FilmMCPError('PNG phải nhỏ hơn 50 MB.')
    content = path.read_bytes()
    if not content.startswith(b'\x89PNG\r\n\x1a\n'):
        raise FilmMCPError('Tệp không có định dạng PNG hợp lệ; không gửi ảnh chỉ đổi đuôi .png.')
    digest = hashlib.sha256(content).hexdigest()
    if asset['sha256'] and asset['sha256'] != digest:
        raise FilmMCPError('Ảnh cục bộ đã thay đổi; không gửi phiên bản khác.')
    upload = tool_data(store, owner_id, company_id, 'film_begin_png_upload', {
        'projectId': project_id, 'catalogCode': catalog_code.upper(), 'variant': variant,
        'prompt': (asset['prompt'] or '')[:10000], 'description': f'Liêm Studio asset {asset_id}',
        'size': size, 'sha256': digest,
        'idempotencyKey': hashlib.sha256(f'{project_id}:{asset_id}:{catalog_code.upper()}:{variant}:{digest}'.encode()).hexdigest(),
    })
    chunk_bytes = upload['chunkBytes']
    if type(chunk_bytes) is not int or not 1 <= chunk_bytes <= 192 * 1024:
        raise FilmMCPError('Film Studio trả kích thước chunk PNG không hợp lệ.')
    for index, offset in enumerate(range(0, len(content), chunk_bytes)):
        tool_data(store, owner_id, company_id, 'film_append_png_chunk', {
            'uploadId': upload['uploadId'], 'index': index, 'base64': base64.b64encode(content[offset:offset + chunk_bytes]).decode(),
        })
    return tool_data(store, owner_id, company_id, 'film_finish_png_upload', {'uploadId': upload['uploadId']})
