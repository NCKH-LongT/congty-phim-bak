# Update 4 — Sản xuất phim trực tiếp bằng model, n8n và kho riêng từng workflow

> Cập nhật tiếp theo: [update6.md](update6.md) ghi rõ chế độ trưởng phòng duyệt tự động, sửa phiếu model bước 06, SSE cho direct-film và trạng thái tháo AI Film MCP khỏi đường chạy. Checklist lịch sử bên dưới được giữ để đối chiếu; xem update6.md cho trạng thái mới nhất.

Ngày lập: 19/11/2026. Đây là yêu cầu triển khai tiếp theo cho AI NEO. `update2.md` và `update3.md` mô tả nền tảng ISO/n8n hiện có; các phần Film Studio/AI Film trong hai tài liệu đó được thay thế bởi thiết kế bên dưới khi luồng mới hoàn tất.

## 1. Quyết định sản phẩm

- Không dùng `ai-film.tiemnet.fun`, Film Studio MCP, dự án/asset/review của AI Film hoặc đồng bộ `film_sync` trong **quy trình sản xuất mới**. AI NEO kết nối trực tiếp tới model văn bản, ảnh, video và Lyria do admin cấu hình. Worker local dùng FFmpeg và Whisper để hậu kỳ.
- Liêm ISO vẫn quản lý bản nháp, duyệt, phát hành và rollback workflow. n8n quyết định bước nào được mở. Backend xác thực callback, giao việc cho 11 nhân viên theo vị trí, gọi model, quản lý media, kiểm duyệt và lưu biên nhận.
- Mỗi workflow n8n đã phát hành có kho nghiệp vụ riêng. Không ghi brief, prompt, kết quả, phiếu việc, trạng thái run, biên nhận, subtitle, nhạc, ảnh hoặc video vào `ai-neo.sqlite3` dùng chung. Database chung chỉ còn tài khoản, công ty, danh mục nhân sự/model, quyền, ví/sổ cái cấp tài khoản và chỉ mục `company_id → workflow/revision → đường dẫn kho`; không chứa nội dung tác phẩm. Báo cáo tổng hợp đọc từ kho riêng qua API có phân quyền.
- Một revision ISO đang phát hành tương ứng một workflow n8n và một kho revision riêng. Run ghim revision từ lúc tạo đến lúc hoàn tất; thay revision không chuyển dữ liệu của run đang chạy. Không đặt nội dung media vào n8n execution data; n8n nhận ID, trạng thái và tham chiếu có xác thực. Database nội bộ của n8n vẫn quản lý graph/credential/execution metadata; nếu yêu cầu cả database nội bộ n8n tách tuyệt đối theo workflow, cần một n8n instance riêng cho mỗi workflow và thiết kế lại Compose.
- Chỉ admin vào editor n8n. Chủ công ty làm việc qua Phòng ISO và các màn hình duyệt AI NEO. Agent không được tự xác nhận duyệt, tăng ngân sách hoặc gọi model có phí ngoài chính sách đã chốt.

## 2. Tình trạng phim đang chạy và bản sửa khẩn

Ảnh chụp production khi kiểm tra ngày 19/11/2026: kế hoạch **“Cuộc đời thái giám Toàn”** đã ghim revision n8n `751ca3e3-f2bc-4e2c-88ad-ad6d16870b34`; 5/11 bước xong, Sơn ở `waiting_tool`, 5 bước sau còn chặn. Hai lần model văn bản của Sơn soạn catalog có `source_quote` diễn giải lại đầu vào nên bị validator từ chối. Chưa gửi yêu cầu ảnh cho Sơn. Sự kiện `step.done` của Vy còn chờ vì draft n8n trong editor đổi layout, bỏ tham số Webhook `responseData` và thêm thiết lập `binaryMode`, dù bản **đã phát hành** vẫn khớp hash. Không kết luận phim đã hoàn tất chỉ từ việc runner là `n8n`.

Kiểm kê read-only ngày 20/11/2026 qua Liêm AI Maker: dự án nguồn `cmwnk8i2k008bru24hvyggxym` có **7 asset đã duyệt** (Toàn, đứa trẻ, 4 bối cảnh, chén trà), mỗi asset có version ID và SHA-256. Endpoint media đòi đăng nhập (HTTP 401 khi đọc ẩn danh), nên hiện chỉ có metadata, chưa chép file thật vào kho mới. Synopsis yêu cầu khung dọc 9:16 nhưng metadata dự án lại ghi 16:9; khi chuyển phim phải chọn 9:16 theo yêu cầu phim và kiểm lại từng ảnh trước khi dựng. Đường FFmpeg mới đã chạy thử master 720×1280 trong container.

