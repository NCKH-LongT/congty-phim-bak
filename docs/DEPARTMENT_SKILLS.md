# Skill phòng ban và phó giám đốc cải tiến

## Nhân viên đang dùng những gì?

Với đề án công ty mới, ISO được yêu cầu phân tích trách nhiệm, quy trình, tiêu chí và bàn giao theo từng phòng và vai trò. Bản đề án lưu thêm phân công và đầu vào/đầu ra vào skill phòng; sau khi chủ công ty duyệt, skill cá nhân được khởi tạo từ đề xuất của vai trò. Chủ công ty vẫn cần xem chất lượng đề xuất trước khi duyệt.

ISO có thể giao tối đa bốn việc một lần cho nhân sự đang hoạt động khi yêu cầu đủ rõ; các việc sau chờ duyệt kết quả việc trước. ISO được cung cấp danh sách nhân sự, trạng thái n8n và kết nối Film Studio; connector custom vẫn cần adapter trước khi chạy. Thay đổi quy trình tiếp tục qua các bản nháp, mô phỏng và bước duyệt được backend hỗ trợ.

Để ISO đề xuất skill cho phòng hoặc nhân sự đã có, nêu rõ tên duy nhất và yêu cầu, ví dụ: “Hãy cải tiến skill của Vy để kiểm tra tính nhất quán nhân vật”. ISO đọc toàn bộ skill hiện tại và lưu bản đề xuất chờ duyệt tại trang này. Trường hợp tên trùng hoặc không xác định được người nhận, ISO hỏi lại. Skill hệ thống vẫn do admin quản lý; không sửa trực tiếp qua chat.

Khi yêu cầu “liệt kê công cụ MCP Film Studio”, ISO đọc danh sách thực tế từ kết nối của đúng công ty nếu tích hợp được bật. Trong cấu hình hiện tại tích hợp AI Film đã ngừng, nên ISO báo trạng thái này thay vì coi dữ liệu kết nối cũ là đang hoạt động. Đây là tra cứu danh mục, không tự gọi công cụ ghi; lỗi kết nối được báo riêng và token không được đưa vào ngữ cảnh chat.

Với workflow phim, chủ công ty có thể yêu cầu ISO đề xuất vị trí dự phòng và phân công theo loại **sản phẩm/tin tức**. Sau khi bản nháp được mô phỏng, duyệt và phát hành, người tạo phim trực tiếp chọn loại nội dung; quyết định được lưu trong kho của run. Vị trí dự phòng chỉ được dùng khi vị trí được chọn không có nhân sự đang hoạt động lúc mở bước. Lỗi của lượt đang chạy không tự chuyển người hoặc gọi lại. Quy trình custom và connector ngoài chưa hỗ trợ cơ chế phân nhánh này.

Mỗi nhân viên có **vai trò và hồ sơ tính cách**; chuyên môn tập trung trong **skill phòng ban**. Không cần viết lại một prompt chuyên môn riêng cho từng người. Skill chứa quy trình chung và mục hướng dẫn theo vai trò: cùng phòng Mỹ thuật nhưng Vy làm nhân vật, Sơn làm bối cảnh/đạo cụ.

Từ bản 18/11/2026, hệ thống hợp nhất prompt cũ vào skill: đoạn giống hệt được giữ một lần, đoạn riêng nằm dưới vai trò tương ứng. Bản gốc nằm trong **Lịch sử → Prompt gốc đã hợp nhất**; skill hiện có được tạo phiên bản mới, không ghi đè lịch sử. Nếu tổng nội dung vượt 12.000 ký tự, giữ phần bổ sung để chủ công ty rút gọn; không tự cắt bỏ chỉ dẫn riêng.

Các prompt điều khiển **schema JSON, phạm vi task, quyền công cụ, ngân sách, kiểm duyệt và tiếng Việt có dấu** vẫn cần trong code. Đây là hợp đồng thực thi của hệ thống; skill không thay thế chúng. Đời sống dùng tính cách/sở thích/ngữ cảnh, không nạp toàn bộ playbook công việc.

Skill được đưa vào lượt xử lý công việc văn bản, phiếu shot, nhiệm vụ giao qua chat/mail và lượt chuẩn bị/kiểm tra nội dung cho Film Studio. Prompt ảnh được Film Studio soạn theo catalog đã duyệt vẫn được giữ đúng hợp đồng công cụ; skill không được nối thẳng vào prompt tạo ảnh. Các cuộc trò chuyện đời sống vẫn dùng model local/free và hồ sơ tính cách.

