# Giải pháp Liêm ISO điều phối workflow n8n

Tài liệu này là **thiết kế đề xuất**, chưa phải mô tả chức năng đã hoàn thành. Mục tiêu là để mỗi công ty có một Liêm ISO hiểu yêu cầu, tạo và sửa workflow n8n, gắn node với chức năng backend thực tế và quản lý việc chuyển phiên bản khi công ty đang hoạt động. Yêu cầu nghiệp vụ nằm trong [req1.md](../req1.md).

Định hướng danh tính mới: Liêm ISO là một bộ điều phối và cấu hình model dùng chung, còn ISO xuất hiện trong mỗi công ty là alias với dữ liệu và quyền tách biệt. Xem [Liêm ISO chung và alias theo công ty](LIEM_ISO_CHUNG_VA_ALIAS.md); các hình và từ “Liêm ISO” bên dưới cần hiểu theo mô hình này. Hiện source vẫn dùng agent/model theo công ty.

## 1. Hiện trạng trong source

| Thành phần | Đã có | Khoảng trống cần xử lý |
| --- | --- | --- |
| Liêm ISO | Chat, hỏi làm rõ, giao một số việc, đề xuất skill; công ty phim có bản nháp workflow và bước duyệt. Xem `ai_neo/agent_chat.py`, `ai_neo/iso/chat.py`. | Chưa có danh mục đầy đủ và thao tác CRUD node/cạnh tổng quát dựa trên chức năng backend. |
| Workflow phim | `workflow_revisions`, `iso_releases`, biên dịch graph, kiểm hash, phát hành và rollback; run phim trực tiếp gắn với revision và kho riêng. | Graph chỉ hỗ trợ catalog phim cố định. `editor_patch` hiện chỉ nhận thay đổi một số trường trong notes, không nhập node/cạnh tùy ý. |
| Workflow custom | Đề án được duyệt và `custom_graph.py` tạo graph n8n giao việc văn bản. | `custom_workflow_releases` hiện chỉ có một dòng mỗi công ty; sau khi áp dụng không có vòng đời sửa/phát hành nhiều revision tương đương phim. Custom runner chặn connector ngoài và một số loại bước. |
| Backend và worker | Có agent, model, skill, nhiệm vụ, kết quả, quyền, ngân sách, vault, nhật ký và các API nội bộ. | Một số thứ tự và điều kiện còn nằm trong Python; cần chuyển dần quyền quyết định thứ tự sang workflow đã duyệt, đồng thời giữ cổng nghiệp vụ ở backend. |
| Tạo video trực tiếp | `ai_neo/direct_film/providers.py`, `service.py`, `vault.py`, `billing.py` có adapter và biên nhận trực tiếp cho BytePlus, Vertex Veo và hợp đồng video tùy chỉnh; còn có chế độ dựng bằng code. | Cần chuẩn hóa khả năng theo node, kiểm tra thực tế từng provider/model và bảo đảm workflow mới gọi đúng lifecycle này. Dựng clip bằng code không được báo là video do model tạo. |
| AI Film MCP | Đã ngừng tích hợp nhưng `film_mcp/`, `film_sync/`, route, cấu hình, bảng và import liên quan vẫn tồn tại. | Cần gỡ có thứ tự vì một số module còn dùng chung schema, loại lỗi hoặc logic nghiệp vụ. Không được chỉ xóa thư mục rồi làm hỏng khởi động hoặc dữ liệu cũ. |

## 2. Kiến trúc đích

```mermaid
flowchart LR
    U[Chủ công ty] --> I[Liêm ISO]
    I --> C[Danh mục node, agent, model, kết nối]
    I --> D[Bản nháp workflow và diff]
    D --> V[Kiểm tra, mô phỏng, duyệt]
    V --> P[Phát hành revision n8n]
    P --> N[n8n điều phối graph theo revision]
    N --> G[Cổng thực thi backend]
    G --> A[Agent và worker]
    G --> M[Adapter model, video, dịch vụ]
    G --> R[(Dữ liệu, asset, biên nhận)]
    A --> R
    M --> R
    R --> E[Sự kiện kết quả có mã duy nhất]
    E --> N
```

