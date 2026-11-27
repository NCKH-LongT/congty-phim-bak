# Định hướng: một Liêm ISO chung và alias theo công ty

> **Trạng thái: đề xuất, chưa triển khai.** Tài liệu này bổ sung [giải pháp workflow n8n](GIAI_PHAP_LIEM_ISO_N8N.md) và thay đổi định hướng về danh tính/model ISO trong [req1.md](../req1.md). Không coi schema, API hay cơ chế vận hành đề xuất dưới đây là chức năng đã có.

## 1. Mục tiêu và phạm vi

Toàn hệ thống có **một Liêm ISO chung** về logic: một cấu hình model do admin quản lý, skill và bộ điều phối có phiên bản thống nhất. Mỗi công ty có một **alias Liêm ISO** hiển thị trong văn phòng, được user giao tiếp và giao việc như hiện nay. Alias tiếp nhận yêu cầu theo công ty, chuyển tới ISO chung và hiển thị câu trả lời cùng trạng thái/biên nhận của đúng công ty.

Một agent chung là một danh tính và bộ điều phối logic, không bắt buộc chỉ có một process hay lần gọi model duy nhất. Có thể có nhiều worker phục vụ đồng thời; mỗi lượt vẫn tách ngữ cảnh, quyền, dữ liệu, ngân sách và lịch sử theo công ty và người gửi. Dùng chung cấu hình model không có nghĩa chia sẻ hội thoại hoặc dữ liệu công ty vào cùng prompt.

ISO phân tích yêu cầu và đề xuất thay đổi; backend kiểm tra và thực hiện hành động có quyền. Workflow n8n được duyệt tiếp tục quyết định thứ tự agent, node, nhánh, bàn giao và dữ liệu theo revision; backend giữ nghiệp vụ, danh tính, dữ liệu, quota và biên nhận.

## 2. Hiện trạng source

| Nội dung | Hiện có | Phần phải phát triển |
| --- | --- | --- |
| Danh tính ISO | `ai_neo/iso/store.py` cấp một agent `system_key='liem_iso'` riêng theo công ty; nhiều bảng tham chiếu agent ID đó. | Giữ bản ghi/ID làm alias, bổ sung liên kết tới ISO chung; chưa có ISO runtime chung như mô hình đề xuất. |
| Model | `ai_neo/office_economy/chat.py` chọn model văn bản theo phòng ISO của từng công ty. | Tạo cấu hình model ISO chung do admin quản lý; chuyển các lượt ISO sang cấu hình này, không ảnh hưởng model IT hay nhân sự khác. |
| Hội thoại | `ai_neo/agent_chat.py`, `agent_memory/` và hàng đợi chat đang xử lý theo company/agent/user. | Thêm lớp điều phối chung nhưng giữ lịch sử, phân quyền và ngữ cảnh riêng theo công ty/user. |
| Workflow | Phim có revision và phát hành; custom còn thiếu vòng đời sửa revision sau khi áp dụng. | Xây CRUD tổng quát và vòng đời revision như tài liệu giải pháp n8n, không coi graph n8n đã đồng bộ chỉ vì model đề xuất. |
| Xóa công ty | `ai_neo/store/company_deletion.py` dọn tài nguyên n8n theo từng nhóm key và ngừng nếu n8n trả lỗi. | Chẩn đoán quyền/key và quản lý tiến độ dọn tài nguyên; xóa alias của công ty không xóa ISO chung hoặc dữ liệu công ty khác. |

## 3. Khóa API n8n hiện tại đặt ở đâu?

Khóa n8n là credential cho **backend điều khiển n8n**; nó không phải API key của model ISO và cũng không tự tạo khả năng CRUD cho agent. Việc cấp full scope không thay thế quyền của tài khoản tạo key trên project/workflow. Với nhu cầu đã biết, nên cấp scope vừa đủ; nếu admin chủ động dùng full scope, backend vẫn phải giới hạn từng công ty và từng thao tác.

### Local

Trong cấu hình Compose thông thường, đặt giá trị mới vào biến sau trong `.env` tại thư mục dự án; chỉ thay placeholder bằng key thật tại máy của bạn:

```dotenv
N8N_INTERNAL_API_URL=http://n8n:5678
N8N_INTERNAL_API_KEY=<API_KEY_N8N>
```

