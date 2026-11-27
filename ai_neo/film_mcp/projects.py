"""Selected projects and draft handoffs from custom workflows."""

from .config import FilmMCPError
from .client import call_tool, result_data


def selected_project(store, owner_id, company_id):
    connection = store.film_connection(owner_id, company_id)
    if not connection or not connection["project_id"]:
        raise FilmMCPError("Hãy kết nối và chọn dự án Film Studio trước.")
    return connection["project_id"]


def list_projects(store, owner_id, company_id):
    result = call_tool(store, owner_id, company_id, "film_find_projects", {})
    projects = result_data(result)
    if isinstance(projects, dict):
        projects = projects.get("projects")
    if not isinstance(projects, list):
        raise FilmMCPError("Film Studio chưa trả danh sách dự án hợp lệ.")
    return [{"id": item["id"], "name": item["name"]} for item in projects
            if isinstance(item, dict) and isinstance(item.get("id"), str) and isinstance(item.get("name"), str)]


def project_snapshot(store, owner_id, company_id):
    connection = store.film_connection(owner_id, company_id)
    if not connection or not connection["project_id"]:
        raise FilmMCPError("Hãy chọn dự án Film Studio trước.")
    project_id = connection["project_id"]

    def data(name):
        result = call_tool(store, owner_id, company_id, name, {"projectId": project_id})
        return result_data(result)

    return {"project_id": project_id, "state": data("film_get_project_state"),
            "assets": data("film_list_assets")}


def submit_run(store, owner_id, company_id, run):
    connection = store.film_connection(owner_id, company_id)
    job, _ = store.workflow_job(owner_id, company_id, run['job_id'])
    if job['plan_id']:
        raise FilmMCPError('Kế hoạch phim đồng bộ qua dự án riêng sau khi duyệt. Mở kế hoạch để bật/kiểm tra đồng bộ Film Studio.')
    project_id = run["project_id"] or (connection["project_id"] if connection else "")
    if not project_id:
        raise FilmMCPError("Hãy chọn dự án Film Studio trước khi gửi bản nháp.")
    if run["kind"] == "script":
        tool = "film_submit_byteplus_script"
        text = run["result_text"]
    else:
        _, history = store.workflow_job(owner_id, company_id, run["job_id"])
        prompts = {}
        for item in history:
            if item["step_kind"] in ("character", "background", "prop") and item["result_text"]:
                prompts[item["step_kind"]] = item["result_text"].split("\nPrompt: ", 1)[-1]
        if len(prompts) != 3:
            raise FilmMCPError("Cần đủ prompt nhân vật, bối cảnh và đạo cụ trước khi gửi catalog.")
        tool = "film_submit_image_prompt_catalog"
        text = ("DANH MỤC PROMPT ẢNH THAM CHIẾU\n\n"
                f"C-01 — NHÂN VẬT\n{prompts['character']}\n\n"
                f"P-01 — ĐẠO CỤ\n{prompts['prop']}\n\n"
                f"B-01 — BỐI CẢNH\n{prompts['background']}")
    result = call_tool(store, owner_id, company_id, tool, {
        "projectId": project_id, "idempotencyKey": run["id"], "text": text,
    })
    return result
