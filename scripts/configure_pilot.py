"""Configure the six-room film pilot using model connections already in a company.

The script is idempotent. It never prints API keys and only creates a demo job with --demo.
"""

import argparse
from pathlib import Path

from ai_neo.store import Store


MODEL_SLUGS = {
    "lite": "gemini-3.5-flash-lite",
    "flash": "gemini-3.8-flash",
    "router": "openrouter/free",
    "local": "qwen3:1.7b",
}
IMAGE_SLUG = "gemini-2.5-flash-image"
DEMO_TITLE = "Demo kiểm thử · phim ngắn 30 giây"
DEMO_BRIEF = (
    "Phim ngắn 30 giây, tỷ lệ 16:9, một cảnh ở quán trà sữa lúc chiều mưa. "
    "Hai nhân vật: An (nhân viên trẻ, áo xanh) và bà Mai (áo vàng). "
    "An tìm lại cuốn sổ kịch bản thất lạc; kết thúc ấm áp. "
    "Giữ trang phục, khuôn mặt và đạo cụ cuốn sổ nhất quán giữa các ảnh. "
    "Viết tiếng Việt, có lời thoại ngắn và chỉ dẫn hình ảnh rõ ràng."
)


def configure(path, company_name, create_demo=False):
    if not path.is_file():
        raise ValueError(f"Không tìm thấy SQLite: {path}")
    store = Store(path)
    with store.connect() as connection:
        company = connection.execute(
            "SELECT id,owner_id,organization_variant FROM companies WHERE name=? COLLATE NOCASE",
            (company_name,),
        ).fetchone()
        if not company:
            raise ValueError(f"Không tìm thấy công ty: {company_name}")
        company_id, owner_id, variant = company["id"], company["owner_id"], company["organization_variant"]
        rows = connection.execute(
            "SELECT * FROM model_connections WHERE company_id=? ORDER BY rowid", (company_id,)
        ).fetchall()
        models = {row["model_name"]: row for row in rows}
        missing = [slug for slug in MODEL_SLUGS.values() if slug not in models]
        if missing:
            raise ValueError("Thiếu kết nối model: " + ", ".join(missing))
        if variant not in ("six_room", "eight_room"):
            raise ValueError(f"Mẫu công ty chưa được hỗ trợ: {variant}")

    if variant == "eight_room":
        store.convert_company_six_room(owner_id, company_id)

    if IMAGE_SLUG not in models:
        gemini = models[MODEL_SLUGS["flash"]]
        image_id = store.add_model(
            owner_id, company_id, "Gemini 2.5 Flash Image · có phí",
            "https://generativelanguage.googleapis.com/v1beta/openai",
            IMAGE_SLUG, "image", gemini["secret_env"],
            input_cost=0.3, output_cost=30,
            api_key=gemini["api_key"],
        )
    else:
        image_id = models[IMAGE_SLUG]["id"]

    model_ids = {name: models[slug]["id"] for name, slug in MODEL_SLUGS.items()}
    model_ids["image"] = image_id
    department_models = {
        "Trao đổi với user": "lite",
        "Kịch bản": "flash",
        "Vẽ ảnh": "image",
        "Kỹ thuật": "local",
        "Quay": "lite",
        "Hậu kỳ": "router",
    }
    with store.connect() as connection:
        departments = connection.execute(
            "SELECT id,name,model_id FROM departments WHERE company_id=?", (company_id,)
        ).fetchall()
    for department in departments:
        target_id = model_ids[department_models[department["name"]]]
        if department["model_id"] != target_id:
            store.set_department_model(owner_id, company_id, department["id"], target_id)

    desired = (
        ("Tiếp nhận brief", "custom", "Trao đổi với user", "Nhà sản xuất"),
        ("Kịch bản", "script", "Kịch bản", "Biên kịch"),
        ("Biên tập kịch bản", "custom", "Kịch bản", "Biên tập kịch bản"),
        ("Ảnh nhân vật", "character", "Vẽ ảnh", "Thiết kế hình ảnh"),
        ("Bối cảnh", "background", "Vẽ ảnh", "Họa sĩ storyboard"),
        ("Đạo cụ", "prop", "Vẽ ảnh", "Quản lý tài sản"),
    )
    with store.connect() as connection:
        roles = connection.execute(
            """SELECT r.id,d.name AS department,r.title FROM roles r
               JOIN departments d ON d.id=r.department_id WHERE r.company_id=?""",
            (company_id,),
        ).fetchall()
        existing = connection.execute(
            "SELECT id,name,kind,role_id,review_required FROM workflow_steps WHERE company_id=? ORDER BY position",
            (company_id,),
        ).fetchall()
    role_ids = {(row["department"], row["title"]): row["id"] for row in roles}
    step_ids = {row["name"]: row for row in existing}
    order = []
    for name, kind, department, title in desired:
        role_id = role_ids[(department, title)]
        if name in step_ids:
            step = step_ids[name]
            if step["kind"] != kind:
                raise ValueError(f"Bước {name} hiện có loại {step['kind']}, cần {kind}")
            step_id = step["id"]
            if step["role_id"] != role_id or not step["review_required"]:
                store.update_workflow_step(owner_id, company_id, step_id, role_id, True)
        else:
            step_id = store.add_workflow_step(owner_id, company_id, name, kind, role_id, True)
        order.append(step_id)
    order.extend(row["id"] for row in existing if row["id"] not in order)
    store.reorder_workflow_steps(owner_id, company_id, order)

    demo_id = None
    if create_demo:
        with store.connect() as connection:
            previous = connection.execute(
                "SELECT id FROM workflow_jobs WHERE company_id=? AND title=? ORDER BY rowid DESC LIMIT 1",
                (company_id, DEMO_TITLE),
            ).fetchone()
        demo_id = previous["id"] if previous else store.add_workflow_job(
            owner_id, company_id, DEMO_TITLE, DEMO_BRIEF, review_enabled=True,
        )
    return company_id, demo_id


def main():
    parser = argparse.ArgumentParser(description="Cấu hình pilot 6 phòng và workflow tạo phim")
    parser.add_argument("--db", type=Path, default=Path("var/ai-neo.sqlite3"))
    parser.add_argument("--company", default="Liêm Studio")
    parser.add_argument("--demo", action="store_true", help="Tạo một việc demo chờ duyệt từng bước")
    args = parser.parse_args()
    company_id, demo_id = configure(args.db, args.company, args.demo)
    print(f"Đã cấu hình công ty {args.company}: /companies/{company_id}/workflow")
    if demo_id:
        print(f"Việc demo: /companies/{company_id}/workflow/jobs/{demo_id}")


if __name__ == "__main__":
    main()
