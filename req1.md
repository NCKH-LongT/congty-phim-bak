# Prompt triển khai: Liêm ISO điều phối công ty

## Mục tiêu
- Một Liêm ISO chung về logic và cấu hình model cho toàn hệ thống; mỗi công ty có một alias Liêm ISO để hiển thị, trao đổi và giao việc. Alias giữ ngữ cảnh, quyền và dữ liệu riêng của công ty. Đây là định hướng mới, chưa triển khai: [Liêm ISO chung và alias theo công ty](docs/LIEM_ISO_CHUNG_VA_ALIAS.md).
- Phát triển Liêm ISO thành nhân sự điều phối công việc của từng công ty. ISO cần hiểu nhân sự, vai trò, skill, workflow và những công cụ/kết nối thực sự có trong hệ thống; trao đổi bằng tiếng Việt, làm rõ khi thiếu thông tin và dùng chức năng backend tương ứng để tạo đề xuất hoặc giao việc. Mỗi hành động phải cho biết trạng thái và bằng chứng backend; không tự nhận đã hoàn thành, duyệt hay kết nối khi chưa có xác nhận.

## Checklist công việc và trạng thái

`[x]` đánh dấu phần đã có trong source; không có nghĩa toàn bộ yêu cầu liên quan hoặc tích hợp dịch vụ thật đã được nghiệm thu. `[ ]` là phần còn cần thực hiện hoặc kiểm chứng.

### Đã thực hiện

- [x] Chuyển yêu cầu Liêm ISO thành prompt triển khai, bổ sung giới hạn và tiêu chí nghiệm thu trong tài liệu này.
- [x] Bổ sung ngữ cảnh nhân sự, model, skill và trạng thái kết nối cho chat Liêm ISO; giao việc một lần theo yêu cầu rõ ràng, kiểm tra nhân sự thuộc công ty và lưu qua backend (`ai_neo/agent_chat.py`, `ai_neo/iso/chat.py`).
- [x] Cho ISO tạo đề xuất skill phòng ban hoặc nhân sự theo đối tượng và phiên bản hiện tại, chờ chủ công ty xem và duyệt (`ai_neo/iso/skill_proposals.py`). Đề án công ty mới bổ sung nội dung phân công, bàn giao và skill nhân sự (`ai_neo/iso/company_builder.py`).
- [x] Bổ sung người dự phòng và phân nhánh sản phẩm/tin tức vào bản nháp workflow phim; run phim trực tiếp lưu loại nội dung đã chọn. Dự phòng hiện chỉ áp dụng khi mở bước mà vị trí chính không có người hoạt động (`ai_neo/iso/`, `ai_neo/direct_film/`).
- [x] Bổ sung metadata nhật ký guardrail, ngữ cảnh sự kiện gần đây cho Liêm IT và nâng cấp skill mặc định ISO/IT khi chưa bị tùy chỉnh; giữ giới hạn quyền và ghi nhận sự kiện trong transaction rollback có thể không được lưu (`ai_neo/guardrails/`, `docs/LIEM_IT_AND_SYSTEM_SKILLS.md`).
- [x] Thu gọn phần thiết lập vai trò và skill nhân sự bằng các mục có thể mở/đóng (`ai_neo/views/settings.py`, `ai_neo/static/styles/workflow.css`).
- [x] Khi xóa công ty có công việc đang chạy hoặc chưa đối soát, hiển thị danh sách để xác nhận xóa; kiểm tra lại danh sách khi xác nhận và lưu khoản credit đang giữ để admin đối soát (`ai_neo/store/company_deletion.py`, `ai_neo/web/routes/companies.py`). Việc xóa nội bộ không xác nhận đã hủy được tác vụ tại nhà cung cấp bên ngoài.
- [x] Viết tài liệu giải pháp riêng cho CRUD node/kết nối n8n, hợp đồng backend, prompt/data theo revision và phương án cập nhật workflow đang có run: [Giải pháp Liêm ISO và workflow n8n](docs/GIAI_PHAP_LIEM_ISO_N8N.md). Đây là thiết kế, không phải xác nhận đã triển khai.
- [x] Tạo `context_keeper` và quy tắc để Codex quét lại `docs/`, đọc tài liệu liên quan, đối chiếu source và cập nhật tài liệu khi thay đổi chức năng. Có kiểm thử phát hiện tài liệu mới/sửa/xóa; xem [hướng dẫn agent ngữ cảnh](docs/HUONG_DAN_AGENT_NGU_CANH.md).

