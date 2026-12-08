#!/usr/bin/env python3
"""Generate a private, stable local Secret. Never print its data."""
import json
import os
from pathlib import Path
import secrets
import subprocess

root = Path(__file__).resolve().parents[2]
path = root / '.local/k8s/credentials.json'
path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
if path.exists():
    data = json.loads(path.read_text())
else:
    owner, app, redis = (secrets.token_hex(24) for _ in range(3))
    data = {
        'POSTGRES_PASSWORD': owner, 'APP_PASSWORD': app, 'REDIS_PASSWORD': redis,
        'DATABASE_URL': f'postgresql://wishlist_app:{app}@postgres:5432/wishlist?sslmode=disable',
        'MIGRATION_DATABASE_URL': f'postgresql://wishlist_owner:{owner}@postgres:5432/wishlist?sslmode=disable',
        'REDIS_URL': f'redis://:{redis}@redis:6379/0', 'SECRET_KEY': secrets.token_hex(32),
    }
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'w') as handle:
        json.dump(data, handle)
manifest = {'apiVersion': 'v1', 'kind': 'Secret',
            'metadata': {'name': 'wishlist-secrets', 'namespace': 'wishlist',
                         'labels': {'app': 'wishlist', 'component': 'config'}},
            'type': 'Opaque', 'stringData': data}
subprocess.run(['kubectl', 'apply', '-f', '-'], input=json.dumps(manifest), text=True, check=True)
print('Private Secret applied; credentials were not logged.')