Khi chủ công ty trò chuyện trực tiếp với nhân viên, model nhận snapshot skill của phòng ban cùng danh mục tính năng hệ thống. Schema chat cho phép chọn **giao việc một lần** hoặc **tạo lịch công việc định kỳ**; worker kiểm lại người phụ trách, giờ và quyền trước khi lưu. Câu “mỗi ngày lúc 09:00 giao Minh đề xuất ba ý tưởng” tạo lịch thật, không tạo thêm việc chạy ngay. Câu hỏi giả định như “nếu làm mỗi ngày thì sao?” chỉ được trả lời.

Với ảnh nhân vật của kế hoạch phim đã có, chat có thể ủy quyền quản lý AI kiểm và duyệt dựa trên tiêu chí và số lần sửa tối đa. Worker chỉ lưu chính sách cho đúng công việc và phiên bản; nếu chưa rõ phim nào, nhân viên hỏi lại. Chế độ duyệt **Tự động** của workflow chỉ chuyển bước theo chính sách, không thay cho kiểm ảnh bởi quản lý AI. Skill mới có mục **Tương tác với tính năng hệ thống**; skill cũ vẫn nhận danh mục khả năng hệ thống ở mỗi lượt mà không bị ghi đè nội dung đã chỉnh.

## Mở và chỉnh sửa

Mỗi công ty có trang skill riêng. **Phòng ISO và Phòng IT** là hai phòng hệ thống: chủ công ty chỉ xem; admin phát hành bản chung tại **Skill hệ thống · ISO & IT** (`/admin/system-skills`), tự đồng bộ sang mọi công ty. Skill nghiệp vụ và chế độ agent cải tiến vẫn thuộc từng công ty. Xem [Liêm IT và skill hệ thống](LIEM_IT_AND_SYSTEM_SKILLS.md).

- Chọn **📚 Skill phòng ban** ở thanh trên cùng, menu công ty hoặc **Model & nhân sự**.
- Bấm một nhân viên trong văn phòng 3D → hồ sơ → **Xem / chỉnh sửa skill phòng ban**.
- Chọn phòng → **Xem / chỉnh sửa skill** → sửa Markdown, ghi lý do → **Lưu phiên bản mới**.
- **Lịch sử phiên bản** lưu nội dung, tác giả, lý do và thời điểm. Khôi phục tạo phiên bản mới, giữ lịch sử cũ.
- Bản mới áp dụng khi lượt xử lý tiếp theo đọc skill; lượt đang gọi model giữ snapshot phiên bản đã đọc.

Sáu phòng của Liêm Movie có skill mẫu riêng: Sản xuất và Trao đổi; Kịch bản; Mỹ thuật; Kỹ thuật và Tích hợp; Quay và Dựng shot; Hậu kỳ. Công ty custom có skill khởi tạo theo tên phòng và trách nhiệm các vai trò. Skill hiện có không bị ghi đè khi nâng cấp ứng dụng.

## Cấu hình phó giám đốc

Ở đầu trang **Skill phòng ban**:

1. Chọn nhân viên phụ trách cải tiến. Để mặc định sẽ dùng phó giám đốc hiện có; đội Liêm Movie dùng An khi chưa có chức danh này.
2. Chọn **model văn bản riêng** có năng lực phân tích tốt từ kết nối của chính công ty. Thêm model/API key tại **Model & nhân sự** nếu chưa có. Không dùng model tạo ảnh. Model điều hành này không thay model làm việc của các phòng ban.
3. Đặt ngân sách cải tiến mỗi ngày USD (ngày UTC). Mặc định 0,50 USD; 0 chỉ cho model local hoặc gói miễn phí đã xác nhận. Model ngoài cần có đơn giá.
4. Bật **Tự phân tích lỗi/góp ý mới** nếu muốn chủ động cải tiến.
5. Bật **Cho phó giám đốc tự áp dụng** để tự lưu skill sau kiểm tra định dạng và phiên bản; bỏ chọn để nhận bản đề xuất chờ user duyệt.

Khi mới triển khai, chưa chọn model và chưa bật tự động. Chủ công ty chọn kết nối và lưu hạn mức trước khi phát sinh lượt gọi. API key vẫn thuộc cấu hình model của công ty, không nằm trong skill hoặc nội dung báo cáo. Admin và user đều tuân thủ ngân sách cải tiến; admin được miễn hạn mức tài nguyên worker/job như trước.

## Giao phó giám đốc sửa skill

Mở phòng ban → **Nhờ phó giám đốc cải tiến** → mô tả vấn đề. Ví dụ:

> Bổ sung checklist giữ trang phục, hướng nhìn và đạo cụ giữa các shot; đừng hỏi lại thời lượng đã chốt.

