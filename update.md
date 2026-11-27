- hãy đồng bộ data và source code từ production xuống local để dễ kiểm tra hệ thống, kiểm tra bạn Minh cứ bị dừng ở lỗi 79kb
- hiện tôi vẫn chưa thấy vai trò nhân vật phó giám đốc, hoặc quản lý trong công ty tôi, tạo 1 nhân vật này để họ làm công việc quản lý thay tôi như trong yêu cầu trước.
- ở giao diện model và nhân sự chỉnh lại UI cho gọn gàng lại,
- tôi không thấy local model trên prod được sử dụng cho mục đích gì, hoặc việc giao tiếp trong văn phòng 3D là đang dùng model gì, làm sao để cấu hình
- ngoài ra tôi muốn có các chức năng hủy công việc, làm lại, hoặc yêu cầu quản lý đi giao việc, hoặc hủy dự án cho quản lý hoặc phó giám đốc.
- Kiểm tra lại dòng tiền Liêm coin tôi muốn tạo thêm 1 menu về hệ sinh thái coin của Liem Coin, tổng hợp từ các công ty, hàng quán, ý tưởng là user sẽ kiếm đc coin thông qua sử dụng model, coin là cho nhân viên, còn sử dụng coin là nhân viên dùng coin trong các hoạt động ăn uống giải trí,
- tôi muốn quản lý được dòng tiền, lạm phát, lãi suất theo nền kinh tế,
- user sẽ thuê các nhân viên để làm việc cho họ để đổi lấy liem coin,
- tôi muốn có tích hợp n8n vào công ty, tích hợp các agent chịu trách nhiệm từng workflow trong n8n, để dễ quản lý và phân chia. tích hợp n8n vào workflw trong công ty mỗi workflow là 1 công ty, nó khá phức tạp, cần lên kế hoạch, triển khai từng giai đoạn, kiểm thử , hoàn thiện, và nên tách thành 1 module riêng để code, dễ chỉnh sửa nâng cấp, và có thể sửa lỗi, nên tìm 1 giải pháp tốt nhất để tích hợp vào tránh đụng port với docker sẵn có trong production. nên có file md để kiểm soát việc này.
- n8n sẽ được view trực tiếp vào trong web Liem Studio luôn, để dễ vận hành, kết nối tất cả công cụ, agent vào n8n để vận hành

## Yêu cầu kiểm tra MCP tạo ảnh và model

- Kiểm tra và sửa toàn bộ luồng tạo ảnh, duyệt ảnh, đồng bộ ảnh và ghép ảnh tham chiếu vào prompt video qua MCP của Vy, Sơn và Mai, bao gồm dữ liệu và lỗi giữa Liêm Studio và Film Studio.
- Kiểm tra phim “Cuộc tẩu thoát ngoạn mục”, công việc Sơn · 05B · Bối cảnh và đạo cụ đang báo “Mỗi mục cần trích nguyên văn đầu vào đã duyệt để quản lý kiểm tra” và “Chờ công cụ / file”. Xác định đầu vào đã duyệt, kết quả, tác vụ MCP và cách tiếp tục đúng phiên bản.
- Kiểm tra phim “The Last Mr.Liêm”, công việc Mai · 06 · Ghép prompt và ảnh, Workflow phiên bản 1 đang chờ đồng bộ đầu vào đã duyệt của bước trước sang đúng dự án Film Studio; xử lý nguyên nhân bất đồng bộ và khôi phục luồng an toàn.
- Kiểm tra lỗi khi nhân viên dùng model Qwen hoặc Haiku: phân biệt model được gọi qua OpenRouter với API trực tiếp, cấu hình endpoint, tên model và xác thực tương ứng.
- Hiển thị rõ nguồn gọi model là OpenRouter hay nhà cung cấp trực tiếp; cảnh báo model thiếu API key để người dùng chọn model khác trước khi giao hoặc tiếp tục công việc.

## Yêu cầu điều tra ảnh C03, điều hành và workflow n8n

