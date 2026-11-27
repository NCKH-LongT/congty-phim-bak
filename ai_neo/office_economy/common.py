"""Shared constants and helpers for office economy."""

MENU = (
    {"place": 0, "name": "Trà sữa trân châu", "price": 8, "hunger": 18, "mood": 8, "action": "ăn"},
    {"place": 0, "name": "Trà đào", "price": 6, "hunger": 12, "mood": 6, "action": "ăn"},
    {"place": 1, "name": "Bún riêu", "price": 12, "hunger": 42, "mood": 10, "action": "ăn"},
    {"place": 2, "name": "Hủ tiếu", "price": 11, "hunger": 40, "mood": 10, "action": "ăn"},
    {"place": 3, "name": "Vé xe điện đụng", "price": 6, "hunger": 0, "mood": 15, "action": "chơi"},
)

VENDOR_NAMES = (
    "Chủ quán trà sữa", "Chủ quán bún riêu", "Chủ quán hủ tiếu",
    "Nhân viên khu vui chơi", "Giao dịch viên ngân hàng",
)

VENDOR_PERSONAS = (
    "vui vẻ, nhớ món khách quen, hay hỏi khách thích vị ngọt hay thanh",
    "ấm áp, nói chuyện như người nhà, thích kể chuyện nồi nước dùng",
    "điềm đạm, ít lời nhưng tinh ý, quan tâm khách ăn có vừa miệng không",
    "tinh nghịch, rủ khách thử trò mới và cổ vũ khi họ chơi",
    "điềm tĩnh, kín đáo, giải thích tiền bạc rõ ràng khi được hỏi",
)

PERSONA_HINTS = (
    "điềm tĩnh, chuộng bằng chứng", "hóm hỉnh, thích kể chuyện", "tỉ mỉ, yêu bố cục",
    "nhiệt tình, nói ngắn gọn", "trầm lắng, quan sát kỹ", "sáng tạo, ưa thử nghiệm",
    "thẳng thắn, đúng hẹn", "kiên nhẫn, thích hướng dẫn", "lạc quan, giàu hình ảnh",
    "thực tế, giữ ngân sách", "dịu dàng, chú ý cảm xúc", "quyết đoán, thích giải pháp",
)


def persona_hint(agent_id):
    return PERSONA_HINTS[int(agent_id.replace("-", "")[:8], 16) % len(PERSONA_HINTS)]