- [x] Sửa đường gửi sự kiện: kiểm hash và version của **published graph**; draft chưa publish không làm dừng run hiện có. Luồng duyệt/publish vẫn đối chiếu draft và chặn graph thực thi ngoài catalog. Có kiểm thử hồi quy. Jenkins #78 triển khai thành công; sự kiện Vy `step.done` đã chuyển `pending → delivered`, n8n execution `17` có biên nhận `ok: true`.
- [x] Thay cách Sơn dẫn nguồn: model chọn `source_quote_id` từ các dòng nguyên văn đã duyệt; backend tự điền `source_quote` thật, kiểm đúng `source_job_id`. Validator cũ vẫn từ chối trích dẫn bịa. Có kiểm thử. Đây là sửa cho đường Film Studio cũ trong lúc chuyển đổi, **không** phải kiến trúc sản xuất mục tiêu.
- [ ] Không tự gọi lại model của Sơn hoặc phát lại media khi chưa có đường hồi phục được đối chiếu. Đóng băng run cũ dùng Film Studio, giữ biên nhận/lịch sử để xuất và dựng lại bằng pipeline trực tiếp khi sẵn sàng. Giữ chi phí hai lượt văn bản đã phát sinh; không tính phí ảnh khi chưa gửi ảnh. Sau triển khai, công việc Sơn vẫn `waiting_tool` vì trích dẫn cũ không nguyên văn; 5 bước sau còn `blocked`.

## 3. Workflow 6 phòng, 11 vị trí

| Vị trí | Đầu vào | Đầu ra và điều kiện bàn giao |
| --- | --- | --- |
| An · brief | Yêu cầu chủ công ty | Brief, phong cách, phạm vi, ngân sách; chủ xác nhận nếu thiếu quyết định. |
| Minh · story | Brief | Cốt truyện, nhân vật, địa điểm, đạo cụ có nguồn từ brief. |
| Linh · episode | Story | Kịch bản theo tập/cảnh, thoại nguyên văn, người nói và nhịp dự kiến. |
| Khôi · shots | Episode | Shot list, thời lượng, góc máy, continuity và liên kết scene/shot. |
| Vy · characters | Story | Ảnh nhân vật và biến thể bằng model ảnh trực tiếp; mỗi asset có prompt/model/seed/hash, duyệt trước khi dùng. |
| Sơn · environment | Story | Ảnh bối cảnh/đạo cụ trực tiếp; mỗi mục chọn nguồn đã duyệt bằng ID, không chép lại trích dẫn tự do. |
| Mai · package | Shots + ảnh Vy/Sơn | Prompt quay, bảng ánh xạ asset theo từng shot, gói tham chiếu và cổng chủ duyệt. |
| Hải · takes | Gói Mai đã duyệt | Clip video cho từng shot từ model video đã cấu hình; lưu job provider, thời lượng, chi phí và phiên bản. |
| Thảo · edit | Clip Hải + script | Timeline, cắt/ghép shot, trích âm thanh, Whisper local lấy mốc lời, đối chiếu thoại script, SRT/VTT theo từng shot và bản tổng. |
| Nam · music | Timeline/cue theo phân đoạn | Lyria tạo nhạc nền nhạc cụ theo phân đoạn; lưu file âm thanh và mix plan, duyệt đoạn bị chặn hay lệch phong cách. |
| Quân · master | Timeline + subtitle + nhạc | FFmpeg nối shot, crossfade khi được chỉ định, duck nhạc dưới thoại, chuẩn hóa âm, mux subtitle hoặc burn-in theo lựa chọn, QC file cuối và bàn giao MP4 + SRT/VTT. |

Các nhánh ảnh Vy/Sơn và kịch bản tập/shot chạy song song khi đủ đầu vào. Mai chỉ nhận việc khi `shots`, `characters` và `environment` có kết quả **đã duyệt**. Hải chỉ mở sau cổng duyệt gói Mai. n8n giữ quyết định mở bước; backend kiểm lại điều kiện bất biến và chống lặp `command_id` trước khi giao.

## 4. Adapter model và media

