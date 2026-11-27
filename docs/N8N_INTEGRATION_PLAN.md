# Kế hoạch tích hợp n8n vào Liêm Studio

> Cập nhật 20/11/2026: workflow phim mới dùng kho direct-film theo revision và model gọi trực tiếp từ AI NEO. Chế độ trưởng phòng duyệt, SSE và việc ngừng gọi AI Film MCP được ghi tại [update6.md](../update6.md). Các mục Film Studio MCP bên dưới là lịch sử tích hợp cũ.

Ngày cập nhật: 19/11/2026. Trạng thái: n8n Docker local 2.48.4 chạy cùng Compose AI NEO, dùng volume cũ sau khi sao lưu. Studio đã cấp và bật một bản sao workflow cho công ty local thật; webhook đọc 13 công việc thành công. Chỉ admin gốc có tài khoản n8n. Cấu hình domain production đã chuẩn bị; NPM/DNS cần được chủ máy chủ hoàn tất.

## Phạm vi

Mỗi bản sao đang quản lý thuộc một công ty Liêm Studio và được gắn nhân viên phụ trách. Một công ty hiện có tối đa một bản sao do admin cấp; các liên kết nháp cũ vẫn tồn tại riêng. User xem trạng thái và biên nhận lần chạy gần nhất, rồi chạy thao tác đọc công việc trong Studio; chỉ admin vào n8n editor. Luồng này không duyệt hoặc tạo media, không phát sinh phí. Khi hỗ trợ nhiều instance, cần chuyển ràng buộc workflow ID sang cặp instance và workflow.