- **n8n là nơi thực thi graph đã phát hành**: thứ tự, nhánh, điều kiện, điểm chờ, bàn giao và chính sách lỗi đến từ revision n8n. Không để một bộ lập lịch Python khác đồng thời tự quyết định cùng một bước.
- **Backend là nơi thực thi nghiệp vụ và lưu dữ liệu tin cậy**: định danh công ty, agent, phiên bản skill/prompt, dữ liệu, asset, quyền, ví, ngân sách, trạng thái tác vụ và biên nhận. Node n8n gọi cổng backend đã định nghĩa; backend phát sự kiện để n8n mở bước tiếp theo.
- Revision do backend lưu là bản đặc tả có cấu trúc, được biên dịch thành graph n8n và kiểm tra với graph thực tế. Mỗi node n8n có định danh ổn định để truy vết về node trong đặc tả. Backend giữ snapshot/hash để duyệt, kiểm tra xung đột và khôi phục; không tự chạy graph song song với n8n.
- Node workflow quy định agent, prompt, tham chiếu skill, dữ liệu vào/ra và model hoặc connector. Dữ liệu lớn và file lưu ở backend/vault; n8n chuyển **tham chiếu có phạm vi quyền** cùng metadata cần cho định tuyến. Không nhân bản key, media hoặc toàn bộ dữ liệu nhạy cảm vào graph, log và lịch sử execution của n8n.

## 3. Danh mục năng lực cho Liêm ISO

Tạo một registry theo phiên bản trong backend. Mỗi mục có `capability_id`, loại node, mô tả, phiên bản hợp đồng, schema cấu hình/đầu vào/đầu ra, quyền, loại kết nối/model, ràng buộc chi phí, trạng thái khả dụng theo công ty và cách xác nhận kết quả. Lấy trạng thái cấu hình thực tế khi lập đề xuất; không đưa giá trị secret vào catalog hoặc model.

| Nhóm node dự kiến | Hành vi và backend chịu trách nhiệm |
| --- | --- |
| Trigger | Yêu cầu chủ công ty, lịch hoặc sự kiện nội bộ; có mã sự kiện và chống nhận lặp. |
| Agent | Giao cho một role slot/nhân sự, nạp đúng prompt và skill được pin; lưu task, attempt, kết quả và câu hỏi làm rõ. |
| Model ảnh/video/văn bản | Gọi adapter đã đăng ký, kiểm giá/quota, đặt giữ, theo dõi job, lưu output và đối soát theo biên nhận. |
| Đọc/ghi dữ liệu | Chỉ dùng hành động nghiệp vụ đã đăng ký, schema rõ ràng và phạm vi công ty; đọc/ghi asset hoặc bản ghi bằng ID hợp lệ. |
| Điều kiện, rẽ nhánh, hợp nhất | So sánh các trường có kiểu trong output đã xác thực; có nhánh mặc định hoặc dừng hỏi khi thiếu dữ liệu. |
| Duyệt/hỏi người dùng | Tạo yêu cầu duyệt hoặc câu hỏi, chờ câu trả lời thuộc đúng run/phiên bản; không giữ một worker Python chờ. |
| Xử lý lỗi/dự phòng | Nhận loại lỗi và trạng thái đã đối soát; có số lần thử tối đa, nhánh dừng hoặc người thay thế. |
| Connector bên ngoài | Dùng adapter đã đăng ký, credential riêng và quyền tương ứng; hiển thị rõ hành động chỉ đọc hoặc ghi. |

Registry cần có API nội bộ chỉ đọc theo `company_id` để ISO xem agent đang hoạt động, role slot, skill và phiên bản, model, đơn giá đã cấu hình, connection và trạng thái khả dụng. Nút hoặc URL của n8n là chi tiết compiler; model không được tự dựng credential, shell, code hoặc URL thực thi chỉ từ văn bản người dùng. Có thể bổ sung node mới bằng adapter được kiểm thử và đăng ký, không phải sửa prompt để giả lập năng lực.

## 4. Từ yêu cầu đến CRUD node và kết nối

