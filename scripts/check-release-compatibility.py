"""Verify an actually deployed release reads/writes correctly on the current schema."""
import argparse
import json
import os
from pathlib import Path
import re
import urllib.parse
import urllib.request

import psycopg2
from psycopg2 import sql

parser = argparse.ArgumentParser()
parser.add_argument('label')
parser.add_argument('sha')
parser.add_argument('--columns', choices=['both', 'notes'], default='both')
args = parser.parse_args()
assert re.fullmatch('[a-z0-9-]+', args.label)
assert re.fullmatch('[0-9a-f]{40}', args.sha)
base = os.environ['SERVICE_URL'].rstrip('/')


def request(path, data=None, token=None, form=False):
    body = urllib.parse.urlencode(data).encode() if form else json.dumps(data).encode() if data is not None else None
    headers = {'Content-Type': 'application/x-www-form-urlencoded' if form else 'application/json'}
    if token:
        headers['Authorization'] = 'Bearer ' + token
    with urllib.request.urlopen(urllib.request.Request(base + path, data=body, headers=headers), timeout=60) as response:
        return json.load(response)


observed = request('/version')['revision']
assert observed == args.sha
assert isinstance(request('/wishlists'), list)
token = request('/token', {'username': os.environ['DEMO_EMAIL'],
                          'password': os.environ['DEMO_PASSWORD']}, form=True)['access_token']
value = 'compatibility-' + args.label
created = request('/wishlists', {'title': 'Lab 06 ' + args.label, 'description': value}, token)
readback = request('/wishlists/' + str(created['id']))
assert readback['description'] == value
with psycopg2.connect(os.environ['MIGRATION_DATABASE_URL'], connect_timeout=15) as connection:
    with connection.cursor() as cursor:
        cursor.execute('SELECT version_num FROM alembic_version')
        schema_revision = cursor.fetchone()[0]
        cursor.execute("SELECT column_name FROM information_schema.columns WHERE table_schema='public' AND table_name='wishlists' AND column_name IN ('description','notes') ORDER BY column_name")
        columns = [row[0] for row in cursor.fetchall()]
        assert columns == (['description', 'notes'] if args.columns == 'both' else ['notes'])
        cursor.execute(sql.SQL('SELECT {} FROM wishlists WHERE id=%s').format(
            sql.SQL(',').join(map(sql.Identifier, columns))), (created['id'],))
        assert all(v == value for v in cursor.fetchone())
report = {'label': args.label, 'api_revision': observed, 'schema_revision': schema_revision,
          'columns': columns, 'created_id': created['id'], 'api_read_write': True,
          'stored_values_match': True, 'schema_downgrade': False}
Path('docs/deploy-assets/compatibility-' + args.label + '.json').write_text(json.dumps(report, indent=2) + '\n')
print(json.dumps(report))
