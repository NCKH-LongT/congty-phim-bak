# Update 6 — Direct-film: trưởng phòng duyệt, realtime và ngừng AI Film MCP

Ngày cập nhật: 20/11/2026. Tài liệu này mô tả yêu cầu sản phẩm và trạng thái code thực tế; dùng cùng [update4.md](update4.md) và [kế hoạch n8n](docs/N8N_INTEGRATION_PLAN.md).

## 1. Mục tiêu

Chủ công ty chọn chế độ duyệt khi tạo run phim trực tiếp:

1. **Tôi duyệt từng bước:** giữ quy trình xem preview, sửa và duyệt thủ công.
2. **Trưởng phòng duyệt tự động:** từng kết quả do nhân viên làm được trưởng phòng của đúng phòng ban đánh giá. Trưởng phòng ghi quyết định, lý do, người chịu trách nhiệm và biên nhận model trước khi n8n mở bước phụ thuộc. Không cần người dùng bấm duyệt khi chứng cứ đạt; lỗi, thiếu quyền, thiếu dữ liệu hoặc chi phí chưa được phép phải dừng rõ ràng.

Mỗi bước trên bảng sản xuất hiển thị tên người phụ trách, phòng ban, trạng thái, asset, lỗi và quyết định trưởng phòng. ID nội bộ chỉ phục vụ đối soát. Tên nhân viên và trưởng phòng dẫn tới đúng nhân vật trong văn phòng 3D; trạng thái công việc direct-film trong hoạt động NPC vẫn cần nối thêm.

## 2. Luồng kiểm duyệt và ngân sách

- Khi chọn tự động, hệ thống bảo đảm mỗi phòng sản xuất có một agent **Trưởng phòng kiểm duyệt**. Giữ nguyên 11 nhân viên chuyên môn và assignment từ n8n; trưởng phòng là người xét kết quả, không thay chuyên viên.
- Trưởng phòng dùng model văn bản đã bật và xác nhận giá của phòng mình; nếu phòng ảnh/video chỉ có model media, dùng model văn bản đã xác nhận giá của công ty. Cần cấu hình key/quyền thực trước khi gọi. Lượt đánh giá cũng giữ credit và trần USD của run, có phiếu riêng `review_<step>`; chưa có biên nhận cuối thì không tự gửi lại.
- Phiếu đánh giá gồm brief giới hạn, bản nháp văn bản giới hạn và chứng cứ asset gồm ID, MIME, dung lượng, SHA-256, nguồn. Trưởng phòng trả JSON `approve/reject` và lý do; schema sai hoặc API không chắc chắn thì dừng. Quyết định được lưu trong `review_decisions` ở kho revision. Duyệt thành công phát `step.done`; từ chối phát `step.rejected`. Với bảy bước soạn thảo/ảnh, một lần làm lại tự động được phép trong cùng run; sau đó người dùng xem lỗi để xử lý.
- Kiểm tra metadata/hash **không tương đương** xem ảnh, nghe nhạc hoặc xem video. Muốn tự duyệt chất lượng nghệ thuật hoàn chỉnh cần model thị giác/âm thanh, rubric theo bước và đối chiếu continuity. Giữ nhãn chứng cứ đúng khả năng hiện tại.
- Whisper local tự chuyển SRT vào bước `edit` khi đối chiếu kịch bản không sinh cờ. Nếu có cờ, người dùng sửa nội dung rồi gửi cho trưởng phòng duyệt bước edit; không có nút duyệt bước edit trực tiếp ở chế độ tự động.

## 3. Lỗi bước 06: “Phiếu model quá lớn”

Nguyên nhân: worker ghép brief tối đa 12.000 ký tự, skill tối đa 12.000 và dữ liệu cha tối đa 30.000 thành prompt, rồi lưu cả prompt trong `provider_requests.request_json`, vốn giới hạn 50 KB. Ký tự tiếng Việt khi mã hóa JSON có thể vượt ngưỡng dù số ký tự thấp hơn. Lỗi xuất hiện **trước** request tới model; chưa có lượt gọi model từ lần thất bại này.

