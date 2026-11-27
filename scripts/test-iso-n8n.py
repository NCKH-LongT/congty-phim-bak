"""Run the 11-step ISO acceptance test on an ephemeral, internal Docker network."""

from pathlib import Path
import os
import secrets
import subprocess
import uuid

ROOT = Path(__file__).resolve().parents[1]
N8N = "docker.n8n.io/n8nio/n8n:2.48.4"

# This runs inside the disposable Studio container. The API key stays in its Python process.
RUN = """
import http.cookiejar
import json
import os
import secrets
import sys
import time
import unittest
import urllib.request
from pathlib import Path
from tempfile import TemporaryDirectory
from ai_neo.iso import api_key_rollout

session = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
def post(path, payload):
    request = urllib.request.Request('http://n8n:5678/rest/' + path, data=json.dumps(payload).encode(),
                                     headers={'Content-Type':'application/json'})
    with session.open(request,timeout=15) as response:
        return json.load(response)['data']

for service in ('http://n8n:5678/healthz/readiness','http://web:8000/healthz'):
    for attempt in range(90):
        try:
            with session.open(service,timeout=2) as response:
                break
        except OSError:
            if attempt==89:
                raise
            time.sleep(1)

post('owner/setup',dict(email='iso@example.test',firstName='ISO',lastName='Fixture',
                        password=secrets.token_hex(20)+'A7x'))
api_key_rollout.ORIGIN = 'http://n8n:5678'
vault = TemporaryDirectory()
path = Path(vault.name) / 'api-key'
api_key_rollout.install_key(session,path)
api_key_rollout.install_key(session,path)
assert path.stat().st_mode & 0o777 == 0o600
assert api_key_rollout.owner_request(session,'api-keys')['counts']['mine'] == 1
os.environ['N8N_ISO_API_KEY_FILE'] = str(path)
os.environ['N8N_INTERNAL_API_KEY'] = 'unused-studio-key'
os.environ['ISO_ISOLATED_ACCEPTANCE'] = '1'
sys.path.insert(0,'/tmp')
unittest.main(module=None,argv=['test','test_iso_orchestration.DockerWorkflowTests'],verbosity=2)
"""


def docker(*args, **kwargs):
    return subprocess.run(["docker", *args], cwd=ROOT, check=True, **kwargs)


def main():
    prefix = "iso-test-" + uuid.uuid4().hex[:12]
    image = prefix + "-web"
    network = prefix + "-net"
    cleanup = []
    try:
        docker("build", "--target", "runtime", "-t", image, ".")
        cleanup.append(["image", "rm", image])
        docker("network", "create", "--internal", network)
        cleanup.append(["network", "rm", network])
        for alias, target, options in (
            ("n8n", N8N, ["-e", "N8N_SECURE_COOKIE=false", "-e", "N8N_DIAGNOSTICS_ENABLED=false"]),
            ("web", image, ["-e", "N8N_RUN_SIGNING_KEY", "-e", "N8N_INTERNAL_API_URL=http://n8n:5678"]),
        ):
            name = prefix + "-" + alias
            docker(
                "run",
                "-d",
                "--name",
                name,
                "--network",
                network,
                "--network-alias",
                alias,
                *options,
                target,
                env=dict(os.environ, N8N_RUN_SIGNING_KEY=secrets.token_hex(32)),
            )
            cleanup.append(["rm", "-fv", name])
        web = prefix + "-web"
        docker("cp", "tests/test_iso_orchestration.py", web + ":/tmp/test_iso_orchestration.py")
        docker("exec", "-i", "-e", "PYTHONPATH=/app", web, "python", "-", input=RUN.encode())
    finally:
        for args in reversed(cleanup):
            subprocess.run(["docker", *args], cwd=ROOT, check=False)


if __name__ == "__main__":
    main()
