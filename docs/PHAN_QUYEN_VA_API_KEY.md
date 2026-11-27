# API key model và phân quyền Admin/User

Đối chiếu mã nguồn ngày **18/11/2026**. Tài liệu mô tả cách ứng dụng đang hoạt động; không xác nhận các key hoặc biến môi trường đang được cấu hình trên production.

## 1. Mỗi user có phải tự nhập API key trả phí không?

**Có. Catalog model do admin tạo dùng chung; API key và trạng thái kích hoạt lưu riêng theo công ty. User phải dán key riêng cho model trả phí của mình.**

- Key nhập trên giao diện được lưu theo **kết nối model trong từng công ty**. Không có một ví API key duy nhất tự áp dụng cho mọi công ty của user.
- User A không được mở hoặc sửa model của công ty thuộc user B qua các chức năng quản lý công ty. Hệ thống kiểm tra chủ sở hữu và model phải thuộc đúng công ty.
- Cùng dùng tên model Gemini/Grok không có nghĩa là dùng chung key. Kết nối của A và B có thể gọi cùng model bằng hai key khác nhau.
- User không được chọn biến môi trường của server. Chỉ admin có thể cấu hình nguồn này cho kết nối thuộc công ty của admin. Mẫu catalog không tự điền tên biến chứa key server.
- Hai key khác nhau vẫn có thể thuộc cùng tài khoản/project thanh toán tại nhà cung cấp. Tách key trong ứng dụng không tự tạo tài khoản thanh toán riêng.
- Từng model cần key có link **Hướng dẫn đăng ký và lấy API key** do admin lưu trong catalog. URL phải dùng HTTPS; model Ollama nội bộ không cần key.

Khi nâng cấp, kết nối user chỉ dựa vào biến môi trường server sẽ bị tắt và bỏ tham chiếu biến; cần dán key riêng rồi bật lại. Nếu đã có key dán trực tiếp thì giữ key đó. Admin sửa catalog không xem hoặc thay key của công ty khác qua tính năng này.

## 2. Model và key thuộc cấp nào?

| Thành phần | Phạm vi hiện tại |
| --- | --- |
| Tài khoản đăng nhập | Một user có thể sở hữu nhiều công ty. |
| Catalog model | Danh sách toàn hệ thống, admin thêm/sửa/ẩn; không chứa credentials. |
| Kết nối model | Thuộc một công ty; lưu URL API, model ID, key hoặc tên biến môi trường, đơn giá và giới hạn đầu ra. |
| Model làm việc của phòng ban | Mỗi phòng chọn một kết nối model trong cùng công ty; nhân viên trong phòng dùng chung kết nối đó khi làm việc. |
| API key dán trực tiếp | Thuộc bản ghi kết nối model. Đổi key của bản ghi này ảnh hưởng các phòng đang dùng nó. |
| Key trong biến môi trường | Thuộc cấu hình tiến trình/container. Các kết nối chọn cùng biến trong cùng môi trường sẽ dùng chung giá trị. |
| Hạn mức worker/job | Thuộc chủ tài khoản và cộng trên tất cả công ty của người đó. |
| Quyền admin | Quyền của tài khoản đăng nhập; không phải chức vụ của nhân vật AI. |

Phó giám đốc, trưởng phòng, Vy, Sơn… là nhân vật trong công ty. Chức vụ của họ **không tự cấp quyền admin hệ thống** hoặc quyền đọc key của công ty khác.

## 3. Thứ tự chọn API key thực tế

Hàm `model_token()` xử lý theo thứ tự:

| Cấu hình kết nối model | Key được dùng |
| --- | --- |
| Có `api_key` được dán trực tiếp | Dùng key đó, ưu tiên hơn `secret_env`. |
| Không có key trực tiếp, có `secret_env` | Đọc giá trị biến môi trường có tên tương ứng. |
| Có `secret_env` nhưng biến không có giá trị | Báo thiếu cấu hình, không tự lấy key từ công ty khác. |
| Không có cả hai | Gọi không kèm key; phù hợp dịch vụ local không yêu cầu xác thực. API ngoài yêu cầu key sẽ từ chối. |

Key trực tiếp sai/hết quota **không khiến hàm này tự chuyển sang key môi trường**.

Mẫu catalog chỉ chứa metadata và giá. Thêm vào công ty tạo một kết nối riêng, mặc định tắt; model cần xác thực phải có key dán trực tiếp trước khi bật. Kể cả hai công ty cùng chủ user cũng không tự mượn key của nhau.

