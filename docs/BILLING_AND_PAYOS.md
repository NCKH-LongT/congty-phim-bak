# Bảng giá ảnh Film Studio, ví credit và PayOS

## Chức năng đã bổ sung

| Người dùng | Đường dẫn | Chức năng |
| --- | --- | --- |
| Admin | `/admin/billing` — **Bảng giá Film Studio** | Đồng bộ giá MCP, chỉnh giá bán USD, tỷ giá USD/VND, bật/tắt nhận lượt ảnh mới, xem đơn nạp và lịch sử tạo ảnh. |
| User/admin | `/account/credits` — **Ví credit · Nạp PayOS** | Xem số dư, giữ chỗ, credit khả dụng, tạo link PayOS, kiểm tra thanh toán và lịch sử ví. |
| Chủ công ty | Công việc Vy → **Ảnh nhân vật** | Xem giá hiện tại, credit khả dụng và giá đã chốt cho từng ảnh. |
| Chủ công ty | **Film Studio → Tạo ảnh** | Xem giá trước khi xác nhận lượt tạo ảnh thủ công. |

**1 credit = 1 VND.** Ví thuộc tài khoản đăng nhập, dùng chung cho mọi công ty của tài khoản đó. Liem Coin là tiền mô phỏng riêng của nhân viên văn phòng.

Theo lựa chọn vận hành: **admin dùng nội bộ không trừ ví credit**. Mỗi lượt vẫn lưu giá, người dùng, dự án, biên nhận và cờ miễn thu. Admin vẫn chịu ngân sách kế hoạch đã đặt và quyền/quota ở phía Film Studio.

## 1. Giá mặc định và đồng bộ MCP

Giá khởi tạo lấy từ [thông tin MCP](PROJECT_AND_EXTERNAL_AI_MCP.md):

| Nhà cung cấp | Model | Giá tham khảo |
| --- | --- | --- |
| BytePlus / Seedream | `dola-seedream-5-0-flash-260915` | **0,018 USD / ảnh xuất thành công**; nguồn MCP đối chiếu 17/11/2026 |

Đây là giá tham khảo của nhà cung cấp. Bảng giá khởi tạo **chưa bật nhận lượt mới và chưa đặt tỷ giá**; admin cần công bố trước khi worker gửi ảnh có phí.

Trong **Bảng giá Film Studio**:

1. Chọn một công ty do admin sở hữu, đã kết nối OAuth Film Studio.
2. Bấm **Đồng bộ giá từ MCP**. Server gọi công cụ chỉ đọc `film_get_generation_pricing({durationSec:5})`.
3. Giao diện lưu giá gốc, ngày đối chiếu, nguồn và thời điểm đồng bộ. Bảng token Film Studio cũng được hiển thị riêng khi MCP có trả.
4. Nhập **giá bán USD / ảnh**, hoặc để trống để theo giá gốc MCP.
5. Nhập **VND cho 1 USD**, chọn bật tạo ảnh và lưu.

Đồng bộ lại chỉ cập nhật dữ liệu gốc; giữ nguyên giá bán chỉnh riêng và tỷ giá. Nếu giá bán để trống, lượt giữ chỗ mới sẽ theo giá gốc mới. Các lượt đã giữ chỗ dùng ảnh chụp cấu hình cũ, không bị tính lại. Form cũ bị từ chối nếu phiên bản bảng giá đã thay đổi.

Tỷ giá là **tỷ giá bán do admin công bố**, không tự lấy tỷ giá ngân hàng. Ví dụ minh họa: giá bán `0,02 USD`, tỷ giá `25.000 VND/USD` → `500 credit/ảnh`. Ví dụ này không phải thông báo tỷ giá thị trường hiện hành.

```text
credit mỗi ảnh = làm tròn lên(giá bán USD mỗi ảnh × VND mỗi USD)
credit khả dụng = tổng số dư − credit đang giữ chỗ
```

Tiền VND/credit dùng số nguyên; giá USD lưu theo phần triệu USD. Lịch sử sửa và đồng bộ giá lưu người thao tác cùng cấu hình của từng lần.

## 2. Cấu hình PayOS để nạp credit thật

