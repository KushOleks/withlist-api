"""Logical backup of production, restore into an isolated disposable PostgreSQL.

MIGRATION_DATABASE_URL is read from the environment, never from CLI arguments.
Only counts and latest id/timestamp are recorded. The private dump stays outside Git.
"""
import json
import os
import re
from pathlib import Path
import secrets
import subprocess
import tempfile
import time

import psycopg2
from sqlalchemy.engine import make_url

image = 'postgres:18.1-alpine@sha256:aa6eb304ddb6dd26df23d05db4e5cb05af8951cda3e0dc57731b771e0ef4ab29'
url = make_url(os.environ['MIGRATION_DATABASE_URL'])
env = dict(os.environ, PGHOST=url.host, PGPORT=str(url.port or 5432),
           PGUSER=url.username, PGPASSWORD=url.password, PGDATABASE=url.database,
           PGSSLMODE='require')
query = 'SELECT json_build_object(' + ','.join(
    f"'{table}', json_build_object('count', (SELECT count(*) FROM {table}), "
    f"'latest', (SELECT json_build_object('id', id, 'created_at', created_at) "
    f"FROM {table} ORDER BY created_at DESC NULLS LAST, id DESC LIMIT 1))"
    for table in ('users', 'wishlists', 'wish_items', 'wish_item_statuses')
) + ')'
with psycopg2.connect(os.environ['MIGRATION_DATABASE_URL'], connect_timeout=15) as connection:
    with connection.cursor() as cursor:
        cursor.execute(query)
        original = cursor.fetchone()[0]
        cursor.execute('SHOW server_version')
        server_version = cursor.fetchone()[0]
# A random private path prevents accidental replacement of an existing backup.
fd, archive = tempfile.mkstemp(prefix='lab06-production-', suffix='.dump')
os.fchmod(fd, 0o600)
with os.fdopen(fd, 'wb') as output:
    subprocess.run(['docker', 'run', '--rm', *sum((['-e', k] for k in (
        'PGHOST', 'PGPORT', 'PGUSER', 'PGPASSWORD', 'PGDATABASE', 'PGSSLMODE')), []),
        image, 'pg_dump', '--format=custom', '--no-owner', '--no-privileges'],
        env=env, stdout=output, check=True, timeout=120)
name = 'lab06-restore-' + secrets.token_hex(4)
local_env = dict(os.environ, POSTGRES_PASSWORD=secrets.token_hex(24))
subprocess.run(['docker', 'run', '-d', '--name', name, '-e', 'POSTGRES_PASSWORD',
                '-e', 'POSTGRES_DB=restored', image], env=local_env,
               stdout=subprocess.DEVNULL, check=True)
try:
    for attempt in range(60):
        ready = subprocess.run(['docker', 'exec', name, 'pg_isready', '-U', 'postgres', '-d', 'restored'],
                               capture_output=True)
        if ready.returncode == 0:
            break
        time.sleep(1)
    else:
        raise RuntimeError('Disposable restore database did not become ready')
    start = time.perf_counter()
    with open(archive, 'rb') as source:
        extracted = subprocess.check_output([
            'docker', 'run', '--rm', '-i', image, 'pg_restore',
            '--no-owner', '--no-privileges', '--file=-'], stdin=source, timeout=120)
    # The observed Neon dump includes an internal attribute option unsupported by
    # the upstream target. Strip only this exact statement, never data or schema.
    compatible, removed = re.subn(
        rb'^ALTER TABLE ONLY [^\n]+ ALTER COLUMN [^\n]+ SET \(pg_attver=[0-9]+\);\r?\n',
        b'', extracted, flags=re.MULTILINE)
    subprocess.run(['docker', 'exec', '-i', name, 'psql', '-X', '-U', 'postgres',
                    '-d', 'restored', '--single-transaction', '--set=ON_ERROR_STOP=1'],
                   input=compatible, stdout=subprocess.DEVNULL, check=True, timeout=120)
    elapsed = time.perf_counter() - start
    restored = json.loads(subprocess.check_output([
        'docker', 'exec', name, 'psql', '-U', 'postgres', '-d', 'restored', '-At', '-c', query], text=True))
    assert original == restored, 'Production and restored snapshots differ'
    report = {'server_version': server_version, 'client_image': image,
              'restore_seconds': round(elapsed, 3), 'timer_scope': 'pg_restore SQL extraction + normalization + psql; empty server already ready',
              'compatibility': {'removed_pg_attver_statements': removed, 'original_archive_preserved': True},
              'production': original, 'restored': restored, 'equal': True,
              'archive_bytes': Path(archive).stat().st_size}
    Path('docs/deploy-assets/backup-restore.json').write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report, indent=2))
    print('Private backup saved outside Git; data and credentials omitted from this report.')
finally:
    subprocess.run(['docker', 'rm', '-f', '-v', name], check=True, stdout=subprocess.DEVNULL)