Chỉ admin sở hữu công ty được chọn **Dùng biến môi trường**. Tên biến phải có dạng `TEN_PROVIDER_API_KEY`; các nhóm `PAYOS_`, `NEO_`, `FILM_`, `TURNSTILE_`, `DISCORD_`, `AWS_` bị chặn. Key dán trực tiếp luôn được ưu tiên và không tự chuyển sang key khác khi hết quota.

### Cách user nhập và thay key riêng

1. Mở công ty của mình → **Model & nhân sự**.
2. Chọn model trong catalog admin, dán **API key** của mình và tích **Kích hoạt để sử dụng**.
3. Kiểm tra đơn giá, sau đó gán model đã bật cho phòng ban. Có thể tắt model và bật lại; lượt đã được nhận vẫn giữ snapshot cấu hình.
4. Để thay key: **Danh sách model → Cập nhật API key → Dán API key mới → Lưu API key**.

Trang công ty không còn biểu mẫu nhập URL/model ID tùy ý cho user. Các kết nối đã có vẫn hiển thị để người dùng quản lý và thay key; model mới được thêm qua catalog admin.

Thao tác thay key trực tiếp xóa liên kết `secret_env` của bản ghi đó. Các lượt gọi đọc cấu hình sau khi lưu dùng key mới; lượt đã lấy cấu hình hoặc đã gửi đi có thể vẫn dùng key cũ. Không cần restart khi thay key trên giao diện.

Chọn **Dùng biến môi trường** sẽ xóa key trực tiếp; chọn **Không dùng API key** xóa cả hai. Dán key mới rỗng sẽ báo lỗi và giữ cấu hình cũ. Nếu cùng một key được chép vào nhiều kết nối model, thay một kết nối không tự cập nhật các bản sao còn lại.

## 4. Admin và user khác nhau ở đâu?

| Chức năng | User | Admin |
| --- | --- | --- |
| Đăng nhập, tạo và quản lý công ty của mình | Có | Có |
| Tạo/sửa catalog model toàn hệ thống | Không | Có |
| Dán key, bật/tắt model trong công ty mình | Có | Có |
| Dùng biến môi trường API key của máy chủ | Không | Có, cho công ty của mình |
| Tạo công ty cho tài khoản khác | Không | Có, chọn chủ công ty khi tạo |
| Quản lý nhân viên, phòng ban, kế hoạch, model và key trong công ty mình | Có | Có |
| Mở/sửa công ty và key của người khác qua trang quản lý công ty | Không | Vẫn bị kiểm tra chủ sở hữu; không có quyền vượt kiểm tra này chỉ nhờ role admin |
| Tạo tài khoản user/admin | Không | Có, tại `/admin/users` |
| Đổi role, khóa/mở tài khoản | Không | Có; phải giữ ít nhất một admin hoạt động |
| Đặt hạn mức worker và job của tài khoản | Chỉ xem | Có thể cấu hình khi tạo tài khoản, tạo công ty hộ hoặc sửa hạn mức |
| Chịu hạn mức worker/job theo tài khoản | Có | Miễn hạn mức này khi tài khoản admin đang hoạt động |
| Giới hạn lượt thử trong kế hoạch phim | Theo hạn mức kế hoạch; tự tăng đến 10, cần thêm thì gửi yêu cầu | Không giới hạn lượt thử cho công ty do admin sở hữu |
| Duyệt yêu cầu xin thêm lượt thử | Không | Có, duyệt/từ chối và ghi chú |
| Xem thống kê token | Các công ty của mình, lọc ngày/tuần/tháng/tất cả | Có thể tổng hợp mọi user hoặc lọc từng user theo cùng các khoảng thời gian |
| Ngân sách dự án, điều kiện duyệt và đối soát lượt gọi chưa rõ kết quả | Vẫn áp dụng | Vẫn áp dụng |
| Quota, thanh toán và quyền API tại nhà cung cấp | Theo tài khoản/key của nhà cung cấp | Vẫn theo tài khoản/key của nhà cung cấp |

Admin có thể xem thông tin tài khoản, mức sử dụng tài nguyên, thống kê token và yêu cầu xin thêm lượt của các user. Điều đó không đồng nghĩa với việc được duyệt toàn bộ nội dung công ty hoặc sửa key của họ qua các trang công ty.

Các miễn hạn mức được xác định theo **role của chủ công ty**, kể cả khi worker chạy nền. Ví dụ: admin tạo công ty cho user B thì công ty đó vẫn chịu hạn mức của B.

