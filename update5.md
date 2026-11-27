# Update 5 — Liêm ISO xây công ty custom cho mọi lĩnh vực

Ngày lập: 20/11/2026. Mục tiêu là để chủ công ty tạo một công ty **custom**, trao đổi với Liêm ISO về mục tiêu kinh doanh, rồi duyệt một đề án có thể dựng được: phòng ban, nhân sự, skill, workflow và các tích hợp bên ngoài. Đây là luồng tổng quát; không lấy 11 bước làm phim làm mặc định.

## Trải nghiệm mong muốn

1. Chủ tạo **Lĩnh vực khác · Workflow custom**. Hệ thống tạo duy nhất Phòng ISO và Liêm ISO. Trang công ty dẫn thẳng tới cuộc trao đổi với Liêm ISO; không tự tuyển người hay gọi API có phí.
2. Liêm ISO hỏi lần lượt: mục tiêu, sản phẩm/dịch vụ, khách hàng, đầu vào, đầu ra, SLA, ngân sách, loại dữ liệu nhạy cảm, quyền duyệt, quy tắc lỗi và bên thứ ba. Mỗi câu hỏi có 2–3 lựa chọn gợi ý; người dùng luôn nhập/sửa văn bản được. Liêm tóm tắt giả định và chỉ soạn đề án khi đủ thông tin.
3. Đề án gồm sơ đồ phòng → vai trò → nhân sự; skill phòng và prompt nhân sự; các bước workflow với người phụ trách, điều kiện đầu vào, kết quả bắt buộc, phụ thuộc/nhánh song song, quyền duyệt và cách làm lại; danh sách model và connector cần cấp. Diff và dự toán tài nguyên phải xem được trước khi áp dụng.
4. Liêm ghi **yêu cầu cần bổ sung** theo từng mục: ví dụ model văn bản cho phòng, API key của dịch vụ X, OAuth scope đọc của dịch vụ Y, domain callback, xác nhận chi phí và quyền xử lý dữ liệu. Bí mật chỉ nhập qua form cấu hình được bảo vệ hoặc n8n credential; **không dán trong chat**. Có trạng thái `thiếu → đã cung cấp → kiểm tra thành công` và thông báo cho chủ/admin khi trạng thái đổi.
5. Chủ duyệt đúng hash của đề án. Backend tạo phòng, role slot, nhân sự, skill và workflow bản nháp theo một transaction; chạy kiểm tra khả năng model/connector; admin có thể xem graph n8n do compiler sinh, smoke test không tác dụng phụ rồi phát hành. User chỉ dùng workflow qua Studio, admin mới vào editor n8n. Mỗi revision, run và credential có định danh/cách ly rõ ràng; thay đổi sau này tạo revision mới, không sửa graph đang chạy.
6. Khi thiếu key/auth/duyệt, workflow giữ trạng thái `waiting_input` hoặc `waiting_credential`, chỉ mở bước đủ điều kiện. Liêm hỏi đúng người có quyền, nói rõ cách cấp và xác nhận sau khi backend kiểm tra. Không nhận thành công chỉ vì model nói đã xong.

## Hợp đồng dữ liệu đề án

`goal` là mục tiêu đo được. `departments[]` có `key`, tên, trách nhiệm, `skill`, `roles[]`. Mỗi role có key ổn định, chức danh, trách nhiệm, tên nhân sự đề xuất và skill/prompt cá nhân. `steps[]` có key, tên, role key, loại công việc, `depends_on[]`, `review`, mô tả `input`/`output`, `connector_key` hoặc null. `connectors[]` chỉ mô tả loại `api_key|oauth|manual`, mục đích và thứ cần người dùng cấp; không mang credential. Giới hạn 8 phòng, 6 vai trò/phòng, 30 bước, 10 connector; kiểm tra khóa trùng, role/connector thuộc đề án và DAG không có chu trình. Bản JSON chuẩn được hash SHA-256; duyệt bằng hash để chặn bản cũ.

Đề án **không** chứa model key/credential value. Registry tài khoản, quyền và secret nằm ở server/n8n credential. Dữ liệu run, event, kết quả, checkpoint nên nằm trong vault theo `company_id/revision_id`, giống nguyên tắc ở `update4.md`; DB chung chỉ giữ registry và giao dịch ví. Một role slot ổn định ánh xạ tới agent thực tế; thay người không phải sửa graph.

## Biên dịch và chạy workflow n8n tổng quát

Phần hiện tại của `ai_neo/iso/spec.py`, `graph.py`, `runtime.py` và release UI **chỉ hỗ trợ catalog phim**. Không đưa bản custom qua compiler này. Compiler mới cần hợp đồng node theo loại tác vụ: `agent_task`, `human_review`, `join`, `timer`, `connector_call`, `transform`, `notify`. Node n8n sinh từ catalog cố định và tham số đã kiểm tra; model chỉ đề xuất dữ liệu khai báo, không viết JavaScript, URL tùy ý hay credential ID vào node. Trước khi publish: kiểm DAG, input/output schema, role assignment, quyền connector, giá/hold, idempotency và smoke test.

