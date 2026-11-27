"""Shared personality defaults, normalization and chat lease errors."""

from datetime import timedelta, timezone
import unicodedata

VN = timezone(timedelta(hours=7))


INTERESTS = (
    ('đọc truyện trinh thám; nghe nhạc phim', 'điềm đạm, thích ví dụ cụ thể'),
    ('chụp ảnh đường phố; vẽ phác thảo', 'tinh tế, quan sát chi tiết'),
    ('chơi cờ; tìm hiểu kỹ thuật mới', 'thẳng thắn, giải thích dễ hiểu'),
    ('nấu ăn; khám phá quán nhỏ', 'ấm áp, đôi khi hóm hỉnh'),
    ('trồng cây; xem phim tài liệu', 'nhẹ nhàng, biết lắng nghe'),
    ('chơi guitar; chạy bộ', 'vui vẻ, nói ngắn gọn'),
)


def normalized(value):
    return ''.join(c for c in unicodedata.normalize('NFD', value.lower().replace('đ', 'd'))
                   if unicodedata.category(c) != 'Mn')


class ChatBusy(ValueError):
    pass
