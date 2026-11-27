"""Passcode approvals and MCP video requests."""

import hashlib
import hmac
import json
import re
import secrets
import time
from ai_neo.resource_limits import resource_gate
from ai_neo.store.common import new_id, password_digest, token_digest, NotFound


class MCPStoreMixin:
    def mcp_list_jobs(self, owner_id, company_id):
        with self.connect() as connection:
            self._owned(connection, owner_id, company_id)
            return connection.execute('''SELECT j.id,j.title,j.status,j.step_id,s.kind AS step_kind
                FROM workflow_jobs j JOIN workflow_steps s ON s.id=j.step_id
                WHERE j.company_id=? ORDER BY j.created_at DESC,j.rowid DESC LIMIT 500''',
                (company_id,)).fetchall()

    def setup_mcp(self, user_id, passcode):
        if not 8 <= len(passcode) <= 64 or "\x00" in passcode or passcode.isspace():
            raise ValueError("Passcode cần từ 8 đến 64 ký tự.")
        salt = secrets.token_bytes(16)
        token = secrets.token_urlsafe(32)
        with self.connect() as connection:
            if connection.execute("SELECT 1 FROM users WHERE id = ? AND is_active = 1", (user_id,)).fetchone() is None:
                raise NotFound
            connection.execute("""INSERT INTO mcp_credentials (user_id,token_hash,passcode_salt,passcode_hash)
                                  VALUES (?,?,?,?) ON CONFLICT(user_id) DO UPDATE SET
                                  token_hash=excluded.token_hash,passcode_salt=excluded.passcode_salt,
                                  passcode_hash=excluded.passcode_hash,failed_attempts=0,locked_until=0""",
                               (user_id, token_digest(token), salt, password_digest(passcode, salt)))
        return token

    def mcp_enabled(self, user_id):
        with self.connect() as connection:
            return connection.execute("SELECT 1 FROM mcp_credentials WHERE user_id = ?", (user_id,)).fetchone() is not None

    def mcp_user(self, token):
        if not token or len(token) > 128:
            return None
        with self.connect() as connection:
            return connection.execute("""SELECT u.id,u.email FROM users u JOIN mcp_credentials m ON m.user_id=u.id
                                         WHERE m.token_hash=? AND u.is_active=1""", (token_digest(token),)).fetchone()

    def video_images(self, owner_id, company_id, job_id):
        with self.connect() as connection:
            self._owned(connection, owner_id, company_id)
            if connection.execute("SELECT 1 FROM workflow_jobs WHERE id=? AND company_id=?", (job_id,company_id)).fetchone() is None:
                raise NotFound
            rows = connection.execute("""SELECT wr.result_text FROM workflow_runs wr JOIN workflow_jobs j ON j.id=wr.job_id
                                         JOIN workflow_steps s ON s.id=wr.step_id WHERE j.id=? AND j.company_id=?
                                         AND s.kind IN ('character','background','prop') ORDER BY wr.rowid""",
                                      (job_id, company_id)).fetchall()
        found = []
        for row in rows:
            match = re.match(r"Ảnh đã tạo: /companies/[a-f0-9-]{36}/artifacts/([a-f0-9-]+_[a-f0-9-]+\.(?:png|jpg))", row["result_text"])
            if match:
                path = self.path.parent / "artifacts" / company_id / match[1]
                if path.is_file():
                    found.append(path)
        return found

    def mcp_request(self, owner_id, company_id, kind, target_id):
        if kind not in ("script_approve", "video_render", "take_approve"):
            raise ValueError("Loại yêu cầu chưa hợp lệ.")
        self.require_workflow(owner_id, company_id, 'custom')
        images = self.video_images(owner_id, company_id, target_id)[-12:] if kind == "video_render" else []
        if kind == "video_render" and not images:
            raise ValueError("Công việc chưa có ảnh AI cục bộ để dựng video nháp.")
        with self.connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            self._owned(connection, owner_id, company_id)
            if not connection.execute("SELECT 1 FROM mcp_credentials WHERE user_id=?", (owner_id,)).fetchone():
                raise ValueError("Hãy tạo passcode MCP trước.")
            snapshot = ""
            if kind == "script_approve":
                job = connection.execute("""SELECT j.step_id,j.result_text FROM workflow_jobs j
                                            JOIN workflow_steps s ON s.id=j.step_id
                                            WHERE j.id=? AND j.company_id=? AND j.status='review' AND s.kind='script'""",
                                         (target_id,company_id)).fetchone()
                if not job:
                    raise ValueError("Kịch bản không còn ở trạng thái chờ duyệt.")
                snapshot = job["step_id"] + ":" + hashlib.sha256(job["result_text"].encode()).hexdigest()
            elif kind == "video_render":
                if not connection.execute("SELECT 1 FROM workflow_jobs WHERE id=? AND company_id=?", (target_id,company_id)).fetchone():
                    raise NotFound
                snapshot = json.dumps([{"name": path.name, "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
                                       for path in images], separators=(",", ":"))
            else:
                if not connection.execute("SELECT 1 FROM video_takes WHERE id=? AND company_id=? AND status='review'", (target_id,company_id)).fetchone():
                    raise ValueError("Take không còn ở trạng thái chờ duyệt.")
            existing = connection.execute("""SELECT id FROM mcp_approvals WHERE user_id=? AND company_id=?
                                             AND kind=? AND target_id=? AND snapshot=? AND status='pending'
                                             ORDER BY created_at DESC LIMIT 1""",
                                          (owner_id, company_id, kind, target_id, snapshot)).fetchone()
            if existing:
                return existing["id"]
            request_id = new_id()
            connection.execute("""INSERT INTO mcp_approvals(id,user_id,company_id,kind,target_id,snapshot,created_at)
                                  VALUES (?,?,?,?,?,?,?)""", (request_id,owner_id,company_id,kind,target_id,snapshot,int(time.time())))
            return request_id

    def mcp_approval(self, owner_id, request_id):
        with self.connect() as connection:
            row = connection.execute("""SELECT a.*,c.name AS company_name FROM mcp_approvals a
                                        JOIN companies c ON c.id=a.company_id
                                        WHERE a.id=? AND a.user_id=? AND c.owner_id=?""", (request_id,owner_id,owner_id)).fetchone()
            if row is None:
                raise NotFound
            return row

    def mcp_approvals(self, owner_id):
        with self.connect() as connection:
            return connection.execute("""SELECT a.*,c.name AS company_name FROM mcp_approvals a
                                         JOIN companies c ON c.id=a.company_id
                                         WHERE a.user_id=? AND c.owner_id=? ORDER BY a.created_at DESC LIMIT 50""",
                                      (owner_id,owner_id)).fetchall()

    def unsent_mcp_approvals(self):
        with self.connect() as connection:
            return connection.execute("""SELECT a.id,a.kind,a.company_id,c.name AS company_name,ds.webhook_url
                                         FROM mcp_approvals a JOIN companies c ON c.id=a.company_id
                                         JOIN discord_settings ds ON ds.user_id=a.user_id
                                         WHERE a.status='pending' AND a.discord_notified=0 AND ds.webhook_url<>''
                                         ORDER BY a.created_at LIMIT 10""").fetchall()

    def mark_mcp_discord_notified(self, request_id):
        with self.connect() as connection:
            connection.execute("UPDATE mcp_approvals SET discord_notified=1 WHERE id=?", (request_id,))

    def mcp_decide(self, owner_id, request_id, passcode, approve):
        now = int(time.time())
        with self.connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            credential = connection.execute("SELECT * FROM mcp_credentials WHERE user_id=?", (owner_id,)).fetchone()
            if credential is None:
                raise ValueError("Chưa thiết lập passcode MCP.")
            if credential["locked_until"] > now:
                raise ValueError("Passcode đang khóa tạm thời. Thử lại sau 15 phút.")
            valid = hmac.compare_digest(password_digest(passcode, credential["passcode_salt"]), credential["passcode_hash"])
            if not valid:
                attempts = credential["failed_attempts"] + 1
                connection.execute("UPDATE mcp_credentials SET failed_attempts=?,locked_until=? WHERE user_id=?",
                                   (0 if attempts >= 5 else attempts, now + 900 if attempts >= 5 else 0, owner_id))
                return False
            connection.execute("UPDATE mcp_credentials SET failed_attempts=0,locked_until=0 WHERE user_id=?", (owner_id,))
            request = connection.execute("""SELECT a.* FROM mcp_approvals a JOIN companies c ON c.id=a.company_id
                                            WHERE a.id=? AND a.user_id=? AND c.owner_id=? AND a.status='pending'""",
                                         (request_id,owner_id,owner_id)).fetchone()
            if request is None or now - request["created_at"] > 86400:
                raise ValueError("Yêu cầu không còn hiệu lực hoặc đã được xử lý.")
            if approve:
                self._require_workflow(connection, request['company_id'], 'custom')
            result = "Đã từ chối"
            job = None
            if request["kind"] == "script_approve":
                job = connection.execute("""SELECT j.* FROM workflow_jobs j JOIN workflow_steps s ON s.id=j.step_id
                                            WHERE j.id=? AND j.company_id=? AND j.status='review' AND s.kind='script'""",
                                         (request["target_id"],request["company_id"])).fetchone()
                if not job or request["snapshot"] != job["step_id"] + ":" + hashlib.sha256(job["result_text"].encode()).hexdigest():
                    raise ValueError("Kịch bản đã thay đổi; cần tạo yêu cầu duyệt mới.")
            if approve:
                if request["kind"] == "script_approve":
                    connection.execute("UPDATE workflow_runs SET review_decision='approved' WHERE id=(SELECT id FROM workflow_runs WHERE job_id=? ORDER BY rowid DESC LIMIT 1)", (job['id'],))
                    self._pay_agent(connection, request["company_id"], job["agent_id"], 4,
                                    "Kịch bản duyệt qua MCP", job_id=job['id'])
                    self._advance(connection, job)
                    result = "Đã duyệt kịch bản và chuyển bước tiếp"
                elif request["kind"] == "video_render":
                    take_id = new_id()
                    connection.execute("INSERT INTO video_takes(id,company_id,job_id,image_manifest) VALUES (?,?,?,?)",
                                       (take_id,request["company_id"],request["target_id"],request["snapshot"]))
                    result = take_id
                else:
                    cursor = connection.execute("""UPDATE video_takes SET status='approved',updated_at=CURRENT_TIMESTAMP
                                                   WHERE id=? AND company_id=? AND status='review'""",
                                                (request["target_id"],request["company_id"]))
                    if cursor.rowcount != 1:
                        raise ValueError("Take đã thay đổi; cần tạo yêu cầu duyệt mới.")
                    result = "Đã duyệt take"
            elif request["kind"] == "script_approve":
                replacement = self._agent_for_step(connection, request["company_id"], job["step_id"])
                connection.execute("""UPDATE workflow_jobs SET status=?,agent_id=?,error_text=?,
                                      discord_notified=0,updated_at=CURRENT_TIMESTAMP WHERE id=?""",
                                   ("queued" if replacement else "waiting_model", replacement,
                                    "Kịch bản bị từ chối qua MCP; vui lòng viết lại.", job["id"]))
                result = "Đã từ chối kịch bản và yêu cầu viết lại"
            elif request["kind"] == "take_approve":
                cursor = connection.execute("""UPDATE video_takes SET status='rejected',updated_at=CURRENT_TIMESTAMP
                                               WHERE id=? AND company_id=? AND status='review'""",
                                            (request["target_id"],request["company_id"]))
                if cursor.rowcount != 1:
                    raise ValueError("Take đã thay đổi; cần tạo yêu cầu duyệt mới.")
                result = "Đã từ chối take"
            connection.execute("UPDATE mcp_approvals SET status=?,result_text=?,decided_at=? WHERE id=?",
                               ("approved" if approve else "rejected",result,now,request_id))
            return True

    def video_takes(self, owner_id, company_id, job_id):
        with self.connect() as connection:
            self._owned(connection, owner_id, company_id)
            return connection.execute("SELECT * FROM video_takes WHERE company_id=? AND job_id=? ORDER BY created_at DESC,rowid DESC",
                                      (company_id,job_id)).fetchall()

    def video_take(self, owner_id, company_id, take_id):
        with self.connect() as connection:
            self._owned(connection, owner_id, company_id)
            row = connection.execute("SELECT * FROM video_takes WHERE id=? AND company_id=?", (take_id,company_id)).fetchone()
            if row is None:
                raise NotFound
            return row

    def claim_video_take(self):
        with self.connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(f"SELECT * FROM video_takes WHERE status='queued' AND {resource_gate('video_takes.company_id')} ORDER BY rowid LIMIT 1").fetchone()
            if row:
                connection.execute("UPDATE video_takes SET status='rendering',updated_at=CURRENT_TIMESTAMP WHERE id=?", (row["id"],))
            return dict(row) if row else None

    def finish_video_take(self, take_id, file_name="", error_text=""):
        with self.connect() as connection:
            connection.execute("""UPDATE video_takes SET status=?,file_name=?,error_text=?,updated_at=CURRENT_TIMESTAMP
                                  WHERE id=? AND status='rendering'""",
                               ("error" if error_text else "review",file_name,error_text[:1000],take_id))

    def recover_video_takes(self):
        with self.connect() as connection:
            connection.execute("UPDATE video_takes SET status='queued' WHERE status='rendering'")
