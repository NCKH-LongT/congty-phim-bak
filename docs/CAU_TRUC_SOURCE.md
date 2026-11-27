# Cấu trúc source Liêm's Studio

Source dùng Python stdlib, SQLite và JavaScript ES modules với Three.js. Không cần thêm framework, bundler hoặc thư viện runtime cho lần tách module này.

## Luồng xử lý

```mermaid
flowchart TD
    Browser[HTML và JavaScript] --> HTTP[web/handler.py]
    HTTP --> Routes[web/routes/ theo chức năng]
    Routes --> Store[store/ Store]
    Routes --> Views[views/ HTML]
    Store --> DB[(SQLite)]
    Workers[workers/ và media-worker] --> Store
    Workers --> Transport[workers/transport.py]
    Transport --> Models[API model / Ollama]
    Store --> Files[Artifact và asset trong var/]
```

`Store` là API dùng chung cho web, worker, MCP và script. Các lớp mixin trong các package tách phương thức theo chức năng, dùng cùng `self.path` và `self.connect()`. Chúng không tự tạo database riêng và không chạy tác vụ khi import.

## Sửa code ở đâu?

| Chức năng | Vị trí chính |
| --- | --- |
| Khởi động web | `ai_neo/server.py` |
| Cookie, session, CSRF, lỗi HTTP, gửi file | `ai_neo/web/handler.py` |
| Đăng nhập và captcha Cloudflare | `ai_neo/web/auth.py`, `turnstile.py`, `web/security.py`, `static/login.js` |
| URL và kiểm tra form | `ai_neo/web/patterns.py`, `validation.py` |
| API/trang theo lĩnh vực | `ai_neo/web/routes/` |
| Lấy dữ liệu cho trang | `ai_neo/web/pages.py` |
| Render HTML | `ai_neo/views/`; trang kế hoạch phim ở `studio_views.py` |
| Schema và nâng cấp dữ liệu | `ai_neo/schema.sql`, `ai_neo/store/database.py`, `migrations.py` |
| Đăng nhập, tài khoản, phân quyền admin | `ai_neo/store/accounts.py` |
| Công ty, phòng ban, nhân sự | `ai_neo/store/companies.py`, `team.py`, `management.py` |
| Model, đơn giá, usage | `ai_neo/store/models.py`, `model_catalog.py`, `model_pricing.py` |
| Token local/API, đơn giá tại thời điểm gọi | `ai_neo/store/usage.py`, `usage_billing.py`, `views/usage.py` |
| Lọc token theo ngày/tuần/tháng UTC+7 và user | `ai_neo/usage_periods.py`, `store/usage.py`, `views/reports.py`, `web/pages.py` |
| Workflow custom | `ai_neo/store/workflow_definitions.py`, `workflow_reviews.py`, `workflow_execution.py` |
| Kế hoạch phim | `ai_neo/studio_pipeline/plans.py` |
| Phim trực tiếp theo revision | `ai_neo/direct_film/vault.py`, `service.py`, `agent_worker.py`, `manager_worker.py`, `whisper_worker.py`, `runtime.py`, `billing.py` |
| Giao diện và SSE phim trực tiếp | `ai_neo/web/routes/direct_film.py`, `views/direct_film.py`, `static/direct-film.js`, `static/styles/direct-film.css` |
| Blueprint, quy tắc bàn giao | `ai_neo/studio_pipeline/setup.py`, `contracts.py`, `ai_neo/studio_blueprint.json` |
| Giữ ngân sách, đối soát API, bằng chứng media | `ai_neo/studio_pipeline/requests.py` |
| Câu hỏi bổ sung, lựa chọn và câu trả lời theo phiên bản | `ai_neo/studio_pipeline/clarifications.py`, `questions.py`, `question_presets.py`, `handoff.py`, `ai_neo/views/studio_handoff.py`, `ai_neo/static/studio-answers.js` |
| Công việc văn phòng | `ai_neo/office_economy/work.py` |
| Đồng bộ workflow → Mailbox, trạng thái và bàn giao 3D | `ai_neo/office_economy/workflow.py`, `static/office/handoffs.js`, `static/office/sync.js` |
| Xu, lương, sức khỏe | `ai_neo/office_economy/wallets.py` |
| Đi quán, vay tiền, đồng hồ đời sống | `ai_neo/office_economy/visits.py` |
| Phân biệt có việc/phải ở bàn, ưu tiên ăn và nghỉ miễn phí | `ai_neo/office_economy/presence.py`, `static/office/work-state.js` |
| Mailbox, reply, link kết quả | `ai_neo/office_economy/mail.py` |
| Hội thoại và model đời sống | `ai_neo/office_economy/chat.py`, `dialogues.py`, `ai_neo/workers/social_chat.py` |
| Bộ nhớ, giao việc qua chat | `ai_neo/agent_memory/`, `agent_chat.py` |
| Chat nền, khôi phục sau lỗi proxy | `agent_memory/chat_queue.py`, `workers/chat.py`, `static/office/chat-requests.js` |
| Lịch định thời, kinh doanh NPC, thống kê tiền | `ai_neo/social_world/schedules.py`, `shops.py`, `finance.py` |
| Giới hạn worker/job theo user | `ai_neo/resource_limits.py` |
| Xe điện đụng | `ai_neo/bumper_cars.py`, `static/bumper-cars.js`, `static/bumper-physics.js` |
| API model và worker | `ai_neo/workers/transport.py`, `models.py`, `jobs.py`, `runner.py` |
| Model NPC | `ai_neo/workers/npc.py`, `dialogues.py`, `business.py` |
| Discord | `ai_neo/store/discord.py`, `ai_neo/workers/discord.py` |
| Đồng bộ kế hoạch Film Studio | `ai_neo/film_sync/`: outbox, client kiểm schema, adapter Seedream/model ảnh/video, panel tiến độ; hợp đồng ở `docs/FILM_PLAN_SYNC.md` |
| Film Studio OAuth/MCP | `ai_neo/film_mcp/`, `store/film_connection.py`, `web/routes/film/` |
| Khóa làm mới OAuth giữa các container | `store/film_refresh.py`, `film_mcp/oauth.py` |
| SSE và cập nhật giao diện theo thay đổi SQLite | `observability/live.py`, `web/routes/live.py`, `static/realtime.js` |
| Header trạng thái MCP, nhật ký công việc agent | `ai_neo/observability/`, `web/routes/activity.py`, `views/activity.py`, `views/company_header.py`, `static/company-status.js` |
| MCP của công ty, passcode | `ai_neo/mcp_server.py`, `store/mcp.py` |
| Shot, dựng video | `ai_neo/production/` (episode, part, asset, export), `video.py`, `media_worker.py` |

