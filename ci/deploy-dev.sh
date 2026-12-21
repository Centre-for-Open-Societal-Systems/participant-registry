#!/usr/bin/env bash
# Upgrade the Participant Registry release on the dev cluster with the chart this build packaged.
#
# The "Deploy to Development" stage of ci/pipelines/dev.groovy runs this on an oan-ci-deploy agent
# with the participant-registry-newdev-kubeconfig credential (DEV_KUBECONFIG_CRED_ID), against the release
# participant-reg in the namespace participant-registry. A deploy by hand is the same command:
#
#   KUBECONFIG=<kubeconfig> AWS_ACCOUNT_ID=<id> ./ci/deploy-dev.sh <12-char-commit-sha>
#
# What it does, in order:
#   1. Refuse to run unless ci/deploy/oan-chart.json is a complete, deployable pin.
#   2. Download the exact chart archive and public values from oan-helm and verify
#      their SHA-256 (ci/deploy/oan_chart.py).
#   3. Look the release up. If Helm says it does not exist ("release: not found"), this is the
#      first install, as the Livestock registry's dev deploy does it; any other answer (no access,
#      a wrong cluster) stops here. It never uninstalls, and it never touches a database itself:
#      on a first install the chart's own hooks create its databases and Keycloak clients.
#   4. Render what the upgrade would apply, then `helm upgrade --install --reset-values` with the
#      pinned public values and this build's images on top. Nothing is carried over
#      from the live release, so the release is exactly what the pin and this build say.
#   5. Wait for the application Deployments to roll out.
#   6. If the upgrade or the rollout fails: save pods, events and logs to
#      deploy-failure-<build>.txt (Jenkins archives it), then `helm rollback` to the last
#      revision that was `deployed` before this build, and fail the build (a first install has
#      none: the diagnostics are saved and the build fails, and the next build tries again). A rollback
#      restores the chart and values only; it cannot undo database changes made by a
#      db-seed or init hook, so a failure that already migrated data still needs a look.
#
# Env:
#   IMAGE_TAG        first argument: the build tag of the images, <version>-<branch>.<build>  required
#   AWS_ACCOUNT_ID   owner of the ECR registry                                           required
#   KUBECONFIG       kubeconfig for the dev cluster                                      required
#   AWS_REGION       default ap-south-1
#   (image repositories: eoan/participant-registry/<component>-<RP version>, from ci/image_names.py)
#   BUILT_CHART_DIR  folder with the archive this build packaged (Jenkins sets it); else the pinned chart
#   HELM_TIMEOUT     default 20m
#   ROLLOUT_TIMEOUT  per-Deployment rollout wait, default 420s
# Release, namespace, chart version and values come from ci/deploy/oan-chart.json only.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"

TAG="${1:-${IMAGE_TAG:-}}"
[ -n "$TAG" ] || { echo "usage: $0 <image-tag>" >&2; exit 2; }
: "${AWS_ACCOUNT_ID:?set AWS_ACCOUNT_ID}"
: "${KUBECONFIG:?set KUBECONFIG}"
AWS_REGION="${AWS_REGION:-ap-south-1}"
HELM_TIMEOUT="${HELM_TIMEOUT:-20m}"
ROLLOUT_TIMEOUT="${ROLLOUT_TIMEOUT:-420s}"
ECR_HOST="${AWS_ACCOUNT_ID}.dkr.ecr.${AWS_REGION}.amazonaws.com"
# ci/image_names.py, resolved before anything is changed: a failed lookup stops here.
declare -A IMAGE
for component in staff-api partner-api celery db-seed staff-ui sanity-tests; do
  IMAGE[$component]="${ECR_HOST}/$(python3 ci/image_names.py repository "$component")"
done

say() { echo "=== $* ==="; }

python3 ci/deploy/oan_chart.py require-deployable registry dev
HELM_RELEASE="$(python3 ci/deploy/oan_chart.py release registry)"
HELM_NAMESPACE="$(python3 ci/deploy/oan_chart.py namespace registry)"
NS=(-n "$HELM_NAMESPACE")

WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

say "Verified central chart"
# A develop build installs the chart it packaged; a deploy by hand uses the pinned archive.
if [ -n "${BUILT_CHART_DIR:-}" ]; then
  CHART_ARCHIVE="$(ls "$BUILT_CHART_DIR"/*.tgz)"