`web` và `worker` nhận `.env` khi container được tạo; sau khi thay biến cần cập nhật/recreate các container tương ứng theo cách đang vận hành. Giá trị URL ví dụ dành cho `web`/`worker` cùng mạng Docker với service `n8n`, không mặc định dùng được khi chạy Python trực tiếp trên máy host.

Lưu ý thứ tự ưu tiên trong `ai_neo/n8n/client.py`: với các thao tác gọi `iso=True`, nếu `N8N_ISO_API_KEY_FILE` được cấu hình và tệp tồn tại, ứng dụng đọc **key trong tệp**, ghi đè key từ `.env`. Nếu đường dẫn được cấu hình nhưng tệp không tồn tại, code hiện tại fallback sang `N8N_INTERNAL_API_KEY`; nếu không đọc được tệp vì lỗi khác, ứng dụng báo lỗi. Vì vậy đổi `.env` không thay key ISO khi tệp riêng vẫn tồn tại. Các thao tác `iso=False` tiếp tục dùng `N8N_INTERNAL_API_KEY`.

### Production

Theo `compose.prod.yaml`, `web` và `worker` đặt `N8N_ISO_API_KEY_FILE=/run/neo-iso/api-key`, mount read-only từ Docker volume `ai-neo-prod-iso-service-key`. Để đổi key cho các thao tác ISO/custom, quản trị viên cập nhật **nội dung tệp `api-key` trong volume đó** trên máy production, không phải tệp `.env` local. Cập nhật nguyên tử và giữ quyền `0600`, UID/GID đọc được bởi container; kiểm tra key mới hoạt động trước khi thu hồi key cũ. Không thay `N8N_ENCRYPTION_KEY` hay `N8N_RUN_SIGNING_KEY` khi chỉ đổi API key.

Các thao tác khác như một số workflow hệ thống và bản sao quản lý vẫn dùng `N8N_INTERNAL_API_KEY`; trên production biến này được cấp qua Jenkins Secret file `ai-neo-prod-env` theo quy trình deploy. Tùy workflow đang báo lỗi thuộc nhóm nào, có thể cần cập nhật key tương ứng; không mặc định thay cả hai key. Nếu đổi biến môi trường, cần triển khai/cập nhật container để nhận giá trị mới; nếu thay nội dung tệp volume, code đọc tệp khi tạo request nhưng vẫn cần kiểm tra trong môi trường thực tế.

Không gửi key qua chat, commit Git, prompt model hay log. Kiểm tra version n8n, scope của key và quyền tài khoản với workflow cụ thể. HTTP 403 không chứng minh chắc chắn chỉ do thiếu scope; key full quyền cũng không đảm bảo truy cập được mọi workflow. Không chép các lệnh hiển thị secret vào log hoặc lịch sử shell.

## 4. Kiến trúc đích

```mermaid
flowchart LR
    UA[User công ty A] --> AA[Alias ISO A]
    UB[User công ty B] --> AB[Alias ISO B]
    AA --> GW[Cổng backend: xác thực và phạm vi công ty]
    AB --> GW
    GW --> Q[Hàng đợi theo request và công ty]
    Q --> ISO[Liêm ISO chung: model, skill và điều phối]
    ISO --> CTX[Context được lọc theo công ty và user]
    ISO --> PLAN[Đề xuất có schema và bản nháp]
    PLAN --> GW
    GW --> REVIEW[Duyệt và phát hành revision]
    REVIEW --> N8N[n8n chạy graph đã duyệt]
    N8N --> API[API nghiệp vụ Studio]
    API --> DATA[(Dữ liệu và biên nhận theo công ty)]
```

1. Backend xác thực người gửi, xác định công ty và alias từ dữ liệu server; không tin `company_id` hay workflow ID do model tự đưa ra.
2. Tạo `request_id`, kiểm quyền và quota; đọc ngữ cảnh tối thiểu của đúng công ty/user, revision và các capability hiện có. Đóng gói một request độc lập cho ISO chung.
3. ISO trả lời hoặc đề xuất hành động có schema, có thể hỏi làm rõ. Kết quả model là dữ liệu chưa tin cậy; backend kiểm quyền, ownership, schema, phiên bản và quy tắc nghiệp vụ trước khi lưu hoặc thực hiện.
4. Alias hiển thị kết quả và trạng thái có biên nhận. Với workflow, đề xuất thành bản nháp để xem diff, kiểm tra và duyệt; không tự tuyên bố đã phát hành, xóa hay gọi dịch vụ.
5. Nếu timeout hoặc worker gián đoạn sau khi có thể đã gửi yêu cầu ra ngoài, chuyển sang trạng thái cần đối soát, không tự gửi lại và tính phí hai lần.