- Kiểm tra vì sao Vy không tạo được ảnh C03 · Albert Einstein; kiểm tra cả Liêm Studio và Film Studio, biên nhận và lỗi từ công cụ/nhà cung cấp, xử lý nguyên nhân và tiếp tục an toàn theo đúng dự án, phiên bản và trạng thái thanh toán.
- Khi chủ công ty yêu cầu phó giám đốc kiểm tra và hối thúc nhân viên, phó giám đốc phải kiểm tra workflow thực tế, thực hiện các hành động phù hợp trong quyền được giao, tiếp tục những việc có thể xử lý, tự duyệt khi được ủy quyền, và báo rõ việc cần chủ công ty xử lý; không chỉ trả lời bằng văn bản.
- Tạo mẫu workflow n8n phù hợp với công ty làm phim, đưa mẫu vào hệ thống, hướng dẫn sử dụng và kết nối rõ trách nhiệm nhân viên, các bước duyệt, MCP Film Studio; kiểm tra an toàn, quyền, cấu hình và cách triển khai nội bộ.
- Kiểm thử các thay đổi, ghi lại kết quả và đẩy mã cùng nội dung yêu cầu liên quan lên Git.

### Kết quả kiểm tra và giới hạn hiện tại

- C03 của dự án “thế giới lượng tử” có bốn lượt; Film Studio xác nhận lượt mới nhất FAILED do BytePlus HTTP 400 báo đầu vào có thể liên quan hạn chế bản quyền. Khoản giữ credit của lượt mới nhất đã được giải phóng; chưa có số phí thực tế từ nhà cung cấp. Hiển thị lỗi và hướng dẫn kiểm tra quyền, điều chỉnh yêu cầu trong từng ảnh; không tự gửi lại prompt cũ.
- Khi có lệnh kiểm tra/hối thúc, phó giám đốc ưu tiên công việc xếp hàng trong năm phút, giao quản lý kiểm ảnh nhân vật/danh mục đủ điều kiện qua cơ chế kiểm duyệt hiện có và báo việc vướng trong Mailbox. Kết quả văn bản và các tình huống cần xác nhận vẫn chờ người dùng; không tự duyệt khi chưa có cơ chế kiểm chất lượng tương ứng.
- Mẫu n8n trong menu là workflow chạy thủ công đọc công việc công ty qua MCP Liêm Studio. Mẫu không tự duyệt hay gọi MCP Film Studio; cần nhập vào n8n và chọn credential riêng. Máy chủ Liêm chưa cấu hình n8n nội bộ và chủ dự án không trùng tài khoản trên n8n đang chạy, nên chưa gán vào tài khoản n8n đó.

### Rà soát tiếp ngày 18/11/2026

- Đã sửa URL MCP trong mẫu n8n: khi Studio local dùng địa chỉ loopback, mẫu dùng `http://web:8000/mcp` trên mạng Docker chung; có thể đặt `N8N_STUDIO_MCP_URL` cho topology khác. URL cấu hình sai bị từ chối khi tải mẫu. Kiểm thử route mẫu và phân quyền đã đạt.
- Database local hiện vẫn là bản cũ, chưa có bảng theo dõi yêu cầu mở rộng đầu vào; vì vậy chưa đối chiếu được sự cố 79 KB của Minh hoặc trạng thái mới nhất của 05B/06 với production. Cần bản sao SQLite nhất quán cùng artifact từ production để kiểm tra tiếp; không lấy dữ liệu local cũ làm bằng chứng trạng thái production.
- Các bước còn lại quan trọng: bản sao production để chẩn đoán từng công việc, nghiệm thu mẫu n8n trên instance thật, rồi thiết kế adapter chạy/callback có biên nhận trước khi tự động hóa.

