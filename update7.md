# Update 7 — Liêm ISO, tổ chức công ty và workflow n8n

Ngày rà soát: **20/11/2026**. Đối chiếu [Update 5](update5.md), [Update 6](update6.md), source, test và cấu hình deploy hiện hành. Tài liệu này phân biệt phần đã có trong source, phần vừa triển khai và phần còn chờ nghiệm thu. Kế hoạch giảm test Jenkins theo commit đã chuyển sang [Update 8](update8.md).

## 1. Kết luận rà soát

Update 5 đã dựng được tổ chức từ đề án được chủ công ty duyệt: phòng, vai trò, nhân sự, skill, assignment và bảng bước local. `ai_neo/iso/company_builder.py` kiểm cấu trúc và DAG, lưu hash và áp dụng trong một transaction. Lượt này bổ sung graph n8n riêng cho đề án custom **chỉ có tác vụ văn bản, không dùng connector ngoài**: node mở từng task, backend giữ phụ thuộc và duyệt. `ai_neo/iso/spec.py` vẫn là `studio-film/1`; không dùng compiler phim để chạy công ty marketing hoặc một ngành khác.

Update 6 đã có trưởng phòng duyệt, biên bản quyết định trong vault, giữ chi phí cho lượt đánh giá, prompt giới hạn, SSE, điều hướng tới nhân vật và khóa gateway AI Film cũ. `manager_worker.py` đánh giá văn bản và metadata asset; chưa xem/nghe nội dung media. `vault.review_step()` đã tích lũy nhiều asset cho `takes/music/edit`, nhưng chưa biết **đã đủ tất cả asset cần giao** theo shot/cue. Có nút thử lại kiểm duyệt khi lỗi trước khi tạo phiếu provider; khi phiếu đã tồn tại, `retry_manager_review()` vẫn yêu cầu đối soát trước.

Các checklist chưa hoàn thành của Update 5–6 chuyển sang mục 2–3 dưới đây để theo dõi tiếp. Giữ các tài liệu cũ làm đặc tả và lịch sử; không làm lại những phần đã có chỉ vì chúng xuất hiện trong mục tiêu sản phẩm.

**Phân biệt bằng chứng:** có code/test fixture, có biên nhận Jenkins Linux và có nghiệm thu production là ba mức khác nhau. Lượt này chưa có nghiệm thu provider thật, Google OAuth thật hoặc toàn bộ workflow production. Không kết luận hoàn tất chỉ từ `/healthz`.

## 2. Việc tiếp tục từ Update 5

| ID | Ưu tiên | Việc cần làm | Điều kiện hoàn thành |
| --- | --- | --- | --- |
| U5-01 | P0 | Hiển thị khả năng vận hành của đề án trước khi tạo việc. Phân biệt tổ chức đã dựng, model còn thiếu, connector chưa xác minh và runner chưa phát hành. | Đã có bảng theo bước tại Phòng ISO, tóm tắt ở trang công ty và Workflow, dùng cùng preflight với lúc tạo run; form n8n chỉ hiện khi điều kiện local đạt. Cần thêm phép thử model/provider thật trước khi coi các kết nối bên ngoài là đã xác minh. |
| U5-02 | P1 | Lưu yêu cầu bổ sung có cấu trúc: `model/api_key/oauth/manual`, người phụ trách, ghi chú và trạng thái `missing/provided/verified/revoked`. Hỏi rõ các quyết định nghiệp vụ còn thiếu thay vì chỉ dựa vào lịch sử chat. | Chủ/admin cấp thông tin qua form được bảo vệ; verifier kiểm thực tế và thông báo khi đổi trạng thái. Không nhận credential trong chat/mailbox/blueprint. |
| U5-03 | P1 | Sửa đề án, xem diff, tạo revision mới và migration tổ chức đã hoạt động. | Duyệt đúng hash; giữ ID role slot và công việc đang chạy; không ghi đè phòng, nhân sự hoặc skill đã chỉnh. Có test stale hash, đổi người và từ chối migration không tương thích. |
| U5-04 | P0 | Catalog connector, adapter và credential theo tenant. Ưu tiên AI tạo ảnh và Google Docs/Drive cho ca Liêm Marketing. | Có nhập secret an toàn, kiểm kết nối/scope, OAuth callback/refresh/revoke, allowlist endpoint và biên nhận. Thu hồi quyền đưa bước liên quan về chờ cấu hình. Không dùng key của công ty khác. |
| U5-05 | P0 | Compiler/runtime n8n custom cho `agent_task`, `human_review`, `join`, `timer`, `connector_call`, `transform`, `notify`. | DAG đúng; n8n mở bước; callback xác minh company/revision/run và command chống lặp. Có vault riêng, sự kiện bền vững, nhánh song song/join, duyệt, làm lại, timeout và đối soát. Không cho model sinh mã thực thi hoặc URL/credential tùy ý. |
| U5-06 | P0 | Nối runner custom với giá, giữ/thu/hoàn credit, quota và checkpoint. Tái sử dụng cơ chế hiện có ở nơi phù hợp. | Thiếu giá/quota/quyền thì chưa gọi provider. Có receipt theo request; timeout có tác dụng phụ chuyển sang `uncertain`; không gửi lại để đoán kết quả. Backup/restore giữ cả workflow và asset theo revision. |
| U5-07 | P0 | Nghiệm thu custom bằng n8n Docker thật và provider giả lập trước khi mở khách hàng. | Ít nhất hai ngành khác phim, hai tenant, một fork/join, OAuth/API key giả lập, callback trùng/timeout, đổi người, thu hồi quyền, rollback và chi phí/quota. Có kiểm riêng API/UI/webhook/worker. |
| U5-08 | P0 | Rollout production sau khi model, credential và smoke test sẵn sàng. | Có remote workflow ID, graph hash, publish receipt và smoke receipt. Chỉ lúc đó mới hiện `n8n active` và nhận run; giữ lịch sử của revision cũ. |

