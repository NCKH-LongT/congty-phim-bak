# OpenRouter cho Liêm Studio

## Áp dụng trên web

Mở **Model & nhân sự → Phân bổ OpenRouter cho 6 phòng ban**. Dán **key OpenRouter mới của bạn**, chọn model phó giám đốc rồi bấm **Thêm model & áp dụng cho công ty**. Với Liêm Studio production: [mở cấu hình](https://congty.tiemnet.fun/companies/70601289-aa7d-4f8c-b64e-0ac576a924e9/settings#openrouter-plan).

Công ty thông thường áp dụng gói bằng nút trên web. Riêng Liêm Studio `70601289-aa7d-4f8c-b64e-0ac576a924e9` có yêu cầu triển khai ngày 18/11/2026: migration áp dụng **một lần**, lấy key OpenRouter đã dán trong đúng công ty. Không có key thì chuẩn bị kết nối tắt và báo chủ công ty nhập key; không lấy key từ local/server hoặc công ty khác. Sau lần này, sửa model trên UI không bị lần deploy sau ghi đè.

Admin mở **Catalog model AI** để thêm/sửa/ẩn mẫu và giá tham khảo. Người dùng mở **Model & nhân sự → Danh mục model có sẵn**, thêm mẫu vào công ty, dán key và tích **Kích hoạt để sử dụng**. Kết nối cũ giữ giá/key của nó khi admin sửa catalog. Xem [phạm vi catalog và quyền API key](PHAN_QUYEN_VA_API_KEY.md).

| Phòng / vai trò | Sau khi áp dụng |
| --- | --- |
| Sản xuất và Trao đổi · An | Claude Haiku 5.5, văn bản và đọc ảnh để hỗ trợ kiểm duyệt |
| Kịch bản · Minh, Linh, Khôi | Qwen3 30B A3B Instruct, nháp văn bản theo skill |
| Kỹ thuật và Tích hợp · Mai | DeepSeek V3.2, dữ liệu có cấu trúc và chuẩn bị MCP |
| Quay và Dựng shot · Hải | Qwen3.7 Flash cho phần văn bản; video dùng công cụ Film Studio |
| Hậu kỳ · Thảo, Nam, Quân | Qwen3.7 Flash cho phần văn bản; audio/render dùng công cụ media |
| Phó giám đốc cải tiến skill | Mặc định Gemini 3.8 Flash **qua OpenRouter**; có thể chọn Claude Haiku 5.5 hoặc giữ cấu hình hiện tại |
| Mỹ thuật · Vy, Sơn | Vy gọi Film Studio/Seedream; Sơn dùng `gemini-3.1-flash-lite-image`, không dùng model Gemini văn bản |
| NPC và đời sống | Giữ cấu hình local/free hiện có |

Gói chuẩn bị tám model: Qwen3.7 Flash, Qwen3 30B A3B Instruct, Claude Haiku 5.5, Gemini 3.8 Flash, DeepSeek V3.2, Qwen3 235B Instruct, Qwen3 Coder và `openrouter/free`. Model mới được phân công và model phó giám đốc được kích hoạt khi có key; model dự phòng mới để tắt. Giá đã sửa tay, hạn mức và chế độ duyệt giữ nguyên. Không tự gọi model khác khi lỗi.

Để trống key trong form chỉ dùng lại khi công ty có đúng một key OpenRouter đã lưu ở kết nối đang bật. Nhiều key khác nhau: yêu cầu chọn bằng cách dán key muốn dùng. Lưu một key mới trong gói sẽ cập nhật các kết nối thuộc gói, trong đúng công ty đang mở. Dán key riêng ở từng dòng chỉ cập nhật dòng đó.

Phân bổ là gợi ý theo loại công việc và khả năng model, chưa phải kết quả benchmark trên phim của bạn. Phó giám đốc vẫn dùng ngân sách/ngày và chế độ duyệt do chủ công ty đặt.

### Công việc đang chạy

- Việc đã được worker nhận giữ model, key và đơn giá đã chụp cho lượt đó. Lượt tiếp theo nhận cấu hình mới.
- Việc đang chờ model/giá được kiểm tra lại theo các hạn mức hiện hành. Việc đang chờ duyệt, đầu vào hoặc đối soát chưa rõ kết quả vẫn giữ cơ chế xử lý cũ.
- Bấm lưu không gọi thử API. Những việc đang xếp hàng có thể được worker thực hiện sau đó và tính phí theo key mới.
- Mọi kết nối cũ còn trong danh sách để gán lại. Mail báo cáo ghi phân bổ trước/sau, không chứa key.
- Gói áp dụng toàn bộ trong một giao dịch SQLite: nếu một phòng lỗi thì không lưu một nửa cấu hình.

## Giá văn bản và bậc ngữ cảnh

Đơn vị **USD / 1 triệu token vào–ra**. Đối chiếu danh mục OpenRouter ngày 17–18/11/2026; đây là dự trù, không khóa giá hóa đơn.

| Model ID | Ngữ cảnh đầu vào | Giá vào / ra |
| --- | --- | --- |
| `qwen/qwen3.7-flash` | Dưới 32.000 token | 0,03 / 0,13 |
| `qwen/qwen3.7-flash` | Từ 32.000 đến dưới 256.000 token | 0,10 / 0,40 |
| `qwen/qwen3.7-flash` | Từ 256.000 token | 0,20 / 0,80 |
| `qwen/qwen3-30b-a3b-instruct-2507` | Theo provider đã đối chiếu | Dự trù 0,10 / 0,30 |
| `anthropic/claude-haiku-5.5` | Dưới 100.000 token | 0,10 / 0,50 |
| `anthropic/claude-haiku-5.5` | Từ 100.000 token | 0,50 / 2,50 |
| `google/gemini-3.8-flash` | Giá khuyến mãi hiện tại | Dự trù 0,825 / 4,125, gồm mức Vertex đã niêm yết |
| `openrouter/free` | Tuyến miễn phí, có quota | 0 / 0 |

Bổ sung kiểm tra ngày 18/11/2026 qua [API catalog chính thức](https://openrouter.ai/api/v1/models):

| Model | USD / 1M vào | USD / 1M ra |
| --- | ---: | ---: |
| DeepSeek V3.2 | 0.26 | 0.38 |
| Qwen3 235B A22B Instruct 2507 | 0.14 | 0.80 |
| Qwen3 Coder | 0.30 | 1.00 |

Nguồn: [Qwen3.7](https://openrouter.ai/qwen/qwen3.7-flash), [Qwen3 30B](https://openrouter.ai/qwen/qwen3-30b-a3b-instruct-2507), [Haiku 5.5](https://openrouter.ai/anthropic/claude-haiku-5.5), [Gemini 3.8](https://openrouter.ai/google/gemini-3.8-flash), [danh mục API gồm bậc giá](https://openrouter.ai/api/v1/models).

Dự trù kế hoạch và giữ chỗ trước lượt gọi tính theo bậc của số token đầu vào tối đa dự kiến. Usage tính lại bậc bằng số token provider trả về. Giá đã sửa tay được dùng như đơn giá cố định; sửa giá đồng nghĩa không áp dụng bảng bậc tham khảo cho kết nối đó. Lịch sử usage giữ đơn giá của lượt cũ. Bảng tham khảo trong source không tự lấy mọi lần thay đổi giá của OpenRouter.

Ví dụ Qwen3.7: 1.000 lượt, mỗi lượt 1.000 token vào và 300 token ra, khoảng **$0,069** cho phần token. Lượt có ngữ cảnh dài, token suy luận hoặc chạy lại tốn thêm. Chưa gồm công cụ, media, thuế và phí mua credit. OpenRouter Standard thu **5,5% khi mua credit**, không cộng phí đó vào mỗi lượt trong thống kê token. [Bảng phí OpenRouter](https://openrouter.ai/pricing).

Gemini trực tiếp và Gemini qua OpenRouter là hai kết nối khác nhau: URL, model ID và key khác nhau. Dự trù Gemini 3.8 qua OpenRouter chuyển thành 1,65 / 8,25 từ 01/01/2027 theo mốc kết thúc khuyến mãi đang dùng; giá sửa tay giữ nguyên.

## Tạo ảnh rẻ và hạn mức miễn phí

| Lựa chọn | Giá/quota tham khảo | Gợi ý |
| --- | --- | --- |
| [Seedream 5.0 Flash trên OpenRouter](https://openrouter.ai/bytedance-seed/seedream-5-0-flash) | Từ **$0,018/ảnh** | Thử cho ảnh nhân vật/bối cảnh; kiểm độ nhất quán với ảnh tham chiếu |
| [Qwen Image 2.1 Turbo](https://openrouter.ai/qwen/qwen-image-2.1-turbo) | Từ **$0,0184/ảnh** | Thử cho nháp bối cảnh, đạo cụ |
| [Cloudflare Workers AI](https://developers.cloudflare.com/workers-ai/platform/pricing/) | **10.000 Neurons/ngày** miễn phí dùng chung | Dùng Llama cho văn bản, FLUX.1 Schnell cho ảnh; số ảnh phụ thuộc kích thước và bước sinh |

Đây là lựa chọn để tích hợp tiếp. Bản cập nhật này chuyển phần **văn bản OpenRouter**; chưa thay worker ảnh sang OpenRouter/Cloudflare. OpenRouter có endpoint ảnh riêng `/api/v1/images`, trong khi adapter ảnh tổng quát hiện dùng `/images/generations`, nên chỉ dán một model ảnh OpenRouter vào adapter cũ chưa đủ. Giá trên OpenRouter cũng không thay thế biểu phí Film Studio/credit PayOS của ứng dụng.

`openrouter/free` dùng cho văn bản: **20 lượt/phút, 50 lượt/ngày**; tài khoản đã mua ít nhất **$10 credit** được **1.000 lượt miễn phí/ngày**. Hạn mức dùng chung theo tài khoản, không nhân lên theo số nhân viên. Quota này không làm các model trả phí Qwen/Haiku/Gemini trong gói trở thành miễn phí. [Hạn mức chính thức](https://openrouter.ai/pricing).

Cloudflare cung cấp cả nhóm model văn bản và nhóm tạo ảnh, không phải một model duy nhất sinh cả hai. Quota reset 00:00 UTC (07:00 Việt Nam); gói Free hết quota thì dừng, gói Paid có thể tính thêm. Chưa xác minh được một model duy nhất có API sinh cả văn bản lẫn ảnh với quota miễn phí ổn định để đưa vào sản xuất. Khả năng **đọc ảnh** của Qwen3.7/Haiku không đồng nghĩa với **tạo ảnh đầu ra**.
