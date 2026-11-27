"""Company performance and management reports."""

import time
from ai_neo.store.common import new_id
from ai_neo.usage_periods import usage_window, usage_time_clause


class ReportsMixin:
    def insights(self, owner_id, company_id, period='all', on_date=''):
        with self.connect() as connection:
            self._owned(connection, owner_id, company_id)
            time_clause, time_params = usage_time_clause(usage_window(period, on_date))
            by_agent = connection.execute(
                f"""SELECT a.name, r.title AS role_title, COALESCE(SUM(u.total_tokens),0) AS tokens,
                          COALESCE(SUM(u.estimated_cost_usd),0) AS cost, COUNT(u.id) AS calls
                   FROM agents a JOIN roles r ON r.id = a.role_id
                   LEFT JOIN model_usage u ON u.agent_id = a.id{time_clause}
                   WHERE a.company_id = ? GROUP BY a.id ORDER BY tokens DESC, a.name""",
                (*time_params, company_id),
            ).fetchall()
            by_department = connection.execute(
                f"""SELECT d.name, COALESCE(SUM(u.total_tokens),0) AS tokens,
                          COALESCE(SUM(u.estimated_cost_usd),0) AS cost, COUNT(u.id) AS calls
                   FROM departments d LEFT JOIN model_usage u ON u.department_id = d.id{time_clause}
                   WHERE d.company_id = ? GROUP BY d.id ORDER BY d.position""",
                (*time_params, company_id),
            ).fetchall()
            reports = connection.execute(
                """SELECT i.*, a.name AS agent_name, d.name AS department_name
                   FROM insight_reports i LEFT JOIN agents a ON a.id = i.agent_id
                   LEFT JOIN departments d ON d.id = i.department_id
                   WHERE i.company_id = ? ORDER BY i.created_at DESC, i.rowid DESC LIMIT 40""",
                (company_id,),
            ).fetchall()
            return by_agent, by_department, reports

    def generate_reports(self):
        """Daily rule-based advice: no model calls or token costs."""
        with self.connect() as connection:
            day = time.strftime("%Y-%m-%d", time.gmtime())
            for company in connection.execute("SELECT id FROM companies").fetchall():
                company_id = company["id"]
                departments = connection.execute(
                    "SELECT id,name FROM departments WHERE company_id = ? ORDER BY position", (company_id,)
                ).fetchall()
                for department in departments:
                    agents = connection.execute(
                        """SELECT a.id,a.name,r.title FROM agents a JOIN roles r ON r.id = a.role_id
                           WHERE r.department_id = ? AND a.status = 'active'""", (department["id"],)
                    ).fetchall()
                    errors = connection.execute(
                        """SELECT COUNT(*) FROM workflow_jobs j JOIN workflow_steps s ON s.id = j.step_id
                           JOIN roles r ON r.id = s.role_id WHERE r.department_id = ? AND j.status = 'error'""",
                        (department["id"],),
                    ).fetchone()[0]
                    troubled = connection.execute(
                        """SELECT a.name, COUNT(*) AS failures FROM workflow_jobs j
                           JOIN agents a ON a.id = j.agent_id JOIN roles r ON r.id = a.role_id
                           WHERE r.department_id = ? AND j.status = 'error'
                           GROUP BY a.id ORDER BY failures DESC LIMIT 1""",
                        (department["id"],),
                    ).fetchone()
                    usage = connection.execute(
                        "SELECT COALESCE(SUM(total_tokens),0), COALESCE(SUM(estimated_cost_usd),0) FROM model_usage WHERE department_id = ?",
                        (department["id"],),
                    ).fetchone()
                    manager = next((a for a in agents if a["title"] == "Quản lý phòng ban"), None)
                    body = (f"{department['name']}: {len(agents)} nhân sự đang làm việc; {errors} việc lỗi; "
                            f"{usage[0]} token, chi phí ước tính ${usage[1]:.4f}. "
                            + (f"Ưu tiên hướng dẫn {troubled['name']}; rà soát brief, model và prompt của việc lỗi theo phản hồi." if troubled
                               else "Tiếp tục theo dõi chất lượng; cập nhật prompt khi có phản hồi mới."))
                    self._insert_report(connection, company_id, manager["id"] if manager else None,
                                        "manager", department["id"], day, body)
                totals = connection.execute(
                    "SELECT COALESCE(SUM(total_tokens),0), COALESCE(SUM(estimated_cost_usd),0) FROM model_usage WHERE company_id = ?",
                    (company_id,),
                ).fetchone()
                waiting = connection.execute(
                    "SELECT COUNT(*) FROM workflow_jobs WHERE company_id = ? AND status = 'waiting_model'",
                    (company_id,),
                ).fetchone()[0]
                expensive = connection.execute(
                    """SELECT d.name, SUM(u.estimated_cost_usd) AS cost FROM model_usage u
                       JOIN departments d ON d.id = u.department_id WHERE u.company_id = ?
                       GROUP BY d.id ORDER BY cost DESC LIMIT 1""", (company_id,)
                ).fetchone()
                advice = (f"Tổng {totals[0]} token; chi phí ước tính ${totals[1]:.4f}; "
                          f"{waiting} việc chờ model. "
                          + (f"Phòng tốn nhiều nhất: {expensive['name']} (${expensive['cost']:.4f}). " if expensive else "") +
                          "Ưu tiên model local cho bản nháp, giới hạn độ dài brief, tái sử dụng asset đã duyệt và chỉ chạy lại bước bị lỗi.")
                for kind, title, body in (("director", "Phó giám đốc cải tiến", advice),
                                          ("token", "Chuyên viên thống kê token",
                                           f"Đã ghi nhận {totals[0]} token và ${totals[1]:.4f} chi phí ước tính. Xem bảng theo nhân sự/phòng ban bên dưới.")):
                    agent = connection.execute(
                        """SELECT a.id FROM agents a JOIN roles r ON r.id = a.role_id
                           WHERE a.company_id = ? AND r.title = ? AND a.status = 'active' LIMIT 1""",
                        (company_id, title),
                    ).fetchone()
                    self._insert_report(connection, company_id, agent["id"] if agent else None,
                                        kind, None, day, body)

    @staticmethod
    def _insert_report(connection, company_id, agent_id, kind, department_id, day, body):
        existing = connection.execute(
            """SELECT id FROM insight_reports WHERE company_id = ? AND kind = ?
               AND department_id IS ? AND report_day = ?""", (company_id, kind, department_id, day)
        ).fetchone()
        if existing is None:
            connection.execute(
                """INSERT INTO insight_reports (id,company_id,agent_id,kind,department_id,report_day,body)
                   VALUES (?,?,?,?,?,?,?)""",
                (new_id(), company_id, agent_id, kind, department_id, day, body),
            )
        else:
            connection.execute(
                "UPDATE insight_reports SET agent_id = ?, body = ?, created_at = CURRENT_TIMESTAMP WHERE id = ?",
                (agent_id, body, existing["id"]),
            )
