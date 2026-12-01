"""Deploy an immutable image and wait for the public revision; never print secrets."""
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

revision = os.environ["RELEASE_SHA"]
if not re.fullmatch(r"[0-9a-f]{40}", revision):
    raise SystemExit("Expected a full lowercase commit SHA")
image = os.environ["IMAGE_REPOSITORY"] + ":sha-" + revision
hook = os.environ["RENDER_DEPLOY_HOOK"]
base = os.environ["SERVICE_URL"].rstrip("/")
if not hook.startswith("https://api.render.com/deploy/") or not base.startswith("https://"):
    raise SystemExit("Expected an HTTPS Render hook and public HTTPS service URL")
url = hook + ("&" if "?" in hook else "?") + urllib.parse.urlencode({"imgURL": image})
try:
    with urllib.request.urlopen(urllib.request.Request(url, method="POST"), timeout=30) as response:
        response.read()
except (urllib.error.URLError, TimeoutError):
    raise SystemExit("Render rejected the deploy request; secret URL withheld") from None
print("Requested image:", image)
for attempt in range(120):
    try:
        with urllib.request.urlopen(base + "/version" + os.getenv("VERSION_SUFFIX", ""), timeout=30) as response:
            payload = json.load(response)
        if payload.get("revision") == revision:
            with urllib.request.urlopen(base + "/health", timeout=30) as response:
                assert response.status == 200
            print("Public revision matches; health HTTP 200:", revision)
            sys.exit(0)
    except (urllib.error.URLError, TimeoutError, ValueError, AssertionError):
        pass
    time.sleep(10)
raise SystemExit("Deployment did not become healthy at the requested revision within the deadline")
