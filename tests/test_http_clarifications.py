import json
from support.http import CompanyCase


class HttpClarificationTests(CompanyCase):
    def waiting_job(self, packet_updates=None):
        _, _, root = self.owner.create_company('Phim samurai', 'liem_movie_v1')
        company_id = root.rsplit('/', 1)[-1]
        store = self.server.store
        with store.connect() as db:
            owner_id = db.execute('SELECT owner_id FROM companies WHERE id=?', (company_id,)).fetchone()[0]
        model = store.add_model(owner_id, company_id, 'Local', 'http://ollama:11434/v1', 'tiny', 'text', '')
        for department, _ in store.company(owner_id, company_id)[1]:
            store.set_department_model(owner_id, company_id, department['id'], model)
        store.create_studio_plan(owner_id, company_id, 'Samurai', 'Hoạt hình hành động dài một phút')
        job = store.claim_workflow_job()
        packet = {key: job[key] for key in ('project_id', 'input_revision')}
        packet.update(task_id=job['id'], status='draft', output='Đề xuất samurai <script>unsafe</script>',
                      missing=['Bạn chọn tỷ lệ khung hình nào?'], next_recipient='Người dùng', estimated_cost=15)
        packet.update(packet_updates or {})
        result = json.dumps(packet, ensure_ascii=False)
        store.studio_request_result(job, dict(prompt_tokens=10, completion_tokens=10), response_text=result)
        store.wait_for_studio_input(job, result)
        return root, owner_id, company_id, job

    def test_readable_proposal_and_answer_route_enforce_owner_version_and_csrf(self):
        root, owner_id, company_id, job = self.waiting_job()
        path = root + '/workflow/jobs/' + job['id']
        _, html, _ = self.owner.request(path)
        self.assertIn('Chờ bạn bổ sung', html)
        self.assertIn('Cần bạn chốt / bổ sung', html)
        self.assertIn('Gửi bổ sung và tiếp tục', html)
        self.assertIn('&lt;script&gt;unsafe&lt;/script&gt;', html)
        self.assertNotIn('<script>unsafe</script>', html)
        self.assertNotIn('Chưa có kết quả.', html)
        self.assertNotIn('Duyệt và chuyển bước tiếp', html)
        self.assertNotIn('>Chạy lại</button>', html)
        _, runs = self.server.store.workflow_job(owner_id, company_id, job['id'])
        fields = dict(answer='16:9, không thoại', revision='1', run_id=runs[-1]['id'])
        outsider = self.visitor('input-outsider@movie.test')
        self.assertEqual(outsider.post(path + '/studio/answer', **fields)[0], 404)
        self.assertEqual(self.owner.request(path + '/studio/answer', fields)[0], 403)
        self.assertEqual(self.owner.post(path + '/studio/answer', **fields | {'revision': '99'})[0], 400)
        status, html, _ = self.owner.post(path + '/studio/answer', **fields)
        self.assertEqual(status, 200)
        self.assertIn('16:9, không thoại', html)
        self.assertEqual(self.owner.post(path + '/studio/answer', **fields)[0], 400)
        resumed = self.server.store.claim_workflow_job()
        self.assertEqual(resumed['packet']['clarifications'][0]['answer'], fields['answer'])
        self.assertEqual(resumed['input_revision'], 2)

    def test_choices_resume_with_exact_labels_and_preserve_other_answer_on_error(self):
        root, owner_id, company_id, job = self.waiting_job({
            'missing': ['Bạn chọn phong cách nào?', 'Tỷ lệ khung hình?'],
            'questions': [{'question': 'Bạn chọn phong cách nào?', 'options': ['Sử thi', 'Tối giản <b>đẹp</b>']},
                          {'question': 'Tỷ lệ khung hình?', 'options': ['16:9', '9:16']}]})
        path = root + '/workflow/jobs/' + job['id']
        _, html, _ = self.owner.request(path)
        self.assertIn('type="radio"', html)
        self.assertIn('Ý khác / bổ sung của tôi', html)
        self.assertIn('Tối giản &lt;b&gt;đẹp&lt;/b&gt;', html)
        self.assertIn('/static/studio-answers.js', html)
        _, runs = self.server.store.workflow_job(owner_id, company_id, job['id'])
        fields = dict(answer_mode='choices', revision='1', run_id=runs[-1]['id'], question_0='other',
                      question_0_other='Samurai hoạt hình, giữ nhịp nhanh.', question_1='99')
        status, html, _ = self.owner.post(path + '/studio/answer', **fields)
        self.assertEqual(status, 400)
        self.assertIn('Samurai hoạt hình, giữ nhịp nhanh.', html)
        self.assertIn('vui lòng chọn', html)
        self.assertEqual(self.server.store.workflow_job(owner_id, company_id, job['id'])[0]['status'], 'waiting_input')
        self.assertEqual(self.owner.post(path + '/studio/answer', **(fields | {'question_1': '0'}))[0], 200)
        resumed = self.server.store.claim_workflow_job()
        answer = resumed['packet']['clarifications'][0]['answer']
        self.assertIn('Samurai hoạt hình, giữ nhịp nhanh.', answer)
        self.assertIn('Tỷ lệ khung hình? 16:9', answer)
        self.assertEqual(resumed['input_revision'], 2)
        self.assertEqual(self.owner.post(path + '/studio/answer', **fields)[0], 400)

    def test_legacy_combined_questions_work_without_javascript_and_do_not_change_review_policy(self):
        from support.studio_questions import LEGACY_PACKET
        root, owner_id, company_id, job = self.waiting_job({k: LEGACY_PACKET[k] for k in ('output', 'missing')})
        path = root + '/workflow/jobs/' + job['id']
        self.owner.request(path)
        _, runs = self.server.store.workflow_job(owner_id, company_id, job['id'])
        fields = dict(answer_mode='choices', revision='1', run_id=runs[-1]['id'], answer='Giữ tên The Last Samurai.')
        # With JavaScript disabled, all unselected custom text inputs are submitted too (>24 fields).
        for index in range(12):
            fields[f'question_{index}'] = '0'
            fields[f'question_{index}_other'] = ''
        status, html, _ = self.owner.post(path + '/studio/answer', **fields)
        self.assertEqual(status, 200)
        self.assertIn('Hướng 1 · Phong cach su thi dam mau', html)
        resumed = self.server.store.claim_workflow_job()
        self.assertEqual(resumed['packet']['review_mode'], 'manual')
        self.assertEqual(len(resumed['packet']['clarifications'][0]['answer'].splitlines()), 13)

    def test_choice_posts_still_require_owner_and_csrf(self):
        root, owner_id, company_id, job = self.waiting_job()
        path = root + '/workflow/jobs/' + job['id']
        self.owner.request(path)
        _, runs = self.server.store.workflow_job(owner_id, company_id, job['id'])
        fields = dict(answer_mode='choices', revision='1', run_id=runs[-1]['id'], question_0='0')
        outsider = self.visitor('choices-outsider@movie.test')
        self.assertEqual(outsider.post(path + '/studio/answer', **fields)[0], 404)
        self.assertEqual(self.owner.request(path + '/studio/answer', fields)[0], 403)

    def test_mailbox_reply_returns_workflow_link_and_rejects_second_answer(self):
        root, owner_id, company_id, job = self.waiting_job()
        mail = self.server.store.office_mailbox(owner_id, company_id)[0]
        self.owner.request(root + '/workflow/jobs/' + job['id'])
        path = root + '/mailbox/' + mail['id'] + '/reply'
        status, body, _ = self.owner.post(path, body='16:9, không thoại')
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body), {'job_id': job['id']})
        self.assertEqual(self.owner.post(path, body='Gửi trùng')[0], 409)