| Yêu cầu | Trạng thái có thể xác minh từ source/local |
| --- | --- |
| Đồng bộ production xuống local, kiểm tra Minh dừng 79 KB | Git local đang ở cùng commit với `origin/main` khi rà soát. Database `var/ai-neo.sqlite3` local còn schema cũ, chưa có bảng `studio_input_reviews`; không thể dùng nó để kết luận lượt Minh trên production. Mã mới dừng trước HTTP ở 79.000 byte, lưu yêu cầu duyệt theo nội dung/model/phiên bản, trần cứng 256.000 byte. |
| Vai trò phó giám đốc, giao/hủy/làm lại | Có nhân vật `studio_director`, điều phối kiểm tra workflow và giao quản lý kiểm ảnh/danh mục đủ điều kiện. Có route hủy kế hoạch và làm lại công việc. Kết quả văn bản vẫn cần chủ duyệt; media chưa rõ biên nhận không được tự gửi lại. |
| Model, nhân sự, văn phòng 3D | Có catalog nguồn model, cảnh báo thiếu key và cấu hình model nội bộ cho trò chuyện. Chưa xác nhận thiết lập thực tế trên production. |
| Liêm Coin | Có menu hệ sinh thái, ví chủ/nhân viên, thuê nhân viên bằng coin, chi tiêu tại hàng quán và lãi vay. Cần kiểm tra cân đối và số liệu production trước khi điều chỉnh chính sách lạm phát. |
| Vy/Sơn/Mai và C03/05B/06 | Có luồng MCP ảnh và kiểm tra/đối soát theo phiên bản; C03 đã có biên nhận lỗi BytePlus trong ghi chú trên. Lỗi 400 hạn chế bản quyền chỉ được sửa prompt và tạo thêm tối đa một lượt sau khi khoản giữ đã giải phóng, quyền sử dụng rõ và ngân sách còn đủ. Trạng thái 05B/06 ở production cần dữ liệu mới để xác nhận đã tiếp tục. |
| n8n | Có module liên kết công ty và editor nội bộ, mẫu đọc công việc thủ công. Đã sửa URL MCP trong mẫu cho mạng Docker local; chưa triển khai adapter chạy/callback/đối soát hoặc nghiệm thu production. Xem [kế hoạch n8n](docs/N8N_INTEGRATION_PLAN.md). |

### Bổ sung xử lý BytePlus HTTP 400 ngày 18/11/2026

- Yêu cầu mới: khi Vy gặp `BytePlus HTTP 400: The request failed because the input text may be related to copyright restrictions` (Request id `0217949932810497e031431b40d2024cf18919c414bfdfacf6909`), phó giám đốc đọc brief, đầu vào đã duyệt, prompt và biên nhận; sửa prompt phù hợp mà không đổi sai nhân vật hoặc né bộ lọc; thử lại trong hạn mức, rồi cập nhật skill Vy về các lỗi cần tránh.
- Source đã có luồng này cho **lượt mới** và cho **lượt cũ khi chủ yêu cầu phó giám đốc kiểm tra**: chỉ xếp sửa sau khi biên nhận mua ảnh có trạng thái `released`, chỉ một lần sửa tự động, prompt/mã lượt mới, và luôn kiểm số lượt/credit/ngân sách. Không rõ quyền hoặc phải đổi nội dung đã duyệt thì chờ chủ. Sau khi ảnh sửa tạo thành công, skill Mỹ thuật tăng phiên bản và có thư Mailbox; ảnh vẫn cần duyệt.
- Kết nối Film Studio đọc được dự án “thế giới lượng tử” (`cmwl3rih6001omw239mlnrdj1`): catalog đã duyệt hiện có B05 “Einstein - Photons Hitting Metal”, không có asset C03 đã duyệt; `pendingReviews=0` tại thời điểm kiểm tra. Plugin này không có công cụ đọc biên nhận job tạo ảnh hoặc gọi lượt Seedream có phí. Chưa chạy lại C03 production vì workspace local không có bản sao dữ liệu/biên nhận Liêm Studio production hiện hành. Giá `0 credit · $0.019` là giá chốt hiển thị cho lượt đó; không suy ra phí thực tế BytePlus từ con số này.

