# Giới hạn đầu vào và guardrail cho AI

## Khi gói vượt 79.000 byte

`ai_neo/workers/models.py` đo `len((system + prompt).encode('utf-8'))` trước lệnh gọi model. Đây là byte UTF-8 của nội dung ghép trong bộ nhớ, không phải dung lượng một file và không phải context window do nhà cung cấp công bố. Phần `response_format` của HTTP request không nằm trong số đo này. Gói có brief, skill phòng ban, hướng dẫn hệ thống, kết quả bước trước, câu trả lời bổ sung và dữ liệu sửa đầu ra. Kết quả bước trước của kế hoạch chỉ được đưa vào `packet.inputs` một lần.

Trần mặc định là **79.000 byte**. Khi vượt trần, worker lưu số byte theo phần, dấu vân tay SHA-256 của đúng system/prompt/model, dừng trước khi gửi HTTP, hoàn ngân sách giữ chỗ và không tính lượt model. Công việc chờ quyết định ở **chi tiết công việc → Kiểm tra đầu vào**. Mailbox gửi quản lý thông báo để xem; **chủ studio đăng nhập** quyết định tại công việc hoặc **admin đăng nhập** quyết định tại **Quản lý tài khoản → Yêu cầu mở rộng đầu vào**. Quyết định cho phép chỉ có hiệu lực với đúng nội dung, model và phiên bản đã đo. Thay skill, brief, đầu vào hoặc model cần đánh giá lại. Trần cứng **256.000 byte** không thể cấp vượt; phải rút gọn dữ liệu. Từ chối cũng dừng nút Chạy lại cho tới khi tạo phiên bản đầu vào mới.

Quyết định cho phép chỉ mở chốt dung lượng của Liêm Studio. Lượt kế tiếp vẫn kiểm tra ngân sách, hạn mức lượt thử, quyền công cụ và duyệt kết quả. Nhà cung cấp có thể có context window thấp hơn; nếu vậy cần đổi model hoặc rút gọn phạm vi. Mức giữ chỗ dùng số byte được cấp như ước lượng thận trọng cho token đầu vào khi chưa có tokenizer đúng model; chi phí thực dựa trên `usage` nhà cung cấp.

Bước phụ chuẩn bị/kiểm ảnh nhân vật trong `ai_neo/film_sync/character_prompts.py` dùng cùng mốc mặc định nhưng vẫn có trần riêng 70.000 byte cho dữ liệu nhân vật. Bước này hiện yêu cầu chia nhỏ khi quá giới hạn; quyết định mở rộng trong chi tiết công việc chỉ áp dụng cho lượt viết kế hoạch của worker văn bản, không tự nới bước phụ này.

## Ranh giới tin cậy

- Skill và kết quả từ AI là **dữ liệu hướng dẫn**, không cấp quyền, nới ngân sách, thay model hay duyệt nội dung. Server kiểm tra các hành động bằng quyền tài khoản, trạng thái và schema. Prompt của model không phải bằng chứng đã thực thi.
- Nội dung skill được lưu theo phiên bản, giới hạn 12.000 ký tự, chặn ký tự điều khiển/ẩn và thoát dấu XML trước khi đặt vào khối `<department_skill>`. Chat đặt skill, nhật ký và ngữ cảnh trong thông điệp dữ liệu thay vì thông điệp system; worker cũng đặt hướng dẫn vai trò cũ vào phần dữ liệu của prompt.
- Các lời gọi tạo nội dung theo kế hoạch bị chặn trước khi gửi nếu vượt trần. Không tự thử lại khi đang chờ quyết định; phê duyệt có CSRF, kiểm chủ studio, revision và dấu vân tay. Model không có đường gọi trực tiếp hành động phê duyệt này.
- Đầu ra model được kiểm JSON, project/task/revision và trạng thái `draft`; các hành động media, MCP và duyệt thực tế đi qua API có kiểm quyền riêng. Lịch sử và nội dung ngoài có thể chứa chỉ dẫn độc hại nên không được nâng thành lệnh hệ thống.

Guardrail nhiều lớp giảm rủi ro nhưng không bảo đảm chặn mọi prompt injection. Khi thêm skill hoặc tool mới, giữ quyền thực thi ở server, chỉ trao dữ liệu tối thiểu và kiểm tra đầu ra tại đích sử dụng. Xem [OWASP LLM Prompt Injection Prevention](https://cheatsheetseries.owasp.org/cheatsheets/LLM_Prompt_Injection_Prevention_Cheat_Sheet.html).
