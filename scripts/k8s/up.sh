#!/usr/bin/env bash
source "$(dirname "$0")/common.sh"
started=$SECONDS
command -v k3d >/dev/null || "$ROOT/scripts/k8s/tools.sh"
if ! k3d cluster list -o json | python3 -c 'import json,sys;sys.exit(not any(c["name"]=="wishlist" for c in json.load(sys.stdin)))'; then
  k3d cluster create --config k8s/cluster/k3d.yaml
fi
k3d kubeconfig get wishlist > "$KUBECONFIG"
chmod 600 "$KUBECONFIG"
kubectl wait --for=condition=Ready nodes --all --timeout=180s
kubectl apply -f k8s/base/namespace.yaml
python3 scripts/k8s/secret.py
kubectl -n "$NS" apply -f k8s/base/config.yaml -f k8s/base/postgres.yaml -f k8s/base/redis.yaml -f k8s/base/policies.yaml
kubectl -n "$NS" rollout status statefulset/postgres --timeout=240s
kubectl -n "$NS" rollout status deployment/redis --timeout=180s
"$ROOT/scripts/k8s/deploy.sh"
if [[ "${WITH_GITOPS:-1}" == 1 ]]; then "$ROOT/scripts/k8s/gitops.sh"; fi
kubectl get nodes -o wide
kubectl -n "$NS" get pods,svc,ingress
echo "Elapsed to working application: $((SECONDS-started)) seconds"
