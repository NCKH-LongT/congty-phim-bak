"""Validate the model's handoff before changing work or review state."""

import json


def normalize_handoff(result, job, recipient):
    """Repair only missing envelope metadata; never relabel a conflicting scope."""
    raw = result.strip()
    if raw.startswith('```') and '\n' in raw:
        raw = raw.split('\n', 1)[1].rsplit('```', 1)[0].strip()
    try:
        packet = json.loads(raw)
    except ValueError:
        parse_handoff(result, job)  # Preserve the useful parser error.
    if not isinstance(packet, dict):
        parse_handoff(result, job)
    changes = []
    for key, value in dict(task_id=job['id'], project_id=job['project_id'],
                           input_revision=job['input_revision'], status='draft').items():
        if key not in packet or packet[key] in (None, ''):
            packet[key] = value
            changes.append(key)
    if packet.get('input_revision') == str(job['input_revision']):
        packet['input_revision'] = job['input_revision']
        changes.append('input_revision')
    # Retain substantive questions even when the model omitted `missing`.
    if packet.get('missing') in (None, ''):
        questions = packet.get('questions') or []
        if isinstance(questions, list) and all(isinstance(q, dict) and isinstance(q.get('question'), str) for q in questions):
            packet['missing'] = [q['question'] for q in questions if q['question'].strip()]
            changes.append('missing')
    elif isinstance(packet.get('missing'), str):
        packet['missing'] = [packet['missing']]
        changes.append('missing')
    if not packet.get('next_recipient'):
        packet['next_recipient'] = 'Người dùng' if packet.get('missing') else recipient
        changes.append('next_recipient')
    corrected = json.dumps(packet, ensure_ascii=False)
    parse_handoff(corrected, job)
    return corrected, changes


def parse_handoff(result, job):
    raw = result.strip()
    if raw.startswith('```') and '\n' in raw:
        raw = raw.split('\n', 1)[1].rsplit('```', 1)[0].strip()
    try:
        packet = json.loads(raw)
    except json.JSONDecodeError as error:
        raise ValueError(f'Model trả JSON không hợp lệ (dòng {error.lineno}, cột {error.colno}). '
                         'Nội dung gốc đã lưu trong Phản hồi model ở chi tiết công việc; chưa bàn giao.') from error
    if not isinstance(packet, dict):
        raise ValueError('Phiếu đầu ra thiếu cấu trúc JSON object; chưa bàn giao.')
    invalid = []
    for key, value in (('task_id', job['id']), ('project_id', job['project_id']),
                       ('input_revision', job['input_revision']), ('status', 'draft')):
        if packet.get(key) != value or key == 'input_revision' and type(packet.get(key)) is not int:
            invalid.append(key)
    for key in ('output', 'next_recipient'):
        if not isinstance(packet.get(key), str) or not packet[key].strip():
            invalid.append(key)
    if not isinstance(packet.get('missing'), list) or any(not isinstance(item, str) or not item.strip() for item in packet['missing']):
        invalid.append('missing')
    if invalid:
        raise ValueError('Phiếu đầu ra thiếu hoặc sai trường: ' + ', '.join(invalid) + '; chưa bàn giao.')
    return packet