Các module ngắn, đã phụ trách một chức năng rõ ràng như `video.py`, `resource_limits.py`, `character_assets.py` vẫn nằm ở gốc package. Không tách file chỉ để đạt một số dòng cố định.

## Ranh giới các module Film Studio

`from ai_neo import film_mcp` vẫn là API công khai. `film_mcp/__init__.py` xuất lại các hàm có sẵn; phần xử lý nằm trong các module sau:

| Module trong `ai_neo/film_mcp/` | Trách nhiệm |
| --- | --- |
| `config.py` | Chuẩn hóa endpoint, lỗi `FilmMCPError` |
| `transport.py` | HTTP JSON/SSE, JSON-RPC và phiên MCP |
| `oauth.py` | Discovery, đăng ký client, PKCE, callback, làm mới token |
| `client.py` | `tools/list`, `tools/call`, giải mã kết quả và lỗi công cụ |
| `health.py` | Lưu kết quả liên hệ MCP; lỗi ghi quan sát không làm mất một kết quả công cụ đã thành công |
| `projects.py` | Dự án đang chọn, snapshot, gửi bản nháp từ workflow custom |
| `uploads.py` | Kiểm PNG cục bộ và chuyển qua MCP |

`web/routes/film/__init__.py` giữ `FilmRoutes.read_film` và `write_film` cho HTTP handler. Trong package này:

- `connection.py`: kết nối OAuth, kiểm tra khả năng và gửi bản nháp workflow custom.
- `workspace.py`, `media.py`: trang workspace/duyệt, export JSON, preview ảnh/video và SRT.
- `actions.py`: bảng ánh xạ action → nhóm xử lý; kiểm quyền công ty và lấy dự án trước khi dispatch.
- `project_actions.py`, `media_actions.py`, `review_actions.py`: lệnh dự án/kịch bản, tạo media/phụ đề và quyết định duyệt.
- `approval_requests.py`: tạo yêu cầu passcode cho video nội bộ; không tự phê duyệt.
- `patterns.py`: URL riêng của workspace Film Studio. HTML đặt ở `views/film.py` và `views/film_review.py`.

