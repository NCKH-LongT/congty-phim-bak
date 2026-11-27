"""One rights-aware recovery for a confirmed BytePlus prompt rejection."""

LESSON = (
    "## Vy · Lỗi bản quyền khi tạo ảnh nhân vật\n"
    "Nếu BytePlus trả HTTP 400 vì nội dung có thể liên quan hạn chế bản quyền, "
    "đọc lại brief, đầu vào đã duyệt, prompt và biên nhận. Không gửi lại prompt cũ "
    "hoặc viết mẹo né bộ lọc. Chỉ sửa cách diễn đạt thành mô tả nguyên bản, "
    "giữ đúng nhân vật và yêu cầu đã chốt, không sao chép ảnh tham chiếu hay "
    "phong cách đặc thù khi chưa rõ quyền sử dụng. Nếu cần đổi danh tính, "
    "tạo hình đã chốt hoặc chưa rõ quyền, hỏi chủ công ty trước khi tạo lượt mới. "
    "Mỗi lượt mới phải có prompt khác, mã idempotency mới, kiểm ngân sách "
    "và giữ biên nhận/chi phí của lượt lỗi."
)


def restricted_byteplus_error(error):
    text = str(error or '').casefold()
    return ('byteplus http 400' in text and 'copyright restriction' in text)


def released_failure_receipt(c, op, entry):
    """A new paid attempt is allowed only after the old purchase was settled."""
    if not entry.get('purchase_id') or not entry.get('remote_job_id'):
        return False
    return bool(c.execute('''SELECT 1 FROM billing_image_purchases WHERE id=? AND op_id=?
        AND company_id=? AND remote_job_id=? AND status='released' ''',
        (entry['purchase_id'], op['id'], op['company_id'], entry['remote_job_id'])).fetchone())


def record_lesson(store, op):
    """Version the reusable rule once, only after the revised image succeeds."""
    with store.connect() as c:
        c.execute('BEGIN IMMEDIATE')
        store._ensure_department_skills(c, op['company_id'])
        row = c.execute('''SELECT s.* FROM department_skills s JOIN roles r ON r.department_id=s.department_id
            JOIN agents a ON a.role_id=r.id JOIN workflow_jobs j ON j.agent_id=a.id
            WHERE j.id=? AND j.company_id=? AND j.node_key='characters' ''',
            (op['job_id'], op['company_id'])).fetchone()
        if not row or LESSON in row['content']:
            return
        content = row['content'].rstrip() + '\n\n' + LESSON
        director = store._studio_manager(c, op['company_id'])
        if len(content) > 12000:
            store._mail(c, op['company_id'], director, 'director_workflow', 'Cần cập nhật skill của Vy',
                        'Skill phòng Mỹ thuật đã đạt giới hạn 12.000 ký tự. Hãy rút gọn rồi thêm quy tắc xử lý lỗi BytePlus HTTP 400.',
                        job_id=op['job_id'])
            return
        version = store._save_department_skill(c, op['company_id'], row['department_id'], row['version'], content,
                                               'Phó giám đốc', 'Rút kinh nghiệm từ lỗi BytePlus HTTP 400 đã sửa và tạo ảnh thành công')
        store._mail(c, op['company_id'], director, 'director_workflow', 'Đã cập nhật skill của Vy',
                    f'Ảnh sửa đã được Film Studio tạo thành công. Skill Mỹ thuật phiên bản {version} có quy tắc tránh lặp lỗi BytePlus HTTP 400. '
                    f'Xem /companies/{op["company_id"]}/skills#{row["department_id"]}', job_id=op['job_id'])