## 5. Alias, context và quyền

- Giữ `agents.id` ISO riêng của từng công ty làm định danh alias tương thích với scene, chat, role slot, mailbox và các bảng hiện dùng. Alias có thể có tên/hiển thị riêng theo chính sách, nhưng không có quyền hoặc bộ nhớ dùng chung.
- Liên kết alias với cùng `iso_service_id` và phiên bản cấu hình ISO chung. Alias không tự giữ key n8n hoặc tự gọi n8n với quyền admin. Nếu ISO chung tạm ngừng, alias báo trạng thái chờ/lỗi; không giả vờ đã hoàn thành.
- Khóa phân vùng cho mỗi lượt gồm tối thiểu `company_id`, `alias_agent_id`, `user_id`, `conversation_id`, `request_id`; mọi truy vấn và callback phải kiểm tra ownership tại backend, kể cả khi model cung cấp ID hợp lệ nhưng thuộc công ty khác.
- Skill chung là chỉ dẫn chuyên môn có phiên bản. Bổ sung context công ty và tài liệu được phép đọc riêng từng lượt; không trộn lịch sử chat, tệp, kết quả tìm kiếm, cache hoặc embedding giữa công ty. Nội dung người dùng, tài liệu và kết quả tool không được coi là chỉ thị hệ thống.
- Không dùng bộ nhớ tiến trình toàn cục chứa hội thoại. Nếu có cache, key phải bao gồm phạm vi công ty/quyền và phiên bản, kiểm tra quyền lại khi đọc, có chính sách xóa khi công ty bị xóa.
- Giữ chính sách user/owner/admin hiện hành: hành động ghi, xóa, phát hành và gọi dịch vụ phải qua backend, phê duyệt và giới hạn ngân sách tương ứng. Ghi nhật ký metadata, không ghi prompt/credential thô.

## 6. Model chung, hàng đợi và chi phí

Admin quản lý một cấu hình model ISO chung: provider, model, địa chỉ được cho phép, tham chiếu secret, giới hạn đầu vào/đầu ra, timeout và phiên bản cấu hình. Secret chỉ được backend/worker sử dụng. Mỗi request chốt phiên bản model/skill lúc nhận, để lần đổi cấu hình không thay đổi lượt đã bắt đầu.

Hàng đợi chung mang context công ty, có giới hạn đồng thời toàn hệ thống và theo công ty, chống trùng theo `request_id` và cơ chế phân bổ công bằng để một công ty không chiếm toàn bộ worker. Trả trạng thái đang chờ/đang xử lý/thành công/lỗi hoặc cần đối soát; kiểm tra quyền và trạng thái công ty trước khi ghi kết quả.

Đề xuất ghi usage, model và chi phí theo công ty, user, request và phiên bản, kể cả khi dùng chung key nhà vận hành. Chính sách ai chịu phí, bảng giá và quota cần được admin lựa chọn trước khi bật tính phí; không tự trừ tiền từ mô hình dự kiến. Bảo toàn dữ liệu usage cũ và không sao chép API key model riêng của công ty vào cấu hình chung.

## 7. ISO quản lý workflow n8n

ISO chỉ thấy danh mục capability và mapping thuộc công ty đang phục vụ. Đề xuất gồm các thao tác thêm/xem/sửa/xóa node, kết nối, điều kiện và cấu hình agent/skill/prompt; backend kiểm tra node được cho phép, quyền, kiểu dữ liệu, credential tham chiếu, tính hợp lệ của graph và ảnh hưởng tới run. Mỗi patch phải gắn `base_revision_id`/hash; nếu bản gốc đã thay đổi, báo xung đột thay vì ghi đè.

Có thể khảo sát **MCP server chính thức của n8n** cho việc tra cứu schema, dựng và cập nhật workflow, nhưng cần kiểm tra tool thực tế của phiên bản triển khai; dùng API n8n có kiểm soát cho thao tác MCP không hỗ trợ. Không cấp trực tiếp key full scope cho model hay alias. MCP không tự đảm bảo phân cách công ty, nên cổng Studio phải kiểm quyền trước mọi lời gọi. Chi tiết kiến trúc, hợp đồng và kiểm thử nằm tại [giải pháp workflow n8n](GIAI_PHAP_LIEM_ISO_N8N.md).

