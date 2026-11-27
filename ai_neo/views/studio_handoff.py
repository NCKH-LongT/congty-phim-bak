"""Readable studio proposals and an owner input form."""

import json
from html import escape as h
from ai_neo.views.layout import csrf_input
from ai_neo.studio_pipeline.questions import clarification_questions


def _read_packet(text):
    raw = text.strip()
    if raw.startswith('```') and '\n' in raw:
        raw = raw.split('\n', 1)[1].rsplit('```', 1)[0].strip()
    try:
        packet = json.loads(raw)
    except ValueError:
        return None
    return packet if isinstance(packet, dict) else None


def handoff_result(text):
    packet = _read_packet(text)
    if (not isinstance(packet, dict) or not packet.get('task_id') or
        not isinstance(packet.get('output'), str) or not isinstance(packet.get('missing'), list)):
        return None
    questions = ''.join(f'<li>{h(item["question"])}</li>' for item in clarification_questions(packet))
    return (f'<div class="studio-proposal"><pre>{h(packet["output"])}</pre></div>' +
            (f'<section class="input-questions"><h3>Cần bạn chốt / bổ sung</h3><ol>{questions}</ol></section>' if questions else '') +
            f'<details><summary>Phiếu JSON gốc</summary><pre>{h(text)}</pre></details>')


def clarification_form(company_id, job, runs, csrf, values=None):
    if job['status'] != 'waiting_input' or not runs:
        return ''
    values = values or {}
    if str(values.get('revision', job['input_revision'])) != str(job['input_revision']) or values.get('run_id', runs[-1]['id']) != runs[-1]['id']:
        values = {}
    questions = clarification_questions(_read_packet(runs[-1]['result_text']) or {})
    controls = []
    for index, question in enumerate(questions):
        name = f'question_{index}'
        options = list(enumerate(question['options'])) + [('other', 'Ý khác / bổ sung của tôi')]
        selected = values.get(name, 'other' if not question['options'] else '')
        cards = ''.join(f'''<label class="clarification-choice"><input type="radio" name="{name}" value="{value}" required
{'checked' if selected == str(value) else ''}><span>{h(label)}</span></label>''' for value, label in options)
        controls.append(f'''<fieldset class="clarification-question"><legend>{index + 1}. {h(question['question'])}</legend>
<div class="clarification-options">{cards}</div>
<label class="clarification-other">Ý khác cho mục {index + 1}<textarea name="{name}_other" rows="2" maxlength="600"
placeholder="Ghi lựa chọn của bạn…">{h(values.get(name + '_other', ''))}</textarea></label></fieldset>''')
    mode = '<input type="hidden" name="answer_mode" value="choices">' if questions else ''
    return f'''<section class="input-answer" id="answer-input"><h3>Trả lời để {h(job['agent_name'] or 'nhân viên')} tiếp tục</h3>
<p>Chọn một phương án ở mỗi mục, hoặc chọn Ý khác để ghi yêu cầu riêng. Chỉ khi bạn bấm gửi, nhân viên mới tiếp tục.</p>
<form method="post" action="/companies/{h(company_id)}/workflow/jobs/{h(job['id'])}/studio/answer" class="stack clarification-form">
{csrf_input(csrf)}<input type="hidden" name="revision" value="{job['input_revision']}">
<input type="hidden" name="run_id" value="{h(runs[-1]['id'])}">
{mode}{''.join(controls)}
<label>{'Ghi chú thêm (không bắt buộc)' if questions else 'Thông tin / lựa chọn đã chốt'}<textarea name="answer" maxlength="4000" rows="3" {'' if questions else 'required'}
placeholder="Bổ sung điều cần giữ đúng khi thực hiện…">{h(values.get('answer', ''))}</textarea></label>
<p class="muted clarification-progress" role="status" aria-live="polite"></p>
<small>Gửi bổ sung sẽ tạo phiên bản đầu vào mới và một lượt xử lý AI tiếp theo, theo ngân sách hiện tại.</small>
<button>Gửi bổ sung và tiếp tục</button></form></section>'''
