# Đồng bộ kế hoạch phim với Film Studio

## Trạng thái tích hợp — 17/11/2026

Liêm's Studio có hàng đợi bền vững, liên kết dự án riêng theo kế hoạch, định tuyến media và giao diện kiểm duyệt. Đã bổ sung **Chọn đích xử lý** để lưu `input.filmTarget` theo từng phiên bản việc của Vy/Hải/Quân; Sơn upload PNG theo chunk và lưu tiến độ để tiếp tục mà không tạo lại ảnh đã lưu. Gateway bổ sung hai công cụ đọc `film_get_import_item_media` và `film_list_timeline_versions`; cần triển khai cả hai repo rồi kiểm tra `tools/list`. **Ảnh nhân vật/video có phí gọi qua gateway Film Studio vẫn chờ khi đặt hạn mức USD hữu hạn**, vì gateway chưa thực thi được trần USD ở provider. Sơn giữ chỗ theo mức dự trù ảnh đã cấu hình trước khi gọi Gemini. Kiểm thử mô phỏng không tạo dự án thật hoặc gọi model có phí.

Worker tự xác định đích trong dự án đã liên kết khi chưa có lựa chọn: tuyến Vy hiện tại xử lý danh sách nhân vật; tuyến video đối chiếu tập và mã shot trong phạm vi kế hoạch; tuyến dựng chọn timeline đã duyệt mới nhất. Khi phạm vi video khớp duy nhất một shot, thông tin được lưu theo revision và chủ công ty xác nhận lượt có phí ngay tại trang công việc Liêm Studio. Công việc video hiện xử lý một shot mỗi lượt: nếu phạm vi khớp nhiều shot hoặc không có shot, hệ thống dừng và báo rõ, không tự chọn một shot bất kỳ. Nút chọn thủ công vẫn có thể dùng để kiểm tra hoặc chỉnh đích trong Liêm Studio. Các điều kiện duyệt, kiểm tra quyền dự án, idempotency và giới hạn ngân sách tiếp tục được áp dụng.

`tools/list` cần được đọc lại sau khi hai ứng dụng triển khai. Hai công cụ đọc mới dùng scope đọc hiện có; scope `film:review` chỉ cần khi người dùng thực hiện duyệt. Công cụ soạn prompt Seedance portrait không tạo ảnh/video. Worker dùng `film_begin_png_upload` → `film_append_png_chunk` → `film_finish_png_upload`, rồi đọc link bằng `film_get_import_item_media`; file vẫn là bản nháp cho tới khi người dùng duyệt ở Liêm Studio, sau đó worker duyệt đúng item sang Film Studio.

