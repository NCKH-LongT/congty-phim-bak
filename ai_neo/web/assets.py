"""Assets shared by HTTP routes."""

from pathlib import Path


STATIC = Path(__file__).resolve().parents[1] / "static"


STATIC_FILES = {
    "/static/credits.js": (STATIC / "credits.js", "text/javascript; charset=utf-8"),
    "/static/realtime.js": (STATIC / "realtime.js", "text/javascript; charset=utf-8"),
    "/static/company-status.js": (STATIC / "company-status.js", "text/javascript; charset=utf-8"),
    "/static/mailbox-nav.js": (STATIC / "mailbox-nav.js", "text/javascript; charset=utf-8"),
    **{f"/static/vendor/{name}.js": (STATIC / "vendor" / f"{name}.js", "text/javascript; charset=utf-8")
       for name in ("GLTFLoader", "BufferGeometryUtils", "SkeletonUtils")},
    "/static/style.css": (STATIC / "style.css", "text/css; charset=utf-8"),
    "/static/login.js": (STATIC / "login.js", "text/javascript; charset=utf-8"),
    "/static/n8n-editor.js": (STATIC / "n8n-editor.js", "text/javascript; charset=utf-8"),
    "/static/iso.js": (STATIC / "iso.js", "text/javascript; charset=utf-8"),
    "/static/film-connect.js": (STATIC / "film-connect.js", "text/javascript; charset=utf-8"),
    "/static/direct-film.js": (STATIC / "direct-film.js", "text/javascript; charset=utf-8"),
    "/static/logo.png": (STATIC / "logo.png", "image/png"),
    "/static/liem-coin.svg": (STATIC / "liem-coin.svg", "image/svg+xml"),
    "/static/character-model.js": (STATIC / "character-model.js", "text/javascript; charset=utf-8"),
    "/static/office.js": (STATIC / "office.js", "text/javascript; charset=utf-8"),
    "/static/bumper-cars.js": (STATIC / "bumper-cars.js", "text/javascript; charset=utf-8"),
    "/static/bumper-physics.js": (STATIC / "bumper-physics.js", "text/javascript; charset=utf-8"),
    "/static/office-editor.js": (STATIC / "office-editor.js", "text/javascript; charset=utf-8"),
    "/static/vendor/three.module.js": (STATIC / "vendor/three.module.js", "text/javascript; charset=utf-8"),
    "/static/vendor/three.core.js": (STATIC / "vendor/three.core.js", "text/javascript; charset=utf-8"),
    "/static/workflow.js": (STATIC / "workflow.js", "text/javascript; charset=utf-8"),
    "/static/society.js": (STATIC / "society.js", "text/javascript; charset=utf-8"),
    "/static/studio.js": (STATIC / "studio.js", "text/javascript; charset=utf-8"),
    "/static/studio-answers.js": (STATIC / "studio-answers.js", "text/javascript; charset=utf-8"),
    "/static/reel.js": (STATIC / "reel.js", "text/javascript; charset=utf-8"),
    "/static/settings.js": (STATIC / "settings.js", "text/javascript; charset=utf-8"),
    "/static/vendor/Sortable.min.js": (STATIC / "vendor/Sortable.min.js", "text/javascript; charset=utf-8"),
}

# Only tracked office modules are exposed; uploads and filesystem paths are never routed here.
for name in (
    'animation',
    'avatars',
    'bubbles',
    'camera',
    'characters',
    'chat',
    'chat-requests',
    'dialog-state',
    'camera-follow',
    'dom',
    'api',
    'dock',
    'handoffs',
    'mailbox',
    'navigation',
    'profile',
    'rides',
    'scene',
    'selection',
    'sync',
    'tasks',
    'work-state',
    'work-results',
):
    STATIC_FILES[f"/static/office/{name}.js"] = (STATIC / "office" / f"{name}.js", "text/javascript; charset=utf-8")

for name in (
    'base',
    'navigation',
    'iso',
    'direct-film',
    'office-panel',
    'mailbox',
    'agent-dialog',
    'office-scene',
    'settings',
    'editor',
    'workflow',
    'responsive',
    'avatars',
    'studio',
    'memory',
    'plans',
    'society',
    'resources',
    'rides',
    'activity',
    'office-results',
    'compact',
    'processing',
):
    STATIC_FILES[f"/static/styles/{name}.css"] = (STATIC / "styles" / f"{name}.css", "text/css; charset=utf-8")
