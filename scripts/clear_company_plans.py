"""One-time, scoped removal of Studio plans after an SQLite backup.

Keeps company identity, staff, workflow definitions, wallet and billing records.
External Film Studio projects are not changed.
"""

import argparse
from datetime import datetime, timezone
from pathlib import Path
import sqlite3


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--db', type=Path, required=True)
    parser.add_argument('--company-id', required=True)
    parser.add_argument('--expected-name', required=True)
    parser.add_argument('--expected-plan-count', type=int, required=True)
    parser.add_argument('--expected-uncertain-count', type=int, default=0)
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()

    database = args.db.resolve(strict=True)
    connection = sqlite3.connect(database, timeout=30)
    connection.row_factory = sqlite3.Row
    connection.execute('PRAGMA foreign_keys=ON')
    company = connection.execute('SELECT name FROM companies WHERE id=?', (args.company_id,)).fetchone()
    if not company or company['name'] != args.expected_name:
        raise SystemExit('Company ID/name did not match; no records changed.')
    plan_columns = {column['name'] for column in connection.execute('PRAGMA table_info(studio_plans)')}
    external = 'film_project_id' if 'film_project_id' in plan_columns else "'' AS film_project_id"
    plans = connection.execute(
        f'SELECT id,title,project_id,{external} FROM studio_plans WHERE company_id=? ORDER BY created_at,id',
        (args.company_id,),
    ).fetchall()
    if len(plans) != args.expected_plan_count:
        raise SystemExit(f'Expected {args.expected_plan_count} plans; found {len(plans)}. No records changed.')
    jobs = connection.execute(
        'SELECT count(*) FROM workflow_jobs WHERE company_id=? AND plan_id IS NOT NULL',
        (args.company_id,),
    ).fetchone()[0]
    print(f"Company: {company['name']} ({args.company_id}); plans: {len(plans)}; plan jobs: {jobs}")
    for plan in plans:
        print(f"  {plan['id']} | {plan['title']} | external Film Studio: {plan['film_project_id'] or '-'}")
    if not args.apply:
        print('Dry run only. Add --apply to back up and remove these local plans.')
        return

    backup_dir = database.parent / 'backups'
    backup_dir.mkdir(mode=0o700, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    backup = backup_dir / f'before-clear-{args.company_id}-{stamp}.sqlite3'
    if backup.exists():
        raise SystemExit('Backup path already exists; no records changed.')
    with sqlite3.connect(backup) as target:
        connection.backup(target)
    backup.chmod(0o600)
    print(f'Backup: {backup}')

    connection.execute('BEGIN IMMEDIATE')
    current = [row[0] for row in connection.execute(
        'SELECT id FROM studio_plans WHERE company_id=? ORDER BY created_at,id', (args.company_id,)
    )]
    if current != [plan['id'] for plan in plans]:
        connection.rollback()
        raise SystemExit('Plan list changed during backup; no records changed.')
    running = connection.execute(
        "SELECT count(*) FROM workflow_jobs WHERE company_id=? AND plan_id IS NOT NULL AND status='running'",
        (args.company_id,),
    ).fetchone()[0]
    request_states = dict(connection.execute(
        """SELECT status,count(*) FROM studio_requests WHERE job_id IN
             (SELECT id FROM workflow_jobs WHERE company_id=? AND plan_id IS NOT NULL)
             AND status IN ('running','uncertain') GROUP BY status""",
        (args.company_id,),
    ).fetchall())
    if running or request_states.get('running', 0) or request_states.get('uncertain', 0) != args.expected_uncertain_count:
        connection.rollback()
        raise SystemExit('Running work or unexpected uncertain requests; no records changed.')
    billing_table = connection.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='billing_image_purchases'"
    ).fetchone()
    if billing_table:
        unsettled = connection.execute(
            """SELECT 1 FROM billing_image_purchases WHERE company_id=?
               AND op_id IN (SELECT id FROM studio_film_operations WHERE company_id=?)
               AND status NOT IN ('charged','released') LIMIT 1""",
            (args.company_id, args.company_id),
        ).fetchone()
        if unsettled:
            connection.rollback()
            raise SystemExit('An image purchase is unsettled; no records changed.')
        # Keep financial records; their operation rows will cascade with the plan jobs.
        connection.execute(
            """UPDATE billing_image_purchases SET op_id=NULL WHERE company_id=?
               AND op_id IN (SELECT id FROM studio_film_operations WHERE company_id=?)""",
            (args.company_id, args.company_id),
        )
    connection.execute(
        'DELETE FROM workflow_jobs WHERE company_id=? AND plan_id IS NOT NULL', (args.company_id,)
    )
    connection.execute('DELETE FROM studio_plans WHERE company_id=?', (args.company_id,))
    project_ids = tuple({plan['project_id'] for plan in plans})
    tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    for table in ('studio_review_policies', 'studio_auto_media_review'):
        if table in tables:
            for project_id in project_ids:
                connection.execute(f'DELETE FROM {table} WHERE company_id=? AND project_id=?',
                                   (args.company_id, project_id))
    problems = connection.execute('PRAGMA foreign_key_check').fetchall()
    if problems:
        connection.rollback()
        raise SystemExit(f'Foreign-key check failed ({len(problems)} rows); no records changed.')
    connection.commit()
    remaining = connection.execute(
        'SELECT count(*) FROM studio_plans WHERE company_id=?', (args.company_id,)
    ).fetchone()[0]
    print(f'Removed {len(plans)} local plans and {jobs} plan jobs; remaining plans: {remaining}.')
    print('Company, staff, workflow, billing and external Film Studio projects were retained.')


if __name__ == '__main__':
    main()
