# Hướng dẫn sử dụng Liêm's Studio

Ảnh trong tài liệu được chụp từ công ty demo của bộ kiểm thử trình duyệt. Tên phim, nhân viên và kết quả trong ảnh chỉ để minh họa.

## 1. Bắt đầu

1. Đăng nhập bằng tài khoản được admin cấp. Admin tạo hoặc khóa tài khoản tại **Quản lý tài khoản**.
2. Tạo công ty. Chọn mẫu **Liêm Movie** nếu làm phim theo 11 bước, hoặc công ty tùy chỉnh nếu muốn tự tạo workflow.
3. Vào **Model & nhân sự**, thêm kết nối model, nhập khóa API của công ty nếu dùng model ngoài, xác nhận đơn giá và gán model cho từng phòng. Phòng làm ảnh cần model tạo ảnh phù hợp.
   Mục **Model trò chuyện trong văn phòng 3D** cho biết model chat và model Ollama dùng cho hoạt động NPC; xem mục cấu hình để đổi biến môi trường triển khai.
4. Kiểm tra số worker/job và ngân sách trước khi chạy. Các lượt model đang chạy được tính theo cấu hình của công ty, kể cả khi bạn đóng trình duyệt.

![Văn phòng 3D của công ty demo](docs/images/van-phong-3d.png)

## 2. Văn phòng 3D, nhân sự và trạng thái trực tiếp

- Chọn nhân vật trong văn phòng để xem công việc, kết quả, nhật ký, hồ sơ, trò chuyện và mẫu 3D. Bấm **📋 Kết quả phòng ban** để mở danh sách và duyệt ngay trong văn phòng.
- Dòng nhân sự và bộ đếm **có việc / rảnh** cập nhật theo trạng thái công việc từ máy chủ. Khi worker nhận việc hoặc model đang tạo kết quả, trang chi tiết, bảng kế hoạch và nhân sự hiển thị hiệu ứng đang xử lý. Luồng cập nhật trực tiếp dùng SSE; nếu proxy ngắt luồng, trang tự kiểm tra định kỳ.
- Trạng thái **Chờ chạy** là chưa gửi model; **Đang tạo** là worker đang xử lý; **Chờ bạn bổ sung**, **Chờ duyệt**, **Chờ công cụ / media**, **Lỗi** cần hành động tương ứng. Mở **Nhật ký agent** để xem thời điểm và lý do.
- Khi gõ góp ý trong biểu mẫu duyệt, cập nhật trực tiếp giữ nguyên nội dung đang nhập và báo có trạng thái mới.

![Duyệt kết quả trong văn phòng](docs/images/cong-viec-ket-qua.png)

![Trang chi tiết công việc](docs/images/chi-tiet-cong-viec.png)

## 3. Trò chuyện, giao việc và lịch định kỳ

Chọn nhân viên rồi nhập yêu cầu tại **Trò chuyện hoặc giao việc**. Nhân viên dùng skill của phòng ban và lịch sử trao đổi để chọn người phụ trách, viết brief và giao việc. Bạn cũng có thể dùng ô **Giao việc** nếu đã biết tên công việc. Việc qua chat lưu mã lượt; gửi lại cùng lượt không tạo việc hoặc lịch trùng.

Ví dụ nên viết rõ sản phẩm và phạm vi:

> Viết outline phim một phút về Akira, 3 cảnh, không có cảnh bạo lực. Giao Minh viết cốt truyện, sau khi tôi duyệt mới giao Linh viết kịch bản.

> Mỗi ngày lúc 09:00 giờ Việt Nam, giao Minh đề xuất ba logline phim ngắn cho tôi. Gửi bản nháp về Mailbox để tôi duyệt.

Yêu cầu có “mỗi ngày”, “mỗi sáng” hoặc “định kỳ” sẽ tạo **lịch công việc** nếu model điền đủ người phụ trách và nội dung. Nếu chưa nêu giờ, mặc định 09:00 giờ Việt Nam. Lịch không tạo một việc chạy ngay. Mở **🗓 Việc định kỳ** để xem, sửa, tắt hoặc bật lại lịch; mỗi lượt chỉ giao khi người nhận rảnh. Kết quả vẫn cần duyệt.

![Biểu mẫu và danh sách lịch định kỳ](docs/images/lich-cong-viec.png)