Luồng marketing cần nghiệm thu: **brief được duyệt → viết bài và tạo ảnh song song → đợi đủ hai kết quả → xuất Google Docs → đánh giá chất lượng**. Kết nối Google Docs phải tạo tài liệu thật trong đúng tài khoản được cấp, lưu document ID và chống tạo trùng khi retry. Không bỏ cổng chặn local để làm luồng này có vẻ đang chạy.

## 3. Việc tiếp tục từ Update 6

| ID | Ưu tiên | Việc cần làm | Điều kiện hoàn thành |
| --- | --- | --- | --- |
| U6-01 | P0 | Manifest đầu ra và cổng kiểm tra đã đủ asset theo bước/shot/segment. | Biết danh sách dự kiến, phiên bản và quan hệ phụ thuộc. Có một clip/ảnh/đoạn nhạc chưa đủ thì chưa mở bước sau; cả duyệt chủ và duyệt trưởng phòng đều kiểm cùng điều kiện. Test đến sai thứ tự, trùng callback, thiếu asset và sửa một shot. |
| U6-02 | P1 | Điều phối tự động đầy đủ media từ shot list. | Lập đủ tác vụ ảnh, video, cue nhạc, subtitle, timeline và master; ghim asset đã duyệt theo từng shot. Kiểm khả năng model, giá và hạn mức trước mỗi lượt. Các form thủ công tiếp tục dùng cho can thiệp có kiểm soát. |
| U6-03 | P0 | Đối soát lượt trưởng phòng đã có phiếu provider hoặc bị đứt giữa receipt và quyết định. | Phân biệt chưa gửi, bị từ chối, đã gửi chưa rõ, đã có kết quả nhưng chưa áp quyết định. Dùng request/provider ID và bằng chứng để phục hồi; giữ/thu/hoàn phí đúng một lần. Nút thử lại hiện tại chỉ xử lý được lỗi chưa tạo phiếu, chưa thay thế được đối soát này. |
| U6-04 | P1 | Kiểm thử SSE direct-film bằng HTTP/browser thật và Nginx Proxy Manager. | Reconnect, nhiều tab, mobile, fallback polling, form đang nhập, phiên hết hạn, mất quyền giữa stream và hết slot đều đúng. Endpoint hiện đã kiểm lại session/quyền trong vòng stream; cần test chứng minh hành vi đó. Test live cũ dùng `studio_plans` không thay thế nghiệm thu direct-film. |
| U6-05 | P1 | Đồng bộ trạng thái direct-film với NPC/văn phòng 3D. | Đúng agent/phòng, đúng `queued/running/review/done`, cả trưởng phòng đang duyệt; không hiện sai người rảnh. Đọc trạng thái có phân quyền từ vault, chỉ chiếu metadata cần thiết; không chép nội dung phim trở lại DB chung. |
| U6-06 | P1 | Bảo toàn thông tin khi giới hạn prompt bước 06 và phim nhiều shot. | Có gói input theo shot hoặc tham chiếu artifact theo trang; kiểm đủ shot/asset trước khi giao. Test tiếng Việt, giới hạn byte JSON, prompt dài và khôi phục worker; không mất shot chỉ vì cắt chuỗi để vừa kích thước. |
| U6-07 | P1/P2 | Giữ nhãn năng lực duyệt đúng với bằng chứng; bổ sung đánh giá nội dung media khi sản phẩm yêu cầu duyệt chất lượng nghệ thuật tự động. | P1: người dùng phân biệt kiểm cấu trúc/provenance với xem ảnh/nghe âm thanh/xem video. P2: model phù hợp thực sự nhận media, có rubric, continuity, kiểm audio/subtitle và quyết định có nguồn. Không coi metadata hợp lệ là chất lượng nghệ thuật đạt. |
| U6-08 | P1 | Rà giao diện/tài liệu còn hướng dẫn gateway cũ như chức năng đang hoạt động. | Trang lịch sử không mời tạo kế hoạch/kết nối Film Studio đã bị khóa. Liên kết và mô tả đúng sản phẩm hiện hành, kể cả công ty custom; không chỉ ẩn route nhưng để form thất bại sau khi gửi. |
| U6-09 | P2, có điều kiện | Dọn module/schema/route/view legacy sau khi xuất và đối soát đủ dữ liệu. | Có inventory và receipt của asset, lượt đang chờ và credit; export/restore thử thành công. Giữ bộ đọc lịch sử hoặc bản export đã kiểm. Không xóa `film_mcp/film_sync` chỉ để test xanh. |
| U6-10 | P0 | Pilot đầy đủ 11 bước với n8n/provider thật và nghiệm thu phát hành. | Phim nhiều shot, lời thoại thật, Whisper, duyệt thủ công/tự động, từ chối/làm lại, budget/credit, callback trùng, proxy SSE, thiếu model, backup/restore và bàn giao MP4/SRT. Lượt có phí chạy riêng với ngân sách được cấp; không đưa vào test mặc định mỗi lần push. |

