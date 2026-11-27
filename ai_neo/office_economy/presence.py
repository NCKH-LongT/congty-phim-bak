"""Physical availability and affordable breaks, independent of job ownership."""

import time


class OfficePresenceMixin:
    def _presence_busy(self, connection, agent_id, now=None):
        """Waiting work keeps its owner but does not imprison the character at a desk."""
        now = int(time.time()) if now is None else now
        work = self._agent_work(connection, agent_id)
        if not work or work['status'] not in ('queued', 'running', 'manual') or work.get('waiting_dependency'):
            return False
        wallet = connection.execute('SELECT hunger FROM agent_finances WHERE agent_id=?', (agent_id,)).fetchone()
        if wallet and wallet['hunger'] >= 75:
            return False  # The model job continues; only its avatar takes a meal break.
        eating = connection.execute("""SELECT 1 FROM office_visits WHERE agent_id=? AND kind='food'
            AND status='completed' AND due_at>? LIMIT 1""", (agent_id, now - 45)).fetchone()
        return not eating

    @staticmethod
    def _has_recent_visit(connection, agent_id, now=None):
        now = int(time.time()) if now is None else now
        return connection.execute("""SELECT 1 FROM office_visits WHERE agent_id=?
            AND (status='traveling' OR status='completed' AND due_at>?) LIMIT 1""",
            (agent_id, now - 45)).fetchone() is not None

    def _idle_break(self, connection, row, wallet, now):
        """Choose a paid game or a free social visit, with persistent staggered cooldowns."""
        from ai_neo.social_world import RNG
        if wallet['next_social_at'] > now:
            return
        self._profile(connection, row['id'])
        traits = self._traits(connection, row['id'])
        delay = RNG.randint(300, 720)
        connection.execute('UPDATE agent_finances SET next_social_at=? WHERE agent_id=?', (now + delay, row['id']))
        menu = self._menu(connection, row['company_id'], now)
        # Save enough for a filling meal before spending on a ticket; no borrowing for games.
        reserve = min((max(1, m['sale_price'] - min(wallet['level'] - 1, 3))
                       for m in menu if m['hunger'] >= 30), default=12)
        recent = connection.execute("""SELECT 1 FROM office_visits WHERE agent_id=? AND kind='play'
            AND status IN ('traveling','completed') AND due_at>? LIMIT 1""", (row['id'], now - 1800)).fetchone()
        chance = (100 - wallet['spirit'] + traits['curiosity'] + traits['sociability']) / 300
        if not recent and wallet['balance'] > reserve and RNG.random() < chance:
            item_index = self._pick_menu(connection, row, wallet, now, food=False)
            item = self._quote_item(connection, row['company_id'], item_index, wallet, now) if item_index is not None else None
            if item and wallet['balance'] - item['charged_price'] >= reserve:
                self._plan_visit(connection, row, 'play', item_index, 0, now)
                return
        if RNG.random() < .25 + traits['sociability'] / 150:
            place = RNG.choice([traits['favorite_place'], *range(4)])
            activity = 'Đi dạo, xem xe điện đụng' if place == 3 else 'Ghé quán trò chuyện, chưa gọi món'
            connection.execute("UPDATE agents SET npc_place=?,npc_activity=?,npc_plan=?,npc_speech='' WHERE id=?",
                               (place, activity, 'Nghỉ một lát rồi quay lại theo dõi công việc', row['id']))