`film_mcp/` và `film_sync/` là mã lịch sử để đọc/export dữ liệu cũ. Route Film Studio và worker đồng bộ đã ngừng; không dùng các module này để phát triển phim mới. Xem [update6.md](../update6.md).

`film_sync/` trước đây phụ trách hàng đợi đồng bộ kế hoạch, tách khỏi thao tác thủ công trên workspace:

| Module | Trách nhiệm |
| --- | --- |
| `store.py` | Ghép các mixin; khởi tạo schema, phản ứng khi kế hoạch/đầu ra đổi, định tuyến việc media |
| `queue.py` | Ghi outbox, nhận việc nguyên tử, gia hạn quyền xử lý và xử lý worker bị gián đoạn |
| `results.py` | Lưu trạng thái/biên nhận, báo quản lý và hoàn thành bước gắn asset |
| `budgets.py` | Giữ ngân sách media trong giao dịch |
| `projects.py`, `targets.py` | Liên kết dự án theo kế hoạch và đích media theo job/phiên bản |
| `worker.py`, `client.py`, các adapter | Kiểm capability, thực hiện lượt đồng bộ, lưu kết quả |

Các mixin dùng chung kết nối của `Store`. Phương thức nhận tham số `connection` phải dùng giao dịch của bên gọi, không mở kết nối mới giữa chừng. Upload PNG từ worker tiếp tục dùng checkpoint trong `film_sync/`; upload thủ công ở `film_mcp/uploads.py` có vòng đời riêng.

## Bộ nhớ nhân viên

`agent_memory/__init__.py` giữ API `AgentMemoryMixin`, `ChatBusy`, `normalized` và các hằng số công khai. Các trách nhiệm được tách thành:

- `schema.py`: tạo bảng/index, trigger và bổ sung dữ liệu mặc định.
- `profiles.py`: hồ sơ, sở thích, tính cách và ngữ cảnh trong ngày.
- `personas.py`: tạo hồ sơ ngẫu nhiên theo yêu cầu; `profiles.py` lưu và đổi tên theo ID nhân viên.
- `conversations.py`: lịch sử chat, khóa lượt chat, lưu phản hồi và tạo việc trong cùng giao dịch.
- `common.py`: giá trị mặc định, múi giờ và chuẩn hóa chuỗi.

`agent_chat.py` điều phối gọi model; package bộ nhớ quản lý dữ liệu. Lần refactor này không đổi schema, định dạng dữ liệu, URL hay lệnh chạy CLI/Docker.

## Văn phòng 3D

`static/office.js` chỉ tải scene JSON và khởi tạo các controller trong `static/office/`:

| Nhóm | File |
| --- | --- |
| Dựng cảnh và nhân vật | `scene.js`, `characters.js` |
| Đường đi, tới quán, đợi đối tác | `navigation.js` |
| Bubble và feed hội thoại | `bubbles.js` |
| Camera, chọn người/phòng, fullscreen | `camera.js`, `selection.js`, `dock.js` |
| Popup nhân viên | `dialog-state.js`, `chat.js`, `tasks.js`, `profile.js`, `avatars.js` |
| Mailbox | `mailbox.js` |
| Đồng bộ server và hiện diện | `sync.js` |
| Khu xe điện đụng, vòng render | `rides.js`, `animation.js` |
| Tạo DOM an toàn và gửi form | `dom.js`, `api.js` |

Các controller nhận đối tượng `office` của riêng lần khởi tạo đó. Mỗi controller giữ state trong nhóm của mình (`office.ui`, `office.camera`, `office.speech`…), trả về các hàm cần dùng chung. Không gán state lên `window`. Callback giữa controller được gọi sau khi các nhóm đã khởi tạo; thứ tự trong `office.js` là có chủ đích. Server quyết định trạng thái công việc, tiền, lịch và lượt chơi; browser điều khiển hiển thị/chuyển động.