Sửa trong source: rút đầu vào theo từng phần và chỉ lưu SHA-256, số ký tự, model ID, skill version trong phiếu. Prompt vẫn được gửi tới model từ bộ nhớ; dữ liệu gốc và artifact cha tiếp tục ở kho revision. Khi worker khởi động lại, bước `waiting_model` mang đúng lỗi này và **chưa hề có phiếu provider** được đưa lại vào hàng đợi tự động. Cần kiểm tra lại nội dung đầu ra bước 06 để chắc phần shot list cần thiết không bị lược mất; với phim dài, triển khai gói prompt theo từng shot thay cho một prompt tổng.

## 4. Giao diện và realtime

- Bảng run có khối tiến độ 11 bước, thẻ bước theo trạng thái, người phụ trách và biên bản duyệt; công cụ media, subtitle, master và biên nhận được gom trong phần mở rộng.
- SSE `/companies/{company}/direct-film/{revision}/{run}/events` chỉ gửi số revision. Server kiểm session/tenant, giới hạn số kết nối bằng slot chung, tự kết thúc sau 55 giây; trình duyệt tự nối lại. Khi có thay đổi, client tải HTML mới và giữ biểu mẫu đang nhập, trạng thái mở của phần công cụ. Nếu proxy chặn stream, client kiểm tra định kỳ 15 giây. Không gửi key, prompt hay media qua SSE.
- Cần kiểm thử trình duyệt thật trên domain production và Nginx Proxy Manager, gồm reconnect, nhiều tab, mobile, form đang nhập và người dùng mất quyền giữa stream.

## 5. Ngừng AI Film MCP

- [x] Gỡ route Film Studio MCP khỏi dispatch web, ngừng worker `film_sync`, ngừng poll giá/job ảnh cũ và endpoint kiểm tra Film Studio. Cờ `legacy_film_enabled()` luôn false; Compose và mẫu env production không còn cấu hình bật gateway. Giao diện kết nối Film Studio không hiện.
- [x] Kế hoạch cũ bị đóng băng khi mở DB; exporter và migration đọc lịch sử vẫn có thể chuyển kết quả cục bộ đã duyệt sang kho direct-film. Không tự tải media từ hệ thống AI Film bên ngoài.

Việc dọn module sau khi đủ biên nhận export/đối soát và rà giao diện/tài liệu cũ được chuyển sang **U6-08–U6-09** trong [Update 7](update7.md#3-việc-tiếp-tục-từ-update-6). Giữ điều kiện bảo toàn dữ liệu và credit trước khi xóa legacy.

## 6. Checklist nghiệm thu còn lại

- [x] Chế độ duyệt theo run, agent trưởng phòng theo phòng, phiếu và biên bản duyệt riêng, chặn chủ bấm duyệt thay ở mode tự động.
- [x] Sửa phiếu bước 06, SSE direct-film, giao diện tên người phụ trách và tiến độ.
- [x] Tháo đường gọi AI Film MCP hoạt động trong web/worker; giữ dữ liệu legacy cho export/đối soát.
- [x] Điều hướng từ thẻ bước và biên bản duyệt tới nhân vật đúng trong văn phòng 3D.

Các việc còn thiếu đã được rà lại với source ngày 20/11/2026 và chuyển sang [Update 7 — việc tiếp tục từ Update 6](update7.md#3-việc-tiếp-tục-từ-update-6), các mục **U6-01–U6-10**. Bao gồm kiểm đủ asset, tự động hóa media, đối soát kiểm duyệt, SSE/browser production, trạng thái NPC, prompt nhiều shot, chất lượng media và pilot. Có tích lũy nhiều asset và nút thử lại trước khi tạo phiếu provider trong source, nhưng hai phần này chưa thay thế cổng đủ đầu ra và đối soát lượt đã gửi.

Kiểm thử source trong lượt này: `python3 -m unittest tests.test_direct_film_foundation -q` (14 bài), `python3 -m compileall -q ai_neo`, `node --check ai_neo/static/direct-film.js`, `git diff --check`.
