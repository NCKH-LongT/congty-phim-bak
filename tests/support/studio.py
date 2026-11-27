import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from legacy_fixture import legacy_film_fixture
from ai_neo.store import Store
from ai_neo.workers.jobs import workflow_once


class StudioPipelineCase(unittest.TestCase):
    def setUp(self):
        legacy_film_fixture(self)
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.store = Store(Path(self.directory.name) / 'test.sqlite3')
        self.owner = self.store.register('owner@movie.test', 'a long test password')
        self.company = self.store.create_company(self.owner, 'Liêm Movie', 'liem_movie_v1')
        self.model = self.store.add_model(self.owner, self.company, 'Local', 'http://ollama:11434/v1', 'tiny', 'text', '')
        for dept, _ in self.store.company(self.owner, self.company)[1]:
            self.store.set_department_model(self.owner, self.company, dept['id'], self.model)
        # These tests exercise the existing internal pipeline without an external service.
        self.plan = self.store.create_studio_plan(self.owner, self.company, 'Samurai', 'Phim một phút', 'project-A', '1', 'A', 'S1', film_sync=False)

    def jobs(self):
        return {row['node_key']: row for row in self.store.studio_dashboard(self.owner, self.company)['jobs'] if row['plan_id'] == self.plan}

    @staticmethod
    def fake_api(url, payload, token='', timeout=120):
        prompt = payload['messages'][-1]['content']
        data = json.loads(prompt.split('Phiếu bàn giao đúng phiên bản: ')[1].split('\nTrả JSON')[0])
        output = {key: data[key] for key in ('task_id', 'project_id', 'input_revision')}
        output.update(status='draft', output='Kết quả đầy đủ, đúng phạm vi.', missing=[], next_recipient='Phòng tiếp theo', estimated_cost=0)
        return {'id': 'provider-test', 'choices': [{'message': {'content': json.dumps(output)}, 'finish_reason': 'stop'}],
                'usage': {'prompt_tokens': 10, 'completion_tokens': 30, 'total_tokens': 40}}

    def run_step(self):
        with patch('ai_neo.workers.transport.request_json', side_effect=self.fake_api):
            return workflow_once(self.store)

    def assign_brief_model(self, model_id):
        with self.store.connect() as db:
            department = db.execute('''SELECT r.department_id FROM agents a JOIN roles r ON r.id=a.role_id
                WHERE a.id=?''', (self.jobs()['brief']['agent_id'],)).fetchone()[0]
        self.store.set_department_model(self.owner, self.company, department, model_id)
