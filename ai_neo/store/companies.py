"""Company ownership, templates and departments."""

from collections import defaultdict
import json
from ai_neo.film_studio import FILM_STUDIO, SIX_ROOM_STUDIO
from ai_neo.store.common import new_id, NotFound


class CompaniesMixin:
    def companies(self, owner_id):
        with self.connect() as connection:
            return connection.execute(
                """SELECT c.*, (SELECT COUNT(*) FROM departments d WHERE d.company_id = c.id)
                   AS department_count,
                   (SELECT COUNT(*) FROM office_mail m WHERE m.company_id = c.id
                    AND m.parent_id IS NULL AND (m.is_read = 0 OR EXISTS (
                        SELECT 1 FROM office_mail r WHERE r.company_id = c.id
                        AND r.parent_id = m.id AND r.is_read = 0
                        AND r.kind != 'owner_reply'))) AS unread_mail_count
                   FROM companies c WHERE owner_id = ?
                   ORDER BY c.created_at DESC, c.rowid DESC""",
                (owner_id,),
            ).fetchall()

    def create_company(self, owner_id, name, template, *, admin_id=None, workers=None, jobs=None):
        if template not in ('liem_movie_v1', 'film_studio_v1', 'film_studio_v2', 'empty'):
            raise ValueError('Lĩnh vực công ty không hợp lệ')
        company_id = new_id()
        with self.connect() as connection:
            connection.execute('BEGIN IMMEDIATE')
            if admin_id is not None:
                self._require_admin(connection, admin_id)
            elif workers is not None or jobs is not None:
                raise NotFound
            if not connection.execute('SELECT 1 FROM users WHERE id=? AND is_active=1', (owner_id,)).fetchone():
                raise NotFound
            if workers is not None or jobs is not None:
                self._set_user_resources(connection, owner_id, workers, jobs)
            connection.execute("INSERT INTO companies (id,owner_id,name,template,organization_variant) VALUES (?,?,?,'empty','six_room')",
                               (company_id, owner_id, name))
            self.ensure_iso_company(connection, company_id)
            from ai_neo.iso.system_workflow import ensure_system_workflow
            ensure_system_workflow(connection, company_id)
        if template != 'empty':
            self.apply_studio_blueprint(owner_id, company_id)
        with self.connect() as connection:
            self.ensure_iso_company(connection, company_id)
        self.ensure_world_defaults()
        return company_id

    def convert_company_six_room(self, owner_id, company_id):
        """Convert an original eight-room studio without changing role, agent or job IDs."""
        from ai_neo.office_layout import validate_layout
        source_names = [entry[0] for entry in FILM_STUDIO]
        target_specs = SIX_ROOM_STUDIO
        # Existing department IDs selected as anchors for the six-room plan.
        anchors = (0, 1, 3, None, 4, 5)
        merges = {2: 1, 6: 5, 7: 5}
        with self.connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            self._owned(connection, owner_id, company_id)
            company = connection.execute("SELECT template,organization_variant FROM companies WHERE id=?", (company_id,)).fetchone()
            if company["template"] != "film_studio_v1" or company["organization_variant"] != "eight_room":
                raise ValueError("Công ty không dùng mẫu studio tám phòng")
            old = connection.execute("SELECT * FROM departments WHERE company_id=? AND system_key='' ORDER BY position,rowid", (company_id,)).fetchall()
            if [row["name"] for row in old] != source_names:
                raise ValueError("Chỉ chuyển tự động studio tám phòng nguyên mẫu; hãy giữ phòng tự thêm và chỉnh thủ công")
            ids = {position: old[position]["id"] for position in range(8)}
            # A merged room retains one shared model; keep the target's choice when present.
            for source_position, target_position in merges.items():
                source_id, target_id = ids[source_position], ids[target_position]
                if old[source_position]["model_id"] and not connection.execute(
                    "SELECT model_id FROM departments WHERE id=?", (target_id,),
                ).fetchone()["model_id"]:
                    connection.execute("UPDATE departments SET model_id=? WHERE id=?",
                                       (old[source_position]["model_id"], target_id))
                roles = connection.execute("SELECT id,title FROM roles WHERE department_id=? ORDER BY position", (source_id,)).fetchall()
                for role in roles:
                    title = role["title"]
                    if connection.execute("SELECT 1 FROM roles WHERE department_id=? AND title=?", (target_id, title)).fetchone():
                        title = f"{title} · {old[source_position]['name']}"
                    position = connection.execute("SELECT COALESCE(MAX(position),-1)+1 FROM roles WHERE department_id=?",
                                                  (target_id,)).fetchone()[0]
                    connection.execute("UPDATE roles SET department_id=?,title=?,position=? WHERE id=?",
                                       (target_id, title, position, role["id"]))
                connection.execute("UPDATE model_usage SET department_id=? WHERE department_id=?", (target_id, source_id))
                # Daily manager reports are unique per department. Preserve both
                # reports when two original rooms merge into one room.
                for report in connection.execute(
                    "SELECT id,kind,report_day,body,discord_notified FROM insight_reports WHERE department_id=?",
                    (source_id,),
                ).fetchall():
                    target_report = connection.execute(
                        """SELECT id,body,discord_notified FROM insight_reports
                           WHERE company_id=? AND department_id=? AND kind=? AND report_day=?""",
                        (company_id, target_id, report["kind"], report["report_day"]),
                    ).fetchone()
                    if target_report:
                        combined = (target_report["body"] + "\n\n" +
                                    f"[{old[source_position]['name']}]\n" + report["body"])
                        connection.execute(
                            "UPDATE insight_reports SET body=?,discord_notified=? WHERE id=?",
                            (combined, int(bool(target_report["discord_notified"] and report["discord_notified"])),
                             target_report["id"]),
                        )
                        connection.execute("DELETE FROM insight_reports WHERE id=?", (report["id"],))
                    else:
                        connection.execute("UPDATE insight_reports SET department_id=? WHERE id=?",
                                           (target_id, report["id"]))
                connection.execute("DELETE FROM departments WHERE id=?", (source_id,))
            tech_id = new_id()
            for position, (name, scope, role_specs) in enumerate(target_specs):
                department_id = ids[anchors[position]] if anchors[position] is not None else tech_id
                if anchors[position] is None:
                    connection.execute("""INSERT INTO departments(id,company_id,name,responsibilities,position)
                                          VALUES (?,?,?,?,?)""", (tech_id, company_id, name, scope, position))
                else:
                    connection.execute("""UPDATE departments SET name=?,responsibilities=?,position=? WHERE id=?""",
                                       (name, scope, position, department_id))
                for role_position, (title, duties) in enumerate(role_specs):
                    if not connection.execute("SELECT 1 FROM roles WHERE department_id=? AND title=?", (department_id, title)).fetchone():
                        connection.execute("INSERT INTO roles (id,company_id,department_id,title,responsibilities,position) VALUES (?,?,?,?,?,?)",
                                           (new_id(), company_id, department_id, title, duties, role_position))
            connection.execute("UPDATE companies SET organization_variant='six_room' WHERE id=?", (company_id,))
            department_rows = connection.execute("SELECT id,name FROM departments WHERE company_id=? ORDER BY position", (company_id,)).fetchall()
            layout = connection.execute("SELECT * FROM office_layouts WHERE company_id=?", (company_id,)).fetchone()
            if layout:
                updated = {}
                for key in ("draft_json", "published_json"):
                    if not layout[key]:
                        updated[key] = ""
                        continue
                    plan = json.loads(layout[key])
                    source_room = next((item for item in plan["objects"] if item["type"] == "room" and item["department_id"] == ids[2]), None)
                    rooms = {item["department_id"]: item for item in plan["objects"] if item["type"] == "room"}
                    revised = []
                    for item in plan["objects"]:
                        item = dict(item)
                        source = next((number for number in merges if item.get("department_id") == ids[number]), None)
                        if source is not None:
                            if item["type"] == "room":
                                continue
                            target_room = rooms.get(ids[merges[source]])
                            origin_room = rooms.get(ids[source])
                            item["department_id"] = ids[merges[source]]
                            if target_room and origin_room:
                                item["x"] = max(-18, min(18, item["x"] + target_room["x"] - origin_room["x"]))
                                item["z"] = max(-10, min(20, item["z"] + target_room["z"] - origin_room["z"]))
                        revised.append(item)
                    tech_room = dict(source_room) if source_room else {"x":4.5,"z":-6,"rotation":0,"width":8.2,"depth":6.5}
                    tech_room.update({"id":f"room-{tech_id}","type":"room","department_id":tech_id})
                    revised.append(tech_room)
                    clean = validate_layout({"schemaVersion":1,"objects":revised}, department_rows)
                    updated[key] = json.dumps(clean, ensure_ascii=False, separators=(",", ":"))
                next_revision = layout["revision"] + 1
                published = updated["published_json"] or updated["draft_json"]
                connection.execute("""UPDATE office_layouts SET draft_json=?,published_json=?,revision=?,
                                      published_revision=?,updated_at=CURRENT_TIMESTAMP WHERE company_id=?""",
                                   (updated["draft_json"], published, next_revision, next_revision, company_id))
                connection.execute("INSERT INTO office_layout_history(id,company_id,revision,layout_json) VALUES (?,?,?,?)",
                                   (new_id(), company_id, next_revision, published))
        self.seed_agents(owner_id, company_id)
        self.ensure_management_agents(company_id)
        with self.connect() as connection:
            self.sync_iso_role_slots(connection, company_id)

    def company(self, owner_id, company_id):
        with self.connect() as connection:
            company = connection.execute(
                "SELECT * FROM companies WHERE owner_id = ? AND id = ?",
                (owner_id, company_id),
            ).fetchone()
            if company is None:
                raise NotFound
            departments = connection.execute(
                "SELECT * FROM departments WHERE company_id = ? ORDER BY position",
                (company_id,),
            ).fetchall()
            roles = connection.execute(
                "SELECT * FROM roles WHERE company_id = ? AND archived=0 ORDER BY position, id",
                (company_id,),
            )
            by_department = defaultdict(list)
            for role in roles:
                by_department[role["department_id"]].append(role)
        return company, [(department, by_department[department["id"]]) for department in departments]

    def add_department(self, owner_id, company_id, name, responsibilities):
        self.check_guardrail(owner_id, company_id, 'create_department', [name, responsibilities])
        department_id = new_id()
        with self.connect() as connection:
            cursor = connection.execute(
                """INSERT INTO departments (id, company_id, name, responsibilities, position)
                   SELECT ?, c.id, ?, ?, COALESCE(
                       (SELECT MAX(d.position) + 1 FROM departments d WHERE d.company_id = c.id AND d.system_key=''), 0
                   )
                   FROM companies c WHERE c.id = ? AND c.owner_id = ?""",
                (department_id, name, responsibilities, company_id, owner_id),
            )
            if cursor.rowcount != 1:
                raise NotFound
        self.ensure_management_agents(company_id)
        return department_id

    def add_role(self, owner_id, company_id, department_id, title, responsibilities):
        self.check_guardrail(owner_id, company_id, 'create_role', [title, responsibilities])
        with self.connect() as connection:
            cursor = connection.execute(
                """INSERT INTO roles (id, company_id, department_id, title, responsibilities, position)
                   SELECT ?, c.id, d.id, ?, ?, COALESCE(
                       (SELECT MAX(r.position) + 1 FROM roles r WHERE r.department_id = d.id), 0
                   )
                   FROM departments d JOIN companies c ON c.id = d.company_id
                   WHERE c.id = ? AND c.owner_id = ? AND d.id = ? AND d.system_key=''""",
                (new_id(), title, responsibilities, company_id, owner_id, department_id),
            )
            if cursor.rowcount != 1:
                raise NotFound
            self.sync_iso_role_slots(connection, company_id)

    @staticmethod
    def _owned(connection, owner_id, company_id):
        if connection.execute(
            "SELECT 1 FROM companies WHERE id = ? AND owner_id = ?", (company_id, owner_id)
        ).fetchone() is None:
            raise NotFound