Phần đã có và cần giữ: giới hạn/quyền duyệt theo mode, biên bản người chịu trách nhiệm, phiếu `review_<step>`, kho revision, khóa gateway luôn false, đóng băng kế hoạch cũ và đường export/migration. Dọn module chỉ sau U6-09; hoàn thiện tự động hóa cần U6-01 trước khi mở rộng U6-02.

## 4. Kiểm tra luồng Liêm ISO → n8n và xóa công ty (20/11/2026)

### 4.1. Vì sao ô nhân sự trống và nút pilot báo lỗi

- Form `/admin/n8n/<company>` từng lọc `agents.system_key=''`. Công ty custom mới tạo chỉ có Liêm ISO nên không có option; admin không thể cấp bản sao. Đã cho Liêm ISO xuất hiện trong danh sách nhân sự phụ trách, kể cả trước khi áp dụng đề án. Bản sao này **chỉ đọc danh sách việc** qua MCP `neo_list_jobs`; nó không điều phối các bước nghiệp vụ.
- `enable_pilot()` từng bắt buộc `studio_profile<>''`, khiến mọi công ty custom bị từ chối. Đã cho phép công ty custom **sau khi** chủ công ty duyệt và áp dụng đề án. Trước đó trang admin hiện rõ điều kiện thay vì để bấm rồi nhận lỗi chung.
- Hai nút trên có mục đích khác nhau: **Cấp bản sao** tạo workflow theo dõi việc và credential riêng; **Bật pilot ISO** cấp quyền phát hành revision phim. Bật pilot không tự tạo graph. Bộ biên dịch revision ISO vẫn chỉ hiểu 11 bước phim (`studio-film/1`). Graph custom văn bản được phát hành bằng nút riêng ở trang quản trị n8n sau khi đề án áp dụng; bản sao theo dõi không thay graph này.
- Kiểm tra local: container `ai-neo-n8n-1` đang chạy; từ `ai-neo-web-1`, API đọc được `liem-studio-master` với 4 node. Lệnh chạy trực tiếp trên host không truy cập được URL nội bộ Docker trong `.env`; phải thử từ container web hoặc n8n. Giao diện Docker đang chạy vẫn dùng image cũ cho tới lần build/cập nhật service kế tiếp.

### 4.2. Hướng dẫn tạo workflow với giao diện hiện tại

**Công ty phim có quy trình 11 bước:**

1. Chủ công ty vào **Phòng ISO**, gửi yêu cầu sửa quy trình. Liêm ISO phải lưu bản nháp; chỉ chat tư vấn thì chưa có revision để phát hành.
2. Mở **Đề xuất và phát hành**, kiểm vị trí/nhân sự và model, chọn **Mô phỏng**, sau đó **Duyệt bản này**. Xem hash, đầu vào/ra, cổng duyệt và các vị trí còn thiếu.
3. Admin vào **Quản trị n8n → công ty**. Nếu muốn bản sao đọc việc, chọn nhân sự và **Cấp bản sao**, rồi **Bật workflow cho chủ công ty**. Đây là workflow theo dõi độc lập, có thể thử tại menu **Workflow n8n**.
4. Admin chọn **Bật pilot ISO cho công ty này**. Chủ công ty quay lại Phòng ISO chọn **Phát hành lên n8n** cho revision đã duyệt. Worker tạo credential, graph, kiểm graph và callback smoke; chỉ khi trạng thái là `active` mới nhận kế hoạch mới qua n8n. Nếu `uncertain`, đối soát thay vì bấm phát hành lại tùy ý.
5. Nếu thiếu cấu hình n8n, kiểm `N8N_INTERNAL_API_URL`, khóa nội bộ của web/worker, `N8N_RUN_SIGNING_KEY`, khóa ISO và khả năng container gọi nhau. Không nhập API key vào chat Liêm ISO hoặc nội dung workflow.

