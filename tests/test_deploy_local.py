"""Exercise release preparation and rollback without touching the Docker host."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / 'scripts' / 'deploy-local.sh'


class DeployLocalTests(unittest.TestCase):
    def setUp(self):
        self.directory = TemporaryDirectory(prefix='liem-deploy-test-')
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.workspace = self.root / 'workspace'
        self.workspace.mkdir()
        for name in ('compose.yaml', 'compose.prod.yaml'):
            (self.workspace / name).write_text('services: {}\n')
        (self.workspace / '.env').write_text('LOCAL_SECRET=do-not-copy\n')
        (self.workspace / 'source.py').write_text('do not copy the workspace\n')
        self.secret = self.root / 'production.env'
        self.secret.write_text('NEO_PORT=18080\n')
        self.deploy = self.root / 'deployments'
        self.calls = self.root / 'docker-calls.jsonl'
        self.bin = self.root / 'bin'
        self.bin.mkdir()
        # rsync is deliberately absent, matching a minimal Jenkins agent.
        for name in ('realpath', 'mkdir', 'install', 'ln', 'readlink', 'cat', 'mv', 'basename', 'touch', 'env', 'dirname', 'grep'):
            (self.bin / name).symlink_to(shutil.which(name))
        docker = self.bin / 'docker'
        docker.write_text(f'''#!{sys.executable}
import json, os, sys
args = sys.argv[1:]
port = None
for index, arg in enumerate(args):
    if arg == '--env-file':
        with open(args[index+1]) as config:
            for line in config:
                if line.startswith('NEO_PORT='):
                    port = line.strip().split('=', 1)[1]
with open(os.environ['DEPLOY_TEST_CALLS'], 'a') as stream:
    stream.write(json.dumps({{'args': args, 'image': os.environ.get('NEO_IMAGE'),
        'port':port, 'ambient_port':os.environ.get('NEO_PORT')}}) + '\\n')
if 'ps' in args:
    print('test-container')
elif args[-2:] == ['config', '--services']:
    if not os.environ.get('DEPLOY_TEST_LEGACY_RELEASE'):
        print('discord-worker')
    if os.environ.get('DEPLOY_TEST_N8N_PROFILE'):
        print('n8n')
    if os.environ.get('DEPLOY_TEST_WHISPER_PROFILE'):
        print('film-whisper')
elif args and args[0] == 'inspect':
    print('true' if 'Running' in args[2] else os.environ.get('DEPLOY_TEST_HEALTH', 'healthy'))
if '--wait' in args and os.environ.get('DEPLOY_TEST_WEB_FAILURE'):
    raise SystemExit('web failed health check')
''')
        docker.chmod(0o755)
        self.env = dict(os.environ, PATH=str(self.bin), BUILD_NUMBER='1', DEPLOY_PATH=str(self.deploy),
                        NEO_PROD_ENV_FILE=str(self.secret), DEPLOY_TEST_CALLS=str(self.calls),
                        NEO_PORT='18080', NEO_DEPLOY_PORT='18081', NEO_DEPLOY_PUBLIC_URL='https://congty.tiemnet.fun')
        self.bash = shutil.which('bash')

    def run_action(self, action, *, success=True):
        result = subprocess.run([self.bash, str(SCRIPT), action], cwd=self.workspace,
                                env=self.env, text=True, capture_output=True, timeout=10)
        if success:
            self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        else:
            self.assertNotEqual(result.returncode, 0)
        return result

    def docker_calls(self):
        return [json.loads(line) for line in self.calls.read_text().splitlines()] if self.calls.exists() else []

    def test_prepare_without_rsync_preserves_data_and_keeps_only_release_config(self):
        self.run_action('prepare')
        release = self.deploy / 'releases' / '1'
        self.assertEqual({p.name for p in release.iterdir()}, {'compose.yaml', 'compose.prod.yaml', '.env', '.deploy.env', '.image', 'var'})
        self.assertEqual((release / '.env').read_text(), self.secret.read_text())
        self.assertEqual((release / '.env').stat().st_mode & 0o777, 0o600)
        self.assertEqual((release / '.deploy.env').stat().st_mode & 0o777, 0o600)
        self.assertIn('NEO_PORT=18081\n', (release / '.deploy.env').read_text())
        self.assertIn("PUBLIC_BASE_URL='https://congty.tiemnet.fun'", (release / '.deploy.env').read_text())
        self.assertIn(f"NEO_DATA_DIR='{self.deploy}/shared/var'", (release / '.deploy.env').read_text())
        self.assertEqual((release / 'var').resolve(), self.deploy / 'shared' / 'var')
        (release / 'var' / 'persistent.txt').write_text('keep data')
        self.run_action('prepare')
        self.assertEqual((release / 'var' / 'persistent.txt').read_text(), 'keep data')
        self.assertFalse(self.docker_calls())

    def test_empty_path_uses_default_and_unsafe_paths_are_rejected(self):
        self.env['DEPLOY_PATH'] = ''
        result = self.run_action('unknown-action', success=False)
        self.assertEqual(result.returncode, 2)
        self.assertIn('Unknown action', result.stderr)
        for path in ('/', 'relative', str(self.workspace), str(self.workspace / 'nested')):
            self.env['DEPLOY_PATH'] = path
            self.run_action('prepare', success=False)
        self.assertFalse(self.deploy.exists())

    def test_rollback_only_after_start_and_restores_previous_image_and_data(self):
        self.run_action('prepare')
        self.run_action('rollback')
        self.assertFalse(self.docker_calls())
        (self.deploy / 'shared' / 'var' / 'database.txt').write_text('existing data')
        self.run_action('finalize')
        self.env['BUILD_NUMBER'] = '2'
        self.env['NEO_DEPLOY_PORT'] = '18082'
        self.run_action('prepare')
        self.run_action('start-app')
        self.run_action('rollback')
        calls = self.docker_calls()
        self.assertEqual([call['image'] for call in calls], ['ai-neo:ci-2'] * 4 + ['ai-neo:ci-1'] * 3)
        self.assertEqual([call['port'] for call in calls], ['18082'] * 4 + ['18081'] * 3)
        self.assertEqual(calls[2]['args'][-2:], ['config', '--services'])
        self.assertEqual(calls[3]['args'][-2:], ['config', '--services'])
        self.assertTrue(all(call['ambient_port'] is None for call in calls))
        self.assertIn(str(self.deploy / 'releases' / '1' / '.env'), calls[-1]['args'])
        self.assertNotIn('down', calls[-1]['args'])
        self.assertEqual(calls[-1]['args'][-7:],
                         ['web', 'worker', 'media-worker', 'npc-worker', 'ollama', 'ollama-init', 'discord-worker'])
        self.assertNotIn('n8n', calls[-1]['args'])
        self.assertEqual((self.deploy / 'current').resolve(), self.deploy / 'releases' / '1')
        self.assertEqual((self.deploy / 'shared' / 'var' / 'database.txt').read_text(), 'existing data')

    def test_rollback_restores_legacy_release_without_discord_worker(self):
        self.run_action('prepare')
        self.run_action('finalize')
        self.env['BUILD_NUMBER'] = '2'
        self.run_action('prepare')
        self.run_action('start-app')
        self.env['DEPLOY_TEST_LEGACY_RELEASE'] = '1'
        self.run_action('rollback')
        self.assertEqual(self.docker_calls()[-1]['args'][-6:],
                         ['web', 'worker', 'media-worker', 'npc-worker', 'ollama', 'ollama-init'])

    def test_start_app_adds_n8n_only_when_profile_is_enabled(self):
        self.run_action('prepare')
        self.run_action('start-app')
        self.assertEqual(self.docker_calls()[-1]['args'][-2:], ['config', '--services'])
        self.env['DEPLOY_TEST_N8N_PROFILE'] = '1'
        self.calls.unlink()
        self.run_action('start-app')
        calls = self.docker_calls()
        self.assertEqual(calls[-2]['args'][-2:], ['config', '--services'])
        self.assertEqual(calls[-1]['args'][-1], 'n8n')
        self.assertIn('up', calls[-1]['args'])

    def test_whisper_profile_starts_and_uses_release_image(self):
        self.env['DEPLOY_TEST_WHISPER_PROFILE'] = '1'
        self.run_action('prepare')
        release = self.deploy / 'releases' / '1'
        self.assertIn('NEO_WHISPER_IMAGE=ai-neo:whisper-1',
                      (release / '.deploy.env').read_text())
        self.run_action('start-app')
        calls = self.docker_calls()
        self.assertEqual(calls[-2]['args'][-1],'film-whisper')
        self.assertEqual(calls[-1]['args'][-2:],['config','--services'])

    def test_first_failed_release_stops_containers_without_removing_data_volume(self):
        self.run_action('prepare')
        self.run_action('start-data')
        self.run_action('rollback')
        args = self.docker_calls()[-1]['args']
        self.assertIn('down', args)
        self.assertNotIn('--volumes', args)
        self.assertNotIn('-v', args)

    def test_unhealthy_container_cannot_pass_service_gate(self):
        self.run_action('prepare')
        self.env['DEPLOY_TEST_HEALTH'] = 'unhealthy'
        result = self.run_action('health-services', success=False)
        self.assertIn('web is unhealthy', result.stderr)
        self.env['DEPLOY_TEST_HEALTH'] = 'healthy'
        self.run_action('health-services')

    def test_unsafe_port_cannot_prepare_release(self):
        for value in ('80', '8000', '65536', '18081\nOTHER=1', 'not-a-port'):
            self.env['NEO_DEPLOY_PORT'] = value
            self.run_action('prepare', success=False)
        self.assertFalse(self.deploy.exists())

    def test_workers_are_not_started_if_web_is_unhealthy(self):
        self.run_action('prepare')
        self.env['DEPLOY_TEST_WEB_FAILURE'] = '1'
        self.run_action('start-app', success=False)
        calls = self.docker_calls()
        self.assertEqual(len(calls), 1)
        self.assertIn('--wait', calls[0]['args'])
        self.assertEqual(calls[0]['args'][-1], 'web')
