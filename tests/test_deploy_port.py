"""Detect conflicts before deploy, while allowing replacement of our own web."""

import importlib.util
from pathlib import Path
import socket
import unittest
from unittest.mock import patch


spec = importlib.util.spec_from_file_location('deploy_port', Path(__file__).resolve().parents[1] / 'scripts' / 'deploy_port.py')
deploy_port = importlib.util.module_from_spec(spec)
spec.loader.exec_module(deploy_port)


def container(name, project, service, port):
    return dict(name=name, project=project, service=service,
                ports={'8000/tcp': [{'HostIp':'0.0.0.0','HostPort':str(port)}]})


class DeployPortTests(unittest.TestCase):
    def test_foreign_container_blocks_even_without_host_listener(self):
        foreign = container('/other-web-1', 'other', 'web', 18081)
        with patch.object(deploy_port.socket, 'socket') as probe:
            with self.assertRaisesRegex(ValueError, 'already published by container other-web-1'):
                deploy_port.check_port(18081, [foreign])
            probe.assert_not_called()

    def test_our_existing_web_can_be_replaced_but_other_services_cannot(self):
        own = container('/ai-neo-prod-web-1', 'ai-neo-prod', 'web', 18081)
        with patch.object(deploy_port.socket, 'socket') as probe:
            self.assertIn('can be replaced', deploy_port.check_port(18081, [own]))
            probe.assert_not_called()
            other = container('/ai-neo-prod-other-1', 'ai-neo-prod', 'other', 18081)
            with self.assertRaises(ValueError):
                deploy_port.check_port(18081, [own, other])

    def test_host_process_conflict_detected_without_docker_metadata(self):
        with socket.socket() as listener:
            listener.bind(('127.0.0.1', 0))
            listener.listen(1)
            port = listener.getsockname()[1]
            with self.assertRaisesRegex(ValueError, 'Cannot use host port'):
                deploy_port.check_port(port, [])
        self.assertIn('available', deploy_port.check_port(port, []))

    def test_unrelated_ports_and_empty_bindings_do_not_block(self):
        with patch.object(deploy_port.socket, 'socket') as probe:
            self.assertIn('available', deploy_port.check_port(18081, [
                container('/local-web', 'local', 'web', 18080), {'ports': {'8000/tcp': None}}]))
            probe.return_value.__enter__.return_value.bind.assert_called_once_with(('127.0.0.1', 18081))
