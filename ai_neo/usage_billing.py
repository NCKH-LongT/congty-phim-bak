"""Classify recorded usage without treating missing prices as free API calls."""

from ipaddress import ip_address
from urllib.parse import urlsplit


BILLING_KINDS = ('local', 'paid', 'free', 'unknown')
LOCAL_HOSTS = ('ollama', 'localhost', 'host.docker.internal')


def local_endpoint(base_url):
    host = urlsplit(base_url or '').hostname or ''
    if host in LOCAL_HOSTS:
        return True
    try:
        return ip_address(host).is_loopback
    except ValueError:
        return False


def billing_kind(base_url, input_rate, output_rate, confirmed=False, local=False):
    if local or local_endpoint(base_url):
        return 'local'
    if input_rate + output_rate > 0:
        return 'paid'
    return 'free' if confirmed else 'unknown'


def legacy_billing_kind(provider, base_url, cost, model_id, source, model_name):
    """Use recorded evidence only; never apply today's connection price to history."""
    if provider == 'Local' or local_endpoint(base_url):
        return 'local'
    if cost > 0:
        return 'paid'
    if (base_url or '').rstrip('/') == 'https://openrouter.ai/api/v1' and model_name == 'openrouter/free':
        return 'free'
    # These pre-snapshot social calls were exclusively local and had no model ID.
    if not provider and not base_url and not model_id and source in ('npc', 'npc_dialogue', 'chat', 'discord'):
        return 'local'
    return 'unknown'
