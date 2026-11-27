# Cloudflare Turnstile cho đăng nhập và editor n8n

Domain production: **https://congty.tiemnet.fun**. Tích hợp bảo vệ đăng nhập của cả admin và user. Tài khoản vẫn do admin tạo; các API đã xác thực và MCP không phải giải captcha.

## Cấu hình Cloudflare

1. Trong Cloudflare Dashboard → **Turnstile**, tạo hoặc mở widget, chọn **Managed**.
2. Thêm **`congty.tiemnet.fun`** vào Hostnames (không có `https://`, cổng hay dấu `/`).
3. Lấy **Site Key** và **Secret Key**; Secret Key chỉ đặt ở server.

Không cần chuyển DNS của website qua proxy Cloudflare để dùng Turnstile. Xem [hướng dẫn Cloudflare](https://developers.cloudflare.com/turnstile/get-started/).

## Docker và Jenkins

Trong cấu hình production, điền:

```dotenv
PUBLIC_BASE_URL=https://congty.tiemnet.fun
TURNSTILE_ENABLED=true
TURNSTILE_SITEKEY=<Site Key của widget>
TURNSTILE_PRODUCTION_SECRET_KEY=<Secret Key của cùng widget>
TURNSTILE_HOSTNAMES=congty.tiemnet.fun
```

Với Jenkins, cập nhật **Secret file `ai-neo-prod-env`** đang dùng, giữ các giá trị khác như cổng, UID/GID và API key. Sau đó chạy pipeline. `.env` trên máy phát triển không tự được chuyển lên Jenkins. Giai đoạn **Validate production config** kiểm tra đủ key/hostname trước khi thay container và chỉ in trạng thái bật/tắt, không in secret.

Với Docker Compose trực tiếp, đặt biến trong `.env` rồi chạy `docker compose up -d --build web`. Compose đã truyền `.env` vào container. Nếu chạy Python trực tiếp, cần export các biến vào môi trường trước khi chạy `python3 -m ai_neo.server`; ứng dụng không tự đọc `.env`.

- `TURNSTILE_ENABLED=auto` (mặc định): bật khi có ít nhất một key; thiếu key còn lại sẽ báo lỗi cấu hình.
- `true`: bắt buộc đủ key; không khởi động web với cấu hình thiếu.
- `false`: chủ động tắt, dùng cho máy phát triển không bật captcha.
- `TURNSTILE_HOSTNAMES`: danh sách hostname chính xác, ngăn cách bằng dấu phẩy. Để trống sẽ lấy hostname từ `PUBLIC_BASE_URL`; không lấy hostname do request gửi lên.

Không đưa Secret Key vào Git, HTML, JavaScript hoặc log. `.env` và `.env.*` (trừ file example) đã được Git bỏ qua. Không dùng key test cho production; ứng dụng từ chối các key test Cloudflare trên hostname công khai.

## Cách kiểm tra

Mở cửa sổ ẩn danh tại **https://congty.tiemnet.fun/login**. Widget hiện phía trên nút đăng nhập; nút được mở sau khi xác minh xong. Nhập sai mật khẩu sẽ tải lại widget; captcha hết hạn/lỗi có nút **Thử xác minh lại**. Không có token hợp lệ thì server không kiểm tra mật khẩu và không tạo session. Phiên đã đăng nhập vẫn dùng bình thường.

Server gọi [Siteverify](https://developers.cloudflare.com/turnstile/get-started/server-side-validation/) qua HTTPS, kiểm tra `success`, hostname, action `login`, thời hạn và mã gắn với form CSRF. Token được lưu dưới dạng digest trong SQLite trong 10 phút để ngăn dùng lại đồng thời, kể cả sau khi web khởi động lại. Không lưu token captcha gốc. Mất kết nối Cloudflare, lỗi key hoặc phản hồi không hợp lệ đều chặn lượt đăng nhập; lỗi mạng trả HTTP 503 để người dùng thử lại.

Trang đăng nhập cho phép script/iframe từ `https://challenges.cloudflare.com` trong [CSP](https://developers.cloudflare.com/turnstile/reference/content-security-policy/). Không thêm `unsafe-inline` hoặc `unsafe-eval`. Nếu reverse proxy đặt CSP riêng, cần cho phép domain Cloudflare tương ứng ở `script-src`, `frame-src`, `connect-src`; không cache trang đăng nhập hoặc API xác minh.

## Mở editor n8n trong trang admin

Tại `/admin/n8n` hoặc trang n8n của công ty, admin giải Turnstile trước khi Studio tải iframe n8n HTTPS. Server kiểm tra action `n8n_editor`, hostname, context CSRF và token dùng một lần; quyền mở iframe gắn với phiên admin trong 10 phút. Cấu hình dùng cùng widget và key của Studio, chỉ cần hostname `congty.tiemnet.fun` trong widget. Nếu chưa cấu hình Turnstile, editor HTTPS không được tải trong Studio. n8n vẫn yêu cầu đăng nhập riêng bằng tài khoản owner.

Turnstile trên Studio chỉ kiểm soát việc **Studio tải iframe**. Truy cập trực tiếp `n8n.tiemnet.fun` vẫn do đăng nhập n8n bảo vệ. Không bật Cloudflare Challenge Page trên domain n8n nếu cần nhúng iframe; Challenge Page không hoạt động trong iframe khác origin. Xem [Cloudflare Challenges](https://developers.cloudflare.com/cloudflare-challenges/concepts/how-challenges-work/). Nếu reverse proxy đặt CSP riêng, `frame-src` của trang Studio cần cho phép cả `https://challenges.cloudflare.com` và `https://n8n.tiemnet.fun`.

Nếu widget báo `110200`, kiểm tra domain trong Hostnames. Key production thường không cho phép `localhost`/`127.0.0.1`; dùng domain đã đăng ký để kiểm tra thật. [Key test chính thức](https://developers.cloudflare.com/turnstile/troubleshooting/testing/) trả metadata khác production, nên test của repo mock Siteverify để kiểm tra đầy đủ hostname/action/context, không có nhánh bỏ qua kiểm tra metadata trong production.

```bash
PYTHONPATH=tests:. python3 -m unittest test_turnstile test_http_turnstile -q
```
