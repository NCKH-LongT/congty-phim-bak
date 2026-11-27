#!/usr/bin/env bash
# Jenkins deployment on the same Docker host. Keep state outside the workspace.
set -euo pipefail

action=${1:?Usage: deploy-local.sh ACTION}
: "${BUILD_NUMBER:?Jenkins BUILD_NUMBER is required}"
DEPLOY_PATH=${DEPLOY_PATH:-/srv/netverse-jenkins-agent/deployments/ai-neo}
[[ "$DEPLOY_PATH" == /* && "$DEPLOY_PATH" != / ]] || { echo 'DEPLOY_PATH must be an absolute directory other than /' >&2; exit 1; }
DEPLOY_PATH=$(realpath -m -- "$DEPLOY_PATH")
workspace=$(pwd -P)
[[ "$DEPLOY_PATH" != "$workspace" && "$DEPLOY_PATH" != "$workspace/"* ]] || { echo 'DEPLOY_PATH must be outside the Jenkins workspace' >&2; exit 1; }
[[ "$BUILD_NUMBER" =~ ^[0-9]+$ ]] || { echo 'Invalid BUILD_NUMBER' >&2; exit 1; }

release_dir="$DEPLOY_PATH/releases/$BUILD_NUMBER"
shared_dir="$DEPLOY_PATH/shared"
export NEO_IMAGE="ai-neo:ci-$BUILD_NUMBER"

compose_for() {
  local dir=$1
  shift
  local env_files=(--env-file "$dir/.env")
  [[ ! -f "$dir/.deploy.env" ]] || env_files+=(--env-file "$dir/.deploy.env")
  # Resolve routing from this release, including during rollback. Ambient Jenkins
  # variables must not override the saved port/domain of a previous release.
  env -u NEO_PORT -u PUBLIC_BASE_URL -u NEO_DATA_DIR -u NEO_WHISPER_IMAGE docker compose -p ai-neo-prod --project-directory "$dir" "${env_files[@]}" \
    -f "$dir/compose.yaml" -f "$dir/compose.prod.yaml" "$@"
}

need_release() {
  [[ -f "$release_dir/compose.yaml" && -f "$release_dir/compose.prod.yaml" && -f "$release_dir/.env" ]] || {
    echo 'Production release/config missing; run prepare first' >&2
    exit 1
  }
}

configured_port() {
  compose_for "$release_dir" config --format json | docker run --rm -i --network none "$NEO_IMAGE" \
    python -c 'import json,sys; print(json.load(sys.stdin)["services"]["web"]["ports"][0]["published"])'
}

storage_script() {
  cat "$(dirname "${BASH_SOURCE[0]}")/deploy_storage.py"
}

case "$action" in
  prepare)
    : "${NEO_PROD_ENV_FILE:?Create Jenkins Secret file ai-neo-prod-env}"
    [[ -s "$NEO_PROD_ENV_FILE" ]] || { echo 'Production env file is empty' >&2; exit 1; }
    deploy_port=${NEO_DEPLOY_PORT:-18081}
    [[ "$deploy_port" =~ ^[1-9][0-9]{3,4}$ ]] && (( deploy_port >= 1024 && deploy_port <= 65535 && deploy_port != 8000 )) || {
      echo 'NEO_DEPLOY_PORT must be a high port (1024..65535), other than 8000' >&2; exit 1;
    }
    public_url=${NEO_DEPLOY_PUBLIC_URL:-}
    [[ "$public_url" != *$'\n'* && "$public_url" != *$'\r'* && "$public_url" != *"'"* ]] || {
      echo 'NEO_DEPLOY_PUBLIC_URL must be a single URL without quotes/newlines' >&2; exit 1;
    }
    mkdir -p "$release_dir" "$shared_dir/var"
    # Application code is already in NEO_IMAGE. Releases only need Compose/config.
    install -m 644 compose.yaml compose.prod.yaml "$release_dir/"
    ln -sfn "$shared_dir/var" "$release_dir/var"
    install -m 600 "$NEO_PROD_ENV_FILE" "$release_dir/.env"
    # Keep the credential file unchanged; persist nonsecret routing per release.
    (umask 077
      printf 'NEO_PORT=%s\n' "$deploy_port" > "$release_dir/.deploy.env"
      printf 'NEO_WHISPER_IMAGE=ai-neo:whisper-%s\n' "$BUILD_NUMBER" >> "$release_dir/.deploy.env"
      printf "NEO_DATA_DIR='%s'\n" "$shared_dir/var" >> "$release_dir/.deploy.env"
      if [[ -n "$public_url" ]]; then
        printf "PUBLIC_BASE_URL='%s'\n" "$public_url" >> "$release_dir/.deploy.env"
      fi
    )
    printf '%s\n' "$NEO_IMAGE" > "$release_dir/.image"
    echo "Prepared release $BUILD_NUMBER in $release_dir (production port $deploy_port)"
    echo "Persistent data on Docker host: $shared_dir/var"
    ;;
  validate)
    need_release
    compose_for "$release_dir" config -q
    # Stream config over stdin: no host Python, bind mount or secret file needed.
    compose_for "$release_dir" config --format json | \
      docker run --rm -i --network none "$NEO_IMAGE" python -c "$(cat <<'PY'
import json
import sys
from urllib.parse import urlsplit
from ai_neo.turnstile import TurnstileConfig

config = json.load(sys.stdin)
web = config['services']['web']
if len(web.get('ports', [])) != 1:
    raise SystemExit('Web must publish exactly one port')
port = web['ports'][0]
published = int(port['published'])
if port.get('host_ip') != '127.0.0.1' or int(port['target']) != 8000 or not 1024 <= published <= 65535:
    raise SystemExit('Web must publish one high host port on 127.0.0.1 to container port 8000')
if published == 8000:
    raise SystemExit('Choose a host port other than 8000 to avoid common conflicts')
data_source = None
for name in ('web', 'worker', 'discord-worker', 'media-worker', 'npc-worker'):
    service = config['services'][name]
    mounts = [v for v in service.get('volumes', []) if v['target'] == '/data']
    if len(mounts) != 1 or mounts[0]['type'] != 'bind' or mounts[0].get('read_only'):
        raise SystemExit(f'{name} must have one writable /data bind mount')
    if data_source is not None and data_source != mounts[0]['source']:
        raise SystemExit('All application services must share the same data directory')
    data_source = mounts[0]['source']
    if service.get('user') != web.get('user'):
        raise SystemExit('All application services must use the same UID:GID')
whisper = config['services'].get('film-whisper')
if whisper:
    mounts = [v for v in whisper.get('volumes', []) if v['target'] == '/data']
    if len(mounts) != 1 or mounts[0]['source'] != data_source or whisper.get('user') != web.get('user'):
        raise SystemExit('Whisper must use the same writable data and UID:GID')
n8n = config['services'].get('n8n')
if n8n:
    required = ('N8N_ENCRYPTION_KEY', 'N8N_INSTANCE_OWNER_EMAIL', 'N8N_INSTANCE_OWNER_PASSWORD_HASH')
    missing = [name for name in required if not n8n.get('environment', {}).get(name)]
    if missing:
        raise SystemExit('n8n profile requires: ' + ', '.join(missing))
    volume = config.get('volumes', {}).get('n8n_data', {})
    if volume.get('name') != 'ai-neo-prod-n8n-data' or volume.get('external'):
        raise SystemExit('Production n8n must use its dedicated managed volume')
    editor_url = urlsplit(web['environment'].get('N8N_INTERNAL_EDITOR_URL', ''))
    if (editor_url.scheme != 'https' or not editor_url.hostname or editor_url.username or editor_url.password
            or editor_url.path not in ('', '/') or editor_url.query or editor_url.fragment):
        raise SystemExit('Production n8n editor requires a public HTTPS URL')
    editor_origin = f'{editor_url.scheme}://{editor_url.netloc}'
    for key in ('N8N_EDITOR_BASE_URL', 'N8N_WEBHOOK_URL'):
        value = urlsplit(n8n['environment'].get(key, ''))
        if (value.scheme != 'https' or f'{value.scheme}://{value.netloc}' != editor_origin
                or value.path not in ('', '/') or value.query or value.fragment):
            raise SystemExit(f'{key} must match the public n8n editor URL')
    if n8n['environment'].get('N8N_SECURE_COOKIE') != 'true' or n8n['environment'].get('N8N_PROXY_HOPS') != '1':
        raise SystemExit('Production n8n requires secure cookies and one proxy hop')
base = urlsplit(web['environment']['PUBLIC_BASE_URL'])
if base.scheme not in ('http', 'https') or not base.netloc:
    raise SystemExit('PUBLIC_BASE_URL must be an absolute HTTP(S) URL')
if base.scheme == 'http' and base.hostname in ('127.0.0.1', 'localhost') and base.port != published:
    raise SystemExit('PUBLIC_BASE_URL port must match NEO_PORT for local HTTP')
try:
    turnstile = TurnstileConfig.from_env(web['environment'])
except ValueError as error:
    raise SystemExit(str(error)) from None
print('Turnstile login protection: ' + ('enabled' if turnstile.enabled else 'disabled'))
print(f'Production Compose valid; web listens on 127.0.0.1:{published}')
PY
)"
    ;;
  check-port)
    need_release
    port=$(configured_port)
    [[ "$port" =~ ^[0-9]+$ ]] || { echo 'Cannot resolve production port' >&2; exit 1; }
    running=$(docker ps -q)
    # Inspect only names, Compose ownership and published ports; no container env.
    {
      if [[ -n "$running" ]]; then
        # Word splitting is intentional: Docker returns space/newline-separated IDs.
        docker inspect --format '{"name":{{json .Name}},"project":{{json (index .Config.Labels "com.docker.compose.project")}},"service":{{json (index .Config.Labels "com.docker.compose.service")}},"ports":{{json .NetworkSettings.Ports}}}' $running
      fi
    } | docker run --rm -i --network host "$NEO_IMAGE" python -c "$(cat "$(dirname "${BASH_SOURCE[0]}")/deploy_port.py")" "$port"
    ;;
  prepare-storage)
    need_release
    runtime_user=$(compose_for "$release_dir" config --format json | docker run --rm -i --network none "$NEO_IMAGE" \
      python -c 'import json,sys; print(json.load(sys.stdin)["services"]["web"]["user"])')
    [[ "$runtime_user" =~ ^[0-9]+:[0-9]+$ ]] || { echo 'LOCAL_UID and LOCAL_GID must be numeric' >&2; exit 1; }
    # Repair only /data through Docker, so this also works with a containerized
    # Jenkins agent. The application itself continues to run as LOCAL_UID:GID.
    compose_for "$release_dir" run --rm --no-deps -T --user 0:0 --entrypoint python web \
      -c "$(storage_script)" permissions "${runtime_user%:*}" "${runtime_user#*:}"
    compose_for "$release_dir" run --rm --no-deps -T --entrypoint python web -c "$(storage_script)" check
    ;;
  start-data)
    need_release
    touch "$release_dir/.started"
    compose_for "$release_dir" up -d --no-build ollama
    ;;
  migrate)
    need_release
    touch "$release_dir/.started"
    # Prevent old workers and multiple new processes from migrating SQLite together.
    compose_for "$release_dir" stop worker discord-worker media-worker npc-worker web
    compose_for "$release_dir" run --rm --no-deps -T --entrypoint python web \
      -c "$(storage_script)" migrate "$BUILD_NUMBER"
    ;;
  request-iso-film-draft)
    need_release
    compose_for "$release_dir" run --rm --no-deps -T --entrypoint python web -m ai_neo.iso.film_order
    ;;
  enable-liem-iso-pilot)
    need_release
    compose_for "$release_dir" run --rm --no-deps -T --entrypoint python web -m ai_neo.iso.film_order --enable-reviewed-pilot
    ;;
  restore-liem-iso-access)
    need_release
    vault=ai-neo-prod-iso-service-key:/run/neo-iso-setup:rw
    compose_for "$release_dir" run --rm --no-deps -T --user 0:0 -v "$vault" --entrypoint python web \
      -c 'import os; db=os.stat("/data/ai-neo.sqlite3"); os.chown("/run/neo-iso-setup",db.st_uid,db.st_gid); os.chmod("/run/neo-iso-setup",0o700)'
    compose_for "$release_dir" run --rm --no-deps -T -v "$vault" --entrypoint python web -m ai_neo.iso.api_key_rollout
    ;;
  start-app)
    need_release
    touch "$release_dir/.started"
    compose_for "$release_dir" up -d --no-build --no-deps --wait --wait-timeout 120 web
    compose_for "$release_dir" up -d --no-build --remove-orphans worker discord-worker media-worker npc-worker ollama-init
    if compose_for "$release_dir" config --services | grep -qx film-whisper; then
      compose_for "$release_dir" up -d --no-build film-whisper
    fi
    if compose_for "$release_dir" config --services | grep -qx n8n; then
      compose_for "$release_dir" up -d --no-build n8n
    fi
    ;;
  health-api|health-web)
    need_release
    port=$(configured_port)
    [[ "$port" =~ ^[0-9]+$ ]] || { echo 'Cannot find the published web port' >&2; exit 1; }
    # Probe the published port on the Linux Docker host, even if Jenkins is containerized.
    docker run --rm -i --network host "$NEO_IMAGE" python - "$port" "$action" <<'PY'
import sys
import time
from urllib.request import urlopen

port, action = sys.argv[1:]
path = '/healthz' if action == 'health-api' else '/'
for attempt in range(30):
    try:
        with urlopen(f'http://127.0.0.1:{port}{path}', timeout=3) as response:
            body = response.read()
            if response.status == 200 and (body == b'ok' if action == 'health-api' else b'/static/style.css' in body):
                print(f'{action}: HTTP 200 on port {port}')
                break
    except Exception:
        pass
    time.sleep(2)
else:
    raise SystemExit(f'{action} failed on port {port}')
PY
    ;;
  health-services)
    need_release
    services=(web worker discord-worker media-worker npc-worker ollama)
    if compose_for "$release_dir" config --services | grep -qx n8n; then
      services+=(n8n)
    fi
    if compose_for "$release_dir" config --services | grep -qx film-whisper; then
      services+=(film-whisper)
    fi
    for service in "${services[@]}"; do
      container=$(compose_for "$release_dir" ps -q "$service")
      [[ -n "$container" ]] || { echo "$service container missing" >&2; exit 1; }
      running=$(docker inspect -f '{{.State.Running}}' "$container")
      [[ "$running" == true ]] || { echo "$service is not running" >&2; exit 1; }
      if [[ "$service" == web || "$service" == ollama ]]; then
        health=$(docker inspect -f '{{.State.Health.Status}}' "$container")
        [[ "$health" == healthy ]] || { echo "$service is $health" >&2; exit 1; }
      fi
      echo "$service: running"
    done
    ;;
  finalize)
    need_release
    ln -sfn "$release_dir" "$DEPLOY_PATH/current.next"
    mv -Tf "$DEPLOY_PATH/current.next" "$DEPLOY_PATH/current"
    echo "Release $BUILD_NUMBER is active"
    ;;
  logs)
    if [[ -f "$release_dir/.started" ]]; then
      mkdir -p ci-logs
      compose_for "$release_dir" ps -a > ci-logs/docker-containers.log 2>&1 || true
      for service in web worker discord-worker media-worker film-whisper npc-worker ollama ollama-init n8n; do
        container=$(compose_for "$release_dir" ps -aq "$service" 2>/dev/null || true)
        if [[ -n "$container" ]]; then
          docker logs --timestamps --tail 200 "$container" > "ci-logs/$service.log" 2>&1 || true
        fi
      done
      if [[ -f ci-logs/web.log ]]; then
        echo 'Recent web diagnostics (full log archived in ci-logs/web.log):'
        tail -n 60 ci-logs/web.log
      fi
    fi
    ;;
  rollback)
    if [[ -f "$release_dir/.started" ]]; then
      if [[ -L "$DEPLOY_PATH/current" ]]; then
        previous=$(readlink -f "$DEPLOY_PATH/current")
        if [[ "$previous" != "$release_dir" && -f "$previous/.image" ]]; then
          export NEO_IMAGE
          NEO_IMAGE=$(cat "$previous/.image")
          # Restore the core services even if a previous release had an invalid
          # optional n8n volume. Older releases may not define discord-worker.
          restore_services=(web worker media-worker npc-worker ollama ollama-init)
          if compose_for "$previous" config --services | grep -qx discord-worker; then
            restore_services+=(discord-worker)
          fi
          if compose_for "$previous" config --services | grep -qx film-whisper; then
            restore_services+=(film-whisper)
          fi
          compose_for "$previous" up -d --no-build --remove-orphans "${restore_services[@]}"
          echo "Restored release $(basename "$previous")"
        fi
      else
        compose_for "$release_dir" down --remove-orphans
        echo 'Stopped failed first release; persistent data retained'
      fi
    fi
    ;;
  *)
    echo "Unknown action: $action" >&2
    exit 2
    ;;
esac
