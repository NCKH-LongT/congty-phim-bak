"""Build the Film Studio catalog format from grounded B/P descriptions."""

import json
import re


INSTRUCTION = '''Bạn là quản lý mỹ thuật. Lập danh mục ảnh bối cảnh và đạo cụ CHỈ từ đầu vào đã duyệt.
Trả JSON {"style":"phong cách đã chốt", "entries":[{"kind":"B hoặc P", "name":"tên",
"prompt":"mô tả ảnh độc lập", "source_job_id":"id đầu vào", "source_quote_id":"mã Q của đoạn trích"}]}.
Tối đa 40 mục, mỗi prompt tối đa 1800 ký tự. Không thêm nhân vật, địa điểm hoặc đạo cụ ngoài đầu vào.
Trường inputs chứa nội dung thực tế của các bản bàn giao đã duyệt, không phải chuỗi JSON có dấu escape.
Chọn source_quote_id trong quote_options có đúng source_job_id. Hệ thống lấy nguyên văn đoạn đã duyệt theo mã Q;
không tự viết lại trích dẫn. Mỗi đoạn được chọn phải mô tả chính bối cảnh hay vật thể tương ứng,
không dùng một đoạn chung cho mọi mục.
Đạo cụ là vật thể xuất hiện trong truyện: không phân loại nhân vật, con vật hay bối cảnh thành đạo cụ;
nếu không có đạo cụ rõ ràng thì không tạo mục P, không bịa thêm chỉ để đủ cả hai loại.
Ảnh bối cảnh không có nhân vật; đạo cụ là vật riêng biệt. Không dùng mã Cxx/Pxx/Bxx/Fxx trong prompt,
không yêu cầu ảnh tham chiếu. Không tự ghi đã duyệt, đã tạo ảnh. Không cần mã: hệ thống cấp mã B/P ổn định.'''


def approved_input_text(value):
    """Use the approved handoff's text, not its JSON-escaped representation."""
    if not isinstance(value, str):
        return ''
    try:
        packet = json.loads(value)
    except ValueError:
        return value
    if isinstance(packet, dict) and isinstance(packet.get('output'), str):
        return packet['output']
    return value


def quote_options(inputs):
    """Give the model stable IDs for exact approved lines, without asking it to recite them."""
    options = []
    for item in inputs:
        for line in approved_input_text(item['result_text']).splitlines():
            quote = line.strip()
            if len(quote) >= 6:
                options.append({'id': f'Q{len(options) + 1}', 'source_job_id': item['id'], 'text': quote})
    return options


def _markdown_match(source, quote):
    """Find an exact source span after removing Markdown emphasis and normalizing whitespace."""
    def normalize(value, indexed=False):
        chars, positions = [], []
        for pos, char in enumerate(value):
            if char in '*`':
                continue
            if char.isspace():
                if not chars or chars[-1] == ' ':
                    continue
                char = ' '
            chars.append(char)
            positions.append(pos)
        return (''.join(chars), positions) if indexed else ''.join(chars).strip()
    text, indices = normalize(source, True)
    target = normalize(quote)
    if len(target) < 6:
        return None
    start = text.find(target)
    if start < 0 or text.find(target, start + 1) >= 0:
        return None
    return source[indices[start]:indices[start + len(target) - 1] + 1]


def catalog_document(data, inputs, title):
    def line(value, limit):
        if not isinstance(value, str) or not 1 <= len(value.strip()) <= limit:
            raise ValueError('Danh mục thiếu tên, phong cách hoặc prompt hợp lệ.')
        return ' '.join(value.split())
    style = line(data.get('style'), 1000)
    entries = data.get('entries')
    if not isinstance(entries, list) or not 1 <= len(entries) <= 40:
        raise ValueError('Danh mục cần 1–40 bối cảnh/đạo cụ từ đầu vào đã duyệt.')
    sources = {item['id']: approved_input_text(item['result_text']) for item in inputs}
    choices = {item['id']: item for item in quote_options(inputs)}
    normalized, names, counts = [], set(), {'B': 0, 'P': 0}
    for item in entries:
        if not isinstance(item, dict) or item.get('kind') not in counts:
            raise ValueError('Danh mục chỉ nhận B (bối cảnh) và P (đạo cụ).')
        source = item.get('source_job_id')
        choice_id = item.get('source_quote_id')
        if choice_id is not None:
            choice = choices.get(choice_id) if isinstance(choice_id, str) else None
            if not choice or choice['source_job_id'] != source:
                raise ValueError('Mã trích dẫn không thuộc đầu vào đã duyệt của mục này.')
            quote = choice['text']
        else:
            # Read historical responses created before quote IDs were introduced.
            quote = item.get('source_quote')
        if not isinstance(source, str) or not isinstance(quote, str) or len(quote.strip()) < 6 or source not in sources:
            raise ValueError('Mỗi mục cần trích nguyên văn đầu vào đã duyệt để quản lý kiểm tra.')
        original = quote if quote in sources[source] else _markdown_match(sources[source], quote)
        if not original:
            raise ValueError('Mỗi mục cần trích nguyên văn đầu vào đã duyệt để quản lý kiểm tra.')
        name, prompt = line(item.get('name'), 120), line(item.get('prompt'), 1800)
        if '|' in name or name.casefold() in names or re.search(r'\b[CPBF]\d{2}\b', prompt):
            raise ValueError('Tên bị trùng/không hợp lệ hoặc prompt yêu cầu mã ảnh tham chiếu.')
        names.add(name.casefold())
        kind = item['kind']; counts[kind] += 1
        normalized.append(dict(item, source_quote=original, code=f'{kind}{counts[kind]:02d}', name=name, prompt=prompt))
    sections = [f'Bộ prompt tạo ảnh {line(title, 180)}', 'Phong cách chung', style,
                'Chữ và dấu cần ghép hậu kỳ', 'Không tạo chữ, logo hoặc watermark trong ảnh.', 'Nhân vật và phục trang']
    for kind, label in (('P', 'Đạo cụ'), ('B', 'Cảnh nền')):
        sections.append(label)
        for item in normalized:
            if item['kind'] == kind:
                sections.extend((f'{item["code"]} | {item["name"]}', item['prompt']))
    sections.append('Tra cứu theo từng cảnh')
    return '\n'.join(sections), normalized
