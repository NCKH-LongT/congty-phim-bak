# MCP AI NEO Studio: video nháp và phê duyệt

## Thiết lập

1. Chạy Docker Compose theo [README](../README.md). Bản Docker có FFmpeg/FFprobe trong container `media-worker`.
2. Đăng nhập AI NEO, mở **MCP & xác nhận** trong menu. Tự đặt passcode tối thiểu 8 ký tự. Lưu token MCP vừa được cấp vào nơi giữ bí mật của AI host; token chỉ hiện một lần.
3. Cấu hình AI host dùng MCP **Streamable HTTP** tới `https://<domain-ai-neo>/mcp`, kèm header `Authorization: Bearer <token>`. Nếu chạy bằng Docker tại máy cá nhân, dùng `http://127.0.0.1:18080/mcp` (hoặc cổng `NEO_PORT` đã chọn). Token dành cho AI host; passcode chỉ nhập ở trang web AI NEO.
4. Đặt `PUBLIC_BASE_URL` đúng URL mà bạn dùng mở AI NEO để `approval_url` trả về có thể truy cập. Khi triển khai công khai, dùng HTTPS qua reverse proxy.

Server yêu cầu Bearer token cho mọi lời gọi MCP, kể cả `initialize` và `tools/list`. Token gắn với tài khoản và chỉ nhìn thấy công ty của tài khoản đó. Đổi passcode tại trang MCP sẽ đổi luôn token. Khóa tài khoản sẽ ngắt quyền MCP của tài khoản đó.

## Tool

| Tool | Tham số | Tác dụng |
| --- | --- | --- |
| `neo_list_companies` | Không | ID, tên công ty có quyền truy cập. |
| `neo_list_jobs` | `company_id` | ID, trạng thái và loại bước của các việc. |
| `neo_list_takes` | `company_id`, `job_id` | Trạng thái take, lỗi nếu có, URL xem trước khi đã dựng. |
| `neo_request_script_approval` | `company_id`, `job_id` | Tạo yêu cầu duyệt kịch bản đang chờ kiểm duyệt. |
| `neo_request_video_render` | `company_id`, `job_id` | Tạo yêu cầu dựng MP4 nháp từ ảnh AI đã lưu cục bộ. |
| `neo_request_take_approval` | `company_id`, `take_id` | Tạo yêu cầu duyệt take đã dựng xong. |
| `neo_get_request_status` | `request_id` | Đọc trạng thái và kết quả quyết định của người dùng. |

Ba tool `neo_request_*` chỉ tạo **yêu cầu đang chờ**, không tự thực hiện. Kết quả có `approval_url`; hãy gửi URL đó cho người dùng. Người dùng đăng nhập, xem nội dung, nhập passcode và chọn xác nhận hoặc từ chối. Sau xác nhận dựng video, `neo_get_request_status` trả `take_id` trong trường `result`; AI dùng `neo_list_takes` để theo dõi đến `review`, rồi gọi `neo_request_take_approval`. Lặp lại cùng một yêu cầu đang chờ sẽ trả về cùng `request_id`.

Nếu tài khoản đã cấu hình webhook tại **Discord của tôi**, worker cũng gửi `approval_url` vào kênh Discord. Quyết định vẫn chỉ được thực hiện trong trang AI NEO bằng passcode; không gửi passcode trong Discord.

Ví dụ lời nhắc cho AI host đã kết nối MCP:

> Liệt kê công ty và công việc. Với kịch bản đang chờ duyệt, tạo yêu cầu duyệt và đưa tôi URL xác nhận. Sau khi tôi xác nhận, kiểm tra trạng thái. Khi công việc có ảnh AI cục bộ, tạo yêu cầu dựng video nháp. Đợi take ở trạng thái review, gửi tiếp yêu cầu duyệt take. Không nói đã duyệt hoặc đã dựng trước khi các trạng thái tương ứng xuất hiện.

## Ranh giới chức năng

Video được tạo bằng FFmpeg từ ảnh AI đã lưu trong `var/artifacts/`; mỗi ảnh chiếm 3 giây trong MP4 1280×720, tối đa 12 ảnh. Danh sách ảnh và SHA-256 được chụp khi tạo yêu cầu, giúp phát hiện ảnh bị đổi trước khi render. Đây là bản xem trước dạng slideshow, chưa có chuyển động nhân vật, thoại, nhạc hoặc video sinh từ mô hình video. Ảnh ở URL HTTPS của nhà cung cấp chưa được tải về `var/artifacts/` không dùng được. Các take MP4 được lưu dưới `var/videos/` và chỉ tài khoản chủ công ty xem được qua ứng dụng. Trang công việc có popup **Xem cuốn phim** để thao tác với cùng cổng xác nhận.

Workflow tập/shot và bản dựng cuối là chức năng web riêng của AI NEO. Chủ studio duyệt ngân sách, prompt shot và bản MP4 cuối bằng cùng passcode; các bước này chưa được mở thành tool MCP mới. Bản dựng cuối có phụ đề SRT và cue sheet tải riêng, nhưng MP4 hiện chỉ có audio im lặng.

MCP này hoạt động trong AI NEO. MCP Film Studio tại `https://ai-film.tiemnet.fun/mcp` là hệ thống riêng, hiện chỉ kết nối OAuth với quyền đọc và gửi bản nháp. Duyệt kịch bản/asset của Film Studio vẫn làm trên Film Studio Web; các công cụ video/duyệt của Film Studio chưa được cấp cho kết nối AI NEO này. Không nhầm trạng thái `approved` của take AI NEO với phê duyệt trên Film Studio.

## Giao thức và an toàn

Endpoint `/mcp` dùng JSON-RPC 2.0 qua HTTP POST và trả JSON, không dùng SSE. `GET /mcp` trả 405. Máy chủ kiểm tra header `Origin` nếu có, giới hạn body 64 KiB, kiểm tra quyền từng công ty và không ghi token/passcode vào log. Passcode được lưu dưới dạng scrypt có salt; token lưu dưới dạng SHA-256. Một yêu cầu phê duyệt chỉ dùng một lần và hết hạn sau 24 giờ. Năm lần nhập sai passcode khóa 15 phút. Dữ liệu SQLite và `var/videos/` cần được sao lưu và bảo vệ quyền đọc.

Tham chiếu giao thức: [MCP Streamable HTTP](https://modelcontextprotocol.io/specification/2025-06-18/basic/transports) và [MCP Tools](https://modelcontextprotocol.io/specification/2025-06-18/server/tools).
