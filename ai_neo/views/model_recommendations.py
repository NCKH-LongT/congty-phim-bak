"""Advisory model choices for the current film departments; never assign models."""

from html import escape as h


RECOMMENDATIONS = {
    'Sản xuất và Trao đổi': (
        'Claude Haiku 5.5 qua OpenRouter',
        'An điều phối, giữ yêu cầu dự án và kiểm ảnh. Haiku 5.5 đọc được ảnh đầu vào; '
        'Qwen3 30B A3B chỉ nhận văn bản nên không dùng thay cho bước kiểm ảnh.'),
    'Kịch bản': (
        'Qwen3 30B A3B Instruct qua OpenRouter',
        'Minh, Linh, Khôi dùng skill để viết nháp, chia cảnh và shot với chi phí thấp. '
        'Với phim dài hoặc nhiều nhân vật, thử Gemini 3.8 Flash và so chất lượng trên cùng yêu cầu.'),
    'Mỹ thuật': (
        'Gemini 3.1 Flash Lite Image',
        'Gán model ảnh cho phòng để Sơn và Vy tạo PNG tham chiếu. '
        'Kiểm ảnh cần model có năng lực đọc ảnh và luồng duyệt tương ứng.'),
    'Kỹ thuật và Tích hợp': (
        'DeepSeek V3.2 qua OpenRouter',
        'Mai chuẩn hóa JSON, kiểm mã asset và tham chiếu, chuẩn bị gói prompt theo shot. '
        'Có thể thử Qwen3 cho dữ liệu văn bản; schema và quyền công cụ vẫn do hệ thống kiểm tra.'),
    'Quay và Dựng shot': (
        'Qwen3.7 Flash qua OpenRouter',
        'Hải chuẩn bị thông số và báo cáo trạng thái. Video được tạo bằng model phim đã cấu hình hoặc FFmpeg; '
        'model văn bản không tạo video. Kiểm hình thật cần model có khả năng đọc ảnh/video và luồng công cụ hỗ trợ.'),
    'Hậu kỳ': (
        'Qwen3.7 Flash qua OpenRouter',
        'Thảo, Nam, Quân xử lý văn bản phụ đề, cue sheet, checklist và báo cáo. '
        'Tách lời, âm thanh và render vẫn dùng công cụ media. Qwen3 30B A3B có sẵn để thử thay thế cho việc chỉ có văn bản.'),
}


def department_model_recommendations(departments):
    rows = []
    for department, _ in departments:
        suggestion = RECOMMENDATIONS.get(department['name'])
        if suggestion:
            model, reason = suggestion
            rows.append(f'<h4>{h(department["name"])} · {h(model)}</h4><p>{h(reason)}</p>')
    if not rows:
        return ''
    return '''<details id="model-recommendations"><summary>💡 Gợi ý model theo phòng ban</summary>
<p>Gói OpenRouter tiết kiệm ở đầu trang gán model riêng cho năm phòng văn bản và kiểm model tạo ảnh của Mỹ thuật. Có thể đổi từng phòng bên dưới và so chất lượng trên việc thực tế.</p>''' + ''.join(rows) + '''
<h4>Phó giám đốc cải tiến skill · Gemini 3.8 Flash qua OpenRouter</h4>
<p>Chọn model riêng tại Skill phòng ban, đặt ngân sách/ngày và chế độ duyệt. Nhân viên dùng skill với model được gán cho phòng mình.
Đời sống và NPC tiếp tục dùng cấu hình local/free.</p></details>'''
