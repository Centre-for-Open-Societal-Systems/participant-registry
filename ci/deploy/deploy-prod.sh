#!/usr/bin/env bash
# Deploy to prod: ATI's oan-cluster, release participant-reg in namespace participant-registry. Run on the Jenkins
# controller, the only Jenkins host whose address ATI allows, by ci/pipelines/main.groovy (a push to main, with the
# chart that build packaged) and by ci/pipelines/prod.groovy (operator actions prod-dry-run and prod-deploy on main,
# with the chart pinned in ci/deploy/oan-chart-prod.json), or by hand from a host ATI allows:
#
#   KUBECONFIG=<prod kubeconfig> DRY_RUN=1 ci/deploy/deploy-prod.sh                       # server dry run, nothing applied
#   KUBECONFIG=<prod kubeconfig> PROD_BACKUP_REF=<backup id> ci/deploy/deploy-prod.sh      # upgrade to the pinned chart
#   BUILT_CHART_DIR=built-chart ...                                                        # the chart a main build packaged, not the pin
#
# Values, in order: oan-helm's environments/ati at the pinned commit (the domain, the release's web addresses, its own
# values), each checked against its sha256; the same layers as oan-helm environments/ati/install/participant-registry.sh.
# Then this repository's prod layers (helm/environments/prod, listed in prod-common.sh).
# A main build takes them from the pin too, so a values change reaches prod only through a pull request. The release
# must already exist (the first install is participant-registry.sh) and is never moved to an older chart: a built chart
# must not be older than the running one, the pinned chart must be the running one or name it in upgradeFrom.
#
# Startup migrations and the db-seed hook change the database in place, and neither --atomic nor helm rollback undoes
# that (docs/prod-rollback.md). --atomic restores the previous revision's objects and images when the upgrade fails.
# An upgrade to the pinned chart needs PROD_BACKUP_REF, the reference of the database dumps taken for it. A main build
# has no such step: take the backup before the pull request into main is merged.
set -euo pipefail
source ci/deploy/prod-common.sh
work=$(mktemp -d "$PWD/.prod-deploy.XXXXXX")
trap 'rm -rf "$work"' EXIT

fetch() {  # fetch <url> <sha256> <path>
  curl -fsSL --retry 3 -o "$3" "$1"
  [ "$(sha256sum "$3" | cut -d' ' -f1)" = "$2" ] || { echo "STOP: $1 does not match its pinned sha256" >&2; exit 1; }
}

if [ -n "${BUILT_CHART_DIR:-}" ]; then
  # A main build deploys the chart it packaged: oan_chart.py reads the chart part of the pin from this archive for
  # every call below; the ATI values, the release and the cluster stay those of the committed pin.
  archives=("$BUILT_CHART_DIR"/"$chart_name"-*.tgz)
  [ "${#archives[@]}" = 1 ] && [ -f "${archives[0]}" ] ||
    { echo "STOP: $BUILT_CHART_DIR must hold exactly one $chart_name archive" >&2; exit 1; }
  export OAN_BUILT_CHART="${archives[0]}"
  # The archive must be the one this checkout's commit built.
  OAN_BUILT_SOURCE_COMMIT=$(git rev-parse --verify HEAD)
  export OAN_BUILT_SOURCE_COMMIT
elif [ "${DRY_RUN:-0}" != 1 ] && [ -z "${PROD_BACKUP_REF:-}" ]; then
  echo "STOP: set PROD_BACKUP_REF to the registry database backup taken for this deploy (docs/prod-rollback.md)" >&2
  exit 1
fi

check_cluster

echo "== chart"
chart require-deployable prod prod
version=$(chart version prod)
archive="$work/$chart_name-$version.tgz"
if [ -n "${OAN_BUILT_CHART:-}" ]; then
  cp "$OAN_BUILT_CHART" "$archive"
else
  read -r _ digest < <(python3 -c "import json; p=json.load(open('ci/deploy/oan-chart-prod.json'))['registry']; print(p['version'], p['sha256'])")
  fetch "$(chart url prod)" "$digest" "$archive"
fi
chart verify prod "$archive" | sed 's/^/   /'

echo "== values"
flags=()
n=0
while read -r url sha; do
  n=$((n + 1))
  file="$work/$n-$(basename "$url")"
  fetch "$url" "$sha" "$file"
  flags+=(-f "$file")
  echo "   $url"
done < <(chart values-files prod)
for layer in ${prod_layers[@]+"${prod_layers[@]}"}; do
  flags+=(-f "helm/environments/prod/$layer.yaml")
  echo "   helm/environments/prod/$layer.yaml"
done

echo "== running release"
helm get metadata "$release" -n "$ns" -o json > "$work/metadata.json" 2>/dev/null || : > "$work/metadata.json"
chart require-current prod "$work/metadata.json" | sed 's/^/   /'
# The release Helm is about to upgrade is prod's: deployed, in its namespace, at its web address.
helm status "$release" -n "$ns" -o json > "$work/status.json"
helm get values "$release" -n "$ns" -o yaml > "$work/running-values.yaml"
python3 ci/environments.py prod --status "$work/status.json" --values "$work/running-values.yaml" | sed 's/^/   /'
helm history "$release" -n "$ns" --max 3

echo "== prerequisites (oan-helm environments/ati/install/participant-registry.sh)"
missing=""
for s in registry-db-admin commons-keycloak master-data-db-user awe-db-user commons-services-staff-portal \
         commons-minio ecr-creds; do
  kubectl -n "$ns" get secret "$s" -o name > /dev/null 2>&1 || missing="$missing $s"
done
[ -z "$missing" ] || { echo "STOP: missing Secrets in $ns:$missing" >&2; exit 1; }
ready=$(kubectl -n db-proxy get deploy db-router -o jsonpath='{.status.readyReplicas}' 2>/dev/null || true)
[ "${ready:-0}" -ge 1 ] || { echo "STOP: the database router db-proxy/db-router is not ready" >&2; exit 1; }
echo "   Secrets present; db-router ready ($ready)"

echo "== hosts"
read -r check_url check_sha < <(chart hosts-check prod)
# hosts-check.sh reads values/domain.yaml of its parent folder, as in oan-helm environments/ati.
mkdir -p "$work/install" "$work/values"
fetch "$check_url" "$check_sha" "$work/install/hosts-check.sh"
cp "$work/1-domain.yaml" "$work/values/domain.yaml"
helm template "$release" "$archive" -n "$ns" "${flags[@]}" > "$work/render.yaml"
sh "$work/install/hosts-check.sh" < "$work/render.yaml"

if [ "${DRY_RUN:-0}" = 1 ]; then
  echo "== dry run (nothing applied)"
  helm upgrade "$release" "$archive" -n "$ns" "${flags[@]}" --dry-run=server --hide-secret \
    | awk '/^kind: /{k=$2} /^  name: /{if(k){print k, $2; k=""}}' | sort | uniq -c | sort -k2
  exit 0
fi

echo "== upgrade to $chart_name $version${PROD_BACKUP_REF:+ (backup: $PROD_BACKUP_REF)}"
helm upgrade "$release" "$archive" -n "$ns" "${flags[@]}" --atomic --wait --timeout 30m
helm history "$release" -n "$ns" --max 2
# The chart has no sanity job: show the end of the db-seed hook's log instead.
kubectl -n "$ns" logs "job/$release-db-seed" --tail=3 2>/dev/null || echo "   (no db-seed job log)"
