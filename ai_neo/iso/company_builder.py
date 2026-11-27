"""Reviewed organization blueprints for companies created without a template.

The blueprint contains descriptions and credential *requirements*, never secrets.
It provisions the local organization. External connector execution is a separate
readiness gate and cannot be inferred from an AI response.
"""

import hashlib
import json
import re
from uuid import uuid4

from ai_neo.department_skills.store import skill_content
from ai_neo.errors import NotFound


SCHEMA = """
CREATE TABLE IF NOT EXISTS iso_company_builds (
 id TEXT PRIMARY KEY,
 company_id TEXT NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
 actor_id TEXT NOT NULL REFERENCES users(id),
 request_id TEXT NOT NULL,
 spec_json TEXT NOT NULL,
 spec_hash TEXT NOT NULL,
 state TEXT NOT NULL CHECK(state IN ('draft','applied','rejected')),
 created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 applied_at TEXT,
 UNIQUE(company_id,request_id)
);
CREATE UNIQUE INDEX IF NOT EXISTS iso_one_company_draft ON iso_company_builds(company_id)
 WHERE state='draft';
"""
KEY = re.compile(r"[a-z][a-z0-9_]{1,39}\Z")
KINDS = {"custom", "script", "character", "background", "prop"}
CONNECTORS = {"api_key", "oauth", "manual"}


def _string(value, label, low, high):
    if not isinstance(value, str) or not low <= len(value.strip()) <= high or "\x00" in value:
        raise ValueError(f"{label} cần {low}–{high} ký tự.")
    return value.strip()


def _key(value, label):
    if not isinstance(value, str) or not KEY.fullmatch(value):
        raise ValueError(f"{label} cần mã chữ thường, số và dấu gạch dưới.")
    return value


def _department_playbook(name, responsibilities, content):
    """The approved blueprint contains the complete first playbook, not a prompt fragment."""
    content = skill_content(content)
    if all(heading in content for heading in ('## Mục tiêu', '## Quy trình',
                                             '## Kiểm tra chất lượng', '## Xử lý thiếu thông tin', '## Bàn giao')):
        return content
    return skill_content(f'''# Skill phòng {name}
## Mục tiêu
{responsibilities}

## Quy trình
{content}

## Kiểm tra chất lượng
Đối chiếu từng đầu vào, yêu cầu, nguồn và tiêu chí của bước trước khi gửi bản nháp.

## Xử lý thiếu thông tin
Hỏi phòng đã tạo đầu vào hoặc phòng chuyên môn liên quan trong cùng công ty trước. Chỉ hỏi khách phần chưa thể xác định; ghi rõ giả định.

## Bàn giao
Ghi sản phẩm, nguồn dữ liệu, giới hạn, người nhận và việc cần duyệt. Không tự nhận đã được phê duyệt.
''')


