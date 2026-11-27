# Update 2 — Liêm ISO quản lý quy trình công ty qua n8n

**Ngày cập nhật:** 19/11/2026
**Phạm vi:** Đặc tả triển khai và pilot Liêm Studio. Ví dụ pilot dùng dữ liệu giả lập.
**Mục tiêu:** Mỗi công ty có một quy trình riêng. Chủ công ty trao đổi với Liêm ISO để thiết kế, thử, thay đổi và xuất hướng dẫn cho từng phòng ban, vị trí và nhân viên.

## 1. Điểm xuất phát và quyết định kiến trúc

| Hệ thống hiện tại theo tài liệu | Hướng triển khai Update 2 |
| --- | --- |
| AI NEO chạy Python, SQLite, các worker và Mailbox. Công ty phim dùng Liêm Movie với sáu phòng sản xuất, 11 chuyên viên. Công ty khác có workflow custom. | Giữ Python làm nơi quản lý tài khoản, tổ chức, công việc, phê duyệt, tài liệu và ví. Bổ sung Node.js/TypeScript cho agent và phát hành workflow. Phòng ISO là phòng hệ thống thứ bảy trong mẫu phim, ngoài sáu phòng sản xuất. |
| n8n local **2.48.4** đã chạy cùng Compose. Admin cấp/publish bản sao từ `studio-jobs-master.json`, webhook đọc 13 công việc trên dữ liệu local. Bản sao hiện gắn `agent_id`, có giới hạn đọc, biên nhận và trạng thái `uncertain`. | Kế thừa mô hình cấp bản sao, token theo công ty và biên nhận. Chuyển điều phối từ nhân viên cụ thể sang vị trí. Lượt ghi hoặc có phí phải truy vết và đối soát được trước khi bật. |
| Studio có MCP `/mcp` và Film Studio có MCP riêng. Tài liệu n8n cấu hình `N8N_STUDIO_MCP_URL=http://web:8000/mcp`. | Giữ đường kết nối này cho các bản sao đọc hiện tại. MCP Liêm ISO là endpoint mới trong Node.js, nội bộ, scope riêng. Các bước Film Studio vẫn đi qua adapter Python, OAuth, kiểm quyền và ngân sách hiện có. |
| Ví credit dùng PayOS để nạp. Skill phòng ban đã có history, giới hạn đầu vào và guardrail. | Dùng lại ví với mã dịch vụ riêng và cơ chế giữ/thu/nhả. Skill ISO có bản phát hành toàn hệ thống do admin quản lý, tách dữ liệu nghiệp vụ từng công ty. |

**Một công ty, một quy trình đang áp dụng.** Mỗi công ty có một `workflow_id` nghiệp vụ ổn định, một con trỏ `active_revision_id` và lịch sử revision. n8n có thể có bản pilot hoặc bản triển khai ứng viên trong lúc thử và chuyển phiên bản. Dispatcher chỉ gửi công việc sản xuất đến revision được chỉ định. Khi chuyển từ runner cũ sang n8n, dùng `execution_owner=legacy|n8n` để một biến cố nghiệp vụ chỉ có một runner điều phối. n8n gọi worker hiện hữu để thực hiện nội dung, Python tiếp tục sở hữu kết quả và trạng thái. MVP chạy pilot riêng, chưa đổi runner của dữ liệu sản xuất.

```mermaid
flowchart LR
    U["Chủ công ty / admin"] --> P["AI NEO · Python"]
    P <-->|"Lệnh và biên nhận"| N["Liêm ISO · Node.js / MCP"]
    N -->|"REST quản trị"| W["n8n theo công ty"]
    P -->|"Sự kiện có revision"| W
    W -->|"Giao bước / ghi biên nhận"| P
    W -->|"Credential theo công ty"| C["Jira, Discord, Email, GitHub"]
```