**Công ty custom:**

1. Chủ công ty tạo **Lĩnh vực khác · Workflow custom**, vào Phòng ISO trao đổi mục tiêu, đầu vào/ra, phòng/nhân sự, trách nhiệm, duyệt và bên thứ ba. Liêm ISO phải tạo **đề án** có thể xem, không chỉ trả lời chat.
2. Chủ xem đề án, kiểm connector cần cấp, rồi chọn **Áp dụng đề án**. Lúc đó phòng, agent, skill và các bước local mới được tạo. Gán model văn bản/ảnh phù hợp ở **Model & nhân sự**.
3. Với đề án **chỉ có bước văn bản `custom/script`, không dùng connector ngoài và tất cả bước cần chủ duyệt**, admin mở **Quản trị n8n → công ty → Phát hành graph custom lên n8n**. Graph có webhook và một node HTTP theo mỗi bước; credential callback riêng. Admin kiểm workflow ID, graph đang bật và trạng thái. Nếu phát hành `preparing` sau khi worker bị gián đoạn hoặc `uncertain`, bấm **Đối soát graph custom trên n8n**; hệ thống chỉ nhận đúng một graph cùng tên, credential đã có biên nhận và hash khớp. Thiếu biên nhận credential cần admin kiểm thủ công. **Cấp bản sao** vẫn chỉ là workflow đọc việc riêng.
4. Chủ công ty gán model văn bản đang bật cho từng phòng, vào **Phòng ISO → Chạy workflow custom qua n8n**, nhập brief. Bản runner này chỉ nhận model local hoặc model từ xa đã xác nhận miễn phí; model có phí chờ cổng giữ/thu credit U5-06. Backend tạo task ở trạng thái `planned`, gửi run ID đến n8n; node xác thực mở task tương ứng. Backend tra nhân sự theo role slot hiện tại, chặn bước sau tới khi mọi task nguồn đã được chủ duyệt. Gửi lặp cùng `run_id/step_key` không tạo việc mới. Chỉ sau khi **mọi bước có callback** lượt mới ở `dispatched` và worker mới nhận việc. Nếu webhook trả thành công nhưng thiếu callback, run ở `uncertain`, công việc đã mở vẫn chờ; chủ kiểm execution rồi dùng **Đối soát biên nhận** tại Phòng ISO khi tất cả node đã có callback. Không gửi lại provider để đoán kết quả.
   Bảng **Khả năng vận hành** trên trang Phòng ISO chỉ rõ từng bước đang thiếu nhân sự, model, credential model, xác nhận giá, adapter hay graph. Nút chạy chỉ xuất hiện khi kiểm tra local đạt; backend kiểm lại trước khi gọi n8n. Bảng không thay thế phép thử kết nối model/provider thật.
5. Bước có connector/API key/OAuth vẫn bị chặn phát hành vì adapter và đối soát provider chưa hoàn thành. Cần làm tiếp U5-02–U5-08 để hỗ trợ các workflow nhiều loại bước, kho riêng và smoke n8n thật. Không dùng key trong chat hoặc JSON graph.

### 4.3. Xóa công ty và nhật ký admin

- Chủ công ty mở **Model & nhân sự → Xóa công ty**, nhập đúng tên rồi gửi. Admin có thể xóa công ty của user tại **Quản trị n8n → công ty → Xóa công ty và dữ liệu**. Người không sở hữu và không là admin không xóa được. Nếu còn job/lease worker hoặc lượt provider/phát hành chưa đối soát, hệ thống dừng và yêu cầu đợi/đối soát.
- Trước khi xóa local, backend thu hồi workflow và credential n8n **do Studio quản lý** cho cả bản sao theo dõi và revision ISO. Lỗi API n8n chặn thao tác; lần thử sau có thể tiếp tục nếu một số tài nguyên đã được xóa. Liên kết nháp do admin tự nhập không chứng minh quyền sở hữu nên không tự xóa workflow ngoài n8n.
- Sau đó xóa dữ liệu theo `company_id`, gồm workflow, job nền, token, phòng/nhân sự, model, billing và bản ghi liên quan; xóa thư mục `workflows/<company_id>`, `artifacts/<company_id>`, `videos/<company_id>`, `exports/<company_id>` và avatar GLB của công ty. Cơ sở dữ liệu chỉ giữ metadata sự kiện ISO/guardrail/n8n/agent và bản tổng kết số hàng đã xóa trong `deleted_company_logs` không có khóa ngoại về công ty.
- Chỉ admin xem `/admin/deleted-companies` từ **Quản trị n8n**. Không lưu prompt, kết quả công việc, API key hoặc media vào nhật ký giữ lại. Cần backup trước khi xóa nếu muốn khôi phục nội dung; thao tác xóa không có nút hoàn tác.

