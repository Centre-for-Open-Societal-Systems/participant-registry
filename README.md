# Participant Registry (OpenG2P)

The Participant Registry for OAN Ethiopia, built on the OpenG2P registry
platform: the record of organisations that work with OAN, starting with banks,
and of the staff who act for them. Approved staff records become sign-in
accounts in Keycloak's `partner` realm, used by A2C and the partner APIs.

This repository started as a copy of
[da-registry](https://github.com/Centre-for-Open-Societal-Systems/da-registry)
(`develop` at `d17b942`) and follows the same build model. **Work in
progress:** the DA register is gone and the Organisation register is in; the
bank staff register is still to come (see "Where it stands").

How the registry reaches each environment: [deployment](docs/deployment.md). How a version is numbered and
promoted: [release](docs/release.md). What changed: [CHANGELOG.md](CHANGELOG.md).

## Where it stands

| Step | State |
|---|---|
| Copy of da-registry `develop@d17b942`, renamed | Done |
| DA register, its child registers (education, dependents), DA Services, DCI output, reporting views and sample loader removed | Done |
| Organisation register (`ORG-` IDs): form, rules, unique TIN, its own approval policies | Done; file import and DCI output (A2C's sync) to do |
| Staff register reshaped for bank staff (`PS-` IDs): organisation, role, woreda by role, its own approval policies | Done; an organisation picker and a file import to do |
| A bank's first Bank Admin entered and approved with the bank | Done |
| Partner Management and Consent Manager entries when a bank is approved (`partner_setup.py`) | Done; tried locally, off on the clusters until the service account has the roles |
| Keycloak worker: `partner` realm, staff ID and `partner_id`, role and name changes (`keycloak_users.py`) | Done; tried locally, off on the clusters until the partner realm client exists |
| Staff API for A2C: an admin form and changes with no registry stage for admin apps ([docs/a2c-staff-api.md](docs/a2c-staff-api.md)) | Done; tried locally. On the clusters: A2C's staff realm client and `STAFF_ADMIN_APP_CLIENT_IDS` |
| New Dev values in oan-helm, and the dev pipeline pointed at them | Done (oan-helm#437); the first install waits on a cluster administrator's one-time setup |
| Own AWE policies, sanity overlay, staging and ATI values, ECR, Jenkins | To do; the AWE seed still uses da-registry's policy ids and key |

## Layout

| Path | What it is |
|---|---|
| `participant-extension/` | Python extension: models, domain rules, ID prefixes, seed metadata, Jinja templates |
| `docker/*/Dockerfile` | Thin native registry-platform images for the APIs, worker/beat, UI and seed job |
| `ui/staff-ui/` | Pinned upstream Staff UI materialization with an override layer |
| `docker/db-seed/` | db-seed image: the extension's configuration only (metadata, AWE seed, templates) |
| `docker/local-dev/data-loaders/` | Local-only loader for the code lists (not a deployable image; they move to openg2p-data, see `docs/refactor/moves-to-openg2p-data/`) |
| `docker/local-dev/` | Config for the local stack (Keycloak, IAM, AWE, ID generator, Postgres, geo seed) |
| `docker-compose.yml` | Self-contained local stack |
| `Jenkinsfile`, `ci/pipelines/` | CI/CD: builds and pushes images to ECR (`eoan/participant-registry/<component>-<RP version>`, tag `<version>-<branch>.<build>` from `init.yaml`); on `develop`, also upgrades the existing dev release `participant-registry` (namespace `participant-registry`) |
| `ci/deploy/` | The pinned central chart: `oan-chart.json` (oan-helm commit, chart version, archive and public-values SHA-256), `oan_chart.py` (download and verification), see `ci/deploy/README.md` |
| `ci/deploy-dev.sh` | The dev deploy the Jenkinsfile runs: verified chart and values, `helm upgrade --reset-values` on the existing release, never an install |
| `test/` | Repository checks: chart pin, CI scripts, seed and metadata consistency |

## Rules every register of people follows

Approval of imports (`register_domain/services/import_approval_workflow.py` and
`awe_service_token.py`): a submission created without a signed-in user (file
import, partner ingestion) is sent to the approval workflow with a Keycloak
client-credentials token (`DA_AWE_TOKEN_URL` / `DA_AWE_CLIENT_ID` /
`DA_AWE_CLIENT_SECRET`, falling back to the process's Master Data client), so it
gets the same two-level approval as a web-form submission. Nothing is approved
automatically, and no role approves a submission or a change request directly:
the staff endpoints that would do so answer `AWE_APPROVAL_REQUIRED`
(`register_domain/services/direct_approval.py`); only the approval task decides.

Required fields (`register_domain/services/required_fields.py`, `required_fields_mixin.py`,
`da_intake_guard.py`): `widget-required` in the register metadata is the one source. A
section cannot be saved with a required field left out, and a submission is checked
again, every section, when it is sent for approval.

One email and one phone number per person, across every register of people (`contact_uniqueness.py`): an email
is a person's sign-in, and Keycloak keeps one account per email; a phone number is how a person is reached. A save (web
form, file import, change request) is refused when the email or the phone number already belongs to an active record
(an email also to an inactive one, whose Keycloak account still holds it),
to a submission that is waiting for approval, or to a change request of another record that is waiting for approval,
with the reason ("This phone number is already registered as PS-…"; the value itself is left out, because the
platform logs the reason). A change request is asked again when it is applied. A draft and a rejected submission do not
hold a value, and a record that is no longer active holds its email but not its phone number: someone who comes back
is made Active again, or an operator changes the email of the inactive record to free it. Emails are compared without regard to capitals and spaces; phone
numbers by their nine national digits, so `0911234567`, `+251911234567` and `911234567` are one number. Only the phone
number itself is one person's: the Telegram and the alternate number may be shared. The form is asked again when it is
sent for approval, and two submits of one value take turns, so of two drafts or two rows of one file with the same
email or number only the first goes on. Each register table also has a unique index on the emails, and one on the
phone numbers, of its active records; an index is left out, with a warning at startup, where active records already
share a value. Those records are left as they are, and they can still be saved: only a new or changed email or number
is checked, so a record keeps the value it already has.

## The Organisation register

The organisations that work with OAN, starting with banks. Operators register
one after its on-ground check and its MOU with ATI. It is then approved in AWE
in two stages: Intake Validator, then Data Supervisor
(`registry.intake_form.org.validator-supervisor`). A change to it is approved by
Data Validator, then Data Supervisor
(`registry.change_request.org.validator-supervisor`). An Operations Administrator
can approve either stage, and one person may approve both.

| What | Where |
|---|---|
| Register, form, record page, labels | `meta_data/zz-org/10_org_register.sql` |
| Approval policies | `awe_meta_data/60_organisation_approval.sql` (ids of its own: AWE is shared) |
| Tables and fields | `register_domain/models/organisation.py`, `register_domain/schemas/organisation.py` (`g2p_register_organisations`, `g2p_register_history_organisations`, `g2p_intake_form_organisations`) |
| Rules of the form | `register_domain/services/g2p_register_domain_service_organisation.py` |

The fields are A2C's for a bank today, with A2C's rules, so A2C can take a bank
from here: legal name, brand name, entity type (Bank for now; others may be
added later), TIN (A2C's `bank_code`: 9 or 10 digits), website,
logo, street address with the Master Data region down to the kebele and the
postal code (4 to 6 digits), work email and phone, the grievance officer and the
operations contact (name and phone each), and the KYC document. One active
organisation per TIN: a save is refused when an active organisation or a
waiting submission holds it, and a unique index on active records is the last
guard. The record header makes an organisation Inactive (with a reason) or
Active again. The ID is `ORG-` and 10 digits, from the ID generator pool
`organisation`. The Partner ID is shown read-only on the record page; the
registry gives it on approval (to do), and a save never sets it.

The organisation's first admin is entered in the same form, in the section
"Organisation Admin": names, gender, language, work email and phone, with the role, which is
Bank Admin, the only one today; it is refused if the organisation is not a bank. That
section saves into the Staff register, whose master register is the
Organisation register, so the platform links the admin to the organisation of
the same submission. One approval approves both. The admin gets a `PS-` ID, and
the bank's `ORG-` ID once the bank has one (`organisation_link.py`, run by the
worker after the ID tasks). Everyone registered with an `ORG-` ID instead gets
the link the same way, so all of an organisation's staff are linked to it.

The Staff tab of the record page lists them, Active and Inactive, read-only: the
platform's own table, filled by that link. People are added and changed in the
Staff register.

## The Staff register

The people who act for an organisation. The roles are a bank's today (Bank
Admin, Bank Agent, Bank Helpdesk) and are refused, with their Keycloak account,
for an organisation of another type. A Bank Admin adds people from A2C, which submits them here;
a bank's first Bank Admin is entered with the bank (see above). The register started as da-registry's
Ministry Staff register and keeps its mnemonic, `Staff`, so its classes keep
their names; its ids, IDs and approval policies are the Participant Registry's
own.

| What | Where |
|---|---|
| Register, form, record page, labels | `meta_data/zz-staff/10_staff_register.sql` |
| Approval policies | `awe_meta_data/70_staff_approval.sql` (`registry.intake_form.pstaff.validator-supervisor`, `registry.change_request.pstaff.validator-supervisor`, `registry.intake_form.pstaff_admin`) |
| Tables and fields | `register_domain/models/staff.py`, `register_domain/schemas/staff.py` (`g2p_register_staffs`, `g2p_register_history_staffs`, `g2p_intake_form_staffs`) |
| Rules of the form | `register_domain/services/g2p_register_domain_service_staff.py` |

The fields are A2C's for a team member, with the three names of a person: name,
father's and grandfather's name, gender (Master Data `GENDER`), language
(A2C's: English, Amharic, Swahili, Oromo, Tigrinya), the work email (the sign-in)
and phone, and the organisation (the `ORG-` ID of an Active organisation, or the
link to the bank it was entered with), the role (Bank Admin, Bank Agent, Bank
Helpdesk) and one woreda of Master Data. The
woreda is required for a Bank Agent, whom A2C finds for a lead by the farmer's
woreda code, and optional for the other roles; a kebele is cut back to its
woreda. The role and the woreda are one section of the form, because a change
request carries one section's fields: a change to Bank Agent must bring the
woreda. A person keeps their organisation: working for another bank is a new
record. One email and one phone number per person (see above). The record header
makes a person Inactive, with a reason, or Active again while their organisation
is Active. When an organisation is made Inactive, its active staff are made Inactive with it, in the same
approval, and their sign-ins are closed; when it is Active again, those same people are too, and nobody who was
made Inactive on their own account (`staff_follow_organisation.py`). The
Staff ID is `PS-` and 10 digits, from the ID generator pool `staff`.

A person a Bank Admin adds from A2C needs no registry approval (the Bank Admin
is the approver). A2C sends them on the register's second intake form, "Staff
added by an organisation admin", whose policy skips its stage, and its changes
skip the stages of the Staff change policy; an operator's additions and changes
keep both stages. Only an admin app (`STAFF_ADMIN_APP_CLIENT_IDS` of the staff
API) may use that form, and it may change a person's name, phone, role and
woreda, and status only, never give the Bank Admin role, and not change a Bank
Admin's record. The contract for A2C: [docs/a2c-staff-api.md](docs/a2c-staff-api.md);
the code: `register_domain/services/admin_apps.py`, `admin_app_rules.py`,
`admin_app_context.py`. On the Staff form the organisation is still typed as
its `ORG-` ID; a picker is to come.

The list page labels a field by register ("Staff ID", "Organisation ID")
through one copied platform page,
`ui/staff-ui/overrides/src/app/[locale]/register/[type]/page.tsx`. It differs
from the platform's by a label lookup; `test/test_staff_ui_page_copy.py` holds
the difference and fails when the staff-ui pin (`ui/staff-ui/deps.json`) moves,
which is when the copy must be taken again.

## Run locally

Requires Docker with Compose v2.

```bash
docker compose up --build -d
```

Then open the staff portal at http://localhost:3101 and log in as `admin` /
`admin` (or `staff` / `staff`).

Host ports are chosen to run next to the Frappe DA Service and to avoid TCP
9000 (the same ports as da-registry, so the two local stacks do not run together):

| Service | Port |
|---|---|
| Staff portal UI | 3101 |
| Staff API | 8101 |
| Partner API (DCI) | 8106 |
| Keycloak | 8090 |
| IAM | 8120 |
| AWE / AWE UI | 8130 / 8131 |
| Master data | 8142 |
| ID generator | 8050 |
| MinIO API / console | 9010 / 9011 |
| Postgres | 5442 |
| Redis | 6389 |

Seeding, in order: the geo-seed job loads the Ethiopia geo hierarchy into
Master Data; the codelist-seed job loads the dropdown code lists from the
openg2p-data pack (`packs/ETH-OAN`: `GENDER`, `MARITAL_STATUS`, `PREFIX` and the
`agriculture` domain's `DA_*` lists) into Master Data; db-seed loads the
metadata and AWE seed. There is no sample loader, so leave `LOAD_SAMPLE_DATA`
off. All reference data comes from the COSS fork
of [openg2p-data](https://github.com/Centre-for-Open-Societal-Systems/openg2p-data)
at a pinned commit (`OPENG2P_DATA_REF`, a commit SHA in the Dockerfiles and the
compose file, never a branch). Nothing is generated or hardcoded in this repo.
No real personal data is used. To seed from a local openg2p-data checkout (for
example while a data PR is open), point the jobs at it:

```bash
OPENG2P_DATA_PATH=/path/to/openg2p-data OPENG2P_DATA_DIR=/openg2p-data-local \
  docker compose run --rm participant-registry-codelist-seed && \
OPENG2P_DATA_PATH=/path/to/openg2p-data OPENG2P_DATA_DIR=/openg2p-data-local \
  docker compose run --rm participant-registry-db-seed
```

On a cluster the Master Data db-seed image (openg2p-data's
`docker/master-data-db-seed`, `PACK_LOAD=codelists`, `PACK_DOMAINS=agriculture`)
loads the lists. Keep `dbSeed.loadSampleData` off: the registry has no sample
loader.

Validation is metadata-driven: required fields are the form's `widget-required`
flags (checked on section save and before a submission can be finalized), and
coded fields are checked against the Master Data lists the widgets declare
(`REGISTRY_STAFF_PORTAL_API_VALIDATE_ATTRIBUTE_VALUES`; imports resolve codes,
displays or translations through `code_lists.py`). Adding a value to a list
or making a field optional is a change in openg2p-data / the register
metadata, not in Python.

Local-only settings in `docker-compose.yml`: DCI search skips partner signature
and consent checks (`REGISTRY_PARTNER_API_SIGNATURE_VALIDATION_ENABLED` /
`..._CONSENT_ENFORCEMENT_ENABLED=false`) because the stack has no Partner
Management or Consent Manager. Keep both checks on in deployments.

## Tests

`bash ci/validate.sh` runs the checks GitHub and Jenkins run before a build: lint, every test in `test/` and a syntax
check of the shell scripts. It needs Python with `pytest`, `ruff`, `PyYAML` and `Jinja2`, and no network or cluster.
What checks a change, where it runs, the lint rules and the coverage baseline: [ci/README.md](ci/README.md).

The extension tests import the platform, so run them inside an image:

```bash
docker cp participant-extension/tests participant-registry-staff-api:/tmp/da-tests
docker exec -w /tmp participant-registry-staff-api python -m unittest discover -s /tmp/da-tests -t /tmp
```

## Platform version

Platform images come from Docker Hub (`openg2p/openg2p-registry-*`), pinned to
`1.2.2-rc.614`, the same native release used by the refactored crop/livestock
registries. Keep the component Dockerfiles and chart dependency in step:

- `ARG RP_VERSION` in `docker/*/Dockerfile`
- `RP_VERSION` in `ci/pipelines/dev.groovy`
- the upstream staff-ui source revision in `ui/staff-ui/deps.json`
- `platformVersion` in `ci/deploy/oan-chart.json`, which must equal the `openg2p-registry`
  dependency of the pinned oan-helm chart (CI checks the archive); moving it means a new
  oan-helm chart release and a new pin
- the Master Data image (`openg2p/master-data-api:1.1.0`) and the ID generator image
  (`openg2p/openg2p-id-generator:1.1.2`) in `docker-compose.yml`, as in the livestock registry.
  The 1.2 staff UI reads geo levels through Master Data's `/geo/*` API, which 1.1.0 has.
- Master Data access: on 1.2 the registry services read geo and code lists over the
  Master Data API with a client-credentials token (`*_MASTER_DATA_API_URL`, `_TOKEN_URL`,
  `_CLIENT_ID`, `_CLIENT_SECRET`; locally the `participant-registry-backend` Keycloak client). Without
  it the staff form saves records with empty Region / Zone / Woreda / Kebele names. In Helm the
  subchart sets these from `global.masterDataApiUrl` and `global.authClientId`, the celery
  worker included; the import enricher uses the same API, so no pod reads the Master
  Data database.

When the version moves, re-check:

- `participant-extension/.../register_domain/temporary_platform_overrides.py`: the one
  temporary in-process workaround (IAM permission lookup across registries); the platform image is not modified. Drop each one once
  OpenG2P fixes it in the pinned platform image.

## Branches, environments and promotion

| Branch | Purpose | Deploys to |
| --- | --- | --- |
| `develop` | Integration branch. Every change is a pull request into `develop`. | New Dev |
| `staging` | What runs on staging. Changes only through the promote button. | staging |
| `main` | Released code; release tags are cut here. | (release) |

1. Branch from `develop` (`feat/...`, `fix/...`, `ci/...`, `docs/...`) and open the pull request against `develop`. Merge once the checks are green and the change is reviewed.
2. The merge builds and delivers to New Dev automatically.
3. **Promotion:** a maintainer runs **Promote branch** in Actions with `develop to staging` ([promote button](docs/deployment.md#promote-button)), so `staging` gets exactly the commits New Dev ran. The move of `staging` builds and delivers to staging. The button then raises the patch number in `init.yaml` on `develop`. Staging builds are started only by that move, never by a branch scan.
4. Never commit to `staging` directly. A fix goes into `develop` first and is promoted.
5. Release: **Promote branch** with `staging to main` after staging sign-off, then tag.

Requested protection (set by an organisation admin): on `develop` no force push and no deletion, but no required pull request or checks, because the promote button commits the new version there; on `staging` and `main` the commit status `promotion` from GitHub Actions required, no force push and no deletion, but no required pull request, because the promote button moves them directly. The default branch should be `develop`.

**This repository**

- Jenkins job: OAN Registries & Dashboard » participant-registry
- `develop`: builds, publishes and deploys to New Dev (namespace `participant-registry`)
- `staging`: promotes the chart and images New Dev ran for this tree to staging
- Versions: `eoan/<repo>/<component>-<platform version>:<init.yaml version>-develop.<build>` on `develop`; staging promotes those same digests under a `<version>-staging.<n>` chart; a release is `<version>` from `main` (OpenG2P versioning: `-develop.N`, `-rc.N` pre-releases)
