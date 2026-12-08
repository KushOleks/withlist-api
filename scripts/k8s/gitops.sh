#!/usr/bin/env bash
source "$(dirname "$0")/common.sh"
# Core mode: controller + repo-server + Redis; no public admin dashboard.
kubectl create namespace argocd --dry-run=client -o yaml | kubectl apply -f -
kubectl apply --server-side --force-conflicts -n argocd -f https://raw.githubusercontent.com/argoproj/argo-cd/79451a971995f2e3d61cb6dd222755f78c172afd/manifests/core-install.yaml
kubectl -n argocd set resources statefulset/argocd-application-controller --requests=cpu=100m,memory=192Mi --limits=cpu=500m,memory=384Mi
kubectl -n argocd set resources deployment/argocd-repo-server --requests=cpu=50m,memory=128Mi --limits=cpu=500m,memory=256Mi
kubectl -n argocd set resources deployment/argocd-applicationset-controller --requests=cpu=50m,memory=96Mi --limits=cpu=300m,memory=256Mi
kubectl -n argocd set resources deployment/argocd-redis --requests=cpu=20m,memory=32Mi --limits=cpu=200m,memory=96Mi
kubectl -n argocd rollout status statefulset/argocd-application-controller --timeout=300s
kubectl -n argocd rollout status deployment/argocd-repo-server --timeout=300s
kubectl apply -f k8s/cluster/argocd-project.yaml
if [[ "${INSTALL_ONLY:-0}" != 1 ]]; then kubectl apply -f k8s/cluster/argocd-application.yaml; fi
echo 'Argo CD pulls main from GitHub. No inbound access from GitHub to this Mac is required.'
