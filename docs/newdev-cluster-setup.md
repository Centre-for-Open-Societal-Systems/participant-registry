# Participant Registry on New Dev: one-time cluster setup

This needs cluster-admin on the New Dev cluster (the one DA, Livestock and Farmer dev run on) and admin access to Jenkins.
It is done once. After it, every `develop` build of `participant-registry` deploys by itself: the first build installs
the Helm release `participant-reg`, and later builds upgrade it.

Nothing here touches another namespace. The steps follow what was done for da-registry.

## 1. Create the namespace

```bash
sudo -E /var/lib/rancher/rke2/bin/kubectl create namespace participant-registry
```

## 2. Apply the CI account

Get the file `k8s/participant-registry-newdev-rbac.yaml` from
https://github.com/nirmalnr/participant-registry/blob/ci-values/k8s/participant-registry-newdev-rbac.yaml
(it is DA's `da-registry-newdev-rbac.yaml` with the names changed), then:

```bash
sudo -E /var/lib/rancher/rke2/bin/kubectl apply -f participant-registry-newdev-rbac.yaml
```

It creates, in namespace `participant-registry` only: ServiceAccount, Role and RoleBinding `participant-registry-ci`,
and the token Secret `participant-registry-ci-token`. It can't touch other namespaces, nodes, ClusterRoles or CRDs.

## 3. Make a kubeconfig for that account

```bash
K="sudo -E /var/lib/rancher/rke2/bin/kubectl"
NS=participant-registry
TOKEN=$($K -n $NS get secret participant-registry-ci-token -o jsonpath='{.data.token}' | base64 -d)
CA=$($K -n $NS get secret participant-registry-ci-token -o jsonpath='{.data.ca\.crt}')
# Use the API server address Jenkins already uses for da-registry-newdev-kubeconfig.
SERVER=https://<new-dev-api-server>:6443

cat > participant-registry-newdev-kubeconfig.yaml <<EOF
apiVersion: v1
kind: Config
clusters:
- name: newdev
  cluster: {server: $SERVER, certificate-authority-data: $CA}
users:
- name: participant-registry-ci
  user: {token: $TOKEN}
contexts:
- name: participant-registry-ci
  context: {cluster: newdev, user: participant-registry-ci, namespace: $NS}
current-context: participant-registry-ci
EOF
```

Check it works, and that it can't do anything outside the namespace:

```bash
kubectl --kubeconfig participant-registry-newdev-kubeconfig.yaml -n participant-registry get pods      # works (empty)
kubectl --kubeconfig participant-registry-newdev-kubeconfig.yaml -n da-registry get pods               # Forbidden
```

## 4. Save it in Jenkins

In Jenkins → Manage Jenkins → Credentials, add a credential of kind **Secret file**:

- ID: `participant-registry-newdev-kubeconfig` (exactly this; the pipeline looks it up by this ID)
- File: `participant-registry-newdev-kubeconfig.yaml`

Then delete the local file. It holds the token.

## 5. Copy the shared Commons Secrets into the namespace

The chart reads these Secrets but doesn't create them. DA reads the same ones, so copy them from `da-registry`:

```bash
K="sudo -E /var/lib/rancher/rke2/bin/kubectl"
for s in commons-postgresql commons-keycloak commons-minio master-data commons-services-staff-portal commons-novu; do
  $K -n da-registry get secret "$s" -o json \
    | jq 'del(.metadata.namespace,.metadata.uid,.metadata.resourceVersion,.metadata.creationTimestamp,.metadata.ownerReferences,.metadata.managedFields,.metadata.annotations["kubectl.kubernetes.io/last-applied-configuration"])' \
    | $K -n participant-registry apply -f -
done
```

If `da-registry` has other Secrets that come from Commons and not from its own Helm release (an image pull Secret, for
example), copy them the same way. Don't copy the release's own ones (`da-registry`, `da-registry-*`): the chart makes
its own (`participant-reg`, `participant-reg-*`).

```bash
sudo -E /var/lib/rancher/rke2/bin/kubectl -n da-registry get secrets        # to compare
sudo -E /var/lib/rancher/rke2/bin/kubectl -n participant-registry get secrets
```

## When it's done

Let Nirmal know. Steps 1 to 5 are all that's needed before the first `develop` build. Nothing is deployed until then.

The app will be at https://participant-registry.development.oanstaging.com (staff portal:
https://staff-participant-registry.development.oanstaging.com). Those hosts come from oan-helm
`environments/dev/values/participant-registry.yaml` (oan-helm#437).
