"""Storage checks must preserve data and never follow links outside /data."""

import importlib.util
import os
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest


spec = importlib.util.spec_from_file_location('deploy_storage', Path(__file__).resolve().parents[1] / 'scripts' / 'deploy_storage.py')
storage = importlib.util.module_from_spec(spec)
spec.loader.exec_module(storage)


class DeployStorageTests(unittest.TestCase):
    def setUp(self):
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name) / 'data'
        self.root.mkdir()

    def test_read_write_probe_preserves_existing_database(self):
        database = self.root / 'ai-neo.sqlite3'
        with sqlite3.connect(database) as c:
            c.execute('CREATE TABLE preserved(value TEXT)')
            c.execute("INSERT INTO preserved VALUES ('keep')")
        c.close()
        storage.check_storage(self.root)
        with sqlite3.connect(database) as c:
            self.assertEqual(c.execute('SELECT value FROM preserved').fetchone()[0], 'keep')
        c.close()
        self.assertFalse(list(self.root.glob('.deploy-probe-*')))

    def test_permissions_preserve_artifacts_and_do_not_follow_links(self):
        outside = Path(self.directory.name) / 'outside'
        outside.mkdir()
        secret = outside / 'admin-credentials.txt'
        secret.write_text('outside-data')
        secret.chmod(0o644)
        (self.root / 'external-dir').symlink_to(outside)
        (self.root / 'external-file').symlink_to(secret)
        media = self.root / 'artifacts'
        media.mkdir()
        (media / 'image.png').write_bytes(b'keep-image')
        database = self.root / 'ai-neo.sqlite3'
        database.touch(mode=0o400)
        storage.repair_permissions(self.root, os.getuid(), os.getgid())
        self.assertEqual(database.stat().st_mode & 0o777, 0o600)
        self.assertEqual(secret.stat().st_mode & 0o777, 0o644)
        self.assertEqual((media / 'image.png').read_bytes(), b'keep-image')

    def test_symlink_database_is_rejected(self):
        (self.root / 'ai-neo.sqlite3').symlink_to(Path(self.directory.name) / 'outside.sqlite3')
        with self.assertRaisesRegex(ValueError, 'symbolic link'):
            storage.check_storage(self.root)

    def test_migration_backs_up_existing_data_and_is_repeatable(self):
        from ai_neo.store import Store
        store = Store(self.root / 'ai-neo.sqlite3')
        with store.connect() as c:
            original_users = c.execute('SELECT count(*) FROM users').fetchone()[0]
        storage.migrate(self.root, '20')
        backup = self.root / 'backups' / 'before-release-20.sqlite3'
        self.assertTrue(backup.exists())
        original_backup = backup.read_bytes()
        storage.migrate(self.root, '20')
        self.assertEqual(backup.read_bytes(), original_backup)
        with store.connect() as c:
            self.assertEqual(c.execute('PRAGMA quick_check').fetchone()[0], 'ok')
            self.assertEqual(c.execute('SELECT count(*) FROM users').fetchone()[0], original_users)