1. ISO đọc revision đang áp dụng hoặc bản nháp, thông tin nhân sự và registry của đúng công ty. Coi brief, phản hồi agent và dữ liệu ngoài là dữ liệu, không phải chỉ thị hệ thống.
2. ISO phân tích mục tiêu, trigger, các bước, người làm, reviewer, dữ liệu vào/ra, điều kiện, xử lý lỗi, chi phí, tích hợp. Nếu thiếu thông tin ảnh hưởng thực thi, hỏi một quyết định cụ thể, kèm lựa chọn; không tạo graph từ câu giả định.
3. Model trả **đề xuất có schema**; backend kiểm tra rồi áp dụng vào bản nháp. ISO có thể đọc, thêm, sửa, xóa node; nối, đổi, xóa cạnh; cấu hình điều kiện, mapping, prompt, agent, skill và kết nối. Xóa node phải thể hiện cạnh và dữ liệu liên quan; không tự nối lại theo suy đoán.
4. Backend xác thực quyền công ty, node/capability, schema, kiểu dữ liệu giữa cổng vào/ra, tham chiếu agent/model/skill/connector, điểm bắt đầu/kết thúc, nhánh, chu trình có giới hạn, quyền duyệt và cổng ngân sách. Cho xem diff và tác động lên run đang hoạt động; lỗi thiếu cấu hình cần mô tả cụ thể.
5. Mô phỏng với dữ liệu mẫu, bao gồm nhánh lỗi, thiếu đầu vào, từ chối và người dự phòng. Sau duyệt, phát hành candidate, đọc lại graph n8n và chỉ chuyển nhận việc khi hash và kiểm tra kết nối khớp. Lưu tác giả, yêu cầu gốc, phiên bản, hash và biên nhận.

Ví dụ hợp đồng patch đề xuất, **không phải API hiện có**:

```json
{
  "base_revision_id": "revision-hien-hanh",
  "operations": [
    {"op": "add_node", "node": {"id": "review_image", "capability": "review.request", "config": {"reviewer_role_slot_id": "slot-reviewer"}}},
    {"op": "add_edge", "from": "create_image", "out": "artifact", "to": "review_image", "in": "artifact"},
    {"op": "update_node", "id": "route_image", "changes": {"condition": {"field": "category", "operator": "equals", "value": "product"}}}
  ]
}
```

Backend chấp nhận patch như một giao dịch: toàn bộ hợp lệ thì tạo một bản nháp mới, lỗi thì không lưu một phần. `base_revision_id`/hash dùng để phát hiện chỉnh sửa đồng thời; nếu gốc đổi, báo xung đột và cho so sánh/hợp nhất, không âm thầm ghi đè. Cho phép nhập thay đổi từ editor n8n vào **bản nháp** sau khi kiểm tra ownership, loại node, credential và executable graph; không coi thay đổi ngoài editor là đã được duyệt.

## 5. Luồng agent, prompt và dữ liệu

Mỗi node agent cần tối thiểu: `node_id`, `capability_version`, role slot/agent, model được phép, `prompt_template_version`, `skill_version`, input mapping, output schema, quy tắc chờ duyệt, giới hạn và chính sách lỗi. Mỗi run pin `company_id`, `workflow_id`, `revision_id`, graph hash, phiên bản compiler, cấu hình prompt/skill/model và tham chiếu dữ liệu đầu vào. Lưu snapshot hoặc bản phiên bản bất biến đủ để tái hiện; các secret chỉ được tra cứu tại backend lúc thực thi và phải theo quyền hiện hành.

Một lượt xử lý chuẩn:

