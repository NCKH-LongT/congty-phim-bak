"""Reviewed Standard text prices; match the exact provider endpoint, never a model label."""
from datetime import date

CHECKED_AT = '2026-11-17'
ROUTER_CHECKED_AT = '2026-11-18'
GOOGLE_SOURCE = 'https://aistudio.google.com/docs/pricing'
ROUTER_SOURCE = 'https://openrouter.ai/openrouter/free'
QWEN_SOURCE = 'https://openrouter.ai/qwen/qwen3-30b-a3b-instruct-2507'
ROUTER_ENDPOINT = 'https://openrouter.ai/api/v1'
ROUTER_RATES = {
    'openrouter/free': (0, 0),
    'deepseek/deepseek-v3.2': (.26, .38),
    'qwen/qwen3-235b-a22b-2507': (.14, .80),
    'qwen/qwen3-coder': (.30, 1.00),
    'qwen/qwen3-30b-a3b-instruct-2507': (.10, .30),
    'qwen/qwen3.7-flash': (.03, .13),
    'anthropic/claude-haiku-5.5': (.10, .50),
    # Conservative standard estimate includes the listed Vertex rate.
    'google/gemini-3.8-flash': (.825, 4.125),
}
ROUTER_TIERS = {
    'qwen/qwen3.7-flash': ((32000, .10, .40), (256000, .20, .80)),
    'anthropic/claude-haiku-5.5': ((100000, .50, 2.50),),
}
REFERENCE_SOURCES = (GOOGLE_SOURCE, *(f'https://openrouter.ai/{model}' for model in ROUTER_RATES))
GOOGLE_ENDPOINT = 'https://generativelanguage.googleapis.com/v1beta/openai'

# Standard text requests, USD per million tokens (output includes thinking).
# Batch, caching, grounding, audio input and image generation have separate rates.
GOOGLE_TEXT_RATES = {
    'gemini-2.5-flash-lite': (.10, .40),
    'gemini-3.1-flash-lite': (.25, 1.50),
    'gemini-3.5-flash-lite': (.30, 2.50),
}


def reference_pricing(base_url, model_name, modality='text', today=None):
    if modality != 'text':
        return None
    endpoint = base_url.rstrip('/')
    today = today or date.today()
    rates = None
    if endpoint == GOOGLE_ENDPOINT:
        source = GOOGLE_SOURCE
        rates = GOOGLE_TEXT_RATES.get(model_name)
        if model_name == 'gemini-3.8-flash':
            rates = (.75, 3.75) if today < date(2027, 1, 1) else (1.50, 7.50)
    elif endpoint == ROUTER_ENDPOINT:
        source, rates = f'https://openrouter.ai/{model_name}', ROUTER_RATES.get(model_name)
        if model_name == 'google/gemini-3.8-flash' and today >= date(2027, 1, 1):
            rates = (1.65, 8.25)
    if rates is None:
        return None
    return dict(input_cost=rates[0], output_cost=rates[1], source=source, checked_at=ROUTER_CHECKED_AT if endpoint == ROUTER_ENDPOINT else CHECKED_AT)


def text_token_rates(model, prompt_tokens):
    """Apply reviewed context tiers only to an unmodified reference-price snapshot."""
    model = dict(model)
    rates = (float(model.get('input_cost_per_million') or 0),
             float(model.get('output_cost_per_million') or 0))
    name = model.get('model_name')
    if ((model.get('base_url') or '').rstrip('/') != ROUTER_ENDPOINT
            or model.get('pricing_source') != f'https://openrouter.ai/{name}'
            or model.get('pricing_checked_at') not in (CHECKED_AT, ROUTER_CHECKED_AT)
            or rates != ROUTER_RATES.get(name)):
        return rates
    for minimum, in_rate, out_rate in ROUTER_TIERS.get(name, ()):
        if prompt_tokens >= minimum:
            rates = (in_rate, out_rate)
    return rates


def text_cost(model, prompt_tokens, completion_tokens):
    in_rate, out_rate = text_token_rates(model, prompt_tokens)
    return (prompt_tokens * in_rate + completion_tokens * out_rate) / 1_000_000
