"""Check production port on the Docker host before changing any service."""

import json
import socket
import sys


def check_port(port, containers):
    if not 1024 <= port <= 65535:
        raise ValueError('Production port must be between 1024 and 65535')
    owned = False
    for container in containers:
        for bindings in (container.get('ports') or {}).values():
            for binding in bindings or []:
                if binding.get('HostPort') != str(port):
                    continue
                if container.get('project') != 'ai-neo-prod' or container.get('service') != 'web':
                    name = str(container.get('name') or 'unknown').lstrip('/')
                    raise ValueError(f'Port {port} is already published by container {name}. '
                                     'Choose a free NEO_DEPLOY_PORT in Jenkinsfile and update the reverse proxy.')
                owned = True
    if owned:
        return f'Port {port}: used by the current ai-neo-prod web; it can be replaced.'
    # Docker may publish ports using NAT without a listening process. The Docker
    # metadata check above catches those; this bind also catches non-Docker apps.
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            probe.bind(('127.0.0.1', port))
            probe.listen(1)
    except OSError as error:
        raise ValueError(f'Cannot use host port 127.0.0.1:{port}: {error}. '
                         'Choose a free NEO_DEPLOY_PORT before deployment.') from None
    return f'Production port 127.0.0.1:{port} is available.'


if __name__ == '__main__':
    try:
        print(check_port(int(sys.argv[1]), [json.loads(line) for line in sys.stdin if line.strip()]))
    except (ValueError, KeyError, TypeError) as error:
        raise SystemExit(str(error)) from None
