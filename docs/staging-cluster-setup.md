# Participant Registry on staging: one-time cluster setup

This needs cluster-admin on the staging cluster, and admin access to Jenkins and the staging Keycloak. It is done once,
before the first install. The steps follow the New Dev setup, with an account of our own for Jenkins.

Steps 1 to 4 and 6 touch only the namespace `participant-registry`. Step 5 re-applies two files that also cover the other
registries, whose entries are unchanged.

Run everything in one terminal on the staging server, starting with:

```bash
K="sudo /var/lib/rancher/rke2/bin/kubectl --kubeconfig /etc/rancher/rke2/rke2.yaml"
```

## 1. Create the namespace

```bash
$K create namespace participant-registry
```

## 2. Apply the CI account

Get the file `k8s/participant-registry-staging-rbac.yaml` from
https://github.com/nirmalnr/participant-registry/blob/ci-values/k8s/participant-registry-staging-rbac.yaml, then:

```bash
$K apply -f participant-registry-staging-rbac.yaml
```

It creates, in namespace `participant-registry` only: ServiceAccount, Role and RoleBinding `participant-registry-ci`,
and the token Secret `participant-registry-ci-token`. It can't touch other namespaces, nodes, ClusterRoles or CRDs.

## 3. Make a kubeconfig for that account

```bash
umask 077
NS=participant-registry
TOKEN=$($K -n $NS get secret participant-registry-ci-token -o jsonpath='{.data.token}' | base64 -d)
CA=$($K -n $NS get secret participant-registry-ci-token -o jsonpath='{.data.ca\.crt}')
SERVER=https://10.0.1.212:6443    # the address the staging Commons kubeconfig uses

cat > participant-registry-staging-kubeconfig.yaml <<EOF
apiVersion: v1
kind: Config
clusters:
- name: staging
  cluster: {server: $SERVER, certificate-authority-data: $CA}
users:
- name: participant-registry-ci
  user: {token: $TOKEN}
contexts:
- name: participant-registry-ci
  context: {cluster: staging, user: participant-registry-ci, namespace: $NS}
current-context: participant-registry-ci
EOF
unset TOKEN
```

Check it works, and that it can't do anything outside the namespace:

```bash
KC="sudo /var/lib/rancher/rke2/bin/kubectl"
$KC --kubeconfig participant-registry-staging-kubeconfig.yaml -n participant-registry get pods    # works (empty)
$KC --kubeconfig participant-registry-staging-kubeconfig.yaml -n da-registry get pods             # Forbidden
```

## 4. Save it in Jenkins

In Jenkins → Manage Jenkins → Credentials, add a credential of kind **Secret file**:

- ID: `participant-registry-staging-kubeconfig` (exactly this; the pipeline looks it up by this ID)
- File: `participant-registry-staging-kubeconfig.yaml`

Then delete the local file. It holds the token.

## 5. Apply two access files from oan-helm

Get these from `environments/staging/rbac/` on the `main` branch of oan-helm
(https://github.com/Centre-for-Open-Societal-Systems/oan-helm/tree/main/environments/staging/rbac), then:

```bash
$K apply -f object-store-credentials-rbac.yaml
$K apply -f commons-postgres-superuser-copies-rbac.yaml
```

They will let Commons update two of the Secrets copied in step 6 when they change. `registry-deployer-rbac.yaml` in the
same folder is not needed: it is for the shared account of the other registries.

## 6. Copy the shared Commons Secrets into the namespace

The registry reads these seven Secrets but doesn't create them. Copy them from `da-registry`:

```bash
for s in commons-postgresql commons-keycloak commons-minio commons-novu master-data commons-services-staff-portal awe-db-user; do
  $K -n da-registry get secret "$s" -o json \
    | jq 'del(.metadata.namespace,.metadata.uid,.metadata.resourceVersion,.metadata.creationTimestamp,.metadata.ownerReferences,.metadata.managedFields,.metadata.annotations["kubectl.kubernetes.io/last-applied-configuration"])' \
    | $K -n participant-registry apply -f -
done
```

If one is missing in `da-registry`, let Nirmal know which. Don't create it by hand.

## 7. Set the email settings of Keycloak realm `partner`

New bank users set their password through a link that Keycloak emails them. In the staging Keycloak
(https://keycloak.qa.oanstaging.com), open realm `partner` → Realm settings → Email, fill in the mail server and the
"From" address, save, and use "Test connection".

The install works without this, but bank users can't get their password email until it is done.

## 8. Check the Secrets

```bash
$K -n participant-registry get secrets    # the seven of step 6, and participant-registry-ci-token
```

## When it's done

Let Nirmal know. Nothing is installed until the registry's `staging` branch is created.

After the install, the app will be at https://participant-registry.qa.oanstaging.com (staff portal:
https://staff-participant-registry.qa.oanstaging.com). Those hosts come from oan-helm
`environments/staging/values/participant-registry.yaml` (oan-helm#464).