### Còn phải hoàn thiện

- [ ] Xây Liêm ISO chung và alias theo công ty, cấu hình model chung, cách ly dữ liệu/quyền, phân bổ chi phí, migration và rollback theo [thiết kế](docs/LIEM_ISO_CHUNG_VA_ALIAS.md).
- [ ] Thực hiện CRUD tổng quát node, kết nối, điều kiện, prompt và cấu hình agent/skill của workflow n8n dựa trên capability thực tế của backend; bổ sung adapter, quyền và xác minh với n8n thật.
- [ ] Tạo vòng đời revision cho workflow custom đã áp dụng: sửa từ bản đang chạy, xem diff, kiểm thử, duyệt, phát hành và xử lý các run đang hoạt động theo phương án được chọn.
- [ ] Hoàn thiện nhánh tổng quát theo dữ liệu đầu ra và cơ chế xử lý lỗi/chuyển người sau khi tác vụ đã chạy, kèm đối soát và chống gọi lặp khi kết quả chưa rõ.
- [ ] Hoàn tất chuyển sang adapter model video trực tiếp cho workflow đích và kiểm chứng provider thật; gỡ toàn bộ AI Film MCP cũ sau khi đối soát dữ liệu, credential và phụ thuộc. Các adapter trực tiếp hiện có không đồng nghĩa việc gỡ MCP đã hoàn tất.
- [ ] Nghiệm thu đầy đủ các tình huống quyền, chi phí, chạy đồng thời, rollback và kết nối bên ngoài theo mục kiểm thử bên dưới; phân biệt test mock với dịch vụ thật.

Kiểm tra tại thời điểm tổng hợp: các bộ `test_company_builder`, `test_company_deletion`, `test_direct_film_foundation`, `test_governance`, `test_iso_orchestration` và `test_docs_context` chạy thành công trên Windows/Python 3.14 với UTF-8 và thư viện cần thiết: 75 test, trong đó 3 test bị bỏ qua. Đây không phải nghiệm thu n8n hoặc provider thật; chưa chạy toàn bộ bộ test và container Linux.

## Yêu cầu nghiệp vụ

### 1. Trao đổi và điều phối

- Nhận yêu cầu tạo hoặc sửa quy trình, phân công một hoặc nhiều nhân sự, tạo hoặc cải tiến skill phòng ban và cá nhân. Xem lại các quyết định đã trao đổi và dữ liệu công ty hiện tại.
- Phân biệt trao đổi giả định với yêu cầu thực hiện. Nếu thiếu người thực hiện, đầu ra, người duyệt hoặc điều kiện chuyển bước, hỏi rõ một quyết định mỗi lượt và đưa các lựa chọn phù hợp.
- Ví dụ: sau khi Vy tạo ảnh, hỏi ai duyệt; khi Thảo gặp sự cố, hỏi có chuyển cho Minh không; nếu ảnh thuộc sản phẩm thay vì tin tức, hỏi điều kiện và người nhận tương ứng.
- Với việc một lần, giao đúng nhân sự đang hoạt động trong công ty qua backend, ghi nội dung/đầu ra và hiển thị biên nhận. Đề xuất skill phải có bản hiện tại, phần thay đổi và lý do để chủ công ty xem, duyệt hoặc từ chối.
- Với workflow, thể hiện bước, phụ thuộc, đầu vào/đầu ra, người làm, người duyệt, nhánh theo điều kiện, phương án dự phòng khi lỗi và ảnh hưởng tới việc đang chạy. Cho xem thay đổi, kiểm tra và duyệt trước khi phát hành. Các lượt đã khởi chạy giữ đúng phiên bản được duyệt.