Tiến trình Node.js dùng API Store nội bộ có service identity và timeout. SQLite chỉ do Python truy cập. Trong Node.js, UI chat và MCP dùng cùng lớp nghiệp vụ, schema và policy. Chạy MCP Streamable HTTP qua SDK TypeScript được khóa phiên bản. Có thể đặt `http://liem-iso:8080/mcp` trong mạng Compose. n8n callback đến API thực thi Python, mọi hành động mang ID công ty, revision, run và quyền của dịch vụ. Node.js gọi n8n API bằng adapter cố định, xác thực `X-N8N-API-KEY`. Pilot 2.48.4 cần contract test cho create/update, publish/unpublish, readback và execution trước khi tự động hóa; dùng thao tác publish/unpublish đúng hợp đồng API của image đã pin. [MCP TypeScript SDK](https://ts.sdk.modelcontextprotocol.io/v2/) · [n8n API](https://docs.n8n.io/api/) · [Workflow publishing](https://support.n8n.io/article/understanding-workflow-publishing-in-n-8-n-2-0).

**Giấy phép trước khi mở cho khách trả phí.** Giai đoạn đầu là pilot nội bộ. Tính năng khách tự cấu hình logic qua Liêm ISO cần xác nhận điều khoản thương mại với n8n trước rollout, kể cả editor chỉ dành cho admin. Nếu mở editor trong sản phẩm, đánh giá thêm OEM và cách ly. [n8n Help Center](https://support.n8n.io/article/can-i-use-your-license-for-my-use-case) · [n8n OEM](https://n8n.io/oem/).

## 2. Phòng ISO và agent Liêm ISO

- Provision phòng bằng `system_key=iso`, vị trí `iso.workflow_manager`, agent `system_key=liem_iso` và tên hiển thị **Liêm ISO**. Ràng buộc duy nhất theo công ty cho mỗi khóa. Cùng giao dịch khi tạo công ty. Backfill toàn bộ công ty cũ qua migration chạy lặp được. Nếu có phòng do user đặt tên ISO, giữ phòng đó và xử lý trùng tên hiển thị mà không chiếm ID cũ.
- Chặn sa thải, xóa, lưu trữ, đổi khóa, chuyển phòng hoặc gán người khác vào vị trí hệ thống tại Store/API và các lệnh xóa hàng loạt. Ẩn hành động tương ứng trong UI. Cả admin dùng các route nhân sự thông thường cũng chịu ràng buộc này. Khi công ty bị khóa, khóa nhận thao tác mới theo quyền công ty.
- Agent tiếp nhận yêu cầu, hỏi rõ bước/đầu vào/đầu ra, đề xuất mapping phòng và vị trí, cổng duyệt, kết nối và SLA. Agent giải thích quy trình, hiển thị diff, báo giá, phối hợp bảo trì và xuất HTML/ảnh infographic từ revision đã chọn. Chat ngoài nghiệp vụ n8n thì hướng người dùng đến phòng chuyên trách. Agent xử lý các yêu cầu kiểu “thêm duyệt trước khi Quay” trong phạm vi workflow, còn kịch bản và render tiếp tục ở quy trình sản xuất hiện có.
- Skill nền do admin phát hành, có bản nháp, lịch sử, diff, người duyệt và rollback. Dùng framework skill hiện có cho trình soạn/lịch sử, đặt quyền ghi riêng cho ISO. Tắt tự cập nhật từ phó giám đốc đối với skill này. Prompt ISO có phần phạm vi, câu hỏi thu thập, rubric rủi ro, hợp đồng đầu ra và mẫu bàn giao. Quyền duyệt, phát hành, thao tác ví, plugin và credential được cấp bởi server.
- Giao diện **Phòng ISO** có Chat, Quy trình đang chạy, Đề xuất, Lịch bảo trì, Lượt chạy, Tài liệu và Kết nối. Admin có hàng đợi **Duyệt ISO** và trang quản lý phiên bản skill. Dùng Mailbox/SSE hiện tại, và trả `202` cho lượt chat/biên dịch chạy nền. Discord/email chỉ là thông báo có link về trang đăng nhập.

## 3. Mô hình dữ liệu và ánh xạ nhân sự

Các bảng dưới đây là tên đề xuất. Tạo qua migration theo quy ước `ai_neo/store/` và `ai_neo/schema.sql`. Mọi truy vấn lấy theo công ty từ session hoặc service identity đã xác thực. Dùng khóa ngoại có `company_id` cho tham chiếu chéo bảng khi phù hợp.

| Bản ghi | Trường và ràng buộc quan trọng |
| --- | --- |
| `company_workflows` | `company_id UNIQUE, workflow_id, execution_owner, active_revision_id, admission_state, row_version`. |
| `workflow_revisions` | `company_id, workflow_id, revision_no, base_revision_id, spec_json, spec_hash, n8n_definition_hash, prompt_snapshot_ref, skill_version_id, policy_version_id, connector_catalog_version, compiler_version, created_by`. Bản đã duyệt bất biến. |
| `workflow_deployments` | `revision_id, instance_id, n8n_workflow_id, published_version_id, webhook_route_ref, state, readback_hash`. Duy nhất theo cặp instance + n8n workflow. Giữ định danh phiên bản đã publish nếu bản cài hỗ trợ. |
| `workflow_change_requests` | `company_id, base_revision_id, draft_revision_id, actor_id, state, impact, risk, decision, decision_reason, quote_id, maintenance_window_id, deploy_attempt_id`. Một đợt phát hành đồng thời cho mỗi công ty. |
| `workflow_role_slots` | `company_id, role_slot_id, department_id, stable_role_key, capability_required, fallback_slot_id`. Mỗi vị trí có lịch sử phân công người phụ trách, người dự phòng, hiệu lực và năng lực đã xác thực. |
| `workflow_runs`, `workflow_step_runs` | Mỗi run giữ revision gốc. Bước giữ `department_id, role_slot_id, assignee_id_at_claim, attempt, external_receipt_id, status`. Có inbox sự kiện chống trùng và outbox giao việc/thông báo. |
| `workflow_connections` | Công ty, nhà cung cấp, phạm vi tài nguyên, tập hành động, mã credential n8n hoặc tham chiếu vault, môi trường, thời hạn, trạng thái. |
| `iso_skill_versions`, `iso_review_cases` | Skill admin phát hành và vụ việc duyệt, lưu căn cứ, nhãn rủi ro, quyết định, ghi chú và phiên bản quy tắc. Dữ liệu chia theo phạm vi. |
| `workflow_artifacts` | `revision_id, content_hash, type, audience_department_id, audience_role_slot_id, object_ref`. API kiểm quyền khi xem/tải. |
| `iso_quotes`, `iso_charge_refs` | Báo giá theo revision/hash và chủ công ty, giá, hạn dùng, trạng thái, khóa giữ/thu/nhả trong ledger hiện có. |

**Vị trí là khóa phân công.** Một bước tham chiếu `department_id + role_slot_id` trong cùng công ty. Tên nhân viên, Discord User ID và địa chỉ email không được đóng cứng trong graph. Dùng role ID Liêm Movie hoặc vai trò custom hiện hữu nếu đủ ổn định, thêm bảng slot/assignment khi nhiều nhân sự cùng vai trò hoặc cần điều phối theo ca.

1. Khi worker nhận bước, Store kiểm tra vị trí, người đang phụ trách, trạng thái công ty, năng lực và sức tải rồi ghi lease + snapshot phân công trong một giao dịch. Có thể dùng người dự phòng đã được cấu hình. Nếu vị trí trống, ghi `waiting_assignment` và gửi Mailbox cho phòng/chủ công ty.
2. Việc chờ phân công được giao lại khi có người mới. Việc đang chạy sử dụng snapshot để đối soát. Nếu người thực hiện ngừng hoạt động, thu hồi quyền ghi mới, xác định an toàn để hoàn tất hoặc chuyển giao tại checkpoint. Biên nhận đã phát sinh tiếp tục cập nhật lịch sử. Không mở lại lệnh ngoài chưa rõ kết quả.
3. Đổi nhân viên/đổi tên phòng chỉ cập nhật roster và thẻ hiển thị, không cần phát hành graph. Xóa vị trí/phòng đang được workflow tham chiếu cần đề xuất thay mapping. Nếu kết nối ngoài thuộc tài khoản cá nhân của người nghỉ, trạng thái là `waiting_connection` tới khi kết nối được cấp lại.
4. Migration bản sao cũ bổ sung định danh vị trí từ `agent_id` nếu ánh xạ duy nhất. Mục không rõ để admin xác nhận. Giữ biên nhận, ID n8n, revisions cũ và nút đọc công việc. Không cấp quyền ghi cho credential legacy. Pilot đặt ở công ty test/clone Liêm Studio riêng hoặc sandbox cách ly trước khi cấp workflow sản xuất.

## 4. Chat, workflow spec và bộ nhớ quy trình

| Bước | Thao tác | Đầu ra cho người dùng |
| --- | --- | --- |
| 1. Tiếp nhận | Xác định công ty, mục tiêu, trigger, phòng/vị trí, người duyệt, quy tắc chuyển bước, hệ thống ngoài, dữ liệu, SLA và ngân sách. Hỏi theo phần cần làm rõ. | Bản tóm tắt có thể xác nhận và ví dụ đầu vào/đầu ra. |
| 2. Soạn bản nháp | Liêm ISO tải snapshot đã duyệt và yêu cầu mới. Model trả patch có schema cho graph, mapping, quy tắc duyệt, kết nối và xử lý lỗi. Compiler dùng mẫu node có phiên bản. | Diff dạng tiếng Việt, bước/phòng chịu ảnh hưởng, phương án nâng cấp và chạy thử. |
| 3. Thẩm định | Kiểm vòng lặp, bước mồ côi, điểm kết thúc, max fan-out/retry, điều kiện rẽ nhánh, quyền duyệt, vị trí, credential, dữ liệu gửi ngoài, phí và ảnh hưởng công việc dở dang. | Kết luận có lý do và bằng chứng, yêu cầu chỉnh sửa hoặc chờ duyệt. |
| 4. Thử và xác nhận | Mô phỏng trường hợp chuẩn, từ chối, thiếu nhân sự và lỗi connector. Chủ công ty xác nhận diff, hash, giá và lịch. | Biên bản kiểm thử, báo giá và nút thực hiện khi đủ điều kiện. |
| 5. Phát hành | Chạy quy trình bảo trì ở mục 7. | Thông báo hoạt động trở lại, phiên bản áp dụng, HTML và infographic. |

**Bộ nhớ sửa tiếp.** Lưu hai lớp cho mỗi revision: `spec_json` là đặc tả chuẩn hóa để compile và đối chiếu, `prompt_snapshot` là lời nhắc nghiệp vụ tóm tắt trigger, mục tiêu, bước, phòng/vị trí, đầu vào/ra, quy tắc duyệt, ngoại lệ, SLA và những quyết định đã chốt. Gắn nguồn chat/mail đã xác nhận, `base_revision_id`, `spec_hash`, phiên bản skill/model và thông tin người xác nhận. Lưu yêu cầu mới riêng khỏi snapshot đã publish. Lần sau Liêm ISO đọc snapshot và spec trong Studio, đủ để sửa mà khỏi phân tích lại graph n8n. Trước khi phát hành, adapter đọc lại version/hash để phát hiện admin chỉnh trực tiếp; nếu lệch, chặn ghi đè và đưa vào đối soát/import diff thành revision mới. So sánh hash graph chuẩn hóa đã loại metadata biến động của n8n.

Ví dụ snapshot cho pilot:

> Mỗi brief phim đi từ Sản xuất đến Kịch bản. Sau khi Minh bàn giao cốt truyện, Linh, Vy và Sơn có thể làm song song. Khôi chỉ bắt đầu sau khi Linh gửi kịch bản tập. Mai chờ shotlist và cả hai bộ asset. Chủ công ty duyệt gói prompt đúng revision trước bước Quay. Sau take, Thảo và Nam bàn giao cho Quân để QC và chuẩn bị render. Mọi bước giao vào vị trí. Công ty test dùng connector giả, dừng nhận công việc mới khi ISO bảo trì.

Áp dụng guardrail tài liệu hiện có vào cả Node.js: đo UTF-8 `system + prompt`, mặc định 79.000 byte, trần cứng 256.000 byte, phiên cho phép gắn hash/model/revision, skill tối đa 12.000 ký tự. Chia dữ liệu theo bước, thoát nội dung, không đưa key/token hoặc toàn bộ email/issue vào prompt. Đầu ra model chỉ là đề xuất có schema, không được đưa thẳng vào node `Code`, URL, credential hoặc biểu thức thực thi.

## 5. Chính sách, quyền và hàng đợi admin

| Kết quả | Điều kiện | Hành động |
| --- | --- | --- |
| `eligible` | Mapping nội bộ hợp lệ, không mở rộng quyền/kênh dữ liệu, rủi ro và chi phí trong chính sách. | Cho phép thử, xem diff và xác nhận. |
| `admin_review_required` | Connector/quyền mới, gửi dữ liệu ra ngoài, tăng fan-out/chi phí đáng kể, ảnh hưởng việc đang chạy, thiếu căn cứ hoặc model nghi ngờ. | Tạo hồ sơ và thông báo admin. Chặn phát hành. |
| `blocked` | Xóa/vô hiệu phòng ISO, vượt quyền tenant, credential sai công ty, yêu cầu chạy mã tùy ý, vô hiệu phê duyệt bắt buộc hoặc vượt giới hạn cứng. | Chặn và ghi lý do. Admin có thể đề xuất bản sửa hợp lệ để chạy kiểm tra lại. |

Python/Node kiểm chính sách có phiên bản trước khi tạo báo giá và trước khi phát hành. Xét quy tắc tạo công ty, loại workflow, danh mục kết nối, phạm vi người nhận, giới hạn công suất, bảo mật, phí và các cổng phê duyệt. Agent giải thích các điểm cần xem xét, backend đưa ra quyết định chặn thực thi. Tập quyền MCP hẹp theo công ty.

- Chủ công ty chat, xác nhận spec/diff, kết nối bằng credential có quyền, xem tài liệu, thanh toán và xác nhận triển khai. Nhân sự xem bước và tài liệu được phân quyền. Tài khoản admin duyệt hồ sơ ISO tại route quản trị riêng và chỉ nhận dữ liệu tối thiểu cần cho quyết định.
- Phiếu admin có yêu cầu đã lược dữ liệu nhạy cảm, hash bản nháp, diff, policy, phòng bị tác động, đối tượng ngoài, giá và phương án an toàn. Ba hành động **Duyệt**, **Chỉnh lại đề xuất**, **Hủy có lý do**. Mọi quyết định gắn hash bản nháp, base revision, policy và actor. Bản chỉnh tạo revision ứng viên mới, chạy lại kiểm tra, xin lại xác nhận của chủ công ty và báo giá nếu thay đổi phạm vi.
- Sau quyết định, lưu vụ việc có mã lý do, mẫu nhận diện, biện pháp và trường hợp kiểm thử. Liêm ISO tạo **đề xuất bổ sung skill** đã lược thông tin khách hàng. Admin xem diff rồi phát hành skill version mới. Rule bảo mật cần thay ở policy thực thi tương ứng, kèm kiểm thử. Lượt đang xử lý lưu version skill đã dùng và revalidate theo policy hiện hành trước lệnh ghi.
- MCP có thể tạo yêu cầu nháp hoặc trả URL xác nhận. Người có quyền xác nhận trong Studio với session/CSRF và passcode khi tuyến hiện tại yêu cầu. Duyệt ISO chỉ phê duyệt thay đổi quy trình, từng công việc kịch bản/asset/take vẫn theo quyền hiện hữu. Tài liệu Film Studio cho biết scope `film:review` dành cho kết nối Liêm Studio được cấp đúng quyền; phát hiện tool qua `tools/list`.

## 6. Phí sửa quy trình và miễn phí admin

Đề xuất phạm vi tính phí: chat làm rõ, xem diff, mô phỏng, xuất lại tài liệu của revision hiện hành và pilot nội bộ có phí ISO bằng 0. **User mua riêng lượt thay đổi quy trình**, tính theo báo giá do admin cấu hình cho `iso_workflow_create` hoặc `iso_workflow_change`. Phí workflow media/connector, nếu có, tuân theo ngân sách và điều khoản riêng. Kế thừa `1 credit = 1 VND`, ví `/account/credits`, nạp PayOS và ledger hiện có. Giá cụ thể do admin đặt, không đưa giá giả định thành giá hệ thống.

| Sự kiện | Ledger |
| --- | --- |
| Chủ công ty xác nhận giá và phạm vi | `reserve` theo `change_request_id + quote_revision`, cùng giao dịch ghi xác nhận. Kiểm số dư khả dụng. |
| Publish đã xác nhận, smoke test đạt, tài liệu sẵn sàng | Trong giao dịch cuối: chuyển active revision, `capture` đúng một lần và ghi outbox thông báo. |
| Hủy, bị từ chối, báo giá hết hạn trước khi bắt đầu hoặc rollback đã đối soát | `release` giữ chỗ đúng một lần. Phục hồi do lỗi của cùng đợt phát hành miễn phí. |
| Kết quả n8n chưa xác định | Giữ `uncertain`, theo dõi hạn đối soát, giữ chỗ đến khi xác minh hoặc admin ra quyết định có lý do. |
| Công ty do tài khoản admin đang hoạt động sở hữu | Giá ISO bằng 0, ghi biên nhận `admin_waived`. Giới hạn hệ thống và phí nhà cung cấp vẫn áp dụng. |

Đề xuất dùng **role chủ công ty** để tránh admin duyệt hộ vô tình miễn phí của khách. Chụp chính sách tại thời điểm xác nhận, kiểm lại khi thay chủ hoặc đổi quyền trước phát hành, tạo báo giá mới nếu thay đổi bên chịu phí. Mọi nhấp lặp/retry dùng khóa duy nhất. Báo giá mới phải được xác nhận nếu hash, phạm vi hoặc giá đổi. Khoản mua tách khỏi Liem Coin và thanh toán media.

## 7. Tạm dừng, thay phiên bản và khôi phục

```mermaid
stateDiagram-v2
    [*] --> Nhap
    Nhap --> ChoDuyet
    ChoDuyet --> DaHenLich
    ChoDuyet --> Huy
    DaHenLich --> DangTamDung
    DangTamDung --> DangKiemThu
    DangKiemThu --> DaApDung
    DangKiemThu --> DoiSoat
    DoiSoat --> DaApDung
    DoiSoat --> KhoiPhuc
    DangKiemThu --> KhoiPhuc
```

1. **Chuẩn bị.** Biên dịch revision ứng viên, tạo tài liệu nháp, thử staging và kiểm diff. Giữ bản triển khai cũ để khôi phục. Snapshot cấu hình, mapping và checksum. Owner xác nhận lịch, các phòng bị ảnh hưởng và kế hoạch với việc dở. Chốt lock phát hành có lease/fencing token, so sánh base revision để hai yêu cầu không ghi đè nhau.
2. **Thông báo và chặn nhận việc.** Ghi `admission_state=draining` và outbox Mailbox trong cùng giao dịch. Gửi tới mọi phòng trong đồ thị bị ảnh hưởng và chủ công ty, gồm giờ bắt đầu, việc đang chạy, ETA và link. Với sửa graph chung, dừng nhận run mới của cả workflow. Event đến trong lúc dừng đi vào hàng đợi bền, giữ khóa chống trùng. Worker Python, scheduler, webhook công khai và đường thủ công đều kiểm gate.
3. **Đợi có điểm an toàn.** Dừng cấp lease cho bước bị ảnh hưởng, cho bước đang chạy tới checkpoint. Chờ thao tác ngoài đã gửi và biên nhận. Các tác vụ chờ duyệt vẫn gắn revision gốc. Nếu không drain được trước hạn, hiển thị blocker, giữ hoặc hủy lịch theo quyết định owner/admin. Khi chuyển bản, run cũ mặc định tiếp tục với revision cũ sau mở lại. Chỉ migrate run dở nếu có mapping đầu vào/ra + checkpoint và kiểm duyệt tương ứng.
4. **Phát hành và thử.** Tạo/publish bản ứng viên qua adapter, chỉ cho probe chạy qua cổng admin với fixture và chặn ghi ra ngoài. Đối chiếu readback/hash, revision, schema, callback, routing và credential scope. n8n có thể đã publish ứng viên trong lúc Studio chưa chuyển con trỏ; route sản xuất vẫn đóng. Chỉ mở khi đủ biên nhận, tài liệu chính thức đã tạo và giao dịch cuối ghi đúng revision, ledger, outbox.
5. **Tiếp tục.** Mở nhận việc, replay event theo thứ tự phù hợp với từng run bằng khóa cũ, thông báo phòng/nhân viên cùng link HTML/ảnh. Outbox gửi lại thông báo theo khóa `change_id + event_type + recipient`. Giữ triển khai cũ trong thời hạn cho run cũ, thu hồi khi hết run và qua cửa sổ rollback.
6. **Rollback.** Khi lỗi đã xác định, phục hồi con trỏ/route cũ, kiểm smoke và mở gate sau khi ổn định. Dữ liệu và audit đã ghi ngoài được đối soát, không xóa bừa. Timeout sau publish vào `uncertain`: xác minh n8n ID/version/execution và biên nhận trước retry. Coordinator khởi động lại tiếp tục từ bước có receipt. Khi không thể xác minh, khóa trong phạm vi an toàn và giao admin xử lý kèm thời hạn, ID và lý do.

## 8. MCP, connector và biên nhận thực thi

| MCP tool nội bộ đề xuất | Đầu vào chính | Đầu ra hoặc quyền |
| --- | --- | --- |
| `iso_get_workflow_context` | `company_id, revision?` | Bản tóm tắt, vị trí, connector catalog và revision, dữ liệu đã lọc theo scope. |
| `iso_propose_change` | `company_id, base_revision_id, requirements, idempotency_key` | Request ID, diff nháp hoặc câu hỏi. Quyền `iso:draft`. |
| `iso_simulate_change` | `change_id, fixture_id` | Biên nhận mô phỏng, nhánh/lỗi và tác động, không phát sinh lệnh ngoài. |
| `iso_request_change_approval` | `change_id, draft_hash` | Mã hồ sơ hoặc URL xác nhận. Quyết định thực hiện trên web. |
| `iso_get_change_status` | `change_id` | Trạng thái, biên nhận, báo giá và link tài liệu được cấp quyền. |
| `iso_export_workflow_docs` | `revision_id, audience, format` | Job xuất HTML/PNG/SVG, quyền tải kiểm lại theo phòng/vị trí. |

Worker triển khai có quyền server riêng, agent chỉ dùng các tool trên. Hợp đồng callback `dispatch_step` hoặc `events` gồm `event_id, company_id, workflow_id, revision_id, run_id, step_id, payload_ref`; Studio ràng buộc credential vào công ty/triển khai, kiểm quyền và trạng thái bước trước khi truy cập payload. Lưu thêm `n8n_execution_id` khi callback/API cung cấp. Dùng khóa ledger lệnh ngoài `company_id:run_id:step_id:operation` hoặc biến thể có phiên bản tham số khi người duyệt yêu cầu một thao tác nghiệp vụ mới. Khóa này giữ nguyên qua retry kỹ thuật. Nếu provider không hỗ trợ idempotency, tìm bằng marker ngoài trước retry, còn kết quả mơ hồ chuyển hàng đối soát. n8n timeout hoặc chạy lại execution không tự nhân đôi ticket, phí hay nội dung.

| Cổng kết nối | Mẫu hành động | Điều kiện |
| --- | --- | --- |
| Jira | Tạo ticket bàn giao, cập nhật trạng thái | OAuth/service account theo công ty, khóa site/project và trường dữ liệu được phép. |
| Discord | Báo chờ duyệt, lịch bảo trì, bản dựng sẵn sàng | Ưu tiên outbox và `discord-worker` hiện có cho Mailbox. Chọn một kênh phát cho cùng event. Chỉ gửi vào channel đã cấu hình. |
| Email | Gửi tóm tắt quy trình hoặc link kết quả | SMTP/OAuth theo công ty, domain/người nhận đã duyệt, tránh gửi file nhạy cảm công khai. |
| GitHub | Tạo issue bàn giao kỹ thuật, đọc trạng thái CI | GitHub App với installation và repo được chọn. Tách quyền đọc/ghi. Thêm quyền mới qua duyệt admin. |
| Film Studio | Đọc project, gửi asset/kịch bản nháp, nhận trạng thái | Dùng adapter và `tools/list` hiện có. Giữ Review Inbox, scope OAuth và ngân sách media theo từng dự án. |

Catalog connector có `provider, action, schema_version, credential_type, scope, config_fields, network_destinations, side_effect_level, retry_policy`. Thêm node/plugin theo catalog: admin chọn package/version đã pin, kiểm quyền truy cập, review và thử staging. Giai đoạn đầu dùng node tích hợp sẵn. Nếu cần community node, đánh giá rủi ro runtime và cách ly workload phù hợp trước khi rollout. Hạn chế egress, khóa URL/đích mạng và credential theo công ty, chặn Code/Execute Command/HTTP tùy ý ngoài mẫu. Bảo vệ volume n8n, sao lưu cùng khóa mã hóa, không gắn Docker socket. Khi tăng tải, đánh giá n8n queue mode riêng với Redis và cơ sở dữ liệu phù hợp, đo năng lực trước khi đổi hạ tầng. [Community nodes](https://docs.n8n.io/integrations/community-nodes/risks/) · [Queue mode](https://docs.n8n.io/hosting/scaling/queue-mode/).

## 9. HTML và ảnh infographic sau mỗi lần thay đổi

Tạo từ **spec đã duyệt** bằng template và sơ đồ dựng xác định. HTML tải được dùng CSS nội bộ, có phiên bản, ngày hiệu lực, phòng bị tác động, sơ đồ swimlane, đầu vào/đầu ra, các cổng duyệt, SLA, quy tắc khi thiếu dữ liệu hoặc cần bàn giao. Tạo bản tổng quan chủ công ty, bản theo phòng và thẻ theo vị trí. Trang web lấy người hiện phụ trách từ roster khi hiển thị, có thể xuất HTML theo từng nhân viên kèm thời điểm snapshot để tài liệu phân công vẫn có ích khi đổi người.

Infographic SVG/PNG được render từ cùng layout và dữ liệu. Dùng tên phòng, nhãn bước và hướng mũi tên đúng spec, có lựa chọn toàn công ty hoặc theo phòng, chữ Việt có dấu. Tạo kiểu sơ đồ theo revision, slug và content hash để có thể sinh lại. Escape văn bản, kiểm đường dẫn nội bộ, dùng CSP cho preview, tránh script tùy ý và tải liên kết ngoài tự động. Lưu dưới `var/artifacts/` hoặc object store đã xác thực. Mailbox/Discord gửi đường dẫn có kiểm quyền lúc mở. Ví dụ giao diện:

| Trang theo vị trí | Nội dung pilot |
| --- | --- |
| Mai · Kỹ thuật và Tích hợp | Nhận shotlist Khôi, asset nhân vật Vy và asset bối cảnh/đạo cụ Sơn. Bàn giao gói prompt kèm mã asset. Chủ công ty duyệt gói trước khi Hải nhận. |
| Hải · Quay và Dựng shot | Nhận gói prompt đã duyệt. Gửi take về Thảo và Nam. Nếu kết nối video lỗi, giữ phù hợp trạng thái của Film Studio và thông báo qua Mailbox. |
| Quân · Hậu kỳ | Chờ timeline/phụ đề từ Thảo và cue list từ Nam. Kiểm QC, lập biên nhận và xuất bản nháp để chủ công ty duyệt. |

## 10. Pilot Liêm Studio — từ brief đến QC

Dùng fixture phim **Chiếc đèn ở bến cảng**. Bí danh vị trí bên dưới chỉ dùng trong pilot. Khi tích hợp thật, compiler lấy `department_id` và `role_slot_id` từ Store. Trong mô hình pilot, Python chưa cần chạy: mock Node.js mô phỏng Store, chốt duyệt và trạng thái. n8n tiếp nhận từng sự kiện rồi gọi mock. Sơ đồ và test minh họa cách nối n8n với hệ thống quản lý công việc hiện hữu.

| Bước | Phòng · vị trí (người hiện tại) | Điều kiện bắt đầu | Bàn giao giả lập |
| --- | --- | --- | --- |
| `brief` | Sản xuất và Trao đổi · `production.producer` (An) | Event `start` | Brief, lịch, ngân sách |
| `story` | Kịch bản · `writing.story` (Minh) | Brief | Hồ sơ truyện |
| `episode` | Kịch bản · `writing.episode` (Linh) | Hồ sơ truyện | Kịch bản tập |
| `shots` | Kịch bản · `writing.shots` (Khôi) | Kịch bản tập | Shotlist |
| `character` | Mỹ thuật · `art.character` (Vy) | Hồ sơ truyện | Catalog nhân vật mock |
| `props` | Mỹ thuật · `art.environment` (Sơn) | Hồ sơ truyện | Catalog bối cảnh/đạo cụ mock |
| `prompt` | Kỹ thuật và Tích hợp · `integration.prompt` (Mai) | Shotlist + hai catalog | Gói prompt chờ chủ công ty duyệt |
| `take` | Quay và Dựng shot · `shooting.take` (Hải) | Gói prompt và đúng quyết định duyệt | Biên nhận take mock |
| `edit` | Hậu kỳ · `post.edit` (Thảo) | Take | Timeline và SRT mock |
| `music` | Hậu kỳ · `post.music` (Nam) | Take | Cue sheet mock |
| `qc` | Hậu kỳ · `post.qc` (Quân) | Timeline/SRT và cue sheet | Biên nhận QC mock |

Phòng ISO quản lý quy trình, không nhận việc sản xuất. Trong pilot, chủ công ty duyệt gói prompt qua sự kiện thử `approve_prompt`. Khi tích hợp thật, sự kiện này chỉ được tạo từ quyết định đã lưu của Studio. Fixture có nhánh từ chối, liên kết Jira/Discord/email/GitHub sẽ được thử bằng sandbox ở giai đoạn sau, và bản phát hành thật giữ các cổng duyệt cuối của Liêm Movie. Thay người tại `shooting.take` sau khi tạo run và trước khi duyệt prompt là kịch bản kiểm thử mapping chính.

### 10.1. Workflow n8n để import

Dùng file JSON pilot trong repo. Đường dẫn callback mặc định dùng Compose cùng mạng. Đổi host theo cách chạy ở mục 10.3. Hai credential Header Auth cần cấp sau import. [Webhook node n8n](https://docs.n8n.io/integrations/builtin/core-nodes/n8n-nodes-base.webhook/).

Workflow n8n import cho pilot: [`services/liem-iso/pilot/liem-iso-pilot.n8n.json`](services/liem-iso/pilot/liem-iso-pilot.n8n.json). File này là nguồn chuẩn để chạy và sửa pilot.

### 10.2. Mock Node.js và kịch bản kiểm thử

Dùng mock Node.js trong repo. Mock chỉ xử lý JSON giả lập, lưu trong RAM và reset khi restart. Hai lệnh `set_assignee` và `set_pause` là điều khiển fixture qua cùng API để kiểm thử. Bản sản xuất phân quyền các lệnh này riêng trong Studio. Kết quả nghiệp vụ pilot trả HTTP 200 với mã trong body để n8n trả nguyên biên nhận, lỗi transport/xác thực dùng HTTP status.

Mock Node.js và runner kiểm thử: [`services/liem-iso/pilot/iso-pilot.mjs`](services/liem-iso/pilot/iso-pilot.mjs). File này là nguồn chuẩn để chạy và sửa pilot.

### 10.3. Cách chạy

Chạy từ thư mục gốc repo; không cần trích code từ tài liệu.

1. Chạy `node services/liem-iso/pilot/iso-pilot.mjs test` để xác minh logic fixture trong Node.js mà không qua n8n.
2. Chạy mock ở máy có n8n. Nếu n8n cũng chạy trên host, dùng `http://127.0.0.1:8099/pilot/events` trong HTTP Request node. Nếu Compose, chạy mock trong service thử nghiệm `iso-pilot-mock` cùng mạng riêng, truyền `ISO_PILOT_HOST=0.0.0.0` bên trong container và giữ cổng nội bộ. Cấp `ISO_PILOT_CALLBACK_TOKEN` qua secret của môi trường thử.
3. Import `services/liem-iso/pilot/liem-iso-pilot.n8n.json` vào n8n staging qua admin. Tạo hai Header Auth credential. Trong Webhook, tên header `x-iso-pilot-token`, giá trị là token riêng do admin tạo. Trong HTTP Request, tên header `x-iso-pilot-callback`, giá trị khớp `ISO_PILOT_CALLBACK_TOKEN`. Giữ route webhook riêng cho test.
4. Publish workflow ở staging, lấy **Production URL** của webhook staging. Đặt `ISO_PILOT_TEST_TOKEN` khớp credential Webhook rồi chạy `node services/liem-iso/pilot/iso-pilot.mjs test 'http://<n8n-staging>/webhook/liem-studio-iso-pilot-v1'`. Test URL chế độ “Listen for test event” dùng khi gửi một sự kiện thủ công. Lệnh toàn kịch bản cần route nhận nhiều sự kiện liên tiếp.
5. Nghiệm thu theo output `PASS` của runner và execution logs n8n. Kiểm cả trường hợp sai token: webhook chặn đầu vào và callback có HTTP 401. Match company/revision, xác minh take chuyển người mà graph vẫn cùng revision, từ chối prompt không tạo take. Sau thử, unpublish pilot thử nghiệm khi không còn sử dụng.

**Kết quả kiểm chứng của lần soạn tài liệu:** xem ghi chú kiểm chứng cuối tài liệu. Tài liệu n8n đính kèm xác nhận bản sao đọc cũ đã thành công với 13 công việc local. Đó là mốc baseline riêng của luồng cũ.

## 11. Trình tự triển khai và tiêu chí nghiệm thu

| Giai đoạn | Công việc trong repo | Điều kiện hoàn tất |
| --- | --- | --- |
| 1. Nền tảng | Đọc đối chiếu `ai_neo/n8n/`, `tests/test_n8n_bindings.py`, Store, route n8n, schema và Compose đang deploy. Backfill ISO, thêm role slot, chuyển binding hiện có. | Tạo/backfill lặp không trùng, chặn sa thải từ UI và API, mapping thiếu người vào hàng chờ, quyền hai công ty không lẫn, workflow đọc 13 việc kiểu cũ vẫn hoạt động trên fixture tương ứng. |
| 2. Agent và draft | Tạo `services/liem-iso/` Node.js/TS, adapter Store nội bộ, MCP tools, hàng đợi chat, JSON Schema/validator/preview. Thêm trang ISO và admin review. | Xem được diff, quyết định khớp hash, admin chỉnh/hủy có lý do, draft tenant khác bị chặn, skill phát hành qua admin, yêu cầu sửa lần hai dựng từ snapshot. |
| 3. Thử pilot thật ở staging | Thêm fixture ở mục 10 vào sandbox, pin image 2.48.4 trước khi nâng version, test publish và readback. Sau đó nối worker Python giả lập và phiên bản spec thật. | Chạy node fixture và webhook staging thành công, có receipt và execution correlation; test run đúng nhánh, đổi người, pause/resume, lỗi connector, event trùng, crash sau publish. |
| 4. Phí, tài liệu và chuyển phiên bản | Ledger ISO, báo giá, maintenance gate, drain/rollback, HTML/SVG/PNG và outbox Mailbox. Jenkins build Node service, test Python hiện có và test contract Compose trước deploy. Feature flag mặc định tắt cho công ty hiện hữu cho đến khi chọn bật. | Đúng một lần thu theo phiên bản deploy, admin 0 credit, hủy nhả hold, timeout đối soát, doc đúng revision, tài liệu cách ly người dùng, rollback không lặp tác dụng phụ. |
| 5. Kết nối và rollout | Bật từng Jira/Discord/email/GitHub ở staging, rồi công ty nội bộ. Xác nhận giấy phép, quyền truy cập, quota và điều kiện khai thác trả phí. | Kiểm scope theo tenant, revoke credential có hiệu lực, cấu hình webhook/HTTPS/backup, kiểm khôi phục credential n8n, audit và theo dõi timeout/SLA. |

**Bộ kiểm thử ưu tiên.** Thêm ca regression cho quyền thi hành và xử lý lặp. Bao gồm race giữa hai lần publish hoặc lúc đổi người/đổi vai trò; skill quá giới hạn; nguồn chat/issue chứa nội dung cố gọi tool ghi; cấu hình Jira/GitHub sai phạm vi; thất bại sau publish trước commit; callback revision cũ; hết hạn báo giá; admin duyệt hộ nhưng ví người dùng vẫn tính đúng; HTML bị chèn mã và quyền truy cập theo phòng. Test CI thường dùng mock không cần secret thật. Chạy smoke Compose ở job riêng, dùng credential sandbox.

**Vận hành.** Dashboard lọc theo `company_id, revision_id, change_id, run_id, execution_id`. Theo dõi độ dài hàng đợi, độ trễ drain, số lần callback trùng, `uncertain`, orphan resource, connector lỗi và tuổi hold. Mask bí mật trong log; liên kết audit, quyết định, deploy, receipt và số dư. Kế thừa backup SQLite nhất quán của Jenkins, bổ sung backup riêng n8n volume + khóa mã hóa và kiểm phục hồi credential. Rollback image/config theo quy trình repo, migration theo hướng tương thích để không đè database khi hạ image.

## 12. Tài liệu đối chiếu và kiểm chứng

- Kiến trúc và source theo `README.md`, `CAU_TRUC_SOURCE.md`. Hai bản `N8N_INTEGRATION_PLAN.md` và `N8N_INTEGRATION_PLAN(1).md` có nội dung trùng nhau, được dùng làm baseline n8n.
- Quyền, MCP và việc duyệt đối chiếu theo `MCP.md`, `PROJECT_AND_EXTERNAL_AI_MCP.md`, `PHAN_QUYEN_VA_API_KEY.md`. Với scope và thao tác Film Studio tự động, sử dụng tài liệu tích hợp cập nhật hơn và kiểm capability thực tế.
- Skill, bộ nhớ và giới hạn AI đối chiếu theo `DEPARTMENT_SKILLS.md`, `CONG_TY_TU_VAN_HANH.md`, `INPUT_LIMIT_AND_AI_GUARDRAILS.md`. Phí và giữ chỗ đối chiếu theo `BILLING_AND_PAYOS.md`.

### Kết quả lần soạn này

- **Đạt trên Node.js:** đường đi 11 bước, cổng duyệt và từ chối prompt, đổi người ở vị trí Quay, chờ khi vị trí trống, tạm dừng/mở lại, chống gửi trùng, từ chối sai công ty/revision.
- **Đạt trên HTTP mock:** chạy lại toàn bộ kịch bản qua callback HTTP cục bộ, kiểm sai credential, JSON lỗi và giới hạn body. JSON workflow parse được và cạnh nối đúng tên node.
- **Chờ chạy trên n8n staging:** import/publish và xác minh webhook trên n8n 2.48.4. Workspace soạn tài liệu có Node.js, thiếu n8n/Docker và địa chỉ staging. Bộ test ở mục 10.3 là bước nghiệm thu cho instance thật. Các connector thật, phí thật, triển khai repo và production nằm ngoài lần kiểm chứng mock này.


## 13. Checklist triển khai trong repo

- [x] Provision Phòng ISO, vai trò `iso.workflow_manager` và Liêm ISO cho công ty mới; backfill lặp được cho công ty cũ. Khóa hệ thống không chiếm phòng user đặt trùng tên.
- [x] Chặn sa thải, chuyển vai trò, tuyển thêm vào vai trò ISO và giao việc thường cho Liêm ISO tại Store; ẩn form nhân sự thường trong giao diện cấu hình.
- [x] Tạo `company_workflows` mặc định `execution_owner=legacy`, `admission_state=open`; thêm revision, change request, role slot và assignment theo công ty. Bản sao n8n cũ giữ chạy đọc và được backfill `role_slot_id`.
- [x] Tách workflow JSON và mock Node.js pilot thành file trong `services/liem-iso/pilot/`; thêm profile Compose `iso-pilot` để mock cùng mạng n8n. Kịch bản 11 bước chạy trực tiếp trên Node.js đạt.
- [x] Chat nhân viên, NPC, đối thoại và hàng quán dùng Ollama `qwen3:1.7b` theo mặc định. `NEO_SOCIAL_PROVIDER` cũ không còn đổi chat thường sang OpenRouter; chỉ admin máy chủ đổi model mặc định qua `NEO_NPC_MODEL`. Liêm ISO có ngoại lệ dùng model văn bản của Phòng ISO khi được gán.
- [x] Thêm phần trạng thái chỉ đọc trên trang Phòng ISO, hiển thị runner, revision và phân công theo vị trí trong phạm vi công ty.
- [x] Đưa Phòng ISO lên đầu menu công ty, thêm chat Liêm ISO với lựa chọn gợi ý theo câu trả lời và ô nhập tự do. Chat dùng Ollama nội bộ mặc định hoặc model văn bản được gán riêng cho phòng. Lượt chat chỉ tư vấn, không tự giao việc hay phát hành n8n.
- [x] Cho Phòng ISO hiện trong Cấu hình → Phòng ban để gán riêng model văn bản; Liêm ISO dùng kết nối đã gán cho chat tư vấn, ghi usage đúng model và vẫn dùng Ollama nội bộ khi chưa cấu hình. Chặn gán model ảnh. Công việc văn phòng thiếu model chuyển sang `waiting_model`, có liên kết cấu hình và tự chạy tiếp khi phòng được gán model văn bản.
- [x] Sao lưu SQLite rồi xóa kế hoạch phim cũ của công ty Liêm Studio trong AI NEO (3 kế hoạch production, 1 kế hoạch local); giữ nhân sự, ví, lịch sử thanh toán và dự án Film Studio bên ngoài.
- [ ] Xây dịch vụ Liêm ISO Node.js/TypeScript, MCP, adapter Store, chat nền, validator/diff và hàng đợi duyệt admin. Chưa cấp quyền ghi n8n từ agent.
- [ ] Kiểm pilot qua webhook n8n staging 2.48.4, readback/publish/unpublish, lỗi connector và crash sau publish; sau đó mới cân nhắc đổi `execution_owner`.
- [ ] Bổ sung ledger báo giá/giữ/thu/nhả, gate bảo trì, rollback, tài liệu HTML/SVG/PNG và outbox theo revision.
- [ ] Bật kết nối Jira/Discord/email/GitHub từng bước ở staging; xác nhận giấy phép n8n trước rollout trả phí.
- [x] Thêm Turnstile vào trang admin Studio trước khi tải iframe n8n; xác minh action riêng, token dùng một lần và quyền mở editor 10 phút theo phiên admin.
- [ ] Kiểm tra key Turnstile production, iframe HTTPS và đăng nhập n8n trên máy chủ. Truy cập trực tiếp `n8n.tiemnet.fun` vẫn dựa vào đăng nhập n8n; không bật Cloudflare Challenge Page trên domain được nhúng.

### Đối chiếu sau khi bổ sung model ISO

Các mục còn mở ở trên vẫn cần triển khai theo thứ tự 1–5 tại mục 11. Dịch vụ Node.js/MCP, quyền ghi n8n, phí và connector chưa được bật bởi thay đổi model này. Pilot production chỉ chuyển runner sau khi staging có kết quả publish/readback và đối soát. Model cho Phòng ISO do chủ công ty chọn trong trang Cấu hình; không tự lấy API key hoặc gán model trả phí cho công ty cũ.

Kiểm tra đọc trên máy chủ: container web có site key và secret key Turnstile, `TURNSTILE_ENABLED=auto`, editor trỏ `n8n.tiemnet.fun`; HTTPS của Studio và n8n đều trả 200 với chứng chỉ hợp lệ, CSP n8n cho phép `frame-ancestors https://congty.tiemnet.fun`. Vẫn cần thử tương tác đăng nhập và Turnstile trong trình duyệt bằng phiên admin trước khi đánh dấu mục production hoàn tất.
