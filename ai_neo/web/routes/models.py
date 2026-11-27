"""Models HTTP routes; return True after handling a request."""

import re
from urllib.parse import urlsplit
from ai_neo.errors import NotFound
from ai_neo.web.patterns import MODEL_CONFIG_PATH, MODEL_PRICING_PATH, MODEL_PATH, DEPT_MODEL_PATH, AGENT_UPDATE_PATH
from ai_neo.web.validation import InvalidRequest, field


class ModelsRoutes:
    def write_models(self, user, form):
        path = self.path_only
        store = self.server.store
        router_plan = re.fullmatch(r'/companies/([\w-]+)/models/openrouter-plan', path)
        if router_plan:
            try:
                store.apply_openrouter_plan(user['id'], router_plan[1], form.get('api_key', ''),
                                            form.get('director', 'google/gemini-3.8-flash'))
            except ValueError as error:
                raise InvalidRequest(str(error))
            self.redirect(f'/companies/{router_plan[1]}/settings#openrouter-plan')
            return True
        config = MODEL_CONFIG_PATH.fullmatch(path)
        if config:
            try:
                if config[3] == 'credentials':
                    store.update_model_credentials(user['id'], config[1], config[2], form.get('action', ''),
                                                   form.get('api_key', ''), form.get('secret_env', ''))
                elif config[3] == 'image-price':
                    store.update_image_price(user['id'], config[1], config[2], form.get('image_price', ''))
                elif config[3] == 'gemini-image':
                    store.configure_gemini_image(user['id'], config[1], config[2], form.get('image_price', ''))
                else:
                    store.update_model_output_limits(user['id'], config[1], config[2],
                                                     form.get('output_tokens', ''), form.get('auto_tokens', ''))
            except ValueError as error:
                raise InvalidRequest(str(error))
            self.redirect(f'/companies/{config[1]}/settings#model-{config[2]}')
            return True
        model_pricing = MODEL_PRICING_PATH.fullmatch(path)
        if model_pricing:
            try:
                store.update_model_pricing(user['id'],model_pricing[1],model_pricing[2],float(form.get('input_cost','0')),float(form.get('output_cost','0')),form.get('confirmed') == '1')
            except ValueError as error:
                raise InvalidRequest(str(error))
            self.redirect(f'/companies/{model_pricing[1]}/settings#models')
            return True
        model_match = MODEL_PATH.fullmatch(path)
        dept_model_match = DEPT_MODEL_PATH.fullmatch(path)
        agent_update_match = AGENT_UPDATE_PATH.fullmatch(path)
        if model_match:
            # New company connections must come from the admin catalog.
            # Keep the legacy endpoint for admin maintenance only.
            if user['role'] != 'admin':
                raise NotFound
            name = field(form, "name", 80)
            base_url = field(form, "base_url", 300).rstrip("/")
            model_name = field(form, "model_name", 100)
            modality = form.get("modality", "")
            secret_env = form.get("secret_env", "").strip()
            api_key = form.get("api_key", "").strip()
            parsed = urlsplit(base_url)
            if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
                raise InvalidRequest("URL API model chưa hợp lệ.")
            if modality not in ("text", "image") or (secret_env and not re.fullmatch(r"[A-Z][A-Z0-9_]*", secret_env)):
                raise InvalidRequest("Loại model hoặc tên biến API key chưa hợp lệ.")
            if len(api_key) > 512 or "\x00" in api_key or "\n" in api_key or "\r" in api_key:
                raise InvalidRequest("API key chưa hợp lệ.")
            try:
                input_cost = float(form.get("input_cost", "0") or 0)
                output_cost = float(form.get("output_cost", "0") or 0)
            except ValueError:
                raise InvalidRequest("Đơn giá token chưa hợp lệ.")
            if not all(0 <= cost <= 1000000 for cost in (input_cost, output_cost)):
                raise InvalidRequest("Đơn giá token chưa hợp lệ.")
            try:
                store.add_model(user["id"], model_match[1], name, base_url, model_name, modality,
                                secret_env, input_cost, output_cost, api_key,
                                use_reference_price=form.get('reference_pricing') == '1')
            except ValueError as error:
                raise InvalidRequest(str(error))
            self.redirect(f"/companies/{model_match[1]}/settings#models")
            return True
        if dept_model_match:
            store.set_department_model(user["id"], dept_model_match[1], dept_model_match[2], form.get("model_id", ""))
            self.redirect(f"/companies/{dept_model_match[1]}/settings#departments")
            return True
        if agent_update_match:
            role_id = field(form, "role_id", 36)
            if form.get("model_id"):
                raise InvalidRequest("Model AI được gán theo phòng ban; hãy đổi model tại cấu hình phòng ban.")
            if len(form.get("prompt", "")) > 16000:
                raise InvalidRequest("Prompt tối đa 16.000 ký tự.")
            store.update_agent(user["id"], agent_update_match[1], agent_update_match[2], role_id,
                               prompt=form.get("prompt", ""))
            self.redirect(f"/companies/{agent_update_match[1]}/settings#agents")
            return True
        return False
