"""Episodes, shots and budget approval."""

import hmac
import time
from ai_neo.production.common import PART_ROLES
from ai_neo.production.common import _id


class EpisodesMixin:
    def create_episode(self, owner_id, company_id, title, brief, budget=0):
        if not title.strip() or len(title) > 180 or len(brief) > 6000 or not 0 <= budget <= 1_000_000:
            raise ValueError("Tên hoặc brief tập chưa hợp lệ")
        episode_id = _id()
        with self.connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            self._owned(connection, owner_id, company_id)
            self._require_workflow(connection, company_id, "custom")
            number = connection.execute("SELECT COALESCE(MAX(number),0)+1 FROM episodes WHERE company_id=?",
                                        (company_id,)).fetchone()[0]
            connection.execute("""INSERT INTO episodes(id,company_id,number,title,brief,budget_limit_usd)
                                  VALUES (?,?,?,?,?,?)""",
                               (episode_id, company_id, number, title.strip(), brief.strip(), budget))
        return episode_id

    def create_shot(self, owner_id, company_id, episode_id, brief, duration, aspect):
        if not brief.strip() or len(brief) > 6000 or not .5 <= duration <= 180 or aspect not in ("16:9", "9:16", "1:1", "2.39:1"):
            raise ValueError("Brief, thời lượng hoặc tỷ lệ shot chưa hợp lệ")
        shot_id = _id()
        with self.connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            self._owned(connection, owner_id, company_id)
            self._require_workflow(connection, company_id, "custom")
            if not connection.execute("SELECT 1 FROM episodes WHERE id=? AND company_id=?", (episode_id, company_id)).fetchone():
                from ai_neo.store import NotFound
                raise NotFound
            number = connection.execute("SELECT COALESCE(MAX(number),0)+1 FROM shots WHERE episode_id=?",
                                        (episode_id,)).fetchone()[0]
            connection.execute("""INSERT INTO shots(id,company_id,episode_id,number,brief,target_duration,aspect_ratio)
                                  VALUES (?,?,?,?,?,?,?)""", (shot_id, company_id, episode_id, number, brief.strip(), duration, aspect))
            connection.executemany("INSERT INTO shot_parts(shot_id,kind,status) VALUES (?,?,?)",
                                   ((shot_id, kind, "blocked" if kind == "lead" else "queued") for kind in PART_ROLES))
        return shot_id

    def production(self, owner_id, company_id):
        with self.connect() as connection:
            self._owned(connection, owner_id, company_id)
            episodes = connection.execute("""SELECT e.*,
                            COALESCE((SELECT SUM(u.estimated_cost_usd) FROM model_usage u
                                      JOIN shots s ON s.id=u.shot_id WHERE s.episode_id=e.id),0) AS spent_usd
                            FROM episodes e WHERE e.company_id=? ORDER BY e.number""", (company_id,)).fetchall()
            shots = connection.execute("""SELECT s.*,l.take_id,l.shot_revision,v.status AS take_status
                                          FROM shots s LEFT JOIN shot_take_links l ON l.shot_id=s.id
                                          LEFT JOIN video_takes v ON v.id=l.take_id
                                          WHERE s.company_id=? ORDER BY s.episode_id,s.number""",
                                       (company_id,)).fetchall()
            return episodes, shots

    @staticmethod
    def _check_passcode(connection, owner_id, passcode):
        from ai_neo.store import password_digest
        credential = connection.execute("SELECT * FROM mcp_credentials WHERE user_id=?", (owner_id,)).fetchone()
        now = int(time.time())
        if not credential:
            raise ValueError("Hãy tạo passcode tại MCP & xác nhận trước")
        if credential["locked_until"] > now:
            raise ValueError("Passcode đang khóa tạm thời. Thử lại sau 15 phút.")
        valid = hmac.compare_digest(password_digest(passcode, credential["passcode_salt"]), credential["passcode_hash"])
        if not valid:
            attempts = credential["failed_attempts"] + 1
            connection.execute("UPDATE mcp_credentials SET failed_attempts=?,locked_until=? WHERE user_id=?",
                               (0 if attempts >= 5 else attempts, now + 900 if attempts >= 5 else 0, owner_id))
            return False
        connection.execute("UPDATE mcp_credentials SET failed_attempts=0,locked_until=0 WHERE user_id=?", (owner_id,))
        return True

    def approve_episode_budget(self, owner_id, company_id, episode_id, budget, passcode):
        if not 0 < budget <= 1_000_000:
            raise ValueError("Trần chi phí phải lớn hơn 0 USD")
        with self.connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            self._owned(connection, owner_id, company_id)
            if not connection.execute("SELECT 1 FROM episodes WHERE id=? AND company_id=?", (episode_id, company_id)).fetchone():
                from ai_neo.store import NotFound
                raise NotFound
            if not self._check_passcode(connection, owner_id, passcode):
                return False
            connection.execute("UPDATE episodes SET budget_limit_usd=?,budget_approved=1 WHERE id=?", (budget, episode_id))
            connection.execute("""UPDATE shot_parts SET status='queued' WHERE status='blocked_budget'
                                  AND shot_id IN (SELECT id FROM shots WHERE episode_id=?)""", (episode_id,))
            return True

    def shot_detail(self, owner_id, company_id, shot_id):
        with self.connect() as connection:
            self._owned(connection, owner_id, company_id)
            shot = connection.execute("""SELECT s.*, e.number AS episode_number,e.title AS episode_title,e.brief AS episode_brief
                                         FROM shots s JOIN episodes e ON e.id=s.episode_id
                                         WHERE s.id=? AND s.company_id=?""", (shot_id, company_id)).fetchone()
            if not shot:
                from ai_neo.store import NotFound
                raise NotFound
            parts = connection.execute("SELECT * FROM shot_parts WHERE shot_id=?", (shot_id,)).fetchall()
            history = connection.execute("SELECT * FROM shot_part_versions WHERE shot_id=? ORDER BY rowid DESC", (shot_id,)).fetchall()
            return shot, {part["kind"]: part for part in parts}, history
