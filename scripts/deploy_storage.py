"""Prepare the mounted SQLite directory, then migrate with the runtime UID."""

import os
from contextlib import closing
from pathlib import Path
import sqlite3
import stat
import sys
from uuid import uuid4


def repair_permissions(root, uid, gid):
    if uid < 0 or gid < 0 or root.is_symlink() or not root.is_dir():
        raise ValueError('Invalid storage directory or UID/GID')
    changed = 0
    for parent, directories, files in os.walk(root, followlinks=False):
        for path in [Path(parent)] + [Path(parent) / name for name in files]:
            info = path.lstat()
            if stat.S_ISLNK(info.st_mode):
                continue
            if not (stat.S_ISREG(info.st_mode) or stat.S_ISDIR(info.st_mode)):
                continue
            if (info.st_uid, info.st_gid) != (uid, gid):
                os.chown(path, uid, gid, follow_symlinks=False)
                changed += 1
            if stat.S_ISDIR(info.st_mode):
                os.chmod(path, stat.S_IMODE(info.st_mode) | 0o700)
            elif path.name in ('ai-neo.sqlite3', 'ai-neo.sqlite3-wal', 'ai-neo.sqlite3-shm', 'admin-credentials.txt'):
                os.chmod(path, 0o600)
        # Do not traverse links into paths outside this application's data mount.
        directories[:] = [name for name in directories if not (Path(parent) / name).is_symlink()]
    print(f'Storage permissions ready for UID:GID {uid}:{gid}; ownership updated on {changed} entries.')


def check_storage(root):
    database = root / 'ai-neo.sqlite3'
    if database.is_symlink():
        raise ValueError('Database must be a regular file in /data, not a symbolic link')
    os.umask(0o077)
    probe = root / ('.deploy-probe-' + uuid4().hex + '.sqlite3')
    try:
        with closing(sqlite3.connect(probe, timeout=10)) as connection:
            if connection.execute('PRAGMA journal_mode=WAL').fetchone()[0] != 'wal':
                raise ValueError('Storage does not support SQLite WAL')
            connection.execute('CREATE TABLE probe(value TEXT)')
            connection.execute("INSERT INTO probe VALUES ('storage-ok')")
            connection.commit()
            assert connection.execute('SELECT value FROM probe').fetchone()[0] == 'storage-ok'
        if database.exists():
            with closing(sqlite3.connect(database.as_uri() + '?mode=rw', uri=True, timeout=10)) as existing:
                if existing.execute('PRAGMA quick_check').fetchone()[0] != 'ok':
                    raise ValueError('Existing SQLite database failed quick_check')
    finally:
        for suffix in ('', '-wal', '-shm'):
            Path(str(probe) + suffix).unlink(missing_ok=True)
    print(f'Storage check passed as UID:GID {os.getuid()}:{os.getgid()}: SQLite WAL read/write works.')


def migrate(root, build):
    from ai_neo.store import Store
    if not build.isascii() or not build.isdigit():
        raise ValueError('Invalid build number')
    os.umask(0o077)
    database = root / 'ai-neo.sqlite3'
    check_storage(root)
    if database.exists():
        backups = root / 'backups'
        backups.mkdir(exist_ok=True, mode=0o700)
        backup = backups / f'before-release-{build}.sqlite3'
        if not backup.exists():
            temporary = backup.with_suffix('.tmp')
            try:
                with closing(sqlite3.connect(database)) as source, closing(sqlite3.connect(temporary)) as target:
                    source.backup(target)
                    if target.execute('PRAGMA quick_check').fetchone()[0] != 'ok':
                        raise ValueError('Database backup failed verification')
                temporary.replace(backup)
            finally:
                temporary.unlink(missing_ok=True)
        print(f'Database backup available: {backup.name}')
    Store(database)
    print('Database migration complete; web can start before the workers.')


if __name__ == '__main__':
    root = Path('/data')
    try:
        action = sys.argv[1]
        if action == 'permissions':
            repair_permissions(root, int(sys.argv[2]), int(sys.argv[3]))
        elif action == 'check':
            check_storage(root)
        elif action == 'migrate':
            migrate(root, sys.argv[2])
        else:
            raise ValueError('Unknown storage action')
    except (OSError, sqlite3.Error, ValueError) as error:
        info = root.stat() if root.exists() else None
        detail = f'owner={info.st_uid}:{info.st_gid}, mode={stat.S_IMODE(info.st_mode):o}' if info else 'missing directory'
        raise SystemExit(f'Storage setup failed: {error}. /data: {detail}; runtime={os.getuid()}:{os.getgid()}. '
                         'Check the Docker host data mount and LOCAL_UID/LOCAL_GID.') from None