Với ảnh nhân vật trong một kế hoạch phim đã tạo, bạn có thể viết: “Giao quản lý AI kiểm và duyệt ảnh nhân vật phim Kenji; tiêu chí đúng phục trang, không watermark; tối đa một lần yêu cầu sửa.” Chat sẽ lưu chính sách cho đúng công việc ảnh. Nếu có nhiều phim mà chưa xác định được phim nào, nhân viên sẽ hỏi lại. Ảnh không đọc được hoặc chưa chắc chắn sẽ chuyển về bạn duyệt. Chế độ **Tự động** của workflow chỉ chuyển bước theo chính sách hệ thống; đó là một cơ chế khác.

Trong công ty phim, Bình là phó giám đốc theo dõi việc và xử lý các yêu cầu cải tiến skill. Bạn có thể giao việc qua chat như với nhân sự khác; việc cải tiến skill cần cấu hình model và hạn mức ở trang Skill phòng ban. Ví dụ: “Hủy kế hoạch Kenji” hoặc “Hủy công việc [tên bước] của phim Kenji”. Chat cần xác định đúng kế hoạch hoặc bước và kiểm tra trạng thái trước khi lưu; bạn cũng có thể dùng nút **Hủy** tại kế hoạch hoặc trang công việc. Lượt đang gọi hoặc chưa đối soát phải được xử lý trước. Để làm lại một bước đã hủy, dùng **Sửa bước này và đầu ra phụ thuộc** để tạo phiên bản mới.

## 4. Tạo phim theo kế hoạch

Vào **🎬 Kế hoạch phim** → tạo kế hoạch với tên, brief, dự án Film Studio, phạm vi tập/shot và ngân sách. Viết ngay trong brief: ngôn ngữ phim, phong cách, thời lượng, đối tượng xem, yêu cầu ảnh và prompt. Nếu cần thay đổi, dùng **Sửa bước này và đầu ra phụ thuộc** ở bước sớm nhất bị ảnh hưởng hoặc sửa brief và tạo phiên bản mới.

| Bước | Người phụ trách | Kết quả chính |
| --- | --- | --- |
| 01 Ý tưởng và brief | An | Mục tiêu, ý tưởng, phạm vi |
| 02 Cốt truyện | Minh | Cốt truyện theo brief đã duyệt |
| 03 Kịch bản tập | Linh | Tập, cảnh, lời thoại |
| 04 Thiết kế shot | Khôi | Shot và prompt theo cảnh |
| 05A Nhân vật | Vy | Ảnh nhân vật cần duyệt |
| 05B Bối cảnh và đạo cụ | Sơn | Ảnh bối cảnh/đạo cụ cần duyệt |
| 06 Ghép prompt và ảnh | Mai | Liên kết shot với asset đã duyệt |
| 07 Quay từng shot | Hải | Take video theo shot |
| 08 Ráp, thoại và phụ đề | Thảo | Bản dựng và lời/phụ đề |
| 09 Tìm và cắt nhạc | Nam | Nhạc và cue sheet |
| 10 Render và bàn giao | Quân | Bản cuối và kiểm tra chất lượng |

Khi nhân viên hỏi thiếu đầu vào, trả lời một lần và ghi thêm yêu cầu trong ô ghi chú. Câu trả lời/góp ý được chuyển đến các bước phụ thuộc. Chỉ hỏi tiếp khi cần chi tiết mới hoặc brief thay đổi. Ví dụ: “Đổi phim và prompt ảnh/video sang tiếng Anh; giữ câu hỏi giao diện bằng tiếng Việt.” Sau khi sửa, kiểm tra nội dung thật trong ý tưởng, lời thoại, `imagePrompt` và `motionPrompt` trước khi duyệt.

![Bảng kế hoạch phim demo](docs/images/ke-hoach-phim.png)

## 5. Duyệt và đồng bộ Film Studio

1. Duyệt brief, cốt truyện, kịch bản và ảnh nháp tại đúng bước. Ảnh chưa duyệt không được dùng làm tham chiếu cho video.
2. Trong khung **Dự án Film Studio**, kết nối MCP/OAuth và chọn đúng dự án. Xem trạng thái kết nối ở header; **Kiểm tra** chỉ xác minh kết nối, không gọi model sản xuất.
3. Kiểm tra mã asset, phiên bản, tập và shot. Nếu shot thiếu ảnh, Mai dừng ở bước ghép để đối chiếu catalog; không bịa asset hoặc duyệt thay user.
4. Khi kịch bản, ảnh tham chiếu và prompt đã đúng phiên bản, bước tạo video gửi yêu cầu theo shot. Xem job/take và duyệt sản phẩm thực trước khi dựng cuối.

Các bước và lỗi đồng bộ chi tiết nằm trong [hướng dẫn Film Studio](docs/FILM_PLAN_SYNC.md) và [hợp đồng MCP](docs/PROJECT_AND_EXTERNAL_AI_MCP.md).