**Nghiệm thu local:** test HTTP quyền owner/admin/khách, công ty custom có ba phòng hệ thống, pilot trước/sau áp dụng đề án, job/lease và file bị xóa, khóa ngoại sạch, remote cleanup lỗi thì local còn nguyên. Chưa chạy thử xóa tài nguyên n8n production hoặc nghiệm thu khi có request provider đang gửi/đối soát; cần rà và khóa luồng này trước khi cho xóa công ty đang sản xuất.

## 5. Tổ chức mặc định và phạm vi quản trị

- Khi tạo công ty, backend bảo đảm đúng một phòng hệ thống cho mỗi khóa `iso`, `it`, `deputy`, với một vai trò và agent hoạt động tương ứng: Liêm ISO, Liêm IT, Liêm Phó Giám Đốc. Tạo lại Store/migrate không nhân đôi; không nhận phòng do user đặt trùng tên làm phòng hệ thống. Ba phòng này tồn tại trước khi áp dụng đề án chuyên môn.
- Admin phát hành riêng skill hệ thống cho cả ba agent; chủ công ty chỉ đọc các bản này. Bản sửa skill Phó Giám Đốc đi qua cổng guardrail Liêm IT trước khi admin phát hành. Skill nghiệp vụ do Liêm ISO soạn theo mục tiêu, gồm mục tiêu, trách nhiệm, đầu vào/ra, các bước chuyên môn, kiểm chất lượng, xử lý lỗi, bàn giao và điều kiện cần hỏi/phối hợp. Chủ công ty duyệt hash đề án trước khi hệ thống tuyển agent và tạo skill.
- Phó Giám Đốc chịu trách nhiệm đánh giá năng lực phòng chuyên môn sau khi có công việc thật. Chủ công ty chọn model văn bản và hạn mức cho vai trò này; agent phụ trách luôn là Liêm Phó Giám Đốc. Admin quản lý *skill của chính Phó Giám Đốc* bằng màn quản trị hệ thống.
- Chỉ giữ bản hiện hành và **hai bản cũ** của skill phòng và skill hệ thống; mỗi công việc đang chạy có snapshot skill đã dùng nên không đổi giữa lượt. Version mới chỉ sinh khi chủ công ty duyệt nội dung đã đổi hoặc đề xuất, không theo ngày; lưu lại nội dung y hệt không tăng version.

## 6. Quy trình Liêm ISO dựng công ty custom

1. Chủ công ty gán model văn bản cho Phòng ISO, rồi nói mục tiêu, đối tượng, sản phẩm cần bàn giao và điều kiện thành công với Liêm ISO. ISO hỏi từng thông tin còn thiếu và cho 2–3 lựa chọn gợi ý cùng ô nhập tự do. Không nhận API key/token trong chat.
2. ISO lập đề án có tối đa 8 phòng chuyên môn, 6 vai trò mỗi phòng, 30 bước. Mỗi bước ghi `key`, người phụ trách theo `role_key`, loại tác vụ, `depends_on`, đầu vào, đầu ra, yêu cầu duyệt và connector. Validator kiểm key, trùng tên, role hợp lệ, DAG không chu trình, giá trị bí mật. Ghi hash để duyệt đúng bản đã xem.
3. Chủ công ty duyệt. Một transaction tạo phòng, role, agent tuyển dụng, skill phòng, skill nhân sự, role slot, người được gán và bước local. Không ghi đè tổ chức đã có. Sau đó gán model cho phòng; nếu công ty custom hỏi nhân viên chuyên môn khi phòng chưa có model văn bản đang bật, nhân viên trả rõ đường dẫn cấu hình và không tự giao việc.
4. Admin cấp connector theo tenant bằng form bảo vệ, xác thực scope và thử kết nối; ISO kiểm graph và chuẩn bị phát hành n8n. Phải có remote workflow ID, graph hash, version, smoke receipt, credential riêng và trạng thái active trước khi nhận run. Bản sao `neo_list_jobs` chỉ để giám sát, không thay thế quy trình này.

### 6.1. Hợp đồng n8n ↔ backend cần hoàn tất

`Webhook nhận run → node cho từng bước/agent → callback xác thực → backend nhận việc/duyệt → event mở bước kế`. Node giữ `company_id`, `revision_id`, `run_id`, `step_key` và role slot; backend tra người đang được gán tại thời điểm nhận việc. Không để n8n hoặc model tự chọn agent ID, URL, mã lệnh, credential. `command_id` và receipt phải chống gọi lặp; dữ liệu riêng ở `workflows/<company_id>/<revision_id>`. Nhánh song song chỉ join khi **mọi** đầu ra cần thiết đã duyệt. Callback sai công ty/revision/run hoặc tới muộn bị từ chối. Timeout có thể đã gây tác dụng phụ phải giữ `uncertain` để đối soát; không tự retry provider.

