"""Deputy director audits and performance rewards."""

from datetime import datetime
from zoneinfo import ZoneInfo
import json


class DirectorMixin:
    def director_audit(self):
        today = datetime.now(ZoneInfo('Asia/Ho_Chi_Minh')).date().isoformat()
        with self.connect() as connection:
            for company in connection.execute("SELECT id FROM companies").fetchall():
                company_id = company["id"]
                existing = connection.execute(
                    "SELECT id,report_json FROM office_mail WHERE company_id=? AND kind='director' AND date(created_at,'+7 hours')=?",
                    (company_id, today),
                ).fetchone()
                if existing and existing["report_json"]:
                    continue
                director = connection.execute(
                    """SELECT a.id FROM agents a JOIN roles r ON r.id=a.role_id WHERE a.company_id=?
                       AND a.status='active' AND r.title='Phó giám đốc cải tiến' LIMIT 1""", (company_id,),
                ).fetchone()
                if not director:
                    continue
                departments = [dict(row) for row in connection.execute(
                    """SELECT d.name,COUNT(a.id) AS staff,
                              SUM(CASE WHEN EXISTS(SELECT 1 FROM tasks t WHERE t.agent_id=a.id AND t.status='doing') THEN 1 ELSE 0 END) AS busy,
                              COALESCE(SUM(f.completed),0) AS completed,COALESCE(SUM(f.debt),0) AS debt
                       FROM departments d LEFT JOIN roles r ON r.department_id=d.id
                       LEFT JOIN agents a ON a.role_id=r.id AND a.status='active'
                       LEFT JOIN agent_finances f ON f.agent_id=a.id
                       WHERE d.company_id=? GROUP BY d.id ORDER BY d.position""", (company_id,),
                ).fetchall()]
                agents = [dict(row) for row in connection.execute(
                    """SELECT a.name,d.name AS department,COALESCE(f.completed,0) AS completed,
                              COALESCE(f.rating_total,0) AS rating_total,COALESCE(f.rating_count,0) AS rating_count,
                              COALESCE(f.level,1) AS level,COALESCE(f.balance,0) AS balance,
                              COALESCE(f.debt,0) AS debt,
                              (SELECT COUNT(*) FROM tasks t WHERE t.agent_id=a.id AND t.status='doing') AS open_tasks
                       FROM agents a JOIN roles r ON r.id=a.role_id JOIN departments d ON d.id=r.department_id
                       LEFT JOIN agent_finances f ON f.agent_id=a.id
                       WHERE a.company_id=? AND a.status='active' ORDER BY d.position,a.name""", (company_id,),
                ).fetchall()]
                report = {
                    "totals": {"staff": len(agents), "busy": sum(a["open_tasks"] > 0 for a in agents),
                               "completed": sum(a["completed"] for a in agents),
                               "debt": sum(a["debt"] for a in agents)},
                    "departments": departments,
                    "top_agents": sorted(({
                        "name": a["name"], "department": a["department"],
                        "completed": a["completed"], "level": a["level"],
                        "rating": round(a["rating_total"] / a["rating_count"], 1) if a["rating_count"] else None,
                    } for a in agents), key=lambda a: (-a["completed"], a["name"]))[:5],
                }
                body = ("Tổng quan nhân sự, tiến độ và dư nợ theo phòng ban. Giao thêm việc cho người rảnh; "
                        "đánh giá 4–5 sao để xét thăng tiến theo kết quả.")
                if existing:
                    connection.execute("UPDATE office_mail SET body=?,report_json=? WHERE id=?",
                                       (body, json.dumps(report, ensure_ascii=False), existing["id"]))
                else:
                    self._mail(connection, company_id, director["id"], "director", "Kiểm kê nhân sự và Liem Coin",
                               body, report=report)
