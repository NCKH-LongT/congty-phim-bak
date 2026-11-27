"""Small SQLite migrations that preserve references and existing indexes."""
import re


def extend_statuses(connection, table, additions):
    sql = connection.execute('SELECT sql FROM sqlite_master WHERE type=\'table\' AND name=?', (table,)).fetchone()[0]
    match = re.search(r"CHECK\s*\(\s*status\s+IN\s*\(([^)]+)\)\s*\)", sql, re.I)
    if not match:
        return
    values = re.findall(r"'([^']+)'", match[1])
    missing = [value for value in additions if value not in values]
    if not missing:
        return
    replacement = 'CHECK (status IN (' + ','.join(repr(value) for value in values + missing) + '))'
    changed = sql[:match.start()] + replacement + sql[match.end():]
    temporary = table + '_new_status'
    changed = re.sub(r'(CREATE TABLE\s+)(?:"?' + table + r'"?)', r'\g<1>' + temporary, changed, count=1, flags=re.I)
    indexes = [row[0] for row in connection.execute("SELECT sql FROM sqlite_master WHERE tbl_name=? AND type='index' AND sql IS NOT NULL", (table,))]
    # Dependent triggers can reference this table even when attached to another one.
    triggers = connection.execute("SELECT name,sql FROM sqlite_master WHERE type='trigger' AND sql IS NOT NULL").fetchall()
    views = connection.execute("SELECT name,sql FROM sqlite_master WHERE type='view' AND sql IS NOT NULL").fetchall()
    columns = ','.join('"' + row[1] + '"' for row in connection.execute(f'PRAGMA table_info({table})'))
    connection.commit()
    connection.execute('PRAGMA foreign_keys=OFF')
    try:
        connection.execute('BEGIN IMMEDIATE')
        for name, _ in views:
            connection.execute('DROP VIEW "' + name.replace('"', '""') + '"')
        for name, _ in triggers:
            connection.execute('DROP TRIGGER "' + name.replace('"', '""') + '"')
        connection.execute(changed)
        connection.execute(f'INSERT INTO {temporary} ({columns}) SELECT {columns} FROM {table}')
        connection.execute(f'DROP TABLE {table}')
        connection.execute(f'ALTER TABLE {temporary} RENAME TO {table}')
        for index in indexes:
            connection.execute(index)
        for _, sql in triggers:
            connection.execute(sql)
        for _, sql in views:
            connection.execute(sql)
        if connection.execute('PRAGMA foreign_key_check').fetchone():
            raise ValueError('Migration có liên kết dữ liệu không hợp lệ')
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.execute('PRAGMA foreign_keys=ON')
