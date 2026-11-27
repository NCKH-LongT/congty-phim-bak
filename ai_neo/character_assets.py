"""Company-owned, self-contained GLB avatars stored alongside the database."""

import json
import re
import struct
from uuid import uuid4

MAX_AVATAR_BYTES = 25 * 1024 * 1024
ANIMATION_STATES = ('idle', 'walk', 'talk', 'work', 'eat', 'play', 'happy', 'sad', 'ride')
ANIMATION_HINTS = {
    'idle': r'idle|stand|rest', 'walk': r'walk|run|locomotion',
    'talk': r'talk|speak|wave|greet', 'work': r'work|type|write|desk',
    'eat': r'eat|drink', 'play': r'dance|play', 'happy': r'happy|cheer',
    'sad': r'sad|cry', 'ride': r'sit|seated|driv',
}


def animation_metadata(document):
    animations = document.get('animations', [])
    if not isinstance(animations, list):
        animations = []
    names = list(dict.fromkeys(
        (item.get('name', '').strip() if isinstance(item.get('name'), str) and item.get('name', '').strip()
         else f'animation_{index}')
        for index, item in enumerate(animations) if isinstance(item, dict)))
    names = [name for name in names if len(name) <= 120]
    names = names[:100]
    mapping = {state: next((name for name in names if re.search(pattern, name, re.I)), '')
               for state, pattern in ANIMATION_HINTS.items()}
    return names, {state: name for state, name in mapping.items() if name}


def validate_glb(data):
    if not 20 <= len(data) <= MAX_AVATAR_BYTES:
        raise ValueError("File GLB phải có dung lượng tối đa 25 MB.")
    magic, version, length = struct.unpack_from('<4sII', data)
    if magic != b'glTF' or version != 2 or length != len(data):
        raise ValueError("File không phải GLB 2.0 hợp lệ.")
    offset, document, binary_size = 12, None, 0
    while offset < length:
        if offset + 8 > length:
            raise ValueError("File GLB bị thiếu dữ liệu.")
        size, kind = struct.unpack_from('<II', data, offset)
        offset += 8
        if size % 4 or offset + size > length:
            raise ValueError("Cấu trúc GLB chưa hợp lệ.")
        if document is None:
            if kind != 0x4E4F534A:
                raise ValueError("GLB thiếu thông tin mô hình.")
            try:
                document = json.loads(data[offset:offset + size])
            except (ValueError, UnicodeError):
                raise ValueError("Thông tin mô hình GLB chưa hợp lệ.") from None
        elif kind == 0x004E4942:
            binary_size += size
        offset += size
    if not isinstance(document, dict) or document.get('asset', {}).get('version') != '2.0' or not document.get('meshes'):
        raise ValueError("GLB cần chứa mô hình 3D glTF 2.0.")
    def check(value):
        if isinstance(value, dict):
            if 'uri' in value:
                raise ValueError("Hãy xuất GLB với toàn bộ texture và dữ liệu nhúng trong file, không dùng URL ngoài.")
            for key, child in value.items():
                if key in ('KHR_draco_mesh_compression', 'EXT_meshopt_compression', 'KHR_texture_basisu'):
                    raise ValueError("Hãy xuất GLB không nén Draco/Meshopt/KTX2; dùng texture PNG/JPEG nhúng.")
                check(child)
        elif isinstance(value, list):
            for child in value:
                check(child)
    check(document)
    buffers = document.get('buffers', [])
    if len(buffers) != 1 or not 0 < buffers[0].get('byteLength', 0) <= binary_size:
        raise ValueError("GLB thiếu dữ liệu hình học nhúng.")
    return document


