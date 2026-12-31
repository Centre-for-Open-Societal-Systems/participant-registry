# CI

What checks a change to this repository, and where each check runs. Chart delivery and the pinned central chart are
in [deploy/README.md](deploy/README.md).

## Where checks run

| Runner | Trigger | What it runs |
| --- | --- | --- |
| GitHub Actions, [`checks.yml`](../.github/workflows/checks.yml) | every push and pull request | `contracts`: `ci/validate.sh`, then the extension tests (`participant-extension/tests`) in the staff-api image built from `docker/staff-api/Dockerfile`, with a coverage report. `chart`: Helm dependency build, lint and render of `helm/openg2p-participant-registry`. |
| Jenkins, [`Jenkinsfile`](../Jenkinsfile) | one multibranch job | `staging` branch: [`pipelines/staging.groovy`](pipelines/staging.groovy). `main` branch: [`pipelines/main.groovy`](pipelines/main.groovy), which builds, deploys prod and publishes to oan-helm `repository/main/`. Everything else, including pull requests: [`pipelines/dev.groovy`](pipelines/dev.groovy). |
| Jenkins, [`Jenkinsfile.operator`](../Jenkinsfile.operator) | started by hand only, on `main`, after approval by `admin` | Operator actions `prod-dry-run`, `prod-deploy`, `prod-rollback` for the pinned chart ([`pipelines/operator.groovy`](pipelines/operator.groovy), [`pipelines/prod.groovy`](pipelines/prod.groovy), [`deploy/deploy-prod.sh`](deploy/deploy-prod.sh), [`deploy/rollback-prod.sh`](deploy/rollback-prod.sh)). |

`dev.groovy` checks the chart pin (`test/test_oan_chart.py` in the platform image) and runs `validate.sh` in
`python:3.11.14-slim` (stage `Check deploy script`) before it builds and pushes the six images. Only `develop` goes on
to package, deploy to New Dev and publish the chart. `main.groovy` runs the same two checks, then builds the images
with [`build/images.sh`](build/images.sh). None of `develop`, `staging` and `main` deploys until every GitHub check
of the commit is green ([`deploy/require-green-checks.sh`](deploy/require-green-checks.sh)). Jenkins does not run the
extension tests itself: they are one of those GitHub checks. The registry has no operator pipeline.

## validate.sh

The offline gate. It needs no cloud credentials or network, and Jenkins mounts the repository read-only. In order:

1. `ruff check .`, with the rules in [`ruff.toml`](../ruff.toml) (below).
2. `pytest test`, except `test/sanity`, an overlay on the platform's sanity image that runs against a deployment.
3. `bash -n` on every shell script under `ci/` and `scripts/`.
4. `ci/environments.py` for dev, staging and prod: each environment's contract
   (`helm/environments/<environment>/delivery.yaml`) is the one that file expects.

Run it locally from the repository root with Python 3.11 or 3.12 and the packages `checks.yml` installs:

```bash
pip install pytest==8.4.2 ruff==0.17.2 PyYAML==6.0.2 Jinja2==3.1.6
bash ci/validate.sh
```

### Lint

`ruff check .` covers every Python file of the repository except the vendored PyYAML (`deploy/vendor`). It enforces
only rules that find mistakes (pyflakes, comparisons to `None`/`True`, bare `except`, pylint errors), and only rules
the code passes today. Three pyflakes rules are not enforced yet: unused imports, f-strings without placeholders and
unused variables. `ruff.toml` lists them with their counts. Clearing one and removing it from `ignore` makes it
enforced.

### Guard tests

Some tests in `test/` guard contracts between files that nothing checks at runtime. A break there fails silently in a
deployment, so the test names what broke:

| Test | Guards |
| --- | --- |
| `test_rp_pin_lockstep.py` | The platform version in `deploy/oan-chart.json` equals every Dockerfile's `RP_VERSION`, `RP_VERSION` in `pipelines/dev.groovy`, and the chart's `appVersion` and `openg2p-registry` dependency. |
| `test_metadata_consistency.py` | Every field the widgets and register schemas use is a column, and every dropdown list is in the pinned openg2p-data. |
| `test_seed_on_conflict.py` | Every INSERT in `meta_data/` and `awe_meta_data/` has ON CONFLICT, so the db-seed can replay. |
| `test_search_text.py` | `search_text` is built only from real columns, and raw register INSERTs write it. |
| `test_awe_policy_keys.py` | Registry approval bindings, AWE policies, stages and approver rules join on `policy_key`. |

Known gaps are allowed by name in `test_metadata_consistency.py`, and the test fails once one is fixed, so the
entry is removed with the fix:

- `KNOWN_UNSTORED`: the import template writes `source` into each qualification row, and the Qualification register
  has no `source` column, so it is never stored.
- `KNOWN_NOT_IN_PACK`: empty. Every list the forms name is in openg2p-data at the commit db-seed pins; a list is
  named here only while the pin does not have it.

The other tests cover the CI and deploy scripts: rollback and the pin updater (`test_deploy_ci.py`), the chart pin
(`test_oan_chart.py`), image names (`test_image_names.py`), ECR settings (`test_ecr_repository.py`), the green-checks
gate (`test_require_green_checks.py`), the prod pin (`test_prod_pin.py`), the environment contracts
(`test_environment_boundaries.py`), the prod deploy and rollback scripts run with stand-ins
(`test_prod_deploy.py`), the main pipeline and its image script (`test_main_pipeline.py`) and the sample-approver
password hook.

### Coverage

The extension tests on GitHub report line coverage of the installed extension (`openg2p_registry_participant_extension`) and
enforce no minimum. A minimum is to be agreed. The baseline on 2026-11-25, on platform `1.2.2-rc.614`: **73%** of
3,020 statements (323 passed, 19 skipped).

`validate.sh` reports no coverage: the tests in `test/` read files and run scripts and import none of the extension.

## Folders

| Folder | Contents |
| --- | --- |
| `pipelines/` | The Jenkins pipelines the `Jenkinsfile`s load: `dev.groovy`, `staging.groovy`, `main.groovy` (prod), and `operator.groovy` with `prod.groovy` (operator job on `main`) |
| `build/` | Image builds: `images.sh` builds and pushes the six images (the main build) |
| `environments.py` | The environment contracts of `helm/environments/`: what each environment's cluster, credential, release and web address must be |
| `deploy/` | Chart packaging and publication, the pinned central chart, the green-checks gate, the prod deploy and rollback |
| `deploy-dev.sh` | The New Dev deploy, with rollback on failure |
| `image_names.py`, `ecr_repository.py` | Image names and ECR repository settings |
| `validate.sh` | The offline gate above |
