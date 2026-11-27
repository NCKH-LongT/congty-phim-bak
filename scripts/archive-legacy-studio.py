#!/usr/bin/env python3
"""One-time local migration for a studio that already has the Liêm Movie team."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sqlite3
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ai_neo.store import Store


def main():
    parser = argparse.ArgumentParser(description='Lưu trữ đội/workflow cũ, giữ lịch sử và chuyển việc còn dở cho đội mới.')
    parser.add_argument('--db', type=Path, default=Path('var/ai-neo.sqlite3'))
    parser.add_argument('--company', required=True)
    args = parser.parse_args()
    if not args.db.is_file():
        parser.error('Không tìm thấy database.')
    os.umask(0o077)
    backup_dir = args.db.parent / 'backups'
    backup_dir.mkdir(exist_ok=True)
    backup = backup_dir / ('ai-neo-before-workflow-split-' + datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S-%f') + '.sqlite3')
    with sqlite3.connect(args.db.resolve().as_uri() + '?mode=ro', uri=True) as source, sqlite3.connect(backup) as target:
        source.backup(target)
    store = Store(args.db)
    with store.connect() as connection:
        company = connection.execute('SELECT owner_id FROM companies WHERE id=?', (args.company,)).fetchone()
    if not company:
        parser.error('Không tìm thấy công ty. Bản sao lưu: ' + str(backup))
    result = store.archive_legacy_studio(company['owner_id'], args.company)
    with store.connect() as connection:
        if connection.execute('PRAGMA foreign_key_check').fetchall() or connection.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
            raise RuntimeError('Kiểm tra database thất bại. Bản sao lưu: ' + str(backup))
    print(json.dumps({'backup': str(backup), **result}, ensure_ascii=False))


if __name__ == '__main__':
    main()
