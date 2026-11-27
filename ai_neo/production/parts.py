"""Specialist shot parts, atomic claims and review handoffs."""

from urllib.parse import urlsplit
from ai_neo.production.common import PART_ROLES
from ai_neo.production.common import _id


class ShotPartsMixin:
    @staticmethod
    def _refresh_lead(connection, shot_id):
        remaining = connection.execute("""SELECT COUNT(*) FROM shot_parts WHERE shot_id=? AND kind!='lead' AND status!='done'""",
                                       (shot_id,)).fetchone()[0]
        connection.execute("""UPDATE shot_parts SET status=?,error_text='',updated_at=CURRENT_TIMESTAMP
                              WHERE shot_id=? AND kind='lead'""", ("blocked" if remaining else "queued", shot_id))
        connection.execute("UPDATE shots SET status='draft' WHERE id=?", (shot_id,))

    def save_shot_part(self, owner_id, company_id, shot_id, kind, text, expected_revision):
        if kind not in PART_ROLES or not text.strip() or len(text) > 20000:
            raise ValueError("Nội dung phiếu shot chưa hợp lệ")
        with self.connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            self._owned(connection, owner_id, company_id)
            shot = connection.execute("SELECT revision FROM shots WHERE id=? AND company_id=?", (shot_id, company_id)).fetchone()
            if not shot:
                from ai_neo.store import NotFound
                raise NotFound
            if shot["revision"] != expected_revision:
                raise ValueError("Shot đã thay đổi. Hãy tải lại trang trước khi lưu.")
            part = connection.execute("SELECT revision FROM shot_parts WHERE shot_id=? AND kind=?", (shot_id, kind)).fetchone()
            if kind == "lead" and connection.execute(
                "SELECT 1 FROM shot_parts WHERE shot_id=? AND kind!='lead' AND status!='done' LIMIT 1", (shot_id,)
            ).fetchone():
                raise ValueError("Cần hoàn tất năm phần chuyên môn trước khi tổng hợp")
            next_version = part["revision"] + 1
            status = "review" if kind == "lead" else "done"
            connection.execute("""UPDATE shot_parts SET revision=?,status=?,result_text=?,error_text='',updated_at=CURRENT_TIMESTAMP
                                  WHERE shot_id=? AND kind=?""", (next_version, status, text.strip(), shot_id, kind))
            connection.execute("INSERT INTO shot_part_versions(id,shot_id,kind,revision,result_text) VALUES (?,?,?,?,?)",
                               (_id(), shot_id, kind, next_version, text.strip()))
            connection.execute("UPDATE shots SET revision=revision+1,status=?,discord_notified=0 WHERE id=?",
                               ("review" if kind == "lead" else "draft", shot_id))
            if kind != "lead":
                self._refresh_lead(connection, shot_id)
            return shot["revision"] + 1

    def retry_shot_part(self, owner_id, company_id, shot_id, kind):
        if kind not in PART_ROLES:
            raise ValueError("Phiếu chuyên môn không tồn tại")
        with self.connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            self._owned(connection, owner_id, company_id)
            shot = connection.execute("SELECT id FROM shots WHERE id=? AND company_id=?", (shot_id, company_id)).fetchone()
            if not shot:
                from ai_neo.store import NotFound
                raise NotFound
            if kind == "lead":
                missing = connection.execute("SELECT 1 FROM shot_parts WHERE shot_id=? AND kind!='lead' AND status!='done' LIMIT 1",
                                             (shot_id,)).fetchone()
                if missing:
                    raise ValueError("Cần hoàn tất năm phần chuyên môn trước khi tổng hợp")
            connection.execute("""UPDATE shot_parts SET status='queued',error_text='',updated_at=CURRENT_TIMESTAMP
                                  WHERE shot_id=? AND kind=?""", (shot_id, kind))
            if kind != "lead":
                self._refresh_lead(connection, shot_id)
            else:
                connection.execute("UPDATE shots SET status='draft' WHERE id=?", (shot_id,))

    def claim_shot_part(self):
        from ai_neo.resource_limits import resource_gate
        with self.connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            part = connection.execute(f"""SELECT p.*, s.company_id,s.brief AS shot_brief,s.target_duration,s.aspect_ratio,
                                               s.number AS shot_number,e.number AS episode_number,e.brief AS episode_brief,
                                               e.id AS episode_id,e.budget_limit_usd,e.budget_approved
                                        FROM shot_parts p JOIN shots s ON s.id=p.shot_id
                                        JOIN episodes e ON e.id=s.episode_id
                                        WHERE p.status='queued' AND {resource_gate('s.company_id')}
                                        AND EXISTS (SELECT 1 FROM companies c WHERE c.id=s.company_id AND c.studio_profile='') ORDER BY p.updated_at,p.rowid LIMIT 1""").fetchone()
            if not part:
                return None
            role_title = PART_ROLES[part["kind"]][1]
            agent = connection.execute("""SELECT a.id AS agent_id,a.prompt AS agent_prompt,r.title AS role_title,
                                                r.responsibilities AS role_instructions,d.id AS department_id,
                                                d.name AS department_name,m.id AS model_id,m.base_url,m.model_name,
                                                m.modality,m.secret_env,m.api_key,m.input_cost_per_million,m.output_cost_per_million,m.pricing_confirmed,m.pricing_source,m.pricing_checked_at
                                         FROM agents a JOIN roles r ON r.id=a.role_id
                                         JOIN departments d ON d.id=r.department_id
                                         LEFT JOIN model_connections m ON m.id=d.model_id AND m.enabled=1
                                         WHERE a.company_id=? AND a.status='active' AND r.title=?
                                         ORDER BY a.rowid LIMIT 1""", (part["company_id"], role_title)).fetchone()
            if not agent or agent["modality"] != "text":
                connection.execute("UPDATE shot_parts SET status='waiting_model' WHERE shot_id=? AND kind=?",
                                   (part["shot_id"], part["kind"]))
                return True
            hostname = urlsplit(agent["base_url"]).hostname or ""
            local = hostname in ("localhost", "127.0.0.1", "host.docker.internal", "ollama", "0.0.0.0")
            if not local:
                spent = connection.execute("""SELECT COALESCE(SUM(u.estimated_cost_usd),0) FROM model_usage u
                                              JOIN shots s ON s.id=u.shot_id WHERE s.episode_id=?""",
                                           (part["episode_id"],)).fetchone()[0]
                if not part["budget_approved"] or spent >= part["budget_limit_usd"]:
                    connection.execute("UPDATE shot_parts SET status='blocked_budget' WHERE shot_id=? AND kind=?",
                                       (part["shot_id"], part["kind"]))
                    return True
            other = connection.execute("""SELECT kind,result_text,revision FROM shot_parts
                                          WHERE shot_id=? AND kind!='lead' ORDER BY rowid""", (part["shot_id"],)).fetchall()
            context = ""
            if part["kind"] == "lead":
                context = "\n".join(f"{PART_ROLES[row['kind']][0]} v{row['revision']}: {row['result_text'][:4000]}"
                                    for row in other)
                assets = connection.execute("""SELECT v.kind,v.version,v.file_name,v.source_url,v.sha256
                                               FROM shot_asset_refs r JOIN asset_versions v ON v.id=r.asset_id
                                               WHERE r.shot_id=? ORDER BY v.kind,v.version""", (part["shot_id"],)).fetchall()
                if assets:
                    context += "\nẢnh tham chiếu đã cố định:\n" + "\n".join(
                        f"{asset['kind']} v{asset['version']}: {asset['file_name'] or asset['source_url']} SHA256 {asset['sha256']}"
                        for asset in assets)
            prompt = (f"Brief tập: {part['episode_brief']}\nBrief shot: {part['shot_brief']}\n"
                      f"Thời lượng {part['target_duration']} giây, tỷ lệ {part['aspect_ratio']}.\n"
                      f"Viết phần {PART_ROLES[part['kind']][0]} có thể dựng phim. "
                      "Giữ thông tin cụ thể, không tự nhận đã được duyệt.\n" + context)
            connection.execute("UPDATE shot_parts SET status='running',agent_id=? WHERE shot_id=? AND kind=?",
                               (agent["agent_id"], part["shot_id"], part["kind"]))
            return {**dict(agent), "company_id": part["company_id"], "shot_id": part["shot_id"],
                    "kind": part["kind"], "part_revision": part["revision"], "title": f"E{part['episode_number']:02d}-S{part['shot_number']:02d}",
                    "brief": prompt, "previous": [], "error_text": part["error_text"], "step_kind": "custom"}

    def finish_shot_part(self, item, result, error=""):
        with self.connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            part = connection.execute("SELECT revision,status FROM shot_parts WHERE shot_id=? AND kind=?",
                                      (item["shot_id"], item["kind"])).fetchone()
            if not part or part["status"] != "running" or part["revision"] != item["part_revision"]:
                return False  # User edited the part while the model was running.
            if error:
                connection.execute("UPDATE shot_parts SET status='error',error_text=? WHERE shot_id=? AND kind=?",
                                   (error[:1000], item["shot_id"], item["kind"]))
                return True
            version = part["revision"] + 1
            status = "review" if item["kind"] == "lead" else "done"
            connection.execute("""UPDATE shot_parts SET status=?,revision=?,result_text=?,error_text='',updated_at=CURRENT_TIMESTAMP
                                  WHERE shot_id=? AND kind=?""", (status, version, result[:20000], item["shot_id"], item["kind"]))
            connection.execute("""INSERT INTO shot_part_versions(id,shot_id,kind,revision,result_text,agent_id)
                                  VALUES (?,?,?,?,?,?)""", (_id(), item["shot_id"], item["kind"], version,
                                                               result[:20000], item["agent_id"]))
            connection.execute("UPDATE shots SET revision=revision+1,status=?,discord_notified=0 WHERE id=?",
                               ("review" if item["kind"] == "lead" else "draft", item["shot_id"]))
            if item["kind"] != "lead":
                self._refresh_lead(connection, item["shot_id"])
            return True

    def approve_shot(self, owner_id, company_id, shot_id, revision, passcode):
        with self.connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            self._owned(connection, owner_id, company_id)
            if not self._check_passcode(connection, owner_id, passcode):
                return False
            shot = connection.execute("SELECT revision,status FROM shots WHERE id=? AND company_id=?", (shot_id, company_id)).fetchone()
            if not shot:
                from ai_neo.store import NotFound
                raise NotFound
            if shot["revision"] != revision or shot["status"] != "review":
                raise ValueError("Shot đã thay đổi hoặc chưa chờ duyệt. Hãy tải lại trang.")
            connection.execute("UPDATE shots SET status='approved',approved_revision=? WHERE id=?", (revision, shot_id))
            return True

    def unsent_shot_reviews(self):
        with self.connect() as connection:
            return connection.execute("""SELECT s.id,s.company_id,
                                              printf('E%02d-S%02d',e.number,s.number) AS title,
                                              'Shot lead' AS step_name,p.result_text,ds.webhook_url,
                                              '/companies/' || s.company_id || '/production/shots/' || s.id AS review_url
                                       FROM shots s JOIN episodes e ON e.id=s.episode_id
                                       JOIN shot_parts p ON p.shot_id=s.id AND p.kind='lead'
                                       JOIN companies c ON c.id=s.company_id
                                       JOIN discord_settings ds ON ds.user_id=c.owner_id
                                       WHERE s.status='review' AND s.discord_notified=0 AND ds.webhook_url!=''
                                       ORDER BY s.rowid LIMIT 20""").fetchall()

    def mark_shot_review_notified(self, shot_id):
        with self.connect() as connection:
            connection.execute("UPDATE shots SET discord_notified=1 WHERE id=? AND status='review'", (shot_id,))
