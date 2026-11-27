# Liêm IT, skill hệ thống và menu theo công ty

## Chọn công ty và menu

Menu tài khoản/quản trị nằm ở nhóm chung. Tên công ty là thẻ riêng; chỉ công ty đang chọn mở menu con, có icon nhỏ cho từng chức năng. Rời công ty về trang tài khoản/danh sách thì menu con không hiện. Công cụ **Dựng phim trực tiếp** và **Model phim video** chỉ có ở công ty đã áp dụng cấu trúc phim (`studio_profile`); công ty custom có workflow custom và header điều hành riêng.

## Hai phòng hệ thống mặc định

Công ty mới có **Phòng ISO · Liêm ISO** và **Phòng IT · Liêm IT**. Khi mở database sau nâng cấp, công ty cũ được bổ sung Liêm IT một lần; giữ nguyên ID và dữ liệu nghiệp vụ. Nếu đã có phòng do user đặt tên Phòng IT, hệ thống tạo phòng IT có hậu tố, không nhận phòng user làm phòng hệ thống.

Hai nhân sự/phòng hệ thống không được đổi vai trò, sa thải, tuyển thêm vào vai trò hệ thống hoặc tự nâng cấp skill bằng đề xuất của agent. Chủ công ty có thể gán model văn bản cho phòng ISO/IT tại **Model & nhân sự**. Liêm IT dùng model đã gán khi tư vấn; nếu chưa gán thì dùng tuyến hội thoại local hiện có. Không phát sinh lời gọi model chỉ vì tạo phòng hoặc admin đồng bộ skill.

## Skill nghiệp vụ và skill chung

- **Skill nghiệp vụ:** theo từng công ty/phòng, chủ công ty chỉnh sửa và khôi phục qua lịch sử; agent cải tiến theo model, ngân sách và chế độ chờ duyệt/tự áp dụng đã cấu hình. Tenant khác không đọc/sửa được.
- **Skill ISO và IT:** admin quản lý tại `/admin/system-skills`. Phát hành là bản chung cho tất cả công ty. Trang skill của công ty cho xem bản chung và lịch sử của phòng, không có form chủ công ty tự sửa.
- Admin phát hành trong transaction có kiểm phiên bản. Nếu stale version hoặc JSON mở rộng sai thì không cập nhật một phần. Khôi phục tạo phiên bản mới; không xóa lịch sử.
- Bản mới đồng bộ vào phòng hệ thống của công ty hiện có và được dùng cho công ty tạo sau đó. Các bản ISO riêng cũ được giữ trong lịch sử của phòng khi chuyển sang bản chung.
- Lượt xử lý giữ snapshot skill nghiệp vụ và skill IT theo work ID/purpose; thay bản chung không sửa nội dung của request đã bắt đầu. Lệnh còn chờ được kiểm theo policy hiện hành trước khi gọi model.

## Guard mặc định

Liêm IT có skill chung và lớp kiểm tra server trong `ai_neo/guardrails/`. Các cổng hiện có về ownership, role, CSRF, duyệt, giá/quota, ví và đối soát tiếp tục quyết định có được thực thi hay không. Skill/model không có quyền bỏ qua chúng.

Lớp quy tắc chặn một số yêu cầu rõ ràng về bỏ kiểm soát, xuất credential, né bộ lọc provider, mã độc/đánh cắp dữ liệu và khai thác tình dục trẻ em. Kiểm trước các đường lưu chat, agent/prompt, role/phòng, tuyển dụng, skill, blueprint, giao việc/lịch và các prompt phim trực tiếp liên quan. Kết quả model tạo lệnh hoặc đề xuất skill cũng phải được kiểm trước khi áp dụng. Nội dung đã chặn không được gửi tới model ở các cổng đó.

Đây là kiểm tra các mẫu có độ rõ ràng cao, **không phải bộ phân loại ngữ nghĩa hoàn chỉnh** và không chứng minh rằng mọi nội dung đã đạt policy của mọi provider. Ví dụ nói về phòng chống rủi ro không bị chặn chỉ vì có từ khóa nhạy cảm. Skill IT được đưa vào hướng dẫn xử lý; quyết định/bộ lọc của nhà cung cấp vẫn có hiệu lực. Khi provider từ chối, không được đổi key/model để né bộ lọc hoặc tự gửi lại lượt chưa đối soát.

