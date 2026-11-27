"""Build bounded clarification choices and resolve submitted indexes against saved runs."""

import re

from .question_presets import PRESETS, legacy_questions, search_text


MAX_QUESTIONS = 20
MAX_OPTIONS = 6
QUESTION_SCHEMA = {
    'type': 'array', 'maxItems': MAX_QUESTIONS,
    'description': 'Một câu hỏi cho mỗi mục missing, cùng nguyên văn câu hỏi. Lựa chọn ngắn, tiếng Việt có dấu.',
    'items': {'type': 'object', 'properties': {
        'question': {'type': 'string', 'maxLength': 300},
        'options': {'type': 'array', 'maxItems': MAX_OPTIONS,
                    'items': {'type': 'string', 'maxLength': 240},
                    'description': '2–6 phương án khác nhau, hoặc [] nếu cần nhập tự do. UI tự thêm Ý khác.'},
    }, 'required': ['question', 'options'], 'additionalProperties': False},
}


def clarification_questions(packet):
    """Accept valid model choices; older/malformed optional metadata has a readable fallback."""
    supplied = {}
    raw = packet.get('questions')
    if isinstance(raw, list):
        for item in raw[:MAX_QUESTIONS]:
            if not isinstance(item, dict):
                continue
            title, options = item.get('question'), item.get('options')
            if (isinstance(title, str) and 0 < len(title.strip()) <= 300 and isinstance(options, list) and
                len(options) <= MAX_OPTIONS and all(isinstance(option, str) and 0 < len(option.strip()) <= 240
                                                   for option in options)):
                supplied[title.strip()] = {'question': title.strip(), 'options': list(dict.fromkeys(option.strip() for option in options))}
    result = []
    seen = set()
    for missing in packet.get('missing', []):
        if not isinstance(missing, str) or not missing.strip():
            continue
        missing = missing.strip()
        items = [supplied[missing]] if missing in supplied else legacy_questions(missing, packet.get('output', ''))
        for item in items:
            if item['question'] not in seen:
                result.append(item)
                seen.add(item['question'])
    return result[:MAX_QUESTIONS]


_GENERIC_WORDS = {'ban', 'co', 'muon', 'chon', 'can', 'hay', 'hoac', 'la', 'gi', 'nao',
                  'phim', 'trong', 'cua', 'toi', 'dung', 'su', 'duoc', 'theo', 'cho', 've',
                  'muc', 'tieu', 'mong', 'dinh', 'de', 'lam', 'bao', 'nhieu', 'khung', 'hinh',
                  'moi', 'tap', 'so', 'cach', 'the', 'hien', 'loi', 'noi', 'thuyet', 'minh'}


def _question_key(question):
    folded = ' '.join(re.findall(r'[a-z0-9]+', search_text(question)))
    tokens = set(folded.split())
    for keywords, title, _ in PRESETS:
        if folded == ' '.join(re.findall(r'[a-z0-9]+', search_text(title))):
            return 'topic:' + search_text(title)
        for keyword in keywords:
            parts = set(keyword.split())
            if title == 'Ngôn ngữ trong phim?' and tokens & {'phu', 'thoai', 'giong', 'long', 'canh', 'shot'}:
                continue
            if parts <= tokens and not tokens - parts - _GENERIC_WORDS:
                return 'topic:' + search_text(title)
    return folded


def remove_answered_questions(packet, guidance):
    """Drop only an already answered decision; preserve questions about new details."""
    answered = {_question_key(question) for item in guidance if item.get('kind') == 'answer'
                for question in item.get('questions', []) if isinstance(question, str)}
    if not answered or not packet.get('missing'):
        return packet, 0
    fresh = [question for question in clarification_questions(packet)
             if _question_key(question['question']) not in answered]
    removed = len(clarification_questions(packet)) - len(fresh)
    if not removed:
        return packet, 0
    updated = dict(packet)
    updated['missing'] = [question['question'] for question in fresh]
    updated['questions'] = fresh
    return updated, removed


def choice_answer(packet, fields):
    """Only values in the immutable run are accepted; no client-provided choice labels."""
    questions = clarification_questions(packet)
    allowed = {'csrf', 'revision', 'run_id', 'answer_mode', 'answer'}
    for index in range(len(questions)):
        allowed.update((f'question_{index}', f'question_{index}_other'))
    if any(key not in allowed for key in fields):
        raise ValueError('Biểu mẫu lựa chọn đã thay đổi. Hãy tải lại công việc.')
    answers = []
    for index, question in enumerate(questions):
        value = fields.get(f'question_{index}', '')
        if value == 'other':
            answer = fields.get(f'question_{index}_other', '').strip()
            if not 1 <= len(answer) <= 600 or '\x00' in answer:
                raise ValueError(f'Mục {index + 1}: hãy ghi ý khác, tối đa 600 ký tự.')
        else:
            options = question['options']
            if value not in {str(i) for i in range(len(options))}:
                raise ValueError(f'Mục {index + 1}: vui lòng chọn một phương án hoặc Ý khác.')
            answer = options[int(value)]
        answers.append(f'{question["question"]} {answer}')
    extra = fields.get('answer', '').strip()
    if extra:
        answers.append('Ghi chú thêm: ' + extra)
    answer = '\n'.join(answers)
    if not 1 <= len(answer) <= 4000 or '\x00' in answer:
        raise ValueError('Tổng câu trả lời tối đa 4000 ký tự; vui lòng rút gọn phần Ý khác hoặc ghi chú.')
    return answer
