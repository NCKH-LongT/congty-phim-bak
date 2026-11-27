# Agent ngữ cảnh tài liệu cho Codex

Repository có agent `context_keeper` tại `.codex/agents/context_keeper.toml` và quy tắc chung trong `AGENTS.md`. Agent này giúp người sửa code tìm hiểu tài liệu và source trước khi thay đổi, phát hiện tài liệu bị ảnh hưởng, và cập nhật tài liệu khi được giao.

## Cách hoạt động

1. Với yêu cầu liên quan tới repository, chỉ dẫn chung yêu cầu quét lại các file Markdown trong `docs/` và đọc `CAU_TRUC_SOURCE.md` cùng tài liệu liên quan.
2. Nếu môi trường Codex hỗ trợ agent tùy biến, agent chính có thể giao `context_keeper` khảo sát rồi nhận báo cáo. Nếu không hỗ trợ hoặc không thể gọi agent con, agent chính tự làm các bước tương tự theo `AGENTS.md`.
3. Agent đối chiếu tài liệu với code và test; phân biệt tài liệu kế hoạch, tài liệu lịch sử và chức năng thực tế. Yêu cầu mới của người dùng có ưu tiên so với nội dung cũ trong tài liệu.
4. Khi thay đổi chức năng hoặc cách vận hành, cập nhật tài liệu phù hợp; tạo file mới khi thực sự cần và liên kết từ tài liệu liên quan. Không tự ghi đè thay đổi riêng của người dùng.

Agent là cấu hình phục vụ **công việc lập trình với Codex**, không phải nhân viên mới trong ứng dụng Liêm Studio và không tự chạy chỉ vì server/worker của ứng dụng được khởi động. Việc agent con được gọi phụ thuộc phiên làm việc và quyền sử dụng tính năng; quy tắc đọc tài liệu của agent chính vẫn nằm trong repository. Để công cụ nhận cấu hình mới, hãy mở lại workspace hoặc bắt đầu phiên Codex mới nếu phiên hiện tại chưa thấy agent.

## Tìm tài liệu và cập nhật context

```bash
python scripts/docs_context.py --query "workflow n8n"
python scripts/docs_context.py --query "xóa công ty job đang chạy"
```

Lệnh quét trực tiếp tất cả file `*.md` trong `docs/`, gồm thư mục con, xếp hạng theo từ khóa và hiển thị cả tài liệu chưa khớp. Nó không tạo file chỉ mục, không gọi model và không đọc `.env` hay dữ liệu trong `var/`. File mới, sửa hoặc xóa sẽ phản ánh ở lần chạy kế tiếp; điểm chỉ là gợi ý, agent vẫn cần đọc tài liệu phù hợp và kiểm tra code.

Khi thêm tài liệu cho một chức năng, đặt file Markdown trong `docs/` và cập nhật liên kết từ tài liệu liên quan. Không cần đăng ký thêm vào script. Kiểm tra cơ chế phát hiện tài liệu bằng `python -m unittest discover -s tests -p "test_docs_context.py"`.