Đăng ký công khai `/register` đang bị vô hiệu hóa. Với dữ liệu mới, ứng dụng tạo admin từ cấu hình khởi tạo hoặc tạo mật khẩu ngẫu nhiên. Với dữ liệu cũ chưa có admin, tài khoản đầu tiên được nâng quyền. Chi tiết khởi tạo nằm trong [README](../README.md#chạy-247-bằng-docker).

## 5. “Admin không giới hạn” nghĩa là gì?

### Worker và job

- User mới mặc định **4 worker / 2 job đồng thời**, cộng chung mọi công ty của user.
- Worker là chỗ xử lý AI/render/chat/đời sống, không phải số nhân viên 3D. Job là phần xử lý công việc trong tổng số worker đó.
- Admin đặt số nguyên từ **0 đến 256**, số job không vượt số worker. `2 worker / 0 job` chặn nhận job mới nhưng còn chỗ cho chat/đời sống; `0 / 0` chặn nhận lượt xử lý mới của user.
- Giảm hạn mức không hủy ngay các lượt đã chạy. Công việc tiếp theo đợi chỗ; chat có thể báo bận.
- Tài khoản admin bỏ qua giới hạn theo tài khoản, nhưng vẫn dùng chung tài nguyên máy chủ, nhóm worker và năng lực của API/Ollama.

### Lượt thử, token và tiền

- User tự tăng số lượt thử kế hoạch đến **10**. Admin có thể duyệt yêu cầu tăng cao hơn; cấp thêm lượt không tự gọi model.
- Admin được miễn số lượt thử, **không được miễn chi phí API**, giới hạn token của model hoặc hạn mức phía nhà cung cấp.
- Ngân sách dự án và việc đối soát lượt gọi không rõ kết quả vẫn có thể chặn công việc của admin.
- Số tiền trong báo cáo token là **ước tính từ usage và đơn giá lưu trong ứng dụng**, không phải hóa đơn cuối cùng của nhà cung cấp. Tách báo cáo theo user không tự chia tiền trong tài khoản API dùng chung.
- **Liem Coin** là tiền mô phỏng đời sống văn phòng, không thanh toán được hóa đơn Gemini/Grok/Film Studio.

## 6. Chat, NPC và model nội bộ có dùng chung không?

| Hoạt động | Nguồn model hiện tại |
| --- | --- |
| Công việc chuyên môn chạy qua model được gán | Kết nối model của phòng ban trong công ty đó; một số bước media dùng Film Studio riêng như bên dưới. |
| Chat với nhân viên và hội thoại đời sống | Mặc định Ollama nội bộ, theo `NEO_SOCIAL_BASE_URL` và `NEO_NPC_MODEL`. |
| Suy ngẫm/đời sống do `npc-worker` tạo | Ollama theo `NEO_NPC_URL` và `NEO_NPC_MODEL`. |
| Đổi model chat/NPC | Chỉ admin máy chủ đổi `NEO_NPC_MODEL` trong cấu hình triển khai; kết nối model của user không đổi tuyến Ollama. |

Ollama mặc định được các công ty dùng chung về hạ tầng. Token local được tách khỏi token API tính phí; máy chủ vẫn tốn tài nguyên vận hành. Dùng chung máy chạy model không làm thay đổi quyền sở hữu dữ liệu công ty trong ứng dụng.

Chuyển chat sang OpenRouter không tự lấy model trả phí đang gán cho phòng ban. Tuy nhiên, nếu các công ty cùng dùng biến `OPENROUTER_API_KEY`, quota của tài khoản OpenRouter đó có thể dùng chung.

## 7. Key ở Liêm’s Studio và kết nối Film Studio

**Phí ảnh qua ví credit:** user mua credit qua PayOS, 1 credit = 1 VND; admin cấu hình giá bán/tỷ giá và được tạo ảnh nội bộ không trừ ví. Đây là phí dịch vụ ảnh tại Liêm’s Studio, tách khỏi API key riêng và ví/quota ở Film Studio. Chi phí nhà cung cấp vẫn có thể phát sinh cho đơn vị vận hành kể cả khi admin được miễn credit. Xem [bảng giá và PayOS](BILLING_AND_PAYOS.md).

Đây là hai cấu hình riêng:

| Công việc | Nơi cấu hình/xác thực |
| --- | --- |
| Viết nội dung bằng Gemini/Grok… | Key của kết nối model trong công ty tại Liêm’s Studio. |
| Sơn tạo PNG bối cảnh/đạo cụ bằng Gemini | Kết nối model ảnh của phòng ban tại Liêm’s Studio. |
| Vy tạo ảnh nhân vật qua công cụ Film Studio | OAuth Film Studio của công ty và cấu hình provider ở phía Film Studio. |
| Chuẩn bị prompt nhân vật/kiểm tra ảnh bằng model quản lý | Dùng model text của nhân viên quản lý An trong cùng công ty; được ghi nhận vào ngân sách văn bản. |

Token OAuth Film Studio được lưu theo công ty và kiểm tra chủ sở hữu khi cấu hình. Dán Gemini key tại Liêm’s Studio không tự cấu hình key Seedream/BytePlus ở Film Studio.

Theo source Film Studio được đối chiếu, luồng tạo ảnh BytePlus ưu tiên key provider của user thực hiện job; nếu không có thì có thể dùng `BYTEPLUS_API_KEY` chung của server Film Studio. Vì vậy, bên đó cũng có trường hợp dùng chung key. Hành vi thực tế còn phụ thuộc phiên bản và cấu hình Film Studio đang triển khai.

Nếu nhiều công ty kết nối cùng tài khoản Film Studio, chúng có thể cùng sử dụng quota/credit của tài khoản đó. Quyền admin ở Liêm’s Studio không tự cấp quyền admin, quyền duyệt hay quota bên Film Studio. Xem thêm [kết nối Film Studio](PROJECT_AND_EXTERNAL_AI_MCP.md) và [đồng bộ kế hoạch/ảnh](FILM_PLAN_SYNC.md).

## 8. Key được lưu và hiển thị thế nào?

- Key dán trên giao diện được lưu trong trường `model_connections.api_key` của SQLite. **Hiện chưa có mã hóa riêng cho trường này ở tầng ứng dụng.**
- Ô nhập key dùng kiểu password, không điền lại key cũ; danh sách model chỉ thông báo đã lưu hoặc tên biến môi trường.
- Admin đăng nhập web vẫn bị ràng buộc chủ sở hữu khi mở model. Người có quyền đọc database, backup hoặc môi trường container ở cấp máy chủ có thể tiếp cận bí mật lưu ở đó.
- Vì vậy, **admin trong ứng dụng** và **người quản trị server/database** là hai phạm vi quyền khác nhau.

## 9. Cách vận hành để mỗi khách dùng API riêng

Với tính năng hiện có:

1. Cấp mỗi khách một tài khoản user và công ty riêng.
2. Khách dán key của tài khoản/project nhà cung cấp do họ quản lý vào từng kết nối model cần dùng; không chọn nguồn key môi trường dùng chung.
3. Dùng Ollama nội bộ cho đời sống/chat nếu muốn dùng chung tài nguyên mà không dùng key trả phí chung.
4. Nếu dùng Film Studio, kết nối tài khoản phù hợp và kiểm tra riêng key provider/quota bên Film Studio.
5. Admin đặt hạn mức worker/job và theo dõi báo cáo token theo user.

Bản cập nhật này đã chặn user cấu hình nguồn key môi trường máy chủ và không tự mượn key của công ty khác. Model catalog cần key sẽ không kích hoạt khi chưa dán key riêng. Model tự khai báo ngoài catalog có thể gọi không key cho dịch vụ không yêu cầu xác thực; không có cơ chế dùng key admin ngầm khi lời gọi thất bại.

## 10. Mã nguồn đối chiếu

| Nội dung | File |
| --- | --- |
| Chủ sở hữu công ty | [store/companies.py](../ai_neo/store/companies.py), hàm `_owned` |
| Lưu/cập nhật key theo công ty | [store/models.py](../ai_neo/store/models.py) |
| Chọn key trực tiếp hoặc môi trường | [workers/models.py](../ai_neo/workers/models.py), hàm `model_token` |
| Gán model cùng công ty cho phòng ban | [store/team.py](../ai_neo/store/team.py), hàm `set_department_model` |
| Quyền tài khoản và admin | [store/accounts.py](../ai_neo/store/accounts.py), [routes/accounts.py](../ai_neo/web/routes/accounts.py) |
| Tạo công ty cho user khác | [routes/companies.py](../ai_neo/web/routes/companies.py) |
| Hạn mức tài nguyên | [resource_limits.py](../ai_neo/resource_limits.py) |
| Lượt thử và ngân sách phim | [studio_pipeline/attempts.py](../ai_neo/studio_pipeline/attempts.py), [requests.py](../ai_neo/studio_pipeline/requests.py) |
| Thống kê theo user | [store/usage.py](../ai_neo/store/usage.py) |
| Model trò chuyện và NPC | [office_economy/chat.py](../ai_neo/office_economy/chat.py), [workers/npc.py](../ai_neo/workers/npc.py) |
| Kết nối OAuth Film Studio | [store/film_connection.py](../ai_neo/store/film_connection.py) |
| Giao diện cập nhật key | [views/model_settings.py](../ai_neo/views/model_settings.py), [views/settings.py](../ai_neo/views/settings.py) |

Phần key BytePlus phía Film Studio được đối chiếu trong repo riêng tại `apps/api/src/ai-studio.service.ts` và `apps/ai-worker/src/ai-studio-jobs.ts`.
