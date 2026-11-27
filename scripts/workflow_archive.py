"""Backup, verify or restore one published workflow revision.

Examples:
  python scripts/workflow_archive.py backup /data COMPANY_UUID REVISION_UUID /backup/revision
  python scripts/workflow_archive.py verify /backup/revision
  python scripts/workflow_archive.py restore /backup/revision /data
"""

import argparse
import json

from ai_neo.direct_film.archive import backup_revision, restore_revision, verify_archive


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action",choices=("backup","verify","restore"))
    parser.add_argument("paths",nargs="+")
    args = parser.parse_args()
    if args.action == "backup" and len(args.paths) == 4:
        data = backup_revision(*args.paths)
    elif args.action == "verify" and len(args.paths) == 1:
        data = verify_archive(args.paths[0])
    elif args.action == "restore" and len(args.paths) == 2:
        data = {"restored_to":str(restore_revision(*args.paths))}
    else:
        parser.error("Số tham số chưa đúng; xem ví dụ trong phần --help.")
    print(json.dumps(data,ensure_ascii=False))


if __name__ == "__main__":
    main()
