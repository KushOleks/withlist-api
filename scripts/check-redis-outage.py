"""Observe an authorized staging Redis outage without mutating configuration."""
import datetime
import json
import os
from pathlib import Path
import time
import urllib.error
import urllib.request

base = os.environ['SERVICE_URL'].rstrip('/')
revision = os.environ['RELEASE_SHA']


def get(path):
    with urllib.request.urlopen(base + path, timeout=30) as response:
        assert response.status == 200
        return json.load(response)


for attempt in range(120):
    try:
        version = get('/version')
        health = get('/health')
        if version['revision'] == revision and health['redis'] == 'unhealthy' and health.get('started_at'):
            break
    except (urllib.error.URLError, TimeoutError, ValueError):
        pass
    time.sleep(5)
else:
    raise SystemExit('Expected staging revision with Redis outage did not appear')
started_at = health['started_at']
records = []
for attempt in range(6):
    health = get('/health')
    rows = get('/wishlists')
    assert health['redis'] == 'unhealthy'
    assert health['started_at'] == started_at, 'API restarted during outage probes'
    assert isinstance(rows, list) and rows
    records.append({'at': datetime.datetime.now(datetime.timezone.utc).isoformat(),
                    'health_http': 200, 'list_http': 200, 'redis': health['redis'],
                    'started_at': health['started_at'], 'wishlist_count': len(rows)})
    if attempt != 5:
        time.sleep(5)
report = {'revision': revision, 'fault': 'wrong Redis password in staging API only',
          'configuration_redeploy': 'intentional, before observation; not counted as an outage restart',
          'same_process_start': True, 'probes': records}
Path('docs/deploy-assets/redis-outage.json').write_text(json.dumps(report, indent=2) + '\n')
print(json.dumps(report, indent=2))