### Yêu cầu n8n Docker local, admin quản trị và mẫu cho từng tài khoản (18/11/2026)

- Chạy **một instance n8n bằng Docker trên máy local**, project/network/volume riêng, cổng chỉ bind `127.0.0.1` và dùng khóa mã hóa riêng lưu ngoài Git. Kết nối container web Liêm Studio với n8n qua mạng Docker nội bộ; không dùng n8n Cloud. Không để n8n đụng cổng production đang sử dụng. Cần sao lưu cả volume lẫn khóa mã hóa và thử khôi phục.
- **Chỉ admin Liêm Studio được vào editor n8n** qua Liêm Studio; instance n8n chỉ cấp tài khoản đăng nhập cho admin. User thường không thấy iframe, URL quản trị, API key hoặc credential n8n và không cần tài khoản n8n. Bảo vệ cả truy cập trực tiếp tới n8n bằng xác thực n8n và giới hạn mạng; ẩn iframe trong Studio không đủ để bảo vệ cổng n8n.
- Admin sở hữu **workflow mẫu gốc** có phiên bản. Tạo một workflow thật trong n8n để đọc công việc Liêm Studio qua MCP, dùng node HTTP Request và credential lưu trong n8n; mặc định tắt, không tự duyệt, tạo media hoặc phát sinh phí. Đây là mẫu cho các công ty khác.
- Khi cấp workflow, **admin nhân bản mẫu riêng cho từng tài khoản/công ty** và thay `company_id`, tên, credential scoped cho đúng chủ sở hữu. Lưu `template_id`, `template_version`, `company_id`, `owner_id`, `workflow_id`, nhân viên phụ trách và trạng thái đồng bộ. Mỗi bản sao phải có workflow ID riêng; kiểm tra không đọc dữ liệu chéo công ty. Một user có thể có nhiều công ty/bản sao.
- User chỉ **sử dụng workflow đã được admin cấp trong Liêm Studio**: xem trạng thái, lần chạy, lỗi và biên nhận; nếu có nút chạy thì gọi qua backend Studio với phân quyền chủ công ty, mã yêu cầu duy nhất, chống lặp và đối soát timeout. User không được sửa node, credential, prompt hệ thống hoặc truy cập editor n8n. Các hành động duyệt/chi tiền vẫn phải qua cổng duyệt và biên nhận hiện có của Studio/Film Studio.
- Credential kết nối MCP của mỗi bản sao phải được cấp, xoay vòng và thu hồi theo công ty; không ghi token vào workflow JSON, trang web, log hoặc Git. Khi khóa/chủ công ty bị vô hiệu hóa thì ngừng chạy bản sao. Admin có màn hình cấp lại, kiểm tra kết nối, cập nhật từ mẫu gốc và ngắt liên kết có kiểm soát. Nghiệm thu bằng hai tài khoản, xác nhận cả quyền xem, chạy và cách ly dữ liệu.
- **Đã code và kiểm thử local:** n8n Docker `2.48.4` đang chạy trên cổng loopback, có owner riêng và workflow gốc `liem-studio-master` ở trạng thái tắt. Admin Studio có trang `/admin/n8n` để cấp, bật và thu hồi bản sao theo công ty/nhân sự. Mỗi bản sao dùng token MCP chỉ đọc riêng, credential n8n riêng và webhook ký header; user thường chỉ thấy nút chạy và biên nhận trong Studio. Đã chạy thật từ một bản sao qua webhook n8n → MCP Studio trên mạng Docker với database thử, kết quả `success` và đã thu hồi tài nguyên thử. Key/API/khóa ký ở `var/n8n-studio-local.env` và mật khẩu owner ở `var/n8n-admin-credentials.txt` (0600, ngoài Git). Các key thử cũ đã thu hồi. Web Studio chính chưa được khởi động với cấu hình local và database local chính còn cũ, nên chưa cấp bản sao cho tài khoản thật. Cần kiểm thử backup/khôi phục và thêm execution ID/đối soát tự động trước khi mở workflow có tác dụng phụ hoặc chi phí.
## Đợt triển khai tiếp theo (18/11/2026)