## 6. Tải mẫu nhân viên 3D và gán animation

Chọn nhân viên → **Đổi mẫu nhân vật 3D** → tải file `.glb` tối đa 25 MB, có hình học và texture nhúng → chọn áp dụng cho nhân viên hoặc cả phòng. Hệ thống đọc danh sách clip có trong GLB, gợi ý gán clip theo tên, rồi cho bạn sửa từng hoạt động: đứng nghỉ, đi bộ, trò chuyện, làm việc, ăn uống, giải trí, vui, buồn và ngồi xe. Bấm **Lưu cách gán animation**; cách gán dùng cho mọi nhân viên đang dùng mẫu đó, kể cả sau khi mở lại trang.

Nên đặt tên clip `Idle`, `Walk`, `Talk`, `TypingAtDesk`, `Eat`, `Play`, `Happy`, `Sad`, `Sit` và xuất chuyển động đi bộ tại chỗ. Nếu clip có tên khác, chọn clip thực trong danh sách. File thiếu clip vẫn dùng tư thế/chuyển động dự phòng. Mẫu cần GLB tự chứa; các định dạng FBX/VRM và tài nguyên ngoài chưa được tải trực tiếp.

## 7. Skill phòng ban

Mở **📚 Skill phòng ban** để xem chuyên môn, cách nhân viên tương tác với tính năng, lịch sử phiên bản và yêu cầu cải tiến. Có thể sửa Markdown, lưu lý do, khôi phục bản cũ hoặc giao phó giám đốc đề xuất cải tiến. Skill mới có hướng dẫn phân biệt việc một lần, lịch định kỳ, duyệt thủ công và chế độ tự chuyển bước. Lượt đang gọi model giữ bản skill đã nhận; lượt mới dùng phiên bản mới.

Ví dụ góp ý cho skill:

> Khi tôi nói “mỗi sáng”, hãy tạo lịch giao việc đúng phòng và ghi giờ Việt Nam; khi tôi hỏi “có thể làm không”, chỉ giải thích, không tạo lịch.

![Trang skill phòng ban](docs/images/skill-phong-ban.png)

Skill hướng dẫn cách làm; quyền gọi MCP, duyệt, ngân sách và loại model vẫn do hệ thống kiểm tra. Xem [hướng dẫn skill](docs/DEPARTMENT_SKILLS.md).

## 8. Nhật ký, lỗi và chi phí

- **Nhật ký agent**: lọc theo nhân viên, nguồn, trạng thái và ngày; mở lại đúng công việc khi chờ, lỗi hoặc cần duyệt. Hàng chờ chưa chạy có thể hủy khi không còn cần.
- **Công việc & kết quả**: đọc phản hồi model, yêu cầu bổ sung, duyệt, yêu cầu sửa hoặc từ chối. Khi sửa nội dung phim, bắt đầu từ bước sớm nhất liên quan để các bước sau nhận phiên bản mới.
- Trong công việc của nhân viên và cửa sổ **Công việc & kết quả**, chọn tab tên dự án để xem các việc của dự án đó. Việc không gắn dự án có tab riêng.
- Muốn tự duyệt các lần tiếp theo, mở một công việc của dự án, chọn **Duyệt các lần sau của dự án → Tự duyệt các lần sau → Lưu chế độ cho dự án**. Chế độ chỉ áp dụng cho các lượt bắt đầu sau khi lưu; bản đã chờ duyệt vẫn cần quyết định riêng. Có thể đổi lại sang duyệt thủ công tại cùng nơi.
- Khi tự duyệt, văn bản và media do hệ thống tạo được chuyển sau khi kiểm tra điều kiện và biên nhận; việc đó không bảo đảm chất lượng hình ảnh hoặc video. Quản lý kiểm danh mục và ảnh nhân vật theo tiêu chí, và chuyển bạn xử lý khi chưa đủ căn cứ. File do người dùng tự bàn giao vẫn cần xem và duyệt riêng. Quy định riêng theo tập hoặc công việc được ưu tiên.
- **Báo cáo & token / Thống kê token**: xem lượt model, chi phí, ngân sách giữ chỗ và chi phí đã ghi nhận. Nếu lượt gọi chưa rõ kết quả, đối soát biên nhận trước khi thử lại để tránh gọi trùng có phí.
- **Mailbox**: nhận bản nháp, báo lỗi và các yêu cầu xác nhận. Không coi thông báo “đã gửi yêu cầu” là bằng chứng media đã được tạo.

