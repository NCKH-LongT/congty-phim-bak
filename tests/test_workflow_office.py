import json

from support.studio import StudioPipelineCase
from support.http import CompanyCase
from ai_neo.store import NotFound, Store


class WorkflowOfficeTests(StudioPipelineCase):
    def events(self):
        return self.store.office_workflow_handoffs(self.owner, self.company)

    def test_an_handoff_minhs_review_mail_and_work_state(self):
        self.run_step()
        an = self.jobs()['brief']
        self.assertEqual(self.events(), [])  # Approval is the handoff boundary.
        self.store.review_workflow_job(self.owner, self.company, an['id'], True)
        minh = self.jobs()['story']
        events = self.events()
        self.assertEqual([(e['source_name'], e['target_name']) for e in events], [('An', 'Minh')])
        self.assertEqual(events[0]['target_job_id'], minh['id'])
        self.run_step()
        agents, _ = self.store.company_team(self.owner, self.company)
        person = next(a for a in agents if a['id'] == minh['agent_id'])
        self.assertEqual(person['work']['status'], 'review')
        self.assertIn('chờ bạn duyệt', person['npc_activity'])
        self.assertIsNone(person['npc_place'])
        with self.store.connect() as db:
            self.assertTrue(self.store._busy(db, minh['agent_id']))
        mails = self.store.office_mailbox(self.owner, self.company)
        draft = next(m for m in mails if m['job_id'] == minh['id'] and m['kind'] == 'draft')
        self.assertEqual(draft['sender'], 'Minh')
        self.assertEqual(draft['workflow_status'], 'review')
        self.assertIn('Kết quả đầy đủ', draft['body'])
        self.assertEqual(draft['is_read'], 0)
        self.assertTrue(draft['run_id'])
        # Retried completion cannot create duplicate mail or move on without review.
        self.assertFalse(self.store.finish_workflow_job(minh['id'], 'Duplicate'))
        self.store.repair_workflow_office()
        self.assertEqual(len(self.events()), 1)
        self.assertEqual(sum(m['run_id'] == draft['run_id'] for m in self.store.office_mailbox(self.owner, self.company)), 1)
        self.assertEqual(self.jobs()['episode']['status'], 'blocked')

    def test_repair_existing_results_without_model_calls_cost_or_new_runs(self):
        self.run_step()
        self.store.review_workflow_job(self.owner, self.company, self.jobs()['brief']['id'], True)
        self.run_step()
        with self.store.connect() as db:
            db.execute("DELETE FROM office_mail WHERE kind='draft'")
            db.execute('DELETE FROM office_workflow_handoffs')
            before = tuple(db.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0]
                           for table in ('workflow_runs', 'studio_requests', 'model_usage', 'coin_ledger'))
        Store(self.store.path)
        self.store.repair_workflow_office()
        with self.store.connect() as db:
            after = tuple(db.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0]
                          for table in ('workflow_runs', 'studio_requests', 'model_usage', 'coin_ledger'))
        self.assertEqual(before, after)
        self.assertEqual(len(self.events()), 1)
        drafts = [m for m in self.store.office_mailbox(self.owner, self.company) if m['kind'] == 'draft']
        self.assertEqual(len(drafts), 1)
        self.assertEqual(drafts[0]['sender'], 'Minh')

    def test_revision_invalidates_old_handoffs_and_drafts(self):
        self.run_step()
        self.store.review_workflow_job(self.owner, self.company, self.jobs()['brief']['id'], True)
        self.run_step()
        self.store.revise_studio_job(self.owner, self.company, self.jobs()['brief']['id'], 'Đổi bối cảnh')
        self.assertEqual(self.events(), [])
        mail = next(m for m in self.store.office_mailbox(self.owner, self.company) if m['kind'] == 'draft' and m['sender'] == 'Minh')
        self.assertEqual(mail['workflow_decision'], 'superseded')
        self.assertEqual(mail['workflow_status'], 'blocked')
        minh = next(a for a in self.store.company_team(self.owner, self.company)[0] if a['name'] == 'Minh')
        self.assertIsNone(minh['work'])
        self.assertNotIn('chờ bạn duyệt', minh['npc_activity'])
        self.run_step()
        self.store.review_workflow_job(self.owner, self.company, self.jobs()['brief']['id'], True)
        self.assertEqual(len(self.events()), 1)
        self.assertEqual(self.events()[0]['target_revision'], 2)

    def test_parallel_handoffs_only_for_ready_dependents_and_owner(self):
        for node in ('brief', 'story'):
            self.run_step()
            self.store.review_workflow_job(self.owner, self.company, self.jobs()[node]['id'], True)
        from_minh = {e['target_name'] for e in self.events() if e['source_name'] == 'Minh'}
        self.assertEqual(from_minh, {'Linh', 'Vy', 'Sơn'})
        self.assertNotIn('Mai', {e['target_name'] for e in self.events()})
        stranger = self.store.register('other@sync.test', 'a long test password')
        with self.assertRaises(NotFound):
            self.store.office_workflow_handoffs(stranger, self.company)

    def test_auto_review_generates_handoff_without_pending_review_mail(self):
        self.store.set_workflow_review_mode(self.owner, self.company, self.jobs()['brief']['id'], 'auto')
        self.run_step()
        self.assertEqual(self.jobs()['brief']['status'], 'done')
        self.assertEqual(len(self.events()), 1)
        self.assertFalse(any(m['kind'] == 'draft' for m in self.store.office_mailbox(self.owner, self.company)))