1. **Model theo công việc:** admin khai báo endpoint, modality, khả năng input ảnh/video, giá và hạn mức; chủ công ty gán model cho phòng. Không giả định mọi model ảnh hỗ trợ ảnh tham chiếu hay mọi model video tạo clip có âm thanh. Adapter kiểm khả năng thực tế trước khi tính phí. Prompt và phản hồi được lưu vào kho workflow, secret/API key chỉ ở kho secret server.
2. **Ảnh và bối cảnh:** dùng model ảnh trực tiếp, tải PNG thật về kho revision, kiểm định kích thước/MIME/hash, lưu tham chiếu bất biến. Không gọi Film Studio để tạo catalog, upload, duyệt ảnh hay lấy prompt. Giữ phê duyệt người dùng trong AI NEO.
3. **Video:** adapter riêng cho model video đã được chọn, yêu cầu tham chiếu asset đúng phiên bản, lưu `provider_job_id`, polling/callback và file MP4. Không gửi lại yêu cầu tốn phí khi kết quả chưa rõ; đối soát biên nhận trước. Nếu model thiếu khả năng tham chiếu cần thiết, dừng tại `waiting_model`/`waiting_input` và hiển thị lựa chọn.
4. **Whisper local:** tách audio từ clip bằng FFmpeg, chạy Whisper trong container/worker riêng với giới hạn CPU/RAM/concurrency và cache model. Whisper cung cấp mốc thời gian nghe được. Script cung cấp thoại chuẩn để đối chiếu/căn chỉnh, không biến lời chưa xuất hiện trong audio thành bản chép lời. Nếu clip không có tiếng nói mà chủ muốn phụ đề kể chuyện, tạo track chữ từ script theo shot timing và gắn nhãn nguồn `script_caption`, chờ duyệt. Lưu SRT/VTT và bản sửa của người duyệt.
5. **Lyria:** adapter nhạc nền theo cue của từng phân đoạn, mặc định yêu cầu nhạc cụ không lời để tránh chồng thoại. Chọn model/độ dài theo khả năng tài khoản đang có, lưu request ID, âm thanh gốc và biên nhận. Kiểm quyền dùng, bộ lọc nhà cung cấp, ngân sách và khoảng lặng/chuyển cảnh. Không tự mô phỏng nhạc được tạo nếu API chưa trả file. Lyria 3 Clip và Pro có giới hạn thời lượng khác nhau; đoạn dài hơn phải chia cue hoặc ghép có kiểm soát.
6. **Dựng cuối:** FFmpeg tạo preview và master từ asset đã duyệt; concat/scale/fps/audio sample rate phải thống nhất. Kiểm thời lượng, track âm thanh, đồng bộ lời, phụ đề, loudness, clip đầu/cuối và file có thể phát. Bản master lưu kèm manifest tái dựng và hash.

