# AI NEO — Thiết kế công ty làm phim một người

## Thứ tự đọc

**Trạng thái triển khai 16/11/2026:** Source hiện có mẫu studio sáu phòng, workflow tập/shot có phiên bản và cổng duyệt bằng passcode, catalog ảnh, popup cuốn phim, timeline MP4/SRT/cue sheet, editor mặt bằng 2D dùng chung dữ liệu với 3D và ba worker tách biệt. Xem [README](../README.md) để chạy. Plugin Liêm Maker có tool `film_upload_generated_image` cho file PNG thật và mã catalog đã duyệt; source AI NEO chưa có adapter truyền file nhị phân qua OAuth. Tạo video và duyệt take ngoài vẫn chưa có contract trong source. Audio cue sheet chưa được trộn thành nhạc/thoại trong MP4. `PUBLIC_BASE_URL/mcp` là MCP AI NEO; `FILM_MCP_URL` là MCP Liêm Maker.

1. Đọc **Kiến trúc theo source Git** và **mục 7** để biết phạm vi sửa source và cách gọi MCP hiện có.
2. Tra **Phụ lục A** khi cần xem nguyên văn mô tả giao thức và các tool. Nếu cấu hình URL công khai, đối chiếu điểm trùng URL đã ghi ở mục 7.
3. Dùng **Phụ lục B** làm bối cảnh cho các ý tưởng ban đầu. Mô hình 6 phòng trong bản thiết kế là phương án ưu tiên triển khai.