def validate_blueprint(spec):
    if not isinstance(spec, dict) or set(spec) != {"goal", "departments", "steps", "connectors"}:
        raise ValueError("Đề án cần mục tiêu, phòng ban, bước công việc và kết nối.")
    clean = {"goal": _string(spec["goal"], "Mục tiêu", 20, 1000),
             "departments": [], "steps": [], "connectors": []}
    departments, steps, connectors = spec["departments"], spec["steps"], spec["connectors"]
    if not isinstance(departments, list) or not 1 <= len(departments) <= 8:
        raise ValueError("Đề án cần 1–8 phòng ban chuyên môn.")
    if not isinstance(steps, list) or not 1 <= len(steps) <= 30:
        raise ValueError("Đề án cần 1–30 bước công việc.")
    if not isinstance(connectors, list) or len(connectors) > 10:
        raise ValueError("Đề án có tối đa 10 kết nối ngoài.")
    names, role_keys, connector_keys, step_keys = set(), set(), set(), set()
    for department in departments:
        if not isinstance(department, dict) or set(department) != {"key", "name", "responsibilities", "skill", "roles"}:
            raise ValueError("Phòng ban cần key, tên, trách nhiệm, skill và vai trò.")
        key = _key(department["key"], "Mã phòng")
        name = _string(department["name"], "Tên phòng", 2, 80)
        if key in names or key in ('iso', 'it', 'deputy') or name.casefold() in names or name.casefold() in (
                "phòng iso", "phòng it", "phòng phó giám đốc"):
            raise ValueError("Tên hoặc mã phòng bị trùng với phòng hệ thống.")
        names.update((key, name.casefold()))
        roles = department["roles"]
        if not isinstance(roles, list) or not 1 <= len(roles) <= 6:
            raise ValueError(f"Phòng {name} cần 1–6 vai trò.")
        clean_roles, titles = [], set()
        for role in roles:
            if not isinstance(role, dict) or set(role) != {"key", "title", "responsibilities", "agent_name", "agent_skill"}:
                raise ValueError("Vai trò cần key, chức danh, trách nhiệm, tên nhân sự và skill.")
            role_key = _key(role["key"], "Mã vai trò")
            title = _string(role["title"], "Chức danh", 2, 80)
            if role_key in role_keys or title.casefold() in titles:
                raise ValueError("Vai trò bị trùng trong đề án.")
            role_keys.add(role_key)
            titles.add(title.casefold())
            clean_roles.append({"key": role_key, "title": title,
                "responsibilities": _string(role["responsibilities"], "Trách nhiệm vai trò", 10, 800),
                "agent_name": _string(role["agent_name"], "Tên nhân sự", 2, 80),
                "agent_skill": _string(role["agent_skill"], "Skill nhân sự", 40, 2000)})
        responsibilities = _string(department["responsibilities"], "Trách nhiệm phòng", 10, 800)
        clean["departments"].append({"key": key, "name": name,
            "responsibilities": responsibilities,
            "skill": _department_playbook(name, responsibilities, department["skill"]), "roles": clean_roles})
    for connector in connectors:
        if not isinstance(connector, dict) or set(connector) != {"key", "name", "kind", "purpose", "needed_from_user"}:
            raise ValueError("Kết nối cần mô tả quyền truy cập, không chứa credential.")
        key = _key(connector["key"], "Mã kết nối")
        if key in connector_keys or not isinstance(connector["kind"],str) or connector["kind"] not in CONNECTORS:
            raise ValueError("Mã hoặc loại kết nối chưa hợp lệ.")
        connector_keys.add(key)
        clean["connectors"].append({"key": key,
            "name": _string(connector["name"], "Tên kết nối", 2, 100),
            "kind": connector["kind"],
            "purpose": _string(connector["purpose"], "Mục đích kết nối", 10, 500),
            "needed_from_user": _string(connector["needed_from_user"], "Thông tin cần cấp", 10, 500)})
    for step in steps:
        if not isinstance(step, dict) or set(step) != {"key", "name", "role_key", "kind", "depends_on", "review", "input", "output", "connector_key"}:
            raise ValueError("Bước cần người phụ trách, đầu vào/ra, phụ thuộc và duyệt.")
        key = _key(step["key"], "Mã bước")
        if (key in step_keys or not isinstance(step["role_key"],str) or step["role_key"] not in role_keys
                or not isinstance(step["kind"],str) or step["kind"] not in KINDS):
            raise ValueError("Bước trùng hoặc chưa gắn vai trò/loại công việc hợp lệ.")
        if step["connector_key"] is not None and (not isinstance(step["connector_key"],str)
                                                   or step["connector_key"] not in connector_keys):
            raise ValueError("Bước tham chiếu kết nối chưa được khai báo.")
        if (not isinstance(step["depends_on"], list)
                or any(not isinstance(parent,str) for parent in step["depends_on"])
                or len(step["depends_on"]) != len(set(step["depends_on"]))):
            raise ValueError("Danh sách bước nguồn chưa hợp lệ.")
        if type(step["review"]) is not bool:
            raise ValueError("Cờ duyệt bước cần là true hoặc false.")
        step_keys.add(key)
        clean["steps"].append({"key": key, "name": _string(step["name"], "Tên bước", 2, 80),
            "role_key": step["role_key"], "kind": step["kind"],
            "depends_on": step["depends_on"], "review": step["review"],
            "input": _string(step["input"], "Đầu vào bước", 5, 500),
            "output": _string(step["output"], "Đầu ra bước", 5, 500),
            "connector_key": step["connector_key"]})
    pending = {}
    for step in clean["steps"]:
        if any(not isinstance(parent, str) or parent not in step_keys or parent == step["key"]
               for parent in step["depends_on"]):
            raise ValueError("Bước nguồn không tồn tại hoặc tự tham chiếu.")
        pending[step["key"]] = set(step["depends_on"])
    ordered = []
    by_key = {step["key"]: step for step in clean["steps"]}
    while pending:
        ready = [key for key, parents in pending.items() if not parents]
        if not ready:
            raise ValueError("Workflow có chu trình phụ thuộc.")
        for key in ready:
            ordered.append(by_key[key])
            del pending[key]
        for parents in pending.values():
            parents.difference_update(ready)
    clean["steps"] = ordered
    # Include the approved role and handoff details in the actual department playbook.
    # Validation runs both on draft and apply, so the generated section is idempotent.
    marker = '## Phân công và bàn giao theo đề án'
    for department in clean['departments']:
        if marker not in department['skill']:
            lines = [marker]
            for role in department['roles']:
                lines.append(f"### {role['title']} · {role['agent_name']}\n{role['responsibilities']}\n{role['agent_skill']}")
                for step in ordered:
                    if step['role_key'] == role['key']:
                        lines.append(f"- {step['name']}: nhận {step['input']}; bàn giao {step['output']}. "
                                     + ('Cần duyệt.' if step['review'] else 'Theo chế độ duyệt của quy trình.'))
            department['skill'] = skill_content(department['skill'] + '\n\n' + '\n'.join(lines))
    if re.search(r"(?i)(?:api[_ -]?key|access[_ -]?token|secret|password|mật khẩu)\s*[:=]\s*[^\s\"',;]{8,}",
                 canonical(clean)):
        raise ValueError("Đề án chứa giá trị giống credential; hãy cấu hình secret ngoài chat/đề án.")
    return clean


