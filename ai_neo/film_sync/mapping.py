"""Prepare a reviewable shot-to-approved-image draft for Mai."""

import copy
import hashlib
import json

from .character_prompts import model_json, invalid_response
from .protocol import FilmWait


ROLE = {'CHARACTER': 'character', 'PROP': 'prop', 'LOCATION': 'background'}


def approved_assets(catalog):
    assets = {}
    for asset in catalog.get('assets', []):
        code = asset.get('logicalId')
        versions = [v for v in asset.get('versions', []) if v.get('versionId') and v.get('mediaPath')]
        if not code or asset.get('type') not in ROLE or not versions:
            continue
        if code in assets:
            raise ValueError('Catalog Film Studio có mã ảnh trùng: ' + code)
        version = next((v for v in versions if v['versionId'] == asset.get('masterVersionId')), None)
        if version is None:
            defaults = [v for v in versions if isinstance(v.get('metadata'), dict)
                        and v['metadata'].get('variant') == 'default']
            version = max(defaults or versions, key=lambda v: v.get('versionNo') or 0)
        metadata = version.get('metadata') or {}
        if not isinstance(metadata, dict):
            metadata = {}
        assets[code] = dict(logicalId=code, name=asset.get('name') or code,
                            type=asset['type'], versionId=version['versionId'],
                            description=(asset.get('description') or metadata.get('prompt') or '')[:1200])
    return assets


def prepare_mapping(store, op, document, catalog):
    """Fill only empty shot links; leave every existing link and script field intact."""
    assets = approved_assets(catalog)
    if not assets:
        raise FilmWait('Film Studio chưa có ảnh đã duyệt và có file để gắn vào shot.', 'waiting_review')
    draft = copy.deepcopy(document)
    missing = []
    for episode in draft.get('episodes', []):
        for scene in episode.get('scenes', []):
            shots = [shot for shot in scene.get('shots', []) if not shot.get('assets')]
            if not shots:
                continue
            payload = dict(episode=episode['number'], sceneId=scene['stableId'],
                           sceneTitle=scene.get('title'), sceneContent=scene.get('content'),
                           shots=[dict(shotId=shot['stableId'], content=shot.get('content')) for shot in shots],
                           approvedAssets=list(assets.values()))
            fingerprint = hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]
            purpose = f"mapping:{document['baseRevision']}:{scene['stableId']}:{fingerprint}"
            answer = model_json(store, op, purpose,
                'Bạn là Mai, ghép ảnh tham chiếu đã duyệt vào từng shot để quản lý duyệt bản nháp. '
                'Trả JSON {"shots":[{"shotId":"mã shot","assetCodes":["C01","B01"]}]}: đúng một mục cho mỗi shot đầu vào. '
                'Chọn chỉ mã có trong approvedAssets và thực sự phù hợp với nội dung shot/cảnh. '
                'Nên gồm nhân vật thấy trong khung hình, bối cảnh và đạo cụ xuất hiện. '
                'Không suy diễn nhân vật hay đạo cụ không được mô tả. Nếu chưa xác định chắc ảnh phù hợp, trả mảng rỗng; '
                'không tự nhận đã duyệt hoặc tạo ảnh. Giữ nguyên mã và phiên bản ảnh.', payload,
                model_agent='Mai')
            rows = answer.get('shots')
            expected = {shot['stableId'] for shot in shots}
            if (not isinstance(rows, list) or len(rows) != len(shots)
                    or any(not isinstance(row, dict) or row.get('shotId') not in expected
                           or not isinstance(row.get('assetCodes'), list) for row in rows)
                    or len({row['shotId'] for row in rows}) != len(shots)):
                invalid_response(store, op, purpose, 'Mai trả danh sách shot không khớp bản Film Studio hiện tại.')
            by_id = {row['shotId']: row['assetCodes'] for row in rows}
            for shot in shots:
                codes = by_id[shot['stableId']]
                if (len(codes) > 100 or any(not isinstance(code, str) or code not in assets for code in codes)
                        or len(set(codes)) != len(codes)):
                    invalid_response(store, op, purpose, 'Mai trả mã ảnh trùng hoặc không có trong catalog đã duyệt.')
                if not codes:
                    missing.append(scene['stableId'] + '/' + shot['stableId'])
                    continue
                shot['assets'] = [dict(logicalId=code, versionId=assets[code]['versionId'],
                                       role=ROLE[assets[code]['type']]) for code in codes]
    if missing:
        raise FilmWait('Mai chưa xác định được ảnh phù hợp cho: ' + ', '.join(missing[:20]), 'waiting_review')
    return draft