[Google Doc gốc](https://docs.google.com/document/d/17RlC8Qrg7amBuS2tR8ZdBLrmrQquypaj7ks4VwmX2Cw) · [Repo AI NEO](https://github.com/NCKH-LongT/cong-ty-lam-phim-liem-studio)

---

[Tab Kiến trúc theo source Git](https://docs.google.com/document/d/17RlC8Qrg7amBuS2tR8ZdBLrmrQquypaj7ks4VwmX2Cw?tab=t.nuorg58u72ev)

## AI NEO · Studio làm phim sáu phòng

*Kiến trúc sản xuất phim, Liêm Maker MCP và văn phòng kéo thả*

Bản thiết kế theo source Git · đối chiếu contract MCP tại commit d9f8850 · 16/11/2026

Giữ web Python, SQLite, Three.js và worker hiện tại để làm pilot. Thêm một workflow phim có phiên bản theo tập và shot. Văn phòng là một giao diện của quy trình: bạn có thể kéo bàn, đổi bố trí phòng hoặc chuyển sang bảng công việc trong khi các agent đang chạy.

### 1. Repo hiện có và phần cần bổ sung

- **Văn phòng** — office.js dùng Three.js để dựng sàn, phòng, bàn ghế và nhân vật. Tọa độ phòng tính từ thứ tự phòng ban và đồ đạc dựng bằng mã. API cảnh trả phòng và nhân vật. Có thể tái sử dụng cảnh hiện tại làm mẫu mặc định rồi thêm dữ liệu layout và editor.
- **Quy trình** — store.py cấp một agent theo vai trò cho mỗi bước, đọc vị trí bước để chuyển tiếp, lưu kết quả dạng văn bản. workflow.js gửi thao tác kéo cột/thẻ tới backend và có thể thay đổi quy trình thực. Luồng nhiều chuyên gia cho cùng một shot cần lưu đầu ra có cấu trúc và phụ thuộc giữa việc.
- **Tạo ảnh và chi phí** — worker.py đã có đường gọi chat/completions và images/generations, lưu ảnh base64 và ghi usage. Tái dùng kết nối model cấp công ty, gán riêng theo agent hoặc kế thừa từ phòng. Thêm adapter khi API ảnh khác chuẩn và lưu hồ sơ phiên bản ảnh thay cho việc chỉ đưa URL vào văn bản.
- **Liêm Maker MCP** — film_mcp.py có OAuth PKCE, chọn dự án, đọc snapshot, gửi script và catalog prompt nháp. Upload ảnh thật và các khả năng dựng, xem, duyệt take trên Liêm Maker cần contract được cấp riêng. Tại commit d9f8850, AI NEO đã có MCP riêng cho yêu cầu duyệt bằng passcode và dựng MP4 nháp từ ảnh local. Xem mục 7 để triển khai dựa trên source.
- **Chạy nền** — Worker hiện gọi công việc, hoạt động NPC và xử lý Discord trong một vòng lặp. Tách hoạt động trang trí khỏi job sản xuất để gọi model NPC chậm cũng không giữ hàng đợi phim. Đồng bộ văn phòng từ trạng thái workflow thực.

[Source · README](https://github.com/NCKH-LongT/cong-ty-lam-phim-liem-studio/blob/f529b44b16b9d30571d03a1c709e37667a5f66c0/README.md)

[Source · office.js, bố trí 3D hiện tại](https://github.com/NCKH-LongT/cong-ty-lam-phim-liem-studio/blob/f529b44b16b9d30571d03a1c709e37667a5f66c0/ai_neo/static/office.js#L36-L118)

[Source · server.py, API dữ liệu cảnh](https://github.com/NCKH-LongT/cong-ty-lam-phim-liem-studio/blob/f529b44b16b9d30571d03a1c709e37667a5f66c0/ai_neo/server.py#L200-L218)

[Source · workflow.js và thao tác kéo thả](https://github.com/NCKH-LongT/cong-ty-lam-phim-liem-studio/blob/f529b44b16b9d30571d03a1c709e37667a5f66c0/ai_neo/static/workflow.js)

[Source · store.py, gán agent và chuyển bước](https://github.com/NCKH-LongT/cong-ty-lam-phim-liem-studio/blob/f529b44b16b9d30571d03a1c709e37667a5f66c0/ai_neo/store.py#L562-L756)

[Source · worker.py, gọi model và ảnh](https://github.com/NCKH-LongT/cong-ty-lam-phim-liem-studio/blob/f529b44b16b9d30571d03a1c709e37667a5f66c0/ai_neo/worker.py#L101-L163)

[Source · film_mcp.py, gửi bản nháp](https://github.com/NCKH-LongT/cong-ty-lam-phim-liem-studio/blob/f529b44b16b9d30571d03a1c709e37667a5f66c0/ai_neo/film_mcp.py#L168-L234)

### 2. Sáu phòng và đường bàn giao

#### Phòng Trao đổi với user

Một agent Nhà sản xuất nói chuyện với user bằng chat. Thu thập thể loại, khán giả, số tập, thời lượng, khung hình, ngôn ngữ, deadline, ảnh sẵn có và chất lượng mong muốn. Chốt phạm vi qua bản đề xuất có thể sửa trước khi đưa xuống các phòng.

Tách bảng dự toán thành ba phần. Token cho nghiên cứu và kịch bản, lượt tạo ảnh/video hoặc credit theo nhà cung cấp, và thời gian dự kiến gồm hàng chờ và thời gian duyệt. Hiển thị khoảng chi phí, giả định số take mỗi shot, khoản dự phòng, thực chi và phần còn lại. Giá hoặc usage chưa có được ghi là chưa xác định. Khi kế hoạch vượt trần, cần user duyệt phần phát sinh.

#### Phòng Kịch bản

Trưởng nhóm lập outline từng tập, danh sách cảnh và nhịp truyện, khóa thông tin nhân vật/bối cảnh dùng chung rồi mở các phiếu chuyên môn cho từng shot. Phòng có thể gửi phiếu yêu cầu ảnh ngay khi hình dung nhân vật và địa điểm đủ rõ. Các chuyên gia ghi kết quả vào trường được giao trên cùng một shot.

Shot lead chịu trách nhiệm tổng hợp, đối chiếu thời lượng và xuất prompt theo model dựng video. Khi user yêu cầu sửa riêng lời thoại hoặc camera, tạo bản shot mới và chỉ chạy lại các phần bị ảnh hưởng cùng bước tổng hợp.

#### Phòng Vẽ ảnh

Nhận phiếu ảnh từ Kịch bản, kiểm tra asset sẵn có rồi mới gọi API ảnh đã cấu hình. Ghi mã asset, phiên bản, tỷ lệ, ảnh nguồn, prompt, nhà cung cấp, lượt thử, chi phí và trạng thái. Bàn giao ảnh nhân vật, đạo cụ, bối cảnh và first/last frame theo tham chiếu của shot. Cố định phiên bản và giữ bản media trong kho có kiểm soát quyền để tránh phụ thuộc link kết quả hết hạn.

#### Phòng Kỹ thuật

Lấy đúng bản kịch bản, shot prompt và manifest ảnh đã chốt trong AI NEO. Gửi kịch bản và catalog nháp bằng các lệnh hiện có. Đồng bộ tệp ảnh thật theo schema upload được Liêm Maker công bố, gồm bước chờ mã catalog được duyệt nếu upload cần mã. Lưu ID dự án, tập, shot, asset, phiên bản và mã phản hồi ngoài hệ thống. User duyệt trên web Liêm Maker; phòng Quay chỉ mở các shot có đúng bản script và asset bắt buộc đã được xác nhận duyệt.

#### Phòng Quay

Mở popup cuốn phim theo nguồn take. Với MVP AI NEO, lấy preview MP4 nháp từ ảnh local và tạo yêu cầu duyệt take trên AI NEO. Khi triển khai nhánh Liêm Maker, đọc shot đã duyệt, gửi lệnh dựng qua adapter đã xác nhận, ghi job ID ngoài và theo dõi các take. Mỗi take hiển thị nguồn, trạng thái, preview và thông tin thời lượng nếu đã có.

Khi tạo yêu cầu nội bộ, popup hiển thị Chờ bạn xác nhận và đưa approval_url. Chủ studio đăng nhập, nhập passcode trên trang AI NEO rồi quyết định. UI tải lại trạng thái take sau đó. Với take Liêm Maker, dùng trạng thái và luồng duyệt do adapter ngoài xác nhận. Nếu đổi take đã duyệt, tạo bản timeline mới hoặc đánh dấu bản dựng cần duyệt lại.

#### Phòng Hậu kỳ

Nhận danh sách take đã duyệt, dựng timeline theo thứ tự shot, điểm cắt và độ dài thật. Tạo phụ đề từ lời thoại dự kiến rồi đối chiếu audio thực tế, ưu tiên mốc thoại trong bản dựng. Chọn nhạc có quyền sử dụng theo từng đoạn cảm xúc, cắt ghép theo hành động, điểm chuyển cảnh và thoại. Chạy render MP4 ở worker media rồi đưa bản duyệt cuối cho chủ studio.

### 3. Cách chia người trong phòng Kịch bản

- **Bối cảnh** — Ghi thời gian, địa điểm, ánh sáng, vật thể, không gian di chuyển và phiên bản ảnh bối cảnh cần dùng.
- **Nhân vật** — Chọn cast, trang phục, biểu cảm, động tác, phụ kiện và trạng thái nối shot trước/sau. Tham chiếu asset theo ID và phiên bản.
- **Lời thoại và lời dẫn** — Soạn câu thoại, người nói, ngôn ngữ, nhịp, phát âm và thời lượng đọc. Có thể đánh dấu câu nào dựng cùng video, câu nào lồng hậu kỳ.
- **Góc quay** — Chọn cỡ cảnh, ống kính hoặc góc nhìn cần thiết, chuyển động máy, hướng màn hình, blocking và frame đầu/cuối.
- **Âm thanh và hiệu ứng** — Đặt tiếng nền, hiệu ứng, khoảng lặng và nhấn kịch tính. Ghi cue trực tiếp theo giây tương đối của shot và phân loại audio gốc/TTS/SFX hậu kỳ.
- **Shot lead** — Chốt hành động chính, đối chiếu continuity, giới hạn prompt, số tham chiếu và khả năng audio của model. Ghép thành prompt theo adapter, lưu bản mô tả gốc và bản prompt được gửi.

Mỗi shot giữ shot_id, episode_id, revision, target_duration, aspect_ratio, scene, cast, camera, dialogue, narration, sound_cues, reference_asset_versions, start_frame, end_frame và prompt_variants. Sau khi có take, ghi actual_duration riêng. Tổng hợp prompt từ bản shot bằng bộ xuất được cấu hình theo model để đổi Seedance/Kling mà giữ nội dung nguồn.

Ví dụ E02-S03, dự kiến 6 giây. Bối cảnh chốt ảnh Dock@v3 và ánh bình minh; nhân vật giữ áo khoác ướt; máy quay tiến từ trung cảnh; lời dẫn bắt đầu ở 0,8 giây; hiệu ứng dây căng tại 2,5 giây. Nếu take thực dài 5,4 giây, Hậu kỳ canh lại cue trên timeline sau khi xem take.

### 4. Cổng duyệt, video và hậu kỳ

1. Chủ studio chốt brief và trần chi phí ở AI NEO. Agent mới mở các tác vụ có phí theo chính sách đã chọn.
2. Phòng Kỹ thuật gửi bản nháp. User duyệt script và ảnh trên web Liêm Maker. Chỉ phiên bản được xác nhận duyệt mới là đầu vào của lệnh quay. Khi sửa script sau duyệt, các shot bị ảnh hưởng cần dùng phiên bản mới được duyệt.
3. User mở cuốn phim, xem đúng take và yêu cầu duyệt theo nguồn. Take AI NEO xác nhận bằng passcode tại AI NEO. Take Liêm Maker chỉ chuyển sang trạng thái đã duyệt khi hệ thống ngoài xác nhận. Hậu kỳ nhận đúng take ID, nguồn và phiên bản timeline.
4. Chủ studio xem bản MP4 cuối, phụ đề và báo cáo thời lượng/chi phí. Bản sửa lưu thành export mới, để giữ được phiên bản đã duyệt và lịch sử thay đổi.

#### Adapter Liêm Maker và MCP nội bộ AI NEO

Giữ OAuth và transport của film_mcp.py cho Liêm Maker. Đóng gói gửi draft, đồng bộ ảnh thật, đọc tập đã duyệt, tạo job, lấy preview và yêu cầu duyệt thành các thao tác nghiệp vụ. Khi MCP ngoài cấp thêm khả năng, kiểm tra tools/list, schema và trạng thái rồi ánh xạ. MCP nội bộ AI NEO có contract riêng được ghi tại mục 7.

Lưu ID ngoài và khóa chống trùng theo công ty, phiên bản shot/take, loại thao tác và lần render chủ động. Sau timeout, tra trạng thái hoặc đối soát trước khi retry để giảm nguy cơ trả phí hai lần. Poll có giãn nhịp khi chờ job. Dùng webhook nếu MCP mới hỗ trợ. Quyền duyệt thao tác theo tài khoản và công ty, dự án ngoài gắn với từng dự án phim thay vì chỉ dựa vào dự án mặc định của công ty.

[MCP · Đặc tả khám phá và gọi công cụ](https://modelcontextprotocol.io/specification/2025-11-25/server/tools)

#### Timeline và nhạc bám theo video

Lưu clip In/Out, thời gian bắt đầu, take nguồn, duration thật, cue lời thoại, cue nhạc và quyền nguồn. Agent hậu kỳ đề xuất cue sheet theo nhịp từng đoạn. Ví dụ dùng tiếng môi trường ở phần mở, thêm lớp nhạc ngắn khi căng thẳng tăng, hạ nhạc khi thoại vào, ngắt hoặc crossfade tại điểm chuyển cảnh. Tính lại cue của các đoạn bị dời khi thay take.

Worker FFmpeg chuẩn hóa clip, ghép track thoại/nhạc/hiệu ứng, hạ nhạc dưới lời, cân âm lượng và xuất preview rồi MP4 H.264/AAC theo cấu hình. Xuất SRT/VTT riêng và chỉ burn-in nếu user bật. Dùng ffprobe kiểm độ dài, định dạng và audio stream. Render có khóa phiên bản timeline và chỉ xuất kết quả đã hoàn thành.

[FFmpeg · Bộ lọc âm thanh, crossfade, loudnorm và sidechaincompress](https://ffmpeg.org/ffmpeg-filters.html)

### 5. Văn phòng kéo thả độc lập với agent

#### Tách ba phần dữ liệu

- **Tổ chức** — companies, departments, roles, agents và model_connections quyết định ai làm, quyền gì và model nào. Các đối tượng có ID bền vững. Đổi phòng ban của một agent thật là thao tác có chủ đích ở màn Nhân sự.
- **Sản xuất** — Project, Episode, ShotRevision, Task, AssetVersion, ExternalJob, Take, TimelineRevision và Approval quyết định làm gì, đang chờ ai và bản nào đã duyệt. Worker chỉ đọc dữ liệu sản xuất và cấu hình năng lực.
- **Văn phòng** — OfficeLayout giữ schemaVersion, revision và map/quy hoạch. Mỗi vật có object_id, catalog_key, type, vị trí x/z, xoay, kích thước, room_id, liên kết department_id nếu là phòng và seat_id nếu là chỗ ngồi. Gán avatar vào ghế là quan hệ hiển thị có thể sửa. Tạo phòng trên bản đồ có thể gắn phòng ban sẵn có hoặc để làm khu sinh hoạt.

#### Editor đề xuất

Giữ Three.js và dùng chung một layout JSON cho editor 2D nhìn từ trên xuống và màn 3D. Bản đầu làm kéo thả 2D từ palette bàn, ghế, tường, màn hình duyệt, cuộn phim và biển tên. Hỗ trợ snap lưới, xoay 90 độ, kiểm chồng vật thể, undo/redo, xem trước 3D, lưu nháp và xuất bản. Màn 3D ưu tiên xem trạng thái và mở các panel công việc. Có thể thêm điều khiển kéo/xoay trực tiếp sau bằng Three.js TransformControls.

Mỗi công ty có layout riêng, có schema version và lịch sử để khôi phục. Khi xuất bản, backend kiểm quyền sở hữu, kích thước, tọa độ và các tham chiếu. Dùng revision để phát hiện hai tab lưu đè. Phòng gắn qua department_id; khi kéo phòng, vật đặt bên trong di chuyển theo tọa độ tương đối. Khi xóa phòng hiển thị, có thể đưa avatar về khu chưa có chỗ ngồi. Công việc và vai trò vẫn được giữ.

Giao diện hoạt động bằng hai nguồn: layout cho vị trí và trạng thái sản xuất cho đèn, thông báo, avatar và cuốn phim. Ví dụ cuốn phim chỉ mang tham chiếu tới tập/shot. Click mở cùng popup xem take mà bảng công việc mở được. Một thao tác duyệt từ 2D, 3D hay bảng đều gọi cùng hành động backend có kiểm quyền. Người dùng có thể vận hành bằng bảng nếu trình duyệt không hỗ trợ 3D.

Nội dung trang trí như NPC đi uống trà có lịch và ngân sách riêng, có thể tắt. Công việc đang chờ hoặc đang render đọc từ workflow runs/external jobs, để trạng thái trong văn phòng phản ánh công việc thật.

[Three.js · TransformControls](https://threejs.org/docs/pages/TransformControls.html)

### 6. Lộ trình trên repo hiện có

1. Thêm mẫu Studio sáu phòng cho công ty mới. Giữ ID công ty và vai trò của studio đang hoạt động. Với studio cũ, cho người dùng chọn chuyển sang mẫu mới, ánh xạ vai trò và giữ các workflow đang chạy theo phiên bản đã tạo.
2. Bổ sung workflow tập/shot và hồ sơ ảnh. Dùng scheduler xác định với phụ thuộc đã lưu: các phần shot chạy độc lập khi đủ đầu vào, tổng hợp chờ các phần bắt buộc, ảnh có thể chạy song song. Tách thứ tự cột hiển thị khỏi thứ tự thực thi. Thử trên một tập 3 shot bằng worker và SQLite sẵn có.
3. Tái dùng MCP nội bộ để làm màn cuốn phim, popup preview và cổng xác nhận take trước. Tích hợp nhánh Liêm Maker riêng cho các khả năng được xác nhận. Kiểm thử adapter với các tình huống xếp hàng, xong, lỗi và phê duyệt.
4. Bổ sung timeline, subtitle, cue sheet nhạc, FFmpeg và duyệt bản MP4. Worker media tách tiến trình để video dài không chặn kịch bản hoặc render status.
5. Bật editor 2D và renderer 3D dùng chung layout. Phần này có thể triển khai độc lập ngay khi các hợp đồng dữ liệu đã ổn định. Tái dùng web và Three.js hiện tại, chỉ cân nhắc frontend mới khi độ phức tạp editor thực sự cần.

#### Bài kiểm thử nghiệm thu

- **Đúng đầu vào** — Một shot có đủ năm phần chuyên môn, dùng đúng phiên bản asset và sinh prompt theo cấu hình model. Một phòng sửa chỉ làm lại phần liên quan cùng tổng hợp.
- **Đúng cổng duyệt** — Cố dựng một bản chưa duyệt hoặc duyệt take từ công ty khác phải bị chặn. Bấm hai lần hoặc worker restart trong lúc chờ không tạo job trùng. Chạy thử hết đường từ brief tới MP4 bằng adapter giả.
- **Hậu kỳ bám diễn tiến** — Thay take bằng bản ngắn hơn buộc tính lại timestamp phụ đề và vị trí cue nhạc. File MP4 cuối mở được và có thoại/hiệu ứng/nhạc theo lựa chọn biên tập.
- **Độc lập giao diện** — Trong lúc một agent dựng shot, kéo phòng, đổi ghế, lưu và mở lại văn phòng. Cùng job ID, agent ID, phiên bản và trạng thái tiếp tục bình thường. Popup theo đúng shot sau khi đổi layout.

Phạm vi tài liệu gốc là thiết kế và chỉ dẫn sửa source. Mục 7 ghi hợp đồng MCP AI NEO hiện có và phần nâng cấp Liêm Maker. Khả năng trên môi trường triển khai thực tế cần xác nhận khi cấu hình. Trạng thái mã nguồn sau khi áp dụng được cập nhật ở đầu tài liệu.

### 7. Hướng dẫn cho AI sửa source theo MCP

Phạm vi. Nguồn nghiệp vụ là tab Mô tả MCP. Hợp đồng thực thi dưới đây đã đối chiếu source tại commit d9f8850. Trước khi sửa, đọc lại nhánh làm việc để giữ các thay đổi mới và các luồng công ty, agent, dashboard đang có.

[Tab nguồn · Mô tả MCP](https://docs.google.com/document/d/17RlC8Qrg7amBuS2tR8ZdBLrmrQquypaj7ks4VwmX2Cw?tab=t.amth8y3bkfff)

[Repo · tài liệu MCP](https://github.com/NCKH-LongT/cong-ty-lam-phim-liem-studio/blob/d9f8850c75015d142833feb6b9ddf6e50ba966d7/docs/MCP.md)

[Repo · schema và xử lý các tool](https://github.com/NCKH-LongT/cong-ty-lam-phim-liem-studio/blob/d9f8850c75015d142833feb6b9ddf6e50ba966d7/ai_neo/mcp_server.py)

[Repo · render slideshow](https://github.com/NCKH-LongT/cong-ty-lam-phim-liem-studio/blob/d9f8850c75015d142833feb6b9ddf6e50ba966d7/ai_neo/video.py)

[Repo · kiểm thử MCP hiện có](https://github.com/NCKH-LongT/cong-ty-lam-phim-liem-studio/blob/d9f8850c75015d142833feb6b9ddf6e50ba966d7/tests/test_mcp_server.py)

#### Tách hai kết nối và cấu hình đúng URL

AI NEO phục vụ MCP nội bộ tại PUBLIC_BASE_URL/mcp. Khi chạy bằng Docker local dùng http://127.0.0.1:18080/mcp (hoặc cổng `NEO_PORT` đã chọn). AI host dùng Streamable HTTP với `Authorization: Bearer <token AI NEO>` cho cả initialize, tools/list và tools/call. Tạo token ở MCP & xác nhận. Token chỉ hiện một lần và thuộc tài khoản. Khi đổi passcode, cập nhật token của AI host. Passcode chỉ nhập trên trang xác nhận của AI NEO.

Liêm Maker là MCP ngoài dùng FILM_MCP_URL và OAuth PKCE qua film_mcp.py. Tab nguồn ghi cùng một URL công khai cho hai hệ thống. Source xác định ai-film.tiemnet.fun/mcp là mặc định của FILM_MCP_URL, còn địa chỉ công khai AI NEO lấy từ PUBLIC_BASE_URL. Xác nhận reverse proxy hoặc địa chỉ triển khai trước khi cấu hình AI host. Giữ hai cấu hình và hai loại thông tin xác thực riêng.

#### Bảy tool đang có trong AI NEO

- `neo_list_companies()` — lấy công ty của tài khoản MCP.
- `neo_list_jobs(company_id)` — lấy id, title, status, step_kind và step_id. Chọn kịch bản có step_kind = script và status = review trước khi xin duyệt.
- `neo_list_takes(company_id, job_id)` — lấy id, status, error và preview_url. Chỉ bật trình xem khi đã có preview_url cho take đó.
- `neo_request_script_approval(company_id, job_id)` — tạo yêu cầu duyệt bản kịch bản đang review. Source chụp fingerprint của nội dung để phát hiện nếu kịch bản đã đổi.
- `neo_request_video_render(company_id, job_id)` — tạo yêu cầu dựng MP4 nháp khi lịch sử job có ảnh AI local. Worker chỉ nhận take sau khi chủ tài khoản xác nhận.
- `neo_request_take_approval(company_id, take_id)` — tạo yêu cầu duyệt take nội bộ ở trạng thái review.
- `neo_get_request_status(request_id)` — đọc trạng thái quyết định. Khi yêu cầu render được approved, trường result là chuỗi take_id.

Tham số ID là UUID. Ba tool neo_request_* trả request_id, status = pending và approval_url. Kết quả nghiệp vụ trong tools/call nằm ở structuredContent.result. Xử lý cả lỗi JSON-RPC và isError của tool. Giữ trạng thái yêu cầu tách khỏi trạng thái take. Render request approved nghĩa là được phép xếp hàng. Take đi qua queued → rendering → review hoặc error, sau đó có thể approved hoặc rejected.

#### Cách sửa workflow và giao diện cuốn phim

1. Gắn danh sách take vào công việc của đúng công ty. Trong popup ghi nguồn AI NEO hoặc Liêm Maker. Dùng cùng panel cho văn phòng 3D và bảng công việc. Thêm nhãn MP4 nháp từ ảnh cho take AI NEO để người dùng biết nội dung preview.
2. Đi từ job script ở review tới neo_request_script_approval. Hiển thị approval_url và đợi neo_get_request_status. Khi đủ ảnh local, gọi neo_request_video_render, mở trang xác nhận và đợi quyết định. Đọc take_id từ result rồi theo dõi bằng neo_list_takes.
3. Khi take ở review, trình xem cho chủ studio chọn đúng bản và bấm Yêu cầu duyệt take. Gọi neo_request_take_approval, hiển thị approval_url và chờ xác nhận bằng passcode. Làm mới cả yêu cầu và take sau khi user quyết định. Nếu bị từ chối hoặc render lỗi thì hiển thị lý do và để user chủ động yêu cầu lần mới.
4. Giữ render nháp hiện có trong video.py. Đây là FFmpeg slideshow 1280×720, 3 giây mỗi ảnh, tối đa 12 ảnh local thuộc job, không có audio. Tệp nằm trong var/videos/ và route xem yêu cầu phiên web của tài khoản có quyền. Ảnh chỉ có URL HTTPS cần luồng nhập file được cấp quyền trước khi dùng. Hậu kỳ ghép clip thật, phụ đề, nhạc và MP4 cuối là job media riêng.
5. Giữ nhánh Liêm Maker dùng OAuth cho đọc dữ liệu và gửi draft theo quyền đã có. Chờ schema upload ảnh thật, đọc shot, render, preview và duyệt take được cấp. Khi bổ sung, gắn external IDs với đúng project, shot và phiên bản. Trước khi gửi lại lệnh có thể tạo phí, tra trạng thái lần gọi trước. Duyệt take nội bộ chỉ cập nhật trạng thái AI NEO.

#### Điều kiện nghiệm thu cho thay đổi source

- Bảo toàn kiểm tra token, phạm vi công ty và trạng thái tài khoản. Link preview của công ty A bị chặn với tài khoản B. Token và passcode chỉ dùng ở đúng nơi và không xuất hiện trong log, Discord hoặc dữ liệu layout.
- Yêu cầu một lần, hết hạn sau 24 giờ. Xác nhận với script đã đổi bị từ chối. Năm lần passcode sai khóa 15 phút. Chặn gửi chồng yêu cầu từ popup khi đang chờ phản hồi. Với job preview, đề xuất lưu bản ảnh đầu vào theo phiên bản để user xem đúng nội dung đã xác nhận.
- Kiểm thử luồng job ở review → yêu cầu dựng pending → user xác nhận → take review → user xác nhận take → approved. Kiểm thử nhánh từ chối, hết hạn, lỗi FFmpeg, không có ảnh local, gọi nhầm kết nối và trường hợp kéo phòng trong lúc worker đang chạy.
- Chạy bộ test Python hiện có, ưu tiên tests/test_mcp_server.py và tests/test_film_mcp.py. Phân biệt kết quả kiểm thử bằng adapter giả với lần gọi MCP bên ngoài thực tế.

---

## Phụ lục A — Mô tả MCP gốc

[Tab Mô tả MCP](https://docs.google.com/document/d/17RlC8Qrg7amBuS2tR8ZdBLrmrQquypaj7ks4VwmX2Cw?tab=t.amth8y3bkfff)

### MCP AI NEO Studio: video nháp và phê duyệt

#### Thiết lập

1. Chạy Docker Compose theo [README](https://github.com/NCKH-LongT/cong-ty-lam-phim-liem-studio/blob/main/README.md). Bản Docker có FFmpeg trong container `media-worker`.
2. Đăng nhập AI NEO, mở **MCP & xác nhận** trong menu. Tự đặt passcode tối thiểu 8 ký tự. Lưu token MCP vừa được cấp vào nơi giữ bí mật của AI host; token chỉ hiện một lần.
3. Cấu hình AI host dùng MCP **Streamable HTTP** tới `https://<domain-ai-neo>/mcp`, kèm header `Authorization: Bearer <token>`. Nếu chạy AI NEO bằng Docker tại máy cá nhân, dùng `http://127.0.0.1:18080/mcp` (hoặc cổng `NEO_PORT` đã chọn). Token dành cho AI host; passcode chỉ nhập ở trang web AI NEO.
4. Đặt `PUBLIC_BASE_URL` đúng URL mà bạn dùng mở AI NEO để `approval_url` trả về có thể truy cập. Khi triển khai công khai, dùng HTTPS qua reverse proxy.

Server yêu cầu Bearer token cho mọi lời gọi MCP, kể cả `initialize` và `tools/list`. Token gắn với tài khoản và chỉ nhìn thấy công ty của tài khoản đó. Đổi passcode tại trang MCP sẽ đổi luôn token. Khóa tài khoản sẽ ngắt quyền MCP của tài khoản đó.

#### Tool

| Tool | Tham số | Tác dụng |
| --- | --- | --- |
| `neo_list_companies` | Không | ID, tên công ty có quyền truy cập. |
| `neo_list_jobs` | `company_id` | ID, trạng thái và loại bước của các việc. |
| `neo_list_takes` | `company_id`, `job_id` | Trạng thái take, lỗi nếu có, URL xem trước khi đã dựng. |
| `neo_request_script_approval` | `company_id`, `job_id` | Tạo yêu cầu duyệt kịch bản đang chờ kiểm duyệt. |
| `neo_request_video_render` | `company_id`, `job_id` | Tạo yêu cầu dựng MP4 nháp từ ảnh AI đã lưu cục bộ. |
| `neo_request_take_approval` | `company_id`, `take_id` | Tạo yêu cầu duyệt take đã dựng xong. |
| `neo_get_request_status` | `request_id` | Đọc trạng thái và kết quả quyết định của người dùng. |

Ba tool `neo_request_*` chỉ tạo **yêu cầu đang chờ**, không tự thực hiện. Kết quả có `approval_url`; hãy gửi URL đó cho người dùng. Người dùng đăng nhập, xem nội dung, nhập passcode và chọn xác nhận hoặc từ chối. Sau xác nhận dựng video, `neo_get_request_status` trả `take_id` trong trường `result`; AI dùng `neo_list_takes` để theo dõi đến `review`, rồi gọi `neo_request_take_approval`.

Nếu tài khoản đã cấu hình webhook tại **Discord của tôi**, worker cũng gửi `approval_url` vào kênh Discord. Quyết định vẫn chỉ được thực hiện trong trang AI NEO bằng passcode; không gửi passcode trong Discord.

Ví dụ lời nhắc cho AI host đã kết nối MCP:

> Liệt kê công ty và công việc. Với kịch bản đang chờ duyệt, tạo yêu cầu duyệt và đưa tôi URL xác nhận. Sau khi tôi xác nhận, kiểm tra trạng thái. Khi công việc có ảnh AI cục bộ, tạo yêu cầu dựng video nháp. Đợi take ở trạng thái review, gửi tiếp yêu cầu duyệt take. Không nói đã duyệt hoặc đã dựng trước khi các trạng thái tương ứng xuất hiện.

#### Ranh giới chức năng

Video được tạo bằng FFmpeg từ ảnh AI đã lưu trong `var/artifacts/`; mỗi ảnh chiếm 3 giây trong MP4 1280×720, tối đa 12 ảnh. Đây là bản xem trước dạng slideshow, chưa có chuyển động nhân vật, thoại, nhạc hoặc video sinh từ mô hình video. Ảnh ở URL HTTPS của nhà cung cấp chưa được tải về `var/artifacts/` không dùng được. Các take MP4 được lưu dưới `var/videos/` và chỉ tài khoản chủ công ty xem được qua ứng dụng.

MCP này hoạt động trong AI NEO. MCP Film Studio tại `https://ai-film.tiemnet.fun/mcp` là hệ thống riêng, hiện chỉ kết nối OAuth với quyền đọc và gửi bản nháp. Duyệt kịch bản/asset của Film Studio vẫn làm trên Film Studio Web; các công cụ video/duyệt của Film Studio chưa được cấp cho kết nối AI NEO này. Không nhầm trạng thái `approved` của take AI NEO với phê duyệt trên Film Studio.

#### Giao thức và an toàn

Endpoint `/mcp` dùng JSON-RPC 2.0 qua HTTP POST và trả JSON, không dùng SSE. `GET /mcp` trả 405. Máy chủ kiểm tra header `Origin` nếu có, giới hạn body 64 KiB, kiểm tra quyền từng công ty và không ghi token/passcode vào log. Passcode được lưu dưới dạng scrypt có salt; token lưu dưới dạng SHA-256. Một yêu cầu phê duyệt chỉ dùng một lần và hết hạn sau 24 giờ. Năm lần nhập sai passcode khóa 15 phút. Dữ liệu SQLite và `var/videos/` cần được sao lưu và bảo vệ quyền đọc.

Tham chiếu giao thức: [MCP Streamable HTTP](https://modelcontextprotocol.io/specification/2025-06-18/basic/transports) và [MCP Tools](https://modelcontextprotocol.io/specification/2025-06-18/server/tools).

---

## Phụ lục B — Đề xuất ban đầu

[Tab đề xuất ban đầu](https://docs.google.com/document/d/17RlC8Qrg7amBuS2tR8ZdBLrmrQquypaj7ks4VwmX2Cw?tab=t.0)

*Thiết kế công ty làm phim một người*

Đề xuất sản phẩm và kiến trúc  •  16/11/2026

Một người giữ vai trò chủ studio. Các agent nhận việc theo phòng ban, phối hợp qua phiếu yêu cầu, dùng tài sản đã duyệt và nộp kết quả có thể mở lại. Mỗi tài khoản có nhiều công ty. Studio sẵn có 8 phòng ban và 16 vai trò để bắt đầu.

### 1. Quyết định đề xuất

**Dùng OpenRouter để gọi nhiều dòng model.** Dùng AI NEO để tổ chức công ty, giao việc, lưu trạng thái, cấp quyền, phê duyệt và tính chi phí. Hai agent có thể gọi cùng một model nhưng có nhiệm vụ, công cụ, dữ liệu và lịch sử riêng.

Đi từ bộ source Python/SQLite đã có. Giữ mẫu studio và chức năng nhiều công ty. Tách đường chạy model và worker khỏi giao diện. Thử trên một tập phim ngắn trước khi mở ra quy trình sản xuất cả mùa.

Chọn một việc đích để kiểm chứng. Chủ studio giao hoàn thiện một tập gồm 3–6 shot. AI NEO trả một gói có kịch bản, asset manifest, shot prompt, lời thuyết minh, checklist QC và ngân sách, kèm nút duyệt đưa bản nháp sang Liêm AI Maker.

### 2. Mô hình có thể học từ thực tế

Paperclip, MetaGPT và ChatDev là các hệ thống tham khảo về agent. Photo AI và Gumroad cung cấp góc nhìn vận hành doanh nghiệp từ người sáng lập. Bảng ghi rõ phần áp dụng cho AI NEO.

| **Hệ thống hoặc doanh nghiệp** | **Điều có thể áp dụng vào AI NEO** |
| --- | --- |
| **Paperclip**<br>Hệ thống tổ chức agent | Công ty, vai trò, việc, ngân sách, đánh thức theo sự kiện và quyền phê duyệt. Áp dụng vào giao việc, tạm dừng và nhật ký. |
| **MetaGPT**<br>Mẫu đội ngũ phần mềm | Vai trò phối hợp theo quy trình và đầu ra trung gian. Dùng hợp đồng đầu vào/đầu ra giữa các phòng phim. |
| **ChatDev 2.0 / DevAll**<br>Thiết kế workflow nhiều agent | Dùng đồ thị để xem bước nào chạy song song, bước nào chờ asset, và bước nào cần duyệt lại. |
| **Photo AI / Pieter Levels**<br>Sản phẩm AI do founder xây | Bắt đầu từ một dịch vụ đầu cuối lặp lại được. Hồ sơ công khai xác nhận người xây sản phẩm. Kiến trúc agent nội bộ chưa được xác nhận. |
| **Gumroad / Sahil Lavingia**<br>Tổ chức phân tán do founder mô tả | Học cách ghi quyết định và bàn giao bất đồng bộ. Case có cộng tác viên và được dùng để tham khảo cách làm việc. |

[Paperclip • Core concepts](https://github.com/paperclipai/paperclip/blob/master/docs/start/core-concepts.md)

[MetaGPT • Software Company as Multi-Agent System](https://github.com/FoundationAgents/MetaGPT)

[ChatDev • Tạo workflow nhiều agent theo đồ thị](https://github.com/OpenBMB/ChatDev/blob/main/frontend/public/tutorial-en.md)

[Photo AI • Pieter Levels giới thiệu sản phẩm](https://photoai.com/faq/who-created-photo-ai-meet-pieter-levels-the-founder-5465077)

[Gumroad • Sahil Lavingia mô tả mô hình vận hành phân tán](https://shl.medium.com/no-meetings-no-deadlines-no-full-time-employees-a8bccd23c766)

### 3. OpenRouter và cách bố trí nhiều agent

OpenRouter có công cụ Subagent phía máy chủ ở trạng thái beta. Model chính có thể giao việc nhỏ, khép kín cho một model phụ, chẳng hạn kiểm tra prompt có đủ trường hay tóm tắt ghi chú cho từng shot. Mức sử dụng của subagent được tính vào yêu cầu mẹ. Với việc qua nhiều phòng, AI NEO nên tự tạo task và ghi từng lượt chạy để giữ quyền truy cập, điểm chờ, phê duyệt và chi phí theo agent.

[OpenRouter • Subagent server tool (beta)](https://openrouter.ai/tool/subagent/)

#### Một agent gồm những gì

Hồ sơ agent gồm công ty, phòng ban, vai trò, chỉ dẫn có phiên bản, danh sách công cụ, nguồn dữ liệu được phép đọc, kiểu đầu ra, kết nối model chính/dự phòng, mức tự chủ và ngân sách. Lần chạy lưu phiên bản hồ sơ, tài sản đầu vào, model thực tế, đầu ra, token và chi phí.

#### Ba đường kết nối

- **OpenRouter** — dùng API key OpenRouter cho nhiều model. Khai báo yêu cầu như tool calling, đọc ảnh và JSON theo schema. Trước khi lưu cấu hình, chạy test nhỏ để kiểm tra đúng model và đường cung cấp hỗ trợ các yêu cầu đó.
- **API trực tiếp** — tạo adapter cho nhà cung cấp hoặc endpoint tương thích. Có thể dùng khóa nhà cung cấp qua BYOK của OpenRouter khi phù hợp. Cấu hình phạm vi kết nối, dự phòng và tính phí theo đường gọi thực tế.
- **Model nội bộ** — kết nối Ollama qua endpoint local. Nếu AI NEO chạy trên VPS, dùng runner trên máy có GPU 5060 Ti 16 GB để nhận job qua kết nối outbound đã xác thực. Runner chỉ nhận job thuộc công ty được ghép nối. Chọn model sau khi đo độ vừa VRAM, tốc độ và chất lượng trên script Việt/Anh.

Thử phân việc theo chi phí. Dùng local cho trích trường, phân loại yêu cầu và chuẩn hóa shotlist. Dùng model cloud mạnh hơn cho biên kịch và nhận xét continuity từ ảnh. Giao tác vụ tạo ảnh, video, TTS cho adapter media phù hợp, với tracker riêng cho thời gian, lượt render và chi phí.

Model tính toán và đề nghị gọi công cụ. Worker kiểm tra quyền rồi thực hiện hành động có trong danh sách cho phép. Chỉ cho phép fallback tới model có đủ năng lực và đáp ứng chính sách dữ liệu. Tài sản được đánh dấu local-only chỉ đi qua runner local. Các yêu cầu đã gửi lên nhà cung cấp phải được ghi nhận tại thời điểm gọi.

[OpenRouter • Tool calling và thực thi công cụ](https://openrouter.ai/docs/guides/features/tool-calling)

[OpenRouter • Structured outputs](https://openrouter.ai/docs/guides/features/structured-outputs)

[OpenRouter • Provider routing](https://openrouter.ai/docs/guides/routing/provider-selection)

[OpenRouter • BYOK](https://openrouter.ai/docs/guides/overview/auth/byok)

[Ollama • OpenAI compatibility](https://docs.ollama.com/api/openai-compatibility)

### 4. Tổ chức studio và 48 tài sản vận hành

Mỗi tài sản có mã, loại, người hoặc agent phụ trách, công ty/dự án, phiên bản, quyền dùng, trạng thái và nơi được sử dụng. Tài sản có thể là tài liệu, dữ liệu điều hành, tệp media hoặc mẫu có thể chạy. Dưới đây là danh mục thiết kế và dữ liệu mẫu để seed vào studio.

#### Điều hành & Điều phối

Nhà sản xuất và Điều phối dự án nhận brief, chia việc, quyết ngân sách và theo dõi phụ thuộc.

- **Brief khách hàng** — Kích hoạt dự án và ghi mục tiêu, đối tượng, ngôn ngữ, định dạng bàn giao.
- **Báo giá và phạm vi** — Giữ số tập, vòng sửa, đầu ra, thời gian và điều kiện thay đổi.
- **Lịch sản xuất** — Đặt mốc khóa script, duyệt assets, dựng, QC và ngày giao.
- **Ngân sách dự án** — Giữ hạn mức text, ảnh, video và phần dự phòng cho từng tập.
- **Phiếu giao việc** — Ghi tên, đầu mục, mục tiêu, người phụ trách, đầu ra và tiêu chí nghiệm thu.
- **Phiếu yêu cầu liên phòng** — Ghi thông tin thiếu, phòng nhận, hạn phản hồi và tài sản cần đính kèm.

#### Phát triển nội dung

Biên kịch và Biên tập kịch bản giữ mạch truyện, lời thoại và lời dẫn.

- **Series bible** — Lưu luật thế giới, tông phim và thông tin đã chốt giữa các tập.
- **Hồ sơ nhân vật** — Giữ động cơ, cách nói, quan hệ và hồ sơ phát triển nhân vật.
- **Outline theo tập** — Định các nhịp chính và điểm nối sang tập tiếp theo.
- **Kịch bản phiên bản** — Lưu cảnh, hành động, lời thoại và ghi chú sửa.
- **Bản thuyết minh** — Gắn từng câu với shot, thời lượng đọc và ngôn ngữ.
- **Biên bản khóa kịch bản** — Xác định phiên bản nào Tiền kỳ được phép đưa vào shotlist.

#### Tiền kỳ & Đạo diễn

Đạo diễn và Họa sĩ storyboard chuyển kịch bản đã khóa thành hướng dẫn hình ảnh.

- **Storyboard** — Ghi bố cục và hành động theo từng khung.
- **Shotlist** — Giữ mã shot, thời lượng, nhân vật, bối cảnh và phụ thuộc.
- **Sơ đồ trục máy** — Ghi vị trí nhân vật, hướng nhìn và hướng di chuyển.
- **Continuity sheet** — Theo dõi phục trang, đạo cụ, sắc độ và trạng thái nối cảnh.
- **Danh sách first/last frame** — Mô tả hoặc gắn ảnh đầu/cuối cho phép các shot nối nhau.
- **Checklist trước render** — Chặn shot thiếu đầu vào hoặc chưa có phê duyệt tiền kỳ.

#### Mỹ thuật & Tài sản

Thiết kế hình ảnh và Quản lý tài sản chịu trách nhiệm bộ tham chiếu, biến thể và nguồn gốc.

- **Character reference pack** — Giữ mặt, phục trang, phụ kiện và ảnh nhiều góc của đúng phiên bản.
- **Prop reference pack** — Giữ chất liệu, tỷ lệ, trạng thái và hình dáng từng đạo cụ.
- **Location reference pack** — Giữ mặt bằng, ánh sáng, góc quay và biến thể 9:16/16:9.
- **Bộ hướng dẫn mỹ thuật** — Lưu palette, quy chuẩn ánh sáng, chất liệu và giới hạn phong cách.
- **Catalog C/P/B/F** — Giữ mã và tên chuẩn để đối chiếu tài sản theo dự án.
- **Asset manifest** — Ánh xạ mã asset tới phiên bản, tệp, nguồn và shot sử dụng.

#### Sản xuất hình ảnh

Thiết kế prompt video và Vận hành render chuyển shot đã sẵn sàng thành take kiểm tra được.

- **Prompt video** — Giữ model, ảnh tham chiếu, camera, hành động, thoại và thời lượng.
- **Hồ sơ cấu hình render** — Giữ tỉ lệ, số giây, chất lượng và các lựa chọn theo adapter.
- **Phiếu render** — Ghi nhà cung cấp, mã job, lần thử, giá dự kiến và trạng thái.
- **Thư viện take** — Gắn video tạo ra với prompt, model, asset đầu vào và lần render.
- **Phiếu chọn take** — Ghi take được chọn và lý do bỏ các take còn lại.
- **Phiếu render lại** — Chỉ rõ lỗi, shot, prompt cần sửa và số credit được cấp thêm.

#### Hậu kỳ & Âm thanh

Dựng phim và Biên tập âm thanh ghép take, phối tiếng và làm các bản xem trước.

- **Timeline bản dựng** — Ghi thứ tự shot, các điểm cắt và mã take theo phiên bản.
- **Bộ giọng nhân vật** — Giữ voice ID, cách đọc tên riêng và quy tắc sử dụng.
- **Bản thu lời dẫn** — Gắn audio với câu thoại, shot, mã phiên bản và thời lượng thực tế.
- **Cue sheet nhạc/SFX** — Ghi timecode, mục đích và quyền sử dụng âm thanh.
- **Phụ đề SRT/VTT** — Giữ timestamp, ngôn ngữ và bản dịch đã soát.
- **Bản xem trước và audio stems** — Gói preview, thoại, nhạc và hiệu ứng để QC kiểm tra.

#### Kiểm duyệt chất lượng

QC hình ảnh và QC bản dựng kiểm từng đầu ra, trả lỗi có thể xử lý.

- **Rubric QC theo shot** — Kiểm tra logic khung hình, continuity, thoại và thời lượng.
- **Phiếu lỗi** — Ghi timecode, mức độ, ảnh đối chiếu, người nhận và tiêu chí sửa.
- **Báo cáo thoại và phụ đề** — So thời lượng đọc, sync, lỗi phát âm và chính tả.
- **Hồ sơ quyền và đồng ý sử dụng** — Lưu nguồn, phạm vi và hạn dùng của ảnh, nhạc và giọng.
- **Phiếu duyệt theo phiên bản** — Ràng buộc quyết định với bản cụ thể của video, script hoặc asset.
- **Biên bản QC cuối** — Ghi trạng thái các lỗi, ngoại lệ được chủ studio duyệt và bản master đạt.

#### Phát hành & Lưu trữ

Quản lý phát hành và Quản lý lưu trữ hoàn thiện gói giao và duy trì lịch sử.

- **Hồ sơ kênh phát hành** — Giữ yêu cầu khung hình, phụ đề, metadata và quyền theo kênh.
- **Lịch phát hành** — Ghi mốc, kênh, phiên bản master đã khóa và người phê duyệt.
- **Gói nội dung phân phối** — Gồm thumbnail, tiêu đề, mô tả và caption theo kênh.
- **Gói master và manifest** — Gồm video, audio, phụ đề, checksum và bản tài sản đã dùng.
- **Nhật ký phát hành và bàn giao** — Lưu phiên bản đã gửi, người duyệt và nơi bàn giao.
- **Báo cáo sau phát hành** — Ghi chỉ số, chi phí thực tế, phản hồi và việc cần sửa ở tập sau.

### 5. Một ngày làm việc trong AI NEO

1. 09:00 · Chủ studio giao “Hoàn thiện tập 8” với mục tiêu tăng nhịp shot 2–4 và giữ đủ lời thuyết minh. Điều phối chọn phiên bản kịch bản đã khóa, tách việc theo phòng và đặt trần chi phí.
2. 09:05 · Sản xuất phát hiện shot 3 thiếu đúng ảnh bối cảnh đã duyệt. Agent tạo yêu cầu cho Mỹ thuật kèm câu hỏi cụ thể, đánh dấu shot 3 đang chờ và tiếp tục shot 2, 4.
3. 09:15 · Mỹ thuật trả mã asset, phiên bản, liên kết và quyền dùng. AI NEO kiểm tra mã thuộc đúng studio, cập nhật manifest và kích hoạt lại shot 3.
4. 09:30 · Agent ghép báo cáo gồm prompt, first/last frame, lời dẫn, thời lượng và take được chọn. QC đánh lỗi theo timecode. Nếu cần render lại, chỉ mở lại shot bị lỗi.
5. 10:00 · Chủ studio xem hàng đợi duyệt. Sau khi đồng ý, AI NEO gửi đúng phiên bản sang Review Inbox của Liêm AI Maker khi adapter được cấu hình. Các mốc giờ này minh họa cách công việc diễn ra.

#### Hai bản ghi mẫu

**Phiếu liên phòng RFI-008-03** — phòng gửi Sản xuất, phòng nhận Mỹ thuật, đầu vào cần khóa là ảnh bối cảnh shot E08-S03 tỉ lệ 9:16. Yêu cầu trả mã asset, phiên bản và quyền dùng. Khi hợp lệ, hệ thống mở lại phần render đã chờ.

**Asset B-014@v3** — bối cảnh Dock lúc bình minh, thuộc Episode 08, dùng cho E08-S03, liên kết đến tệp gốc, có quyền dùng cho dự án, trạng thái đã duyệt. Bản v4 lên sau sẽ tạo yêu cầu xem lại shot nếu muốn đổi đầu vào.

#### Những vật dụng xuất hiện trong giao diện

- **Bàn điều hành** — mục tiêu, việc đang chờ, sổ chi phí theo tập và các phê duyệt cần chủ studio xem.
- **Phòng ban** — agent đang rảnh/đang làm, hàng đợi việc, lịch bàn giao, SOP và tài sản do phòng quản lý. Mỗi thẻ công việc mở được brief, đầu vào và đầu ra.
- **Phòng duyệt** — timeline shot, ảnh/video trước và sau, lỗi có timecode, nội dung sẽ gửi ra ngoài và chi phí nếu chạy lại.
- **Kho studio** — thẻ tài sản, phiên bản, bản xem trước và danh sách shot đang dùng. Tài sản có quyền đọc theo dự án. Tài liệu có nhãn chỉ dùng local.

### 6. Kiến trúc và dữ liệu

Giao diện studio → API công ty và công việc → PostgreSQL + kho media → hàng đợi → worker → kết nối OpenRouter, local hoặc bên cung cấp media. Worker ghi lại kết quả về đúng hồ sơ công việc để giao diện theo dõi.

- **API và giao diện** — giữ phần Python hiện có để thử nội bộ. Khi có worker tách tiến trình và web app nhiều người dùng, đề xuất FastAPI + PostgreSQL. Giao diện studio có thể nâng cấp từng màn hình, ưu tiên bảng việc, kho tài sản và Review Inbox.
- **Hàng đợi** — lưu task và event phát sinh trong cùng giao dịch. Khi có giao việc, phản hồi liên phòng hoặc duyệt, worker nhận job, khóa lượt chạy và lưu checkpoint. Retry dùng khóa chống lặp theo hành động, phiên bản và mục tiêu. Kiểm tra lại trạng thái job ngoài trước khi gửi lại để tránh render hoặc tính tiền hai lần.
- **Điều phối** — MVP dùng trạng thái lưu trong PostgreSQL và các bước Python có đầu vào/đầu ra rõ. Dùng LangGraph khi quy trình có đủ nhánh, phải tạm dừng theo quyết định người dùng và cần tiếp tục từ trạng thái đã lưu. Có thể dùng n8n ở rìa để chuyển thông báo, đồng bộ hoặc tích hợp công cụ.
- **Media và tài liệu** — lưu binary vào kho tương thích S3 hoặc MinIO, PostgreSQL giữ metadata và tham chiếu phiên bản. Tăng tốc tải bằng URL truy cập có thời hạn. Google Drive dùng làm nguồn nhập hoặc chỗ bàn giao khi được cấp quyền.
- **Ranh giới công ty** — mọi dự án, task, tài sản, bộ nhớ truy xuất, quyền gọi tool và khóa nhà cung cấp gắn công ty. API và worker kiểm quyền trước khi đọc/ghi. Với PostgreSQL, dùng row-level security bổ trợ và kiểm thử role của ứng dụng vì tài khoản chủ bảng có thể vượt qua policy mặc định.
- **Kiểm soát chi phí** — đặt hạn mức theo công ty, dự án, agent và lượt chạy. Tạm giữ ngân sách trước thao tác tốn phí, đối soát khi có kết quả, hiển thị riêng chi phí model và chi phí media. Khi vượt trần, đẩy yêu cầu vào hộp duyệt.

Bảng cốt lõi: companies, departments, roles, agents, model_connections, projects, tasks, task_dependencies, information_requests, assets, asset_versions, asset_links, approvals, runs, cost_events và audit_events. Asset link dẫn tới version cụ thể. Approval lưu quyết định kèm người duyệt và phiên bản đầu ra.

[LangGraph • Persistence](https://docs.langchain.com/oss/python/langgraph/persistence)

[LangGraph • Interrupts](https://docs.langchain.com/oss/python/langgraph/interrupts)

[n8n • Human review cho tool calls](https://docs.n8n.io/build/integrate-ai/ai-examples/human-in-the-loop-for-tools.md)

[PostgreSQL • Row security](https://www.postgresql.org/docs/current/ddl-rowsecurity.html)

### 7. Kế hoạch triển khai

1. Bản thử nội bộ — giữ nhiều công ty, seed 4 agent hoạt động gồm Điều phối, Biên kịch, Quản lý tài sản và QC. Thêm OpenRouter, kho tài sản phiên bản, phiếu giao việc, yêu cầu liên phòng và hộp duyệt. Cho người dùng chuyển qua công cụ render hiện tại bằng gói prompt.
2. Pilot có media — thêm runner Ollama và một adapter video mà studio đã có quyền dùng. Thêm preview, kiểm ngân sách, trạng thái render, liên kết take với shot và luồng gửi bản nháp sang Liêm AI Maker.
3. Mở rộng studio — chạy đủ 8 phòng ban, cho cấu hình mẫu công ty, mở adapter model/media theo nhu cầu, đánh giá agent bằng tập shot chuẩn và lưu các quy trình dùng lại.

#### Điều kiện nghiệm thu cho bản thử

- Một tài khoản tạo hai studio. Tài sản, kết nối model, tác vụ và lịch sử của hai studio đều được lọc đúng công ty.
- Một tập thử có ít nhất một yêu cầu liên phòng, một quyết định QC trả lại, một phiên bản đã duyệt và một gói bàn giao truy ngược được tài liệu nguồn.
- Mô phỏng worker bị dừng giữa chừng và xác nhận job có thể tiếp tục. Mô phỏng request render bị treo ở giai đoạn pilot để kiểm không phát sinh lần render thứ hai ngoài ý muốn.
- Đo thời gian tới bản nháp đầu tiên, số việc chủ studio phải can thiệp, tỷ lệ shot dùng đúng asset, tỷ lệ đạt vòng QC đầu và chi phí mỗi shot được duyệt.

Quyết định ưu tiên: phần có giá trị nhất để làm ngay là phiếu công việc, tài sản có phiên bản và hộp duyệt. Kết nối OpenRouter vào 4 vai trò thử nghiệm để kiểm chứng quy trình trên một tập thật, sau đó mở rộng dần theo số việc chủ studio muốn giao.
