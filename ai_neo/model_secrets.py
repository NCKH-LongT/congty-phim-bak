"""Model connections must never read payment, OAuth or application secrets."""

import re


def validate_model_secret(name):
    if not name:
        return
    if (not re.fullmatch(r'[A-Z][A-Z0-9_]*_API_KEY',name) or
            name.startswith(('PAYOS_','NEO_','FILM_','TURNSTILE_','DISCORD_','AWS_'))):
        raise ValueError('Biến model phải có tên dạng TEN_PROVIDER_API_KEY. Không được dùng biến thanh toán hoặc khóa hệ thống.')
