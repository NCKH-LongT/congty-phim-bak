import json
import unittest
from ai_neo.studio_pipeline.questions import clarification_questions, choice_answer, remove_answered_questions
from ai_neo.studio_pipeline.contracts import handoff_response_format
from ai_neo.views.studio_handoff import handoff_result
from support.studio_questions import LEGACY_PACKET


class StudioQuestionTests(unittest.TestCase):
    def test_existing_unaccented_proposal_gets_choices_and_separate_brief_questions(self):
        questions = clarification_questions(LEGACY_PACKET)
        self.assertEqual(len(questions), 12)
        self.assertEqual(questions[0]['question'], 'Bạn chọn hướng phim nào?')
        self.assertEqual(questions[0]['options'], ['Hướng 1 · Phong cach su thi dam mau',
            'Hướng 2 · Phong cach cyberpunk hoai co', 'Hướng 3 · Phong cach toi gian nghe thuat'])
        self.assertTrue(any(q['options'] == ['16:9 · Ngang', '9:16 · Dọc', '1:1 · Vuông'] for q in questions))
        self.assertEqual(LEGACY_PACKET['output'][:7], 'Huong 1')  # the original/audit record stays verbatim

    def test_structured_choices_override_presets_and_free_text_is_supported(self):
        packet = {'missing': ['Phong cách nào?', 'Chi tiết riêng?'], 'output': 'Bản đề xuất có dấu.',
                  'questions': [{'question': 'Phong cách nào?', 'options': ['Sử thi', 'Tối giản']},
                                {'question': 'Chi tiết riêng?', 'options': []},
                                {'question': 'Câu hỏi ngoài missing', 'options': ['Không hiển thị']} ]}
        self.assertEqual(len(clarification_questions(packet)), 2)
        fields = {'question_0': '1', 'question_1': 'other', 'question_1_other': 'Kiếm gãy ở cảnh cuối.',
                  'answer': 'Không đổi tên phim.'}
        self.assertEqual(choice_answer(packet, fields),
            'Phong cách nào? Tối giản\nChi tiết riêng? Kiếm gãy ở cảnh cuối.\nGhi chú thêm: Không đổi tên phim.')

    def test_invalid_metadata_falls_back_and_submitted_options_cannot_be_forged(self):
        packet = {'missing': ['Tỷ lệ khung hình?'], 'output': 'Bản nháp',
                  'questions': [{'question': 'Tỷ lệ khung hình?', 'options': [None]}]}
        self.assertEqual(clarification_questions(packet)[0]['options'][0], '16:9 · Ngang')
        for fields in ({}, {'question_0': '-1'}, {'question_0': '99'}, {'question_0': 'Tự tạo label'},
                       {'question_0': 'other'}, {'question_0': 'other', 'question_0_other': 'x' * 601},
                       {'question_0': '0', 'question_99': '1'}, {'question_0': '0', 'answer': 'x' * 4000}):
            with self.subTest(fields=list(fields)), self.assertRaises(ValueError):
                choice_answer(packet, fields)

    def test_unicode_and_html_are_preserved_as_text_not_markup(self):
        text = json.dumps({'task_id': 'task', 'output': 'Chào bạn, tôi là An. <script>bad</script>',
                           'missing': ['Chọn <img src=x onerror=bad>?'],
                           'questions': [{'question': 'Chọn <img src=x onerror=bad>?', 'options': ['Có', 'Không']}]}, ensure_ascii=False)
        html = handoff_result(text)
        self.assertIn('Chào bạn, tôi là An.', html)
        self.assertNotIn('<script>bad</script>', html)
        self.assertNotIn('<img src=x', html)

    def test_gemini_schema_describes_accented_output_and_choice_metadata(self):
        schema = handoff_response_format('https://generativelanguage.googleapis.com/v1beta/openai')['json_schema']['schema']
        self.assertIn('có dấu', schema['properties']['output']['description'])
        self.assertIn('questions', schema['required'])
        self.assertEqual(schema['properties']['questions']['items']['required'], ['question', 'options'])

    def test_answered_language_question_does_not_hide_new_subtitle_detail(self):
        packet = {'missing': ['Phim dùng ngôn ngữ nào?', 'Ngôn ngữ phụ đề cho cảnh cuối?'],
                  'output': 'English film draft.', 'questions': []}
        guidance = [{'kind': 'answer', 'questions': ['Ngôn ngữ trong phim?'], 'text': 'Tiếng Anh'}]
        updated, removed = remove_answered_questions(packet, guidance)
        self.assertEqual(removed, 1)
        self.assertEqual(updated['missing'], ['Ngôn ngữ phụ đề cho cảnh cuối?'])
