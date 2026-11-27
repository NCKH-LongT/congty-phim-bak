"""Liem Coin balances, payroll and employee needs."""

from uuid import uuid4


class WalletsMixin:
    @staticmethod
    def _wallet(connection, agent_id, company_id):
        connection.execute(
            "INSERT OR IGNORE INTO agent_finances(agent_id,company_id) VALUES (?,?)",
            (agent_id, company_id),
        )
        return connection.execute("SELECT * FROM agent_finances WHERE agent_id=?", (agent_id,)).fetchone()

    @staticmethod
    def _coin(connection, company_id, agent_id, kind, amount, note):
        wallet = connection.execute("SELECT balance FROM agent_finances WHERE agent_id=?", (agent_id,)).fetchone()
        balance = wallet["balance"] + amount
        if balance < 0:
            raise ValueError("Số xu không đủ")
        connection.execute("UPDATE agent_finances SET balance=? WHERE agent_id=?", (balance, agent_id))
        connection.execute(
            "INSERT INTO coin_ledger(id,company_id,agent_id,kind,amount,balance_after,note) VALUES (?,?,?,?,?,?,?)",
            (str(uuid4()), company_id, agent_id, kind, amount, balance, note),
        )

    def _pay_agent(self, connection, company_id, agent_id, rating, note, *, task_id=None, job_id=None):
        if not agent_id:
            return
        agent = connection.execute(
            "SELECT a.name FROM agents a WHERE a.id=? AND a.company_id=? AND a.status='active'",
            (agent_id, company_id),
        ).fetchone()
        if not agent:
            return
        wallet = self._wallet(connection, agent_id, company_id)
        hire = connection.execute('SELECT * FROM owner_coin_hires WHERE task_id=?', (task_id,)).fetchone() if task_id else None
        if hire and hire['status'] != 'held':
            raise ValueError('Khoản xu giao việc không còn được giữ; hãy giao việc lại.')
        salary = hire['amount'] if hire else wallet["salary"]
        if hire:
            connection.execute("UPDATE owner_coin_hires SET status='paid' WHERE task_id=? AND status='held'", (task_id,))
        self._coin(connection, company_id, agent_id, "hire_salary" if hire else "salary", salary, note)
        repayment = min(wallet["debt"], max(1, salary // 4))
        if repayment:
            self._coin(connection, company_id, agent_id, "repayment", -repayment, "Trả nợ ngân hàng từ lương")
            connection.execute("UPDATE agent_finances SET debt=debt-? WHERE agent_id=?", (repayment, agent_id))
        connection.execute(
            """UPDATE agent_finances SET completed=completed+1,rating_total=rating_total+?,
               rating_count=rating_count+1,spirit=MIN(100,spirit+8) WHERE agent_id=?""", (rating, agent_id),
        )
        run = connection.execute(
            """SELECT r.id FROM workflow_runs r JOIN workflow_jobs j ON j.id=r.job_id
               WHERE j.id=? AND j.company_id=? AND r.step_id=j.step_id AND r.agent_id=?
               ORDER BY r.created_at DESC,r.rowid DESC LIMIT 1""", (job_id, company_id, agent_id),
        ).fetchone() if job_id else None
        self._mail(connection, company_id, agent_id, "work", f"{agent['name']} báo cáo hoàn tất",
                   f"Đã hoàn tất: {note}. Khách hàng đánh giá {rating}/5. Nhận {salary} Liem Coin"
                   + (f", tự trả {repayment} xu nợ ngân hàng." if repayment else "."),
                   task_id=task_id, job_id=job_id, run_id=run['id'] if run else None)
        updated = connection.execute("SELECT * FROM agent_finances WHERE agent_id=?", (agent_id,)).fetchone()
        self._refresh_mood(connection,agent_id)
        next_level = updated["level"] + 1
        threshold = {2: 5, 3: 12, 4: 25}.get(next_level)
        if threshold and updated["completed"] >= threshold and updated["rating_total"] / updated["rating_count"] >= 4:
            new_salary = 30 + (next_level - 1) * 10
            connection.execute("UPDATE agent_finances SET level=?,salary=? WHERE agent_id=?",
                               (next_level, new_salary, agent_id))
            director = connection.execute(
                """SELECT a.id FROM agents a JOIN roles r ON r.id=a.role_id
                   WHERE a.company_id=? AND r.title='Phó giám đốc cải tiến' AND a.status='active' LIMIT 1""",
                (company_id,),
            ).fetchone()
            self._mail(connection, company_id, director["id"] if director else None,
                       "promotion", f"Đề xuất thăng tiến: {agent['name']}",
                       f"{agent['name']} đạt {updated['completed']} việc đã duyệt, điểm hài lòng trung bình "
                       f"{updated['rating_total']/updated['rating_count']:.1f}/5. "
                       f"Đã nâng lên bậc {next_level}, lương mỗi việc {new_salary} Liem Coin; "
                       f"giảm {next_level-1} xu cho mỗi lượt ăn/chơi.")

    def office_finances(self, owner_id, company_id):
        with self.connect() as connection:
            self._owned(connection, owner_id, company_id)
            rows = connection.execute(
                """SELECT a.id,COALESCE(f.balance,0) AS balance,COALESCE(f.debt,0) AS debt,
                          COALESCE(f.salary,30) AS salary,COALESCE(f.level,1) AS level,
                          COALESCE(f.completed,0) AS completed,COALESCE(f.hunger,35) AS hunger,
                          COALESCE(f.mood,'bình thường') AS mood,COALESCE(f.spirit,60) AS spirit,
                          COALESCE(f.rating_total,0) AS rating_total,COALESCE(f.rating_count,0) AS rating_count,
                          COALESCE((SELECT SUM(l.amount) FROM coin_ledger l
                                    WHERE l.agent_id=a.id AND l.kind IN ('salary','hire_salary','system_salary')),0) AS earned,
                          MAX(0,CAST(julianday('now')-julianday(db.value) AS INTEGER)) AS tenure_days
                   FROM agents a CROSS JOIN database_meta db
                   LEFT JOIN agent_finances f ON f.agent_id=a.id
                   WHERE a.company_id=? AND a.status='active' AND db.key='created_at'""", (company_id,),
            ).fetchall()
            visits = {row['agent_id']: dict(row) for row in connection.execute(
                """SELECT v.id,v.agent_id,v.place,v.kind,v.arrived_at,r.status AS ride_status,r.car,r.starts_at,r.ends_at
                FROM office_visits v LEFT JOIN office_bumper_rides r ON r.visit_id=v.id
                WHERE v.company_id=? AND v.status='traveling'""", (company_id,))}
            return {row["id"]: dict(row) | {
                "visit": visits.get(row['id']),
                "loan_limit": row["salary"] * (2 + min(max(0, row["tenure_days"] or 0) // 30, 3)),
                "health": max(0, min(100, 100 - round(row["hunger"] * .55)
                                          - (10 if row["mood"] == "buồn" else 0))),
            } for row in rows}

    @staticmethod
    def _refresh_mood(connection, agent_id):
        connection.execute("""UPDATE agent_finances SET mood=CASE WHEN hunger>=75 THEN 'đói'
            WHEN spirit<35 OR balance=0 OR debt>salary*2 THEN 'buồn' WHEN spirit>=75 OR balance>=salary THEN 'vui'
            ELSE 'bình thường' END WHERE agent_id=?""", (agent_id,))
