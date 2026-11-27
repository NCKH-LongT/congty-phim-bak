# Hướng dẫn agent cho repository

## Đọc ngữ cảnh trước khi sửa

- Trước mỗi yêu cầu liên quan đến code, cấu hình, vận hành hoặc tài liệu, liệt kê lại các file Markdown trong `docs/` bằng `python scripts/docs_context.py --query "<từ khóa yêu cầu>"`. Danh sách được tạo trực tiếp từ file hiện có, bao gồm tài liệu mới; không dựa vào trí nhớ hoặc một danh mục lưu sẵn.
- Đọc `docs/CAU_TRUC_SOURCE.md` và các tài liệu phù hợp với yêu cầu, đường dẫn code và luồng liên quan. Tìm thêm bằng `rg` khi tên hoặc từ khóa không đủ; đọc phần cần thiết, không cần nạp toàn bộ tài liệu không liên quan vào context. Nếu người dùng chỉ rõ file yêu cầu/thiết kế, đọc thêm file đó.
- Khi có khả năng dùng subagent tùy biến, giao việc khảo sát cho `context_keeper` để tìm tài liệu, kiểm tra chênh lệch và báo bằng chứng trước khi sửa phần phụ thuộc. Nếu không thể dùng subagent, agent chính tự thực hiện đầy đủ các bước này. Agent `context_keeper` không được tự tạo thêm subagent cho cùng công việc.
- Phân biệt tài liệu mô tả hiện trạng, kế hoạch/đề xuất và tài liệu lịch sử; xác minh hành vi bằng source, schema và test. Nếu mâu thuẫn, không coi kế hoạch là tính năng đã chạy. Yêu cầu mới nhất của người dùng và chỉ dẫn hệ thống/developer có ưu tiên cao hơn tài liệu dự án; làm rõ khi thiếu thông tin thật sự cần thiết.
- Tôn trọng thay đổi sẵn có trong working tree. Không tự hoàn tác, ghi đè hoặc công bố dữ liệu người dùng; không đọc/in secret từ `.env`, credential hoặc dữ liệu runtime để lập chỉ mục tài liệu.

## Cập nhật tài liệu sau khi làm việc

- Khi thay đổi hành vi, cấu hình, kiến trúc, API hoặc cách vận hành, cập nhật tài liệu hiện có phù hợp trong cùng thay đổi. Nếu chưa có tài liệu phù hợp và thay đổi cần hướng dẫn lâu dài, tạo file mới trong `docs/` và thêm liên kết ở tài liệu liên quan. Không sửa tài liệu chỉ để ghi nhật ký công việc thông thường.
- Trước khi sửa tài liệu, đọc nội dung liên quan và giữ lại phần do người dùng chỉnh. Ghi rõ tính năng đã triển khai, dự kiến hoặc giới hạn; nêu kiểm thử thực tế, không nhận đã kiểm tra dịch vụ bên ngoài khi chỉ mock. Nếu tài liệu cũ sai, đối chiếu code/test và sửa trong phạm vi công việc.
- Chạy kiểm tra phù hợp với thay đổi và báo rõ lỗi hoặc phần chưa kiểm chứng. Các lệnh kiểm thử và sơ đồ source tham khảo trong `docs/CAU_TRUC_SOURCE.md`.
