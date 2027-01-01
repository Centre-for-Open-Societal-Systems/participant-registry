# Deployment

How the Participant Registry reaches each environment, and where the detailed procedures are. Each change goes through
Jenkins. Never run `helm` or `psql` against an environment by hand.

## What is deployed

| Release | Namespace | What it is |
| --- | --- | --- |
| `participant-registry` | `participant-registry` | The chart `helm/openg2p-participant-registry`, which wraps the OpenG2P `openg2p-registry` chart at the platform version in its `appVersion`. It runs the six platform images built here: staff-api, staff-ui, partner-api, celery (worker and beat), db-seed and sanity-tests. It also carries the sample-approver password hook. |

The registry builds no connector and no dashboard images ([`ci/image_names.py`](../ci/image_names.py)). The chart still has
`dashboardApi` and `dashboardUi` templates, off by default. Image names follow `ci/image_names.py`. The shared Commons
services (Keycloak, AWE, Master Data, MinIO, PostgreSQL) are separate releases with their own delivery.

On install and on every upgrade, the post-install hooks replay the seed (`meta_data/`, `awe_meta_data/`) and, when
they are on, run the sanity smoke tests (`test/sanity`). The seed is written to be
replayed: every INSERT has ON CONFLICT (`test/test_seed_on_conflict.py`).

## Environments