Ví dụ workflow marketing: `brief (tư vấn, chủ duyệt)` → song song `bài viết (nội dung)` + `ảnh (thiết kế)` → `join` chờ hai kết quả đã duyệt → `Google Docs (connector có OAuth đúng tenant)` → `QA (trưởng phòng/chủ duyệt)` → bàn giao. Mỗi node có đầu vào/ra và người chịu trách nhiệm hiện trên trang ISO. Nếu thiếu model/connector/giá/quota, chỉ bước tương ứng ở trạng thái chờ, không báo chạy thành công.

### 6.2. Phối hợp nội bộ trước khi hỏi user

Nhân viên gặp thiếu thông tin phải lập câu hỏi có `run_id`, `step_key`, dữ kiện đã biết, phòng được hỏi, hạn phản hồi. Ưu tiên phòng tạo đầu vào, phòng nghiệp vụ liên quan, ISO cho quy trình, IT cho model/connector/policy, Phó Giám Đốc cho chất lượng. Lưu câu hỏi và phản hồi trong luồng công việc cùng công ty; chỉ thông tin chưa giải được sau khi kiểm các phòng này mới gửi user, kèm 2–3 lựa chọn và ô nhập. Giới hạn số vòng, chặn tự hỏi qua lại vô hạn và không để phòng khác cấp quyền thay chủ/admin.

## 7. Quy tắc cải tiến skill của Phó Giám Đốc

- Lịch tự động bỏ qua phòng chưa có `skill_executions` gắn với công việc thật (`work` hoặc `office_task`). Một lỗi hạ tầng, thiếu model/credential/budget không phải lý do tạo skill mới.
- Sau khi skill đã được dùng, chỉ mở một đề xuất nếu có kết quả bị từ chối, nhiều góp ý liên quan hoặc cùng công việc hỏi user lặp lại. Không mở yêu cầu mới khi bản chờ duyệt chưa xử lý; hash bằng chứng tránh lặp; hạn mức model/ngân sách vẫn áp dụng.
- Phó Giám Đốc thu thập bằng chứng từ công việc, trao đổi với phòng liên quan và phân biệt thiếu brief, thiếu công cụ với sai chuyên môn. Bản nháp có diff và lý do, **luôn chờ chủ công ty duyệt**. Chỉ sau duyệt mới tăng version; bản cũ thứ ba được dọn. Admin mới được sửa skill ISO/IT/Phó Giám Đốc.

## 8. Trạng thái triển khai và việc còn thiếu

| Hạng mục | Trạng thái trong source hiện tại | Việc tiếp |
| --- | --- | --- |
| Ba phòng/agent hệ thống idempotent và skill Phó Giám Đốc do admin phát hành | Đã lập trình, test local | Kiểm dữ liệu cũ và deploy image mới |
| ISO soạn/duyệt đề án, tuyển người, tạo skill và bảng bước local | Đã có từ Update 5; bổ sung chặn tên phòng hệ thống | Nghiệm thu nhiều ngành, sửa revision đã hoạt động |
| Công ty custom chat với nhân viên thiếu model | Đã lập trình cho mọi agent công ty custom, gồm ISO/IT; Phó Giám Đốc đọc model riêng ở Skill phòng ban | Bổ sung hiển thị readiness toàn công ty |
| Khả năng vận hành đề án custom theo bước | Đã có bảng tại Phòng ISO, tóm tắt ở trang công ty/Workflow và cùng cổng kiểm tra với lúc tạo run; chỉ hiện form chạy khi đủ điều kiện local | Xác minh model/provider bằng phép thử riêng |
| Cải tiến skill theo bằng chứng, chờ duyệt, giữ hai bản cũ | Đã lập trình cổng dùng skill thật, từ chối/góp ý/hỏi lặp và dừng auto apply | Nghiệm thu dữ liệu thật; lọc lỗi hạ tầng sâu hơn |
| Cải tiến riêng skill từng nhân sự | Đã có skill cá nhân, snapshot theo công việc, bằng chứng chỉ của người đó, đề xuất chờ chủ duyệt và tối đa ba version (hiện tại + hai cũ) | Kiểm thêm với dữ liệu sản xuất sau deploy |
| Hỏi phòng liên quan trước user | Office task của graph ISO custom đã dùng child task và mailbox. Direct-film có câu hỏi trong vault revision, hỏi agent phòng liên quan tối đa hai lượt, lưu phiếu provider/biên nhận, quay lại bước gốc; khi không giải được thì hiện lựa chọn gợi ý và ô tự nhập | Nghiệm thu n8n/provider thật; kế hoạch studio cũ đã đóng băng vẫn giữ màn trả lời lịch sử |
| Compiler/runtime n8n custom, connector và callback | Đã có graph và callback xác thực cho bước văn bản cần chủ duyệt, không connector; backend giữ DAG/duyệt. Chỉ mở worker khi đủ callback; run thiếu biên nhận giữ `uncertain` và có nút đối soát. Đã tạo/publish/readback và gửi webhook qua hai node `brief → report` trên n8n Docker local với callback tạm; hash và run ID khớp, tài nguyên smoke đã xóa. Chưa chạy end-to-end với backend Docker image mới hoặc adapter connector | Làm tiếp U5-02–U5-08, test hai ngành và hai tenant |
| Cổng media, đối soát manager và nghiệm thu direct-film | Đã thêm manifest shot, kiểm đủ asset, điều phối media tự động ở mode trưởng phòng, phục hồi quyết định từ biên nhận, đối soát credit thực tế, chiếu trạng thái NPC và nhãn kiểm duyệt theo chứng cứ | Các cổng U6 còn lại, nhất là provider/n8n/proxy thật, phải nghiệm thu trước khi phát hành |
| Jenkins chọn test theo commit | Chuyển sang [Update 8](update8.md) | Không nằm trong lượt chức năng này |