def canonical(spec):
    return json.dumps(spec, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


class CompanyBuilderMixin:
    def company_builds(self, owner_id, company_id):
        with self.connect() as db:
            self._owned(db, owner_id, company_id)
            release = db.execute('SELECT build_id,state,workflow_id FROM custom_workflow_releases WHERE company_id=?',
                                 (company_id,)).fetchone()
            return [dict(row) | {"spec": json.loads(row["spec_json"]),
                "n8n_release": dict(release) if release and release['build_id'] == row['id'] else None}
                for row in db.execute(
                "SELECT * FROM iso_company_builds WHERE company_id=? ORDER BY rowid DESC LIMIT 10", (company_id,))]

    def propose_company_build(self, owner_id, company_id, request_id, spec):
        clean = validate_blueprint(spec)
        self.check_guardrail(owner_id, company_id, 'company_blueprint', clean)
        encoded = canonical(clean)
        if len(encoded.encode()) > 60_000:
            raise ValueError("Đề án công ty vượt 60 KB.")
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            self._owned(db, owner_id, company_id)
            company = db.execute("SELECT template FROM companies WHERE id=?", (company_id,)).fetchone()
            if company["template"] != "empty":
                raise ValueError("Đề án tổ chức tự thiết kế chỉ dành cho công ty custom.")
            previous = db.execute("SELECT id FROM iso_company_builds WHERE company_id=? AND request_id=?",
                                  (company_id, request_id)).fetchone()
            if previous:
                return previous["id"]
            if db.execute("SELECT 1 FROM iso_company_builds WHERE company_id=? AND state='draft'", (company_id,)).fetchone():
                raise ValueError("Đang có đề án chờ duyệt. Hãy duyệt hoặc từ chối trước khi soạn bản khác.")
            if db.execute("SELECT 1 FROM departments WHERE company_id=? AND system_key=''", (company_id,)).fetchone():
                raise ValueError("Công ty đã có phòng chuyên môn; đề án đầu tiên chỉ áp dụng cho công ty custom còn trống.")
            plan_id = str(uuid4())
            db.execute("""INSERT INTO iso_company_builds(id,company_id,actor_id,request_id,spec_json,spec_hash,state)
                VALUES(?,?,?,?,?,?,'draft')""", (plan_id,company_id,owner_id,request_id,encoded,
                hashlib.sha256(encoded.encode()).hexdigest()))
            iso_agent = db.execute("SELECT id FROM agents WHERE company_id=? AND system_key='liem_iso'",
                                   (company_id,)).fetchone()
            needs = "\n".join(f"- {item['name']}: {item['needed_from_user']}"
                              for item in clean["connectors"])
            self._mail(db,company_id,iso_agent["id"] if iso_agent else None,"report",
                "Liêm ISO đã soạn đề án công ty",
                f"Mở Phòng ISO để xem và duyệt đề án {plan_id}. "
                + ("Các kết nối cần bạn và admin chuẩn bị:\n" + needs + "\n" if needs else "")
                + "Không gửi API key, token hoặc mật khẩu qua chat/mailbox; dùng cấu hình secret của dịch vụ.")
            return plan_id

    def decide_company_build(self, owner_id, company_id, plan_id, expected_hash, decision):
        if decision not in ("apply", "reject"):
            raise ValueError("Quyết định đề án chưa hợp lệ.")
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            self._owned(db, owner_id, company_id)
            row = db.execute("SELECT * FROM iso_company_builds WHERE id=? AND company_id=?",
                             (plan_id, company_id)).fetchone()
            if not row:
                raise NotFound
            if row["state"] != "draft" or row["spec_hash"] != expected_hash or hashlib.sha256(row["spec_json"].encode()).hexdigest() != expected_hash:
                raise ValueError("Đề án đã đổi trạng thái hoặc hash; tải lại trước khi duyệt.")
            if decision == "reject":
                db.execute("UPDATE iso_company_builds SET state='rejected' WHERE id=?", (plan_id,))
                return
            if db.execute("SELECT 1 FROM departments WHERE company_id=? AND system_key=''", (company_id,)).fetchone():
                raise ValueError("Công ty đã có phòng chuyên môn; không ghi đè dữ liệu hiện hữu.")
            steps = db.execute("SELECT id,name FROM workflow_steps WHERE company_id=? AND studio_key=''",
                               (company_id,)).fetchall()
            if any(step["name"] not in ("Tiếp nhận", "Thực hiện", "Kiểm tra") for step in steps) or db.execute(
                "SELECT 1 FROM workflow_jobs WHERE company_id=?", (company_id,)).fetchone():
                raise ValueError("Công ty đã có workflow hoặc công việc riêng; cần xử lý trước khi áp dụng đề án.")
            spec = validate_blueprint(json.loads(row["spec_json"]))
            check = self.guardrail_in_transaction(db, company_id, 'apply_company_blueprint', spec, owner_id)
            if check['decision'] == 'blocked':
                raise ValueError('Liêm IT: ' + check['message'])
            db.execute("DELETE FROM workflow_steps WHERE company_id=? AND studio_key=''", (company_id,))
            iso_agent = db.execute("SELECT id FROM agents WHERE company_id=? AND system_key='liem_iso'",
                                   (company_id,)).fetchone()
            role_ids = {}
            for position, department in enumerate(spec["departments"]):
                department_id = str(uuid4())
                db.execute("INSERT INTO departments(id,company_id,name,responsibilities,position) VALUES(?,?,?,?,?)",
                           (department_id,company_id,department["name"],department["responsibilities"],position))
                db.execute("INSERT INTO department_skills(department_id,company_id,content) VALUES(?,?,?)",
                           (department_id,company_id,department["skill"]))
                db.execute("INSERT INTO department_skill_versions(department_id,version,content,author,reason) VALUES(?,1,?,?,?)",
                           (department_id,department["skill"],"Liêm ISO","Đề án được chủ công ty duyệt"))
                for role_position, role in enumerate(department["roles"]):
                    role_id, agent_id = str(uuid4()), str(uuid4())
                    role_ids[role["key"]] = role_id
                    db.execute("""INSERT INTO roles(id,company_id,department_id,title,responsibilities,position)
                        VALUES(?,?,?,?,?,?)""",(role_id,company_id,department_id,role["title"],
                        role["responsibilities"],role_position))
                    db.execute("""INSERT INTO agents(id,company_id,role_id,name,appearance,prompt)
                        VALUES(?,?,?,?,?,?)""",(agent_id,company_id,role_id,role["agent_name"],
                        role_position % 8,role["agent_skill"]))
                    personal_skill = skill_content(
                        f"# Skill {role['agent_name']} · {role['title']}\n\n"
                        f"## Trách nhiệm\n{role['responsibilities']}\n\n## Cách thực hiện\n{role['agent_skill']}")
                    db.execute('INSERT INTO agent_skills(agent_id,company_id,department_id,content) VALUES(?,?,?,?)',
                               (agent_id, company_id, department_id, personal_skill))
                    db.execute('''INSERT INTO agent_skill_versions(agent_id,version,content,author,reason)
                        VALUES(?,1,?,'Liêm ISO','Đề án được chủ công ty duyệt')''', (agent_id, personal_skill))
                    db.execute("""INSERT INTO recruitment_requests
                        (id,company_id,role_id,source_agent_id,name,appearance,problem,goal,proposed_prompt,status)
                        VALUES(?,?,?,?,?,?,?,?,?,'hired')""",(str(uuid4()),company_id,role_id,
                        iso_agent["id"] if iso_agent else None,role["agent_name"],role_position % 8,
                        role["responsibilities"],spec["goal"],role["agent_skill"]))
            for position, step in enumerate(spec["steps"]):
                db.execute("""INSERT INTO workflow_steps(id,company_id,name,kind,role_id,review_required,position)
                    VALUES(?,?,?,?,?,?,?)""",(str(uuid4()),company_id,step["name"],step["kind"],
                    role_ids[step["role_key"]],int(step["review"]),position))
            self.sync_iso_role_slots(db,company_id)
            db.execute("UPDATE iso_company_builds SET state='applied',applied_at=CURRENT_TIMESTAMP WHERE id=?",(plan_id,))
            self._mail(db,company_id,iso_agent["id"] if iso_agent else None,"report",
                "Liêm ISO: tổ chức custom đã được tạo",
                "Phòng, nhân sự, skill và bảng công việc local đã tạo. Hãy gán model cho các phòng trong "
                "Model & nhân sự. Admin cần cấp và thử credential cho các connector trong đề án. "
                "Workflow n8n tổng quát chưa phát hành; chỉ dùng bản công việc local cho đến khi có biên nhận kiểm thử.")
