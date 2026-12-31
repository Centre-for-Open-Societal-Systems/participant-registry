# Shared by ci/deploy/deploy-prod.sh and ci/deploy/rollback-prod.sh: the prod release (ATI's oan-cluster,
# helm/environments/prod/delivery.yaml), helm and kubectl from pinned images (the Jenkins controller has neither) and
# the check that the bound kubeconfig points at prod and nothing else.
: "${KUBECONFIG:?bind the prod kubeconfig (Jenkins credential prod-participant-kubeconfig)}"
ns=participant-registry release=participant-reg chart_name=openg2p-participant-registry
# This repository's prod value layers, helm/environments/prod/<name>.yaml, applied in this order after oan-helm's ATI
# values, as the Farmer registry's are. None yet: every prod value is in oan-helm's
# environments/ati/values/participant-registry.yaml.
prod_layers=()
HELM_IMAGE=${HELM_IMAGE:-alpine/helm:3.19.0}
KUBECTL_IMAGE=${KUBECTL_IMAGE:-registry.k8s.io/kubectl:v1.31.4}

# Both run with the kubeconfig read-only.
helm() {
  docker run --rm --network host -u "$(id -u):$(id -g)" -e HOME=/tmp -e KUBECONFIG=/kubeconfig \
    -v "$KUBECONFIG:/kubeconfig:ro" -v "$PWD:$PWD" -w "$PWD" "$HELM_IMAGE" "$@"
}
kubectl() {
  docker run --rm --network host -u "$(id -u):$(id -g)" -e HOME=/tmp -e KUBECONFIG=/kubeconfig \
    -v "$KUBECONFIG:/kubeconfig:ro" "$KUBECTL_IMAGE" "$@"
}
chart() { python3 ci/deploy/oan_chart.py "$@"; }

check_cluster() {
  echo "== cluster"
  python3 ci/environments.py prod --kubeconfig "$KUBECONFIG" \
    --credential "${KUBECONFIG_CREDENTIAL:-prod-participant-kubeconfig}" | sed 's/^/   /'
}
