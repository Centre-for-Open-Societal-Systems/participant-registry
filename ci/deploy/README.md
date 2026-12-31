# Pinned central chart for the dev deploy

The Participant Registry deploys the chart `openg2p-participant-registry` and its public dev values from
oan-helm, both pinned to one immutable oan-helm commit in `oan-chart.json` and verified by
SHA-256 before Helm sees them. There is no local chart source, no dependency update, no
moving branch URL and no `--reuse-values`.

`oan-chart.json` (role `registry`) records:

| Field | Meaning |
|---|---|
| `repository` | `https://raw.githubusercontent.com/Centre-for-Open-Societal-Systems/oan-helm/<release commit>/repository/` |
| `name`, `version` | chart `openg2p-participant-registry` and its release version |
| `sha256` | SHA-256 of the chart archive `openg2p-participant-registry-<version>.tgz` |
| | No participant-registry archive is in oan-helm's `repository/` yet, so `version` is `0.0.0` and `sha256` all zeros: a develop build installs the chart it packaged and takes only the values from the pin, and a deploy by hand stops with "still a placeholder" until a released archive is pinned |
| `values.path`, `values.sha256`, `values.url` | public values `environments/dev/values/participant-registry.yaml` at the same commit, its SHA-256 and its URL (the URL must be the file at the `repository` commit) |
| `release`, `namespace` | the existing release `participant-reg` in namespace `participant-registry` |
| `platformVersion` | registry-platform version of the chart's `openg2p-registry` dependency; must equal the images' `RP_VERSION` |

## Production pin