else
  CHART_ARCHIVE="$(python3 ci/deploy/oan_chart.py fetch registry "$WORK/chart")"
fi
CENTRAL_VALUES="$(python3 ci/deploy/oan_chart.py values registry "$WORK/public-values.yaml")"
echo "chart:     $(basename "$CHART_ARCHIVE") (platform $(python3 ci/deploy/oan_chart.py platform registry))"
echo "release:   ${HELM_RELEASE}"
echo "namespace: ${HELM_NAMESPACE}"
echo "images:    ${ECR_HOST}/$(python3 ci/image_names.py repository staff-api) (and the other components):${TAG}"

say "Release check"
# Only Helm's own "release: not found" means a first install. Anything else (the account
# cannot read the namespace, a wrong cluster) stops here, before anything is changed.
FIRST_INSTALL=""
if ! helm status "$HELM_RELEASE" "${NS[@]}" -o json > "$WORK/status.json" 2> "$WORK/status.err"; then
  if ! grep -q "release: not found" "$WORK/status.err"; then
    echo "ERROR: could not read release ${HELM_RELEASE} in namespace ${HELM_NAMESPACE}:" >&2
    tail -3 "$WORK/status.err" >&2
    exit 1
  fi
  FIRST_INSTALL=1
  echo "No release ${HELM_RELEASE} in ${HELM_NAMESPACE} yet: this build installs it."
  : > "$WORK/status.json"
fi
STATUS="$(sed -n 's/.*"status":"\([a-z-]*\)".*/\1/p' "$WORK/status.json" | head -1)"
if [ -n "$FIRST_INSTALL" ]; then echo "status:    not installed"; else echo "status:    ${STATUS:-unknown}"; fi
case "$STATUS" in
  pending-*)
    echo "ERROR: release ${HELM_RELEASE} is '${STATUS}' from an interrupted deploy." >&2
    echo "  Inspect: helm -n ${HELM_NAMESPACE} history ${HELM_RELEASE}" >&2
    exit 1 ;;
esac

# The pinned public values leave the images and the enabled flags out on purpose:
# this build owns them. Every workload this build produces is switched on here.
cat > "$WORK/ci-values.yaml" <<EOF2
registry:
  staffApi:
    enabled: true
    image: {repository: '${IMAGE[staff-api]}', tag: '${TAG}'}
  partnerApi:
    enabled: true
    image: {repository: '${IMAGE[partner-api]}', tag: '${TAG}'}
  celeryWorker:
    enabled: true
    image: {repository: '${IMAGE[celery]}', tag: '${TAG}'}
    # Partner setup and the staff accounts (partner_setup.py, keycloak_users.py) stay off until the
    # service accounts and the partner realm client exist (docs/partner-setup.md, docs/keycloak-users.md).
  celeryBeat:
    enabled: true
    image: {repository: '${IMAGE[celery]}', tag: '${TAG}'}
  staffUi:
    enabled: true
    image: {repository: '${IMAGE[staff-ui]}', tag: '${TAG}'}
  dbSeed:
    enabled: true
    image: {repository: '${IMAGE[db-seed]}', tag: '${TAG}'}
  sanity:
    enabled: false  # until the register's own sanity overlay exists (docker/sanity-tests)
    image: {repository: '${IMAGE[sanity-tests]}', tag: '${TAG}'}
EOF2
VALUES=(-f "$CENTRAL_VALUES" -f "$WORK/ci-values.yaml")

say "Render"
# A chart or values mistake fails here, before anything is changed. The rendered
# manifests are kept for the build's artifacts.
helm template "$HELM_RELEASE" "$CHART_ARCHIVE" "${NS[@]}" "${VALUES[@]}" > "$WORK/rendered.yaml"
echo "rendered $(wc -l < "$WORK/rendered.yaml") lines of manifests"
cp "$WORK/rendered.yaml" "dev-rendered-${BUILD_NUMBER:-manual}.yaml"
if [ -z "$FIRST_INSTALL" ]; then
  helm get values "$HELM_RELEASE" "${NS[@]}" -a -o yaml > "dev-values-before-${BUILD_NUMBER:-manual}.yaml"
