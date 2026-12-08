#!/usr/bin/env python3
"""Real host-side HTTP samples, including errors; stop with Ctrl+C or --seconds."""
import argparse
from collections import Counter
import concurrent.futures
import json
from pathlib import Path
import signal
import threading
import time
import urllib.error
import urllib.request

p = argparse.ArgumentParser()
p.add_argument('--output', required=True)
p.add_argument('--seconds', type=float, default=0)
p.add_argument('--threads', type=int, default=2)
p.add_argument('--interval', type=float, default=0.1)
p.add_argument('--path', default='/health')
a = p.parse_args()
stop = threading.Event()
signal.signal(signal.SIGINT, lambda *_: stop.set())
signal.signal(signal.SIGTERM, lambda *_: stop.set())
started = time.monotonic()
lock = threading.Lock()
counts = Counter()
output = Path(a.output)
output.parent.mkdir(parents=True, exist_ok=True)
with output.open('w') as out:
    def worker():
        while not stop.is_set() and (not a.seconds or time.monotonic()-started < a.seconds):
            begin = time.monotonic()
            req = urllib.request.Request('http://127.0.0.1:8080'+a.path, headers={'Host':'api.wishlist.localhost'})
            try:
                with urllib.request.urlopen(req, timeout=4) as response:
                    code = response.status
                    response.read()
            except urllib.error.HTTPError as exc:
                code = exc.code
            except (OSError, TimeoutError):
                code = 0
            row = {'time':time.time(),'code':code,'seconds':round(time.monotonic()-begin, 4)}
            with lock:
                counts[str(code)] += 1
                out.write(json.dumps(row)+'\n')
                out.flush()
            stop.wait(a.interval)
    with concurrent.futures.ThreadPoolExecutor(max_workers=a.threads) as pool:
        list(pool.map(lambda _: worker(), range(a.threads)))
summary = {'path':a.path,'duration_seconds':round(time.monotonic()-started,2),'codes':dict(counts),
           'total':sum(counts.values()),'failed':sum(v for k,v in counts.items() if k!='200')}
output.with_suffix('.summary.json').write_text(json.dumps(summary, indent=2)+'\n')
print(json.dumps(summary))
