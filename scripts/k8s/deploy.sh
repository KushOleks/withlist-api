#!/usr/bin/env bash
source "$(dirname "$0")/common.sh"
image="$(kubectl kustomize k8s/base | sed -n 's/^[[:space:]]*image: \(ghcr.io\/kusholeks\/wishlist-api:sha-[a-f0-9]*\)$/\1/p' | sort -u)"
"$ROOT/scripts/k8s/migrate.sh" "$image"
kubectl apply -k k8s/base
kubectl -n "$NS" rollout status deployment/api --timeout=300s
kubectl -n "$NS" rollout status deployment/ui --timeout=180s
"$ROOT/scripts/k8s/smoke.sh"
