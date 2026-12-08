#!/usr/bin/env bash
set -euo pipefail
curl --retry 12 --retry-all-errors --retry-delay 2 -fsS --resolve api.wishlist.localhost:8080:127.0.0.1 http://api.wishlist.localhost:8080/health
curl -fsS --resolve api.wishlist.localhost:8080:127.0.0.1 http://api.wishlist.localhost:8080/wishlists > /dev/null
curl -fsS --resolve wishlist.localhost:8080:127.0.0.1 http://wishlist.localhost:8080/wishlists/1 | grep -q '<div id="app">'
curl -fsS --resolve wishlist.localhost:8080:127.0.0.1 http://wishlist.localhost:8080/runtime-config.js | grep -q 'http://api.wishlist.localhost:8080'
echo 'Ingress API, PostgreSQL-backed endpoint, SPA route and runtime API URL passed.'
