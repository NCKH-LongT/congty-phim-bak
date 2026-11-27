# Liêm's Studio

Văn phòng Liêm's 3D và bảng sản xuất phim cho nhiều công ty. Nhân viên có tên người Việt, vai trò và prompt riêng; mỗi phòng ban dùng một model AI chung cho công việc. Mỗi công ty chỉ dùng một loại workflow: **phim → Liêm Movie (6 phòng, 11 chuyên viên)**; **lĩnh vực khác → workflow custom kéo thả**. Công việc được lưu và chuyển bước theo đầu vào, phiên bản và chế độ duyệt.

## Tài liệu hướng dẫn

- [Hướng dẫn sử dụng có ảnh minh họa, các bước duyệt và mẫu yêu cầu cập nhật](HUONG_DAN_SU_DUNG.md)
- [Skill phòng ban và phó giám đốc](docs/DEPARTMENT_SKILLS.md) · [Phân quyền và API key](docs/PHAN_QUYEN_VA_API_KEY.md) · [Gợi ý model tiết kiệm](docs/OPENROUTER_ECONOMY.md)
- [Liêm IT, skill ISO/IT dùng chung và menu theo công ty](docs/LIEM_IT_AND_SYSTEM_SKILLS.md)
- [Kế hoạch và đồng bộ Film Studio](docs/FILM_PLAN_SYNC.md) · [Dự án và MCP AI ngoài](docs/PROJECT_AND_EXTERNAL_AI_MCP.md) · [MCP nội bộ](docs/MCP.md)
- [Nhật ký và trạng thái kết nối](docs/NHAT_KY_VA_KET_NOI.md) · [Nạp PayOS và chi phí](docs/BILLING_AND_PAYOS.md) · [Turnstile](docs/TURNSTILE.md)
- [Cấu trúc source](docs/CAU_TRUC_SOURCE.md) · [Triển khai sau Nginx Proxy Manager](docs/NGINX_PROXY_MANAGER.md) · [Tư vấn vận hành](docs/CONG_TY_TU_VAN_HANH.md)
- [Agent ngữ cảnh tài liệu cho Codex](docs/HUONG_DAN_AGENT_NGU_CANH.md)
- [Kế hoạch tích hợp n8n](docs/N8N_INTEGRATION_PLAN.md) · [Giới hạn đầu vào AI](docs/INPUT_LIMIT_AND_AI_GUARDRAILS.md)
- [Kế hoạch Liêm ISO và trạng thái triển khai](update2.md)
- [Đề án Liêm ISO xây công ty custom và checklist n8n tổng quát](update5.md)
- [Dựng phim trực tiếp: trưởng phòng tự duyệt, realtime và trạng thái chuyển đổi AI Film](update6.md)

## Công ty custom với Liêm ISO

Sau khi tạo **Lĩnh vực khác · Workflow custom**, mở **Bàn với Liêm ISO để xây công ty** trên trang công ty. Trao đổi mục tiêu, phòng ban, nhân sự, skill, bước bàn giao và nhu cầu kết nối. Liêm ISO lưu đề án để chủ công ty duyệt đúng hash; khi duyệt, backend tạo tổ chức, skill và các bước local. Gán model văn bản cho Phòng ISO trước khi chat để lập đề án, rồi cho từng phòng chuyên môn trong **Model & nhân sự**. Với đề án chỉ có bước văn bản `custom/script`, tất cả bước cần chủ duyệt và không có connector ngoài, admin vào **Quản trị n8n → công ty → Phát hành graph custom lên n8n**; sau khi graph active, chủ công ty chạy từ **Phòng ISO**. Mỗi node giao một bước cho agent theo role slot, backend chờ mọi bước phụ thuộc được duyệt rồi mới xử lý. Runner chỉ chạy model local hoặc model từ xa đã xác nhận miễn phí; model có phí chờ cổng giữ/thu credit. Nếu phòng chưa có model, nhân viên nói rõ cần cấu hình. Connector/API key/OAuth và bước media chưa có adapter được kiểm chứng nên bị chặn phát hành; không dán credential vào chat/mailbox. Xem [trạng thái và checklist](update7.md).

Trang công ty, Workflow và Phòng ISO hiển thị điều kiện còn thiếu theo từng bước. Form chạy n8n chỉ hiện khi cấu hình local sẵn sàng; worker chỉ nhận việc sau khi **mọi node** đã gửi callback. Nếu n8n trả lời nhưng thiếu callback, lượt ở trạng thái cần đối soát tại Phòng ISO, không tự gửi lại.

## Dựng phim trực tiếp (đang chuyển đổi)

Route và worker gọi Film Studio MCP đã ngừng hoạt động. Kế hoạch cũ được đóng băng khi nâng schema; lịch sử và biên nhận vẫn còn để xuất và đối soát. Chủ công ty dùng **Dựng phim trực tiếp** để tạo run trong kho riêng của revision n8n đã phát hành, hoặc chuyển văn bản/ảnh cục bộ đã duyệt từ kế hoạch cũ. Việc chuyển không tự gọi model. Asset chỉ có trên AI Film cần tải file thật lên lại; xem [thiết kế và checklist](update4.md).