Trước một job ảnh/video có phí, Liêm Studio hoặc client khác có thể gọi `film_get_generation_pricing({durationSec})` để xem giá tham khảo BytePlus và giá token Film Studio do admin đặt; gọi `film_get_generation_cost_stats({projectId})` để xem số job, token đã trừ và chi phí USD provider đã thực sự báo. Seedream 5.0 Flash hiện được niêm yết **0,018 USD/ảnh thành công** theo [ModelArk](https://docs.byteplus.com/en/docs/modelark/model-pricing) (kiểm ngày 17/11/2026). Seedance không có một giá cố định cho mọi video: model, độ phân giải và usage thay đổi số tiền. Trường USD thực tế `null` nghĩa là chưa có dữ liệu provider. Hai công cụ chỉ đọc, không tạo media hoặc tự duyệt chi phí.

## Sử dụng tại Liêm's Studio

1. Kết nối tài khoản ở **Model & nhân sự → Film Studio MCP**. Khi cần mở dự án ai-film trên trình duyệt, dùng `webUrl` từ `film_create_project` hoặc gọi `film_get_project_web_links({projectId})` để lấy link tới dự án, Review Inbox, Script Studio và timeline. Người mở link phải đăng nhập ai-film và có quyền với dự án; link không cấp quyền truy cập.
2. Tạo kế hoạch. Quản lý được gửi báo cáo vào Mailbox; worker gọi tạo dự án và lưu `film_project_id` riêng trên kế hoạch. Mã dự án nội bộ dùng gom ngân sách không phải mã Film Studio. Lựa chọn dự án chung trong cấu hình chỉ phục vụ workflow custom cũ.
3. Kế hoạch cũ giữ nguyên cho đến khi bấm **Bật đồng bộ cho kế hoạch này**. Đầu ra đã duyệt được đưa vào hàng đợi; nút kiểm tra tiếp tục chỉ thử các trạng thái chờ, không gửi lại lượt chưa rõ kết quả.
4. Đổi tên/brief tạo bản cập nhật metadata trên cùng dự án. Không sửa đầu vào khi đang gọi, đang theo dõi job hoặc có lượt chưa rõ kết quả. Từng đầu ra chỉ đồng bộ sau duyệt nội bộ, theo đúng phiên bản.
5. Vy tự chuẩn bị mã/tên/prompt, dùng lại ảnh nhân vật đã duyệt hoặc tạo qua công cụ `film_generate_image` (Seedream) trên Film Studio. Xem [luồng duyệt ảnh nhân vật](#ảnh-nhân-vật-tự-chuẩn-bị-và-duyệt). Sơn dùng model **image** được gán cho phòng Mỹ thuật; khai báo **Đơn giá mỗi ảnh** tại cấu hình model (0 nếu thực sự miễn phí). Gemini dùng API native `generateContent`, yêu cầu ảnh 1K; nhận PNG hoặc chuyển JPEG/WebP hợp lệ sang PNG bằng FFmpeg có sẵn trong Docker; endpoint tương thích OpenAI dùng `/images/generations`, PNG `b64_json`. Adapter Sơn giới hạn 50 MiB/PNG, chưa hỗ trợ model chỉ trả URL hoặc ảnh cần ảnh tham chiếu.
6. Linh/Khôi trả tập/cảnh/shot có cấu trúc. Sau khi duyệt tại Liêm Studio, hệ thống đối chiếu revision rồi nhập và duyệt đúng nội dung qua `film_import_approved_episodes`; dừng khi có xung đột. Mai kiểm catalog và gắn asset đã duyệt vào shot. Thiếu ảnh/shot hoặc ảnh tham chiếu chưa duyệt sẽ chờ.
7. Hải gửi tạo video; Quân gửi render qua Film Studio. Khi nhận biên nhận và file MP4, chi tiết công việc có trình phát và nút duyệt; Mailbox/văn phòng nhận trạng thái từ workflow. Duyệt ảnh/kịch bản tại Liêm Studio tự gửi quyết định sang Film Studio theo luồng bên dưới. Take và timeline vẫn có quy trình duyệt riêng.

Thảo (timeline/phụ đề) và Nam (nhạc) vẫn dùng bước chuẩn bị và bàn giao công cụ bên ngoài hiện có. Chưa có adapter tự dựng timeline hoặc tạo nhạc. Không tự phát hành master. Chỉ manifest có URL media và thông tin hợp lệ mới vào hàng chờ duyệt; ứng dụng chưa tự tải toàn bộ video để kiểm tra hình ảnh/nghệ thuật.

### Duyệt một lần tại Liêm Studio

- **Ảnh Vy:** giữ luồng **Chốt ảnh và tiếp tục**; worker đưa đúng candidate vào Inbox rồi duyệt đúng asset version.
- **Ảnh Sơn:** bấm **Duyệt và chuyển bước tiếp** trong công việc hoặc popup văn phòng. Quyết định gắn với run và phiên bản hiện tại; worker gọi `film_review_import_image` cho từng `itemId` đã upload, xác nhận catalog trả đúng asset/version. Không duyệt tất cả ảnh đang chờ trong dự án.
- **Kịch bản Linh và shot Khôi:** nội dung đã xem được gửi qua `film_import_approved_episodes`. API nhập và tạo ScriptVersion APPROVED trong cùng transaction, kiểm `baseRevision`, quyền REVIEWER và toàn bộ phạm vi tập. Kịch bản cũ chỉ có văn bản được giữ nguyên trong một cảnh, không gọi AI viết lại nội dung đã chốt. Kịch bản mới có `episodes` để lưu cảnh/thoại có cấu trúc; Khôi nhận cấu trúc đã chốt để bổ sung shot.
- **Mai ghép ảnh:** lưu snapshot kịch bản sau khi ánh xạ. Duyệt bản ghép tại Liêm Studio sẽ chốt phiên bản có các ảnh tham chiếu đó; nếu snapshot đã đổi thì báo xung đột. Hải chỉ được tạo video khi đồng bộ đầu vào và quyết định duyệt đã thành công.
- Màn hình kết quả và popup **Công việc & kết quả** có khung **Đồng bộ duyệt Film Studio**: đang chờ, đã xác nhận, hoặc nguyên nhân lỗi. Nút **Đồng bộ duyệt sang Film Studio** tiếp tục quyết định đã lưu, không tạo lại ảnh/kịch bản. Việc cũ đã duyệt trước cập nhật cũng dùng nút này. Có thông báo Mailbox và cập nhật qua SSE.
- HTTP chỉ ghi hàng đợi `sync_review`; không chờ MCP. Mất phản hồi/worker khởi động lại sẽ đọc biên nhận ảnh hoặc đối chiếu snapshot kịch bản trước khi tiếp tục. Đổi revision làm yêu cầu cũ hết hiệu lực. Góp ý/từ chối không gửi lệnh approve.
- Cần triển khai **API + MCP Film Studio** có `film_import_approved_episodes` và catalog có `sourceItemId`/`sha256`, cùng phiên bản worker/web Liêm Studio này. OAuth cần `film:review` và quyền REVIEWER trên dự án. Thiếu quyền/công cụ thì quyết định vẫn được giữ; kết nối lại hoặc triển khai xong rồi bấm đồng bộ.

Luồng này không gọi provider sinh nội dung và không thay đổi hạn mức chi phí. Lương/tiến trình nội bộ và biên nhận duyệt từ Film Studio được lưu riêng; media tiếp theo chờ xác nhận bên Film Studio. Take/video và timeline không tự được duyệt bởi nút duyệt ảnh/kịch bản.

### Ảnh nhân vật tự chuẩn bị và duyệt

Mở **Kế hoạch phim → công việc của Vy → Ảnh nhân vật**. Với lượt chưa gửi và gateway có `film_generate_image`, worker dùng luồng mới; không cần user nhập mã/tên hoặc tạo catalog prompt ảnh trước. Lượt cũ đã gửi vẫn được theo dõi theo biên nhận cũ.

1. **Chuẩn bị:** model văn bản của quản lý An hỗ trợ Vy đọc brief/cốt truyện đã chốt và lịch sử góp ý, trả 1–20 hồ sơ gồm tên và prompt. Worker giữ mã của nhân vật cùng tên đã có; nhân vật mới được cấp mã C01, C02… không trùng catalog. Model viết prompt và kiểm ảnh dùng ngân sách văn bản, ghi token/biên nhận trước khi xử lý đầu ra.
2. **Kiểm ảnh có sẵn:** đọc asset catalog của đúng dự án. Chỉ dùng lại nhân vật cùng mã/tên, có version ảnh đã duyệt. Không lấy ảnh nháp làm đầu vào video, không đổi tên một asset khác để khớp kết quả model.
3. **Tạo phần còn thiếu:** gửi `projectId`, `logicalId`, `name`, `type=CHARACTER`, `prompt`, provider/model Seedream và idempotency key riêng cho từng nhân vật/lần tạo. PNG từ Film Studio hiển thị trực tiếp trong thẻ nhân vật. Không gọi Gemini để tạo ảnh nhân vật.
4. **Chọn người duyệt:** mặc định **Tôi xem và duyệt**. Có thể chọn **Ủy quyền quản lý kiểm ảnh và duyệt**, ghi tiêu chí và giới hạn 0–3 lần quản lý yêu cầu sửa cho mỗi nhân vật. Model của An cần đọc được ảnh; quản lý nhận thumbnail thật, kiểm danh tính/phục trang/hình thể/chữ và tiêu chí. Chỉ kết quả đạt đủ tiêu chí mới được chốt. Lỗi model, không chắc chắn hoặc hết số lần sửa sẽ chuyển user duyệt, không tự nhận ảnh đạt.
5. **Chốt hoặc góp ý:** **Chốt ảnh và tiếp tục** ghi quyết định, rồi worker đưa đúng candidate vào Review Inbox và duyệt đúng item. Cần quyền OAuth `film:review`; thiếu quyền thì kết nối lại Film Studio. **Tạo lại theo góp ý** lưu nội dung, người quyết định, mã candidate, mã nhân vật và lần tạo; prompt tiếp theo được sửa từ prompt cũ và toàn bộ góp ý của nhân vật. Bản cũ giữ trong lịch sử, không ghi đè. Ảnh của các nhân vật đã chốt không bị tạo lại khi sửa một nhân vật khác.
6. **Bàn giao:** chỉ khi mọi nhân vật có asset/version đã duyệt, việc Vy mới hoàn thành. Mai nhận đúng phiên bản để ghép shot, sau đó Hải tạo video khi các phụ thuộc (shot, bối cảnh/đạo cụ, kịch bản được duyệt) đã đủ. Bước render cuối vẫn theo timeline và quy trình riêng; có ảnh không đồng nghĩa đã render phim.

Khi ảnh sẵn sàng, công việc chuyển sang trạng thái chờ duyệt. Các thẻ ảnh, lịch sử và trạng thái đồng bộ qua SSE hiện có. Nút duyệt công việc chung không bỏ qua duyệt từng ảnh. Quyết định từ trang cũ hoặc candidate cũ bị từ chối; HTTP chỉ ghi vào hàng đợi, không chờ model/MCP trong request.

Số lượt tạo ảnh áp dụng riêng cho từng nhân vật theo hạn mức kế hoạch (admin không giới hạn). Số lần quản lý tự sửa là một giới hạn riêng, không tăng ngân sách hoặc hạn mức đã được cấp. Model viết/kiểm prompt có hạn mức thử theo từng tác vụ con; tổng chi phí vẫn thuộc ngân sách văn bản chung. **Luồng từng ảnh hiện dùng giá dịch vụ và ví credit:** admin công bố giá USD/tỷ giá tại `/admin/billing`; user giữ credit trước từng ảnh, thu khi có PNG thành công, hoàn giữ khi thất bại. Admin không trừ ví nhưng vẫn kiểm ngân sách kế hoạch. Hạn mức USD của nhánh này theo giá bán đã chốt, còn trần hóa đơn provider của adapter legacy vẫn chưa hỗ trợ. Provider vẫn phải được bật và có key/billing tại Film Studio. Xem [ví credit và PayOS](BILLING_AND_PAYOS.md).

Worker lưu tiến độ trước mỗi thao tác. Có mã job thì chỉ poll job đó; mất phản hồi lúc tạo mà chưa lưu mã job thì dừng đối soát. Mất phản hồi lúc duyệt sẽ đọc lại Inbox/catalog và đúng version trước khi tiếp tục, không tạo ảnh mới. Kiểm thử dùng gateway/model giả lập, không phải bằng chứng đã tạo ảnh có phí trên production.

### Quản lý tự chuẩn bị catalog bối cảnh / đạo cụ

**B** là bối cảnh (background), **P** là đạo cụ (prop). Sơn cần mã B01/P01… và prompt trong catalog đã duyệt trên **đúng dự án Film Studio** trước khi tạo PNG. Bản bàn giao văn bản qua `film_sync_plan_artifact` chỉ là bản nháp; việc đồng bộ thành công chưa có nghĩa catalog đã tồn tại.

Nếu `film_get_image_prompt_catalog` trả `configured:false`, worker thực hiện:

1. Dùng model văn bản của An đọc đầu vào đã duyệt, soạn danh mục tối đa 40 mục. Mỗi mục phải có mã nguồn công việc và trích dẫn nguyên văn để kiểm tra căn cứ; hệ thống cấp mã B/P ổn định.
2. Lưu tài liệu và hash vào `studio_catalog_drafts`, gửi bản nháp bằng `film_submit_image_prompt_catalog` với khóa chống trùng cố định. Không gọi model tạo ảnh ở bước này.
3. Đọc `film_get_review_context`, đối chiếu dự án, nội dung và revision gốc. Nếu chế độ duyệt công việc là **Tự động**, An kiểm tra chất lượng bằng model văn bản; chỉ khi đạt mới gọi `film_review_generated_content` với `action=approve`. Nếu **Thủ công**, hoặc kiểm tra chưa đạt, bản nháp hiện trong popup để user **Duyệt danh mục B/P**, **Giao quản lý kiểm tra & duyệt**, hoặc **Từ chối danh mục**.
4. Đọc lại biên nhận `APPROVED` và catalog đúng revision/mã/tên, rồi Sơn mới kiểm ngân sách ảnh, tạo PNG bằng model ảnh của phòng và upload. Kiểm duyệt catalog và kiểm duyệt ảnh là hai bước riêng.

Model soạn/kiểm danh mục tính vào ngân sách văn bản và số lượt thử hiện có; ảnh vẫn dùng ngân sách media. Thiếu model, quyền OAuth `film:review`, công cụ hoặc ngân sách thì thông báo cụ thể trong công việc và Mailbox quản lý. Kết nối thiếu scope cần được kết nối lại bằng tài khoản có quyền duyệt trên dự án Film Studio.

Luồng tự tạo này áp dụng khi **chưa có catalog**. Catalog đã có nhưng thiếu B/P cần bổ sung trên Film Studio để giữ mã, prompt và dữ liệu C/F hiện có. Nếu bản nháp bị từ chối, sửa đầu vào và tạo phiên bản công việc mới. Worker lưu góp ý và biên nhận; mất phản hồi lúc gửi dùng lại khóa chống trùng, mất phản hồi lúc duyệt đọc lại trạng thái trước khi tiếp tục. Lượt gọi model chưa rõ chi phí vẫn phải đối soát.

### Xem và duyệt ngay trong văn phòng 3D

- Thanh công cụ văn phòng: **📋 Kết quả phòng ban** → chọn phòng ban → chọn công việc.
- Popup nhân viên: bấm tiêu đề **📋 Công việc & kết quả ↗**, hoặc bấm **Xem kết quả / duyệt tại đây** trên từng việc workflow.
- Liên kết kết quả workflow trong Mailbox cũng mở popup này.

Popup hiển thị nội dung, ảnh/video có sẵn, lịch sử, danh mục B/P và các nút duyệt/góp ý/chạy lại tương ứng với trạng thái. Quyết định gửi qua cùng API xác thực/CSRF và kiểm tra phiên bản như trang công việc. Sau khi duyệt, văn phòng, Mailbox và kết quả được làm mới mà không chuyển trang. SSE và kiểm tra định kỳ khi popup mở cập nhật trạng thái; nội dung góp ý đang nhập được giữ lại. Cấu hình/kết nối hoặc xác nhận riêng vẫn có liên kết mở tab mới khi cần.

### Chọn đích xử lý trong kế hoạch

Mở **Kế hoạch → Dự án Film Studio → Chọn đích xử lý**:

- **Nhân vật cho Vy — luồng cũ**: chọn mã Cxx có trong catalog đã duyệt nếu gateway chỉ hỗ trợ `film_generate_character_images`. Luồng mới tự chuẩn bị hồ sơ qua `film_generate_image` như mô tả ở trên.
- **Shot video cho Hải**: chọn shot theo tập/cảnh; cấu hình Seedance, model (trống = model của Film Studio), thời lượng, độ phân giải, tỷ lệ và âm thanh. Prompt/ảnh tham chiếu được Film Studio lấy từ shot và kiểm trước khi gọi provider.
- **Timeline cho Quân**: chọn một phiên bản có trạng thái `APPROVED`.

Đọc lựa chọn không gọi model. **Lưu đích và tiếp tục khi đủ điều kiện** cho phép worker chạy theo ngân sách/chế độ duyệt của kế hoạch. Lượt cũ của Vy và lượt Hải/Quân xử lý **một đích**; luồng mới của Vy xử lý danh sách nhân vật. Sơn vẫn xử lý danh sách B/P của dự án. Đích không tự chuyển sang phiên bản công việc mới và không đổi khi đã gửi tạo media, đang chạy hoặc chưa rõ kết quả. Dự án mặc định của công ty không ảnh hưởng liên kết riêng này.

Thông báo chờ của gateway (thiếu catalog, chưa duyệt, trần USD chưa hỗ trợ…) được giữ nguyên trên công việc và Mailbox quản lý. Gateway từ chối trước khi tạo job thì bỏ giữ chỗ ngân sách của lần gửi đó; không coi là chi phí đã phát sinh.

### Cấu hình Gemini và làm lại công việc ảnh

- **Vy — nhân vật:** mở công việc → **Ảnh nhân vật**, chọn user hoặc quản lý duyệt. Lượt mới tự chuẩn bị hồ sơ, kiểm ảnh có sẵn rồi gửi Seedream qua Film Studio. Nếu còn lượt legacy đã gửi, tiếp tục theo mã job đó. Đổi model phòng không thay tuyến Seedream của Vy. Giới hạn USD hữu hạn vẫn có thể khiến gateway chờ; không tự bỏ hạn mức để chạy.
- **BytePlus HTTP 400 về hạn chế bản quyền ở ảnh Vy:** sau khi Film Studio xác nhận job `failed` và khoản giữ credit đã được giải phóng, phó giám đốc dùng model văn bản của vai trò `studio_director` (hoặc An) để đọc brief, đầu vào đã duyệt, prompt cũ và lỗi. Nếu có thể viết mô tả nguyên bản mà vẫn giữ đúng nhân vật và quyền sử dụng rõ ràng, worker tạo tối đa **một lượt ảnh mới** với prompt và mã idempotency khác; ngân sách, credit và số lượt vẫn được kiểm tra trước khi gửi. Nếu quyền ảnh tham chiếu chưa rõ, phải đổi danh tính/tạo hình đã chốt, thiếu model/ngân sách, hoặc lượt sửa cũng bị từ chối, công việc chờ chủ công ty. Biên nhận, giá chốt và lỗi lượt cũ vẫn hiển thị trong **Lượt ảnh trước**. Khi lượt sửa tạo ảnh thành công, phó giám đốc lưu quy tắc tránh lặp lỗi vào phiên bản mới của skill Mỹ thuật và báo Mailbox. Việc tạo ảnh thành công không tự duyệt ảnh; ảnh vẫn qua bước kiểm tra hiện có. Lệnh kiểm tra/hối thúc phó giám đốc cũng có thể xếp lại lượt lỗi cũ khi biên nhận của lượt đó đã được đối soát `released`.
- **Sơn — bối cảnh/đạo cụ:** thêm mẫu `gemini-3.1-flash-lite-image`, nhập key trong **Model & nhân sự**. Nếu phòng Mỹ thuật đang gán model văn bản hoặc đã đánh dấu nhầm `gemini-3.1-flash-lite` thành loại ảnh, quản lý sẽ tự phân model ảnh riêng cho công việc theo quy tắc bên dưới. Có thể tiếp tục dùng nút **Cấu hình Gemini tạo ảnh cho Sơn → Dùng Gemini tạo ảnh** để sửa kết nối thủ công khi chưa bắt đầu bộ ảnh.
- Gemini ảnh cần tài khoản được phép dùng model và bật thanh toán. Theo [giá Google ngày 17/11/2026](https://aistudio.google.com/docs/pricing#gemini-3.1-flash-lite-image), ảnh 1K có giá đầu ra tham khảo **$0,0336**, cộng token đầu vào. Mẫu đặt **$0,05/ảnh làm mức dự trù**; bạn có thể sửa theo giá thực tế. Đây không phải hóa đơn đã xác minh hay trần chi phí do Google thực thi.
- Sơn đọc các mã Bxx/Pxx và prompt đã được Film Studio cho phép dùng, tạo PNG, lưu file/phiên bản asset rồi upload bản nháp. Token Gemini và chi phí dự trù của từng ảnh xuất hiện trong thống kê theo nhân viên/model; không cộng đơn giá token văn bản vào đơn giá ảnh lần nữa.
- Sau khi sửa đầu vào, kết nối hoặc model, mở công việc đang chờ → **Làm lại / tiếp tục công cụ**. Lỗi trước khi gửi được kiểm tra lại; job đã có mã Film Studio được theo dõi lại; PNG đã lưu được dùng tiếp để upload. Nút không tạo thêm operation hoặc gọi model ngay trong HTTP request.
- Nếu lượt gọi đã gửi nhưng chưa biết có tạo ảnh/tính phí hay không, hệ thống không tự gọi lại. Lỗi DNS được xác nhận chưa gửi có thể thử lại; timeout sau khi gửi không được coi là chưa tính phí. Chủ công ty có thể xác nhận tạo một lượt mới cho đúng ảnh lỗi theo cơ chế giữ dự phòng cả hai lượt dưới đây; thao tác này không xác nhận chi phí thực tế và không bỏ qua duyệt ảnh.

### Gemini không trả PNG / khôi phục một ảnh lỗi

Thông báo cũ **“Gemini chưa trả đúng một PNG”** chỉ cho biết adapter không tìm thấy đúng một part `inlineData.mimeType=image/png`. Nó chưa phân biệt được ảnh JPEG/WebP, ảnh bị chặn, hết token hoặc phản hồi chỉ có chữ. Lượt cũ không lưu response nên không thể suy ra nguyên nhân hay khẳng định không tính phí.

Adapter hiện nhận đúng một ảnh cuối (bỏ qua thought parts), hỗ trợ tên trường camelCase/snake_case và chuyển JPEG/WebP hợp lệ sang PNG. Không tải URL do model trả về. Chuyển đổi dùng FFmpeg/ffprobe đã có trong image Docker, giới hạn dung lượng, kích thước, thời gian và chỉ đọc file cục bộ. Chạy ngoài Docker cần cài hai công cụ này để nhận JPEG/WebP. Không đổi model hay tắt bộ lọc an toàn để ép tạo ảnh.

Worker lưu phản hồi cuối và SHA-256 trước khi giải mã, đồng thời ghi token và chi phí **ước tính** một lần. Phần **Phản hồi tạo ảnh bối cảnh / đạo cụ** trong trang công việc và popup văn phòng hiển thị mã phản hồi, MIME, `blockReason` và `finishReason`. Các mã `NO_IMAGE`, `IMAGE_SAFETY`, `MAX_TOKENS` có ý nghĩa khác nhau; tham khảo [GenerateContentResponse của Google](https://aistudio.google.com/api-reference/generate-content). Không hiển thị base64, key hoặc thought parts trong log.

- **Có phản hồi đã lưu:** **Làm lại / tiếp tục công cụ** chỉ giải mã lại phản hồi của ảnh lỗi. Nếu thành công, worker tiếp tục các ảnh còn chờ theo ngân sách; không gọi lại ảnh đã có biên nhận. Khởi động lại worker sau khi lưu phản hồi cũng dùng dữ liệu đã lưu.
- **Cần tạo một lượt mới / lượt cũ không còn phản hồi:** mở **Công việc & kết quả → công việc Sơn → Phản hồi tạo ảnh bối cảnh / đạo cụ**. Tick xác nhận giữ dự phòng lượt cũ, bấm **Tạo lại P01/B01 và tiếp tục bộ ảnh**. Worker chỉ gửi lại mục đó; các ảnh đã lưu dùng lại, các mục chưa tạo giữ nguyên. Hệ thống cộng đơn giá ảnh vào khoản giữ chỗ, kiểm ngân sách và số lượt trước khi xếp hàng; không tự nâng hạn mức. Ví dụ 7 ảnh × $0,05 đang giữ $0,35; tạo lại một ảnh giữ tổng $0,40, chưa xác nhận hóa đơn lượt cũ bằng 0.
- **Bị chặn nội dung:** sửa prompt/đầu vào và duyệt phiên bản mới. Nút tạo lại cùng prompt bị chặn không được phép. Duyệt catalog và ảnh vẫn áp dụng.

Quyết định gắn với chủ công ty, đúng job/phiên bản/mã ảnh và hash tiến độ. Gửi trùng hoặc form cũ bị từ chối; HTTP chỉ xếp hàng, không gọi Gemini. Quản lý nhận báo cáo và giữ lịch sử lượt cũ. Hạn mức user áp dụng riêng từng mã B/P, admin không giới hạn lượt nhưng vẫn kiểm ngân sách.

### Quản lý tự xử lý chọn nhầm model ảnh

Áp dụng cho việc tạo **bối cảnh/đạo cụ của Sơn**, trước khi giữ ngân sách hoặc bắt đầu bộ ảnh. [Google phân biệt model tạo ảnh `gemini-3.1-flash-lite-image`](https://ai.google.dev/gemini-api/docs/models/gemini-3.1-flash-lite-image) với model văn bản `gemini-3.1-flash-lite`.

1. Phó giám đốc đang hoạt động (hoặc An) ưu tiên model ảnh đã cấu hình **trong cùng công ty**, có key cần thiết và đơn giá; ưu tiên mẫu Gemini ảnh nói trên.
2. Nếu chưa có model ảnh dùng được nhưng kết nối Google hiện tại có key, quản lý tạo **kết nối ảnh riêng**, dùng key Google của chính kết nối đó và mức dự trù mặc định **$0,05/ảnh**. Model văn bản và phân công model phòng ban được giữ nguyên. Kết nối mới xuất hiện trong **Model & nhân sự** để chủ công ty cập nhật key/đơn giá.
3. Lựa chọn gắn với công việc/phiên bản và được lưu bền vững; khởi động lại không tạo thêm kết nối hay báo cáo trùng. **Mailbox** có báo cáo model cũ → mới, đơn giá và link công việc; **Log agent** ghi quyết định của quản lý. Đây là quy tắc xử lý cấu hình, không gọi thêm LLM để quyết định.
4. Worker tiếp tục kiểm tra catalog, API key, ngân sách ảnh và hạn mức xử lý. Không tăng ngân sách hoặc bỏ bước duyệt ảnh. Thiếu key, thiếu model phù hợp hoặc thiếu quản lý thì chờ bổ sung và báo qua mailbox.
5. Công việc đang chờ cấu hình được kiểm tra lại trong vòng khoảng 5 phút khi worker hoạt động; có thể bấm **Làm lại / tiếp tục công cụ** để kiểm tra sớm. Nếu provider từ chối quyền/billing hoặc phản hồi chưa rõ kết quả sau khi gửi, không tiếp tục đổi model rồi gửi lại tự động.

Không dùng key từ công ty khác, không đổi model giữa một bộ ảnh đã có tiến độ, không tạo lại ảnh đã lưu. Tuyến ảnh nhân vật của Vy vẫn dùng Film Studio/Seedream. Chi phí Gemini của Sơn thuộc kết nối Google đã cấu hình, không thu qua ví credit Seedream.

### Khôi phục upload PNG

Trước khi gọi model, worker kiểm đủ công cụ chunk và công cụ đọc link. Mỗi ảnh được lưu file, checksum SHA-256 và phiên bản asset trước upload. Nếu mạng ngắt, worker mở lại phiên upload với **cùng file, prompt và idempotency key**, không tạo ảnh thay thế. Mỗi chunk tối đa 192 KiB, có kiểm thứ tự xác nhận. Biên nhận upload đã lưu sẽ được dùng để đọc lại link PNG thay vì upload lại. Link có hạn sử dụng.

Nếu gián đoạn trong lúc gọi model và chưa lưu được PNG, vẫn dừng `uncertain` để quản lý đối soát. Không suy luận là miễn phí hoặc tự gọi lại. Model/đơn giá của bộ ảnh được giữ trong tiến độ; nếu thay model/giá giữa chừng, phần chưa tạo sẽ chờ kiểm tra.

### Tạo / liên kết lại dự án

Mỗi kế hoạch có nút **Tạo / liên kết lại dự án** trong khung **Dự án Film Studio**. Khi chưa có liên kết, quản lý gửi lại đúng mã yêu cầu và payload tạo ban đầu để gateway trả dự án đã tạo nếu lượt trước bị gián đoạn. Bấm nhiều lần không tạo thêm operation. Khi đã có liên kết, worker chỉ đọc kiểm tra đúng dự án đó; nếu bị xóa/mất quyền, quản lý báo Mailbox để kiểm tra, không thay dự án của các asset/job đang có.

Khi nhân viên chưa có dự án, hệ thống tự giao quản lý tạo dự án và gửi báo cáo vào Mailbox. Lỗi kết nối trước khi gửi thao tác tạo được lên lịch lại có giới hạn (tối đa ba lần thực thi tự động, có thời gian chờ). Lượt ghi chưa rõ kết quả cần nút trên; nút này không gửi lại việc tạo ảnh/video. Cần OAuth hợp lệ và gateway hỗ trợ idempotency theo hợp đồng.

### Nhân viên tự sửa phiếu bàn giao

- Thiếu mã việc/dự án/phiên bản/người nhận: bổ sung từ công việc và người nhận tiếp theo trong workflow, không tốn thêm token. Thông tin sai rõ ràng không được tự đổi nhãn để bàn giao.
- JSON sai hoặc thiếu nội dung: thử sửa bằng model được gán **một lần cho mỗi phiên bản**, giữ ngữ cảnh và phản hồi cũ; vẫn kiểm ngân sách, lượt thử và tài nguyên. Nếu vẫn lỗi hoặc bị chặn hạn mức, gửi báo cáo quản lý trong Mailbox.
- Worker tự kiểm tra các lỗi phiếu cũ có phản hồi thành công đã lưu. Giữ phản hồi gốc, chi phí và lịch sử sửa; không đếm lại token khi dùng lại kết quả. Không tự đối soát lượt provider còn `uncertain`.
- Câu hỏi thiếu đầu vào vẫn chờ người dùng; đầu ra hợp lệ tiếp tục theo chế độ duyệt đã cấu hình. Nhân vật/bối cảnh/đạo cụ bàn giao **ảnh PNG**, có mã asset và phiên bản; file sau upload vẫn là bản nháp chờ duyệt.

## Hợp đồng công cụ Film Studio

Các tên/schema dưới đây đã được thêm vào source gateway ai-film. Chỉ xem là sẵn sàng trên production sau khi triển khai migration, API, gateway và đọc lại `tools/list`. MCP phải công bố đủ trường trong `inputSchema.properties`; nếu schema thiếu/khác, worker dừng và báo quản lý. Kết quả là JSON object trong `structuredContent` hoặc text JSON của MCP; lỗi dùng `isError` và nguyên nhân rõ ràng. Bản nháp artifact không tự trở thành kịch bản/catalog đã duyệt.

| Công cụ | Input | Output tối thiểu |
| --- | --- | --- |
| `film_create_project` | `name`, `brief`, `sourcePlanId`, `idempotencyKey` | `{projectId, name, webUrl}`; dự án thuộc tài khoản/workspace đã cấp OAuth |
| `film_get_project_web_links` | `projectId` | `{projectId, webUrl, links}`; link web cho các khu vực dự án, chỉ trả sau khi kiểm quyền đọc |
| `film_update_project` | `projectId`, `name`, `brief`, `scope: {episode, shot_group, shot}`, `sourcePlanId`, `sourceRevision`, `idempotencyKey` | `{projectId, receiptId}`; chỉ cập nhật metadata đúng phiên bản |
| `film_sync_plan_artifact` | `projectId`, `sourcePlanId`, `sourceJobId`, `sourceRunId`, `inputRevision`, `kind`, `content`, `internalReview`, `idempotencyKey` | `{projectId, receiptId, status: "draft"}`; lưu bản nháp bất biến gắn nguồn |
| `film_generate_character_images` | Các trường tạo media bên dưới, thêm `provider: "seedream"` | Biên nhận job; kết quả cuối có `provider: "seedream"` và PNG thật |
| `film_create_video` | Các trường tạo media | Biên nhận job và MP4 take thật theo shot/asset đã duyệt |
| `film_render_project` | Các trường tạo media | Biên nhận job và MP4 master từ timeline/take được phép sử dụng |
| `film_get_generation_job` | `projectId`, `jobId` | Trạng thái, biên nhận, file và chi phí đã xác minh nếu có |
| `film_begin_png_upload` | `projectId`, `catalogCode`, `variant`, `prompt`, `description`, `size`, `sha256`, `idempotencyKey` | `{uploadId, chunkBytes, expiresInSeconds}` |
| `film_append_png_chunk` | `uploadId`, `index`, `base64` | `{uploadId, nextIndex}` — xác nhận tuần tự |
| `film_finish_png_upload` | `uploadId` | `{itemId, batchId, mediaState: "READY", reviewStatus}` — bản nháp |
| `film_get_import_item_media` | `projectId`, `itemId` | `{projectId, itemId, url}` — link PNG có hạn, kiểm quyền/đúng dự án |
| `film_list_timeline_versions` | `projectId` | `{projectId, versions: [{id, versionNo, status, ...}]}` — client chỉ chọn `APPROVED` |

### Tạo media và theo dõi kết quả

Các trường chung:

```json
{
  "projectId": "external-project-id",
  "sourcePlanId": "local-plan-id",
  "sourceJobId": "local-job-id",
  "inputRevision": 1,
  "input": {"brief": "gói ngữ cảnh và đầu ra phụ thuộc", "filmTarget": {"catalogCode": "C01"}},
  "idempotencyKey": "durable-operation-id",
  "budgetUsd": 2.5
}
```

`input` là toàn bộ gói ngữ cảnh từ `studio_job_context`, có đầu ra các bước trước; không dùng ID do model suy đoán làm địa chỉ dự án. `budgetUsd=null` nghĩa là người dùng để trống hạn mức; `0` không được chi phí. Dịch vụ phải giữ và kiểm hạn mức trước khi gọi nhà cung cấp; vượt ngân sách phải trả trạng thái chờ, không âm thầm tính phí.

Adapter ai-film chỉ chạy media khi `input.filmTarget` chỉ rõ `catalogCode` (`Cxx`) cho Seedream, `shotId` và `request` provider cho take, hoặc `timelineVersionId` cho render. Worker lấy các ID này từ lựa chọn đã lưu theo job/phiên bản/dự án; thiếu lựa chọn sẽ chờ trước khi gửi thao tác tạo media. Khi `budgetUsd` là số hữu hạn, ảnh/video có phí cũng chờ vì khóa hạn mức USD chưa được thực thi ở provider. Không xem trạng thái chờ là đã tạo file hay đã tính phí. Tool `film_get_generation_job` chỉ trả file của job đã có; URL media ký hạn 7 ngày.

```json
{
  "projectId": "external-project-id",
  "jobId": "generation-job-id",
  "status": "succeeded",
  "actual_duration": 6.0,
  "actualCostUsd": 0.12,
  "files": [
    {"url": "https://media.example/take.mp4", "kind": "mp4", "asset_id": "asset-id", "version": "1"}
  ]
}
```

Trạng thái: `queued`, `running`, `waiting_review`, `succeeded`, `failed`. `jobId` bắt buộc khi đang xử lý và khi thành công. Chỉ trả file khi thực sự tạo xong, URL HTTPS truy cập được bằng trình duyệt của người duyệt. Video/master cần `actual_duration` hữu hạn, dương; ảnh nhân vật cần `provider=seedream`. Mỗi file phải giữ đúng asset/version. Nếu chưa biết chi phí thì bỏ `actualCostUsd`; không điền 0 giả. Lỗi cuối trả `failed`, `error`, chi phí đã xác minh nếu có; lỗi đọc tạm thời chỉ được poll lại job cũ.

### Xử lý nội dung, catalog và duyệt

- `film_sync_plan_artifact` nhận các `kind`: `brief`, `story`, `script`, `shots`, `characters`, `environment`, `package`, `takes`, `edit`, `music`, `master`. `content` là chuỗi nguyên bản: JSON bàn giao, văn bản, hoặc manifest nguồn ngoài. Lưu nguyên bản và chuyển sang bản nháp thích hợp; không đưa JSON tùy ý vào parser screenplay vốn đòi định dạng riêng.
- Film Studio cần chuyển brief/story/script đã gửi thành bản nháp kịch bản và catalog C/B/P có mã ổn định để người dùng duyệt **trước bước vẽ**. Không chờ bước Mai mới tạo catalog: Mai nằm sau hai nhánh mỹ thuật. Nếu chưa đủ catalog/prompt, trả yêu cầu bổ sung để người dùng duyệt/hoàn thiện trên Film Studio.
- Luồng nhân vật mới dùng `film_generate_image` với hồ sơ và prompt đã chuẩn bị; ảnh tạo ra vẫn là candidate cần duyệt trước khi thành asset. Luồng `film_generate_character_images` cũ tiếp tục yêu cầu catalog được phép dùng. Sơn đọc `film_get_image_prompt_catalog` và `film_compose_image_prompt` cho các mã Bxx/Pxx đã duyệt, tạo ảnh bằng model phòng rồi upload PNG nháp.
- Với shot có `episodes`, client dùng công cụ đã có: `film_get_script_transfer` → `film_get_asset_catalog` → `film_preview_episode_import` → `film_import_episodes`, giữ `baseRevision`, `mode=merge`, `autoMapAssets=true`. Preview phải có `revisionMatches=true` và `assetMapping.unresolved=[]`, `unresolvedCount=0`. Mai xem `film_preview_asset_mapping`: nếu ảnh đã có hint rõ ràng thì dùng `film_map_script_assets`; nếu còn shot thiếu ảnh, Mai dùng model văn bản được gán cho Mai (hoặc An) để chọn mã trong catalog đã duyệt, đóng đinh `versionId`, xem trước bằng `film_preview_episode_import`, rồi nhập bản nháp với `mode=override`, `autoMapAssets=false`. Chỉ chuyển sang duyệt nội bộ khi Film Studio trả đủ liên kết ảnh đúng phiên bản cho mọi shot; không tự duyệt kịch bản hay ảnh.
- Tên ảnh tham chiếu phải khớp catalog thật; không tự bịa version/ID. Trước tạo video, dịch vụ kiểm lại kịch bản, tập/shot và các phiên bản asset đã duyệt. Trước render, kiểm timeline khóa và take được duyệt. `internalReview=approved/auto_passed` chỉ là thông tin nội bộ, không cấp quyền duyệt thay người dùng bên Film Studio.

### Yêu cầu vận hành của API mới

- Idempotency bền vững: cùng khóa và cùng payload trả cùng dự án/job/biên nhận, kể cả server restart; cùng khóa nhưng payload khác trả conflict. Nút tạo/liên kết lại chỉ gửi lại yêu cầu **tạo dự án** với khóa/payload cũ. Các thao tác ghi media chưa rõ kết quả vẫn dừng; cần API tra cứu theo `idempotencyKey` để đối soát media tự động về sau.
- Mọi thao tác kiểm quyền chủ dự án qua OAuth, kiểm `projectId` và nguồn kế hoạch. Client xin `film:read film:draft`, thêm `film:review` nếu gateway công bố hỗ trợ và người dùng đồng ý khi kết nối lại. Ảnh nhân vật chỉ được worker chốt theo quyết định user hoặc ủy quyền quản lý được lưu riêng, kèm tiêu chí/QC/lịch sử; các loại duyệt khác không kế thừa quyền này. Quyền gọi tool không thay thế xác nhận chi phí/ngân sách. Xem [khả năng gateway hiện tại](PROJECT_AND_EXTERNAL_AI_MCP.md) và nút **Kiểm tra kết nối & công cụ** trong cấu hình công ty.
- Worker và bảng sản xuất dùng phiên chunk tối đa 192 KiB mỗi lần, tối đa 50 MiB mỗi PNG; không còn phụ thuộc việc gateway/proxy chấp nhận JSON chứa cả ảnh. Source gateway hiện đặt JSON 6 MB, nhưng mỗi call chunk chỉ khoảng 256 KiB base64. `film_upload_asset_binary` vẫn tương thích client cũ, worker kế hoạch không dùng nữa.
- Giữ lịch sử prompt, model, version và chi phí. Liêm's Studio giữ chỗ ngân sách media trong SQLite; chi phí ảnh Sơn theo đơn giá cấu hình là ước tính, chưa phải biên nhận nhà cung cấp. Ảnh Sơn được ghi vào thống kê sử dụng với nguồn `film_image`, gồm token nếu provider trả về và mức dự trù mỗi ảnh. Media tạo qua Film Studio không tự quy đổi thành token.
- Hàng đợi mới có giới hạn worker/job theo user. Job media đang chạy ngoài vẫn giữ slot, poll không gọi tạo lại. Admin dùng chính sách không giới hạn như hiện có.

## Vị trí source

`ai_neo/film_sync/` chứa schema, store ghép các mixin `queue.py`/`results.py`/`budgets.py`, client kiểm capability, worker, adapter media/scenery, schema shot và panel HTML. Các test chia thành `tests/test_film_plan_sync.py` (dự án, hàng đợi, import), `tests/test_film_media_sync.py` (media, ngân sách, khôi phục PNG) và `tests/test_film_targets.py` (đích xử lý, quyền sở hữu, phiên bản); dùng fixture chung trong `tests/support/film_sync.py`. Xem [bản đồ module](CAU_TRUC_SOURCE.md). Không coi kiểm thử mô phỏng là bằng chứng đã chạy media trả phí trên production.
