# Trạng thái Film Studio và nhật ký agent

## Header của công ty

Trên văn phòng 3D, kế hoạch, cấu hình, công việc và các trang có menu công ty, header hiển thị trạng thái Film Studio của **công ty đang mở**:

| Trạng thái | Ý nghĩa / thao tác |
| --- | --- |
| Chưa kết nối | Mở liên kết trạng thái để vào Cấu hình và kết nối OAuth. |
| Đã cấp quyền · chưa kiểm tra | Đã lưu phiên OAuth; nhấn Kiểm tra để xác minh MCP. |
| Đã kết nối | Lần liên hệ MCP gần nhất thành công, trong vòng 5 phút. |
| Cần kiểm tra lại | Quan sát đã quá 5 phút; chưa biết tình trạng hiện tại. |
| Cần cấp quyền lại | Phiên bị từ chối hoặc đã hết hạn và không có refresh token. |
| Không đủ quyền | Kiểm tra scope OAuth và quyền của tài khoản trong dự án Film Studio. |
| Kết nối có vấn đề | Kiểm tra mạng/gateway, sau đó nhấn Kiểm tra lại. |
| Cấu hình chưa hợp lệ | Quản trị viên kiểm tra `FILM_MCP_URL`. |

- Header đọc dữ liệu đã lưu mỗi 30 giây khi tab đang hiển thị. Thao tác này không gọi dịch vụ AI.
- **Kiểm tra** gọi MCP `initialize` và `tools/list`, có thể làm mới OAuth. Không tạo/sửa dự án, không gọi model. Có giới hạn 30 giây giữa các lần kiểm tra và khóa tạm trong lúc đang kiểm tra.
- Các lần worker liên hệ MCP cũng cập nhật quan sát kết nối. Lỗi nội dung trả về từ một công cụ không đồng nghĩa gateway mất kết nối.
- Số **tác vụ đồng bộ đang chờ / cần xử lý** lấy từ trạng thái hiện tại của outbox: chờ kết nối, dự án, quyền/công cụ, duyệt, lỗi hoặc đối soát. Đây là thông tin riêng với đèn kết nối.
- **Chi tiết kết nối** đọc danh sách công cụ để so sánh khả năng của gateway với nhu cầu workflow. OAuth thành công không đảm bảo mọi công cụ đều được cấp quyền.
- Nếu trình duyệt không đọc được trạng thái từ web, header báo chưa biết tình trạng, không kết luận gateway mất kết nối.

## Nhật ký công việc

Vào **📋 Nhật ký agent** ở header hoặc menu trái: `/companies/<id>/logs`.

1. Chọn nhân viên, nguồn (workflow, việc văn phòng, đồng bộ Film Studio), nhóm trạng thái và khoảng ngày.
2. Nhấn **Lọc / Làm mới**. Thời gian hiển thị và ranh giới ngày dùng UTC+7.
3. Nhấn tên công việc để mở trang xem kết quả/duyệt. Sự kiện tạo dự án Film Studio chưa gắn nhân viên sẽ hiển thị **Hệ thống**, dẫn về kế hoạch.
4. Mở **Chi tiết sự kiện** để xem mã và thông báo lỗi tại thời điểm đó.

Các ô thống kê đếm **sự kiện theo bộ lọc**, không phải số công việc. Mỗi trang tối đa 50 sự kiện. Tên nhân viên trong lịch sử giữ tên tại thời điểm ghi nhận; bộ lọc theo ID vẫn tìm được sau khi đổi tên.

Lịch sử được lưu cùng database trong volume Docker; retry hoặc khởi động lại dịch vụ không xóa lỗi cũ. Khi nâng cấp từ bản chưa có nhật ký, hệ thống ghi trạng thái hiện có một lần, đánh dấu rõ là **trạng thái có sẵn khi bắt đầu ghi nhật ký**. Không thể khôi phục những lần chuyển trạng thái trước đây vốn chưa được lưu.

Nhật ký này ghi các thay đổi công việc và đồng bộ; hội thoại, suy nghĩ, ăn chơi nằm trong ký ức/ngày làm việc của nhân viên. Không sao chép toàn bộ prompt hay nội dung kết quả sang nhật ký; mở trang công việc để xem nội dung. Thông báo chẩn đoán được che API key/OAuth token đã cấu hình và các trường bí mật nhận diện được trước khi đưa lên UI. Các trang và endpoint đều kiểm tra quyền sở hữu công ty; POST kiểm tra MCP yêu cầu CSRF.

## Bảo trì

| Phần | Vị trí |
| --- | --- |
| Quan sát kết nối, cooldown, tổng hợp sự cố | `ai_neo/observability/film_health.py` |
| Ghi sự kiện trong giao dịch thay đổi trạng thái | `ai_neo/observability/schema.py` |
| Lọc, phân trang, che dữ liệu nhạy cảm | `ai_neo/observability/logs.py`, `safety.py` |
| Ghi quan sát sau lần gọi MCP | `ai_neo/film_mcp/health.py`, `client.py` |
| HTTP, HTML, header, CSS/JS | `web/routes/activity.py`, `views/activity.py`, `views/company_header.py`, `static/company-status.js`, `static/styles/activity.css` |

Schema được tạo tự động khi `Store` khởi động. Trigger chỉ ghi khi có sự kiện mới hoặc đổi trạng thái/người phụ trách/phiên bản/lỗi, không ghi mỗi heartbeat. Nhật ký hiện chưa tự xóa theo thời hạn; cần tính dung lượng cùng backup SQLite khi vận hành lâu dài.