`oan-chart-prod.json` pins production (ATI's oan-cluster, release `participant-reg`, namespace `participant-registry`):
a chart of oan-helm's `repository/staging/` (a staging build) or `repository/main/` (a main build) at a full commit
with its SHA-256, ATI's values
(`environments/ati/values/{domain,hosts/participant-registry,participant-registry}.yaml`) and `install/hosts-check.sh` at one oan-helm commit with their
SHA-256, and the versions the pinned chart may replace (`upgradeFrom`). The cluster and its Jenkins credential are in the
contract `helm/environments/prod/delivery.yaml` (`ci/environments.py`), as in the Farmer registry.
A push to `main` deploys the chart it built (`BUILT_CHART_DIR`) and takes everything but the chart from this pin; the
operator actions `prod-dry-run` and `prod-deploy` on `main` install the pinned chart. Both run `deploy-prod.sh`; see
[deployment](../../docs/deployment.md#production) and [prod rollback](../../docs/prod-rollback.md).

Read-only checks: `python3 ci/deploy/oan_chart.py values-files prod`, `python3 ci/deploy/oan_chart.py url prod`.
Unit checks: `python3 -m pytest -q test/test_prod_pin.py`.

## Moving the pin to a new oan-helm release

A develop build no longer installs the pinned chart: see "Chart delivery" below. The pin is the fallback for a deploy by hand, and
its public values are still what every deploy uses. Move it with `ci/deploy/bump_pin.py`.

**By hand:** `python3 ci/deploy/bump_pin.py <40-hex oan-helm commit>` does steps 2 to 5 below (it also reads the
chart version from `releases/current.yaml` at that commit, or take `--version`). It cross-checks the archive against
`repository/SHA256SUMS` at that commit and prints old -> new; add `--write` to update `oan-chart.json`, then run
step 6 and open the pull request. With `--write` it also moves the expected version in `test/test_oan_chart.py` and, when
the platform version changes, `RP_VERSION` in the Jenkinsfile and the Dockerfiles. A build never moves the pin.

1. Merge the oan-helm change; its release workflow publishes the chart and commits it to
   `repository/` on `main`. Note a commit on `main` that contains the archive and the
   `repository/index.yaml` entry for the version, and the public values you want (the values
   file changes in its own PRs, so the commit that published the archive may have older values).
2. `repository` and `values.url`: replace the 40-hex commit with that commit. They must name the same commit.
3. `version`: the released chart version.
4. `sha256`: `sha256sum openg2p-participant-registry-<version>.tgz` of the archive at that commit.
5. `values.sha256`: `sha256sum environments/dev/values/participant-registry.yaml` at that commit.
6. Run `python3 -m unittest discover -s test -p test_oan_chart.py` and
   `python3 ci/deploy/oan_chart.py prefetch registry`, which downloads and verifies both files.

While the commit is all zeros, every operation fails with "still a placeholder", so a deploy cannot start from an
unfinished pin. While only the archive's version and SHA-256 are placeholders, the values still verify and a develop build
deploys; fetching the archive (a deploy by hand, `prefetch`, prod) fails the same way.

**Object store and image CSP.** The public values name the Commons object store (`global.minioHost`, `minioSecure`; the credentials
come from the `commons-minio` secret, the platform chart's default) and set the staff UI's `registry.staffUi.envVars.CSP_SRC_IMG`
themselves. Reading the values (`oan_chart.py values` and `prefetch`, so every deploy) fails with "Deployment blocked" when that CSP
is missing or does not list `https://<minioHost>`: the staff portal shows photos and documents through links signed for that host,
and a host the CSP leaves out is blocked by the browser without any error on the server. Nothing about the object store is set in
`ci/deploy-dev.sh`.

## Deploy

`ci/deploy-dev.sh <12-char-commit>` (run by the Jenkinsfile's "Deploy to Development" stage on
every `develop` build) downloads and verifies the archive and values, looks the release up (Helm's
"release: not found" means the first install; any other error stops), renders the manifests, and runs
`helm upgrade --install --reset-values` with the pinned
values and this build's seven images (`staff-api`, `partner-api`, `celery` for worker and beat,
`staff-ui`, `db-seed`, `sanity-tests`, each with `enabled: true`) on top. It never uninstalls and never touches a
database itself; on a first install the chart's hooks create the databases and Keycloak clients.

Read-only verification: `python3 ci/deploy/oan_chart.py fetch registry <directory>` and
`python3 ci/deploy/oan_chart.py values registry <public-values.yaml>`.

The deploy node needs `python3`; PyYAML is vendored under `ci/deploy/vendor` (version in
`requirements.txt`) for an agent without it. Archives and values can be pre-downloaded into
`.central-charts/` (`oan_chart.py prefetch registry`); a corrupt cached archive fails closed with no
network fallback.

## Rollback

If `helm upgrade` fails or one of the three application Deployments does not roll out, `ci/deploy-dev.sh` first writes
`deploy-failure-<build>.txt` (release history, pods, warning events, logs, jobs; Jenkins archives it), then runs
`helm rollback` to the last revision that was `deployed` before the build, and fails the build. It does not use
`--atomic`, so the evidence is saved before the pods are removed. A rollback restores the chart and values only: it
cannot undo database changes made by an init or db-seed hook. If the release has no earlier `deployed` revision, the
build fails with no rollback.

## Chart delivery

A develop build packages `helm/openg2p-participant-registry` with its images (stage `Package chart`, `ci/deploy/package-chart.sh`, using
`scripts/ci/package_chart.py` of oan-helm). The version comes from git: `0.0.0-develop.<commit count>`. `ci/deploy-dev.sh` installs
that archive. After a successful deploy, stage `Publish chart` (`ci/deploy/publish-chart.sh`) adds the same file to
`repository/develop/` of oan-helm, whose workflow updates the index, changelog and rollback history. If publishing fails the stage
and the build are UNSTABLE; New Dev already runs the build. It uses the Jenkins credential `oan-helm-fork-token`, a maintainer's
token for now. Rollback is described in `docs/rollback.md` of oan-helm.

Tests (no network or cluster): `python3 -m unittest discover -s test -p test_deploy_ci.py -v`; the Jenkinsfile runs
them in the "Check deploy script" stage.
