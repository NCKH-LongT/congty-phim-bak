"""OAuth discovery, PKCE consent, token exchange and refresh."""

import base64
import hashlib
import secrets
import time
from urllib.parse import urlencode, urlsplit
from .config import FilmMCPError, FilmAuthError, RECONNECT_MESSAGE, mcp_url, origin
from .transport import http_json


def discover():
    host = origin()
    resource, _ = http_json(host + "/.well-known/oauth-protected-resource")
    auth, _ = http_json(host + "/.well-known/oauth-authorization-server")
    if resource.get("resource") != mcp_url() or auth.get("issuer") != host:
        raise FilmMCPError("OAuth metadata không khớp endpoint MCP.")
    if "S256" not in auth.get("code_challenge_methods_supported", []):
        raise FilmMCPError("Film Studio không công bố hỗ trợ PKCE S256.")
    for key in ("authorization_endpoint", "token_endpoint", "registration_endpoint"):
        if not auth.get(key, "").startswith(host + "/"):
            raise FilmMCPError("OAuth endpoint nằm ngoài Film Studio.")
    return auth


def start_oauth(store, owner_id, company_id, public_base):
    auth = discover()
    base = public_base.rstrip("/")
    parsed = urlsplit(base)
    if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username or parsed.password or parsed.path or parsed.query or parsed.fragment:
        raise FilmMCPError("PUBLIC_BASE_URL chưa hợp lệ.")
    if parsed.scheme == "http" and parsed.hostname not in ("127.0.0.1", "localhost"):
        raise FilmMCPError("Callback OAuth HTTP chỉ dùng được với 127.0.0.1 hoặc localhost; hãy cấu hình PUBLIC_BASE_URL HTTPS.")
    redirect_uri = base + "/oauth/film/callback"
    store.company(owner_id, company_id)
    scope = "film:read film:draft"
    if "film:review" in auth.get("scopes_supported", []):
        scope += " film:review"
    # Reconnect registers current callback/scopes. An older client may still be
    # bound to localhost or lack review permission. Existing tokens stay usable
    # until the user completes the new consent flow.
    try:
        registration, _ = http_json(auth["registration_endpoint"], {
            "client_name": "Liêm's Studio",
            "redirect_uris": [redirect_uri],
            "grant_types": ["authorization_code", "refresh_token"],
            "response_types": ["code"],
            "token_endpoint_auth_method": "none",
            "scope": scope,
        })
    except FilmMCPError as error:
        if "invalid_redirect_uri" in str(error):
            raise FilmMCPError(
                f"Film Studio chưa cho phép callback {redirect_uri}. "
                "Thêm origin của PUBLIC_BASE_URL vào MCP_OAUTH_ALLOWED_REDIRECT_ORIGINS "
                "trên Film Studio, triển khai gateway rồi kết nối lại."
            ) from error
        raise
    client_id = registration.get("client_id", "")
    if not client_id:
        raise FilmMCPError("Film Studio không trả client_id.")
    state = secrets.token_urlsafe(32)
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    store.save_film_oauth_pending(owner_id, company_id, state, verifier, client_id, redirect_uri)
    query = urlencode({
        "response_type": "code", "client_id": client_id, "redirect_uri": redirect_uri,
        "scope": scope, "state": state,
        "code_challenge": challenge, "code_challenge_method": "S256",
        "resource": mcp_url(),
    })
    return auth["authorization_endpoint"] + "?" + query


def complete_oauth(store, owner_id, state, code):
    pending = store.consume_film_oauth_pending(owner_id, state)
    auth = discover()
    tokens, _ = http_json(auth["token_endpoint"], {
        "grant_type": "authorization_code", "client_id": pending["client_id"],
        "code": code, "redirect_uri": pending["redirect_uri"],
        "code_verifier": pending["verifier"], "resource": mcp_url(),
    }, form=True)
    if not tokens.get("access_token"):
        raise FilmMCPError("Film Studio không trả access token.")
    store.save_film_tokens(owner_id, pending["company_id"], pending["client_id"], tokens)
    return pending["company_id"]


def access_token(store, owner_id, company_id):
    # All containers share this lease through SQLite, including browser probes.
    deadline = time.monotonic() + 65
    while time.monotonic() < deadline:
        state, connection = store.claim_film_refresh(owner_id, company_id)
        if state == 'ready':
            return connection['access_token']
        if state in ('disconnected', 'reconnect'):
            raise FilmAuthError(RECONNECT_MESSAGE)
        if state == 'wait':
            time.sleep(.2)
            continue
        sent = False
        try:
            auth = discover()
            sent = True
            tokens, _ = http_json(auth['token_endpoint'], {
                'grant_type': 'refresh_token', 'refresh_token': connection['refresh_token'],
                'client_id': connection['client_id'], 'resource': mcp_url(),
            }, form=True)
            if not isinstance(tokens.get('access_token'), str) or not tokens['access_token']:
                raise FilmMCPError('Film Studio không trả token mới hợp lệ.')
            if store.finish_film_refresh(owner_id, company_id, connection, tokens):
                return tokens['access_token']
            # A new consent replaced the account while this refresh was in flight.
        except Exception as error:
            rejected = any(code in str(error).lower() for code in ('invalid_grant', 'invalid_client'))
            needs_consent = sent  # A lost reply may already have rotated refresh_token.
            updated = store.finish_film_refresh(owner_id, company_id, connection,
                error='invalid_grant' if rejected else 'refresh_interrupted' if needs_consent else '')
            if not updated:
                continue  # Never mark a newly connected account as broken.
            if rejected or needs_consent:
                raise FilmAuthError(RECONNECT_MESSAGE) from error
            raise
    raise FilmMCPError('Film Studio đang làm mới phiên ở một worker khác. Hãy thử lại sau ít giây.')
