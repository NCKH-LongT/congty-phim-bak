# Update 8 — Jenkins và CI/CD theo commit

Chuyển từ Update 7 theo yêu cầu 20/11/2026. Chưa triển khai planner chọn test theo commit; giữ thiết kế để làm ở đợt riêng.

## 1. CI/CD hiện tại: vì sao chậm và vì sao #87 lỗi

- Jenkins chạy một danh sách test cố định trong container, sau đó build image production theo số build. Chưa có planner chọn suite theo diff/comment.
- #87 dừng ở Test: 76 test, 12 lỗi và 2 failure. Test vẫn tạo kế hoạch/giao diện Film Studio cũ sau khi `legacy_film_enabled()` bị khóa vĩnh viễn. Các stage deploy chưa chạy.
- Bản sửa đã có trước khi tách tài liệu tạo fixture có phạm vi cho regression lịch sử, tự gỡ mock sau test; thêm `test_legacy_film_retirement.py` để chứng minh runtime thật vẫn khóa gateway và không gọi mạng. Jenkins gate bổ sung test company-builder/direct-film/retirement. Không sửa flag production để làm test qua.
- Local đã có **122 test liên quan pass**. Chưa có kết quả gate Docker/Linux sau bản sửa: Docker không hoạt động, WSL báo thiếu tài nguyên. Hai test direct-film chưa xác nhận trên Windows do đường dẫn và khóa file; chúng vẫn có trong gate Linux, không thêm skip vào source.
- `compose.prod.yaml` cho `web/worker/discord-worker/media-worker/npc-worker` dùng chung `NEO_IMAGE`. Cả `Dockerfile` và `Dockerfile.whisper` đều `COPY ai_neo`. Vì vậy sửa một file `ai_neo` có thể ảnh hưởng cả hai image. Tên image mới mỗi build và `NEO_WHISPER_IMAGE` luôn gắn số build cũng làm việc tái dùng khó hơn.
- `deploy-local.sh migrate` đang dừng các service ứng dụng; không thể tối ưu bằng vài `when` trong Jenkins mà giữ nguyên giả định image/migration của script này.

**Trong lượt này chỉ thiết kế CI/CD động bằng Markdown.** Bản Jenkins được push vẫn dùng gate tĩnh đã sửa; chưa hiểu các marker `CI-*`, chưa gọi AI, chưa tự bỏ build/restart theo tài liệu này.

## 2. Phương án chọn: luật theo diff + comment có cấu trúc + AI tùy chọn

Đề xuất giữ Jenkins hiện có, thêm một planner Python tạo `ci-plan.json`. Planner cũng dùng lại được từ GitHub Actions hoặc một runner khác. Luật tất định xác định phạm vi tối thiểu; comment yêu cầu thêm nhóm test; AI có thể bổ sung vùng rủi ro và giải thích. Executor chỉ chạy kế hoạch đã được validator chấp nhận.

```mermaid
flowchart TD
  A[Checkout đúng SHA] --> B[Diff với các mốc đã xác nhận]
  B --> C[Luật phụ thuộc và suite bắt buộc]
  D[Commit trailer hoặc comment hợp lệ] --> C
  C --> E{Có cần AI và còn ngân sách?}
  E -->|Không| G[Kiểm schema và policy]
  E -->|Có| F[AI đề xuất thêm suite và lý do]
  F --> G
  G --> H[Chạy nhóm test được chọn]
  H --> I[Build hoặc tái dùng image đúng fingerprint]
  I --> J{Có thay đổi runtime?}
  J -->|Không| K[Lưu kết quả, không deploy]
  J -->|Có| L[Khóa deploy, kiểm migration và service bị ảnh hưởng]
  L --> M[Deploy, health và smoke, ghi manifest]
```