Chủ hệ thống xác nhận chỉ dùng editor nội bộ. Chỉ admin Studio được mở editor và phải đăng nhập n8n riêng; user thường dùng bản sao workflow qua Studio, không có tài khoản n8n. Editor hiển thị mọi workflow mà tài khoản n8n đó có quyền xem, không có phân quyền workflow theo công ty Studio. Nếu sau này cung cấp editor cho khách hàng, cần xem lại [điều kiện OEM của n8n](https://docs.n8n.io/deploy/host-n8n/deploy-as-an-oem-integration/) và cơ chế cách ly trước khi mở rộng.

## Kiến trúc đề xuất

- Đặt tích hợp trong module `ai_neo/n8n/`: lưu instance, liên kết `company_id`–`workflow_id`–`agent_id`, quyền, revision và trạng thái đồng bộ; giao diện chỉ truy cập bản ghi thuộc công ty chủ sở hữu.
- Adapter máy chủ gọi API n8n qua kết nối cố định do quản trị cấu hình, timeout và giới hạn miền/IP; khóa n8n nằm ở secret phía máy chủ. Không cho trình duyệt hoặc nội dung model tự chọn URL để máy chủ truy cập.
- Mỗi lần chạy có mã duy nhất, trạng thái, số công việc và hash phản hồi. Khi webhook timeout hoặc trả lỗi, ghi `uncertain`, không tự gửi lại; admin cần đối soát trong n8n trước khi chạy lại. Giai đoạn sau bổ sung execution ID/callback và đối soát tự động.
- Dùng dịch vụ `n8n` trong `compose.yaml` cùng mạng mặc định với `web`. Chỉ bind editor tại `127.0.0.1:${N8N_PORT}`; dữ liệu n8n nằm trong volume riêng, không mount Docker socket, thư mục dữ liệu hoặc `.env` của Studio vào n8n.
- Chọn domain HTTPS, cấu hình URL editor và webhook theo phiên bản n8n. Tài liệu hiện tại yêu cầu `N8N_WEBHOOK_URL`, `N8N_PROXY_HOPS` và các header proxy tương ứng: [n8n reverse proxy](https://docs.n8n.io/deploy/host-n8n/configure-n8n/basic-configuration/configuration-examples/configure-webhook-urls-with-reverse-proxy/). Không ghi đè thiết lập proxy production hiện có khi chưa kiểm tra đường đi.
- Editor nhúng cần đăng nhập và phân quyền độc lập; xác minh cookie, CSP và token exchange theo [tài liệu OEM](https://docs.n8n.io/deploy/host-n8n/deploy-as-an-oem-integration/set-up-token-exchange/). Không bỏ qua xác thực iframe hoặc chia sẻ cookie quản trị giữa công ty.

## Các giai đoạn và điều kiện nghiệm thu

1. **Khảo sát:** xác nhận giấy phép, số công ty, chính sách truy cập, phiên bản n8n, lưu trữ và cách sao lưu. Kiểm tra các cổng, mạng, proxy production; chọn URL và tên Compose riêng.
2. **Thử riêng:** tạo cấu hình Compose có phiên bản image cố định, volume và khóa mã hóa riêng; kiểm tra health, khởi động lại và khôi phục backup. Chưa kết nối API key sản xuất.
3. **Liên kết:** triển khai module, migration, CRUD và nhật ký kiểm toán; kiểm tra hai công ty không xem hoặc sửa liên kết của nhau, người nghỉ việc và revision cũ được xử lý rõ ràng.
4. **Chạy và theo dõi:** đã có webhook header auth riêng từng công ty, request ID chống gửi trùng và biên nhận đọc công việc. Cần bổ sung execution ID và đối soát tự động cho timeout trước khi dùng cho workflow có tác dụng phụ hoặc chi phí.
5. **Hiển thị editor:** khung nội bộ có sẵn; đăng nhập và quyền workflow do n8n quản lý. Muốn cung cấp cho nhiều khách hàng phải xây dựng và kiểm thử xác thực, cách ly và điều kiện sử dụng tương ứng.
6. **Vận hành:** giám sát số lượt, lỗi và độ trễ; kiểm kê node chạy mã, cấu hình chống SSRF, giới hạn tài nguyên và phục hồi. Theo [hướng dẫn bảo mật n8n](https://docs.n8n.io/deploy/host-n8n/configure-n8n/security/), kiểm tra SSL, quyền API, node và task runner.

## Chạy cùng Docker Compose AI NEO

`compose.yaml` khai báo `n8n` cùng mạng nội bộ với `web` dưới profile `n8n`. Đặt `COMPOSE_PROFILES=n8n` khi muốn chạy nó; thiếu `N8N_ENCRYPTION_KEY`, `NEO_ADMIN_EMAIL` hoặc `N8N_INSTANCE_OWNER_PASSWORD_HASH` thì container từ chối khởi động. `.env` còn chứa URL/API key nội bộ và khóa ký webhook; file phải ở ngoài Git, quyền 0600. Trên máy local hiện tại `N8N_DATA_VOLUME=liem-n8n-preview_n8n_data` và `N8N_DATA_EXTERNAL=true` tái sử dụng volume đã có; cài mới dùng volume tự tạo và `N8N_DATA_EXTERNAL=false`. Bản sao trước khi chuyển lưu tại `var/n8n-backups/before-main-compose`.

Production luôn dùng volume Docker riêng `ai-neo-prod-n8n-data` do Compose quản lý. `compose.prod.yaml` ghi đè tên volume local và `external=false`, nên không dùng `liem-n8n-preview_n8n_data` trên server. Sao lưu volume production cùng với `N8N_ENCRYPTION_KEY`; volume mới chưa có workflow local và cần cấp bản sao trên môi trường production sau khi n8n khởi động.

```bash
docker compose up -d n8n web
docker compose ps
```

Editor mở tại `http://127.0.0.1:${N8N_PORT}` và đăng nhập bằng `NEO_ADMIN_EMAIL` / `NEO_ADMIN_PASSWORD` của Studio. n8n chỉ nhận bcrypt hash qua `N8N_INSTANCE_OWNER_PASSWORD_HASH`, không nhận mật khẩu thuần trong container. Khi đổi mật khẩu admin trong `.env`, cần tạo lại hash bcrypt tương ứng rồi khởi động lại n8n. `N8N_INTERNAL_API_URL=http://n8n:5678`; `N8N_STUDIO_MCP_URL=http://web:8000/mcp`. `N8N_STUDIO_ORIGIN` phải trùng origin trình duyệt mở Studio để iframe được nhúng. Local dùng HTTP loopback và `N8N_SECURE_COOKIE=false`; môi trường HTTPS cần bật cookie an toàn.

### Domain n8n.tiemnet.fun qua Nginx Proxy Manager

Production Compose đặt URL editor/webhook mặc định là `https://n8n.tiemnet.fun/`, bật cookie HTTPS và cho phép nhúng từ `PUBLIC_BASE_URL` của Studio. Có thể đổi domain bằng `N8N_PUBLIC_URL` trong Jenkins Secret file `ai-neo-prod-env`. Backend Studio vẫn gọi n8n qua `http://n8n:5678`; URL công khai chỉ dành cho trình duyệt, webhook và liên kết editor. Cấu hình production này ghi đè `N8N_INTERNAL_EDITOR_URL` loopback cũ trong secret, nên iframe của admin không còn trỏ `127.0.0.1` trên máy người dùng.

1. Tạo DNS `A`/`AAAA` cho `n8n.tiemnet.fun` trỏ tới địa chỉ công khai của máy chạy Nginx Proxy Manager (NPM), không trỏ DNS tới tên container hoặc cổng 5678.
2. Đặt container NPM và `ai-neo-prod-n8n-1` trên cùng mạng Docker `ai-neo-prod_default`. Nếu NPM đã chạy, kiểm tra bằng `docker network inspect ai-neo-prod_default`; có thể nối tạm bằng `docker network connect ai-neo-prod_default <tên-container-NPM>`. Để kết nối bền sau khi tạo lại NPM, khai báo mạng ngoài này trong Compose của NPM.
3. Trong NPM → **Proxy Hosts → Add Proxy Host**: Domain Names `n8n.tiemnet.fun`, Scheme `http`, Forward Hostname/IP `ai-neo-prod-n8n-1`, Forward Port `5678`, bật **Websockets Support**. Máy chủ hiện có thêm container `n8n` của stack khác trên mạng `nginx-network`; dùng tên đó sẽ chuyển nhầm dịch vụ. Không nhập `127.0.0.1` hoặc cổng host `33689` khi NPM chạy trong container cùng mạng.
4. Tab **SSL**: cấp chứng chỉ Let's Encrypt cho `n8n.tiemnet.fun`, bật **Force SSL**. Proxy cuối cần chuyển tiếp các header `X-Forwarded-For`, `X-Forwarded-Host` và `X-Forwarded-Proto`; production n8n đặt `N8N_PROXY_HOPS=1` theo [hướng dẫn proxy của n8n](https://docs.n8n.io/deploy/host-n8n/configure-n8n/basic-configuration/configuration-examples/configure-webhook-urls-with-reverse-proxy/).
5. Sau khi triển khai, mở `https://n8n.tiemnet.fun/` để đăng nhập bằng owner n8n, rồi mở `https://congty.tiemnet.fun/admin/n8n` bằng admin Studio. Hoàn tất Turnstile trên Studio để tải iframe (quyền mở 10 phút theo phiên admin). Widget dùng hostname `congty.tiemnet.fun`; không bật Cloudflare Challenge Page trên domain n8n vì trang challenge không chạy trong iframe khác origin. User Studio không thấy editor; n8n vẫn yêu cầu đăng nhập riêng khi truy cập URL trực tiếp. Xem [cấu hình Turnstile](TURNSTILE.md#mở-editor-n8n-trong-trang-admin).

Nếu NPM ở **máy Docker khác**, tên `ai-neo-prod-n8n-1` không phân giải được. Khi đó cần IP máy chạy n8n và cổng được công bố ra mạng riêng; cấu hình hiện tại chỉ bind `127.0.0.1:33689`, nên không thể dùng IP ngoài máy để tới cổng này. Không mở cổng công khai trước khi giới hạn mạng/firewall và xác định topology proxy.

Nếu trình duyệt báo `DNS_PROBE_FINISHED_NXDOMAIN` ngay sau khi tạo bản ghi DNS, kiểm tra trực tiếp bằng `dig @1.1.1.1 n8n.tiemnet.fun A`. Khi DNS công khai trả IP nhưng máy vẫn báo NXDOMAIN, đợi bộ nhớ DNS âm của resolver hết hạn hoặc làm mới DNS trên máy/trình duyệt; lỗi này xảy ra trước khi yêu cầu tới NPM. Sau khi phân giải được, kiểm tra `curl -I https://n8n.tiemnet.fun/` và `docker exec nginx-proxy-manager curl -I http://ai-neo-prod-n8n-1:5678/`.

Sao lưu cả volume và `N8N_ENCRYPTION_KEY`; mất khóa thì credential n8n không giải mã được. Bản sao local đã được khôi phục trên volume tạm và n8n CLI xuất workflow thành công. API key và khóa ký không được đưa lên trình duyệt hoặc Git. Hướng dẫn [đồng bộ owner qua biến môi trường](https://docs.n8n.io/deploy/host-n8n/configure-n8n/change-instance-owner-email/) yêu cầu bcrypt hash.

### Khóa phát hành ISO

Trên production, web và worker đọc khóa phát hành ISO ở `/run/neo-iso/api-key` từ volume chỉ đọc `ai-neo-prod-iso-service-key`. Khóa `Liêm Studio · ISO workflow service` có thời hạn 365 ngày tính từ lúc cấp. Khi thay khóa, quản trị viên thay tệp trong volume theo cách nguyên tử, giữ quyền `0600` và UID của worker. Kiểm tra khóa mới truy cập được API trước khi thu hồi khóa cũ. Các tích hợp n8n khác tiếp tục lấy khóa từ `N8N_INTERNAL_API_KEY`.

### Cấp và sử dụng bản sao

Workflow gốc [studio-jobs-master.json](../ai_neo/n8n/workflows/studio-jobs-master.json) có ID `liem-studio-master`, đang tắt. Nó gồm Manual Trigger, Webhook Trigger, HTTP Request gọi MCP `neo_list_jobs` và ghi chú. `company_id` trong mẫu gốc là placeholder; không chạy trực tiếp.

1. Admin mở `/admin/n8n`, chọn công ty và nhân sự phụ trách, rồi **Cấp bản sao**. Studio tạo token MCP chỉ đọc riêng cho công ty, hai credential n8n (đọc MCP và xác thực webhook), bản sao workflow có ID riêng và ánh xạ trong database. Token chỉ lưu dạng hash trong Studio; n8n mã hóa credential bằng khóa của instance. Một công ty hiện chỉ có một bản sao đang quản lý.
2. Admin bấm **Bật workflow**. Studio gọi API n8n để publish và thử webhook đọc danh sách công việc; chỉ hiển thị nút chạy cho chủ công ty sau khi thử thành công. Nếu mất kết nối MCP, cần kiểm tra mạng Docker và credential trước khi bật lại.
3. User mở Công ty → Workflow n8n và bấm **Chạy kiểm tra công việc**. Backend Studio kiểm tra quyền chủ công ty, gửi request ID một lần tới webhook với header ký riêng công ty, nhận danh sách qua MCP và lưu trạng thái, số công việc, hash phản hồi. User không cần tài khoản n8n và không thấy editor/API key/token. Nếu webhook timeout hoặc lỗi, biên nhận là `uncertain`; không tự gửi lại. Admin đối soát trong n8n trước khi chạy lại.
   Nút **Phó giám đốc kiểm tra và điều hành** chạy cùng bước đọc qua n8n trước; nếu thành công mới áp dụng cơ chế giám sát hiện có của Studio: ưu tiên việc đang xếp hàng, giao quản lý kiểm ảnh/danh mục đủ điều kiện, đánh dấu lỗi cần chủ xử lý. Báo cáo được gắn với mã lượt chạy để tránh áp dụng lặp; các khoản media chỉ xử lý theo chính sách duyệt và ngân sách có sẵn.
4. Admin bấm **Thu hồi bản sao** để xóa token MCP ở Studio, unpublish và xóa workflow cùng credential trên n8n. Nếu n8n không xóa được, token đã vô hiệu; admin phải dọn tài nguyên còn sót trong n8n.

Key local hiện có scope `workflow:read/create/delete/activate/deactivate` và `credential:create/delete`, hạn 30 ngày. Khi hết hạn, tạo key mới và cập nhật `N8N_INTERNAL_API_KEY` trong `.env`; không ghi vào `.env.example`. `N8N_RUN_SIGNING_KEY` là hex ngẫu nhiên tối thiểu 32 byte; phải giữ ổn định để các webhook đã cấp tiếp tục nhận header. Đổi khóa này đòi cấp lại credential webhook cho từng công ty hoặc thu hồi và cấp bản sao mới.

### Đã kiểm thử và giới hạn

- n8n Docker local 2.48.4 đã chạy trong Compose chính. Đăng nhập bằng admin gốc HTTP 200; API đọc master thành công; đã cấp, publish và chạy bản sao trên công ty local, trả `success` với 13 công việc. `tests/test_n8n_bindings.py` kiểm tra quyền admin/user, CSRF, cách ly công ty, idempotency phó giám đốc và thu hồi.
- Database local chính vẫn có thể cũ hơn production; kết quả 13 công việc chỉ chứng minh môi trường local. Phó giám đốc chưa được bấm trên dữ liệu local thật để tránh tự ưu tiên hoặc xếp lại việc không chủ đích trong lúc nghiệm thu.
- Luồng n8n mẫu chỉ đọc công việc, tối đa 500 mục. Quyết định điều hành do Studio thực hiện sau đó bằng chính sách hiện có. Biên nhận timeout chưa có execution ID để đối soát tự động. Đã diễn tập khôi phục workflow từ backup sang volume tạm; chưa thử phục hồi credential có mã hóa vì mẫu gốc chưa chứa credential.