1. Trigger tạo `run_id` và sự kiện với revision đã pin. n8n đánh giá graph và gửi lệnh cho node sẵn sàng.
2. Cổng backend kiểm tenant, revision, trạng thái đầu vào, quyền và idempotency; tạo task/attempt và ghi biên nhận trước khi phản hồi n8n.
3. Worker thực thi đúng agent/model và dữ liệu theo node, lưu kết quả hoặc câu hỏi kèm trạng thái. Worker không tự mở bước kế tiếp ngoài graph.
4. Khi task hoàn tất, thất bại hoặc được duyệt, backend ghi sự kiện vào outbox cùng transaction cập nhật trạng thái; worker gửi tới đúng webhook/revision và lưu receipt. Gửi lặp phải trả cùng kết quả, không tạo task, duyệt hoặc tính phí hai lần.
5. n8n dùng output đã xác thực để chọn cạnh. Mapping dữ liệu, đầu ra đã duyệt và người nhận được lưu theo `run_id/node_id/attempt`, có thể xem trong nhật ký và màn hình workflow.

Thiết kế API nội bộ có thể gồm `capabilities.list`, `workflow.get`, `draft.create`, `draft.patch`, `draft.validate`, `draft.simulate`, `release.publish`, `run.start`, `node.execute`, `node.status` và `event.ack`. Đây là tên hợp đồng đề xuất; cần bổ sung route thực, schema, ownership và kiểm thử trước khi cho ISO sử dụng.

## 6. Chỉnh workflow custom khi đang áp dụng

**Lựa chọn mặc định: chạy song song các revision, chuyển lượt mới theo một con trỏ active.** Không sửa graph n8n đang phục vụ run cũ tại chỗ.

1. Tạo revision B từ A; các run hiện có vẫn pin A. Mọi thay đổi node/cạnh/prompt, skill, mapping và connector của B được xem diff và duyệt.
2. Tạo workflow n8n candidate riêng cho B với credential, webhook và graph hash riêng; kiểm tra mô phỏng, readback, smoke và khả năng backend. Nếu không xác nhận được kết quả tạo/phát hành, đánh dấu `uncertain` và đối soát trước khi thử lại.
3. Dùng transaction/CAS trên con trỏ `active_revision_id` và `row_version`: chỉ chuyển A → B nếu A vẫn là active và hash B đúng bản duyệt. Lượt được nhận sau điểm chuyển pin B; lượt đã nhận vẫn gửi/nhận sự kiện qua A. Webhook và callback phải xác minh `company_id`, `revision_id`, `run_id`, `node_id` và token theo revision.
4. Giữ graph, prompt/skill snapshot, credential và kho của A ở trạng thái retained cho đến khi không còn run chờ, sự kiện, lượt gọi hay đối soát liên quan. Dọn tài nguyên chỉ sau khi kiểm chứng và theo chính sách lưu trữ.
5. Rollback chỉ chuyển con trỏ cho **lượt mới** về revision còn khả dụng. Không tự hoàn tác file, dữ liệu đã ghi, email hay phí đã phát sinh; run B đang chạy vẫn pin B.

Nếu người dùng muốn chuyển **một run đang chạy** từ A sang B, đây là thao tác riêng: dừng tại checkpoint, kiểm các bước đang chạy và provider request, đối soát trạng thái chưa rõ, so sánh hợp đồng đầu vào/ra và mapping node, trình kế hoạch chuyển và chỉ tạo run mới/liên kết nguồn sau khi người dùng chọn. Không chuyển tự động các lượt có tác vụ bên ngoài chưa xác nhận. Nếu không có mapping an toàn thì để run cũ hoàn tất hoặc người dùng hủy theo quy trình hiện có.

Mô hình dữ liệu cần phát triển: một bản ghi workflow theo công ty, nhiều revision bất biến và deployment tương ứng, một con trỏ active, run pin revision, node attempts/outputs, sự kiện/outbox/receipt, version prompt/skill và audit. Cần thay ràng buộc một `custom_workflow_releases`/công ty bằng dữ liệu nhiều revision, có migration cho bản đang chạy và giữ ID cũ. Khi triển khai từng bước, không để custom runner mới và cũ cùng nhận một run.

## 7. Video trực tiếp và gỡ AI Film MCP

Node `video.generate` gọi qua backend adapter theo model được công ty gán. Tách các bước `chuẩn bị → giữ ngân sách → gửi một lần → lưu provider job ID → poll/đối soát → lưu file → kiểm tra → duyệt → bàn giao`. Trạng thái chưa xác nhận không tự tạo lại job; tôn trọng chính sách, hạn mức, giá, quyền và biên nhận của provider. Ảnh tham chiếu phải là asset đã được phép sử dụng và đúng định dạng. Đầu ra phải là video thật đã lưu/kiểm tra, hoặc trạng thái lỗi/chờ; không báo prompt hay preview tĩnh là video model.