- [x] Đưa n8n vào `compose.yaml` của AI NEO; giữ volume cũ, sao lưu trước khi chuyển, đồng bộ owner n8n với admin gốc bằng bcrypt. Local login HTTP 200; bản sao công ty đã publish và đọc 13 công việc thật qua n8n → MCP.
- [x] Bổ sung biến còn thiếu từ `.env.example` vào `.env`, giữ nguyên giá trị khác; file 0600 và bị Git bỏ qua.
- [x] Tính thâm niên từ mốc `database_meta.created_at` tới hiện tại, không từ ngày tạo nhân viên; DB cũ lấy mốc công ty sớm nhất khi nâng cấp. Local hiển thị 2 ngày theo mốc dữ liệu, hạn mức vay dùng cùng số ngày.
- [x] NPC tạo món/trò mới khi có góp ý cần thêm lựa chọn; model có thể đặt tên sáng tạo, fallback thay đổi theo comment; khi thực đơn đủ 12 món quán thay món tự sáng tạo cũ không có khách đang dùng. Cảnh văn phòng lấy menu thật từ DB.
- [x] Mailbox có nút xóa chuỗi thư đã đọc, kiểm tra chủ công ty và giữ task/workflow receipts.
- [x] Rà quyền UI/API admin/user cho n8n, catalog model, billing và tài khoản; editor và nút cấp workflow chỉ hiện với admin, thao tác backend kiểm tra quyền.
- [ ] Discord: người dùng sẽ nhập webhook tại `/account/discord`. Đã tách `discord-worker` chạy riêng trong Compose để gửi thông báo và đọc lệnh mà không kích hoạt job AI; chỉ đánh dấu đã gửi khi webhook thành công, thất bại sẽ thử lại. Cần webhook thật và nút gửi thử để nghiệm thu tới kênh.
- [x] Nút phó giám đốc trên bản sao n8n chạy sau lượt đọc công việc thành công; giám sát/ưu tiên/giao quản lý kiểm trong chính sách Studio và lưu báo cáo idempotent theo request ID. Đã kiểm thử bằng DB tách riêng; chưa kích hoạt điều hành trên dữ liệu local thật.
- [x] Skill chỉ tăng phiên bản khi nội dung đổi; tự cải tiến cần mẫu lỗi/góp ý đủ căn cứ và giãn tối thiểu 7 ngày sau áp dụng; giữ bản hiện tại và 2 bản cũ, snapshot công việc vẫn đọc được.
- [x] Tách store n8n khỏi `__init__.py`, bỏ hai Compose cũ và các bản sao secret local đã lỗi thời; dùng Webhook và HTTP Request có sẵn. Chưa cần cài community node.
- [x] Chạy 536 kiểm thử toàn dự án: đạt, bỏ qua 1; `git diff --check` và JS syntax đạt. Khôi phục backup n8n sang volume tạm, n8n CLI xuất workflow thành công. Web/n8n và `discord-worker` trong Compose chính đang chạy; worker sản xuất chưa bật để tránh xử lý các việc local cũ ngoài ý định.

## Sửa CI/CD release 63

