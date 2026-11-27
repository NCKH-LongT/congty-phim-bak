"""Choice hints for saved, text-only questions; never rewrite the model's proposal."""

import re
import unicodedata


def search_text(text):
    # Accent folding is ONLY for matching topics, never for stored/displayed text.
    return ''.join(char for char in unicodedata.normalize('NFD', text.casefold().replace('đ', 'd'))
                   if not unicodedata.combining(char))


PRESETS = (
    (('khan gia', 'doi tuong xem'), 'Khán giả mục tiêu?',
     ('Mọi lứa tuổi', 'Từ 13 tuổi', 'Người trưởng thành')),
    (('the loai',), 'Thể loại phim?',
     ('Hành động', 'Tâm lý / chính kịch', 'Phiêu lưu / giả tưởng', 'Hài', 'Theo thể loại đã nêu trong brief')),
    (('so tap',), 'Số tập?', ('1 tập / phim ngắn độc lập', '3 tập', '5 tập', 'Theo số tập đã nêu trong brief')),
    (('thoi luong', 'phut moi tap', 'phut/tap', 'dai bao lau'), 'Thời lượng mỗi tập?',
     ('30 giây', '1 phút', '3 phút', '5 phút', 'Theo thời lượng đã nêu trong brief')),
    (('ty le', 'khung hinh', 'aspect ratio'), 'Tỷ lệ khung hình?', ('16:9 · Ngang', '9:16 · Dọc', '1:1 · Vuông')),
    (('ngon ngu',), 'Ngôn ngữ trong phim?', ('Tiếng Việt', 'Tiếng Anh', 'Không có lời nói')),
    (('thoai', 'thuyet minh'), 'Cách thể hiện lời nói?',
     ('Có lời thoại nhân vật', 'Có thuyết minh', 'Kết hợp thoại và thuyết minh', 'Không thoại, chỉ nhạc và hiệu ứng')),
    (('thoi han', 'deadline'), 'Thời hạn mong muốn?',
     ('Chưa có hạn cố định', 'Trong 1 ngày', 'Trong 3 ngày', 'Trong 1 tuần')),
    (('assets co san', 'asset co san', 'tai san co san', 'tu lieu co san'), 'Tư liệu có sẵn?',
     ('Chưa có tư liệu, cần tạo mới', 'Dùng tư liệu đã liên kết trong dự án', 'Tôi sẽ cung cấp tư liệu sau')),
    (('ban giao',), 'Mục tiêu bàn giao?',
     ('Phim MP4 hoàn chỉnh', 'Kịch bản và bộ prompt sản xuất', 'Bản preview để duyệt trước')),
    (('che do duyet', 'kiem duyet'), 'Mong muốn về kiểm duyệt?',
     ('Giữ chế độ duyệt hiện tại', 'Tôi muốn duyệt từng bước', 'Tôi muốn duyệt các mốc chính')),
)


def direction_options(output):
    choices = {}
    pattern = r'\b(?:hướng|huong|phương án|phuong an)\s+([1-6])\b([^\n:]{0,180})[:\n]'
    for match in re.finditer(pattern, output, re.I):
        number, heading = match.groups()
        heading = heading.strip(' *()[]—–-.,')
        choices.setdefault(number, f'Hướng {number}' + (f' · {heading}' if heading else ''))
    return list(choices.values()) if len(choices) >= 2 else []


def legacy_questions(question, output):
    topic = search_text(question)
    result = []
    if any(phrase in topic for phrase in ('phu de', 'cho canh', 'tung shot', 'giong nhan vat')):
        return [{'question': question, 'options': []}]
    if ('huong phim' in topic or 'phuong an' in topic) and any(word in topic for word in ('chon', 'chot')):
        options = direction_options(output)
        if options:
            result.append({'question': 'Bạn chọn hướng phim nào?', 'options': options})
    for keywords, title, options in PRESETS:
        if any(keyword in topic for keyword in keywords):
            result.append({'question': title, 'options': list(options)})
    return result or [{'question': question, 'options': ['Dùng thông tin đã chốt trong brief',
                                                       'Nhờ nhân viên đề xuất phương án để tôi duyệt']}]