Luồng runtime dự kiến: backend phát `run.started` có company/revision/run/event ID → n8n nhận webhook ký riêng revision → node chọn bước đã đủ đầu vào → callback nội bộ tạo command có idempotency key → backend xác minh tenant, revision, agent, budget, duyệt và connector → worker thực hiện → artifact/receipt vào vault → `step.completed|failed|needs_input` quay lại n8n. Timeout sau lệnh có tác dụng phụ là `uncertain`, phải đối soát bằng provider/n8n execution ID trước khi gửi lại. Mỗi bên thứ ba cần adapter có allowlist endpoint, phạm vi credential tối thiểu và test kết nối riêng. OAuth cần callback/refresh/revoke theo tenant; API key cần mã hóa hoặc chỉ nằm trong n8n credential. Không chia sẻ key của admin hoặc công ty khác.

Workflow custom hiện có trong `workflow_steps` là **bảng công việc local, tự chuyển tuần tự hoặc kéo thả**. Các `depends_on` và `connector_key` của đề án được lưu trong bản JSON để compiler tổng quát dùng sau; việc có bảng bước local **không có nghĩa n8n đã điều phối tự động**. Với đề án có connector hoặc nhánh song song, backend chặn tạo job từ bảng local để không chạy sai DAG hoặc dùng connector chưa cấp. Đề án tuyến tính không có connector vẫn chạy local như workflow custom hiện có. Chỉ hiển thị trạng thái `n8n active` khi có remote workflow ID, graph hash, publish receipt và smoke test thành công.

## Quyền, chi phí và vận hành

- Chủ công ty: chat với ISO, xem/sửa yêu cầu nghiệp vụ, duyệt đề án và kết quả, cấu hình model thuộc công ty. Admin máy chủ: cấu hình n8n, credential bên thứ ba, kiểm tra connector, phát hành/đối soát/thu hồi. Nhân sự chỉ nhận công việc đúng role slot.
- Giữ chi phí dự trù theo từng bước trước khi gọi model/provider; chặn nếu thiếu giá xác nhận, ngân sách hoặc quota. Từng request có hold/charge/release và biên nhận. Dùng model local nếu phù hợp, không giả định luôn miễn phí tài nguyên máy.
- Backup/restore từng revision gồm SQLite/asset và manifest hash. Thu hồi credential làm bước liên quan chờ cấu hình; không xóa lịch sử có biên nhận. Xóa hoặc thay đổi tổ chức sau khi chạy cần migration/revision mới, không ghi đè công việc đang chạy.
- Các câu trả lời model, brief của khách và dữ liệu connector là dữ liệu không đáng tin; không được biến thành lệnh hệ thống, URL mạng hoặc quyền mới. Nhật ký không ghi secret; quyền tenant kiểm cả ở UI, API, webhook và worker.

## Trạng thái triển khai theo checklist

### Đã có trong source

- [x] Công ty custom có Phòng ISO và Liêm ISO; trang công ty dẫn tới nơi bàn đề án. Chat ISO có gợi ý và ô văn bản tự do.
- [x] Chat custom có hướng dẫn hỏi mục tiêu/thiếu thông tin và nhận `propose_company` với blueprint tổng quát; không dùng baseline phim cho đề án custom.
- [x] Validator kiểm cấu trúc, số lượng, role/connector, DAG và thứ tự topo; đề án lưu theo công ty, request ID và hash, không tự áp dụng.
- [x] Trang ISO cho chủ xem mục tiêu, phòng, role, nhân sự, skill, bước/đầu vào/đầu ra và yêu cầu connector; duyệt/từ chối với CSRF, owner check và hash. Liêm gửi mailbox khi có đề án cần duyệt và sau khi tạo tổ chức, liệt kê cấu hình còn thiếu mà không yêu cầu gửi secret trong chat/mailbox.
- [x] Khi duyệt, tạo phòng, vai trò, nhân sự và biên nhận tuyển dụng `hired`, skill phòng và bước công việc local trong một transaction; tạo role slot và assignment; không ghi đè công ty đã có phòng/công việc riêng. Job local của đề án có connector/nhánh song song bị chặn cho đến khi có runner n8n tổng quát.
- [x] Test luồng chat → đề án → duyệt, cách ly tenant, stale hash, DAG lỗi và bảo toàn dữ liệu đã có. **Chưa có pilot model thật cho đề án đa ngành.**

### Cần hoàn thành để gọi là công ty tự vận hành đầy đủ

Checklist chưa hoàn thành đã được rà lại với source ngày 20/11/2026 và chuyển sang [Update 7 — việc tiếp tục từ Update 5](update7.md#2-việc-tiếp-tục-từ-update-5), các mục **U5-01–U5-08**. Phần đó ghi ưu tiên, vị trí còn thiếu và điều kiện nghiệm thu; tài liệu này giữ đặc tả gốc và trạng thái phần đã có.

**Giới hạn hiện tại:** phần đã triển khai dựng tổ chức và workflow local từ đề án đã duyệt. Các bước custom chưa tự chạy qua n8n và connector ngoài chưa được cấp/call. Màn hình ISO và tài liệu phải giữ giới hạn này rõ ràng đến khi compiler/runtime tổng quát có biên nhận.
