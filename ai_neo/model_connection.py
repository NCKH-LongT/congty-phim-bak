"""Describe the configured gateway and whether a credential is required."""

from urllib.parse import urlsplit


PROVIDERS = {
    'openrouter.ai': 'OpenRouter', 'eu.openrouter.ai': 'OpenRouter',
    'api.anthropic.com': 'Anthropic trực tiếp',
    'generativelanguage.googleapis.com': 'Google trực tiếp',
    'api.openai.com': 'OpenAI trực tiếp', 'api.x.ai': 'xAI trực tiếp',
    'api.groq.com': 'Groq trực tiếp', 'api.deepseek.com': 'DeepSeek trực tiếp',
    'dashscope.aliyuncs.com': 'Alibaba Qwen trực tiếp',
    'dashscope-intl.aliyuncs.com': 'Alibaba Qwen trực tiếp',
    'dashscope-us.aliyuncs.com': 'Alibaba Qwen trực tiếp',
}
LOCAL_HOSTS = {'ollama', 'localhost', '127.0.0.1', '::1', 'host.docker.internal'}


def connection_info(model):
    model = dict(model)
    host = (urlsplit(model.get('base_url') or '').hostname or '').casefold()
    provider = PROVIDERS.get(host, 'Local / nội bộ' if host in LOCAL_HOSTS else 'API tùy chỉnh')
    required = bool(model.get('catalog_requires_key')) or host in PROVIDERS
    has_key = bool(model.get('api_key'))
    env = model.get('secret_env') or ''
    credential = 'saved' if has_key else 'environment' if env else 'missing' if required else 'not_required'
    model_id = model.get('model_name') or ''
    mismatch = ((host == 'api.anthropic.com' and model_id.startswith('anthropic/')) or
                (host.startswith('dashscope') and model_id.startswith('qwen/')) or
                (host in ('openrouter.ai', 'eu.openrouter.ai') and '/' not in model_id))
    return {'provider': provider, 'credential': credential, 'model_mismatch': mismatch}