Tham chiếu kỹ thuật chính thức: [Whisper local và xuất SRT](https://github.com/openai/whisper) · [Google Cloud Lyria API](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/music/generate-music) · [khả năng Lyria](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/music/overview) · [FFmpeg filters](https://ffmpeg.org/ffmpeg-filters.html).

## 5. Kho riêng cho từng workflow n8n

Định dạng đề xuất cho một revision được phát hành:

```text
/data/workflows/<company_uuid>/<revision_uuid>/
  workflow.sqlite3          # run, task, event, receipt, review, budget, artifact index
  manifest.json             # schema version, n8n workflow ID, checksum; không chứa secret
  runs/<run_uuid>/
    brief/  script/  shots/  images/  takes/  audio/  subtitles/  exports/
```

- Tạo kho bằng giao dịch `prepare → initialize → verify → activate`; registry chung chỉ thêm đường dẫn sau khi kiểm schema và quyền file. Không cho người dùng nhập đường dẫn. Quyền truy cập kiểm `company_id`/workflow/revision/run ở service API; không phục vụ trực tiếp thư mục qua web, không dùng đường dẫn trong input model. File lớn nằm trên volume/filesystem, SQLite riêng giữ metadata và hash, không chứa BLOB media.
- Mỗi request n8n mang `company_id`, `revision_id`, `run_id`, `event_id` và credential riêng; backend định tuyến đến đúng `workflow.sqlite3`. Giữ inbox/outbox/idempotency key tại kho này. Khi đổi người, chỉ cập nhật assignment ở registry nhân sự, phát `assignment.changed` tới run có bước đang chờ.
- Sao lưu/khôi phục theo workflow: SQLite backup nhất quán + manifest + toàn bộ asset, kiểm hash trước khi restore. Có thể xuất/import một workflow mà không phải sao lưu mọi công ty. Mã hóa secret bên ngoài kho workflow. Dọn bản nháp và media rác theo chính sách, không xóa kết quả có biên nhận hoặc run còn mở.
- Tài khoản và ví vẫn thuộc phạm vi người dùng; đặt hold/charge trong sổ cái tài khoản với khóa `(revision_id, run_id, step_key, attempt)` và lưu bản sao biên nhận vào workflow DB. Reconcile hai phía khi crash; không ghi khoản phí media thiếu biên nhận.
- n8n tiếp tục có database hệ thống riêng cho graph/credential và metadata execution. Cấu hình giảm lưu payload execution nhạy cảm và chính sách retention; dữ liệu nghiệp vụ đầy đủ chỉ ở kho revision AI NEO.

## 6. Chuyển đổi và xóa AI Film

- Đặt cờ `film_provider=direct` trên revision mới; đóng băng run cũ đang ghim revision Film Studio, giữ lịch sử và biên nhận để đối soát, không phát sinh lệnh AI Film mới. Trên UI, hiển thị rõ run cũ đang chờ chuyển đổi và nguồn sản xuất. Sau khi có pipeline trực tiếp và preview đạt, đặt mặc định **direct** cho mọi workflow phim mới và chặn tạo kết nối AI Film mới.
- Xuất/sao lưu lịch sử Film Studio hiện có trước khi xóa. Chuyển những asset người dùng muốn giữ sang kho workflow riêng bằng file thật, hash và nguồn; không chỉ chép URL/token. Không xóa database tổng hoặc Film Studio bên ngoài theo mặc định. Không cho job mới dùng `FILM_MCP_URL`, OAuth Film Studio, `film_sync` queue hoặc các nút UI gọi `film_*`.
- Sau khi chứng minh không còn run cần legacy adapter: gỡ `ai_neo/film_mcp`, `ai_neo/film_sync`, route/view Film Studio, cấu hình `FILM_MCP_URL`, schema/secret liên quan và test tương ứng; cập nhật README, Compose, tài liệu, migration. Giữ migration đọc lịch sử tối thiểu hoặc bản export nếu cần. `ai_neo/film_studio.py` là mẫu phòng/nhân sự nội bộ; chỉ xóa những phần tích hợp **dịch vụ** Film Studio, không xóa cấu trúc 6 phòng.

## 7. Checklist triển khai

Trạng thái source ngày 20/11/2026: các mục có kiểm thử fixture bên dưới chưa đồng nghĩa đã chạy model có phí hoặc đã deploy production.

- [x] Sửa bug đối chiếu bản n8n đã phát hành và thêm kiểm thử draft chưa publish.
- [x] Thêm `source_quote_id` chọn dòng đã duyệt cho Sơn, giữ chặn dẫn nguồn giả và thêm kiểm thử.
- [x] Triển khai hai bản sửa qua Jenkins #78, xác nhận sự kiện Vy có biên nhận n8n execution `17`.
- [ ] Đóng băng phim cũ đang chờ Sơn, chặn lệnh AI Film mới, xuất lịch sử/asset và chuyển sang pipeline trực tiếp; không tự chạy lại model Sơn qua luồng cũ.
- [ ] Thêm cấu hình/kiểm tra năng lực model ảnh, video và Lyria; mẫu prompt đầu ra có schema, giá, hold và biên nhận.
- [ ] Xây kho `workflow.sqlite3` theo revision, router API, migration dữ liệu, backup/restore/export và quyền tenant.
- [ ] Tách hoàn toàn luồng tạo phim mới khỏi `film_mcp`/`film_sync`; triển khai ảnh Vy/Sơn và clip Hải trực tiếp, cổng duyệt và chống gọi lặp.
- [ ] Thêm Whisper local, đối chiếu script, UI sửa subtitle, nhạc Lyria theo phân đoạn và FFmpeg dựng master.
- [ ] Chạy pilot 11 bước trên dữ liệu fixture qua n8n thật; kiểm hai nhánh song song, làm lại, đổi người, mất API, callback trùng, chi phí và restore một workflow riêng.
- [ ] Chuyển mặc định sang `direct`, khóa kết nối AI Film mới, xử lý run cũ và gỡ code/Compose/UI/secret AI Film sau nghiệm thu.
- [ ] Cập nhật `update2.md`, `update3.md`, README và tài liệu vận hành theo kiến trúc cuối cùng; đánh dấu từng mục bằng biên nhận/test thực tế.

### Đã hoàn thành trong source, chờ pilot/deploy

- [x] Compose khóa `FILM_MCP_ENABLED=false` cho web/worker; migration giữ lịch sử và đóng băng kế hoạch cũ, chặn route tạo lệnh AI Film. Chưa chạy migration trên database production.
- [x] Tạo kho `workflow.sqlite3` theo công ty/revision, có run, bước, event, artifact hash, request/receipt, ngân sách run và quyền đọc file qua tenant; database chung chỉ giữ registry kho. Có test cô lập giữa hai revision.
- [x] Thêm menu **Model phim video**: BytePlus Seedance, Vertex AI Veo, endpoint tùy chỉnh, Google Lyria, FFmpeg; key/giá/đơn vị và gán bước. Giá tham khảo Veo Lite $0.05/giây, Lyria 3.5 $0.08/lượt; ví dụ BytePlus Seedance 2.5 720p 16:9 không có video đầu vào khoảng $0.231/giây. BytePlus và custom vẫn cần nhập giá theo model/hợp đồng thực tế. Chưa xác minh giá tài khoản thực tế.
- [x] API key của menu phim được mã hóa bằng Fernet trong DB server và chỉ giải mã lúc gọi provider; chuyển key cũ khi có `DIRECT_FILM_KEY_ENCRYPTION_KEY`. Khóa này cần cấu hình trong secret production trước khi nhập key; backup cũ có key dạng rõ phải bảo vệ riêng.
- [x] Nối webhook revision n8n với run trực tiếp, kiểm assignment 11 bước, callback trùng và điều kiện đã duyệt; worker soạn văn bản/ảnh trực tiếp vào kho riêng. Chưa chạy pilot đầy đủ trên n8n production.
- [x] Thêm tạo shot bằng code/FFmpeg, ghép master với cue nhạc và SRT theo shot, hàng đợi Whisper local với Compose profile riêng; đã thử MP4 2 shot và phụ đề/nhạc trong container FFmpeg. Image Whisper CPU build được, model tiny tải/nạp và xử lý clip âm sine 2 giây (0 đoạn thoại); chưa thử thoại thật hoặc dữ liệu production.
- [x] Thêm exporter lịch sử Film Studio đọc DB và chép asset cục bộ có hash; giao diện chuyển kết quả văn bản/ảnh cục bộ đã duyệt vào run revision mới, không phát lại model. Chưa xuất/migrate phim “Cuộc đời thái giám Toàn” trên production; asset chỉ có trên AI Film cần tải file thật về trước.

### Còn phải làm để nghiệm thu đầy đủ

- [x] Hold/charge/release credit theo request video/nhạc/agent trong sổ cái tài khoản; cần `DIRECT_FILM_CREDITS_PER_USD` cho user thường, admin miễn credit. Trạng thái chưa rõ vẫn giữ credit và không phát lại request.
- [ ] UI quản trị đối soát thủ công lượt provider chưa rõ, giá bán theo model và kiểm thử crash giữa kho workflow với sổ cái; trần USD hiện là giới hạn chi phí provider dự trù, credit trừ theo tỷ lệ cấu hình chung.
- [ ] Khả năng tạo nhiều ảnh/clip theo shot list có đối chiếu schema, continuity, audio cue và phụ đề tổng theo từng phân đoạn; đường hiện tại tạo nhiều clip/cue trong một bước nhưng chọn ID thủ công khi ghép.
- [x] Backup/verify/restore toàn bộ kho revision gồm SQLite và media có hash qua `scripts/workflow_archive.py`; kiểm thử restore vào thư mục trống và chặn ghi đè kho đã có.
- [ ] Thử API Seedance/Veo/Lyria thật bằng key do admin nhập, kiểm request/response và giá. Kiểm Whisper thật trong container riêng; pilot n8n 11 bước, callback mất/trùng, đổi người, làm lại và khôi phục.
- [ ] Deploy migration/chốt chặn lên production, xuất phim cũ, nhập asset thật cần giữ, tạo revision n8n mới và dựng lại phim cũ có chủ duyệt. Sau khi không còn run phụ thuộc adapter cũ, gỡ code/schema/UI AI Film và sửa tài liệu cũ còn nhắc Film Studio.