| | Dev (New Dev) | Staging | Production |
| --- | --- | --- | --- |
| Source branch | `develop` | `staging` | `main` |
| Pipeline | [`ci/pipelines/dev.groovy`](../ci/pipelines/dev.groovy) | [`ci/pipelines/staging.groovy`](../ci/pipelines/staging.groovy) | [`ci/pipelines/main.groovy`](../ci/pipelines/main.groovy); operator actions `prod-dry-run`, `prod-deploy`, `prod-rollback` ([`ci/pipelines/prod.groovy`](../ci/pipelines/prod.groovy)) as fallback |
| Namespace, release | `participant-registry`, `participant-reg` | `participant-registry`, `participant-reg` | `participant-registry`, `participant-reg` (ATI's oan-cluster) |
| Registry UI | `https://participant-registry.development.oanstaging.com` | `https://participant-registry.qa.oanstaging.com` | `https://participant-registry-oan.ati.gov.et` |
| Values | oan-helm `environments/dev/values/participant-registry.yaml` (oan-helm#437) | oan-helm `environments/staging/values/participant-registry.yaml` | oan-helm `environments/ati/values/{domain,hosts/participant-registry,participant-registry}.yaml` at the pinned commit |
| Chart installed | the chart the build packaged; a deploy by hand needs a released archive in [`oan-chart.json`](../ci/deploy/oan-chart.json), and none is pinned yet | the rc of the chart develop built from the same tree | the chart the main build packaged (`<version>-main.<n>`); the chart pinned in [`oan-chart-prod.json`](../ci/deploy/oan-chart-prod.json) for operator actions |

### Dev

A develop build checks the chart pin, runs `ci/validate.sh`, builds and pushes the images, waits for every GitHub
check of the commit to be green, packages the chart with the images
([`ci/deploy/package-chart.sh`](../ci/deploy/package-chart.sh)) and upgrades the release with that chart
([`ci/deploy-dev.sh`](../ci/deploy-dev.sh)). It then publishes the chart to oan-helm `repository/develop/`
([`ci/deploy/publish-chart.sh`](../ci/deploy/publish-chart.sh)). Other branches and pull requests build and push the
images and stop there. The details, and a deploy by hand from the pin, are in [`ci/deploy/README.md`](../ci/deploy/README.md).

`ci/deploy-dev.sh` runs `helm upgrade --install`, as the Livestock registry's dev deploy does: the first `develop`
build installs the release, every later one upgrades it. Only Helm's "release: not found" installs; any other error
reading the release stops the build. It never uninstalls, and never touches a database itself: on the first install
the chart's own hooks create the databases and Keycloak clients. Before that first build, a cluster administrator
creates the namespace, applies the CI account (below) and puts the shared Commons Secrets the chart reads in the
namespace (`commons-postgresql`, `commons-keycloak`, `commons-minio`, `master-data`, `commons-services-staff-portal`,
`commons-novu`). It switches on every workload the build produces except the sanity hooks, off until the registry's
own versions exist; partner setup and the staff accounts are switched on by the pinned values. Jenkins reaches the cluster as the ServiceAccount `participant-registry-ci`, which
can act in namespace `participant-registry` only ([`k8s/participant-registry-newdev-rbac.yaml`](../k8s/participant-registry-newdev-rbac.yaml)).

The registry has no operator pipeline: there is no publish-only or fresh-install job. `scripts/uninstall-registry.sh` removes a
release and its databases by hand; it is not run by any pipeline.

### Staging

A merge into `staging` from `develop` builds nothing. After the green-checks gate, it promotes the chart develop built
from the same tree: the same image digests under an rc version, deployed with oan-helm `scripts/ci/deliver_staging.sh`
and the staging values (`participant-registry.yaml`). If develop never built the tree, the build fails, so staging only runs
what New Dev ran first.

### Production

Production is ATI's oan-cluster, release `participant-reg` in namespace `participant-registry`
([`helm/environments/prod/delivery.yaml`](../helm/environments/prod/delivery.yaml)). It is delivered as the Farmer
registry's production is, with the same folders: a contract and value layers per environment under
`helm/environments/`, the image build under `ci/build/`, the deploy scripts under `ci/deploy/`.

A push to `main` (an approved merge of `staging`) runs [`ci/pipelines/main.groovy`](../ci/pipelines/main.groovy):
validate, wait for every GitHub check of the commit, build the images from `main`'s tree as `<version>-main.<n>` and
push them to ECR ([`ci/build/images.sh`](../ci/build/images.sh), the steps of the develop build), package the chart
with them, then on the Jenkins controller, the only host ATI allows, run
[`ci/deploy/deploy-prod.sh`](../ci/deploy/deploy-prod.sh) with `BUILT_CHART_DIR`: a server dry run, then
`helm upgrade --atomic`. Last, the same archive is published to oan-helm `repository/main/`; a failed publish marks
the build unstable, since production already runs it. There is no approval step: the approved pull request into `main`
is the approval. **Take the database backup before that pull request is merged** ([prod rollback](prod-rollback.md)):
the merge deploys, and the db-seed hook changes the database in place.

The operator job ([`Jenkinsfile.operator`](../Jenkinsfile.operator),
[`ci/pipelines/operator.groovy`](../ci/pipelines/operator.groovy)) stays on `main` for the chart pinned in
`oan-chart-prod.json`: a person starts it and the Jenkins `admin` user approves each run.

| `OPERATOR_ACTION` (on `main`) | Effect |
| --- | --- |
| `prod-dry-run` | `helm upgrade --dry-run=server` of the pinned chart with ATI's values. Changes nothing. |
| `prod-deploy` | Upgrades the release to the pinned chart, `--atomic --wait --timeout 30m`. Needs `PROD_BACKUP_REF`, the reference of the database backup taken for this deploy ([prod rollback](prod-rollback.md)). |
| `prod-rollback` | `helm rollback` to the newest earlier revision that ran (failed revisions skipped), with [`ci/deploy/rollback-prod.sh`](../ci/deploy/rollback-prod.sh). The database is not restored. |

[`ci/deploy/oan-chart-prod.json`](../ci/deploy/oan-chart-prod.json) fixes what the operator actions install; a main
build takes everything but the chart from it:

- the chart: a staging build (`<version>-staging.<n>`, oan-helm `repository/staging/`: what the first install runs)
  or a main build that was deployed before (`<version>-main.<n>`, `repository/main/`), at a full commit, with its
  SHA-256, source commit and platform version. A develop build is refused;
- the values: ATI's `environments/ati` files at one oan-helm commit, each with its SHA-256, and `hosts-check.sh`
  from the same commit. A change in oan-helm reaches production only through a new pin, for a main build too. After
  them come this repository's prod layers, `helm/environments/prod/<name>.yaml` in the order
  [`ci/deploy/prod-common.sh`](../ci/deploy/prod-common.sh) lists them; there are none yet;
- `upgradeFrom`: the versions the pinned chart may replace. A staging build is numbered by a Jenkins build counter
  that can restart, so for the pinned chart version order cannot tell an upgrade from a downgrade: the operator's
  deploy runs only when production runs the pinned version or one listed here.

Where production is, is not in the pin but in the contract `helm/environments/prod/delivery.yaml`: the namespace and
release, the Jenkins credential (`prod-participant-kubeconfig`), ATI's API server, the registry's web address and its
databases. [`ci/environments.py`](../ci/environments.py) holds the same facts and refuses a contract that differs, so
moving production takes a reviewed change in both. Dev and staging have such a contract too
(`helm/environments/dev/`, `helm/environments/staging/`); their pipelines do not read it yet.

[`ci/deploy/deploy-prod.sh`](../ci/deploy/deploy-prod.sh) checks, before Helm changes anything: that the kubeconfig
is prod's and reaches only prod, the archive (a built one must be a main build of this commit, on this checkout's
platform), the values checksums, that the running release is prod's (deployed, in its namespace, at its web address)
and not newer than the chart, the Secrets and database router that oan-helm
`environments/ati/install/participant-registry.sh` checks, and every web address with `hosts-check.sh`. It never installs a missing release: the first install on ATI
stays with `participant-registry.sh` in oan-helm (its steps: oan-helm `environments/ati/PARTICIPANT-REGISTRY.md`).
[`test/test_prod_deploy.py`](../test/test_prod_deploy.py) runs both scripts with stand-ins for Helm and kubectl;
[`test/test_prod_pin.py`](../test/test_prod_pin.py) guards the pin and
[`test/test_environment_boundaries.py`](../test/test_environment_boundaries.py) the contracts.

A main build refuses a chart older than the one production runs (`oan_chart.py require-current`). Versions sort as
SemVer, so at the same release `0.1.1-main.3` is older than `0.1.1-staging.2`: `main` must carry a higher `init.yaml`
version than the staging build production was installed from. The release bump of each staging promotion
([promotion version](../ci/release/README.md)) keeps `main` ahead.

While `values.commit` in the pin is all zeros, the pin is a placeholder and every production action, a main build's
deploy included, stops with "still a placeholder": set it to the oan-helm commit that has ATI's values for this
registry.

To release: promote the change through `develop` and `staging`, take the backup, then merge `staging` into `main` by
pull request. A change to the ATI values is a pull request that moves the `values` pin in `oan-chart-prod.json`.

## Gates before a deploy

- Every GitHub check of the commit is green ([`ci/deploy/require-green-checks.sh`](../ci/deploy/require-green-checks.sh)),
  for both dev and staging. This includes `ci/validate.sh`, the extension tests and the chart lint and render
  ([ci/README.md](../ci/README.md)).
- The chart pin is checked on every build (`test/test_oan_chart.py`). A deploy by hand installs only the chart archive
  and values pinned in `oan-chart.json`, checked by SHA-256 (`ci/deploy/oan_chart.py`).
- The public values must list the object store host in the staff UI's image CSP, or reading them fails
  ([`ci/deploy/README.md`](../ci/deploy/README.md)).

## Rollback and recovery

- Dev: if the upgrade fails or one of the three application Deployments does not roll out, `ci/deploy-dev.sh` saves
  `deploy-failure-<build>.txt` (history, pods, events, logs, jobs; Jenkins archives it), rolls Helm back to the last
  `deployed` revision and fails the build. It does not use `--atomic`, so the evidence is kept. A release left
  `pending-*` by an interrupted run stops the deploy before anything changes.
- Staging: if the upgrade fails on a release that had a deployed revision, `deliver_staging.sh` rolls Helm back to
  it.
- A Helm rollback restores the chart and values, not data that hooks or users wrote. Data is restored only from a
  backup, and no pipeline takes one yet.
- Production: `prod-deploy` is `--atomic`, so a failed upgrade returns to the previous revision's objects and images.
  Startup migrations and the db-seed hook are not undone. See [prod rollback](prod-rollback.md).
