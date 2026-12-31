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
| Pipeline | [`ci/pipelines/dev.groovy`](../ci/pipelines/dev.groovy) | [`ci/pipelines/staging.groovy`](../ci/pipelines/staging.groovy) | operator job ([`Jenkinsfile.operator`](../Jenkinsfile.operator)) actions `prod-dry-run`, `prod-deploy` → [`ci/pipelines/prod.groovy`](../ci/pipelines/prod.groovy) |
| Namespace, release | `participant-registry`, `participant-reg` | `participant-registry`, `participant-reg` | `participant-registry`, `participant-reg` (ATI's oan-cluster) |
| Registry UI | `https://participant-registry.development.oanstaging.com` | `https://participant-registry.qa.oanstaging.com` | `https://participant-registry-oan.ati.gov.et` |
| Values | oan-helm `environments/dev/values/participant-registry.yaml` (oan-helm#437) | oan-helm `environments/staging/values/participant-registry.yaml` | oan-helm `environments/ati/values/{domain,hosts/da,da}.yaml` at the pinned commit |
| Chart installed | the chart the build packaged; a deploy by hand needs a released archive in [`oan-chart.json`](../ci/deploy/oan-chart.json), and none is pinned yet | the rc of the chart develop built from the same tree | the staging-channel rc pinned in [`oan-chart-prod.json`](../ci/deploy/oan-chart-prod.json) |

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

### Promote button

In Actions, run **Promote branch** and pick `develop to staging` or `staging to main`. It moves the target branch to the
newest commit of the source branch, without a pull request or a merge commit. It never forces.

- It refuses when a check of that commit is missing, running or red, and names it.
- It refuses when the target branch has commits that the source branch lacks, and lists them. Merge the target branch
  back into the source branch first, with a merge commit.
- With nothing to promote it says so and ends green. A new version number alone is nothing to promote.
- After `develop to staging` it raises the patch number in [`init.yaml`](../init.yaml) with one commit on `develop` and
  starts the checks for that commit that a push to `develop` starts (`PUSH_CHECKS` in `promote.yml`; add a new workflow
  there), because the New Dev build waits for them. A number that already differs from the one on `staging` stays.
  `staging to main` changes no number.
- It ends red when `staging` moved but the number could not be raised, and says so. Run it again: when `staging` has the
  same number as `develop`, it only raises the number. If there is newer content on `develop` by then, it asks for
  another run once the checks of the new commit are green.
- The move starts no GitHub workflow that runs on a push. The checks of the commit are the ones it already has.
- When all checks are green, and right before the move, it sets the commit status `promotion` on that commit. A rule on
  `staging` and `main` can require this status from GitHub Actions, and forbid force pushes and deletion. It cannot
  require the checks themselves: GitHub does not accept a check that was started by hand or by the button.
- The button uses the token of the workflow run, so no branch rule on `develop` may require a pull request or checks
  before a push.

### Production

Production is ATI's oan-cluster. Nothing reaches it on a merge: a separate operator job
([`Jenkinsfile.operator`](../Jenkinsfile.operator), [`ci/pipelines/operator.groovy`](../ci/pipelines/operator.groovy)),
on `main` only, runs it; a person starts it and the Jenkins `admin` user approves each run.

| `OPERATOR_ACTION` (on `main`) | Effect |
| --- | --- |
| `prod-dry-run` | `helm upgrade --dry-run=server` of the pinned chart with ATI's values. Changes nothing. |
| `prod-deploy` | Upgrades the release to the pinned chart, `--atomic --wait --timeout 30m`. Needs `PROD_BACKUP_REF`, the reference of the database backup taken for this deploy ([prod rollback](prod-rollback.md)). |

[`ci/deploy/oan-chart-prod.json`](../ci/deploy/oan-chart-prod.json) pins:

- the chart: an rc of oan-helm's **staging channel** (`<version>-staging.<n>`, or the `<version>-rc.<n>` line staging
  published before), so production runs only what UAT ran, from `repository/staging/` at a full commit, with its
  SHA-256, source commit and platform version;
- the values: ATI's `environments/ati` files at one oan-helm commit, each with its SHA-256, and `hosts-check.sh`
  from the same commit. A change in oan-helm reaches production only through a new pin;
- `upgradeFrom`: the versions production may be upgraded from. Staging rcs are numbered by the staging Jenkins build,
  a counter that can restart, so version order cannot tell an upgrade from a downgrade. A deploy runs only when
  production runs the pinned version or one listed here;
- the kubeconfig credential (`prod-da-kubeconfig`) and ATI's API server.

[`ci/deploy/deploy-prod.sh`](../ci/deploy/deploy-prod.sh) checks, before Helm changes anything: the kubeconfig,
the archive and values checksums, the running release against the pin, the Secrets and database router that oan-helm
`environments/ati/install/da.sh` checks, and every web address with `hosts-check.sh`. The first install on ATI stays
with `da.sh` in oan-helm. [`test/test_prod_pin.py`](../test/test_prod_pin.py) guards the pin.

To move production to a new rc: pin it (with the oan-helm commit whose ATI values match it), list the version
production runs in `upgradeFrom`, review the changes between the two source commits (and what the CHANGELOG says a
cluster needs first), and run `prod-dry-run`.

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
