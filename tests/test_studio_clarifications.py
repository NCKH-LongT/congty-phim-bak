import json
from unittest.mock import patch
from ai_neo.store import Store, NotFound
from ai_neo.workers.jobs import workflow_once
from ai_neo.workers.models import prompt_for
from ai_neo.workers.discord import send_discord
from ai_neo.studio_pipeline.questions import clarification_questions
from support.studio import StudioPipelineCase


class StudioClarificationTests(StudioPipelineCase):
    def ask(self):
        def response(url, payload, token='', timeout=120):
            result = self.fake_api(url, payload)
            packet = json.loads(result['choices'][0]['message']['content'])
            packet.update(output='Đề xuất: Samurai hoạt hình, một phút. <script>unsafe</script>',
                          missing=['Chọn tỷ lệ khung hình?', 'Dùng thoại hay thuyết minh?'],
                          next_recipient='Người dùng', estimated_cost=15)
            result['choices'][0]['message']['content'] = json.dumps(packet, ensure_ascii=False)
            return result
        with patch('ai_neo.workers.transport.request_json', side_effect=response):
            self.assertTrue(workflow_once(self.store))
        return self.store.workflow_job(self.owner, self.company, self.jobs()['brief']['id'])

    def test_questions_keep_output_usage_and_wait_even_with_auto_policy(self):
        cloud = self.store.add_model(self.owner, self.company, 'Gemini',
            'https://generativelanguage.googleapis.com/v1beta/openai', 'gemini-3.5-flash-lite', 'text', '', api_key='test-key')
        self.assign_brief_model(cloud)
        self.store.set_studio_policy(self.owner, self.company, 'project-A', 'auto')
        job, runs = self.ask()
        self.assertEqual(job['status'], 'waiting_input')
        self.assertEqual(job['error_text'], '')
        self.assertEqual(runs[-1]['review_decision'], 'needs_input')
        self.assertEqual(self.jobs()['story']['status'], 'blocked')
        request = self.store.studio_dashboard(self.owner, self.company)['requests'][0]
        self.assertEqual(request['status'], 'succeeded')
        self.assertGreater(request['actual_usd'], 0)
        self.assertLess(request['actual_usd'], 15)  # the model's proposed budget is not a bill
        self.assertEqual(self.store.model_usage_summary(self.owner, self.company)['total']['calls'], 1)
        with patch('ai_neo.workers.transport.request_json') as api:
            self.assertFalse(workflow_once(self.store))
            api.assert_not_called()
        with self.store.connect() as db:
            self.assertEqual(self.store._agent_work(db, job['agent_id'])['status'], 'waiting_input')
        mail = self.store.office_mailbox(self.owner, self.company)[0]
        self.assertEqual((mail['kind'], mail['job_id'], mail['run_id']), ('clarification', job['id'], runs[-1]['id']))
        self.store.save_discord_settings(self.owner, 'https://discord.test/webhook', '', '', '')
        notice = next(item for item in self.store.unsent_reviews() if item['id'] == job['id'])
        with patch('ai_neo.workers.transport.request_json') as api:
            send_discord(notice, 'https://discord.test/webhook', 'https://studio.test', self.store)
            self.assertIn('cần bạn bổ sung', api.call_args.args[1]['content'])
        self.store.mark_discord_notified(job['id'])
        self.assertFalse(any(item['id'] == job['id'] for item in self.store.unsent_reviews()))

    def test_answer_resumes_same_job_with_context_and_requires_review(self):
        job, runs = self.ask()
        answer = 'Giữ samurai hoạt hình 1 phút, 16:9, không thoại, chỉ nhạc và tiếng kiếm.'
        self.store.answer_studio_questions(self.owner, self.company, job['id'], 1, runs[-1]['id'], answer)
        self.store = Store(self.store.path)
        resumed = self.store.claim_workflow_job()
        self.assertEqual(resumed['id'], job['id'])
        self.assertEqual(resumed['input_revision'], 2)
        context = resumed['packet']['clarifications'][0]
        self.assertEqual(context['answer'], answer)
        self.assertIn('Đề xuất', context['proposal'])
        self.assertIn('không bắt chọn lại', prompt_for(resumed))
        self.assertIn('tiếng Việt có dấu', prompt_for(resumed))
        self.assertIn('không sao chép cách viết không dấu', prompt_for(resumed))
        self.assertIn('questions', prompt_for(resumed))
        self.assertEqual(self.jobs()['story']['status'], 'blocked')
        self.store.studio_request_result(resumed, dict(prompt_tokens=10, completion_tokens=10))
        self.store.finish_workflow_job(job['id'], 'Brief đã chốt theo câu trả lời của người dùng')
        self.assertEqual(self.jobs()['brief']['status'], 'review')
        self.store.review_workflow_job(self.owner, self.company, job['id'], True)
        self.assertEqual(self.jobs()['story']['status'], 'queued')
        self.assertEqual(self.store.studio_dashboard(self.owner, self.company)['plans'][0]['max_attempts'], 2)

    def test_repeated_proposal_is_transmitted_once_and_all_answers_are_preserved(self):
        first, runs = self.ask()
        self.store.answer_studio_questions(self.owner, self.company, first['id'], 1, runs[-1]['id'], '16:9')
        with self.store.connect() as db:
            old = db.execute('SELECT * FROM workflow_runs WHERE id=?', (runs[-1]['id'],)).fetchone()
            content = json.loads(old['result_text'])
            content['input_revision'] = 2
            db.execute('''INSERT INTO workflow_runs(id,job_id,step_id,agent_id,result_text,review_mode,
                review_decision,feedback,input_revision) VALUES(?,?,?,?,?,'manual','answered',?,2)''',
                ('second-run', first['id'], old['step_id'], old['agent_id'], json.dumps(content, ensure_ascii=False), 'Không thoại'))
            job = db.execute('SELECT * FROM workflow_jobs WHERE id=?', (first['id'],)).fetchone()
            records = self.store.studio_job_context(db, job)[0]['clarifications']
        self.assertEqual([item['answer'] for item in records], ['16:9', 'Không thoại'])
        self.assertIn('Samurai', records[0]['proposal'])
        self.assertNotIn('proposal', records[1])
        self.assertEqual(records[1]['proposal_revision'], 1)

    def test_owner_stale_revision_duplicate_and_blank_replies(self):
        job, runs = self.ask()
        run_id = runs[-1]['id']
        outsider = self.store.register('outsider@movie.test', 'another long password')
        with self.assertRaises(NotFound):
            self.store.answer_studio_questions(outsider, self.company, job['id'], 1, run_id, '16:9')
        for revision, target, answer in ((2, run_id, '16:9'), (1, 'wrong', '16:9'), (1, run_id, ' '), (1, run_id, 'x' * 4001)):
            with self.assertRaises(ValueError):
                self.store.answer_studio_questions(self.owner, self.company, job['id'], revision, target, answer)
        with self.assertRaises(NotFound):
            self.store.retry_workflow_job(self.owner, self.company, job['id'])
        with self.assertRaises(NotFound):
            self.store.review_workflow_job(self.owner, self.company, job['id'], True)
        self.store.answer_studio_questions(self.owner, self.company, job['id'], 1, run_id, '16:9, không thoại')
        with self.assertRaises(ValueError):
            self.store.answer_studio_questions(self.owner, self.company, job['id'], 1, run_id, 'Gửi trùng')
        with self.store.connect() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM office_mail WHERE kind='owner_reply'").fetchone()[0], 1)
        self.assertEqual(self.jobs()['brief']['input_revision'], 2)

    def test_mail_reply_continues_film_job_without_unrelated_office_task(self):
        job, _ = self.ask()
        mail = self.store.office_mailbox(self.owner, self.company)[0]
        with self.store.connect() as db:
            before = db.execute('SELECT COUNT(*) FROM tasks').fetchone()[0]
        result = self.store.reply_office_mail(self.owner, self.company, mail['id'], '16:9, không thoại')
        self.assertEqual(result, {'job_id': job['id']})
        with self.store.connect() as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM tasks').fetchone()[0], before)
        self.assertEqual(self.jobs()['brief']['status'], 'queued')
        with self.assertRaises(ValueError):
            self.store.reply_office_mail(self.owner, self.company, mail['id'], 'Gửi lại')

    def test_legacy_error_recovers_once_without_new_request_or_changed_cost(self):
        job, runs = self.ask()
        with self.store.connect() as db:
            db.execute('DELETE FROM office_mail WHERE job_id=?', (job['id'],))
            db.execute('DELETE FROM workflow_runs WHERE job_id=?', (job['id'],))
            db.execute("UPDATE workflow_jobs SET status='error',result_text='',error_text='Thiếu đầu vào: []' WHERE id=?", (job['id'],))
            requests = [dict(row) for row in db.execute('SELECT * FROM studio_requests')]
            usage = [dict(row) for row in db.execute('SELECT * FROM model_usage')]
        self.store = Store(self.store.path)
        self.store = Store(self.store.path)
        recovered, history = self.store.workflow_job(self.owner, self.company, job['id'])
        self.assertEqual(recovered['status'], 'waiting_input')
        self.assertEqual(recovered['result_text'], job['result_text'])
        self.assertEqual(len(history), 1)
        self.assertEqual(len(self.store.office_mailbox(self.owner, self.company)), 1)
        with self.store.connect() as db:
            self.assertEqual([dict(row) for row in db.execute('SELECT * FROM studio_requests')], requests)
            self.assertEqual([dict(row) for row in db.execute('SELECT * FROM model_usage')], usage)
            self.assertFalse(db.execute('PRAGMA foreign_key_check').fetchall())

    def test_legacy_recovery_rejects_stale_or_uncertain_provider_response(self):
        job, _ = self.ask()
        with self.store.connect() as db:
            db.execute("UPDATE workflow_jobs SET status='error',error_text='Thiếu đầu vào: []' WHERE id=?", (job['id'],))
            db.execute("UPDATE studio_requests SET status='uncertain' WHERE job_id=?", (job['id'],))
        self.store.repair_studio_questions()
        self.assertEqual(self.jobs()['brief']['status'], 'error')
        with self.store.connect() as db:
            wrong = json.loads(job['result_text']) | {'input_revision': 99}
            db.execute("UPDATE studio_requests SET status='succeeded',response_text=? WHERE job_id=?", (json.dumps(wrong), job['id']))
        self.store.repair_studio_questions()
        self.assertEqual(self.jobs()['brief']['status'], 'error')

    def test_changing_plan_supersedes_old_answers(self):
        job, runs = self.ask()
        self.store.answer_studio_questions(self.owner, self.company, job['id'], 1, runs[-1]['id'], '16:9, không thoại')
        self.store.edit_studio_plan(self.owner, self.company, self.plan, 'Phim khác', 'Chuyển sang phim tài liệu', restart=True)
        claimed = self.store.claim_workflow_job()
        self.assertEqual(claimed['packet']['clarifications'], [])
        self.assertEqual(claimed['packet']['user_guidance'], [])

    def test_an_answer_and_note_reach_minh_and_repeated_question_is_removed(self):
        job, runs = self.ask()
        answer = 'Chọn 16:9, có lời thoại. Ghi chú thêm: đổi ý tưởng và prompt phim sang tiếng Anh.'
        self.store.answer_studio_questions(self.owner, self.company, job['id'], 1, runs[-1]['id'], answer)
        self.run_step()
        self.store.review_workflow_job(self.owner, self.company, job['id'], True,
                                       feedback='Nhân vật chính tên Alex; thoại bằng tiếng Anh.')
        story = self.store.claim_workflow_job()
        self.assertEqual(story['node_key'], 'story')
        guidance = story['packet']['user_guidance']
        self.assertEqual([item['kind'] for item in guidance], ['answer', 'review_note'])
        self.assertIn('tiếng Anh', guidance[0]['text'])
        self.assertIn('Alex', guidance[1]['text'])
        prompt = prompt_for(story)
        self.assertIn('đổi ý tưởng và prompt phim sang tiếng Anh', prompt)
        self.assertIn('viết lại logline', prompt)
        self.store.studio_request_result(story, dict(prompt_tokens=10, completion_tokens=10))
        response = {key: story['packet'][key] for key in ('task_id', 'project_id', 'input_revision')}
        response.update(status='draft', output='Alex crosses the mountain.',
                        missing=['Chọn tỷ lệ khung hình?', 'Màu áo của Alex ở cảnh cuối?'],
                        questions=[{'question': 'Chọn tỷ lệ khung hình?', 'options': ['16:9', '9:16']},
                                   {'question': 'Màu áo của Alex ở cảnh cuối?', 'options': []}],
                        next_recipient='Người dùng', estimated_cost=0)
        self.store.accept_studio_output(story, json.dumps(response, ensure_ascii=False))
        saved, _ = self.store.workflow_job(self.owner, self.company, story['id'])
        self.assertEqual(saved['status'], 'waiting_input')
        self.assertEqual([item['question'] for item in clarification_questions(json.loads(saved['result_text']))],
                         ['Màu áo của Alex ở cảnh cuối?'])

    def test_only_repeated_minh_question_finishes_without_waiting_for_user(self):
        job, runs = self.ask()
        self.store.answer_studio_questions(self.owner, self.company, job['id'], 1, runs[-1]['id'],
                                           '16:9 và lời thoại tiếng Anh.')
        self.run_step()
        self.store.review_workflow_job(self.owner, self.company, job['id'], True)
        story = self.store.claim_workflow_job()
        self.store.studio_request_result(story, dict(prompt_tokens=10, completion_tokens=10))
        response = {key: story['packet'][key] for key in ('task_id', 'project_id', 'input_revision')}
        response.update(status='draft', output='English story draft.',
                        missing=['Chọn tỷ lệ khung hình?'],
                        questions=[{'question': 'Chọn tỷ lệ khung hình?', 'options': ['16:9', '9:16']}],
                        next_recipient='Người dùng', estimated_cost=0)
        self.store.accept_studio_output(story, json.dumps(response, ensure_ascii=False))
        saved, _ = self.store.workflow_job(self.owner, self.company, story['id'])
        self.assertEqual(saved['status'], 'review')
        self.assertEqual(json.loads(saved['result_text'])['missing'], [])
        self.assertNotEqual(json.loads(saved['result_text'])['next_recipient'], 'Người dùng')

    def test_revision_feedback_is_carried_to_minh_and_discarded_on_new_plan(self):
        self.run_step()
        an = self.jobs()['brief']
        self.store.review_workflow_job(self.owner, self.company, an['id'], False,
                                       feedback='Viết lại ý tưởng và prompt phim bằng tiếng Anh.')
        revised = self.store.claim_workflow_job()
        self.assertIn('Viết lại ý tưởng và prompt phim bằng tiếng Anh.',
                      [item['text'] for item in revised['packet']['user_guidance']])
        self.assertIn('tiếng Anh', prompt_for(revised))
        self.store.studio_request_result(revised, dict(prompt_tokens=10, completion_tokens=10))
        self.store.finish_workflow_job(an['id'], json.dumps({
            'task_id': an['id'], 'project_id': revised['project_id'],
            'input_revision': revised['input_revision'], 'status': 'draft',
            'output': 'English film idea and prompts.', 'missing': [], 'questions': [],
            'next_recipient': 'Minh', 'estimated_cost': 0,
        }))
        self.store.review_workflow_job(self.owner, self.company, an['id'], True)
        story = self.store.claim_workflow_job()
        self.assertIn('Viết lại ý tưởng và prompt phim bằng tiếng Anh.',
                      [item['text'] for item in story['packet']['user_guidance']])
        self.store.studio_request_result(story, dict(prompt_tokens=10, completion_tokens=10))
        self.store.finish_workflow_job(story['id'], 'English story draft.')
        self.store.review_workflow_job(self.owner, self.company, story['id'], True)
        self.store.edit_studio_plan(self.owner, self.company, self.plan, 'Samurai mới',
                                    'Làm phim tài liệu tiếng Việt', restart=True)
        fresh = self.store.claim_workflow_job()
        self.assertEqual(fresh['node_key'], 'brief')
        self.assertEqual(fresh['packet']['user_guidance'], [])

    def test_direct_job_revision_keeps_new_prompt_requirement(self):
        self.run_step()
        an = self.jobs()['brief']
        self.store.revise_studio_job(self.owner, self.company, an['id'],
                                     'Đổi prompt hình ảnh sang tiếng Anh và sửa ý tưởng theo đó.')
        revised = self.store.claim_workflow_job()
        self.assertEqual(revised['node_key'], 'brief')
        self.assertIn('Đổi prompt hình ảnh sang tiếng Anh',
                      [item['text'] for item in revised['packet']['user_guidance']][0])
        self.assertIn('Đổi prompt hình ảnh sang tiếng Anh', prompt_for(revised))

    def test_english_film_note_reaches_episode_script(self):
        an, runs = self.ask()
        self.store.answer_studio_questions(self.owner, self.company, an['id'], 1, runs[-1]['id'],
                                           '16:9, có thoại. Phim và prompt ảnh, video bằng tiếng Anh.')
        self.run_step()
        self.store.review_workflow_job(self.owner, self.company, an['id'], True)
        self.run_step()
        minh = self.jobs()['story']
        self.store.review_workflow_job(self.owner, self.company, minh['id'], True)
        script = self.store.claim_workflow_job()
        self.assertEqual(script['node_key'], 'episode')
        self.assertIn('Phim và prompt ảnh, video bằng tiếng Anh.',
                      [item['text'] for item in script['packet']['user_guidance']][0])
        self.assertIn('Viết action, dialogue, imagePrompt và motionPrompt', prompt_for(script))