Jenkins có `when`, `changeset`, `expression` và chạy stage song song. Phương án ở đây dùng Git diff và planner làm nguồn quyết định, rồi để các stage thực thi plan; không chỉ dựa vào changelog của lần build gần nhất. [Jenkins Pipeline Syntax](https://www.jenkins.io/doc/book/pipeline/syntax/).

### 2.1. Quy ước “comment”

**Mặc định giai đoạn đầu: comment là nội dung commit**, vì job hiện nhận GitHub push. Dùng trailer chuẩn ở cuối message, ngăn với phần mô tả bằng dòng trống:

```text
Fix direct-film manager reconciliation

Khôi phục quyết định đã có receipt mà không gửi lại model.

CI-Mode: auto
CI-Tests: direct-film,iso
CI-Deploy: auto
CI-Note: Chạm biên nhận và sự kiện mở bước.
```

| Marker dự kiến | Giá trị | Tác dụng |
| --- | --- | --- |
| `CI-Mode` | `auto`, `full`, `docs` | `auto` dùng mapping; `full` chạy toàn bộ suite đang được duy trì; `docs` chỉ hợp lệ nếu tất cả input thay đổi đã xác minh là tài liệu. |
| `CI-Tests` | Danh sách ID suite trong catalog | Hợp với suite bắt buộc do diff. Không thay thế hoặc loại bớt suite do luật chọn. |
| `CI-Deploy` | `auto`, `never` | `never` chỉ chạy kiểm tra; `auto` vẫn phải đủ điều kiện nhánh, test và quyền deploy. Không có marker ép vượt cổng kiểm tra. |
| `CI-Note` | Văn bản ngắn | Lưu lý do, không thực thi nội dung. |

Đọc bằng parser trailer; danh sách ID, số lượng và độ dài phải được kiểm. `docs` trái với diff hoặc token lạ làm plan không hợp lệ, không biến thành skip test. Tính hợp các yêu cầu test của các commit trong phạm vi thay đổi; giá trị `full/never` được ưu tiên theo hướng thêm test/ngăn deploy. [Git interpret-trailers](https://git-scm.com/docs/git-interpret-trailers).

Nếu “comment” là ghi chú trong code, có thể hỗ trợ `# ci-tests: direct-film,iso` ở Python và `// ci-tests: office-ui` ở JavaScript để bổ sung mapping. Chỉ nhận ID trong catalog, không đọc lệnh shell từ comment. Code chưa khai báo vẫn được chọn test theo diff và dependency; thiếu annotation không được bỏ test.

Giai đoạn sau có thể nhận PR comment như `/ci mode=full tests=direct-film,iso deploy=never`. Cần webhook có xác thực, kiểm người được quyền điều khiển CI, chống sự kiện lặp và ghim đúng PR head SHA. Comment cũ không được dùng cho head mới. PR/fork không được đọc secret deploy hoặc tự kích hoạt job provider có phí. Các nguồn comment chỉ thêm yêu cầu, không được hạ mức test bắt buộc.

### 2.2. Chọn đúng mốc diff

- Ghim `head_sha` ngay sau checkout; không pull code khác trong lúc test/build/deploy.
- Lưu riêng `last_validated_sha` của một lần kiểm tra đạt policy và `last_deployed_sha` từ manifest deploy thành công. Phạm vi chọn test và phạm vi chọn service có thể khác nhau.
- Push nhiều commit, build trước thất bại hoặc deploy trước thất bại đều phải tính phần thay đổi chưa được xác nhận. Không dùng duy nhất `HEAD~1` hoặc commit của build trước.
- Parse `git diff --name-status -z --find-renames <base> <head>`; xử lý cả tên cũ/tên mới, file thêm/xóa và đường dẫn có khoảng trắng. [Git diff](https://git-scm.com/docs/git-diff).
- Thiếu mốc, clone nông chưa đủ lịch sử, base không là ancestor, policy thay đổi hoặc không xác định được dependency thì chọn full. Có thể fetch lịch sử còn thiếu trước khi fallback; không đoán là không có thay đổi.
- Thành công kiểu docs-only chỉ tiến mốc xác nhận khi có bằng chứng runtime/test input không đổi. Giai đoạn đầu không cache kết quả pass để bỏ lần chạy suite được chọn; chỉ cache dependency và image.

### 2.3. Catalog suite và dependency

Chọn **module test** trước, chưa chọn tới từng method để tránh mapping dễ vỡ. File mới hoặc dependency ngoài catalog chuyển sang full. Catalog phải có các cạnh phụ thuộc chia sẻ; AST/coverage có thể bổ sung sau khi có baseline, không đủ để thay mọi luật thủ công.

| Phạm vi thay đổi | Suite tối thiểu dự kiến | Test/source hiện có để khởi đầu |
| --- | --- | --- |
| Tài liệu đã xác minh không là runtime input | `docs` | Kiểm Markdown, local link và diff; không cần Docker production. Markdown/prompt được ứng dụng đọc phải vào mapping runtime trước khi xét docs-only. |
| Jenkins, deploy script, Dockerfile, Compose, policy/planner | `ci`, kiểm build/deploy cô lập; full khi ảnh hưởng môi trường hoặc policy chọn test | `test_deploy_local`, `test_deploy_port`, `test_deploy_storage`; test planner sẽ phải bổ sung. |
| ISO blueprint/chat/custom builder | `company-builder`, `iso`, tenant/auth | `test_company_builder`, `test_iso_foundation`, `test_http_iso`; thêm custom-runtime E2E khi U5-05 có code. |
| ISO graph/spec/runtime/dispatch/release | `iso`, `direct-film`, tenant/auth | `test_iso_orchestration`, `test_direct_film_foundation`, test callback và publish/rollback. |
| Direct-film vault/provider/manager/media | `direct-film`, budget/resource, ISO khi chạm callback | `test_direct_film_foundation`, `test_resource_limits`; tách suite nhỏ hơn sau khi đo thời gian. |
| Gateway cũ/export/migration/fixture lịch sử | `legacy-retirement`, regression lịch sử có liên quan, migration | `test_legacy_film_retirement`, fixture trong `tests/legacy_fixture.py`; không bật lại runtime production. |
| HTTP/session/CSRF/auth/Turnstile | `accounts`, tenant/auth và nhóm HTTP bị ảnh hưởng | `test_http_accounts`, `test_http_turnstile`, `test_model_connection`. |
| Giá/credit/hold/quota | `billing`, `resources`, `direct-film` nếu chạm settlement | `test_billing`, `test_http_billing`, `test_resource_limits`, test provider receipt. |
| JS/CSS/view direct-film, office, live | Nhóm UI và HTTP tương ứng; syntax check; browser smoke theo phạm vi | `tests/js/*.test.mjs`, `tests/browser/`; browser/SSE direct-film mới cần bổ sung theo U6-04. |
| DB/schema/Store init, handler chung, dependency chung hoặc shared fixture | Full bộ test đang được duy trì + migration/restore | Bao gồm thay đổi `tests/support/**` và fixture dùng chung. Không coi test-only là luôn chỉ ảnh hưởng một suite. |

`core-smoke` cho thay đổi runtime phải gồm đăng nhập/quyền tenant và kiểm tra khởi tạo/đọc dữ liệu tối thiểu. Full không đồng nghĩa gọi model trả phí: unit dùng mock, n8n E2E dùng network/volume thử riêng. Pilot provider thật là job riêng có ngân sách.

Trước khi bật dynamic cần inventory toàn bộ test cũ: test nào còn bảo vệ lịch sử/migration phải được sửa fixture; assertion của chức năng đã ngừng phải được cập nhật theo hợp đồng mới. Không dùng danh sách full đang lỗi làm baseline, không blanket skip các failure để bật tối ưu.

### 2.4. Kế hoạch máy đọc được và cách chạy

Ví dụ **đích thiết kế** cho thay đổi chỉ trong một file test direct-film, sau khi có test-runner ổn định. Không phải output của planner đã triển khai:

```json
{
  "schema": "ci-plan/v1",
  "head_sha": "<commit-dang-kiem-tra>",
  "test_base_sha": "<moc-da-xac-nhan>",
  "deploy_base_sha": "<moc-deploy-thanh-cong>",
  "policy_hash": "<sha256>",
  "mode": "auto",
  "suites": ["ci-plan", "direct-film"],
  "test_groups": [
    {"id": "python-1", "modules": ["test_direct_film_foundation"], "network": "none"}
  ],
  "images": [
    {"id": "test-runner", "action": "reuse", "input_hash": "<sha256>"},
    {"id": "app", "action": "reuse", "input_hash": "<sha256>"}
  ],
  "services_to_update": [],
  "migration_required": false,
  "deploy": false,
  "reasons": ["Chi thay test, runtime input khong doi"],
  "ai": {"used": false, "fallback": "rules"}
}
```

Validator kiểm schema, SHA, hash policy, danh sách suite/service/image, đủ suite bắt buộc và lý do của mỗi quyết định skip. Executor lấy module từ catalog và gọi subprocess bằng argv; không ghép comment/JSON của AI thành shell. Nếu plan sai hoặc thay đổi giữa chừng thì dừng, không deploy bằng plan cũ.

Jenkins tạo các nhóm `parallel` từ catalog đã kiểm, ghi kết quả theo nhóm, có timeout và thu báo cáo cả khi failure. Khởi đầu tối đa hai nhóm nhẹ; n8n/FFmpeg/Whisper chạy theo hạn mức CPU/RAM riêng. Sau khi đo thời lượng mới chia nhóm bằng lịch sử thời gian, tránh dồn các suite nặng lên cùng agent. Không chạy test trên DB/volume production.

Để tái dùng test-runner image, tách dependency/toolchain khỏi app source: mount checkout đúng SHA ở chế độ chỉ đọc, đặt `PYTHONPATH` trỏ tới checkout trước source đóng gói cũ, dùng thư mục tạm ghi dữ liệu. Nếu chưa tách runner thì fingerprint của test image vẫn phải chứa code/test được `COPY` vào image; không tái dùng image chứa test cũ cho commit mới.

Lưu `ci-plan.json`, phiên bản policy, module đã chạy, thời gian, log/JUnit và image ID/digest làm artifact. Nếu dùng JUnit cần bổ sung exporter Python và xác nhận plugin Jenkins tương ứng; `unittest` hiện tại chưa tự sinh XML. Chưa có exporter thì lưu text + exit code rõ ràng, không giả định plugin đã cài.

## 3. Tái dùng Docker và cập nhật đúng service

### 3.1. Tách ba quyết định

1. **Build image:** input của recipe có đổi và có artifact hợp lệ để tái dùng không?
2. **Cập nhật container:** image hoặc cấu hình runtime của service có đổi không?
3. **Health/smoke:** service tái dùng có đang chạy tốt và còn tương thích với phần mới không?

Không build lại không có nghĩa bỏ kiểm tra sức khỏe. Service không đổi nhưng đang dừng/hỏng phải có nhánh phục hồi. Image cache bị dọn thì build lại và kiểm chứng; không chỉ tin một tag cũ vẫn tồn tại.

### 3.2. Fingerprint và manifest

- `image_input_hash` gồm Dockerfile/target, `.dockerignore`, toàn bộ input thực tế của `COPY/ADD`, build arg không bí mật, platform, base image digest và dependency lock. Dùng image ID bất biến trên host hoặc registry digest; tag theo số build chỉ là nhãn tham chiếu.
- Image app hiện gồm toàn bộ `ai_neo` và hai script export/archive. Whisper hiện cũng gồm toàn bộ `ai_neo`; sửa app có thể buộc rebuild Whisper nếu profile được bật. Muốn thu nhỏ phạm vi phải tách build context/target và kiểm dependency thực tế trước.
- Recipe hiện dùng dependency range và một số image/tag chưa khóa digest. Cần lock dependency, pin base/toolchain, có job cập nhật có kiểm soát để fingerprint phản ánh đúng đầu vào. Không coi một hash Git là đầy đủ cho mọi phụ thuộc ngoài Git.
- `service_config_hash` gồm image ID, command, user, port, volume/bind config, dependency/profile và môi trường đã resolve. Không archive raw Compose config có secret. Phần bí mật dùng version định danh hoặc HMAC tính trong bước trusted có khóa bảo vệ; không xuất giá trị, không gửi sang AI, không dùng hash thường của secret yếu làm artifact.
- Manifest phát hành lưu SHA đang deploy, SHA gốc build image tái dùng, input hash, image ID/digest và hash cấu hình từng service, schema/migration version, kết quả test/smoke, manifest trước đó. Reuse chỉ khi source input của HEAD khớp artifact đã kiểm; không đổi nhãn để biến image của code cũ thành code mới.
- Sửa `deploy-local.sh` để nhận manifest/image reference đã chọn. Hiện script luôn xuất `NEO_IMAGE=ai-neo:ci-$BUILD_NUMBER`, `.deploy.env` luôn chọn Whisper theo build number; nếu giữ nguyên hai chỗ này thì stage skip build sẽ thiếu image hoặc vẫn đổi container vô ích.

Docker hỗ trợ cache layer và cache mount; sắp dependency ổn định trước phần source thay đổi thường xuyên. Cache build giúp giảm thời gian tạo artifact, còn lựa chọn có cần build/deploy là trách nhiệm planner. [Tối ưu cache Docker](https://docs.docker.com/build/cache/optimize/), [quy tắc invalidation](https://docs.docker.com/build/cache/invalidation/).

### 3.3. Ma trận quyết định cho repo này

| Thay đổi | Image | Container/deploy |
| --- | --- | --- |
| Chỉ tài liệu không là runtime input | Không build app/Whisper | Không deploy/restart; chỉ ghi receipt kiểm tài liệu. |
| Chỉ test | Tái dùng runner theo toolchain hash; test source lấy từ HEAD | Không deploy production. |
| File trong `ai_neo` với cách đóng gói hiện tại | Build app; build Whisper nếu đang dùng và input của nó đổi | Cả năm service dùng chung app image phải theo artifact mới; không để worker cũ chỉ vì sửa ở thư mục web. n8n/Ollama không đổi thì giữ nguyên. |
| Chỉ script deploy hoặc Compose | Chọn test CI; không nhất thiết build app | So cấu hình resolve từng service. Restart service có cấu hình đổi; thay môi trường/mount/schema phải kiểm tác động liên service. |
| Recipe/dependency Whisper | Build Whisper theo hash; kiểm import/schema tương thích | Chỉ cập nhật Whisper nếu app artifact/config không đổi. |
| Recipe/dependency app hoặc dữ liệu/schema dùng chung | Build theo dependency, kiểm toàn bộ phạm vi liên quan | Có thể cần tất cả app service và migration barrier. |
| n8n image/cấu hình/credential liên quan | Test n8n/ISO, backup và đối soát run trước cập nhật | Chỉ cập nhật n8n khi có thay đổi thực và kế hoạch tương thích; không theo mỗi push app. |
| Ollama hoặc model local | Pin image/model, kiểm tài nguyên và model đã có | Không chạy `ollama-init pull` mỗi release; chỉ chạy khi model cần thay/thiếu. Không lấy tag `latest` làm bằng chứng “không đổi”. |

Compose có thể tạo lại container khi image/config thay đổi. Với danh sách service đã chọn, dùng `up -d --no-build --no-deps --wait` khi dependency đã sẵn sàng; service chưa đổi không cần đưa vào lệnh cập nhật. Không dùng `--no-recreate` cho mọi service vì nó cũng ngăn áp dụng thay đổi thật. Không dùng `down` hoặc ép tạo lại cả stack làm mặc định tối ưu. [Docker Compose up](https://docs.docker.com/reference/cli/docker/compose/up/).

Giai đoạn đầu chỉ tái dùng artifact và giữ nguyên data service không đổi. Tách image cho từng loại worker là giai đoạn sau, phải có contract tương thích và đầy đủ shared input; chưa hứa chỉ restart web với layout hiện tại.

### 3.4. Migration, khóa deploy và rollback

- Chỉ một deployment thay production tại một thời điểm. Giữ cơ chế tuần tự hiện tại hoặc bổ sung deployment lock; không abort một build đang migrate chỉ vì có push mới. Build đã bị head mới thay thế thì không bắt đầu deploy nữa.
- So lại manifest/config thực tế bên trong khóa trước khi áp dụng. Quyết định có secret runtime chỉ hoàn tất ở trusted stage, không cấp secret cho job PR để lập plan.
- Schema hiện được khởi tạo/mở rộng ở nhiều mixin khi tạo `Store` và vault; chưa thể suy ra migration chỉ từ `database.py`. Cần catalog/schema version rõ ràng. Trước khi có nó, thay đổi có thể ảnh hưởng dữ liệu phải dùng đường migration bảo thủ hiện tại, không tùy tiện skip.
- Khi cần migrate: dừng nhận việc mới, xử lý các lượt đang chạy theo chính sách, backup nhất quán rồi dừng **mọi writer liên quan**, kể cả Whisper nếu bật; migrate một lần trước khi mở lại worker. Thay đổi docs/test không vào nhánh này.
- Rollback dùng manifest trước, gồm cả các service đã tái dùng. Chỉ rollback app tự động khi tương thích schema; không tự khôi phục DB cũ đè lên dữ liệu mới hoặc xóa volume để chữa lỗi.
- Ghi `last_deployed_sha` chỉ sau health và smoke đúng flow. Một container `running` hoặc trang health trả 200 chưa chứng minh workflow, callback và dữ liệu đã đúng.

## 4. Vai trò AI trong CI/CD

AI là phần **tùy chọn, mặc định tắt**. Luật chọn test và fingerprint Docker đủ để triển khai MVP và đo lợi ích trước. Chỉ bật AI khi vùng thay đổi mới/khó phân loại hoặc cần giải thích lỗi liên module; docs-only đơn giản không cần một lượt model.

Đầu vào AI: diff giới hạn và đã loại secret, danh sách file, dependency/suite catalog, thời lượng và lỗi test đã làm sạch. Không gửi `.env`, DB, token, nội dung khách hàng, cấu hình production đầy đủ hay log có credential. Nếu chính sách không cho gửi source ra ngoài, dùng model được phép trong môi trường CI riêng hoặc tắt tính năng.

Đầu ra JSON chỉ gồm `additional_suites`, `risk_notes`, `reason` và độ tin cậy. ID phải nằm trong catalog. Công thức executor dùng:

```text
tests_to_run = required_by_rules ∪ requested_by_comments ∪ accepted_ai_additions
```

AI không được xóa suite bắt buộc, viết lệnh chạy, cấp quyền deploy, đổi migration, bỏ smoke hoặc tự gọi credential/provider. Timeout/schema sai/model lỗi thì dùng luật; thiếu dependency vẫn phải full. Nhận xét AI không được dùng làm bằng chứng một test đã pass.

Đặt timeout, trần input/output, số lượt và ngân sách mỗi build; ghi latency/chi phí và tác động tới số test. Không để CI tranh tài nguyên không giới hạn với Ollama/worker production. Ban đầu chạy chế độ quan sát: AI chỉ ghi đề xuất, so với kế hoạch luật và kết quả full trước khi cho phép tự thêm suite.

## 5. File dự kiến khi được triển khai

Các file dưới đây **chưa được tạo trong lượt tài liệu**:

```text
.ci/policy.json                 Catalog suite, mapping, dependency và cổng bắt buộc
.ci/services.json               Input image/service, schema và tương thích
scripts/ci_plan.py             Git diff + trailer + policy -> ci-plan.json
scripts/ci_run_tests.py        Chạy module đã kiểm, timing và báo cáo
scripts/ci_image_plan.py       Fingerprint và xác minh artifact tái dùng
scripts/ci_ai_advisor.py       Advisor tùy chọn, JSON có giới hạn
tests/test_ci_plan.py          Unit/fixture cho lựa chọn và fallback
tests/test_ci_images.py        Image/config hash và dependency service
tests/test_ci_deploy_plan.py   Migration, rollback, stale head và manifest
```

Jenkinsfile và `deploy-local.sh` cần tích hợp plan thay cho image name/danh sách test hard-code. Có thể tách script nhỏ hơn khi triển khai; các hợp đồng và hành vi dưới đây là phần bắt buộc, tên file chỉ là đề xuất.

## 6. Lộ trình và nghiệm thu CI/CD động

| Giai đoạn | Công việc | Cổng nghiệm thu |
| --- | --- | --- |
| CI-0 · Nền test đúng | Hoàn tất sửa #87, inventory test lịch sử/hiện hành, chạy lại Linux và ghi baseline thời gian/tài nguyên. | Gate Linux xanh; biết suite nào đang được duy trì và lý do test cũ chuyển hợp đồng. Không dùng mock fixture lịch sử để kiểm hợp đồng production hiện tại. |
| CI-1 · Planner quan sát | Parser trailer, diff có baseline, catalog/dependency, plan schema, report lý do. Vẫn chạy gate cũ. | Test docs/code/test-only, nhiều commit, failed build, thiếu base, rename/delete, marker sai, shared fixture, unknown file, untrusted comment và stale head. So plan với full cho tới khi đủ dữ liệu. |
| CI-2 · Chọn suite | Executor chỉ chạy suite trong plan, có core bắt buộc và full fallback; chia nhóm theo tài nguyên. | Cài lỗi có chủ đích ở nhiều module chứng minh chọn đủ test. Lỗi từng nhóm đều chặn deploy; có thể tái lập bằng SHA/plan. Full định kỳ chạy môi trường cô lập, không gọi model trả phí. |
| CI-3 · Tái dùng Docker | Lock dependency, fingerprint, manifest, runner độc lập source; sửa image reference của deploy script. | Docs/test-only không build/restart production. Cache bị xóa, base/config/secret version đổi, service dừng/hỏng đều được xử lý; không tái dùng artifact sai source. |
| CI-4 · Deploy có phạm vi | Chọn service, migration barrier, kiểm stale head, health/smoke và rollback theo manifest. | Service không đổi giữ container ID khi vẫn healthy. Service đổi nhận đúng artifact/config. Migrate bao đủ writer; rollback và backup/restore được thử trên dữ liệu fixture. |
| CI-5 · AI quan sát rồi bổ sung | Bật advisor có budget, audit và fallback; chỉ thêm suite sau thời gian so sánh. | Test model timeout, JSON sai, gợi ý suite lạ, prompt injection, secret trong log và yêu cầu bỏ test. Tắt AI vẫn tạo được plan hợp lệ và chạy CI bình thường. |

Theo dõi thời gian từng stage, tổng thời gian từ push tới kết quả, cache hit, số suite được chọn, số container thực sự đổi, tài nguyên đỉnh và số lỗi bị full suite phát hiện mà plan bỏ sót. Đặt mục tiêu giảm thời gian sau baseline; chưa có số đo thì không hứa một tỷ lệ tăng tốc.

**Thứ tự ưu tiên CI:** xác nhận CI-0 trên Jenkins; triển khai CI-1–CI-3 theo từng bước và đo thời gian thực tế trước khi mở CI-4/CI-5. Các việc ISO, n8n custom và direct-film tiếp tục theo [Update 7](update7.md).
