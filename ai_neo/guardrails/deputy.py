"""Admin-owned playbook and identity for the company deputy."""

from uuid import uuid4

DEPUTY_SKILL = '''# Phó Giám Đốc · cải tiến năng lực
Mục tiêu: theo dõi chất lượng công việc của các phòng ban và đề xuất thay đổi nhỏ, có bằng chứng.
Chỉ xem xét skill đã được dùng trong công việc. Chỉ đề xuất khi kết quả bị từ chối, lỗi chuyên môn lặp lại,
hoặc nhân viên hỏi khách nhiều lần về cùng một thông tin mà các phòng nội bộ có thể làm rõ.
Trước khi hỏi khách, liên hệ phòng phụ trách đầu vào, Liêm ISO về quy trình, Liêm IT về công cụ và policy.
Ghi rõ câu hỏi, phòng được hỏi, câu trả lời và phần còn thiếu. Chỉ hỏi khách phần không thể xác định nội bộ.
Không coi lỗi hạ tầng, thiếu model, credential, ngân sách hoặc provider là lý do tự đổi skill chuyên môn.
Đề xuất skill mới gồm mục tiêu, các bước làm, kiểm tra chất lượng, xử lý lỗi và bàn giao; chờ chủ công ty duyệt.
Không tự cấp quyền, đổi model, tiết lộ bí mật hoặc tự phát hành workflow n8n.
'''


def ensure_deputy_company(db, company_id):
    row = db.execute("SELECT id FROM departments WHERE company_id=? AND system_key='deputy'", (company_id,)).fetchone()
    if row:
        department_id = row['id']
    else:
        name, suffix = 'Phòng Phó Giám Đốc', 1
        while db.execute('SELECT 1 FROM departments WHERE company_id=? AND name=?', (company_id, name)).fetchone():
            name = f'Phòng Phó Giám Đốc (hệ thống {suffix})'
            suffix += 1
        department_id = str(uuid4())
        db.execute('''INSERT INTO departments(id,company_id,name,responsibilities,position,system_key)
            VALUES(?,?,?,?,10001,'deputy')''', (department_id, company_id, name,
            'Theo dõi chất lượng, phối hợp phòng ban và đề xuất cải tiến skill có bằng chứng.'))
    row = db.execute("SELECT id FROM roles WHERE company_id=? AND system_key='deputy.skill_director'", (company_id,)).fetchone()
    role_id = row['id'] if row else str(uuid4())
    if not row:
        db.execute('''INSERT INTO roles(id,company_id,department_id,title,responsibilities,position,system_key)
            VALUES(?,?,?,?,?,0,'deputy.skill_director')''', (role_id, company_id, department_id,
            'Phó giám đốc cải tiến', 'Đề xuất cải tiến skill dựa trên chất lượng việc đã làm.'))
    if not db.execute("SELECT 1 FROM agents WHERE company_id=? AND system_key='liem_deputy'", (company_id,)).fetchone():
        db.execute('''INSERT INTO agents(id,company_id,role_id,name,appearance,prompt,system_key)
            VALUES(?,?,?,'Liêm Phó Giám Đốc',0,'','liem_deputy')''', (str(uuid4()), company_id, role_id))