class WorkflowOfficeHttpTests(CompanyCase):
    def test_scene_mail_and_character_tasks_share_workflow_state(self):
        self.assertEqual(self.owner.request('/static/office/handoffs.js')[0], 200)
        _, _, path = self.owner.create_company('Office sync', 'liem_movie_v1')
        cid = path.rsplit('/', 1)[-1]
        store = self.server.store
        with store.connect() as db:
            owner = db.execute('SELECT owner_id FROM companies WHERE id=?', (cid,)).fetchone()[0]
        model = store.add_model(owner, cid, 'Local', 'http://ollama:11434/v1', 'tiny', 'text', '')
        for dept, _ in store.company(owner, cid)[1]:
            store.set_department_model(owner, cid, dept['id'], model)
        store.create_studio_plan(owner, cid, 'Samurai', 'Phim thử')
        an = store.claim_workflow_job()
        store.finish_workflow_job(an['id'], 'Brief đã hoàn thành.')
        self.assertEqual(self.owner.post(f"{path}/workflow/jobs/{an['id']}/approve", rating='4')[0], 200)
        minh = store.claim_workflow_job()
        store.finish_workflow_job(minh['id'], 'Cốt truyện chờ bạn duyệt.')
        scene = json.loads(self.owner.request(path + '/scene.json')[1])
        person = next(a for a in scene['agents'] if a['id'] == minh['agent_id'])
        self.assertEqual(person['work']['status'], 'review')
        self.assertEqual(scene['handoffs'][0]['target_name'], 'Minh')
        mails = json.loads(self.owner.request(path + '/mailbox.json')[1])['mails']
        draft = next(m for m in mails if m['kind'] == 'draft' and m['sender'] == 'Minh')
        self.assertEqual(draft['job_id'], minh['id'])
        detail = self.owner.request(f"{path}/workflow/jobs/{draft['job_id']}#run-{draft['run_id']}")[1]
        self.assertIn('Cốt truyện chờ bạn duyệt.', detail)
        tasks = json.loads(self.owner.request(f"{path}/agents/{minh['agent_id']}/tasks.json")[1])['tasks']
        self.assertEqual((tasks[0]['kind'], tasks[0]['status']), ('workflow', 'review'))
        self.assertEqual(self.owner.post(f"{path}/mailbox/{draft['id']}/reply", body='Sửa giúp tôi')[0], 409)
        stranger = self.visitor('other@office-sync.test')
        self.assertEqual(stranger.request(path + '/scene.json')[0], 404)
        self.assertEqual(stranger.request(path + '/mailbox.json')[0], 404)
