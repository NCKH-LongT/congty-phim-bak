"""Restrict external challenge resources to the login document."""


def content_security_policy(turnstile=False, frame_origin=''):
    challenge = ' https://challenges.cloudflare.com' if turnstile else ''
    frames = [origin for origin in ('https://challenges.cloudflare.com' if turnstile else '', frame_origin) if origin]
    return ("default-src 'none'; style-src 'self'; script-src 'self'" + challenge +
            "; connect-src 'self'" + challenge +
            ('; frame-src ' + ' '.join(frames) if frames else '') +
            "; img-src 'self' https: blob: data:; media-src 'self' https:; form-action 'self'; frame-ancestors 'none'; base-uri 'none'")