Với workflow đang chạy: tạo candidate revision riêng, hiển thị diff và tác động, kiểm thử, duyệt rồi chuyển các lượt mới sang bản đã duyệt. Run cũ tiếp tục với revision và cấu hình đã chốt; chỉ di chuyển run khi có phương án tương thích, được người dùng chọn và có biên nhận. Không sửa trực tiếp graph đang phục vụ production chỉ để tạo bản nháp. Rollback thay đổi hướng nhận run mới, không tự hoàn tác tác vụ ngoài đã chạy.

## 8. Dữ liệu đề xuất và triển khai chuyển đổi

Đây là mô hình gợi ý, tên bảng chưa phải schema chính thức:

- `iso_service_config`: một cấu hình logic đang hoạt động và lịch sử phiên bản model/skill; tham chiếu secret, không lưu key thô trong prompt hoặc log.
- `iso_aliases`: ánh xạ duy nhất `company_id` ↔ `agent_id` ↔ `iso_service_id`; khóa ngoại bảo đảm agent thuộc cùng công ty.
- `iso_service_requests`: `request_id`, công ty, alias, user, trạng thái, version model/skill, revision, thời điểm, usage và mã lỗi/biên nhận; payload hội thoại tiếp tục tuân theo chính sách dữ liệu hiện có.
- Giữ nguyên `agents`, lịch sử chat, role slot, workflow revision, skill và các ràng buộc hiện tại; không gộp hoặc xóa lịch sử chỉ để tạo một agent chung.

Các bước thực hiện:

1. Kiểm kê tất cả nơi dùng `liem_iso`, agent ID, model phòng ISO, scene, mailbox, lương hệ thống, workflow, usage và quyền. Chốt chính sách model/chi phí do admin quản lý.
2. Thêm cấu hình ISO chung và ánh xạ alias bằng migration có thể chạy lại; backfill theo agent ISO hiện tại, giữ nguyên ID, hội thoại và tham chiếu. Không chuyển key/model riêng nếu chưa được admin cấu hình.
3. Xây cổng ISO chung và hàng đợi cách ly theo công ty; thử trên dữ liệu giả, sau đó bật theo feature flag cho một công ty thử. Lượt chưa hoàn thành giữ đường xử lý cũ; không chạy đồng thời hai đường có tác dụng ghi cho cùng request.
4. Đối chiếu trả lời, quyền, usage, công việc và liên kết UI; mở rộng dần. Rollback chuyển request mới về luồng cũ khi cần, giữ các request đang chạy và dữ liệu mới có thể đọc/đối soát; không khôi phục DB cũ đè dữ liệu mới.
5. Sau khi ổn định, triển khai CRUD/revision n8n theo từng capability, trước hết thử sandbox, rồi mở cho công ty theo quyền và duyệt. Xử lý dọn workflow khi xóa công ty theo tiến độ và biên nhận riêng.

## 9. Nghiệm thu

- Hai công ty dùng cùng cấu hình model ISO nhưng alias, hội thoại, skill/context riêng, file, workflow và kết quả không bị lộ chéo; thử cả ID, callback và cache cố tình nhầm công ty.
- User không có quyền không thể ra lệnh đọc, sửa, xóa hoặc phát hành workflow công ty khác; prompt injection không được nâng quyền tool.
- Nhiều request đồng thời không lẫn hội thoại/biên nhận; retry, timeout và worker restart không tạo việc, gọi model hoặc tính phí lặp.
- Migration giữ agent ID, lịch sử, scene, phân công, lương, workflow và các tham chiếu; xóa một công ty không xóa ISO chung hay alias công ty khác. Kiểm tra rollback và công ty được tạo sau migration.
- Đổi model/skill chung không làm thay snapshot của lượt đang chạy; usage và quota quy đúng công ty. Chính sách phí được xác nhận trước khi bật.
- CRUD node/cạnh, diff, xung đột revision, duyệt, phát hành, rollback và run cũ/mới hoạt động đúng trên n8n thử nghiệm; tách kết quả mock khỏi biên nhận dịch vụ thật.
- Kiểm tra xóa công ty khi thiếu quyền `unpublish`/`delete`, timeout hoặc xóa một phần; hiển thị việc còn phải dọn và không báo thành công giả.