### Checklist có thể nghiệm thu

- [x] Công ty mới có ba phòng ISO/IT/Phó Giám Đốc và ba agent hệ thống; mở DB lại không nhân đôi.
- [x] Admin phát hành skill Phó Giám Đốc riêng; chủ công ty không sửa skill hệ thống.
- [x] Nhân viên chuyên môn công ty custom báo thiếu model văn bản trước khi nhận việc; chat không gọi model local trong tình huống này.
- [x] Phó Giám Đốc tự rà chỉ khi version skill đã dùng và có bằng chứng chất lượng; đề xuất chờ duyệt, giữ hai bản cũ.
- [x] Office task hỏi phòng cùng công ty có model trước; trả lời nội bộ quay lại việc gốc; không có lời giải thì hỏi chủ qua mailbox với lựa chọn gợi ý và ô nhập tự do.
- [x] Chuyển thiết kế Jenkins chọn test theo commit sang `update8.md`, không chỉnh Jenkinsfile.
- [x] Đề án custom chỉ có bước văn bản cần chủ duyệt, không connector có graph n8n theo bước, credential riêng và callback chống lặp; task backend giữ phụ thuộc và duyệt.
- [x] Phòng ISO, trang công ty và Workflow phân biệt đề án đã áp dụng, trạng thái n8n, nhân sự/model/credential/giá và adapter; form chạy n8n bị ẩn khi thiếu điều kiện local, backend kiểm lại trước khi gọi n8n.
- [x] HTTP 200 từ n8n không đủ để đánh dấu đã giao: mọi bước phải có callback; worker chờ, lượt thiếu biên nhận thành `uncertain` và chủ có thể đối soát sau khi callback đến đủ.
- [ ] Adapter connector, nhiều loại bước, kho revision riêng, smoke n8n Docker thật và đối soát đủ U5-02–U5-08.
- [x] Vòng cải tiến skill riêng từng nhân sự dựa trên lỗi việc của chính người đó, có duyệt và giữ hai bản cũ (đã kiểm bằng fixture; chưa nghiệm thu dữ liệu thật).
- [x] Workflow ISO custom trên n8n và direct-film đang hoạt động dùng protocol hỏi nội bộ, có gợi ý lựa chọn và ô nhập khi buộc hỏi user (studio plan cũ đang đóng băng).
- [ ] Hoàn tất các cổng media, đối soát và nghiệm thu direct-film U6-01–U6-10.

### Tiến độ direct-film U6 trong lượt 20/11/2026

