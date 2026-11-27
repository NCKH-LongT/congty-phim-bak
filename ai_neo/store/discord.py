"""Discord configuration, review messages and notification state."""

import os
import re
from urllib.parse import urlsplit
from ai_neo.store.common import new_id, NotFound


class DiscordStoreMixin:
    def bootstrap_admin_discord_webhook(self):
        """Honor the legacy env webhook without replacing a user's own setting."""
        webhook = os.environ.get('DISCORD_WEBHOOK_URL', '').strip()
        parsed = urlsplit(webhook)
        if not webhook or parsed.scheme != 'https' or parsed.hostname not in ('discord.com', 'discordapp.com') \
                or not re.fullmatch(r'/api/webhooks/\d+/[A-Za-z0-9._-]+', parsed.path) or parsed.query or parsed.fragment:
            return
        email = os.environ.get('NEO_ADMIN_EMAIL', '').strip().casefold()
        with self.connect() as connection:
            connection.execute('''INSERT INTO discord_settings(user_id,webhook_url)
                SELECT id,? FROM users WHERE email=? AND role='admin' AND is_active=1
                ON CONFLICT(user_id) DO UPDATE SET webhook_url=CASE WHEN discord_settings.webhook_url=''
                THEN excluded.webhook_url ELSE discord_settings.webhook_url END''', (webhook, email))

    def discord_settings(self, user_id):
        with self.connect() as connection:
            row = connection.execute("SELECT * FROM discord_settings WHERE user_id = ?", (user_id,)).fetchone()
            return dict(row) if row else {"webhook_url": "", "bot_token": "", "channel_id": "",
                                          "owner_discord_id": "", "last_message_id": ""}

    def save_discord_settings(self, user_id, webhook_url, bot_token, channel_id, owner_discord_id,
                              clear_webhook=False, clear_bot=False):
        with self.connect() as connection:
            if connection.execute("SELECT 1 FROM users WHERE id = ? AND is_active = 1", (user_id,)).fetchone() is None:
                raise NotFound
            old = connection.execute("SELECT * FROM discord_settings WHERE user_id = ?", (user_id,)).fetchone()
            connection.execute(
                """INSERT INTO discord_settings (user_id,webhook_url,bot_token,channel_id,owner_discord_id,last_message_id)
                   VALUES (?,?,?,?,?,?) ON CONFLICT(user_id) DO UPDATE SET
                   webhook_url=excluded.webhook_url, bot_token=excluded.bot_token,
                   channel_id=excluded.channel_id, owner_discord_id=excluded.owner_discord_id,
                   last_message_id=excluded.last_message_id,
                   configured_at=CASE WHEN discord_settings.channel_id != excluded.channel_id
                     THEN CURRENT_TIMESTAMP ELSE discord_settings.configured_at END""",
                (user_id, "" if clear_webhook else webhook_url or (old["webhook_url"] if old else ""),
                 "" if clear_bot else bot_token or (old["bot_token"] if old else ""), channel_id, owner_discord_id,
                 old["last_message_id"] if old and old["channel_id"] == channel_id else ""),
            )

    def discord_accounts(self):
        with self.connect() as connection:
            return connection.execute(
                """SELECT ds.* FROM discord_settings ds JOIN users u ON u.id = ds.user_id
                   WHERE u.is_active = 1 AND ds.bot_token != '' AND ds.channel_id != '' AND ds.owner_discord_id != ''"""
            ).fetchall()

    def unsent_reports(self):
        with self.connect() as connection:
            return connection.execute(
                """SELECT i.id,i.company_id,i.kind,i.body,d.name AS department_name,
                          c.name AS company_name,ds.webhook_url FROM insight_reports i
                   JOIN companies c ON c.id = i.company_id
                   JOIN discord_settings ds ON ds.user_id = c.owner_id
                   LEFT JOIN departments d ON d.id = i.department_id
                   WHERE i.discord_notified = 0 AND ds.webhook_url != ''
                   ORDER BY i.company_id,i.rowid LIMIT 100"""
            ).fetchall()

    def mark_reports_notified(self, report_ids):
        with self.connect() as connection:
            connection.executemany("UPDATE insight_reports SET discord_notified = 1 WHERE id = ?",
                                   ((report_id,) for report_id in report_ids))

    def set_last_discord_message(self, user_id, message_id):
        with self.connect() as connection:
            connection.execute("UPDATE discord_settings SET last_message_id = ? WHERE user_id = ?",
                               (message_id, user_id))

    def discord_review(self, owner_id, job_id, approve, feedback="", decision=None):
        with self.connect() as connection:
            row = connection.execute(
                """SELECT j.company_id FROM workflow_jobs j JOIN companies c ON c.id = j.company_id
                   WHERE j.id = ? AND c.owner_id = ? AND j.status = 'review'""",
                (job_id, owner_id),
            ).fetchone()
        if row is None:
            raise NotFound
        self.review_workflow_job(owner_id, row["company_id"], job_id, approve, feedback, decision=decision)

    def discord_agent_context(self, owner_id, agent_id):
        with self.connect() as connection:
            row = connection.execute(
                """SELECT c.id AS company_id
                   FROM agents a JOIN companies c ON c.id = a.company_id
                   WHERE c.owner_id = ? AND a.id = ? AND a.status = 'active'""",
                (owner_id, agent_id),
            ).fetchone()
            if row is None:
                raise NotFound
        return self.chat_context(owner_id, row["company_id"], agent_id)

    def record_discord_conversation(self, owner_id, agent_id, question, answer):
        with self.connect() as connection:
            connection.execute(
                "INSERT INTO discord_conversations (id,user_id,agent_id,question,answer) VALUES (?,?,?,?,?)",
                (new_id(), owner_id, agent_id, question[:4000], answer[:4000]),
            )

    def discord_status(self, owner_id):
        with self.connect() as connection:
            return connection.execute(
                """SELECT j.status, COUNT(*) AS count FROM workflow_jobs j
                   JOIN companies c ON c.id = j.company_id WHERE c.owner_id = ?
                   GROUP BY j.status""", (owner_id,)
            ).fetchall()