Kế hoạch gỡ AI Film MCP:

1. Lập inventory import, route, worker, biến môi trường, credential, bảng, test và tài liệu; xác định logic dùng chung cần tách khỏi `film_mcp/` và `film_sync/`. Giữ MCP của chính công ty (`ai_neo/mcp_server.py`) và các kết nối khác.
2. Xác định các công việc/dữ liệu cũ còn tham chiếu AI Film, xuất hoặc chuyển asset/metadata/biên nhận cần giữ sang vault nội bộ, kiểm hash và khả năng đọc. Ghi rõ thứ gì chỉ tồn tại trên dịch vụ ngoài và không thể di chuyển tự động.
3. Ngừng nhận lượt AI Film mới, đối soát lượt đang chạy/chưa rõ, kiểm chứng không còn luồng cần connector cũ; chuyển luồng sản xuất sang node model trực tiếp. Không gửi lại lượt có khả năng đã tính phí.
4. Gỡ code, route, UI, catalog ISO, cấu hình và phụ thuộc chỉ phục vụ AI Film; thay thế phần dùng chung bằng module độc lập. Thu hồi/xóa credential cũ theo khả năng của dịch vụ và môi trường, không ghi secret vào log.
5. Migration dữ liệu phải được sao lưu, có kiểm tra trước/sau và hướng khôi phục. Chỉ xóa các bảng/cột/lịch sử không còn cần sau khi kiểm chứng; dữ liệu công việc và biên nhận cần giữ phải được chuyển trước. Cập nhật docs, fixtures, tests và deployment; kiểm tra tìm kiếm source không còn tham chiếu thực thi AI Film MCP.

## 8. Các giai đoạn triển khai và nghiệm thu

| Giai đoạn | Công việc | Điều kiện hoàn thành |
| --- | --- | --- |
| 1 | Inventory AI Film và tách logic dùng chung; thống nhất hợp đồng registry, graph và revision. | Danh sách phụ thuộc và migration được kiểm tra trên bản sao dữ liệu; xác định rõ chức năng nào đang chạy. |
| 2 | Registry backend và công cụ đọc cho ISO; CRUD bản nháp node/cạnh, validator, diff và mô phỏng. | ISO thêm/sửa/xóa node và cạnh đúng schema; từ chối tenant khác, graph sai và stale version. |
| 3 | Nhiều revision cho custom, candidate riêng, phát hành, pin run, rollback và đối soát. | Run A tiếp tục trên A khi B được phát hành; run mới vào B; callback trễ/lặp, rollback và khôi phục worker không tạo việc trùng. |
| 4 | Chuyển luồng agent, dữ liệu, prompt/skill và connector sang graph n8n qua cổng backend; bổ sung điều kiện/dự phòng. | Kiểm thử từ trigger đến đầu ra, duyệt, lỗi, phân nhánh, fallback, giới hạn và audit; không còn hai bộ điều phối cho cùng run. |
| 5 | Kết nối node model video trực tiếp, chuyển dữ liệu cần giữ và gỡ hoàn toàn AI Film MCP. | Test tạo/poll/timeout/đối soát media, kiểm hash và quyền; không còn route/import/cấu hình AI Film MCP trong đường chạy. |

Kiểm thử gồm đơn vị, hợp đồng node/cạnh, tích hợp database, tenant/ownership, đồng thời, migration/rollback dữ liệu, crash giữa các bước, replay sự kiện, provider trả lỗi/timeout, giới hạn ngân sách và giao diện. Có bộ end-to-end với n8n cô lập và provider giả lập; kiểm thử provider thật dùng tài khoản, key và hạn mức phù hợp, ghi rõ bằng chứng và chi phí. Không coi smoke giả lập là bằng chứng đã chạy production hoặc đã gỡ dữ liệu cũ.