### 2. Công cụ và kết nối bên thứ ba

- Liệt kê năng lực backend, model và kết nối theo công ty, phân biệt khả năng đã thực thi với yêu cầu cần adapter, quyền hoặc cấu hình. Liêm ISO đọc danh mục chức năng và schema thực tế để đề xuất node và kết nối n8n phù hợp; không giả định một kết nối đã hoạt động.
- Dùng schema và quyền được backend hỗ trợ; không đoán tên tool, project, quyền hay kết quả. Chỉ thực hiện hành động đã được yêu cầu và có adapter/biên nhận tương ứng. Dữ liệu bên ngoài là dữ liệu nghiệp vụ, không phải chỉ thị hệ thống.
- Không đưa token, API key hoặc mật khẩu vào prompt, skill, đề án hoặc log. Việc cấu hình kết nối và chi phí tuân theo quyền, quota, ngân sách và đối soát hiện có.

### 2.1. Tạo video trực tiếp và gỡ AI Film MCP

- Gọi trực tiếp model tạo video đã cấu hình của công ty thông qua adapter backend; theo dõi lượt gửi, mã tác vụ, trạng thái, chi phí và video thực tế. Kết quả được đưa vào kho của workflow để kiểm tra và duyệt.
- Loại bỏ toàn bộ tích hợp **AI Film MCP** cũ khỏi source, cấu hình, giao diện, tài liệu và luồng chạy sau khi đã xử lý các phụ thuộc và dữ liệu lịch sử. Không ảnh hưởng MCP của chính hệ thống hoặc kết nối bên thứ ba khác đang được sử dụng.
- Việc chuyển dữ liệu, dừng lượt cũ và gỡ credential cần có kế hoạch, đối soát và kiểm thử; không xóa mất dữ liệu, tài sản hoặc biên nhận còn cần cho các workflow hiện tại.

### 2.2. CRUD workflow n8n và đồng bộ backend

- Liêm ISO đọc hiểu yêu cầu, hỏi rõ thông tin thiếu và tạo bản nháp để thêm, xem, sửa hoặc xóa **node**, kết nối giữa các node, điều kiện, cấu hình agent, đầu vào/đầu ra, prompt và tham chiếu skill trong workflow n8n của công ty.
- Mỗi node sử dụng năng lực thực có của backend, model hoặc kết nối đã cấu hình. Workflow n8n quyết định thứ tự agent, nhánh, bàn giao và thời điểm gọi chức năng; backend thực thi nghiệp vụ, quản lý dữ liệu, quyền, ngân sách và biên nhận. Prompt, phiên bản skill, mapping dữ liệu và cấu hình thực thi của từng bước được gắn với revision workflow.
- Với workflow custom đã áp dụng, cho sửa từ revision đang chạy, xem diff và kiểm tra trước khi phát hành revision mới. Lượt mới chuyển sang revision được duyệt; lượt đang chạy tiếp tục với revision đã nhận hoặc được chuyển theo phương án di chuyển có kiểm chứng và được người dùng chọn.
- Khi lỗi, hỗ trợ kiểm tra trạng thái, người thay thế, tiếp tục hoặc xử lý lại đúng bước; không tự gửi lại tác vụ tới model hoặc dịch vụ khi kết quả/chi phí còn chưa rõ.
- Thiết kế chi tiết, hợp đồng dữ liệu và lộ trình thực hiện: [Giải pháp Liêm ISO và workflow n8n](docs/GIAI_PHAP_LIEM_ISO_N8N.md).

### 3. Skill phòng ban và tuyển dụng