Khi tạo run, chọn **Tôi duyệt từng bước** hoặc **Trưởng phòng duyệt tự động**. Chế độ tự động tạo trưởng phòng cho mỗi phòng sản xuất, dùng model văn bản đã xác nhận giá để đánh giá brief, bản nháp và chứng cứ asset; quyết định, người duyệt và lý do nằm trong kho workflow. Shot list có manifest có thứ tự; bước video, phụ đề và nhạc phải đủ đúng một asset theo shot trước khi duyệt. Worker tự dựng code shot hoặc gọi model video, xếp Whisper, tạo nhạc Lyria và ghép master theo manifest khi cấu hình sẵn. Lượt provider chưa rõ kết quả luôn dừng để đối soát. Ảnh/nhạc/video hiện được đánh giá từ metadata và hash, chưa có model thị giác/nghe riêng. Nếu thiếu model, ngân sách hoặc nhà cung cấp trả lỗi, bước dừng và hiển thị lý do. Trang run nhận thay đổi qua SSE, có tải lại dự phòng khi proxy không giữ được kết nối. [Phạm vi và checklist còn lại](update7.md#tiến-độ-direct-film-u6-trong-lượt-20112026).

Menu **Model phim video** cho admin cấu hình BytePlus Seedance, Vertex AI Veo, API video tùy chỉnh, Google Lyria và FFmpeg. Giá Veo/Lyria hiển thị là dự trù, cần kiểm tra theo tài khoản trước khi bật. Vertex AI đọc service account từ `GOOGLE_APPLICATION_CREDENTIALS`; các model khác dùng key nhập trong menu. Trước khi dán key, tạo một Fernet key bằng lệnh trong [.env.example](.env.example) và đặt `DIRECT_FILM_KEY_ENCRYPTION_KEY` trong `.env` hoặc Jenkins Secret file `ai-neo-prod-env`. Giữ nguyên khóa này qua các lần deploy và sao lưu cùng secret; nếu mất khóa, key phim đã lưu không giải mã được. Key được mã hóa trong SQLite chung, không đưa vào kho workflow hay HTML; key lưu từ phiên bản cũ được chuyển sang dạng mã hóa khi ứng dụng khởi động với khóa server. Bản sao lưu DB cũ vẫn cần giữ kín. Ảnh và model văn bản vẫn được gán ở cấu hình phòng ban. Chủ công ty đặt trần API cho từng run; mặc định 0 USD chỉ cho dựng bằng code. Đường FFmpeg ghép ảnh thành shot preview, nối shot đã duyệt, cue nhạc và phụ đề thành MP4. **Shot FFmpeg từ ảnh tĩnh là preview dựng bằng code**, không phải video do model tạo.

Whisper local chạy bằng `docker compose --profile film-whisper up -d film-whisper`; lần đầu cần tải trọng số model vào `/data/whisper-models`. Có thể đặt `WHISPER_MODEL=tiny|base|small` và giới hạn `WHISPER_CPUS`, `WHISPER_MEMORY`. Worker tạo bản nháp SRT/VTT; ở chế độ trưởng phòng, phụ đề khớp kịch bản và không có cờ đối chiếu được chuyển tới bước edit để trưởng phòng duyệt, còn phụ đề có cờ cần người dùng sửa nội dung. Với clip không có tiếng nói, chọn caption từ kịch bản. Trước khi triển khai production, xuất lịch sử bằng `python scripts/export_legacy_film.py /data/ai-neo.sqlite3 COMPANY_UUID /data/legacy-export-YYYYMMDD`; thư mục xuất chứa nội dung phim, cần giữ kín và sao lưu. Kho revision mới có thể sao lưu bằng `python scripts/workflow_archive.py backup /data COMPANY_UUID REVISION_UUID /backup/revision`, kiểm bằng `verify /backup/revision`, khôi phục vào kho trống bằng `restore /backup/revision /data`. Backend không tự tải file cũ từ AI Film hoặc chạy lại Sơn.

Trên Jenkins production, thêm `film-whisper` vào `COMPOSE_PROFILES` trong Secret file `ai-neo-prod-env` để pipeline bật container riêng. Pipeline build image Whisper cùng mã release. Các adapter provider mới và worker Whisper chưa có biên nhận chạy live trên production trong repository này. Cấu hình key, service account, giá, n8n revision và kiểm thử một run trước khi dùng lượt có phí. Với user thường, đặt `DIRECT_FILM_CREDITS_PER_USD` trong secret production để giữ credit trước mỗi request, kể cả lượt kiểm duyệt của trưởng phòng; biên nhận có chi phí thực tế sẽ chỉ trừ số credit tương ứng (không quá khoản đã giữ), xác nhận thất bại hoàn giữ, còn kết quả chưa rõ tiếp tục giữ chờ đối soát. Admin được miễn credit như các lượt ảnh hiện có. Mã legacy còn giữ cho export và migration đọc lịch sử, xem [checklist chuyển đổi](update7.md#tiến-độ-direct-film-u6-trong-lượt-20112026).

Trên production, các script xuất/khôi phục có sẵn trong image ở `/app/scripts/`. Ví dụ `docker exec ai-neo-prod-web-1 python /app/scripts/export_legacy_film.py /data/ai-neo.sqlite3 COMPANY_UUID /data/legacy-export-YYYYMMDD`. Sao lưu thư mục xuất ra nơi an toàn trước khi xóa bản trên server.

Khi tạo hoặc chuyển một run, chọn tỷ lệ **9:16 dọc** hoặc **16:9 ngang**. FFmpeg giữ tỷ lệ đó từ shot dựng bằng code đến master; phim cũ “Cuộc đời thái giám Toàn” cần 9:16 theo synopsis, dù metadata dự án Film Studio ghi 16:9.

## Liêm ISO (pilot)

Mỗi công ty mặc định có **Phòng ISO · Liêm ISO**, **Phòng IT · Liêm IT** và **Phòng Phó Giám Đốc · Liêm Phó Giám Đốc**. Admin phát hành riêng skill chung của cả ba tại `/admin/system-skills`. Chủ công ty chọn model cho Phó Giám Đốc tại **Skill phòng ban**; đề xuất cải tiến chỉ phát sinh từ việc đã dùng skill và có vấn đề chất lượng, luôn chờ chủ duyệt. Giữ bản hiện hành cùng hai bản cũ. Gán model cho ISO/IT tại **Model & nhân sự**; ở công ty custom, nếu chưa gán thì các agent này báo thiếu model khi chat. Công ty phim cũ vẫn có chat Ollama nội bộ. Duyệt và phát hành vẫn qua cổng quyền backend. Xem [trạng thái và checklist](update7.md).

## Skill phòng ban

Mỗi phòng có skill chuyên môn với lịch sử phiên bản. Vào **📚 Skill phòng ban** để xem, sửa, khôi phục hoặc nhờ Phó Giám Đốc cải tiến skill phòng và skill riêng từng nhân sự. Phó Giám Đốc chỉ soạn đề xuất cá nhân sau khi người đó đã dùng skill cho việc thật và có lỗi/góp ý phù hợp; chủ công ty duyệt trước khi áp dụng. Mỗi skill giữ bản hiện tại và hai bản cũ; công việc đang chạy giữ snapshot lúc nhận việc. Chọn model văn bản riêng cho Phó Giám Đốc, ngân sách mỗi ngày và chế độ tự cải tiến. Kết quả báo qua mailbox và nhật ký agent.
Xem [hướng dẫn skill và cấu hình phó giám đốc](docs/DEPARTMENT_SKILLS.md).

## Chạy 24/7 bằng Docker

Máy chủ cần cài Docker Engine và Docker Compose, luôn bật máy và cho Docker tự khởi động cùng hệ điều hành. Tại thư mục này:

```bash
cp .env.example .env
```

Sửa `LOCAL_UID` và `LOCAL_GID` trong `.env` theo kết quả `id -u` và `id -g`, rồi chạy:

Muốn chạy n8n local, đặt `COMPOSE_PROFILES=n8n` và điền `NEO_ADMIN_EMAIL`, `N8N_ENCRYPTION_KEY`, `N8N_INSTANCE_OWNER_PASSWORD_HASH` trong `.env` trước khi chạy Compose. Pipeline production chỉ bật n8n khi secret production khai báo profile và đủ ba biến này.

Nginx Proxy Manager cho `n8n.tiemnet.fun` cùng Docker host: nối NPM vào mạng `ai-neo-prod_default`, tạo Proxy Host `n8n.tiemnet.fun` → `http://ai-neo-prod-n8n-1:5678`, cấp HTTPS. Tên `n8n` có thể trỏ sang container của stack khác khi NPM tham gia nhiều mạng. Xem [hướng dẫn domain và kiểm tra n8n](docs/N8N_INTEGRATION_PLAN.md#domain-n8ntiemnetfun-qua-nginx-proxy-manager).

```bash
mkdir -p var
docker compose up -d --build
docker compose ps
```

Mở **http://127.0.0.1:18080**. `NEO_PORT` trong `.env` là cổng trên máy chủ; ứng dụng trong container vẫn nghe cổng `8000`. Nếu cổng `18080` đã được dùng, chọn một cổng khác và sửa `PUBLIC_BASE_URL` cho khớp. Ollama chỉ dùng mạng Docker nội bộ, không công bố cổng `11434`. Dịch vụ `web`, `worker`, `discord-worker`, `media-worker`, `npc-worker` và `ollama` có `restart: unless-stopped`; `web` và `ollama` có healthcheck. `worker` xử lý kịch bản/shot; `discord-worker` gửi thông báo và đọc lệnh Discord mà không chạy job AI; `media-worker` dựng MP4, `npc-worker` lo lời nói và sinh hoạt Liêm's. Container `ollama-init` tự tải model nhỏ `qwen3:1.7b` lần đầu (khoảng 1,4 GB); model được giữ trong volume `ollama_data`. Dữ liệu SQLite, ảnh và video nằm trong `./var` khi tạo lại container. Xem log bằng `docker compose logs -f web worker discord-worker media-worker npc-worker ollama`, cập nhật bằng `docker compose up -d --build`, dừng bằng `docker compose down`. Sao lưu cả thư mục `var`, đặc biệt `ai-neo.sqlite3`, `artifacts/`, `videos/` và `exports/`.

Ollama chạy bằng CPU có thể tạo một luồng cho mỗi lõi, nên `htop` hiện nhiều dòng `llama-server` cùng model/cổng dù chỉ có một tiến trình và bộ nhớ dùng chung. AI NEO mặc định gửi `NEO_OLLAMA_THREADS=4` cho mỗi lượt tạo lời thoại, quyết định quán và chat local; Compose giới hạn tổng CPU container Ollama bằng `OLLAMA_CPUS=4.0`. `OLLAMA_NUM_PARALLEL=1` chỉ giới hạn số yêu cầu đồng thời, không giới hạn CPU. Có thể giảm hai biến trong `.env` xuống `2` và `2.0` nếu máy còn bận; thời gian trả lời sẽ tăng. Sau khi đổi, áp dụng bằng `docker compose up -d --no-deps --force-recreate ollama npc-worker worker web`, kiểm tra bằng `docker stats` và `docker compose exec ollama ollama ps`. Giới hạn Compose chỉ áp dụng cho Ollama chạy trong container của dự án này; nếu Ollama chạy trực tiếp trên host hoặc ở container khác thì cần cấu hình tại nơi đang chạy.

Khi chạy với dữ liệu mới, ứng dụng tạo admin mặc định `admin@ai-neo.local` và ghi mật khẩu ngẫu nhiên vào `var/admin-credentials.txt` (quyền file 600). Có thể đặt `NEO_ADMIN_EMAIL` và `NEO_ADMIN_PASSWORD` trong `.env` **trước lần chạy đầu tiên**. Với dữ liệu cũ chưa có admin, tài khoản đầu tiên được nâng quyền admin. Đăng ký công khai đã ẩn; admin dùng trang **Quản lý tài khoản** để tạo user/admin và khóa tài khoản.

Nếu dùng Docker Desktop trên Linux, hãy bật dịch vụ Docker Desktop trong phần ứng dụng khởi động cùng hệ thống và bật `loginctl enable-linger <tên-user>` để user service tiếp tục hoạt động sau khi đăng xuất. Máy vẫn phải được bật và không ở chế độ ngủ.

Compose chỉ mở cổng trên `127.0.0.1`. Nếu muốn duyệt từ Discord qua Internet hoặc kết nối OAuth từ máy khác, đặt reverse proxy HTTPS trước ứng dụng và sửa `PUBLIC_BASE_URL=https://ten-mien-cua-ban` trong `.env`; proxy chuyển tiếp vào `127.0.0.1:${NEO_PORT}` (mặc định `18080`). Ứng dụng tự bật cookie `Secure` khi URL này dùng HTTPS. Không dùng `localhost` làm `PUBLIC_BASE_URL` khi truy cập từ máy khác.

Để nhận thông báo Discord, đăng nhập tài khoản chủ công ty, mở **Discord của tôi** (`/account/discord`), lưu Webhook URL của kênh rồi bấm **Gửi thông báo thử**. Chỉ cần webhook để nhận thông báo; bot token chỉ cần cho lệnh `!neo`. `discord-worker` tự gửi các mục đang chờ, chỉ đánh dấu đã gửi sau khi Discord nhận thành công và thử lại khi lỗi. Kiểm tra tiến trình bằng `docker compose ps discord-worker` và `docker compose logs --tail 50 discord-worker`.

Công ty mới có ba phòng ISO, IT, Phó Giám Đốc và một workflow điều hành riêng. `system-worker` chỉ cấp workflow và phát xu mô phỏng, không gọi model; khi chạy trực tiếp dùng `python3 -m ai_neo.system_worker`. Để cấp lên n8n, điền `N8N_INTERNAL_API_URL`, `N8N_INTERNAL_API_KEY`, `N8N_RUN_SIGNING_KEY` và `N8N_STUDIO_MCP_URL` trong `.env`; xem trạng thái tại **Workflow n8n** của công ty. Ba agent hệ thống nhận 1 Liem Coin/phút từ lúc tạo; phút thiếu được bù khi worker chạy lại. Công ty cũ có nút cấp bổ sung trong **Quản trị n8n**. Muốn xóa công ty, mở trang công ty hoặc menu công ty → **Xóa công ty**, rồi nhập đúng tên trong **Model & nhân sự**.

Nếu còn job đang chạy hoặc lượt chưa đối soát, trang tiếp theo liệt kê các lượt và cho xác nhận xóa cả công ty lẫn công việc trong hệ thống. Nếu danh sách thay đổi trước khi xác nhận, cần xem lại danh sách mới. Các lệnh đã gửi tới nhà cung cấp có thể vẫn chạy hoặc phát sinh phí; khoản credit đang giữ được lưu riêng và tiếp tục giữ cho đến khi admin đối soát tại **Nhật ký công ty đã xóa**. Xóa dữ liệu cục bộ không bảo đảm hủy được tác vụ đã gửi ra ngoài.

Nếu trạng thái workflow báo HTTP 401/403, kiểm tra hoặc tạo lại `N8N_INTERNAL_API_KEY` trong n8n với quyền đọc/tạo/bật workflow và tạo credential, sau đó khởi động lại `system-worker`. Bản ghi vẫn ở trạng thái chờ và worker tự thử lại; hệ thống không đánh dấu đã cấp khi n8n từ chối.

### Domain production trỏ cổng nào?

| Nơi chạy | Đích upstream |
| --- | --- |
| Production qua Jenkins (`NEO_DEPLOY_PORT=18081`) / `.env.production.example` | `http://127.0.0.1:18081` |
| Local theo `.env.example` | `http://127.0.0.1:18080` |
| Proxy container cùng Docker network với web | `http://<tên-container-web>:8000` |

`NEO_PORT` trong **Secret file đang deploy** quyết định cổng thật. DNS domain trỏ IP server; Nginx/Caddy/Cloudflare Tunnel chuyển tiếp tới upstream. Đặt `PUBLIC_BASE_URL=https://congty.tiemnet.fun`. Với Nginx chạy **trên host**, thêm vào server HTTPS đã cấu hình chứng chỉ cho domain:

```nginx
location / {
    proxy_pass http://127.0.0.1:18081;
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_read_timeout 300s;
}
```

Kiểm tra trên server: `curl -f http://127.0.0.1:18081/healthz` phải trả `ok`. Xem cổng đang publish bằng `docker ps --filter label=com.docker.compose.project=ai-neo-prod --filter label=com.docker.compose.service=web --format '{{.Names}} {{.Ports}}'`. Nếu proxy nằm trong container riêng, `127.0.0.1` là chính container proxy; hãy nối proxy/web vào cùng Docker network và dùng tên container web ở cổng 8000. [Docker: published ports và địa chỉ localhost](https://docs.docker.com/engine/network/port-publishing/).

Chạy trực tiếp bằng Python 3.11+ nếu không dùng Docker:

```bash
python3 -m ai_neo.server
python3 -m ai_neo.worker
python3 -m ai_neo.system_worker
python3 -m ai_neo.discord_worker
python3 -m ai_neo.media_worker
python3 -m ai_neo.npc_worker
```

Chạy sáu lệnh trong sáu terminal. Mặc định ứng dụng mở ở `127.0.0.1:8000`, dữ liệu ở `var/ai-neo.sqlite3`. Nếu muốn dựng MP4 khi chạy trực tiếp, cài `ffmpeg` và `ffprobe` vào hệ điều hành.

### Docker Desktop và SQLite

Nếu Docker Desktop gặp `Fatal Python error: Bus error` / exit code `135` tại lệnh SQLite trong web hoặc npc-worker, dùng `compose.desktop.yaml` để đặt dữ liệu trên filesystem trong máy ảo Docker. File override này thay mount `/data` của **cả năm dịch vụ** bằng volume ngoài `ai-neo-desktop-data` (`NEO_DESKTOP_DATA_VOLUME` để đổi tên).

**Trước khi chuyển dữ liệu đang có:** dừng web và các worker, sao lưu SQLite, tạo volume, đưa bản sao nhất quán của SQLite và các thư mục asset/artifact vào volume, cấp quyền cho `LOCAL_UID:LOCAL_GID` (mặc định `1000:1000`). Kiểm tra `PRAGMA quick_check` rồi mới khởi động. Giữ dữ liệu gốc để đối chiếu; không chạy đồng thời hai bộ dịch vụ trên hai bản database.

```bash
# Sau khi volume đã được tạo và dữ liệu đã được chuyển:
docker compose -f compose.yaml -f compose.desktop.yaml up -d --build
```

Có thể đặt `COMPOSE_FILE=compose.yaml:compose.desktop.yaml` trong `.env` local để các lần `docker compose` sau tiếp tục dùng cùng volume. Nếu có override riêng cho local, nối file đó vào cuối danh sách. `compose.prod.yaml` vẫn dùng cấu hình dữ liệu production riêng.

Sau chuyển đổi, dữ liệu mới nằm trong Docker volume, **không còn ghi vào `./var/ai-neo.sqlite3`**. Sao lưu database đang dùng bằng SQLite backup trong container; giữ cả asset/artifact cùng volume. Không chạy script sửa bản database cũ trên host rồi kỳ vọng container nhận thay đổi.

## Cấu hình model và nhân sự

**Bảng giá ảnh & ví credit:** admin mở **Bảng giá Film Studio** (`/admin/billing`) để đồng bộ giá MCP, chỉnh giá bán USD và tỷ giá VND; user nạp tại **Ví credit · Nạp PayOS** (`/account/credits`). **1 credit = 1 VND; admin dùng nội bộ không trừ ví.** Seedream giữ credit trước mỗi ảnh và thu khi có PNG thành công. Xem [cấu hình PayOS, webhook và chính sách phí ảnh](docs/BILLING_AND_PAYOS.md). Cần admin công bố giá/tỷ giá và cấu hình kênh PayOS trước khi user nạp thật.

Xem [API key theo công ty và quyền Admin/User](docs/PHAN_QUYEN_VA_API_KEY.md) để biết ai nhập key, khi nào dùng chung key môi trường, giới hạn tài nguyên và quyền truy cập giữa các tài khoản.

### Hạn mức worker và job theo tài khoản

Admin mở **Quản lý tài khoản** (`/admin/users`) để đặt **Worker tối đa** và **Job chạy đồng thời** khi tạo tài khoản hoặc tại **Lưu hạn mức** của từng user. Khi **Tạo công ty**, admin có thể chọn **Chủ công ty** và mở **Hạn mức tài nguyên của chủ công ty** để cấu hình ngay; để trống thì kế thừa hạn mức đã lưu. Công ty tạo hộ xuất hiện trong tài khoản của chủ công ty được chọn.

- User mới và dữ liệu cũ mặc định **4 worker / 2 job**. Hạn mức dùng chung trên **tổng công ty của user**, nên tạo thêm công ty vẫn dùng cùng số chỗ xử lý.
- **Worker**: tổng lượt đang xử lý công việc AI, render, chat khách hàng và hội thoại/suy ngẫm/quyết định kinh doanh của NPC. Đây là chỗ xử lý trong nhóm worker chung của máy chủ. **Job**: phần dành cho workflow phim/custom, việc được giao qua chat/mail/lịch và render take/timeline. Job đang chờ duyệt hoặc chờ công cụ không chiếm chỗ xử lý.
- Nhập số nguyên **0–256**, số job không vượt số worker. Ví dụ **4 worker / 2 job** cho chạy tối đa hai công việc, còn chỗ cho chat/NPC. **2 worker / 0 job** tạm dừng công việc mới, vẫn cho đời sống/chat; **0 / 0** tạm dừng mọi lượt AI/render mới của user.
- Job đủ đầu vào nhưng hết chỗ vẫn ở hàng đợi và tự chạy khi có chỗ; không gọi API trước khi được nhận. Chat trả thông báo bận (HTTP 429) để user thử lại. Số đang dùng hiển thị ở danh sách công ty, Model & nhân sự và trang quản lý tài khoản.
- Giảm hạn mức có hiệu lực cho lượt nhận tiếp theo; lượt đang chạy được hoàn thành. User thường chỉ xem, không được tự đổi hạn mức hoặc đổi chủ công ty qua API. Tài khoản bị khóa dừng nhận việc mới.
- Tài khoản có **role admin không bị giới hạn theo tài khoản**, hiển thị `∞`; các số lưu chỉ áp dụng nếu hạ quyền về user. Tốc độ thực tế vẫn phụ thuộc tài nguyên máy chủ, nhóm worker và năng lực API/Ollama. `NEO_WORKFLOW_CONCURRENCY` là số luồng workflow của máy chủ, không nhân riêng cho từng user.

Hạn mức được kiểm tra trong giao dịch SQLite khi nhận việc, dùng chung cho worker, media-worker và npc-worker trên cùng cơ sở dữ liệu. Các lượt chat/NPC có chỗ giữ tạm được gia hạn khi đang chạy và tự hết hạn sau tối đa 180 giây nếu tiến trình chết. Lịch văn phòng và đồng hồ sinh hoạt vẫn hoạt động; công việc được lịch tạo ra chịu cùng hạn mức khi worker xử lý.

### Model AI

Đăng nhập bằng tài khoản admin hoặc tài khoản được cấp. Công ty mới mặc định dùng **Studio làm phim · 6 phòng ban** theo [thiết kế MCP](docs/AI_NEO_Thiet_ke_va_huong_dan_MCP.md): Trao đổi với user → Kịch bản → Vẽ ảnh → Kỹ thuật → Quay → Hậu kỳ. Mẫu 8 phòng ban cũ vẫn chọn được, và công ty đã tạo giữ nguyên vai trò/ID. Vào **⚙ Model & nhân sự** để gán một model AI chung cho từng phòng. Trang này có mẫu Gemini, Grok, Ollama (Qwen, Llama, Gemma), Groq và OpenRouter. Chọn mẫu để điền URL và model ID, rồi thêm model vào công ty. Chưa có API key dịch vụ ngoài nào được tích hợp sẵn. Model Ollama `qwen3:1.7b` được tải cho đời sống nhân vật; muốn dùng nó để làm kịch bản hoặc công việc, hãy thêm mẫu đó và gán cho phòng ban:

Studio tám phòng nguyên mẫu có nút **Chuyển sang 6 phòng** trên trang công ty. Thao tác này giữ ID vai trò, nhân sự và workflow đang có, gộp phòng tương ứng, thêm vai trò thiếu và cập nhật bố trí văn phòng. Công ty đã thêm hoặc đổi tên phòng cần chỉnh cấu trúc thủ công để tránh mất ánh xạ riêng.

1. Thêm API base URL và model ID. API văn bản cần `POST /chat/completions`, API ảnh tương thích OpenAI cần `POST /images/generations` với kết quả `b64_json` hoặc URL HTTPS. Gemini ảnh dùng adapter native `generateContent`; chọn mẫu **Gemini 3.1 Flash Lite Image · bối cảnh/đạo cụ**, dán API key rồi gán cho phòng Mỹ thuật. Vy tạo nhân vật qua Film Studio/Seedream, Sơn tạo PNG bối cảnh/đạo cụ bằng model ảnh của phòng rồi upload sang Film Studio. Xem [cấu hình và làm lại công việc ảnh](docs/FILM_PLAN_SYNC.md#cấu-hình-gemini-và-làm-lại-công-việc-ảnh). Với Vy, mở **Ảnh nhân vật** để chọn **Tôi duyệt** hoặc **Ủy quyền quản lý**: hồ sơ mã/tên/prompt được chuẩn bị tự động, ảnh đã duyệt được dùng lại, ảnh mới có preview và nút góp ý tạo bản tiếp theo. [Chi tiết luồng duyệt và lưu góp ý](docs/FILM_PLAN_SYNC.md#ảnh-nhân-vật-tự-chuẩn-bị-và-duyệt).
2. Nếu API có khóa, dán trực tiếp vào ô **API key** (được lưu trong SQLite và không hiển thị lại), hoặc điền tên biến môi trường như `GEMINI_API_KEY` rồi thêm key vào `.env` và chạy lại `docker compose up -d`. Nếu dán trực tiếp, key đó được ưu tiên. Bảo vệ `var/ai-neo.sqlite3` và bản sao lưu như dữ liệu bí mật.
   Để đổi key của kết nối đã có: **Model & nhân sự → Danh sách model → 🔑 Cập nhật API key → Dán API key mới → Lưu API key**. Chỉ model đó đổi key, các phòng đang dùng model giữ nguyên liên kết. Áp dụng từ lượt gọi tiếp theo, không cần restart; ô password luôn trống, key cũ không gửi ra HTML. Có thể chọn **Dùng biến môi trường** (phải tồn tại trong container) hoặc **Không dùng API key** để xóa key đã lưu. Lưu ô key mới trống sẽ báo lỗi và giữ key cũ.
3. Chọn một model AI cho mỗi phòng ban. Mọi nhân viên trong phòng dùng chung model đó khi làm việc; bạn vẫn có thể đổi vai trò và prompt của từng người. Các gán model riêng cũ được chuyển về phòng ban nếu phòng chưa có model, rồi xóa để tránh dùng lẫn.
4. Kiểm tra giá mỗi triệu token đầu vào/đầu ra. **Kế hoạch phim cần biết đơn giá model ngoài trước khi chạy**, kể cả khi hạn mức để trống; `0/0` chưa xác nhận có nghĩa là **chưa biết giá**, không phải dịch vụ miễn phí. Các model có giá tham khảo bên dưới được điền tự động; model khác nhập tại **Cập nhật đơn giá / model miễn phí**. Trang **Báo cáo & token** ghi usage do API trả về theo nhân sự và phòng ban; nếu API không trả usage, lượt gọi được ghi nhưng token là 0.

### Đơn giá và công việc chờ ngân sách

Giá tham khảo được kiểm tra ngày **17/11/2026**, đơn vị USD / triệu token, cho lượt gọi văn bản **Standard** (đầu ra gồm token suy luận):

| Model | Đầu vào | Đầu ra | Nguồn |
| --- | ---: | ---: | --- |
| `gemini-2.5-flash-lite` | 0,10 | 0,40 | [Google Standard](https://aistudio.google.com/docs/pricing#gemini-2.5-flash-lite) |
| `gemini-3.1-flash-lite` | 0,25 | 1,50 | [Google Standard](https://aistudio.google.com/docs/pricing#gemini-3.1-flash-lite) |
| `gemini-3.5-flash-lite` | 0,30 | 2,50 | [Google Standard](https://aistudio.google.com/docs/pricing) |
| `gemini-3.8-flash` | 0,75 | 3,75 | [Google Standard](https://aistudio.google.com/docs/pricing), giá ưu đãi đến hết 31/12/2026 |
| `qwen/qwen3-30b-a3b-instruct-2507` | 0,10 dự trù | 0,30 | [OpenRouter Qwen](https://openrouter.ai/qwen/qwen3-30b-a3b-instruct-2507), giá vào theo provider hiện 0,09–0,10 |
| `openrouter/free` | 0 | 0 | [OpenRouter Free](https://openrouter.ai/openrouter/free) |

**Chọn model tiết kiệm:** vào **Model & nhân sự → Danh mục model có sẵn**. Chọn model do admin cấp, mở link hướng dẫn lấy API key, dán key của công ty rồi kích hoạt. Sau đó gán model cho phòng ban. Có thể sửa đơn giá của kết nối theo gói API thực tế.

Gợi ý phân công của ứng dụng: **2.5 Flash-Lite** cho phân loại mail, trích dữ liệu và nháp ngắn; **3.1 Flash-Lite** cho tóm tắt, dịch, chuẩn hóa JSON; **3.5 Flash-Lite** cho brief và gói prompt; **3.8 Flash** cho công việc cần xử lý nhiều bước. Đây là gợi ý để thử với dữ liệu thực tế, không tự đổi model phòng ban. Đời sống/NPC tiếp tục dùng cấu hình local hoặc tuyến free đã chọn.

#### Thêm Qwen3 qua OpenRouter và chọn model theo phòng ban

1. Mở **Model & nhân sự → Danh mục model có sẵn → Qwen3 30B A3B Instruct · tiết kiệm**.
2. Catalog hiển thị URL `https://openrouter.ai/api/v1`, model ID `qwen/qwen3-30b-a3b-instruct-2507`, loại **Văn bản**, đơn giá và [link lấy API key](https://openrouter.ai/settings/keys).
3. Dán API key OpenRouter của công ty rồi chọn **Kích hoạt để sử dụng** và **Thêm vào công ty**.
4. Trong **Một model AI cho mỗi phòng ban**, chọn Qwen cho phòng cần dùng rồi **Lưu**. Mở **💡 Gợi ý model theo phòng ban** để xem hướng dẫn ngay trên web.

Qwen này là model cố định có phí, chỉ nhận/trả văn bản. Giá đầu vào hiện từ $0,09; ứng dụng dùng $0,10 để dự trù theo các provider đã kiểm tra, đầu ra $0,30 / triệu token. Giá ước tính không khóa provider hay giá hóa đơn; có thể sửa ở **Cập nhật đơn giá**. Giá tự nhập được giữ khi ứng dụng khởi động lại. Thêm kết nối chưa tự gán hoặc gọi API.

#### Chuyển công ty sang OpenRouter tiết kiệm

Mở **Model & nhân sự → Chuyển sang OpenRouter tiết kiệm**, dán key OpenRouter mới và bấm **Thêm model & áp dụng cho công ty**. Gói gán **Qwen3.7 Flash** cho năm phòng văn bản, thêm Qwen3 30B A3B, Claude Haiku 5.5, Gemini 3.8 Flash qua OpenRouter và Free để lựa chọn. Phó giám đốc mặc định dùng Gemini 3.8 Flash qua OpenRouter; có thể chọn Haiku hoặc giữ model hiện tại. Mỹ thuật/Film Studio và NPC giữ cấu hình hiện có.

Giá Qwen3.7 vào/ra mỗi triệu token: **$0,03/$0,13** dưới 32.000 token đầu vào; **$0,10/$0,40** từ 32.000; **$0,20/$0,80** từ 256.000. Hệ thống áp dụng bậc ngữ cảnh trong dự trù và usage, giữ giá sửa tay. Qwen3.7 đọc được ảnh đầu vào để An kiểm ảnh; Qwen3 30B A3B chỉ đọc văn bản. Các model này không tạo file ảnh.

Key lưu riêng theo công ty; không lấy key local hoặc key người khác. Các lượt đang chạy giữ cấu hình đã nhận; lượt mới dùng model vừa gán. Deploy source chưa đổi phân bổ: cần chủ công ty dán key và áp dụng trên web. [Hướng dẫn phân phòng, bảng giá, ảnh rẻ và quota miễn phí](docs/OPENROUTER_ECONOMY.md).

#### Lưu ý về giá và hạn mức

Google hiện giới hạn dòng **2.5** cho tài khoản đã từng dùng trước đây; **2.5 Flash-Lite chưa có ngày ngừng**. **3.1 Flash-Lite** có ngày ngừng sớm nhất **07/05/2027**; chuẩn bị chuyển sang 3.5 Flash-Lite. Gemini 2.0 và các bản Lite preview đã ngừng không được thêm vào danh mục mới. Nguồn: [quyền truy cập 2.5](https://aistudio.google.com/docs/models/gemini-2.5-flash-lite), [lịch hỗ trợ](https://aistudio.google.com/docs/deprecations).

Ví dụ 1.000 lượt, mỗi lượt 1.000 token vào và 300 token ra: khoảng **$0,22** với 2.5 Flash-Lite hoặc **$0,70** với 3.1 Flash-Lite. Đây là phép tính theo đơn giá Standard; chưa cộng lượt thử lại, token suy luận bổ sung, cache, công cụ, âm thanh và ảnh/video. Chọn model văn bản không tạo ra file ảnh.

Ứng dụng chỉ tự điền khi đúng model ID và endpoint chính thức của Google/OpenRouter; proxy hoặc model khác cần khai báo riêng. Model đã nhập giá hoặc đã xác nhận miễn phí được giữ nguyên. Từ 01/01/2027, giá tham khảo Gemini 3.8 Flash tự đổi thành **1,50 / 7,50** trước khi nhận việc; giá bạn sửa thủ công giữ nguyên. Đây là bảng tham khảo trong mã nguồn, không tự đồng bộ mọi thay đổi giá từ nhà cung cấp. Nếu tài khoản Gemini dùng gói miễn phí hoặc có đơn giá riêng, sửa giá theo gói thực tế; không suy ra miễn phí chỉ từ tên model.

Khi lưu đơn giá hoặc đổi model phòng ban, các việc đang chờ giá/ngân sách được đưa vào hàng đợi để **kiểm tra lại hạn mức hiện có**. Có thể bấm **Chạy lại** trong chi tiết công việc. Việc thiếu giá, vượt ngân sách, hết lượt thử của user hoặc có lượt gọi chưa đối soát vẫn dừng trước API. Admin được miễn giới hạn số lượt thử. Không tự tăng ngân sách hay tự duyệt kết quả. Model local không cần xác nhận phí API; giá không bao gồm điện/phần cứng.

Nếu đã gọi API nhưng model trả JSON sai, đây là lỗi đầu ra riêng: lượt gọi vẫn được tính vào chi phí và số lần thử. Gemini dùng [schema đầu ra](https://aistudio.google.com/docs/openai#structured-output) cho phiếu bàn giao. Phản hồi gốc từ các lượt mới được lưu trong SQLite trước khi kiểm tra; khi lỗi, mở **Phản hồi model** ở chi tiết công việc để xem. Nội dung chưa hợp lệ không chuyển bước và không được coi là đã duyệt. Khi hết lượt, user dùng **Tăng số lượt thử** hoặc **Xin thêm lượt từ admin** ngay tại chi tiết công việc; admin bấm **Chạy lại** trực tiếp.

### Khi nhân viên cần bạn bổ sung đầu vào

Phiếu văn bản hợp lệ có `missing` sẽ chuyển sang **Chờ bạn bổ sung**. Trang công việc hiển thị từng câu hỏi với các ô lựa chọn: bấm một phương án hoặc **Ý khác / bổ sung của tôi**, rồi **Gửi bổ sung và tiếp tục**. Không chọn sẵn phương án thay bạn. Những câu chỉ cần nhập nội dung tự do sẽ mở ô nhập. Có phần ghi chú chung và chỉ báo số mục đã trả lời. Biểu mẫu vẫn gửi được khi tắt JavaScript; lỗi nhập liệu giữ lại câu trả lời cùng phiên bản.

Model được yêu cầu viết toàn bộ kết quả, câu hỏi và lựa chọn bằng **tiếng Việt có dấu**, giữ nguyên ID/URL/tên riêng. Phiếu mới bổ sung `questions: [{"question": "Câu hỏi trùng mục missing", "options": ["Phương án 1", "Phương án 2"]}]`; mỗi câu hỏi chỉ chốt một quyết định. Với đề xuất cũ chưa có cấu trúc này, UI nhận diện hướng phim và những mục brief thông dụng để tạo lựa chọn, tách câu hỏi gộp thành từng mục. Phản hồi model gốc trong lịch sử không bị viết lại và không phát sinh lượt gọi AI để dựng biểu mẫu. Thay prompt chỉ tác động tới lượt tạo nội dung tiếp theo, không tự sửa dấu cho văn bản cũ.

Trong Mailbox, bấm **Chọn phương án và bổ sung thông tin** để mở biểu mẫu, hoặc reply thư **Cần bạn bổ sung** bằng nội dung tự do. Cả hai cách tiếp tục đúng công việc phim, không tạo thêm việc văn phòng khác. Discord gửi liên kết nếu đã cấu hình thông báo. Lựa chọn trong câu trả lời chỉ ghi nhận mong muốn; không tự thay ngân sách, quyền công cụ hoặc cấu hình duyệt.

Đề xuất, câu hỏi và câu trả lời được lưu trong lịch sử. Gửi bổ sung tạo phiên bản đầu vào mới; nhân viên nhận lại ngữ cảnh trao đổi và kiểm tra ngân sách trước lượt gọi tiếp theo. Lượt đã gọi vẫn giữ nguyên token/chi phí. Trong thời gian chờ, hệ thống không tự gọi lại, trả lương hoặc chuyển bước, kể cả dự án đặt duyệt tự động. Chỉ duyệt kết quả hoàn chỉnh mới bàn giao theo chính sách hiện tại.

An dùng ý tưởng cụ thể trong brief làm hướng phim đã chọn; không bắt chọn lại ba hướng hoặc hỏi lại thời lượng/phong cách đã ghi. Khi nâng cấp, lỗi cũ **Thiếu đầu vào** có phản hồi hợp lệ đúng phiên bản được khôi phục thành **Chờ bạn bổ sung**, giữ nguyên phản hồi, số lượt gọi và chi phí. Không khôi phục JSON sai, phiên bản khác hoặc lượt chưa đối soát.

Các model Ollama ngoài `qwen3:1.7b` cần tải riêng, ví dụ `docker compose exec ollama ollama pull llama3.2:1b`. Có thể đổi model đời sống và trò chuyện bằng `NEO_NPC_MODEL` trong `.env`; `ollama-init` sẽ tải model được chọn khi chạy Compose. Grok và model ảnh Grok Imagine có tính phí; Gemini, Groq và OpenRouter cần key, hạn mức miễn phí hoặc giá có thể thay đổi theo tài khoản. Mặc định không gọi dịch vụ ngoài cho đời sống hoặc trò chuyện. Ollama chỉ truy cập trong mạng Docker, không mở cổng 11434 ra Internet.

Danh mục được đối chiếu với tài liệu chính thức: [Gemini](https://ai.google.dev/gemini-api/docs/models), [Grok](https://docs.x.ai/developers/models), [Ollama Qwen3](https://ollama.com/library/qwen3), [Ollama Llama 3.2](https://ollama.com/library/llama3.2), [Groq GPT-OSS 20B](https://console.groq.com/docs/model/openai/gpt-oss-20b) và [OpenRouter free](https://openrouter.ai/collections/free-models). Kiểm tra model ID và hạn mức tại nhà cung cấp khi thêm key.

Dữ liệu tổ chức cũ có quản lý phòng, phó giám đốc cải tiến và chuyên viên thống kê token. Đội Liêm Movie mới dùng 11 chuyên viên ở bảng dưới, không tự tạo thêm đội quản lý cũ. Worker tạo báo cáo quy tắc hằng ngày về số token, chi phí và việc lỗi mà không tiêu thụ token AI. Tại **Tuyển dụng Liêm's**, nhập vấn đề và mục tiêu để tạo prompt đề xuất, sửa prompt rồi bấm tuyển. Sa thải đưa nhân vật ra khỏi đội và chuyển việc chưa hoàn tất sang người cùng vai trò hoặc trạng thái chờ. Prompt riêng của mỗi nhân vật được dùng khi gọi model.

Ví dụ API Ollama chạy trên chính máy chủ: `http://host.docker.internal:11434/v1`. Container không thể dùng `localhost` để gọi dịch vụ trên host; dịch vụ AI cần lắng nghe trên giao diện mạng mà Docker host gateway truy cập được. Model ảnh phải có endpoint tạo ảnh tương thích; Ollama chỉ phù hợp bước văn bản nếu không có adapter ảnh.

## Liêm Movie — quy trình theo `update.md` (lịch sử)

Các bước Film Studio MCP ở phần này chỉ để đọc hồ sơ cũ. Hãy dùng **Dựng phim trực tiếp** cho run mới; xem [update6.md](update6.md).

Mở công ty → **🎬 Kế hoạch phim · Liêm Movie** (`/companies/<id>/studio`). Tạo công ty chọn **Liêm Movie** để có đúng 6 phòng và 11 chuyên viên. Chọn **Lĩnh vực khác · Workflow custom** để tự xây quy trình tại `/workflow`; ba bước gợi ý là Tiếp nhận, Thực hiện, Kiểm tra. Các mã mẫu phim cũ khi tạo công ty mới cũng dùng Liêm Movie.

Công ty phim không mở thêm workflow kéo thả hoặc module tạo tập/shot cũ. Link `/workflow` và `/production` chuyển về kế hoạch phim; các thao tác ghi cũ bị chặn cả ở API. Lịch sử cũ xem tại cuối trang kế hoạch và qua link mail trước đây.

**Sửa kế hoạch:** mở **✎ Sửa kế hoạch / tên phim** trên thẻ kế hoạch. Đổi tên không chạy lại công việc. Sửa brief/tập/nhóm/shot tạo phiên bản mới cho 11 bước, giữ lịch sử kết quả; nếu đã có đầu ra cần đánh dấu xác nhận tạo phiên bản mới. Không sửa nội dung khi có lượt đang chạy hoặc chưa đối soát. Hai tab cùng sửa sẽ được kiểm tra phiên bản để tránh ghi đè. Project ID giữ nguyên để bảo toàn chi phí và liên kết.

**Ngân sách:** mọi ô USD (kể cả Dự phòng) để trống = không giới hạn; nhập `0` = giới hạn 0 USD. Sửa ở **Hạn mức dự án và số lần thử**. Kế hoạch mới cùng Project ID với dự án đã có: để trống toàn bộ sẽ kế thừa hạn mức dùng chung; muốn đổi trần thì sửa tại kế hoạch hiện có. Dữ liệu 0 cũ vẫn là 0, không tự nâng hạn mức.

**Gợi ý kinh phí:** mở **💡 Gợi ý kinh phí**, chỉnh thời lượng, số ảnh, giá/ảnh, giá/giây video, hậu kỳ và % dự phòng, rồi bấm **Điền kinh phí gợi ý**. Văn bản dự trù theo giá model phòng đã lưu và số lượt thử; nếu thiếu giá, giao diện báo rõ và tạm cộng 2 USD. Giá media mặc định là giả định lập kế hoạch, không phải báo giá nhà cung cấp. Với phim 60 giây, 16 ảnh, 2 lượt, 0,04 USD/ảnh, 0,08 USD/giây video, hậu kỳ 2 USD và dự phòng 20%, phần media + hậu kỳ + dự phòng khoảng **15,46 USD**, cộng phần văn bản. Các con số chỉ được áp dụng khi bạn lưu biểu mẫu.

**Dọn đội cũ trên dữ liệu đã nâng cấp:** dừng các worker/web, chạy lệnh dưới đây bằng Python trên host, rồi khởi động lại. Script sao lưu trước khi sửa; giữ nguyên lịch sử, chat, mail và sổ xu, chuyển việc trực tiếp còn dở cho chuyên viên mới cùng phòng, lưu trữ workflow cũ. Chạy lại trên cùng dữ liệu không tạo bản sao. Nhân sự nghỉ xem được trong cài đặt; vai trò cũ ẩn khỏi danh sách giao việc.

```bash
docker compose stop --timeout 45 web worker discord-worker npc-worker media-worker
python3 scripts/archive-legacy-studio.py --company YOUR_COMPANY_ID
docker compose up -d --build web worker discord-worker npc-worker media-worker
```

Script dành cho công ty **đã có** đội Liêm Movie (`studio_profile=liem_movie_v1`). Công ty custom giữ đội và workflow riêng.

| Phòng | Chuyên viên |
| --- | --- |
| Sản xuất và Trao đổi | An — ý tưởng, brief, lịch và ngân sách |
| Kịch bản | Minh — cốt truyện; Linh — kịch bản tập; Khôi — shotlist |
| Mỹ thuật | Vy — nhân vật; Sơn — bối cảnh và đạo cụ |
| Kỹ thuật và Tích hợp | Mai — prompt, asset, MCP |
| Quay và Dựng shot | Hải — take video |
| Hậu kỳ | Thảo — dựng/phụ đề; Nam — nhạc; Quân — mix/render/QC |

Prompt đầy đủ từ tài liệu được lưu tại `ai_neo/studio_blueprint.json`, ghép quy tắc chung vào từng người. Xem prompt ngay trên trang đội sản xuất; sửa tại **Model & nhân sự**. Model công việc vẫn gán theo phòng; đời sống dùng model local/free như trước.

### Chạy thử một kế hoạch

1. Gán **model văn bản** cho các phòng điều phối; gán **model ảnh** và đơn giá mỗi ảnh cho phòng Mỹ thuật để Sơn tạo bối cảnh/đạo cụ. Vy dùng Seedream qua Film Studio. Kết nối Film Studio tại **Model & nhân sự**.
2. Với model ngoài, kiểm tra đơn giá tham khảo đã điền hoặc nhập đơn giá vào/ra ở **Cập nhật đơn giá / model miễn phí**. Nếu gói API thật sự miễn phí, xác nhận `0/0`. Model local không cần xác nhận giá. Hạn mức không bao gồm điện/phần cứng và phí nhà cung cấp chưa khai báo.
3. Nhập tên phim, brief, phạm vi tập/nhóm/shot, hạn mức USD theo văn bản/ảnh/video/hậu kỳ/dự phòng và số lần thử. Kế hoạch mới xếp hàng tạo dự án Film Studio riêng; mục nâng cao có mã **nội bộ** để gom ngân sách, không phải mã dự án bên ngoài.
4. An nhận brief. Duyệt đầu ra để mở cốt truyện; từ hồ sơ truyện, kịch bản tập và hai nhánh mỹ thuật có thể chuẩn bị song song. Mai chờ shotlist và cả hai nhánh mỹ thuật. Hai kế hoạch thuộc các shot khác nhau có thể tiến hành độc lập.
5. Mở từng thẻ để xem kết quả, phiên bản, góp ý, lịch sử và các liên kết file. Hoàn tất có mail liên kết đúng lượt bàn giao.

Worker mặc định xử lý tối đa hai công việc workflow song song; `NEO_WORKFLOW_CONCURRENCY=1..4` điều chỉnh giới hạn. Khóa nhận việc trong SQLite tránh hai luồng nhận trùng việc hoặc cùng nhân viên chạy hai workflow. Workflow kéo thả tại `/workflow` dành cho công ty custom; công ty phim chỉ dùng kế hoạch Liêm Movie với các bước phụ thuộc.

### Duyệt, sửa và từ chối

- **Thủ công**: ba lựa chọn **Duyệt**, **Yêu cầu sửa**, **Từ chối và dừng**. Từ chối không trả lương, không tự chạy lại và không chuyển bước. Popup giao việc văn phòng cũng có sửa/từ chối.
- **Tự động**: kiểm JSON bàn giao, task/project/phiên bản, nội dung, mục thiếu và người nhận. Thành công lưu `auto_passed`. Đây là kiểm cấu trúc và đầy đủ đầu vào, không phải đánh giá nghệ thuật.
- Thứ tự ưu tiên: ghi đè công việc → shot → nhóm shot → tập → dự án → mặc định trong tài liệu. Lượt đang chạy giữ nguyên chế độ đã chụp lúc nhận việc. Đổi chính sách không tự duyệt bản đang chờ.
- **Sửa bước này và đầu ra phụ thuộc** tạo phiên bản mới cho đúng nhánh; lịch sử cũ được giữ, đánh dấu `superseded`. Không mở lại nhánh độc lập. Không sửa khi bước phụ thuộc đang chạy hoặc lượt gọi chưa đối soát.
- Discord thêm `!neo tuchoi JOB_ID lý do`; `!neo duyet` và `!neo sua` giữ nguyên. Duyệt qua MCP vẫn cần passcode. Duyệt nội bộ không thay thế Review Inbox của Liêm AI Maker.

### Media và MCP hiện có

Nút **Đọc schema công cụ đang kết nối** đọc `tools/list` từ Film Studio, bao gồm phân trang. Không giả định có tool Seedream, video hay kho dùng chung chỉ vì tài liệu nhắc tên. Tool portrait chỉ soạn prompt; upload PNG là gửi ảnh nháp, không phải tạo ảnh hoặc duyệt ảnh.

Kế hoạch mới có **Dự án Film Studio** và hàng đợi đồng bộ bền vững. Vy đi tuyến Seedream; Sơn dùng model ảnh của phòng; Khôi nhập tập/shot; Mai gắn asset đã duyệt; Hải/Quân gọi tạo video/render. MP4 trả về có trình phát và luôn chờ user duyệt. Chi phí media được giữ chỗ riêng và hiển thị trong tiến độ đồng bộ. Kế hoạch cũ cần bấm **Bật đồng bộ cho kế hoạch này** để dùng tuyến mới.

Gateway ai-film trong source đã có công cụ tạo dự án, tạo ảnh, tạo video shot, theo dõi job và upload PNG theo chunk cho **bảng sản xuất thủ công**. Worker **tự đồng bộ theo kế hoạch** vẫn chờ hợp đồng khác về schema, biên nhận, idempotency và render. Worker kiểm schema và báo quản lý qua Mailbox, chưa gửi thao tác thiếu công cụ. Xem [yêu cầu cập nhật Film Studio](update.md) và [hợp đồng tích hợp đầy đủ](docs/FILM_PLAN_SYNC.md). Adapter đã được kiểm thử mô phỏng; chưa xác nhận luồng media trả phí trên production. Thảo/Nam vẫn dùng bàn giao timeline/nhạc bên ngoài; slideshow cũ là video nháp từ ảnh.

Nếu làm media ở công cụ bên ngoài, dùng **Bàn giao từ công cụ bên ngoài**: nhập URL HTTPS, ID tài sản, phiên bản, mã job, model, thời lượng thật và ghi chú QC; manifest JSON nâng cao hỗ trợ nhiều file. Mapping cần revision và trạng thái duyệt bên ngoài; dựng cần timeline khóa; nhạc cần nguồn/quyền sử dụng. Hệ thống luôn yêu cầu chủ studio mở file tại nguồn và duyệt thủ công ở luồng này vì chưa tự xác minh file/approval ngoài. Không tự phát hành master.

### Ngân sách, chống gọi lặp và token

**Lượt thử của kế hoạch phim:** tính riêng cho từng công việc và phiên bản đầu vào; đổi model không xóa số lượt đã dùng.

- **Chủ công ty là admin:** không giới hạn số lần thử, kể cả kế hoạch cũ lưu mức 1 hoặc 2. Giao diện hiển thị `∞ Admin · không giới hạn lượt thử`; số lượt trong biểu mẫu kế hoạch chỉ dùng dự toán kinh phí và làm mức dự phòng nếu tài khoản chuyển về user. Worker kiểm tra quyền thực tế trong cơ sở dữ liệu.
- **Chủ công ty là user:** trang công việc hiển thị lượt đã dùng / tổng lượt. Bấm **Tăng số lượt thử** để tự tăng tổng lên tối đa 10 như cấu hình kế hoạch; muốn cấp thêm, mở **Xin thêm lượt từ admin**, nhập **tổng lượt mong muốn** (không phải số cộng thêm) và lý do.
- **Admin duyệt:** vào **Quản lý tài khoản → Yêu cầu thêm lượt thử** (`/admin/users#attempt-requests`), cấp tổng lượt ít nhất bằng đề nghị hoặc từ chối kèm ghi chú. Mỗi kế hoạch chỉ có một yêu cầu chờ duyệt; lịch sử và phản hồi được lưu qua khởi động lại. User xem trạng thái ngay tại công việc.
- Tổng lượt được cấp áp dụng riêng cho mỗi bước / phiên bản thuộc kế hoạch đó, không tăng cho kế hoạch khác. Sau khi tăng hoặc được duyệt, user bấm **Chạy lại**. Thao tác cấp lượt không tự chạy model, đổi ngân sách, xóa chi phí hay duyệt đầu ra. Admin vẫn cần đủ ngân sách, đơn giá và đối soát các lượt `uncertain`; không có vòng lặp tự thử vô hạn.

Hạn mức dùng chung cho các kế hoạch có cùng Project ID trong một công ty. Dự phòng là khoản riêng, không tự cộng vào trần văn bản. Worker hiện chặn chi phí gọi văn bản; ảnh/video/hậu kỳ thực hiện ở công cụ ngoài cần kiểm chi phí tại nguồn, chưa được tự động chặn theo các ô dự toán này. Trước lượt gọi văn bản, worker giữ chỗ theo tối đa 80.000 token đầu vào (dự trù bảo thủ) và **hạn mức đầu ra thực sự sẽ gửi** (mặc định 4.096, tăng theo quyết định quản lý), tính theo giá đã cấu hình. Giữ chỗ và nhận việc cùng giao dịch; mỗi phiên bản/lần thử có khóa riêng. API thiếu usage giữ nguyên khoản dự trù.

### Quản lý duyệt thêm token để tiếp tục công việc

- Mỗi model văn bản có **Hạn mức đầu ra · quản lý tự cấp**: mặc định 4.096 token, trần tự nâng 32.768. Có thể cấu hình từ 1.024 đến 65.536, theo bội số 1.024; trần không thấp hơn mức mặc định. Đặt hai mức bằng nhau để tắt tự nâng.
- Khi nhà cung cấp xác nhận hết token (`length`, `max_tokens`, `max_output_tokens`), lưu phản hồi, usage và nguyên nhân trước. Quản lý (phó giám đốc hoặc An trong Liêm Movie) duyệt **4.096 → 8.192 → 16.384 → 32.768**, tối đa **3 lần tự nâng/bước/phiên bản**. Đây là quyết định giám sát theo quy tắc, không cần gọi model quản lý để tiêu thêm token.
- Quyết định được lưu, báo Mailbox kèm model, mức đã cấp, gợi ý đổi model và link cấu hình. Công việc tự trở lại hàng đợi; vẫn qua ngân sách, hạn mức worker/job, lượt thử và duyệt kết quả. Lượt bị cắt vẫn tính phí và lượt thử. Quản lý không tự tăng ngân sách USD hay số lượt được admin cấp.
- Khi đạt trần, đổi model phòng ban hoặc **tăng token mặc định** của model để tiếp tục; có thể chia nhỏ đầu việc. Việc đổi model cho bước đang chờ trần token tự đưa bước đó vào hàng đợi kiểm tra. Quyết định cấp cũ không áp sang model hay phiên bản mới. Nếu chỉ nâng trần tự động thì giới hạn 3 lần của phiên bản vẫn còn.
- Hạn mức này giới hạn đầu ra mỗi yêu cầu trong ứng dụng; không tăng quota tài khoản, tốc độ gọi hay giới hạn cứng của nhà cung cấp. Chọn mức model/API thực sự hỗ trợ. Nhận phản hồi đầy đủ vẫn phải kiểm tra JSON, phiên bản và quy trình duyệt; không tự xem nội dung bị cắt là đã hoàn tất.

### Giám sát lỗi kết nối và tự thử lại

Lỗi **Phiếu đầu ra thiếu…** được nhân viên xử lý tự động: bổ sung thông tin có sẵn trong workflow; nếu cần model sửa JSON/nội dung thì thử thêm một lần cho mỗi phiên bản, vẫn kiểm ngân sách và số lần thử. Quản lý báo tiến độ/vướng mắc qua Mailbox. Worker cũng xử lý các lỗi phiếu cũ có phản hồi thành công đã lưu; giữ nguyên phản hồi gốc, chi phí và bước duyệt của người dùng.

Trong kế hoạch → **Dự án Film Studio**, nút **Tạo / liên kết lại dự án** gửi lại cùng mã yêu cầu để lấy dự án đã tạo hoặc tạo dự án còn thiếu. Nếu đã có liên kết thì kiểm tra dự án đó. Nhân viên chưa có dự án sẽ tự gửi yêu cầu quản lý. Asset nhân vật, bối cảnh và đạo cụ bàn giao bằng **PNG**. Xem [hướng dẫn đồng bộ và giới hạn hiện tại](docs/FILM_PLAN_SYNC.md).

Mục **Chọn đích xử lý** trên kế hoạch cho phép chọn nhân vật Cxx cho Vy, shot/cấu hình Seedance cho Hải và timeline đã duyệt cho Quân. Đích gắn với phiên bản công việc, mỗi lượt xử lý một đích. Sơn gửi PNG bằng chunk và tiếp tục upload ảnh đã lưu khi mạng gián đoạn. Triển khai cả API/MCP Film Studio để có `film_get_import_item_media` và `film_list_timeline_versions`; thiếu công cụ sẽ chờ trước khi gọi model ảnh. Catalog/kịch bản vẫn cần duyệt bên Film Studio; ảnh/video đặt trần USD hữu hạn vẫn chờ provider hỗ trợ kiểm hạn mức.

- **DNS lỗi trước khi gửi HTTP:** worker ghi `not_sent`, chi phí $0, trả ngân sách giữ chỗ và không trừ số lượt gọi model. Không cần nhập mã biên nhận. Công việc tự vào hàng đợi sau **30 giây → 2 phút → 5 phút**, tối đa **3 lần tự thử lại cho mỗi bước/phiên bản**, kể cả admin. Sau đó dừng và báo kiểm tra DNS/kết nối Docker; sửa mạng rồi bấm **Chạy lại**. Số thứ tự trong lịch sử kết nối vẫn tăng để không trùng khóa, khác với số lượt model tính vào hạn mức.
- **Lịch thử lại lưu trong SQLite:** tiếp tục sau khi worker khởi động lại; nhiều luồng chỉ nhận cùng một việc một lần. Mọi lượt mới vẫn kiểm tra ngân sách, quyền tài khoản, hạn mức worker/job, model và đầu vào. Đổi phiên bản/lưu trữ công việc hủy lịch cũ. Không bỏ qua duyệt nội dung.
- **Mailbox trong văn phòng 3D:** phó giám đốc đang hoạt động phụ trách báo cáo; công ty Liêm Movie dùng **An — nhà sản xuất**. Một thư cập nhật theo sự cố, gồm trạng thái, model, ngân sách trả lại, lịch thử và link công việc. Đây là giám sát theo quy tắc, **không gọi thêm model AI** để xử lý lỗi hay tự bịa biên nhận.
- Nếu nhà cung cấp xác nhận phản hồi bị cắt do hết token, dùng luồng quản lý cấp thêm ở trên. Với JSON sai hoặc lỗi đầu ra khác, báo cáo **Phản hồi cần xử lý** kèm nguyên nhân; giữ nội dung đã lưu, chưa bàn giao và không tự thử lại chỉ vì JSON sai.
- **Timeout, mất kết nối sau khi gửi, worker dừng trước khi lưu kết quả, DNS lỗi sau redirect:** giữ `uncertain`, không tự gọi lại. Quản lý kiểm tra dữ liệu nội bộ, gửi mail nếu còn thiếu bằng chứng. Các lỗi lịch sử chỉ có chuỗi thông báo, không có bằng chứng giai đoạn gửi, không được tự đổi thành $0; cần quản trị kiểm tra riêng.

Trên kế hoạch, **Nhận từ** là người bàn giao đầu vào, **Phụ trách** là người thực hiện. **Cần đối soát lượt gọi** không có nghĩa là thiếu ngân sách hoặc nhân viên chưa nhận việc.

Nếu vẫn `uncertain`, mở công việc → **Cần đối soát lượt gọi** để xem model, thời điểm **giờ Việt Nam**, mã lượt và nguyên nhân gốc. Chưa biết thì không phải điền gì và không đoán số tiền. Tra lịch sử/biên nhận nhà cung cấp hoặc nhờ quản trị; khi đã có bằng chứng mở **Tôi đã kiểm tra nhà cung cấp · nhập bằng chứng**, nhập mã job/biên nhận và chi phí đã xác minh (chỉ nhập 0 khi xác minh không bị tính phí). Sau khi đối soát hết các lượt chưa rõ kết quả, bấm **Chạy lại** nếu cần tạo kết quả mới. Đối soát thủ công không tự gọi API, duyệt đầu ra, tăng ngân sách hoặc cấp lượt thử.

Phản hồi model, mã nhà cung cấp, chi phí và thống kê token được lưu trong cùng một transaction; lưu lại cùng lượt không đếm token hai lần. Nếu worker dừng trước khi lưu được phản hồi, vẫn phải đối soát. Bản sửa không thể tái tạo nội dung đã mất của lượt cũ chỉ từ số token.

**Báo cáo & token** có hai khối chính **Local / nội bộ** và **API tính phí**, mỗi khối hiển thị riêng token vào, ra, tổng, số lượt gọi và chi phí; mở chi tiết theo model, phòng ban hoặc nhân viên. Tổng hợp mọi nguồn nằm trong mục thu gọn bên dưới.

**Lọc theo ngày / tuần / tháng:** chọn khoảng thời gian, chọn một ngày nằm trong kỳ muốn xem, rồi bấm **Xem thống kê**. Tuần từ thứ Hai đến Chủ nhật; tháng theo lịch; tất cả mốc tính theo **giờ Việt Nam (UTC+7)**. Bộ lọc áp dụng cho token vào/ra, lượt gọi, chi phí và bảng nhân sự/phòng ban. **Tất cả thời gian** hoặc **Đặt lại** trở về toàn bộ lịch sử. Các bản báo cáo cải tiến đã lưu bên dưới không tính lại theo bộ lọc token.

Menu **Thống kê token** (`/account/usage`) tổng hợp tất cả công ty của tài khoản. **Admin** có thêm ô **User**, chọn một user hoặc **Tất cả user**, kết hợp cùng bộ lọc ngày/tuần/tháng; mở **User × model** và **Công ty × model** để đối chiếu. Trong **Quản lý tài khoản** có link xem token của từng user. User thường chỉ xem dữ liệu của mình; tài khoản bị khóa vẫn có trong lịch sử thống kê của admin. URL giữ bộ lọc để tải lại hoặc đánh dấu trang. Việc xem thống kê không gọi AI và không tính lại giá lịch sử.

- **Local** gồm Ollama/localhost được ghi nhận. Token local không cộng vào token API tính phí; điện/phần cứng chưa được tính. Nếu đã cấu hình đơn giá nội bộ, phần chi phí đó hiển thị riêng tại Local.
- **API tính phí** dựa trên đơn giá lúc gọi, kể cả lượt thiếu usage có 0 token hiển thị. **API miễn phí đã xác nhận** và **Chưa xác định phí** có nhóm bổ sung riêng khi có dữ liệu; giá 0 chưa xác nhận không được xem là miễn phí.
- Lượt mới lưu loại chi phí và đơn giá cùng usage. Sửa giá, đổi tên hoặc xóa kết nối model không phân loại lại lượt cũ. Nếu API trả tên model thực tế (ví dụ tuyến OpenRouter), tên đó được lưu cùng lượt gọi.
- Dữ liệu lịch sử giữ nguyên token và USD đã ghi: phân nhóm theo endpoint/nguồn hoặc chi phí có sẵn; NPC/chat cũ không có model ID được xếp Local theo luồng cũ. Lượt không đủ thông tin được ghi **Chưa xác định phí**, không áp giá hiện tại vào quá khứ. API không trả usage được đếm riêng để biết tổng token có thể chưa đủ.

USD là ước tính từ token và đơn giá đã lưu; hóa đơn của nhà cung cấp vẫn là nơi đối soát chi phí thực tế.

## Workflow custom và dữ liệu quy trình cũ

Công ty lĩnh vực khác mở **▦ Workflow custom** để thêm bước, gán vai trò, chọn kiểm duyệt, kéo tiêu đề đổi thứ tự và kéo công việc giữa các cột. Chỉ có một định nghĩa workflow trong công ty, nhiều công việc có thể đi qua nó. Bước văn bản dùng loại Custom; bước ảnh dùng Nhân vật/Bối cảnh/Đạo cụ theo API tương thích. Dữ liệu lịch sử từ studio cũ vẫn có bốn bước Kịch bản/Ảnh nhân vật/Bối cảnh/Đạo cụ. Công ty phim không dùng bảng này. Khi hoàn thành, kết quả chờ duyệt hoặc chuyển bước theo cấu hình; thiếu model/nhân sự sẽ chờ cấu hình.

### Cấu hình pilot cũ (chỉ cho dữ liệu custom lịch sử)

Với công ty `Liêm Studio` đã có bốn kết nối `gemini-3.5-flash-lite`, `gemini-3.8-flash`, `openrouter/free` và `qwen3:1.7b`, chạy `python3 -m scripts.configure_pilot --demo` để tạo luồng sáu bước có duyệt từng bước. Script dùng lại khóa Gemini đã lưu để thêm kết nối ảnh `gemini-2.5-flash-image`, là model **có tính phí**; chỉ các bước ảnh mới gọi model này. Script có thể chạy lại mà không tạo thêm kết nối hoặc job demo trùng tên.

Thứ tự: **Tiếp nhận brief** (Nhà sản xuất, Gemini Lite) → **Kịch bản** và **Biên tập kịch bản** (Gemini Flash) → **Ảnh nhân vật**, **Bối cảnh**, **Đạo cụ** (Gemini Image). Phòng Kỹ thuật dùng Qwen local; Hậu kỳ dùng OpenRouter free. Mỗi phòng chỉ có một model làm việc, nên việc văn bản giao cho phòng đang dùng model ảnh sẽ báo thiếu model văn bản; hãy chuyển việc sang phòng phù hợp. Mỗi bước workflow dừng chờ người điều hành duyệt. Cần cấu hình **Discord của tôi** để nhận thông báo trên Discord.

Trong giao diện, một dòng “model” là cấu hình gọi API. `openrouter/free` là tuyến chọn model văn bản miễn phí cho từng yêu cầu, nên model thực tế có thể khác nhau giữa các lượt. Muốn dùng model cố định, thêm kết nối OpenRouter khác với model ID cụ thể. Tuyến free không tạo ảnh đầu ra cho ba bước ảnh; danh sách model và hạn mức phụ thuộc OpenRouter.

Mỗi user có thể cấu hình webhook, bot token, channel ID và Discord User ID tại **Discord của tôi**. Webhook gửi bản nháp, ảnh đính kèm (nếu là ảnh cục bộ dưới 8 MB) và liên kết chi tiết. Bot đọc tin nhắn của đúng chủ tài khoản đã khai báo và hỗ trợ:

```text
!neo duyet JOB_ID
!neo sua JOB_ID góp ý cần sửa
!neo hoi AGENT_ID câu hỏi cho nhân sự
!neo trangthai
```

Lệnh `hoi` dùng model trò chuyện chung (mặc định Ollama nội bộ), không gọi model chuyên môn đã gán; usage vẫn được ghi. Bot cần quyền đọc/gửi tin nhắn trong channel và bật Message Content Intent ở Discord Developer Portal. Worker đọc Discord mỗi 15 giây. Webhook cũng gửi báo cáo cải tiến hằng ngày. Sau khi duyệt, worker chuyển cho vai trò tiếp theo. Mỗi user cần webhook riêng để tránh gửi bản nháp sang kênh của user khác.

Các ảnh AI trả về dạng base64 được lưu tại `var/artifacts/` và chỉ chủ công ty xem được qua ứng dụng. URL ảnh HTTPS do API trả về vẫn phụ thuộc vào thời hạn và quyền truy cập của nhà cung cấp.

## Sản xuất theo tập và shot cũ (lưu tương thích)

Phần này mô tả dữ liệu cũ tại `/production` của công ty custom. Công ty phim mới dùng kế hoạch Liêm Movie ở trên; module cũ bị chặn ghi. Tạo một tập với brief và trần chi phí ước tính, sau đó thêm shot với mô tả, thời lượng và tỷ lệ khung hình. Để thử luồng trong tài liệu, tạo một tập và ba shot. Năm Liêm's chuyên môn của phòng Kịch bản xử lý bối cảnh, nhân vật, lời thoại, góc quay và âm thanh; **Shot lead** chỉ tổng hợp khi đủ năm phần. Mỗi lần sửa một phần, hệ thống giữ nguyên phiên bản các phần khác và xếp lại bước tổng hợp. Có thể sửa phiếu bằng tay, chạy lại bằng model và xem lịch sử phiên bản.

Model API ngoài chỉ được gọi sau khi chủ công ty mở tập, nhập trần chi phí USD và xác nhận bằng passcode MCP. Model local có thể chạy ngay. Số tiền hiển thị là **ước tính** theo giá và usage do kết nối model cung cấp; dịch vụ không trả giá/usage thì số này không phản ánh hóa đơn thực tế. Khi tổng ước tính chạm trần, phiếu mới chuyển sang chờ duyệt thêm ngân sách. Sau khi Shot lead hoàn thành, chủ công ty duyệt đúng revision bằng passcode. Sửa phiếu sau duyệt sẽ đưa shot về bản nháp.

Ảnh được tạo trong workflow bốn bước được ghi vào **Phiên bản ảnh** cùng loại, số phiên bản, prompt, model và SHA-256 nếu lưu cục bộ. Vào trang shot để gắn phiên bản ảnh cụ thể; Shot lead sẽ dùng danh sách ảnh đã gắn khi tổng hợp. Ảnh chỉ có URL HTTPS bên ngoài có thể hết hạn và hiện chưa được sao lưu cục bộ.

## Bố trí văn phòng và hậu kỳ

Mở **▤ Bố trí văn phòng** để kéo phòng, thêm bàn/ghế/màn hình/cuộn phim/biển, xoay, hoàn tác và lưu bản nháp. Dùng **Xem trước 3D** để kiểm tra, sau đó **Xuất bản vào 3D**. Bản nháp và bản đã xuất bản có revision riêng; nếu hai tab sửa cùng lúc, bản lưu cũ bị từ chối. Vị trí phòng gắn theo ID phòng ban nên đổi layout không đổi nhân sự hoặc công việc. Lịch sử bản xuất bản được lưu trong SQLite.

Trang công việc có nút **Xem cuốn phim**: xin duyệt kịch bản, xin dựng video nháp, xem take và xin duyệt take qua cùng trang passcode MCP. Sau khi take và shot đều được duyệt, gắn take vào shot, nhập phụ đề và ghi chú nhạc/hiệu ứng cho từng shot. Ở trang tập, bấm **Dựng bản xem trước MP4**. `media-worker` xác minh hash từng take, đọc thời lượng thật bằng `ffprobe`, ghép đúng thứ tự và xuất MP4, SRT, cue sheet theo một timeline revision. Duyệt MP4 cuối bằng passcode. Nếu sửa shot sau đó, phải gắn lại take và dựng revision mới.

MP4 hậu kỳ nội bộ hiện có **track âm thanh im lặng**; ghi chú nhạc và hiệu ứng chỉ nằm trong cue sheet, chưa được trộn vào MP4. Bảng Film Studio MCP đã nối việc chuyển PNG cục bộ, duyệt ảnh/take và yêu cầu tạo video shot ở ai-film. Upload âm thanh và mix nhạc/thoại vào MP4 nội bộ vẫn cần luồng riêng.

## MCP dựng video và xác nhận bằng passcode (lịch sử)

Các thao tác AI Film trong phần này đã ngừng hoạt động trong bản hiện tại.

Liêm's Studio có MCP Streamable HTTP riêng tại **`PUBLIC_BASE_URL/mcp`**. Đăng nhập, mở **MCP & xác nhận**, tự đặt passcode từ 8 đến 64 ký tự và sao chép token MCP được hiện đúng một lần. Trong AI host hỗ trợ remote MCP, thêm URL đó và cấu hình `Authorization: Bearer <token>`. Không dán passcode vào AI host hoặc prompt. Muốn AI gọi từ Internet, cần reverse proxy HTTPS và `PUBLIC_BASE_URL` công khai như phần Docker ở trên.

AI có thể đọc công ty, công việc, danh sách take; tạo yêu cầu duyệt kịch bản, dựng video nháp, hoặc duyệt take. Tool tạo yêu cầu trả `approval_url` và trạng thái `pending`. Người dùng mở URL, xem nội dung hoặc video, rồi nhập passcode để **xác nhận** hoặc **từ chối**. Passcode chỉ xử lý trong phiên đăng nhập web; AI không có công cụ nhập passcode. Sau đó AI gọi `neo_get_request_status` để lấy kết quả. Kịch bản được duyệt sẽ bàn giao cho bước workflow tiếp theo. Năm lần nhập sai khóa passcode 15 phút; yêu cầu hết hạn sau 24 giờ. Đổi passcode sẽ cấp token mới và vô hiệu token cũ.

Nếu đã cấu hình webhook ở **Discord của tôi**, worker gửi liên kết yêu cầu MCP đang chờ tới kênh đó. Bạn vẫn phải mở trang Liêm's Studio và nhập passcode để xác nhận; tin nhắn Discord không chứa passcode.

Video hiện là **MP4 nháp không âm thanh** dựng bằng FFmpeg từ tối đa 12 ảnh AI cục bộ trong lịch sử công việc, mỗi ảnh hiển thị 3 giây. Worker chạy dựng sau khi bạn xác nhận; khi hoàn tất, take ở trạng thái `review` và AI có thể gửi yêu cầu duyệt take. Ảnh chỉ có URL từ nhà cung cấp bên ngoài chưa tải về máy sẽ không dùng để dựng. Video và dữ liệu xác nhận nằm trong `var/`, cần sao lưu cùng SQLite và ảnh. Xem [hướng dẫn MCP chi tiết](docs/MCP.md) để biết tên tool và ví dụ kết nối.

## Film Studio MCP (lịch sử)

Đường kết nối AI Film đã được tháo khỏi web và worker. Nội dung cũ dưới đây chỉ để đối chiếu dữ liệu đã tạo; không dùng để cấu hình run mới.

### Trạng thái kết nối và nhật ký agent

Header các trang trong công ty có trạng thái **Film Studio**, thời điểm kiểm tra và số tác vụ đồng bộ cần xử lý. Nhấn **Kiểm tra** để xác minh MCP; **Chi tiết kết nối** cho biết công cụ/quyền còn thiếu. Header nhận thay đổi realtime và đọc lại dữ liệu nội bộ mỗi 30 giây, không gọi model. Kết quả xác minh quá 5 phút sẽ nhắc kiểm tra lại. Lỗi một job không tự động có nghĩa mất kết nối.

**Cập nhật trực tiếp:** trang kế hoạch phim, kết quả từng bước và cảnh 3D nhận sự kiện SSE tại `/companies/COMPANY_ID/events`. Worker ghi thay đổi vào SQLite; web đẩy số phiên bản tới trình duyệt, rồi giao diện lấy phần nội dung mới mà không tải lại cả trang. SSE dùng cùng domain/cổng HTTPS của web; đi qua Nginx Proxy Manager với header `X-Accel-Buffering: no`, heartbeat 10 giây và tự nối lại. Nếu proxy ngắt luồng, trang kế hoạch/kết quả tự đọc lại mỗi 15 giây. Nội dung đang nhập trong biểu mẫu được giữ lại: phần kết quả sẽ cập nhật sau khi gửi/lưu hoặc hoàn tác phần nhập; header vẫn cập nhật riêng. Sau khi nâng cấp, mở lại trang một lần để nạp JavaScript mới.

**Lỗi `Film Studio HTTP 400: invalid_grant` ở Vy:** Film Studio từ chối phiên OAuth, cần kiểm tra/cấp lại quyền kết nối. Nút **Kết nối lại Film Studio** có ngay ở kết quả công việc và header khi phát hiện lỗi. Bấm nút rồi đăng nhập/cấp quyền tại Film Studio bằng tài khoản của bạn. Tăng lượt thử hoặc đổi chế độ duyệt không cấp lại phiên OAuth. Xem định nghĩa [invalid_grant trong OAuth 2.0](https://www.rfc-editor.org/rfc/rfc6749.html#section-5.2).

Web và các worker dùng khóa SQLite chung để chỉ một tiến trình làm mới token cho mỗi công ty. Token từ lượt làm mới cũ không được ghi đè phiên vừa kết nối lại. Nếu không nhận được phản hồi đổi token hoặc worker gián đoạn giữa chừng, hệ thống yêu cầu cấp quyền lại để tránh dùng lại refresh token có thể đã bị thu hồi. Sau khi cấp quyền, tác vụ `waiting_connection` tiếp tục; lỗi `invalid_grant` cũ chỉ tự tiếp tục nếu chưa gửi yêu cầu, chưa giữ ngân sách và chưa có tiến độ/biên nhận ngoài. Các lượt `uncertain` vẫn giữ nguyên để đối soát, không tự tạo ảnh/video thêm. Mã dự án và lịch sử công việc được giữ nguyên.

Mở **📋 Nhật ký agent** ở header hoặc menu trái để xem lịch sử giao việc, chạy, chờ duyệt, hoàn thành, lỗi và đồng bộ Film Studio. Có bộ lọc nhân viên, nguồn, trạng thái, từ ngày–đến ngày (UTC+7), phân trang và link về nội dung công việc. Nhấn **Lọc / Làm mới** để lấy sự kiện mới. Lỗi cũ vẫn còn sau khi retry; khi nâng cấp, công việc có sẵn được ghi thành một bản trạng thái ban đầu, các thay đổi tiếp theo được lưu đầy đủ. Xem [hướng dẫn nhật ký và trạng thái kết nối](docs/NHAT_KY_VA_KET_NOI.md).

### Kết nối và thao tác Film Studio (tài liệu lịch sử)

Các nút kết nối/tạo mới trong mục này thuộc luồng Film Studio đã đóng băng. Để tạo phim mới, dùng **Dựng phim trực tiếp**; để chạy công ty custom qua n8n, dùng **Phòng ISO** sau khi đề án và graph được duyệt. Không dùng hướng dẫn cũ bên dưới như quy trình vận hành hiện tại.

Endpoint mặc định là `https://ai-film.tiemnet.fun/mcp`, có thể sửa bằng `FILM_MCP_URL`. Endpoint yêu cầu OAuth Bearer; giao diện **Film Studio MCP** trong trang cấu hình dẫn bạn qua đăng nhập OAuth PKCE, sau đó tải danh sách dự án và chọn dự án mặc định. Nút **Xem tiến độ & asset đã duyệt** đọc trạng thái dự án và danh sách asset từ MCP khi bạn bấm.

Sau khi triển khai cả hai ứng dụng, bấm **Kết nối lại Film Studio** để cấp scope `film:review`. Tại **Model & nhân sự → Film Studio MCP → Mở bảng sản xuất Film Studio**, bạn có thể tạo/chọn/sửa dự án; gửi kịch bản BytePlus; xem trước rồi nhập JSON tập, cảnh, shot; tạo ảnh Seedream hoặc mock; xem trước ảnh và take; duyệt/từ chối trong chính Liêm Studio theo quyền tài khoản Film Studio; tạo take; chạy nhận dạng lời thoại của take đã duyệt và tải SRT từng shot. Nút **Lưu SRT vào Liêm Studio** lưu bản SRT trong SQLite. Sau đó chọn **Gắn SRT vào shot** nội bộ để bản dựng tập dùng các mốc lời thoại trong SRT; nếu không gắn, bản dựng dùng ô phụ đề thủ công. Mỗi thao tác duyệt do người dùng bấm trên trang có phiên đăng nhập và CSRF; AI model không nhận passcode MCP của Liêm Studio.

Ảnh PNG do Liêm Studio tạo có thể chọn trong bảng sản xuất và gửi qua MCP theo các chunk riêng tư. Cần mã C/P/B/F trong catalog Film Studio đã duyệt; ảnh sau khi gửi vẫn phải được duyệt trong danh sách **Ảnh chờ kiểm duyệt**. Ảnh và video có phí chỉ chạy khi có provider/key và xác nhận phí phù hợp. SRT lấy từ âm thanh take đã duyệt; nếu clip không có lời thoại, SRT có thể rỗng. Video xem trước được truyền qua proxy Liêm Studio bằng các chunk có xác thực, không đưa token OAuth cho trình duyệt.

Nếu nút kết nối trước đây dừng ở HTTP `303`, Chrome có thể chặn chuyển hướng biểu mẫu sang domain Film Studio bởi CSP `form-action 'self'`. Luồng hiện tại mở trang **Đang mở Film Studio…** rồi điều hướng trình duyệt sang OAuth, có link **Tiếp tục sang Film Studio** nếu JavaScript không chạy. Vẫn yêu cầu đăng nhập, CSRF và PKCE; không cần nới CSP hay tắt captcha. Mở trực tiếp URL `/companies/<id>/film/connect` sẽ đưa về mục cấu hình; chỉ nút POST tạo phiên kết nối. Đăng nhập và chấp thuận quyền tại Film Studio vẫn do người dùng thực hiện.

Nếu gặp `invalid_redirect_uri`, gateway Film Studio chưa cho phép callback đang sử dụng. Gateway cần bản hỗ trợ callback `http://127.0.0.1:<cổng>/oauth/film/callback` cho máy cá nhân. Với Liêm's Studio đặt ở domain HTTPS riêng, thêm origin đó vào `MCP_OAUTH_ALLOWED_REDIRECT_ORIGINS` của gateway Film Studio và đặt `PUBLIC_BASE_URL` tương ứng ở đây. Callback phải mở được trong cùng trình duyệt đang đăng nhập.

Trong **workflow Film Studio cũ**, trang chi tiết việc từng có nút gửi bản nháp qua MCP. Kế hoạch cũ đồng bộ qua hàng đợi riêng sau duyệt; các lệnh dưới đây chỉ dùng để đọc và đối soát lịch sử:

- Kịch bản gọi `film_submit_byteplus_script`.
- Sau khi đủ ba bước ảnh, ứng dụng ghép prompt nhân vật, đạo cụ và bối cảnh thành một catalog nháp rồi gọi `film_submit_image_prompt_catalog`. Ảnh PNG cục bộ có thể gửi từ bảng sản xuất sau khi catalog được duyệt.

MCP Film Studio cấp quyền đọc/soạn và quyền duyệt riêng. Các client ChatGPT vẫn chỉ có `film:read film:draft`; callback Liêm Studio mới có thể xin `film:review`. API Film Studio kiểm tra vai trò REVIEWER/EDITOR và trạng thái từng mục. Bảng sản xuất cho phép người dùng duyệt ảnh, kịch bản và take theo quyền này; MCP riêng của Liêm Studio vẫn chỉ xử lý workflow nội bộ. Adapter **tự đồng bộ theo kế hoạch** đã nhận schema mới của gateway; các bước media còn chờ đích tạo và cơ chế ngân sách trong [update.md](update.md). Có thể thao tác trực tiếp ở bảng sản xuất khi cần chọn/duyệt các đầu vào này. Token OAuth và SRT đã lưu nằm trong SQLite tại `var/ai-neo.sqlite3`; hãy giới hạn quyền đọc thư mục `var` và bản sao lưu.

## Văn phòng 3D

Bấm nhân vật → **◎ Theo dõi** để camera di chuyển theo nhân viên. Khung chat đóng để nhân viên tiếp tục làm việc/đi lại; bạn vẫn xoay và phóng to được trong lúc theo dõi. Bấm **Dừng theo dõi** để giữ góc nhìn hiện tại, hoặc **Toàn cảnh** để trở về văn phòng. Chọn nhân viên khác hay dùng góc nhìn khu xe điện đụng sẽ dừng theo dõi cũ. Chế độ này hoạt động cả khi xem toàn màn hình.

Công ty phim mới có 6 phòng và 11 chuyên viên; dữ liệu cũ có thể có 8 phòng, nhân viên có họ tên Việt và 8 diện mạo, quán trà sữa, bún riêu, hủ tiếu, khu vui chơi và ngân hàng. Chọn tên phòng trong cảnh 3D hoặc danh sách phòng ban để gọi quản lý về bàn làm việc; khi đến nơi, nhân vật quay nhìn lên camera và mở popup trao đổi công việc. Nếu phòng không có quản lý, một nhân sự trong phòng sẽ tiếp nhận; nếu phòng chưa có nhân sự, giao diện báo rõ. Chọn trực tiếp một nhân vật trong cảnh 3D hoặc danh sách nhân sự để mở popup ngay: nhân vật dừng đi, quay về camera; popup hiển thị rõ phòng ban, chức vụ, công việc và model của phòng. Sức khỏe, đói và cảm xúc hiển thị bằng icon và thanh tiến độ. Chat trên web và lệnh `!neo hoi` qua Discord dùng model trò chuyện chung, mặc định là Ollama nội bộ `NEO_NPC_MODEL`; model của phòng chỉ dùng khi thực hiện việc được giao, workflow và sản xuất phim. Trong lúc chờ nhân vật trả lời, popup và bubble trên nhân vật hiện dấu `...`; khi có câu trả lời, dấu này biến mất. Mỗi lượt chat được lưu và ghi usage; chi phí ước tính của model nội bộ là 0. Chat có thể tự tạo và phân công việc văn bản khi bạn yêu cầu thực hiện. Ô **Giao việc** vẫn là lối tắt; worker dùng model phòng ban để làm bản nháp và gửi vào tab **Mailbox**. Xem bản nháp ở mục **Công việc**, đánh giá 1–5 sao và duyệt để trả lương. Việc tạo ảnh của công ty phim nằm trong kế hoạch Liêm Movie.

### Hội thoại có bộ nhớ và giao việc ngay trong chat

Bấm nhân viên → **Trò chuyện hoặc giao việc**:

1. Trao đổi ý tưởng: “Nhân vật tên Akira, phim dài 1 phút, không có cảnh máu me.”
2. Nhắn “Viết giúp tôi kịch bản theo ý tưởng vừa trao đổi.” Nhân viên phân công cho mình hoặc người thuộc phòng phù hợp. Lời xác nhận và thẻ **Xem công việc** chỉ hiện sau khi công việc được lưu thành công.
3. Với nhiều phần việc, model đề xuất tối đa 4 việc theo thứ tự. Việc sau chờ người dùng duyệt việc trước và nhận bản kết quả đã duyệt làm đầu vào. Bản nháp gửi về **Mailbox**; không tự duyệt hoặc tự trả lương.
4. Bấm **Xem tin nhắn cũ hơn** để tải lịch sử trước đó. Khi đóng popup, tải lại web hoặc khởi động lại Docker, lịch sử và thẻ công việc vẫn còn.

Lịch sử được lưu đầy đủ trong SQLite theo chủ công ty + nhân viên; model nhận tối đa 12 lượt gần nhất cùng trích dẫn yêu cầu cũ được chọn theo nội dung, thay vì gửi toàn bộ lịch sử không giới hạn. Với cuộc trò chuyện rất dài, nhắc lại điều kiện quan trọng giúp model nhỏ hiểu chính xác. Brief công việc chứa cả ngữ cảnh đã truy xuất và yêu cầu mới. Câu “Làm đi/Đồng ý” chỉ thực thi khi lượt trước có đề xuất công việc đã lưu; câu hỏi thông thường và “đừng làm” không tạo việc. Nếu yêu cầu thiếu rõ ràng hoặc model chưa chọn được người, nhân viên hỏi lại.

Tin nhắn được ghi nhận trước khi gọi model. Lỗi kết nối vẫn giữ nội dung để **Thử lại tin nhắn này**. Mỗi lượt có mã riêng, gửi lại cùng lượt trả kết quả đã lưu và không tạo thêm việc; khi nhân viên đang trả lời, các lượt đồng thời được yêu cầu chờ. Web và `!neo hoi AGENT_ID ...` dùng chung ngữ cảnh và cơ chế giao việc. Phân tích hội thoại chỉ dùng model local hoặc tuyến miễn phí đã bật; thực hiện việc mới dùng model phòng ban. Những việc chat tạo tại đây là bản nháp văn bản; tạo ảnh/video thật vẫn theo quy trình sản xuất và các cổng duyệt tương ứng.

**Chat qua proxy và worker nền:** web lưu tin nhắn vào SQLite rồi trả HTTP `202` ngay. Dịch vụ `worker` xử lý bằng model local/miễn phí; trình duyệt lấy trạng thái mỗi 2 giây và hiện dấu `...` đến khi có kết quả. Đóng/mở lại popup hoặc tải lại web sẽ tiếp tục theo dõi lượt đang xử lý. Nếu proxy làm mất phản hồi gửi tin, giao diện chỉ đọc lại trạng thái theo mã lượt, không tự gửi một yêu cầu model mới.

- Chạy Docker/Jenkins: triển khai **web và worker cùng phiên bản**, dùng cùng volume database. `NEO_CHAT_CONCURRENCY=1` mặc định giới hạn một lượt chat nền cho mỗi tiến trình worker; có thể đặt 1–4. Hạn mức worker theo user vẫn áp dụng; tài khoản admin được miễn hạn mức user.
- Chạy trực tiếp: ngoài web, mở `python3 -m ai_neo.worker --db var/ai-neo.sqlite3` với cùng database và cấu hình model. Chỉ chạy web sẽ lưu tin nhưng chưa có tiến trình trả lời.
- Tin chờ quá 10 phút báo kiểm tra worker/hạn mức. Lượt đang chạy bị gián đoạn quá 4 phút chuyển thành lỗi có thể thử lại; không tự gọi lại model sau sự cố. Lỗi timeout/model được lưu trong lịch sử để người dùng biết nguyên nhân và gửi lại đúng lượt.
- Khi chat báo **504**, luồng cũ có thể đang chờ tới hai lượt gọi model, tối đa 90 giây/lượt, vượt thời gian chờ proxy. Bản mới đưa phần chờ này ra khỏi request HTTP. Nếu `scene.json` vẫn báo **502**, kiểm tra log và trạng thái container web/proxy tại đúng thời điểm lỗi; cần log thực tế để xác định việc khởi động lại, lỗi ứng dụng hay lỗi kết nối upstream. Xem `docker compose logs --since 15m --tail 200 web worker` trong thư mục triển khai, với đúng project/env production. Lỗi SQLite tạm thời trả `503` kèm thông báo và được ghi traceback vào log web.

Trong **🧠 Tính cách & nhật ký**, chỉnh tính cách, sở thích, cách nói và mong ước. Model không được tự thay các giá trị này mỗi lượt. Chọn ngày để xem nhật ký theo giờ Việt Nam: nhận việc, bắt đầu làm, nộp bản nháp, duyệt/từ chối, giao dịch xu, trao đổi với khách và hội thoại trong văn phòng. **💭 Suy nghĩ** được ghi riêng và không tính là công việc hoàn thành. Nhật ký được giữ qua nhiều ngày; model dùng sự kiện hôm nay để lời thoại bám vào diễn biến thật. Dữ liệu chat/nhật ký/hồ sơ nằm cùng SQLite trong volume `./var:/data`, được sao lưu cùng cơ sở dữ liệu. Không thể tái tạo những hoạt động cũ chưa từng được lưu.

Chat với nhân viên, hoạt động NPC, đối thoại và hàng quán trong văn phòng luôn dùng Ollama `qwen3:1.7b` theo mặc định. Chỉ admin máy chủ có thể đổi `NEO_NPC_MODEL` trong cấu hình triển khai; kết nối OpenRouter của công ty không thay thế model này. Model chuyên môn được gán vẫn dành riêng cho công việc. Hội thoại thử lại một lần khi câu trả lời bị cắt, chỉ lưu câu hoàn chỉnh. Khi khách hỏi đang dùng model nào, nhân vật nêu model trò chuyện thực tế, không tự nhận là model chuyên môn. Các câu trả lời cũ đã bị cắt vẫn giữ nguyên trong lịch sử.

Nhân vật mặc định được vẽ bằng hình bo tròn thay cho thân dạng khối. Mắt chớp, lông mày, miệng, má và nước mắt đổi theo trạng thái vui, buồn, đói và lúc nói; tay/chân vẫn diễn hoạt khi đi, ăn, chơi, chào hoặc khóc. Tên mẫu cũ bắt đầu bằng `NEO ` hoặc `Liêm's ` tự đổi sang họ tên người Việt khi ứng dụng khởi động; tên do người dùng tự đặt không có các tiền tố này được giữ nguyên. Các tên module, biến môi trường và API cũ vẫn giữ để không làm hỏng cấu hình đang chạy.

Để làm avatar chi tiết hơn, dùng [VRoid Studio](https://vroid.com/en/studio) tạo nhân vật riêng và xuất `.vrm`, chỉnh khuôn mặt trong [Expression Editor](https://vroid.com/en/news/202012171900), sau đó dùng thư viện [three-vrm](https://github.com/pixiv/three-vrm) để nạp vào Three.js. Có thể xem ba model mẫu chính thức [AvatarSample A](https://hub.vroid.com/en/characters/2843975675147313744/models/5644550979324015604), [B](https://hub.vroid.com/en/characters/7939147878897061040/models/2292219474373673889), [C](https://hub.vroid.com/en/characters/1248981995540129234/models/8640547963669442173) và [điều kiện sử dụng](https://vroid.pixiv.help/hc/en-us/articles/4402394424089-VRoidPreset-A-Z). VRoid cho phép dùng model tự tạo cho mục đích thương mại, nhưng asset của bên thứ ba hoặc model tải từ VRoid Hub có điều kiện cấp phép riêng. Cảnh hiện tại chưa nạp file `.vrm`; cần chuẩn bị avatar có quyền sử dụng trước khi thay bằng model VRM.

Khung văn phòng dùng toàn bộ chiều rộng vùng nội dung. Thống kê, thông tin, lời thoại, Mailbox và Liem Coin mở bằng thanh công cụ ngay trên cảnh 3D; bấm lại một mục hoặc nút **✕** để đóng bảng. Popup chat/giao việc cũng nằm trong khung cảnh. Nút **⛶ Toàn màn hình** phóng riêng văn phòng 3D lên toàn bộ màn hình; bấm **Thoát toàn màn hình** hoặc phím **Esc** để trở lại trang.

Tab **Mailbox** lưu thư báo bản nháp, thư xin việc khi rảnh, khoản vay, báo cáo hoàn tất và kiểm kê hằng ngày của phó giám đốc. Chủ công ty có thể đánh dấu đã đọc. Phó giám đốc thống kê nhân sự, phòng ban, việc, điểm hài lòng và dư nợ; báo cáo và lịch sử chat chỉ chủ công ty xem được. Hồ sơ tính cách, sở thích, cách nói và mong ước được lưu cố định; Ollama nội bộ dựa trên hồ sơ và nhật ký thật để tạo lời thoại. Worker kiểm tra nhân vật theo lượt 20 giây; tự thoại lúc rảnh cách nhau ít nhất 30 phút mỗi người và có thể im lặng. Hội thoại ở quán vẫn chờ nhân vật đến gần nhau. Cảnh 3D tự đồng bộ mỗi 5 giây. Nhân vật đói đi chậm; khi trò chuyện đứng yên, nhìn camera và cử động miệng/tay; khi nghỉ có động tác ăn, chơi, nhảy, chào hoặc buồn.

**Mailbox nội bộ** có hộp thư đến, tìm kiếm, lọc thư chưa đọc và chuỗi trao đổi. Chỉ khi mở Mailbox và xem thư, cả chuỗi mới được đánh dấu đã đọc; cập nhật nền không làm mất dấu thư chưa đọc. Trả lời thư của nhân viên sẽ lưu lời nhắn, giao một việc cho chính người gửi và đưa toàn bộ nội dung thư vào brief; worker dùng model văn bản được gán để làm bản nháp. Khi xong, bản nháp trở lại cùng chuỗi thư và có liên kết mở bản nháp ngay trong popup nhân viên để bạn duyệt. Thư không có người gửi đang hoạt động không thể trả lời. Báo cáo kiểm kê của phó giám đốc hiển thị thẻ số liệu, biểu đồ phòng ban và nhân sự nổi bật; báo cáo cũ trong ngày được cập nhật khi vòng kiểm kê kế tiếp chạy. Thư **báo cáo hoàn tất** có liên kết **Xem nội dung công việc đã hoàn thành**: việc giao trực tiếp mở đúng kết quả trong popup; việc workflow chuyển tới trang chi tiết và đánh dấu đúng bản kết quả của bước vừa xong, kể cả khi đã chuyển bước. Thư hoàn tất cũ được bổ sung liên kết khi xác định duy nhất được công việc tương ứng. Đây là thư trong ứng dụng, chưa kết nối hộp thư email bên ngoài qua SMTP/IMAP.


### Đồng bộ workflow và văn phòng 3D

- **Trạng thái chung:** nhân viên có việc workflow đang chạy, chờ duyệt, chờ bổ sung/công cụ/model hoặc bị chặn hạn mức vẫn hiển thị đúng công việc tại bàn. Popup **Công việc & kết quả** có cả việc workflow và phiên bản. Bấm **Xem kết quả / duyệt tại đây** để mở kết quả, ảnh và nút kiểm duyệt ngay trong văn phòng; nút **📋 Kết quả phòng ban** trên thanh công cụ cho phép lọc phòng ban/công việc. Nội dung tự cập nhật và giữ góp ý đang nhập. Việc còn chờ bước trước không giữ nhân viên tại bàn.
- **Thư chờ duyệt:** khi có bản nháp cần duyệt, Mailbox nhận một thư cho mỗi bản kết quả, kèm nội dung tóm tắt và link tới đúng bản đó. Duyệt/yêu cầu sửa tại trang workflow; thư cũ hiển thị trạng thái hiện tại. Chế độ tự duyệt không gửi thư yêu cầu duyệt, vẫn giữ báo cáo hoàn tất.
- **Bàn giao:** sau khi đầu vào được duyệt và các bước phụ thuộc đã sẵn sàng, cảnh 3D cho người gửi đi tới phòng người nhận. Hai người đến gần nhau mới lần lượt nói qua bubble; sau đó trở về vị trí phù hợp. Khi bạn đang trò chuyện với một trong hai người, hoạt cảnh được hoãn lại.
- Cảnh, số nhân sự có việc/rảnh và Mailbox cập nhật theo lượt khoảng **5 giây**. Sự kiện bàn giao được lưu trong SQLite; trình duyệt nhớ các sự kiện đã xem qua lần tải lại. Tối đa 100 sự kiện hợp lệ gần nhất được trả về; sửa phiên bản làm mất hiệu lực bàn giao cũ. Lần mở đầu trên trình duyệt mới có thể phát lại các bàn giao đã có.
- Hoạt cảnh minh họa bàn giao đã xảy ra; worker tiếp tục chạy ngay cả khi bạn đóng văn phòng 3D. Các bản nháp đang chờ duyệt và bàn giao phim bị thiếu được bổ sung khi khởi động bản mới, không gọi lại model, không tự duyệt hay trả lương thêm.
- Khi triển khai, cập nhật cùng phiên bản cho **web, worker, media-worker và npc-worker**, rồi tải lại trang văn phòng.

**Gemini chưa trả PNG:** phản hồi mới được lưu trước khi giải mã; JPEG/WebP hợp lệ được đổi sang PNG. Xem mã lỗi và khôi phục đúng ảnh tại **Công việc & kết quả → Phản hồi tạo ảnh bối cảnh / đạo cụ**. Gọi model mới cần xác nhận giữ dự phòng chi phí lượt cũ và lượt mới; [hướng dẫn khôi phục](docs/FILM_PLAN_SYNC.md#gemini-không-trả-png--khôi-phục-một-ảnh-lỗi).

**Thiếu catalog bối cảnh/đạo cụ:** khi dự án Film Studio chưa có catalog, quản lý An soạn danh mục B/P từ đầu vào đã duyệt, kiểm tra và duyệt theo chế độ của công việc. Chế độ thủ công hiển thị bản nháp để bạn duyệt hoặc giao quản lý trong popup kết quả. Sau khi Film Studio xác nhận, Sơn tiếp tục tạo PNG theo ngân sách; xem [luồng catalog và popup kiểm duyệt](docs/FILM_PLAN_SYNC.md#quản-lý-tự-chuẩn-bị-catalog-bối-cảnh--đạo-cụ).

**Theo dõi việc đã giao:** bấm nhân viên → **Công việc & kết quả** để xem trạng thái chờ xử lý, đang thực hiện, chờ duyệt hoặc lỗi. Popup tự cập nhật và hiển thị toàn bộ bản nháp; chọn mức hài lòng rồi **Duyệt & trả lương** khi chấp nhận kết quả. Trước khi duyệt, lương chưa được trả và nhân viên vẫn giữ việc tại bàn. Hoạt động lấy từ trạng thái xử lý thực tế, không lấy lời mô phỏng đi ăn/nghỉ. Nếu model lỗi hoặc phòng ban chưa có model văn bản, Mailbox nhận thông báo và có nút thử lại; việc đang chạy/đã có bản nháp không bị chạy lại khi bấm lặp. Với đầu ra bị cắt do giới hạn token, worker thử lại một lần với giới hạn cao hơn; nếu vẫn bị cắt thì báo lỗi để bạn chia nhỏ yêu cầu. Khi nâng cấp, thư bản nháp cũ được nối lại với công việc và bổ sung nội dung; không tự chạy lại model hoặc duyệt/trả lương.

Bảng tên 3D hiển thị tên rút gọn, bậc B1–B4, số việc đã duyệt và tâm trạng. Viền bảng tên đổi màu theo bậc; chấm màu đổi theo tâm trạng, với chú giải ở tab **Thông tin**. Bấm trực tiếp bảng tên cũng mở hồ sơ và chat của nhân vật.

Bảng tên nhân viên và NPC quầy hàng/ngân hàng được phóng to trong cảnh. Nhân vật rảnh sẽ có bubble suy nghĩ riêng (💭) theo tính cách và hoàn cảnh, được model local làm mới định kỳ. Hội thoại giữa hai nhân viên hoặc nhân viên với chủ quầy chỉ bắt đầu khi họ đã đến gần nhau: người đầu nói xong thì người còn lại mới đáp, mỗi câu hiện thành bubble trên đúng nhân vật/NPC. `npc-worker` dùng `NEO_NPC_MODEL` qua `NEO_NPC_URL` (mặc định Ollama `qwen3:1.7b`), tạo tối đa một lượt hội thoại mỗi công ty khoảng 75 giây. Nếu model nhỏ lẫn vai, chào hỏi máy móc hoặc tự đọc giá khi không ai hỏi, hệ thống thử viết lại rồi dùng lời thoại dự phòng theo từng quầy. Khi vừa tới quầy, giao diện lấy ngay hai câu đối đáp đúng quầy: dùng hội thoại local đã có hoặc câu dự phòng tự nhiên nếu model chưa kịp trả lời. Các lượt vay/mua hàng nói theo kết quả giao dịch thật trong mô phỏng; tải lại trang hoặc mở nhiều tab không cộng/trừ xu lặp. Nhân vật không độc thoại lúc đi đường hoặc đứng trong quán; suy nghĩ riêng chỉ hiện khi nghỉ tại bàn. Máy chủ giữ điểm đến, tránh model đổi lịch đi ngân hàng/mua ăn giữa chừng.

Khi chọn nhân viên, popup có **Hồ sơ năng lực & đời sống**: vai trò, trách nhiệm, model chuyên môn, số việc đã duyệt, điểm hài lòng, thâm niên, sức khỏe mô phỏng, cơn đói, cảm xúc, tổng xu đã kiếm, dư nợ, dự định và mong ước. Dự định/mong ước do model local cập nhật; sức khỏe mô phỏng được tính từ cơn đói và tâm trạng, không phải chỉ số y tế.

**Review quán và phản hồi chủ quán:** trong văn phòng 3D, mở **🪙 Liem Coin → Trải nghiệm gần đây** để xem lời nhận xét từng lượt mua, câu trả lời của chủ quán và thay đổi đã thực hiện. Review dựa trên chất lượng mô phỏng, giá đã trả, thời gian đợi, cơn đói/tinh thần, tính tiết kiệm, kiên nhẫn, thích đổi món và cách nói của từng nhân viên; được lưu cùng hóa đơn và dùng lại trong hội thoại. Lời nhận xét có khen, chê và đề nghị cụ thể, tránh lặp lời gần đây; tạo tại chỗ, không gọi model trả phí hoặc chờ API trong lúc thanh toán. Lượt cũ lấy lại hội thoại đã lưu nếu còn, không tự bịa thêm cảm nhận.

Chủ quán dùng model local để xem các góp ý chưa đọc; nếu model không hoạt động, quy tắc dự phòng vẫn xử lý chất lượng/thời gian đợi, giá và đề nghị đổi món. Mua hàng mới đưa lịch xem góp ý về trong khoảng 10 phút (còn tùy hàng đợi worker). Giảm giá là **2 xu trong 2 giờ**; cải thiện tốn **6 xu** từ ví quán để tăng chất lượng và giảm thời gian phục vụ; mở món mới tốn **8 xu**. Mỗi review ghi rõ quán đã làm gì hoặc chưa đủ vốn. Lời hứa trong hội thoại chưa phải thay đổi đã thực hiện; cùng một review không được dùng để chi tiền cải thiện lặp lại.

### Tải lên và thay mẫu nhân vật 3D

Bấm một nhân viên → **Đổi mẫu nhân vật 3D** → chọn file **.glb** (tối đa 25 MB) → **Tải lên thư viện** → chọn áp dụng cho **nhân viên này** hoặc **cả phòng ban** → **Áp dụng mẫu**. Chọn **Mẫu mặc định** để khôi phục. Mẫu được lưu riêng theo công ty tại `var/character-assets/` (Docker: `/data/character-assets/`); thư mục `var` cần được giữ khi cập nhật container. File chỉ được tải bởi chủ công ty đã đăng nhập.

Xuất **glTF Binary 2.0 / GLB**, nhúng texture PNG/JPEG và mọi buffer vào file; tắt nén Draco, Meshopt, KTX2. Chưa hỗ trợ tải trực tiếp FBX, VRM hay bộ `.gltf` kèm nhiều file. Nhân vật được căn chân xuống sàn và chuẩn hóa chiều cao. Khi tải lên, hệ thống đọc tên clip, tự gợi ý `Idle/Stand`, `Walk/Run`, `Talk/Wave`, `Work/Type`, `Eat/Drink`, `Dance/Play`, `Happy/Cheer`, `Sad/Cry`, `Sit/Drive`; chủ công ty có thể gán clip khác cho từng hoạt động và lưu chung theo mẫu GLB. Nên dùng animation đi bộ tại chỗ. Gương mặt dùng morph có tên như `eyeBlink`, `mouthSmile`, `mouthFrown`, `jawOpen` nếu asset có; app không tự tạo rig/biểu cảm cho model thiếu các dữ liệu này. Mẫu tĩnh vẫn di chuyển và xoay về phía người nói; nếu file không tải được, hiện thông báo và dùng mẫu mặc định.

Phần tải mẫu sử dụng [GLTFLoader](https://threejs.org/docs/#GLTFLoader), SkeletonUtils và AnimationMixer của Three.js r187, đã lưu trong repo cùng giấy phép MIT, không cần CDN khi chạy.

### Liem Coin · kinh tế mô phỏng

| Khoản | Giá trị |
| --- | ---: |
| Lương mỗi việc đã duyệt, bậc 1/2/3/4 | 30 / 40 / 50 / 60 xu |
| Trà sữa trân châu / trà đào | 8 / 6 xu |
| Bún riêu / hủ tiếu | 12 / 11 xu |
| Vé xe điện đụng, 60 giây/lượt | 6 xu |
| Hạn mức vay | 2–5 lần lương mỗi việc, tăng theo thâm niên từng 30 ngày |
| Lãi vay | 0,6% mỗi 30 ngày trong mô phỏng |
| Trả nợ | 25% lương của mỗi việc đã duyệt, tối đa số nợ còn lại |

Nhân vật không có việc không nhận lương. Nhịp kinh tế chạy riêng mỗi 5 giây, không chờ model trả lời. Cơn đói tăng 12 điểm mỗi 2 giờ (không tăng thêm khi vừa vay xong); từ 45/100, nhân viên rảnh tự tìm bữa ăn. Nếu thiếu xu và còn đủ hạn mức mua món rẻ nhất, họ tới ngân hàng vay tối đa 20 xu rồi đi thẳng tới quán. Vay được ghi một lần khi đến ngân hàng; ở quán, nhân viên xếp hàng rồi mới thanh toán khi phục vụ xong. Nếu không mở giao diện, máy chủ mô phỏng đến quầy sau khoảng 150 giây và vẫn tính thời gian chờ. Khi hết hạn mức, nhân viên tìm việc và gửi thư xin việc thay vì vay vượt trần. Mỗi lượt ăn/chơi ghi vào sổ giao dịch; phúc lợi từ bậc 2 giảm 1 xu mỗi bậc, tối đa 3 xu. Sau 5/12/25 việc đã duyệt với điểm hài lòng trung bình ít nhất 4/5, phó giám đốc thông báo thăng tiến và tăng lương. Tâm trạng dựa trên xu, nợ, cơn đói và chỉ số tinh thần. Liem Coin là **tiền mô phỏng**, không dùng để thanh toán API hoặc giao dịch tiền thật. Ví chủ nhận 1 xu cho mỗi 1.000 token thực tế được báo cáo từ khi bật tính năng; tiền công khi giao việc được giữ trước, trả khi duyệt và hoàn khi hủy hoặc từ chối. Mở **Hệ sinh thái Liem Coin** để theo dõi dòng tiền, giỏ giá và chỉnh lãi vay từng công ty. Dữ liệu nằm trong SQLite và tiếp tục chạy nhờ `npc-worker`/`worker` của Docker Compose.


### Xe điện đụng trong văn phòng 3D

Mở **Văn phòng 3D → 🚙 Xe điện đụng → Xem sân chơi**. Sân nằm sau quầy vé khu vui chơi, có 4 xe màu khác nhau, lái tự động, va chạm và nảy ra khi đụng xe/rào. Nhân viên đi tới quầy, trao đổi bằng bubble, xếp hàng theo thứ tự đến, lên xe, chạy trong sân rồi đi ra cổng về bàn. Xe và sân được dựng sẵn bằng Three.js trong source, không cần tải asset hay gọi API AI để điều khiển từng khung hình.

- **Thử ngay:** chọn nhân viên rảnh trong tab **Xe điện đụng**, bấm **Mời tới quầy vé**. Nhân viên cần đủ xu (giá gốc 6 xu); nếu chưa có xu, giao việc rồi duyệt kết quả để họ nhận lương. Người đang có việc, đang đi ăn/vay hoặc đói từ 75/100 sẽ không nhận lời mời.
- **Tự đi chơi:** nhân viên rảnh, đã có việc được duyệt, đủ xu, đói dưới 45 và tinh thần dưới 80 sẽ tự chọn vé. Tối đa một lần mỗi 2 giờ; lời mời thủ công cho phép đi sớm hơn. Không tự vay để mua vé.
- **Vé và hàng chờ:** giữ giá từ lúc lên đường, áp dụng khuyến mãi/phúc lợi. Chỉ trừ xu khi đến lượt và có xe; 10 giây lên xe, 60 giây chơi. Tối đa 4 người cùng chơi trong mỗi công ty. Bảng trạng thái hiển thị người trên xe, thời gian còn lại và hàng chờ.
- **Tiền và tinh thần:** thanh toán ghi một lần vào sổ Liem Coin và ví khu vui chơi; 35% doanh thu, làm tròn lên, trả về hệ thống để vận hành. Khi hết lượt mới ghi đánh giá và thay đổi tinh thần theo chất lượng/thời gian đợi. Có việc mới hoặc được gọi về phòng sẽ rời hàng/sân; vé đã lên xe không hoàn lại, lượt bị ngắt không nhận thưởng tinh thần.
- **Lưu trạng thái:** vé, xe đang dùng và thời điểm kết thúc lưu trong SQLite (`office_bumper_rides`). Mở nhiều tab, tải lại trang hoặc khởi động lại worker không thu vé lặp. `npc-worker` tiếp tục giải phóng xe và phục vụ hàng chờ khi không mở web. Chuyển động/va chạm là mô phỏng hình ảnh trong từng trình duyệt, không đồng bộ từng khung hình giữa nhiều người xem.
- **Nhân vật upload:** ưu tiên clip `sit`, `seated` hoặc `driving` khi ngồi xe; nếu asset thiếu clip này thì dùng tư thế dự phòng. Tôn trọng cài đặt giảm chuyển động của trình duyệt: xe đứng yên nhưng thời gian/vé vẫn chạy.

Kiểm thử vật lý chuyển động (Node.js 22+ trên máy phát triển): `node tests/js/bumper-physics.test.mjs`. Kiểm thử Python bao gồm giới hạn 4 xe, thứ tự hàng chờ, request đồng thời, vé một lần, lưu/khôi phục lượt, hủy khi có việc và quyền truy cập.

### Xã hội văn phòng: tính cách, quán và dòng tiền

- Mở nhân viên → **Tính cách & nhật ký** để sửa tính cách, sở thích, cách xưng hô, mong ước, nơi yêu thích và bốn chỉ số 0–100: hướng ngoại, tò mò, tiết kiệm, kiên nhẫn. Các giá trị được lưu riêng cho từng người. Hướng ngoại ảnh hưởng xác suất mở lời; tò mò, giá và trải nghiệm cũ ảnh hưởng chọn quán; kiên nhẫn ảnh hưởng đánh giá khi chờ lâu.
- Model local nhận giờ Việt Nam, hoạt động thật, cơn đói, tinh thần, túi tiền, nợ, hồ sơ người đối thoại, lịch sử gặp và các câu gần đây. Mỗi lượt có seed mới; bộ lọc bỏ câu trùng/gần trùng trên toàn công ty. Nếu model lặp hoặc lẫn vai, thử lại rồi dùng câu dự phòng theo ngữ cảnh; hết câu phù hợp thì im lặng. Độc thoại tối đa một lần/người/30 phút. Đây là hành vi mô phỏng dựa trên dữ liệu và model, không phải ý thức hay suy nghĩ của người thật.
- Quán trà sữa, bún riêu, hủ tiếu và khu vui chơi có ví doanh thu, thực đơn và hàng chờ riêng. Giá được giữ từ lúc chọn món; thanh toán một lần khi phục vụ xong. Sau đó ghi hóa đơn, chất lượng, thời gian chờ và đánh giá 1–5 sao. Khách có thể khen hoặc phàn nàn bằng bubble; đánh giá ảnh hưởng tinh thần và lần chọn quán tiếp theo. Chất lượng là chỉ số mô phỏng có biến động, không phải đánh giá đồ ăn ngoài đời. Nhân viên ăn/chơi xong nghỉ khoảng 2 phút rồi quay về bàn hoặc chọn hoạt động theo nhu cầu.
- Mỗi quán cân nhắc kinh doanh khoảng **6 giờ/lần** bằng Ollama: giữ nguyên, giảm **2 xu trong 2 giờ**, bỏ **6 xu** tăng chất lượng/giảm thời gian phục vụ, hoặc bỏ **8 xu** thử món/trò mới. Quyết định dựa trên tối đa 20 hóa đơn gần nhất trong 24 giờ, vốn và quyết định trước; máy chủ kiểm tra số dư và thực thi. Nếu Ollama lỗi, dùng quy tắc theo phản hồi và lượng khách. Ngân hàng giữ nguyên hạn mức/lãi đã công bố. Mỗi quán tối đa 8 món; món mới giá 3–30 xu, giảm đói tối đa 55 và tăng tinh thần tối đa 25 nếu khách hài lòng.
- Quán trả **35% doanh thu, làm tròn lên** cho nguyên liệu/vận hành, giữ phần còn lại làm vốn. Món ngon tăng tinh thần; món dở làm giảm. Mỗi nhịp tăng đói giảm tinh thần 2 điểm, thêm 5 nếu quá đói và 3 nếu nợ lớn; việc được duyệt tăng 8 điểm. Chỉ số luôn trong khoảng 0–100.

Trong cảnh 3D, mở **🪙 Liem Coin** để xem tổng tích lũy, biểu đồ phân bổ, 7 ngày có giao dịch gần nhất, ví/thực đơn/khuyến mãi của từng quán và phản hồi khách:

| Số liệu | Cách tính |
| --- | --- |
| Đã phát hành | Lương + giải ngân khoản vay + các khoản cấp xu khác trong sổ nhân viên; loại trừ hoàn tiền |
| Đang lưu thông | Tổng ví nhân viên (kể cả người đã nghỉ) + tổng ví các quán |
| Về hệ thống | Trả nợ + chi vận hành/cải tiến/nghiên cứu món của quán + chi tiêu cũ trước khi có ví quán, trừ hoàn tiền |
| Dư nợ | Nghĩa vụ phải trả, gồm lãi phát sinh; không cộng lần nữa vào lượng xu |
| Đối soát | Đã phát hành − đang lưu thông − về hệ thống; bình thường bằng 0 |

Dữ liệu cũ không bị sửa doanh thu: lượt mua trước cập nhật được tính là đã về hệ thống, các quán bắt đầu vốn 0. Báo cáo có cả ví nhân sự đã nghỉ để không làm mất xu khỏi thống kê. Không quy đổi xu thành tiền thật.

### Công việc định kỳ

Mở **🗓 Việc định kỳ** ngay trong văn phòng (cũng dùng được khi fullscreen):

1. Chọn **Giao việc cho nhân viên**, người phụ trách và nội dung cần làm; hoặc **Báo cáo dòng tiền vào Mailbox** để nhận thống kê không cần gọi AI.
2. Chọn giờ hằng ngày theo **Asia/Ho_Chi_Minh**, hoặc khoảng lặp từ **15 phút đến 30 ngày**. Lưu để xem lần chạy tiếp theo; dùng **Sửa / Tạm dừng / Tiếp tục** ngay tại danh sách.
3. `worker` kiểm tra lịch mỗi 5 giây. Lịch và từng lượt chạy được lưu SQLite; nhiều worker không giao trùng cùng lượt. Sau thời gian ngừng chạy, chỉ xử lý một lượt quá hạn và đặt mốc mới, không chạy dồn các lượt đã bỏ lỡ.
4. Nếu người nhận đã nghỉ, phòng chưa có model văn bản, hoặc người nhận còn việc/bản nháp chờ duyệt, lịch ghi rõ lý do bỏ qua. Công việc được giao dùng model chuyên môn của phòng ban và có thể tốn phí API theo cấu hình; kết quả vẫn gửi về quy trình duyệt, không tự trả lương. Lịch sử có link mở công việc.

Có sẵn lịch **Kiểm kê Liem Coin hằng ngày lúc 09:00**, gửi báo cáo icon/biểu đồ vào Mailbox. Có thể sửa hoặc tạm dừng. Nhịp đời sống chạy ở `npc-worker`, lịch công việc ở `worker`; cả hai tiếp tục hoạt động khi đóng trình duyệt, miễn máy chủ/Docker vẫn chạy.

## Jenkins CI/CD

### Captcha Cloudflare

Trang đăng nhập hỗ trợ **Cloudflare Turnstile** cho admin và user, có xác minh ở server, ràng buộc hostname/form và chặn dùng lại token. Dùng `TURNSTILE_SITEKEY`, `TURNSTILE_PRODUCTION_SECRET_KEY`, `TURNSTILE_ENABLED=true`, `TURNSTILE_HOSTNAMES=congty.tiemnet.fun`. Đặt key thật trong `.env` hoặc Jenkins Secret file **`ai-neo-prod-env`**; không commit key. Xem [hướng dẫn cấu hình và kiểm tra Turnstile](docs/TURNSTILE.md). Chỉ sửa `.env` local sẽ chưa bật captcha trên máy Jenkins.

### Pipeline

`Jenkinsfile` chạy khi GitHub push, kiểm tra đúng commit `main` và Docker, build target `test` rồi chạy 64 kiểm thử trọng yếu về deploy, n8n, đăng nhập, model, giới hạn tài nguyên và Studio trong container Python 3.12. Bộ đầy đủ vẫn nằm trong image test và có thể chạy riêng bằng `docker run --rm --network none ai-neo:test-<BUILD_NUMBER> python -m unittest discover -s tests -q`. Chỉ khi nhóm test CI đạt mới build image production `ai-neo:ci-<BUILD_NUMBER>`. Pipeline có timeout 45 phút, giữ 20 build và không chạy đồng thời. Trên Jenkins agent cần Bash, Git, Docker Engine/Compose CLI và các tiện ích GNU coreutils; user Jenkins cần quyền Docker. **Không cần cài Python trên Jenkins agent**: kiểm thử, kiểm tra cấu hình và HTTP health đều dùng Python trong Docker. Tạo Pipeline từ repository này và cấu hình GitHub webhook của Jenkins.

Dockerfile có target `test` chứa bộ kiểm thử, chạy với `--network none` và không mount dữ liệu hay `.env`. Target mặc định `production` chỉ chứa ứng dụng. Không bind-mount Jenkins workspace vào container kiểm thử, nên đường dẫn workspace không cần xuất hiện trên máy chạy Docker daemon. Health check dùng `--network host` để gọi đúng cổng web đã publish trên máy Docker Linux, kể cả khi Jenkins agent chạy trong container.

Với repository private, chọn Git credential trong cấu hình SCM của job và đặt **Branch Specifier = `*/main`**. Bước `checkout scm` tải code bằng credential này; bước shell tiếp theo chỉ so sánh `HEAD` với ref `origin/main` đã tải, không gọi mạng thêm. Nếu checkout thành công nhưng sau đó xuất hiện `fatal: could not read Username for 'https://github.com'`, kiểm tra xem Jenkinsfile còn lệnh `git fetch` riêng ngoài bước checkout không; cập nhật pipeline sang bản đã bỏ lệnh fetch thừa này. Không cần đặt token trong Jenkinsfile hoặc URL Git.

Pipeline **tự triển khai sau khi test/build thành công**, cả khi GitHub push lẫn khi bấm **Build Now**; không còn tham số `DEPLOY_ENABLED` hoặc ô nhập đường dẫn mỗi lần chạy. Job được ghim vào agent **`netverse-docker`** để build và deploy trên cùng máy Docker. Thư mục cố định là **`/srv/netverse-jenkins-agent/deployments/ai-neo`**, nằm ngoài workspace. Nếu chuyển máy, sửa label và `DEPLOY_PATH` trong phần `environment` của Jenkinsfile. Jenkins đặt sẵn **`NEO_DEPLOY_PORT=18081`** và **`NEO_DEPLOY_PUBLIC_URL=https://congty.tiemnet.fun`**; không dùng nhầm cổng local `18080` từ Secret file cũ.

Cấu hình một lần:

1. Tạo Jenkins credential kiểu **Secret file**, ID `ai-neo-prod-env`, nội dung theo [.env.production.example](.env.production.example). Cổng/domain cho Jenkins lấy từ `NEO_DEPLOY_PORT` / `NEO_DEPLOY_PUBLIC_URL` trong Jenkinsfile và lưu riêng vào `.deploy.env` của từng release. Các API key, captcha và cấu hình khác vẫn lấy từ Secret file; không cần sửa credential chỉ để khắc phục giá trị `NEO_PORT=18080` cũ. `LOCAL_UID` và `LOCAL_GID` là UID/GID chạy ứng dụng, mặc định `1000:1000`; pipeline chuẩn bị quyền thư mục dữ liệu theo hai giá trị này.
2. User chạy Jenkins agent cần quyền ghi thư mục triển khai đã đặt sẵn và quyền Docker. SQLite, ảnh, video dùng bind mount trực tiếp từ **`<DEPLOY_PATH>/shared/var` trên Docker host** vào `/data`; đường dẫn này được lưu thành `NEO_DATA_DIR` trong `.deploy.env`. [Bind mount thuộc máy chạy Docker daemon](https://docs.docker.com/engine/storage/bind-mounts/), nên nếu Jenkins chạy trong container, dữ liệu cần sao lưu là thư mục trên Docker host. Mỗi build lưu Compose và `.env` riêng (quyền 600) ở thư mục release của Jenkins; ứng dụng không phụ thuộc symlink `release/var` trong filesystem của agent. Ollama dùng volume riêng của project `ai-neo-prod`. Không cần `rsync` hoặc copy toàn bộ source khi deploy. Bảo vệ thư mục cấu hình và dữ liệu vì chúng chứa secret.
3. Mở `http://127.0.0.1:18081` trên máy Jenkins hoặc cấu hình reverse proxy HTTPS chuyển tiếp vào cổng đó. Không chạy thêm một Compose project khác với cùng `NEO_PORT`.

Lỗi `DEPLOY_PATH: Set absolute DEPLOY_PATH outside the workspace` trong bản cũ là do tham số đường dẫn bị bỏ trống; Jenkinsfile mới đã đặt sẵn và script cũng có cùng giá trị mặc định. Credential `ai-neo-prod-env` vẫn được dùng để lấy cấu hình production.

Các bước triển khai gồm chuẩn bị/kiểm tra cấu hình, kiểm tra cổng, chuẩn bị quyền và kiểm tra SQLite, khởi động Ollama, sao lưu/nâng cấp database, khởi động web rồi worker, kiểm tra API/web/dịch vụ và chốt release. Bước migration dừng ứng dụng cũ và chỉ chạy một tiến trình nâng cấp schema. Web phải đạt health check (`docker compose up --wait`) trước khi các worker khởi động. Khi lỗi sau khi bắt đầu triển khai, Jenkins lưu log container trong artifact `ci-logs`, in phần cuối `web.log` ngay trên console và thử khôi phục image của release trước.

**Lỗi `sqlite3.OperationalError: unable to open database file`:** web có thể liên tục khởi động lại khi thư mục `/data` hoặc database không có quyền cho UID/GID chạy ứng dụng. Bước `Prepare application storage` dùng một container tạm quyền root để sửa chủ sở hữu trong `/data`, sau đó dùng đúng UID/GID ứng dụng để kiểm tra tạo/ghi/đọc SQLite WAL và kiểm tra database hiện có. Web và worker vẫn chạy bằng `LOCAL_UID:LOCAL_GID`. Nếu lưu trữ không ghi được, pipeline dừng tại bước này với thông tin đường dẫn/quyền, trước khi thay ứng dụng đang chạy.

Trước migration, database hiện có được sao lưu bằng SQLite backup vào **`<DEPLOY_PATH>/shared/var/backups/before-release-<BUILD_NUMBER>.sqlite3` trên Docker host**, rồi kiểm tra bản sao. Lần triển khai đầu tiên tạo database mới; các lần sau giữ dữ liệu cũ. Rollback tự động khôi phục image/config, không tự ghi đè database bằng bản sao lưu. Sao lưu cả thư mục dữ liệu ra nơi khác để bảo vệ thêm ảnh/video và dữ liệu khi máy chủ hỏng.

**Lỗi `port is already allocated`:** pipeline kiểm tra port binding của các container và socket trên Docker host trước khi khởi động dịch vụ. Nếu cổng thuộc web hiện tại của `ai-neo-prod`, cho phép thay container; nếu thuộc dịch vụ khác, pipeline dừng và nêu tên container, không tự tắt dịch vụ đó. Không tự chọn cổng ngẫu nhiên vì upstream reverse proxy cần cố định. Với cấu hình mặc định, `congty.tiemnet.fun` chuyển tiếp tới **`http://127.0.0.1:18081`**; nếu đổi `NEO_DEPLOY_PORT`, sửa upstream tương ứng.

**Nginx Proxy Manager chạy trong Docker:** nối container NPM vào `ai-neo-prod_default`, nhập **Scheme `http`, Forward Hostname `ai-neo-prod-web-1`, Forward Port `8000`**. `127.0.0.1:18081` chỉ phù hợp khi proxy chạy trên host; trong container NPM, localhost là chính NPM. Xem [lệnh nối mạng, cấu hình lưu lâu dài và kiểm tra 502](docs/NGINX_PROXY_MANAGER.md).

`compose_for` nạp `.env` rồi `.deploy.env`, đồng thời loại giá trị cổng/domain/đường dẫn dữ liệu từ môi trường shell để rollback dùng đúng cấu hình release cũ. Thứ tự ghi đè file được mô tả trong [Docker Compose environment interpolation](https://docs.docker.com/compose/how-tos/environment-variables/variable-interpolation/#substitute-with---env-file). Release cũ chưa có `.deploy.env` tiếp tục dùng `.env` đã lưu.

Three.js 0.187.0 (MIT) và SortableJS 1.15.6 (MIT) được lưu tại `ai_neo/static/vendor/`, không cần CDN hoặc npm lúc chạy. [SortableJS](https://github.com/SortableJS/Sortable) hỗ trợ kéo thả cột và thẻ trong giao diện hiện tại. Nếu sau này cần editor nối node bằng cạnh và điều kiện phức tạp, [React Flow](https://reactflow.dev/) là hướng mở rộng nhưng sẽ cần frontend React. Các ví dụ văn phòng 3D tham khảo: [agent-hive](https://github.com/beeknoee/agent-hive), [roving-office](https://github.com/atlassian-labs/roving-office), [Agent Office](https://github.com/Munizada/agent-office). Ứng dụng tự dựng cảnh bằng Three.js; không sao chép asset từ các repo đó.

## Source và kiểm thử

Đời sống, đổi tên/tính cách và phương án trưởng phòng tự vận hành theo hạn mức: [Công ty tự vận hành](docs/CONG_TY_TU_VAN_HANH.md). Tài liệu phân biệt tính năng đã triển khai với thiết kế bầu trưởng phòng, bộ nhớ dự án và tự duyệt theo chính sách.

| Vị trí | Chức năng |
|---|---|
| `ai_neo/server.py`, `ai_neo/web/` | Lệnh chạy web; xử lý HTTP, xác thực và route theo chức năng |
| `ai_neo/views/`, `ai_neo/studio_views.py` | HTML theo nhóm trang: công ty, văn phòng, model, workflow, quản trị |
| `ai_neo/store/`, `ai_neo/schema.sql` | `Store` và các module tài khoản, công ty, nhân sự, model, workflow, báo cáo |
| `ai_neo/office_economy/` | Ví xu, lương, ăn uống/vay, hội thoại, chat, mailbox và kiểm kê công việc |
| `ai_neo/agent_memory/` | Hồ sơ/tính cách, ký ức trong ngày, lịch sử chat và giao việc từ hội thoại |
| `ai_neo/social_world/` | Ngữ cảnh xã hội, kinh doanh NPC, dòng tiền và công việc định thời |
| `ai_neo/studio_pipeline/` | Blueprint phim, kế hoạch, ngân sách, duyệt và đối soát API |
| `ai_neo/film_sync/` | Dự án Film Studio theo kế hoạch, outbox, đồng bộ shot/asset, adapter ảnh/video và biên nhận |
| `ai_neo/observability/` | Trạng thái kết nối MCP, lịch sử công việc, bộ lọc và phân trang nhật ký |
| `ai_neo/production/` | Episode, shot, phiếu chuyên gia, asset và xuất video |
| `ai_neo/worker.py`, `ai_neo/workers/` | Lệnh chạy worker; gọi model, xử lý job, đời sống và Discord |
| `ai_neo/film_mcp/` | OAuth PKCE, MCP Streamable HTTP, thao tác dự án và upload PNG |
| `ai_neo/web/routes/film/` | Route kết nối, workspace, xem media, thao tác dự án và kiểm duyệt Film Studio |
| `ai_neo/mcp_server.py`, `ai_neo/video.py` | MCP riêng, yêu cầu passcode và dựng MP4 nháp |
| `ai_neo/static/office.js`, `ai_neo/static/office/` | Khởi tạo văn phòng; cảnh, nhân vật, di chuyển, camera, chat, mailbox và hoạt ảnh |
| `ai_neo/static/style.css`, `ai_neo/static/styles/` | CSS chia theo chức năng; file gốc giữ thứ tự nạp |
| `ai_neo/static/workflow.js` | Kéo thả bảng workflow |
| `tests/`, `tests/support/` | Kiểm thử theo chức năng; fixture HTTP và studio dùng chung |

Xem [hướng dẫn cấu trúc source](docs/CAU_TRUC_SOURCE.md) để biết sửa tính năng ở đâu, cách thêm route/module và các quy tắc cần giữ khi refactor. Các lệnh `python3 -m ai_neo.server`, `ai_neo.worker`, `ai_neo.npc_worker`, `ai_neo.media_worker` và import `from ai_neo.store import Store` giữ nguyên.

```bash
python3 -m unittest discover -s tests -v
```

### Duyệt ảnh và kịch bản trên một giao diện

Duyệt ở **Công việc & kết quả** của Liêm Studio sẽ đồng bộ quyết định ảnh/kịch bản sang Film Studio. Khung **Đồng bộ duyệt Film Studio** cho biết đã xác nhận hay đang chờ, có nút thử lại không tạo lại nội dung. Cần scope `film:review` và triển khai API/MCP Film Studio mới; [chi tiết thao tác và khôi phục](docs/FILM_PLAN_SYNC.md#duyệt-một-lần-tại-liêm-studio).

### Catalog model và skill thống nhất

Admin quản lý mẫu tại **Catalog model AI**. Công ty chọn mẫu, dán key riêng và bật/tắt trong **Model & nhân sự**; không chia sẻ key giữa công ty. Gói OpenRouter phân model cụ thể cho từng phòng, giữ công cụ ảnh/video riêng. Chuyên môn nhân viên được hợp nhất vào skill theo vai trò, có lịch sử prompt gốc. Xem [phân bổ và cách kích hoạt](docs/OPENROUTER_ECONOMY.md), [phân quyền/API key](docs/PHAN_QUYEN_VA_API_KEY.md) và [skill phòng ban](docs/DEPARTMENT_SKILLS.md).