| ID | Trong source sau lượt này | Còn cần trước khi đánh dấu xong |
| --- | --- | --- |
| U6-01 | Shot list có manifest có thứ tự; `takes/edit/music` cần đúng một asset mỗi shot, master đúng thứ tự. Chủ và trưởng phòng dùng cùng cổng; trưởng phòng không gọi model khi thiếu asset. Chủ có thể thay một asset trong bản nháp, giữ nguyên asset các shot khác. | Làm lại shot đã duyệt ở mode trưởng phòng, manifest cho ảnh/cue theo segment; test callback trùng trong pilot. |
| U6-02 | Worker mode trưởng phòng đọc manifest để dựng code shot/gọi video, xếp Whisper, Lyria và ghép master; kiểm profile và budget qua các API hiện có. | Tạo ảnh riêng theo shot và kế hoạch media/timeline chi tiết; nghiệm thu provider thật và phục hồi các ca bất định. |
| U6-03 | Quyết định trưởng phòng được lưu cùng biên nhận rồi áp lại khi worker đứt; lỗi từ chối trước gửi có nút thử lại. Credit thu theo `actual_usd` nếu có, tối đa mức đã giữ, và quyết toán một lần. | Đối soát từ provider khi POST đã gửi nhưng không rõ kết quả; đối chiếu invoice trường hợp provider vượt dự trù. |
| U6-04 | SSE đã có kiểm session/quyền khi stream, `X-Accel-Buffering: no`, reconnect và polling dự phòng trong JS. | Chạy test HTTP/browser qua Nginx Proxy Manager thật: nhiều tab, mobile, hết slot, mất quyền/phiên và form đang nhập. |
| U6-05 | NPC hiển thị agent đang nhận/dựng/chờ/duyệt từ metadata vault, cả trưởng phòng mode tự động; kiểm quyền bằng chủ công ty. | Nghiệm thu trên văn phòng 3D đang deploy. |
| U6-06 | Bước ghép dùng toàn manifest có cấu trúc hoặc báo quá lớn rõ ràng, không âm thầm cắt shot; giới hạn 25 KB và yêu cầu chia run. | Chia gói theo shot/trang để hỗ trợ manifest dài hơn 25 KB, kiểm worker khôi phục. |
| U6-07 | UI và prompt kiểm duyệt ghi rõ trưởng phòng chỉ xem văn bản/metadata, không đánh giá nội dung ảnh/âm thanh/video. | Tích hợp model media/rubric khi yêu cầu duyệt chất lượng nghệ thuật tự động. |
| U6-08 | Đã sửa các nhãn model cũ trong một số trang. | Rà tất cả route, link và tài liệu còn mời dùng gateway đã khóa. |
| U6-09 | Vẫn giữ dữ liệu/module lịch sử; backup/restore revision có kiểm hash. | Inventory và export/restore thử toàn bộ dữ liệu AI Film cũ, rồi mới dọn module. |
| U6-10 | Test fixture local đã chạy cho cổng manifest, hỏi nội bộ, skill, biên nhận manager, credit và tenant. | Pilot 11 bước với n8n, model video, Lyria, Whisper, proxy và file MP4/SRT thật; chưa có bằng chứng phát hành. |

Không tự đánh dấu U6 hoàn tất từ fixture. Cần cấu hình provider và quyền API n8n hợp lệ rồi chạy pilot có ngân sách riêng; API ISO n8n ở môi trường local gần nhất trả `403` khi đọc `/api/v1/workflows`. Giữ nguyên các lượt `uncertain` để đối soát, không gửi lại khi chưa có bằng chứng.

## 8. Mailbox trên menu công ty (20/11/2026)

- [x] Thêm lối mở Mailbox trên header của từng công ty và submenu công ty đang chọn; nhấp vào sẽ mở thẳng hộp thư trong văn phòng 3D.
- [x] Hiển thị số chuỗi thư chưa đọc trên từng công ty; tự cập nhật khi đang mở trang. Số chỉ lấy từ công ty của tài khoản đăng nhập, không tải nội dung thư để cập nhật menu.
- [x] Thư do chính chủ công ty trả lời không tính là thư mới; có kiểm thử quyền giữa các tài khoản và trạng thái sau khi đánh dấu đã đọc.

## 9. Workflow và lương cho ba phòng hệ thống (20/11/2026)

- [x] Công ty tạo mới có một workflow điều hành riêng với ba vị trí đã gán đúng Liêm ISO, Liêm IT và Liêm Phó Giám Đốc. Worker tự tạo credential riêng, graph n8n ISO → IT → Phó Giám Đốc và bật lịch kiểm tra 15 phút khi API n8n, khóa chạy và địa chỉ callback đã được cấu hình. Công ty cũ có nút cấp bổ sung trong **Quản trị n8n**.
- [x] Các node gọi callback nội bộ bằng khóa dẫn xuất theo công ty, trả tình trạng cần chú ý của phòng; không tự duyệt, sửa skill, chạy model hay phát sinh phí API. Nếu thiếu cấu hình, trạng thái `pending` hiển thị lý do. Nếu yêu cầu tạo remote có kết quả không chắc chắn, trạng thái `uncertain` dừng cấp lại để admin đối soát, tránh tạo bản sao trùng.
- [x] Ba nhân sự hệ thống nhận 1 Liem Coin mỗi phút tính từ mốc bắt đầu của họ. Worker lưu mốc phút theo agent và gộp phút còn thiếu vào một bút toán khi chạy lại; giao dịch đồng thời không trả trùng. Đây là xu mô phỏng, không trừ ví chủ công ty.
- [x] Đưa lối **Xóa công ty** ra trang công ty và menu, liên kết thẳng tới form xác nhận hiển thị trong **Model & nhân sự**. Xóa thu hồi cả graph và credential n8n của workflow ba phòng khi đã cấp; chỉ giữ metadata nhật ký admin như quy trình xóa đã có.
- [ ] Kiểm thử phát hành và lịch chạy trên n8n Docker thật. Local chỉ kiểm tra graph, callback, lương, quyền và xóa bằng fixture/mô phỏng API.
  Hiện khóa `N8N_INTERNAL_API_KEY` trên máy local bị n8n trả HTTP 403 ngay với `GET /api/v1/workflows`; cần thay khóa có quyền API phù hợp rồi thử lại. Worker giữ trạng thái chờ và không tạo tài nguyên remote khi bước kiểm tra này thất bại.