- [x] Xác định bước `Validate production config` lỗi vì Jenkins secret production chưa có `N8N_INSTANCE_OWNER_PASSWORD_HASH`; các bước deploy phía sau đều bị bỏ qua, chưa thay đổi production.
- [x] Đưa n8n vào profile riêng: local đang bật bằng `.env`, production không bật nếu chưa cấu hình. Khi profile bật, validate yêu cầu đủ encryption key, email admin và bcrypt hash; container cũng từ chối khởi động nếu thiếu. `discord-worker` được kiểm tra cùng các dịch vụ ứng dụng trong production.
- [x] Compose production giả lập không có biến n8n hợp lệ; profile n8n thiếu khóa từ chối khởi động. n8n local khởi động lại, `/healthz` HTTP 200. `bash -n`, Compose config local/production và `git diff --check` đạt; đẩy bản sửa lên Git.
- [x] Lần CI tiếp theo dừng trong `test_deploy_local`: fixture rollback chỉ đếm 3 lệnh Docker, còn script nay gọi thêm `config --services`. Đã sửa kỳ vọng theo đúng thứ tự lệnh, bổ sung `grep` vào môi trường giả và kiểm tra n8n chỉ được khởi động khi profile bật. 8 kiểm thử triển khai đạt cả local và Docker test image của Jenkins; production chưa chạy vì CI dừng ở bước test.
- [x] Release 66 qua test và migration nhưng `start-app` lỗi vì production secret dùng volume n8n local `liem-n8n-preview_n8n_data` với `external=true`; volume này không có trên server và rollback cũng lỗi. `compose.prod.yaml` nay dùng volume riêng `ai-neo-prod-n8n-data`, `external=false`; validate kiểm tra đúng volume và rollback chỉ khôi phục dịch vụ chính để không bị cấu hình n8n cũ chặn. Mô phỏng `prepare`/`validate` với secret lỗi cũ đạt; 9 test triển khai đạt trên host và Docker test image, Compose local/production và `bash -n` đạt.

## Giới hạn CPU Ollama (19/11/2026)

- [x] Rà ảnh `htop`: các dòng `llama-server` cùng model/cổng và cùng mức RAM nhiều khả năng là các luồng trong một tiến trình; RAM hiển thị trên từng dòng không phải RAM cộng dồn. Không có Ollama đang chạy trên Docker local để xác nhận trực tiếp tiến trình trong ảnh.
- [x] Giữ `OLLAMA_NUM_PARALLEL=1`, giới hạn tổng container Ollama mặc định 4 CPU qua `OLLAMA_CPUS` và thêm `num_thread` mặc định 4 cho mọi lệnh Ollama local do AI NEO gửi.
- [x] Ghi biến trong `.env.example`, hướng dẫn giảm thêm và kiểm tra sau triển khai trong README.
- [x] Compose local/production đều đọc trần 4 CPU; 79 kiểm thử chat/NPC và 9 kiểm thử triển khai đạt. Kiểm tra cú pháp Python và `git diff --check` đạt.
- [ ] Xác nhận trên máy production sau khi Compose tạo lại Ollama: `docker stats`, `docker compose exec ollama ollama ps`, và xem nhân viên chat/NPC vẫn phản hồi với tốc độ chấp nhận được.

## CI nhanh và domain n8n (19/11/2026)

- [x] Log được gửi là release 66 ngày 18/11: 537 test đạt, triển khai dừng ở `external volume liem-n8n-preview_n8n_data not found`. Mã hiện tại đã sửa volume production trong `compose.prod.yaml`; log này không chứng minh lỗi mới của bản hiện hành.
- [x] Rút cổng CI còn 64 test liên quan deploy, n8n, quyền, model, giới hạn và Studio; bộ đầy đủ vẫn có thể chạy riêng trên image test. Đã chạy đúng lệnh Docker của Jenkins: 64 test đạt trong khoảng 35 giây.
- [x] Production Compose gán URL editor/webhook `https://n8n.tiemnet.fun/`, HTTPS cookie, proxy hop và origin iframe từ `PUBLIC_BASE_URL`; backend vẫn kết nối `http://n8n:5678`. Cấu hình Compose local/production hợp lệ.
- [x] Ghi hướng dẫn Nginx Proxy Manager: cùng mạng Docker `ai-neo-prod_default`, chuyển tiếp `http://n8n:5678`, DNS/SSL và kiểm tra admin iframe.
- [ ] Chủ máy chủ cấu hình DNS/NPM rồi xác nhận đăng nhập `https://n8n.tiemnet.fun/` và iframe tại `https://congty.tiemnet.fun/admin/n8n`; kiểm tra pipeline sau push triển khai thành công.