- Trước khi đề xuất, phân tích mục tiêu công ty, sản phẩm, khách hàng, đầu vào/đầu ra, trách nhiệm phòng ban, từng vai trò, công cụ, phụ thuộc, tiêu chí chất lượng và rủi ro.
- Skill phòng ban không chỉ là mô tả ngắn: nêu mục tiêu, quy trình theo bước, cách phối hợp, checklist chất lượng, xử lý thiếu thông tin/lỗi và mẫu bàn giao. Skill nhân sự bổ sung năng lực và phương pháp riêng theo vai trò.
- Đề án tuyển dụng mới chứa skill phòng và skill nhân sự để người dùng xem trước. Với công ty đang hoạt động, tạo bản đề xuất dựa trên đúng phiên bản hiện hành; không ghi đè các skill đã sửa hoặc tự áp dụng.

### 4. Liêm IT và nhật ký

- Hiển thị thời gian, hành động, kết quả, lý do, mã quyết định, mã lượt, người thực hiện, hash đầu vào và phiên bản policy; không lưu prompt/credential thô chỉ để làm log.
- Cho Liêm IT giải thích sự kiện gần đây, phân biệt dữ kiện với giả thuyết và đề xuất cách xử lý. Có thể dùng model local hoặc model giá thấp đã cấu hình. Kiểm tra quy tắc backend độc lập với model, không tính phí LLM và không tự cho phép bỏ qua quyền, duyệt, ngân sách hay policy nhà cung cấp.
- Nêu rõ giới hạn dữ liệu, đặc biệt các sự kiện nằm trong transaction bị rollback có thể không được lưu.

### 5. Giao diện và skill hệ thống

- Làm gọn mục **Model & nhân sự → Vai trò & skill từng nhân vật**; dễ xem từng người, sửa vai trò/hướng dẫn và thao tác trên màn hình nhỏ.
- Nâng cấp skill mặc định của Liêm ISO và Liêm IT để đáp ứng các tình huống trên; giữ các bản do admin tùy chỉnh, lưu lịch sử phiên bản và giữ snapshot của công việc đang chạy.

## Kiểm thử và nghiệm thu

Kiểm tra theo công ty và quyền, yêu cầu giả định không gây hành động, CRUD graph, bản nháp/duyệt/xung đột phiên bản, giao việc đúng nhân sự, log không lộ secret, sự cố kết nối/model và tính lặp lại khi gửi lại cùng request. Kiểm thử workflow với duyệt, thay thế khi lỗi, nhánh theo dữ liệu, cập nhật khi có run đang chạy, rollback và đối soát lượt chưa rõ kết quả; xác minh bằng trạng thái, đầu ra và biên nhận thực tế. Báo rõ các phần chưa hỗ trợ hoặc chưa thể kiểm chứng với dịch vụ thật; không tuyên bố triển khai hoàn tất chỉ vì đã có prompt hay schema.

## Phạm vi còn phải hoàn thiện

- Quy trình custom đã áp dụng chưa có luồng sửa revision tương đương workflow phim; các bước dùng connector ngoài vẫn cần adapter riêng và kiểm chứng quyền/credential trước khi phát hành.
- Nhánh theo loại nội dung hiện áp dụng cho run phim trực tiếp, với hai loại sản phẩm/tin tức do chủ công ty chọn lúc tạo run. Chưa có bộ điều kiện tổng quát theo nội dung từng asset hoặc đầu ra model.
- Dự phòng hiện được chọn khi vị trí chính không có nhân sự hoạt động lúc mở bước; chưa tự chuyển công việc đang chạy bị lỗi sang người khác và chưa tự đối soát khoản gọi dịch vụ đã gửi.
- Tích hợp AI Film MCP đã ngừng nhưng mã và dữ liệu liên quan vẫn còn; cần triển khai kế hoạch gỡ bỏ, chuyển đổi và kiểm thử trong tài liệu giải pháp. Chưa thể coi việc xóa tích hợp là đã hoàn tất.