Trong **Model & nhân sự**, mỗi model hiển thị cổng gọi thực tế: ví dụ Claude/Qwen qua OpenRouter dùng API key OpenRouter; endpoint Anthropic hoặc Alibaba trực tiếp cần key và model ID của nhà cung cấp tương ứng. Dòng cảnh báo thiếu key hoặc sai model ID cần được xử lý trước khi giao việc. Trạng thái “đã lưu key” chỉ xác nhận key có trong cấu hình, chưa xác minh key còn hiệu lực hoặc tài khoản còn credit; lỗi xác thực và model không tồn tại sẽ được báo rõ khi nhà cung cấp từ chối. Nếu dùng biến môi trường, biến phải có trong container worker.

Ở bước **05B**, danh mục bối cảnh và đạo cụ lấy căn cứ từ nội dung đã duyệt; kiểm tra bản nháp trước khi chấp nhận các chi tiết do model đề xuất. Ở bước **06**, lỗi đồng bộ hiển thị tên bước đầu vào cần xử lý. Sau khi Film Studio xác nhận đầu vào, worker tiếp tục bước đang chờ; ảnh và video có phí vẫn tuân theo ngân sách và quyết định duyệt hiện tại.

## 8.1. Hệ sinh thái Liem Coin

Mở **Hệ sinh thái Liem Coin** ở menu để xem tổng ví nhân viên, ví quán, phát hành, chi tiêu, dư nợ và chỉ số giá của các công ty thuộc tài khoản. Khi có đủ giao dịch cùng món trong hai kỳ, chỉ số giá dùng giá trung bình và lượng bán kỳ trước; đây là chỉ số tham khảo, không phải tỷ lệ lạm phát của toàn bộ nền kinh tế. Lương xu mô phỏng được ghi khi việc được duyệt; nhân viên chi xu cho ăn uống và giải trí.

Ví chủ tài khoản nhận 1 xu cho mỗi 1.000 token thực tế do model báo cáo, cộng dồn phần lẻ giữa các lượt từ khi tính năng được bật. Trong từng công ty ở trang này, chọn nhân viên và tiền công để giao việc: xu được giữ trước, chuyển khi duyệt, hoàn khi hủy hoặc từ chối. Chạy lại việc đã hủy cần giữ lại khoản xu đó. Chủ công ty có thể chỉnh lãi vay từ 0 đến 10% mỗi 30 ngày. Khoản đã đến hạn được tính theo lãi cũ trước khi lưu, mức mới dùng từ lần tính tiếp theo; lãi phát sinh được ghi trong thống kê từ khi tính năng được bật. Ví credit trả phí API và Liem Coin là hai số dư riêng.

## 8.2. Workflow n8n

Mở **Workflow n8n** để lưu tên, ID và nhân viên phụ trách theo công ty. Sau khi cấu hình tài khoản nội bộ và n8n, chủ tài khoản có thể đăng nhập n8n trong khung và kiểm tra ID, tên, trạng thái workflow qua API. Phân công được lưu ở Studio; chưa tự chạy hay thay đổi workflow n8n. Xem [kế hoạch tích hợp n8n](docs/N8N_INTEGRATION_PLAN.md) để cấu hình và theo dõi các giai đoạn còn lại.

## 9. Mẫu yêu cầu cập nhật rõ ràng

| Mục tiêu | Câu mẫu nên dùng |
| --- | --- |
| Sửa ngôn ngữ phim | “Từ phiên bản này, kịch bản, thoại, prompt ảnh và video đều bằng tiếng Anh. Phần hướng dẫn giao diện vẫn tiếng Việt.” |
| Sửa prompt ảnh | “Ở bước 05B, đổi prompt B01 sang ánh sáng hoàng hôn, giữ mã B01 và nhân vật đã duyệt.” |
| Sửa shot | “Shot 03 dùng ảnh tham chiếu C01 phiên bản đã duyệt; đổi chuyển động máy sang dolly in, giữ thời lượng 5 giây.” |
| Lịch hằng ngày | “Mỗi ngày 09:00 giao An báo cáo ba ý tưởng mới cho tôi; mỗi lượt gửi bản nháp chờ tôi duyệt.” |
| Skill | “Trong skill phòng Kịch bản, bổ sung kiểm tra thoại tiếng Anh ở tất cả shot khi brief chọn tiếng Anh.” |

Mỗi yêu cầu nên ghi **bước/phạm vi**, **điều cần đổi**, **điều đã chốt cần giữ** và **tiêu chí để duyệt**. Đây là thông tin giúp nhân viên cập nhật đúng kết quả và tránh hỏi lại.
