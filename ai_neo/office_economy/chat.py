"""Affordable model selection and employee chat context."""

import os
import time
from uuid import uuid4
from ai_neo.office_economy.common import persona_hint


class OfficeChatMixin:
    def _social_model(self, connection, company_id):
        """Social chat always uses the operator-configured Ollama model."""
        return {"model_id": None,
                "base_url": os.environ.get("NEO_SOCIAL_BASE_URL", "http://ollama:11434"),
                "model_name": os.environ.get("NEO_NPC_MODEL", "qwen3:1.7b"),
                "modality": "text", "secret_env": "", "api_key": "",
                "input_cost_per_million": 0, "output_cost_per_million": 0,
                "social_transport": "ollama", "social_provider": "Ollama nội bộ"}

    def social_model_for_company(self, owner_id, company_id):
        with self.connect() as connection:
            self._owned(connection, owner_id, company_id)
            model = self._social_model(connection, company_id)
            return {"name": model["model_name"], "provider": model["social_provider"]}

    def chat_context(self, owner_id, company_id, agent_id):
        with self.connect() as connection:
            self._owned(connection, owner_id, company_id)
            row = connection.execute(
                """SELECT a.id AS agent_id,a.company_id,a.name AS agent_name,a.prompt AS agent_prompt,
                          a.system_key AS agent_system_key,
                          a.npc_personality AS personality,a.npc_activity AS activity,
                          r.title AS role_title,r.responsibilities AS role_instructions,
                          d.id AS department_id,d.name AS department_name
                   FROM agents a JOIN roles r ON r.id=a.role_id JOIN departments d ON d.id=r.department_id
                   WHERE a.company_id=? AND a.id=? AND a.status='active'""", (company_id, agent_id),
            ).fetchone()
            if not row:
                from ai_neo.store import NotFound
                raise NotFound
            result = dict(row)
            company = connection.execute('SELECT template FROM companies WHERE id=?', (company_id,)).fetchone()
            result['company_template'] = company['template'] if company else ''
            result['department_model_ready'] = bool(connection.execute('''SELECT 1 FROM departments d
                JOIN model_connections m ON m.id=d.model_id AND m.company_id=d.company_id
                WHERE d.id=? AND m.enabled=1 AND m.modality='text' ''',
                (result['department_id'],)).fetchone())
            work = self._agent_work(connection, agent_id)
            result['work'] = work
            if self._presence_busy(connection, agent_id):
                result['activity'] = work['activity']
            result["personality"] = result["personality"] or persona_hint(agent_id)
            result.update(self._social_model(connection, company_id))
            if result['agent_system_key'] in ('liem_iso', 'liem_it'):
                model = connection.execute('''SELECT m.* FROM departments d
                    JOIN model_connections m ON m.id=d.model_id AND m.company_id=d.company_id
                    WHERE d.id=? AND d.company_id=? AND m.enabled=1 AND m.modality='text' ''',
                    (result['department_id'], company_id)).fetchone()
                if model:
                    result.update(dict(model))
                    result['model_id'] = model['id']
                    result['social_transport'] = 'configured'
            if result['agent_system_key'] == 'liem_deputy':
                model = connection.execute('''SELECT m.* FROM skill_director_settings s
                    JOIN model_connections m ON m.id=s.model_id AND m.company_id=s.company_id
                    WHERE s.company_id=? AND m.enabled=1 AND m.modality='text' ''', (company_id,)).fetchone()
                if model:
                    result.update(dict(model))
                    result['model_id'] = model['id']
                    result['social_transport'] = 'configured'
            result["wallet"] = dict(self._wallet(connection, agent_id, company_id))
            result["history"] = [dict(item) for item in connection.execute(
                "SELECT question,answer FROM agent_chats WHERE company_id=? AND agent_id=? AND user_id=? "
                "ORDER BY rowid DESC LIMIT 12", (company_id, agent_id, owner_id),
            ).fetchall()][::-1]
            profile = self._profile(connection, agent_id)
            result['personality'] = profile['personality']
            result['profile'] = profile
            return result

    def save_agent_chat(self, owner_id, company_id, agent_id, question, answer):
        with self.connect() as connection:
            self._owned(connection, owner_id, company_id)
            connection.execute(
                "INSERT INTO agent_chats(id,company_id,agent_id,user_id,question,answer) VALUES (?,?,?,?,?,?)",
                (str(uuid4()), company_id, agent_id, owner_id, question[:2000], answer),
            )
            connection.execute("UPDATE agents SET npc_speech=?,npc_updated_at=? WHERE id=? AND company_id=?",
                               (answer[:240], int(time.time()), agent_id, company_id))
