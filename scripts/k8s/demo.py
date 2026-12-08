#!/usr/bin/env python3
"""Create a local demo user/wishlist through the real Ingress API; do not log passwords."""
import json
from pathlib import Path
import secrets
import urllib.error
import urllib.parse
import urllib.request

root = Path(__file__).resolve().parents[2]
path = root / '.local/k8s/demo.json'
if path.exists():
    account = json.loads(path.read_text())
else:
    account = {'email': 'lab07@example.com', 'password': secrets.token_hex(16)}


def call(route, data=None, token=None, form=False):
    headers = {'Host': 'api.wishlist.localhost'}
    if data is not None:
        headers['Content-Type'] = 'application/x-www-form-urlencoded' if form else 'application/json'
        data = (urllib.parse.urlencode(data) if form else json.dumps(data)).encode()
    if token:
        headers['Authorization'] = 'Bearer ' + token
    req = urllib.request.Request('http://127.0.0.1:8080' + route, data, headers)
    with urllib.request.urlopen(req, timeout=15) as response:
        return json.load(response)


try:
    call('/register', {'email': account['email'], 'password': account['password']})
except urllib.error.HTTPError as exc:
    if exc.code != 400 or json.loads(exc.read()).get('detail') != 'Email already registered':
        raise
token = call('/token', {'username': account['email'], 'password': account['password']}, form=True)['access_token']
wishlists = call('/my-wishlists', token=token)
wishlist = next((w for w in wishlists if w['title'] == 'Kubernetes persistence proof'), None)
if wishlist is None:
    wishlist = call('/wishlists', {'title': 'Kubernetes persistence proof',
                                 'description': 'A real local PostgreSQL record through Kubernetes Ingress'}, token)
account['wishlist_id'] = wishlist['id']
path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
path.touch(mode=0o600)
path.chmod(0o600)
path.write_text(json.dumps(account))
print(f"Demo user: {account['email']}; wishlist: {wishlist['id']}; password remains in private .local/k8s/demo.json")
