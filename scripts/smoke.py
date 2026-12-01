"""Read-only deployment smoke checks; no credentials or test users in logs."""
import json
import os
import urllib.error
import urllib.request

base = os.environ["SERVICE_URL"].rstrip("/")
for path in ("/health", "/version", "/wishlists"):
    with urllib.request.urlopen(base + path, timeout=60) as response:
        assert response.status == 200
        payload = json.load(response)
        if path == "/version":
            assert payload["revision"] == os.environ["RELEASE_SHA"]
        elif path == "/wishlists":
            assert isinstance(payload, list)
    print("PASS", path, "HTTP 200")
try:
    urllib.request.urlopen(base + "/users/me", timeout=30)
except urllib.error.HTTPError as error:
    assert error.code == 401
    print("PASS /users/me rejects anonymous access: HTTP 401")
else:
    raise AssertionError("Anonymous access was unexpectedly allowed")