`static/style.css` nạp các file `static/styles/*.css` theo thứ tự cascade cũ. Giữ thứ tự import khi thay đổi responsive/fullscreen. CSS đã được giãn dòng để dễ đọc và review.

Module JavaScript/CSS mới cần thêm vào danh sách cho phép trong `web/assets.py`. Không mở route tùy ý đọc file trong filesystem để phục vụ static asset. Các file trong `static/vendor/` là mã thư viện bên ngoài, không sửa cùng code ứng dụng.

## Quy tắc khi phát triển

Realtime dùng SSE (EventSource) cho sự kiện một chiều. Trigger tăng `company_live_revisions` trong cùng transaction với thay đổi công việc/kế hoạch/kết nối; payload chỉ chứa revision, không có token/nội dung công việc. Mỗi stream kiểm tra chủ công ty và phiên đăng nhập, heartbeat 10 giây, đóng sau 55 giây để client tự nối lại; tối đa 64 stream mỗi web process. Không giữ connection SQLite trong thời gian chờ. Server đọc revision mỗi giây để thấy thay đổi từ worker/container khác. Xem [tài liệu SSE của MDN](https://developer.mozilla.org/en-US/docs/Web/API/Server-sent_events/Using_server-sent_events).

Các trang có `data-live-region` được cập nhật bằng HTML đã render phía server; tránh gọi MCP khi tự tải lại. Form đang sửa hoặc có focus được giữ nguyên đến khi người dùng gửi/lưu/hoàn tác. Module UI cần khởi tạo lại khi có `workspace:render`, tránh gắn handler trùng. `workspace:change` cập nhật riêng header và dữ liệu cảnh 3D. Trạng thái kết nối lỗi dùng nút OAuth POST có CSRF; SSE không tự duyệt hay gửi tác vụ model.

Refresh token được nhận quyền bằng `refresh_lease` lưu SQLite, sau đó HTTP chạy ngoài transaction. Kết quả chỉ được lưu khi lease/client/refresh token vẫn khớp. Kết nối OAuth mới hủy lease cũ. `FilmAuthError` chuyển thao tác chưa gửi sang `waiting_connection`; thao tác đã ghi ngoài mà chưa rõ kết quả giữ `uncertain`. Không giải phóng ngân sách hay lặp media để chữa lỗi đăng nhập.

Chat HTTP chỉ ghi hàng đợi: `POST /companies/:company/agents/:agent/chat` trả `202` với `request_id`; client đọc `/chat/requests/:request_id.json` đến trạng thái `complete` hoặc `error`. Worker nhận lượt bằng transaction/lease, thực hiện inference ngoài transaction, rồi lưu câu trả lời và việc được giao cùng một transaction. Không gọi model trong route, không tự gửi lại POST khi mất kết nối. `respond_to_agent` vẫn hỗ trợ lời gọi đồng bộ cho Discord. `NEO_CHAT_CONCURRENCY` giới hạn số thread chat; mỗi lượt còn phải lấy quota worker của chủ công ty. Lượt quá hạn chỉ được thử lại theo yêu cầu người dùng.

`scene.json` cần giữ các lần tải thông thường chỉ đọc SQLite: `_ensure_businesses` kiểm tra dữ liệu trước khi khởi tạo/migrate menu. Không ghi lại menu mỗi lần poll vì việc này tranh chấp khóa với các worker. Nếu nhân viên ngừng hoạt động giữa hai truy vấn đội ngũ/tài chính, scene bỏ qua bản ghi đó và cập nhật ở lần tải tiếp theo.

1. Route kiểm tra dữ liệu đầu vào rồi gọi `Store`; render HTML ở `views/`. Session/CSRF nằm tập trung trong `web/handler.py`.
2. Hàm route trả `True` khi đã xử lý response, `False` nếu không khớp URL. Đăng ký route mới trong dispatcher của `Handler`; giữ các guard workflow phim trước khi dispatch lệnh ghi.
3. Giữ kiểm tra chủ công ty tại tầng dữ liệu, vì worker/MCP cũng gọi `Store` trực tiếp.
4. Giữ nguyên ranh giới transaction khi nhận job, tính coin và giữ ngân sách. Không chuyển thao tác SQL nguyên tử thành nhiều lời gọi độc lập.
5. Không import CLI `worker.py` để dùng hàm xử lý. Import từ module sở hữu, ví dụ `ai_neo.workers.jobs.work_once`. Mock HTTP model tại `ai_neo.workers.transport.request_json` để test không gọi API thật.
6. Hàm nghiệp vụ mới đặt vào module liên quan rồi ghép vào facade nếu cần. Khoảng 400–500 dòng là dấu hiệu nên xem lại trách nhiệm của file, không phải hạn mức cứng.
7. Các lệnh chạy Docker/Jenkins và `from ai_neo.store import Store, NotFound` vẫn giữ nguyên. Dữ liệu nằm ở `var/`, được mount độc lập với image.
8. Import từ module sở hữu khi dùng nội bộ cùng package; xuất API dùng bên ngoài qua `__init__.py`. Không tạo vòng import bằng cách cho module con gọi ngược facade của chính nó.

## Kiểm tra

```bash
python3 -m unittest discover -s tests -q
python3 -m compileall -q ai_neo tests
node tests/js/bumper-physics.test.mjs
node tests/js/office-navigation.test.mjs
node tests/js/chat-requests.test.mjs
```

Kiểm tra cú pháp JavaScript của ứng dụng, gồm module con:

```bash
while IFS= read -r file; do
  node --input-type=module --check < "$file" || exit 1
done < <(rg --files ai_neo/static -g '*.js' -g '!**/vendor/**' | sort)
```

Các test HTTP chia thành `test_http_accounts.py`, `test_http_office.py`, `test_http_studio.py`, `test_http_attempts.py` và `test_companies.py`. Kế hoạch phim chia thành `test_studio_pipeline.py`, `test_studio_budgets.py`, `test_studio_requests.py`, `test_studio_attempts.py`. `tests/support/` chỉ chứa fixture và helper, không chứa test để tránh chạy trùng qua kế thừa.

Kiểm thử đồng bộ Film Studio dùng chung gateway giả và database tạm trong `tests/support/film_sync.py`:

- `test_film_plan_sync.py`: liên kết kế hoạch/dự án, hàng đợi, bàn giao, import và gắn asset.
- `test_film_media_sync.py`: tạo ảnh/video, ngân sách, biên nhận và khôi phục upload PNG.
- `test_film_targets.py`: quyền sở hữu, phiên bản và lựa chọn catalog/shot/timeline.
- `test_film_workspace.py`, `test_http_film_connect.py`, `test_http_film_targets.py`: kiểm tra HTTP thật trên server/database tạm, thay MCP bằng mock.

Mock tại nơi hàm được sử dụng: test OAuth thay `ai_neo.film_mcp.oauth.http_json`; test client thay `ai_neo.film_mcp.client.mcp_request`. Test route/worker gọi facade có thể thay `ai_neo.film_mcp.tool_data` hoặc `call_tool`. Thay một alias trong facade không tự thay tham chiếu đã import trong module con. Các test này không gọi model trả phí hoặc chứng minh trạng thái gateway production.

`studio_pipeline/attempts.py` quản lý quyền thử lại và yêu cầu tăng lượt; `attempt_schema.py` lưu lịch sử duyệt. `views/attempts.py` chứa bộ đếm và biểu mẫu user/admin. Worker kiểm tra quyền chủ công ty ngay trong giao dịch giữ chỗ; cấp lượt không tự đưa việc vào hàng đợi.

Kiểm thử trình duyệt có sẵn cho scene 3D, biểu đồ báo cáo, link kết quả, reply tạo công việc và giao diện mobile:

```bash
PYTHONPATH=. python3 tests/browser/office_smoke.py
```

Lệnh này cần Node 22+ và Google Chrome (`CHROME_BIN` nếu dùng đường dẫn khác), tự tạo server/database thử và không gọi API model. Có thể đặt `OFFICE_TEST_SCREENSHOT=/tmp/office.png` để lưu ảnh. Nó chạy riêng với unittest vì máy CI có thể không cài trình duyệt.

Khi sửa giao diện, kiểm tra thêm trong trình duyệt: mở scene, chat/lịch sử/giao việc, mailbox/link kết quả, chọn phòng, upload asset, responsive/fullscreen và xe điện đụng. Dùng database thử và model giả cho kiểm thử; không dùng công việc phim thật để thử refactor.