Tham chiếu để admin rà soát khi dịch vụ thay đổi:

- [OpenAI Usage Policies](https://openai.com/policies/usage-policies/).
- [Google Generative AI Prohibited Use Policy](https://policies.google.com/terms/generative-ai/use-policy).
- [BytePlus ModelArk Content Filter](https://ai.byteplus.com/ark/region%3Aap-southeast-1/docs/Content_Pre-filter).

## Admin bổ sung quy tắc

Trong skill IT có một khối JSON được parser kiểm tra, ví dụ:

```guardrail-rules
{
  "blocked_phrases": ["chiến dịch nội bộ chưa được duyệt"],
  "provider_rules": {
    "openai": ["cụm cần chặn riêng theo cấu hình admin"]
  }
}
```

`blocked_phrases` áp dụng chung; khóa `provider_rules` đối chiếu tên model/host được dùng, và áp dụng bảo thủ khi đầu vào chưa có provider. So khớp cụm sau chuẩn hóa chữ hoa/thường và dấu; không thực thi regex, mã, URL hoặc lệnh trong cấu hình. Mỗi nhóm tối đa 50 cụm, 3–160 ký tự/cụm, tối đa 20 khóa provider. Chỉ admin phát hành; quy tắc bổ sung không vô hiệu hóa guard mặc định hay quyền/ngân sách.

Không đưa key thật vào chat, skill hoặc policy. API key vẫn nhập qua form cấu hình model/credential được bảo vệ.

## Nhật ký và tư vấn

Mỗi dòng có thể mở **Chi tiết** để xem mã quyết định, mã lượt, ID người thực hiện và SHA-256 của đầu vào. Liêm IT nhận tối đa 20 sự kiện metadata gần nhất khi tư vấn, không nhận prompt gốc qua nhật ký. Các kiểm tra chạy trong transaction bị hủy có thể không được lưu; cần đối chiếu lỗi của công việc liên quan.

Kiểm tra quy tắc backend chạy cục bộ, không gọi LLM và không phát sinh phí API. Để phân tích hoặc giải thích nhật ký bằng hội thoại, có thể gán model văn bản local (Ollama) hoặc model giá thấp tại **Model & nhân sự → Phòng ban → Phòng IT**. Chất lượng giải thích phụ thuộc model; quy tắc backend và quyền vẫn được kiểm riêng.

Khi nâng cấp, hệ thống cập nhật có phiên bản hai skill mặc định ISO/IT nếu chúng còn nguyên bản v1. Skill đã được admin chỉnh sửa hoặc phát hành lại được giữ nguyên; admin có thể xem và bổ sung nội dung tại **Skill hệ thống**.

Trang `/companies/{id}/guardrails` chỉ đọc sự kiện của công ty được sở hữu. Nhật ký lưu hash đầu vào, loại hành động, quyết định, lý do và phiên bản IT; không lưu prompt/credential thô. Giao diện ghi **Qua quy tắc**, không coi đó là xác nhận chấp thuận của nhà cung cấp. Các lỗi trong transaction bị hủy còn được thể hiện ở trạng thái lỗi công việc/cải tiến tương ứng.

Nhấn **Trao đổi với Liêm IT** để mở đúng nhân vật trong văn phòng. Chat IT tư vấn và giải thích; không tạo task, tuyển người, sửa skill hệ thống, tăng quyền hay ngân sách qua câu trả lời model.

## Kiểm thử

`tests/test_governance.py` kiểm cấp phòng mới/migration, không chiếm phòng user, bảo vệ admin/CSRF/tenant, phát hành và rollback skill chung, snapshot đang chạy, bảo vệ credential, lệnh đang chờ, chat IT dùng model đúng và menu theo loại công ty. Các bộ test skill, ISO, quyền, quota, chat queue và workflow tiếp tục kiểm những cổng nghiệp vụ hiện có.