class CharacterAssetsMixin:
    def character_assets(self, owner_id, company_id):
        with self.connect() as connection:
            self._owned(connection, owner_id, company_id)
            return [dict(row) | {'url': f'/companies/{company_id}/character-assets/{row["id"]}.glb',
                                 'animations': json.loads(row['animation_names']),
                                 'animation_map': json.loads(row['animation_map'])}
                    for row in connection.execute(
                        'SELECT id,name,size,animation_names,animation_map FROM character_assets WHERE company_id=? ORDER BY rowid DESC', (company_id,))]

    def upload_character_asset(self, owner_id, company_id, name, data):
        with self.connect() as connection:
            self._owned(connection, owner_id, company_id)
        if not name.lower().endswith('.glb'):
            raise ValueError("Chọn file nhân vật .glb.")
        try:
            document = validate_glb(data)
        except (TypeError, AttributeError, KeyError, RecursionError, struct.error):
            raise ValueError("Cấu trúc file GLB không hợp lệ.") from None
        animations, animation_map = animation_metadata(document)
        asset_id = str(uuid4())
        directory = self.path.parent / 'character-assets'
        directory.mkdir(exist_ok=True, mode=0o700)
        path = directory / f'{asset_id}.glb'
        path.write_bytes(data)
        try:
            with self.connect() as connection:
                self._owned(connection, owner_id, company_id)
                connection.execute('''INSERT INTO character_assets(id,company_id,name,size,animation_names,animation_map)
                    VALUES (?,?,?,?,?,?)''', (asset_id, company_id, name.replace('\\', '/').split('/')[-1][:120],
                                             len(data), json.dumps(animations), json.dumps(animation_map)))
        except Exception:
            path.unlink(missing_ok=True)
            raise
        return next(item for item in self.character_assets(owner_id, company_id) if item['id'] == asset_id)

    def set_character_animation_map(self, owner_id, company_id, asset_id, mapping):
        from .store import NotFound
        if not isinstance(mapping, dict) or set(mapping) != set(ANIMATION_STATES):
            raise ValueError('Cần đủ hoạt động của nhân vật.')
        with self.connect() as connection:
            connection.execute('BEGIN IMMEDIATE')
            self._owned(connection, owner_id, company_id)
            row = connection.execute('SELECT animation_names FROM character_assets WHERE id=? AND company_id=?',
                                     (asset_id, company_id)).fetchone()
            if not row:
                raise NotFound
            names = set(json.loads(row['animation_names']))
            if any(not isinstance(value, str) or value and value not in names for value in mapping.values()):
                raise ValueError('Chỉ chọn clip animation có trong GLB đã tải.')
            connection.execute('UPDATE character_assets SET animation_map=? WHERE id=? AND company_id=?',
                               (json.dumps({key: value for key, value in mapping.items() if value}), asset_id, company_id))
        return next(item for item in self.character_assets(owner_id, company_id) if item['id'] == asset_id)

    def character_asset_file(self, owner_id, company_id, asset_id):
        from .store import NotFound
        with self.connect() as connection:
            self._owned(connection, owner_id, company_id)
            if not connection.execute('SELECT 1 FROM character_assets WHERE id=? AND company_id=?',
                                      (asset_id, company_id)).fetchone():
                raise NotFound
        path = self.path.parent / 'character-assets' / f'{asset_id}.glb'
        if not path.is_file():
            raise NotFound
        return path

    def set_character_asset(self, owner_id, company_id, agent_id, asset_id, scope='agent'):
        from .store import NotFound
        if scope not in ('agent', 'department'):
            raise ValueError("Chọn phạm vi nhân viên hoặc phòng ban.")
        with self.connect() as connection:
            self._owned(connection, owner_id, company_id)
            agent = connection.execute('SELECT r.department_id FROM agents a JOIN roles r ON r.id=a.role_id '
                                       "WHERE a.id=? AND a.company_id=? AND a.status='active'",
                                       (agent_id, company_id)).fetchone()
            if not agent or asset_id and not connection.execute(
                    'SELECT 1 FROM character_assets WHERE id=? AND company_id=?', (asset_id, company_id)).fetchone():
                raise NotFound
            if scope == 'department':
                connection.execute('UPDATE agents SET character_asset_id=? WHERE company_id=? AND role_id IN '
                                   '(SELECT id FROM roles WHERE department_id=?)',
                                   (asset_id or None, company_id, agent['department_id']))
            else:
                connection.execute('UPDATE agents SET character_asset_id=? WHERE id=? AND company_id=?',
                                   (asset_id or None, agent_id, company_id))