fi

# Revision to go back to: the last one Helm recorded as `deployed` before this build. A first install has no
# history (helm history fails, which set -e and pipefail would turn into a silent exit), so there is none.
PREV=""
[ -n "$FIRST_INSTALL" ] || PREV="$(helm history "$HELM_RELEASE" "${NS[@]}" -o json 2>/dev/null | python3 -c '
import json, sys
try:
    rows = json.load(sys.stdin)
except ValueError:
    rows = []
done = [r["revision"] for r in rows if r.get("status") == "deployed"]
print(done[-1] if done else "")
')"
if [ -n "$PREV" ]; then echo "rollback target: revision ${PREV}"; else echo "rollback target: none (no deployed revision found)"; fi

# Save what an operator needs, then put the release back and fail the build.
fail_and_rollback() {
  local why="$1" report="deploy-failure-${BUILD_NUMBER:-manual}.txt"
  say "FAILED: ${why}" >&2
  {
    echo "== failure: ${why}"
    echo "== helm history"; helm history "$HELM_RELEASE" "${NS[@]}" --max 6 || true
    echo "== pods"; kubectl get pods "${NS[@]}" -l "app.kubernetes.io/instance=${HELM_RELEASE}" -o wide || true
    echo "== pods not Running/Succeeded"; kubectl get pods "${NS[@]}" --field-selector=status.phase!=Running,status.phase!=Succeeded || true
    echo "== warning events"; kubectl get events "${NS[@]}" --field-selector type=Warning --sort-by=.lastTimestamp | tail -40 || true
    for D in staff-portal-api staff-portal-ui partner-api; do
      echo "== logs ${HELM_RELEASE}-${D}"
      kubectl logs "deploy/${HELM_RELEASE}-${D}" "${NS[@]}" --all-containers --prefix --tail=60 2>&1 || true
    done
    echo "== jobs"; kubectl get jobs "${NS[@]}" || true
  } > "$report" 2>&1 || true
  echo "diagnostics saved to ${report}" >&2
  if [ -n "$PREV" ]; then
    say "rolling back ${HELM_RELEASE} to revision ${PREV}" >&2
    if helm rollback "$HELM_RELEASE" "$PREV" "${NS[@]}" --wait --timeout "$HELM_TIMEOUT"; then
      say "rolled back to revision ${PREV}; the previous release is running again" >&2
    else
      say "ROLLBACK FAILED: the release needs attention: helm -n ${HELM_NAMESPACE} history ${HELM_RELEASE}" >&2
    fi
  elif [ -n "$FIRST_INSTALL" ]; then
    say "first install failed: nothing to roll back to; the next build tries the install again" >&2
  else
    say "no earlier deployed revision to roll back to" >&2
  fi
  exit 1
}

say "helm upgrade --install started $(date -u +%H:%M:%S) UTC (timeout ${HELM_TIMEOUT})"
# --install: a missing release is installed (the release check above allowed it only for
# Helm's "release: not found"). No --atomic: on failure fail_and_rollback saves diagnostics
# first, then rolls back, so the evidence is kept (a plain --atomic would delete it with the pods).
if ! helm upgrade --install "$HELM_RELEASE" "$CHART_ARCHIVE" "${NS[@]}" \
      --reset-values "${VALUES[@]}" --cleanup-on-fail --timeout "$HELM_TIMEOUT"; then
  fail_and_rollback "helm upgrade did not complete"
fi
say "helm upgrade finished $(date -u +%H:%M:%S) UTC"

say "Rollout"
for D in staff-portal-api staff-portal-ui partner-api; do
  if ! kubectl rollout status "deployment/${HELM_RELEASE}-${D}" "${NS[@]}" --timeout="$ROLLOUT_TIMEOUT"; then
    fail_and_rollback "${HELM_RELEASE}-${D} did not roll out within ${ROLLOUT_TIMEOUT}"
  fi
done

say "Deployed ${TAG} to ${HELM_NAMESPACE}"
kubectl get deploy "${NS[@]}" -o custom-columns=NAME:.metadata.name,READY:.status.readyReplicas,IMAGE:.spec.template.spec.containers[0].image \
  | grep -E "^NAME|^${HELM_RELEASE}-" || true
