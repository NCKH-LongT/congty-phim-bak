import json
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from urllib.error import HTTPError
from urllib.request import Request

from ai_neo.server import create_server
from ai_neo.store import NotFound
from support.http import Browser


def triangle_glb(extra=None):
    document = {'asset': {'version': '2.0'}, 'scene': 0, 'scenes': [{'nodes': [0]}],
                'nodes': [{'mesh': 0}], 'meshes': [{'primitives': [{'attributes': {'POSITION': 0}}]}],
                'buffers': [{'byteLength': 36}], 'bufferViews': [{'buffer': 0, 'byteOffset': 0, 'byteLength': 36}],
                'accessors': [{'bufferView': 0, 'componentType': 5126, 'count': 3, 'type': 'VEC3',
                               'min': [-1, 0, 0], 'max': [1, 2, 0]}]}
    document.update(extra or {})
    data = json.dumps(document).encode()
    data += b' ' * (-len(data) % 4)
    binary = struct.pack('<9f', -1, 0, 0, 1, 0, 0, 0, 2, 0)
    return struct.pack('<4sII', b'glTF', 2, 28 + len(data) + len(binary)) + struct.pack('<II', len(data), 0x4e4f534a) + data + struct.pack('<II', len(binary), 0x004e4942) + binary


class CharacterAssetTests(unittest.TestCase):
    def setUp(self):
        self.folder = TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.server = create_server('127.0.0.1', 0, Path(self.folder.name) / 'test.db')
        self.addCleanup(self.server.server_close)
        thread = Thread(target=self.server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 5)
        self.addCleanup(self.server.shutdown)
        self.store = self.server.store
        self.owner_id = self.store.register('avatar@example.test', 'a long test password')
        self.browser = Browser(f'http://127.0.0.1:{self.server.server_port}')
        self.browser.login('avatar@example.test')
        _, _, self.company_path = self.browser.create_company('Avatar studio', 'film_studio_v2')
        self.company = self.company_path.split('/')[-1]
        self.agent = self.store.company_team(self.owner_id, self.company)[0][0]

    def upload(self, data, csrf=None):
        request = Request(self.browser.base + self.company_path + '/character-assets', data=data,
                          headers={'Content-Type': 'model/gltf-binary', 'X-Asset-Name': 'actor.glb',
                                   'X-CSRF-Token': csrf if csrf is not None else self.browser.csrf})
        try:
            return self.browser.opener.open(request)
        except HTTPError as error:
            return error

    def test_upload_assign_download_reset_and_ownership(self):
        data = triangle_glb()
        with self.upload(data) as response:
            self.assertEqual(response.status, 201)
            asset = json.load(response)
        status, _, _ = self.browser.post(self.company_path + f'/agents/{self.agent["id"]}/character-asset',
                                         asset_id=asset['id'], scope='department')
        self.assertEqual(status, 200)
        status, body, _ = self.browser.request(self.company_path + '/scene.json')
        scene = json.loads(body)
        self.assertEqual(scene['character_assets'][0]['id'], asset['id'])
        self.assertTrue(all(a['character_asset_id'] == asset['id'] for a in scene['agents'] if a['department_id'] == self.agent['department_id']))
        with self.browser.opener.open(self.browser.base + asset['url']) as response:
            self.assertEqual(response.read(), data)
            self.assertEqual(response.headers['Content-Type'], 'model/gltf-binary')
        stranger = self.store.register('avatar-stranger@example.test', 'a long test password')
        with self.assertRaises(NotFound):
            self.store.character_asset_file(stranger, self.company, asset['id'])
        other = self.store.create_company(self.owner_id, 'Other company', 'empty')
        with self.assertRaises(NotFound):
            self.store.character_asset_file(self.owner_id, other, asset['id'])
        self.store.set_character_asset(self.owner_id, self.company, self.agent['id'], '', 'department')
        self.assertTrue(all(not a['character_asset_id'] for a in self.store.company_team(self.owner_id, self.company)[0]))

    def test_reject_bad_glb_external_resources_and_missing_csrf(self):
        for data in (b'not a glb', triangle_glb({'images': [{'uri': 'https://example.com/texture.png'}]}),
                     triangle_glb({'extensions': {'KHR_draco_mesh_compression': {}}}), triangle_glb()[:-4]):
            with self.upload(data) as response:
                self.assertEqual(response.status, 400)
                self.assertIn('error', json.load(response))
        with self.upload(triangle_glb(), csrf='') as response:
            self.assertEqual(response.status, 403)
        self.assertEqual(self.store.character_assets(self.owner_id, self.company), [])

    def test_animation_clips_can_be_read_and_mapped_to_work(self):
        data = triangle_glb({'animations': [{'name': 'Idle'}, {'name': 'TypingAtDesk'}, {'name': 'Walk'}]})
        with self.upload(data) as response:
            asset = json.load(response)
        self.assertEqual(asset['animations'], ['Idle', 'TypingAtDesk', 'Walk'])
        self.assertEqual(asset['animation_map']['work'], 'TypingAtDesk')
        mapping = {state: '' for state in ('idle', 'walk', 'talk', 'work', 'eat', 'play', 'happy', 'sad', 'ride')}
        mapping['work'] = 'Walk'
        status, body, _ = self.browser.post(self.company_path + f'/character-assets/{asset["id"]}/animations', **mapping)
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)['animation_map'], {'work': 'Walk'})
        self.assertEqual(self.store.character_assets(self.owner_id, self.company)[0]['animation_map'], {'work': 'Walk'})
        mapping['work'] = 'MissingClip'
        self.assertEqual(self.browser.post(self.company_path + f'/character-assets/{asset["id"]}/animations', **mapping)[0], 400)
        stranger = self.store.register('avatar-other@example.test', 'a long test password')
        with self.assertRaises(NotFound):
            self.store.set_character_animation_map(stranger, self.company, asset['id'], mapping)