Tạo kênh thanh toán trong tài khoản PayOS của đơn vị vận hành. Cấu hình ba giá trị ở `.env` khi phát triển hoặc **Jenkins Secret file môi trường production**:

```dotenv
PAYOS_CLIENT_ID=
PAYOS_API_KEY=
PAYOS_CHECKSUM_KEY=
PUBLIC_BASE_URL=https://congty.tiemnet.fun
```

Điền giá trị thật trên môi trường triển khai; không commit các key. Web và worker nhận cùng env qua Compose. Sau khi đổi Secret file, chạy lại pipeline để cập nhật môi trường container.

Đăng ký webhook của kênh PayOS:

```text
https://congty.tiemnet.fun/payments/payos/webhook
```

Reverse proxy cần chuyển POST JSON tới ứng dụng. Endpoint này xác minh chữ ký PayOS; không yêu cầu cookie đăng nhập hoặc CSRF của trình duyệt. Widget captcha và trang đăng nhập không được chặn request webhook của PayOS.

API được dùng theo [tài liệu PayOS](https://payos.vn/docs/api/): tạo link tại `POST /v2/payment-requests`, đối soát tại `GET /v2/payment-requests/{orderCode}`. Chữ ký theo [hướng dẫn HMAC của PayOS](https://payos.vn/docs/tich-hop-webhook/kiem-tra-du-lieu-voi-signature/).

### Trải nghiệm nạp

1. User chọn số tiền **10.000–5.000.000 VND** trong Ví credit.
2. Ứng dụng lưu đơn trước khi gọi PayOS và trả link thanh toán.
3. User mở PayOS để quét QR/chuyển khoản. Đơn vẫn còn nếu đóng trình duyệt.
4. Webhook có chữ ký hợp lệ kích hoạt đối soát server. Chỉ khi mã đơn, mã link, số tiền và trạng thái thanh toán khớp thì cộng credit.
5. Ví cập nhật định kỳ khi trang đang mở. Có nút **Kiểm tra thanh toán** và worker kiểm tra nền khi webhook đến chậm.

Mở return URL hoặc sửa query `status=PAID` trên trình duyệt **không cộng credit**. Gửi lại webhook/đối soát nhiều lần cũng chỉ cộng một lần. Chuyển khoản thiếu tiền chưa được cộng; chuyển dư không tự tạo thêm credit ngoài số tiền của đơn, cần đối soát phần chênh với admin.

Khi mất phản hồi tạo link, hệ thống giữ nguyên mã đơn để kiểm tra, không tự gửi lại yêu cầu tạo đơn. Nếu tìm lại được link trong phản hồi server, link được khôi phục trên đơn. Mỗi user tối đa 5 đơn nạp đang theo dõi và 5 đơn mới mỗi phút. Nút kiểm tra chỉ đọc đơn thuộc chính tài khoản đó. Có thể **Ngừng theo dõi tự động** cho đơn không dùng: thao tác này không hủy link PayOS hoặc xóa biên nhận; webhook hợp lệ hoặc kiểm tra thủ công vẫn cộng tiền nếu đơn được thanh toán sau đó.

## 3. Cách tính phí tạo ảnh

```text
Đủ cấu hình + ngân sách + credit → giữ credit theo giá đã chốt
  → gửi một lượt Seedream → lưu mã job → theo dõi biên nhận
     ├─ thành công, có đúng một PNG: thu credit đã giữ
     ├─ Film Studio xác nhận thất bại: hoàn giữ chỗ
     └─ mất phản hồi/chưa rõ kết quả: giữ credit, đối soát; không gửi lại
```

- Ảnh được dùng lại từ thư viện đã duyệt không tạo lượt tính phí mới.
- Ảnh tạo thành công được tính phí dù sau đó user yêu cầu sửa. Mỗi bản tạo lại là một lượt riêng và được giữ credit riêng.
- Giá thành công cố định cho khách; nếu chi phí nhà cung cấp khác ước tính, không tự trừ thêm credit của khách. Chi phí provider thực chỉ ghi riêng nếu biên nhận trả số tiền; thiếu số tiền vẫn là chưa rõ, không coi là miễn phí.
- Ngân sách ảnh USD của kế hoạch kiểm theo **giá bán USD đã công bố**; tiền VND quy đổi làm tròn lên. Cùng project trong công ty dùng chung hạn mức, gồm cả lượt đã thu và đang giữ.
- Hạn mức này kiểm được bằng giao dịch SQLite trước từng ảnh. Nhánh Vy dùng `film_generate_image` không còn chặn toàn bộ ngân sách hữu hạn như trước. Đây là ngân sách giá dịch vụ của khách, không phải cam kết trần hóa đơn BytePlus của server.
- Các lượt legacy đã có mã job tiếp tục được theo dõi; không thu hồi tố cho ảnh đã gửi trước tính năng ví. Lệnh legacy mới `film_generate_character_images` phải chuyển sang luồng từng ảnh để có giá và biên nhận riêng.
- Video, Gemini tạo bối cảnh/đạo cụ và token văn bản chưa được thu qua ví này. Các kiểm tra ngân sách/quota riêng của chúng vẫn hoạt động.

Khi thiếu credit, công việc chờ và thông báo đường dẫn Ví credit. Sau khi nạp hoặc admin công bố giá, worker kiểm tra lại; có thể bấm **Chạy lại** để yêu cầu tiếp tục sớm. Worker giữ nguyên ảnh đã tạo và chốt giá mới cho lượt chưa giữ chỗ.

### Đối soát lượt mất phản hồi

Admin xem **Bảng giá Film Studio → Lượt tạo ảnh**. Lượt chưa rõ kết quả giữ nguyên credit. Chỉ sau khi kiểm tra phía Film Studio và xác nhận không có ảnh thành công, admin mới ghi căn cứ và bấm **Hoàn giữ credit**; hệ thống chặn thao tác khi worker còn xử lý. Quyết định được lưu vào lịch sử ví. Việc hoàn giữ chỗ không tự tạo ảnh mới.

Worker đọc biên nhận cho những lượt đã có mã job kể cả khi người dùng không mở trang; khởi động lại không xóa lịch sử ví hoặc gửi lại lệnh tạo ảnh. Nếu biên nhận đã lưu nhưng chưa kịp cập nhật tiến độ Vy, worker khôi phục mã job từ bản ghi thanh toán.

## 4. Quan hệ với tài khoản Film Studio

Ví này thanh toán **dịch vụ tại Liêm’s Studio**. Nó không tự nạp ví token của Film Studio, không sửa key BytePlus và không thay OAuth của công ty.

Phía Film Studio vẫn cần bật provider, key/billing và quota đủ cho tài khoản OAuth đang sử dụng. Giá token riêng do MCP trả (`seedreamPerImage`, `vndPer1000Tokens`) được hiển thị để admin đối chiếu; không tự cộng chung với giá USD hoặc trừ lần thứ hai tại Liêm’s Studio.

## 5. Triển khai và kiểm chứng

- Migration bổ sung bảng giá, nhật ký sửa giá, ví, sổ giao dịch, đơn PayOS và lượt thu phí ảnh. Dữ liệu nằm trong SQLite cùng volume ứng dụng; sao lưu database bao gồm lịch sử thanh toán.
- Chỉ admin được sửa/đồng bộ giá và đối soát. User chỉ xem ví/đơn của mình; quyền công ty và OAuth vẫn được kiểm tra trước thao tác ảnh.
- Kết nối model không được đọc các biến PayOS hoặc khóa hệ thống làm API key. Kiểm tra áp dụng lúc lưu và lúc gọi model, bao gồm cấu hình cũ đã lưu trong database.
- Các kiểm thử sử dụng PayOS/MCP giả lập: chữ ký mẫu chính thức, webhook lặp, số tiền sai, user khác, tranh chấp số dư, giá thay đổi, giữ/thu/hoàn credit và phục hồi biên nhận.
- Chưa thực hiện giao dịch PayOS thật hoặc gọi ảnh trả phí để kiểm thử. Sau khi cấu hình kênh, cần xác nhận một giao dịch thực tế trong môi trường triển khai của đơn vị vận hành.

Mã nguồn theo trách nhiệm nằm trong `ai_neo/billing/`; HTTP ở `ai_neo/web/routes/billing.py`. Cấu hình mẫu tại `.env.example` và `.env.production.example`.