Worker gửi skill hiện tại, vai trò và bằng chứng lỗi/góp ý gần đây của đúng phòng ban tới model phó giám đốc. HTTP chỉ lưu hàng đợi. Trong chế độ chờ duyệt, giao diện hiển thị phần khác biệt, toàn bộ đề xuất và lý do; user chọn **Duyệt và áp dụng** hoặc **Đóng đề xuất**. Nếu skill đã đổi trong lúc AI phân tích, đề xuất được giữ để user hợp nhất, không ghi đè bản mới.

## Tự cải tiến và theo dõi

- Dựa trên lỗi và phản hồi duyệt trong workflow cùng nhiệm vụ văn phòng; tối đa một yêu cầu tự động mỗi phòng/ngày UTC.
- Không có bằng chứng mới thì không gọi; cùng một bộ bằng chứng không được tự gọi lại.
- Không tạo thêm lượt khi có đề xuất chưa xử lý hoặc lượt gọi chưa rõ kết quả. Skill lỗi, bị cắt hoặc không hợp lệ không được áp dụng.
- Mỗi thay đổi/đề xuất/lỗi có báo cáo mailbox; **Nhật ký agent → Cải tiến skill** có lịch sử trạng thái. Trang skill cập nhật trực tiếp và giữ ô đang nhập.
- Token và phí ghi vào thống kê hiện có, phân loại local/free/paid theo model. Mức giữ chỗ tính từ kích thước đầu vào và hạn mức đầu ra; thiếu số liệu usage thì giữ ước tính, không ghi chi phí bằng 0.
- Nếu worker gián đoạn, sau 10 phút lượt đang chạy được đánh dấu chưa rõ kết quả. Phản hồi đã lưu được xử lý tiếp mà không gọi model lần nữa. Lượt chưa rõ kết quả chỉ được gửi mới khi user xác nhận có thể phát sinh phí thêm.
- Luồng phó giám đốc chạy riêng trong container `worker`, dùng chung hạn mức worker/job của chủ công ty. Không cần thêm container, port hay biến môi trường.

Skill chỉ hướng dẫn chuyên môn. Quyền MCP, trạng thái duyệt, ngân sách dự án, wallet credit và đối soát lượt gọi vẫn do code quyết định. Phó giám đốc không thể tự cấp quyền hoặc nâng hạn mức bằng cách sửa skill. Tự áp dụng kiểm tra cấu trúc và xung đột phiên bản; đánh giá chất lượng chuyên môn vẫn là đề xuất của model, có lịch sử để user kiểm tra và khôi phục.

Với ảnh nhân vật của Vy bị BytePlus HTTP 400 vì nội dung có thể liên quan hạn chế bản quyền, phó giám đốc chỉ được thử một prompt mới sau khi lượt cũ đã đối soát giải phóng credit, quyền sử dụng rõ ràng và prompt mới vẫn giữ đúng yêu cầu đã duyệt. Nếu lượt sửa tạo ảnh thành công, hệ thống thêm quy tắc xử lý loại lỗi này vào skill Mỹ thuật bằng phiên bản mới và báo Mailbox. Quy tắc không yêu cầu né bộ lọc nhà cung cấp; trường hợp phải đổi nhân vật hoặc chưa rõ quyền sẽ chờ chủ công ty. Xem [luồng ảnh Vy](FILM_PLAN_SYNC.md#cấu-hình-gemini-và-làm-lại-công-việc-ảnh).

Khi system + prompt vượt 79.000 byte, worker dừng trước khi gọi model và gửi thống kê dung lượng cho quản lý. Chủ studio hoặc admin đăng nhập quyết định có cho phép đúng gói đó chạy trong trần cứng 256.000 byte hay yêu cầu rút gọn. Skill có thể hướng dẫn tiêu chí đánh giá, nhưng không tự thay đổi trần hoặc cấp quyền. Skill đã tạo trước bản này giữ nguyên nội dung; muốn có tiêu chí đánh giá mới thì chủ studio thêm vào skill phòng Sản xuất. Xem [giới hạn đầu vào và guardrail](INPUT_LIMIT_AND_AI_GUARDRAILS.md).

## Tổ chức code

- `ai_neo/department_skills/`: schema, mẫu skill, phiên bản/snapshot, hàng đợi và worker.
- `ai_neo/views/skills.py`, `ai_neo/web/routes/skills.py`: giao diện và route có ownership/CSRF.
- `skill_improvements`: yêu cầu, biên nhận và phí; `department_skill_versions`: lịch sử bất biến; `skill_executions`: phiên bản dùng cho từng lượt xử lý.
- `tests/test_department_skills.py`: phân quyền, phiên bản, concurrency, ngân sách, lỗi và phê duyệt.
- `tests/browser/skills_smoke.cjs`: trình duyệt sửa skill, giao phó giám đốc, nhận đề xuất realtime, duyệt và giữ ô đang nhập.
