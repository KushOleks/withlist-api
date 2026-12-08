#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
export KUBECONFIG="${KUBECONFIG_WISHLIST:-$ROOT/.local/k8s/kubeconfig}"
export PATH="$ROOT/.local/k8s/tools:$PATH"
NS=wishlist
mkdir -p "$ROOT/.local/k8s"
chmod 700 "$ROOT/.local/k8s"
cd "$ROOT"
