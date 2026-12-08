#!/usr/bin/env bash
source "$(dirname "$0")/common.sh"
image="${1:?Usage: migrate.sh ghcr.io/kusholeks/wishlist-api:sha-FULL_SHA}"
[[ "$image" =~ ^ghcr.io/kusholeks/wishlist-api:sha-[a-f0-9]{40}$ ]] || { echo 'Expected immutable API SHA tag'; exit 1; }
job="migrate-${image##*:sha-}"
job="${job:0:30}-$(date +%s)"
python3 - "$job" "$image" <<'PY' | kubectl apply -f -
import json, sys
print(json.dumps({'apiVersion':'batch/v1','kind':'Job','metadata':{'name':sys.argv[1],'namespace':'wishlist','labels':{'app':'wishlist','component':'migration'}},'spec':{
 'backoffLimit':0,'activeDeadlineSeconds':180,'ttlSecondsAfterFinished':3600,
 'template':{'metadata':{'labels':{'app':'wishlist','component':'migration'}},'spec':{'restartPolicy':'Never','containers':[{
 'name':'migration','image':sys.argv[2],'command':['python','-m','alembic','upgrade','head'],
 'env':[{'name':key,'valueFrom':{'secretKeyRef':{'name':'wishlist-secrets','key':key}}} for key in ['DATABASE_URL','MIGRATION_DATABASE_URL']],
 'resources':{'requests':{'cpu':'100m','memory':'128Mi'},'limits':{'cpu':'500m','memory':'256Mi'}}}]}}}}))
PY
for attempt in $(seq 1 90); do
  state="$(kubectl -n "$NS" get job "$job" -o jsonpath='{.status.conditions[*].type}')"
  if [[ "$state" == *Complete* ]]; then kubectl -n "$NS" logs "job/$job"; exit 0; fi
  if [[ "$state" == *Failed* ]]; then kubectl -n "$NS" logs "job/$job"; echo 'Migration failed; API Deployment was NOT applied.'; exit 1; fi
  sleep 2
done
kubectl -n "$NS" describe job "$job"
exit 1
