#!/usr/bin/env bash
source "$(dirname "$0")/common.sh"
k3d cluster delete wishlist
rm -f "$KUBECONFIG"
echo 'Cluster and its local-path volumes deleted. Private credentials retained for reproducibility.'
