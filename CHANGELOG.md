# Changelog

Notable changes to the Participant Registry, newest first, in the format of
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/). Versions are the repository version in `init.yaml` (see
[release](docs/release.md)).

## [Unreleased]

### Added

- An organisation's record page has a Staff tab: its people, Active and Inactive, in a read-only table.
- A push to `main` delivers production, as the Farmer registry's does (`ci/pipelines/main.groovy`): it builds the
  images from `main` as `<version>-main.<build>`, packages the chart, runs a server dry run and then the upgrade on
  ATI's cluster, and publishes the chart to oan-helm `repository/main/`. It never installs a missing release and never
  moves production to an older chart. Take the database backup before the pull request into `main` is merged.
- The operator action `prod-rollback` returns production to the revision deployed before the current one
  (`ci/deploy/rollback-prod.sh`). The database is not restored.
- Each environment has a contract, `helm/environments/<environment>/delivery.yaml`, as in the Farmer registry: its
  namespace, release, Jenkins credential, web address and API server. `ci/environments.py` refuses a contract that
  differs from what it expects, and the production deploy checks the kubeconfig and the running release against it.

### Changed

- An organisation made Inactive takes its active staff with it, in the same approval, and their sign-ins are closed.
  Before, the request was refused until each person was made Inactive first. When the organisation is Active again, so
  are the people who went with it; anyone made Inactive on their own account stays so, and so does someone whose phone
  number was taken in the meantime, with the reason on the record. Each person gets an approved change request of their
  own, so their Version History shows the change and who approved it.
- The worker closes accounts before its other work, and all that are due in one run; before, 25 at a time. The chart
  now runs it every 2 minutes (`STAFF_KEYCLOAK_RETRY_SECONDS`), so that is how soon a sign-in is closed.

### Fixed

- The production deploy still named the DA registry it was copied from: DA's chart version and checksum, DA's values,
  DA's Jenkins credential and Secrets, and a release called `participant-registry`. It now pins this registry's
  staging chart and ATI values (`environments/ati/values/participant-registry.yaml`), upgrades release
  `participant-reg` with the credential `prod-participant-kubeconfig`, and checks the Secrets this chart reads. Until
  the pin names the oan-helm commit that has those values, every production action stops.
- The Celery worker opens a new database connection at every use. Its tasks run on separate event loops and shared
  pooled connections, so an attempt could fail with "attached to a different loop".
- The staff and partner APIs keep idle connections longer than the ingress and the screens do. Before, they closed them after 2 seconds, and a request sent at that moment failed. The staff screens keep theirs for more than 1 hour as well.
- A staff member who was approved, or made Active, after their organisation was made Inactive could be left Active with
  an open account. A new one is now written as Inactive, a change to Active is refused, and the worker never leaves an
  account open while its organisation is not active.
- Staff registered with an `ORG-` ID were not linked to their organisation's record, so an export of organisations
  left them out. The worker now fills in the link after it gives a record its ID, and when it starts, for those
  registered before (`organisation_link.py`).

## [0.1.1] - 2026-12-28

### Changed

- Approvals of organisations and staff are given by role, no longer by named example users. A registration is approved
  by an Intake Validator, then a Data Supervisor; a change by a Data Validator, then a Data Supervisor. An Operations
  Administrator can decide either stage, and one person may approve both. The policies are
  `registry.intake_form.<org|pstaff>.validator-supervisor` and `registry.change_request.<org|pstaff>.validator-supervisor`;
  the roles are on the client `participant-reg-staff-portal`. An environment moves to them on its next deployment, so its
  approvers need these roles first. Requests already open stay on the old policies. Staff changes sent by an admin app
  (A2C) still skip approval.
- Local stack: the Keycloak client `participant-registry-staff-portal` is now `participant-reg-staff-portal`, as in the
  Helm release. An existing local stack needs its Keycloak setup and IAM registration run again.

### Fixed

- An approved change of location updates the place names and codes stored with it (A2C-639). Before, they kept the old
  place. A record approved before this fix is corrected by a new change to its location, once approved.
- Phone clean-up, the cut of a staff location to its woreda, and the place names from Master Data are applied the same
  way when a change is checked and when it is approved.
- A changed work email reaches the person's Keycloak account, so they sign in with the new one (A2C-655). Before, the
  account kept the email it was made with. Accounts that still have an old email are corrected at the first run, and
  someone who has not set a password yet is invited again at the new address.
- An inactive person's email is refused for anyone else, with their ID in the reason. The register treated it as free,
  but their disabled Keycloak account still held it, so the new person got no account. Their phone number stays free.

## [0.1.0] - 2026-12-24

### Added

- A2C writes bank staff to the registry through the staff API with its own service account, as an *admin app*
  (`STAFF_ADMIN_APP_CLIENT_IDS` of the staff API): the Bank Admin is the approver, so the registry adds no stage.
  A person comes in on the Staff register's second intake form, "Staff added by an organisation admin", bound to the
  new AWE policy `registry.intake_form.pstaff_admin`, whose one stage is always skipped. A change skips the two stages
  of `registry.change_request.pstaff` when the registry's approval context says an admin app sent it
  (`submitted_by_admin_app`); an operator's change keeps both. The admin form is refused to anyone else, and an admin
  app may change a person's name, phone, role and woreda, and status only, give Bank Agent or Bank Helpdesk only, and
  not change a Bank Admin's record. Contract: `docs/a2c-staff-api.md`.
- The Keycloak worker carries a change of name to the account (`name_given`), as it does a change of role.
- The chart can prepare the `partner` realm for the accounts of bank staff (`partnerRealm`, off by default): a hook after
  every install and upgrade adds the user profile attributes `staff_id` and `partner_id` (admin only) and the realm
  roles `PARTNER_ADMIN` and `PARTNER_OPERATOR` when they are missing, and changes nothing that is there. It can also
  put `partner_id` in the token of the client bank staff sign in with (`partnerRealm.tokenClaims`) and add missing
  roles to a client (`partnerRealm.clientRoles`), such as the A2C roles of bank staff. It never changes a client's
  secret or settings.

### Changed

- The registry is ready for organisations other than banks. The first admin's section of the Organisation form is
  "Organisation Admin". Only a bank is set up as a partner with A2C's policy, only a bank's staff get a Keycloak account
  and its roles, and a bank role is refused for the staff of another type of organisation. Nothing changes for banks,
  the only entity type today.

### Fixed

- A bank's first Bank Admin could be left with the bank's temporary ID (`TEMP-…`) and so get no account in Keycloak,
  when the worker gave the admin their ID before the bank. Only an `ORG-` ID is copied now, and a temporary one copied
  before is replaced (`organisation_link.py`).
- The partner API's DCI search fields were set under `DCI_EXPRESSION_ALLOWED_FIELDS`, a name the platform has
  ignored since rc.557, and listed the DA registry's fields. The chart and the local stack now set
  `DCI_ALLOWED_SEARCH_FIELDS` to the Staff register's: names, status, organisation, role, the place down to the
  woreda (names and codes) and `last_approved_at`.

- The first dev install no longer stops silently after rendering: the deploy looked up the release's Helm history,
  which a release that does not exist yet has none of, and `set -e` with `pipefail` ended the script without a message
  (develop build 2). A first install now has no rollback target, as intended.

### Added

- The dev deploy takes its public values from oan-helm `environments/dev/values/participant-registry.yaml` (oan-helm#437, merged at
  `33b2b03`), pinned by commit and SHA-256 in `ci/deploy/oan-chart.json`, and the chart is packaged with that overlay.
  oan-helm has no participant-registry chart archive yet, so the pin names none (`0.0.0`, SHA-256 all zeros): a
  develop build installs the chart it packaged, and a deploy by hand stops until a released archive is pinned.
  The staging pipeline names `participant-registry.yaml` in place of DA's `da.yaml`; oan-helm has no such staging file
  yet, so a staging build stops before it touches the cluster instead of deploying with DA's staging values.
- The dev deploy installs the release on the first `develop` build and upgrades it after that (`helm upgrade --install`,
  as the Livestock registry's dev deploy does). Only Helm's "release: not found" installs; any other error reading
  the release stops the build. The Helm release is `participant-reg` (the platform chart refuses names over 18
  characters); the namespace stays `participant-registry`.
- An approved organisation is set up as a partner (`partner_setup.py`): the worker files and approves it in Partner
  Management under its `ORG-` ID, with a public key whose private half is not kept, binds it in the Consent Manager to
  the aggregation layer with the policy in `PARTNER_SETUP_CM_BINDING` (one binding: the Consent Manager allows one
  per partner, and the registries are named in the scope ids), and then writes the organisation's `partner_id`. An organisation that stops being active is disabled there, and enabled again when it is active again.
- The Keycloak worker (`keycloak_users.py`) makes the accounts of bank staff in the `partner` realm: username the
  staff ID, attributes `staff_id` and `partner_id`, roles by staff role (Bank Admin `PARTNER_ADMIN`, the others
  `PARTNER_OPERATOR`, set by `STAFF_KEYCLOAK_ROLES`), only once the organisation has its `partner_id`. A changed role
  is carried to the account. Its settings are `STAFF_KEYCLOAK_*` (were `DA_KEYCLOAK_*`).
- Local stack: Partner Management and the Consent Manager (built from their repositories at pinned commits), their
  databases, and a `partner` realm; partner setup and the staff accounts are on.
- A bank's first Bank Admin is entered in the Organisation registration form and approved with the bank: the Staff
  register's master register is the Organisation register, so the platform links the admin to the organisation of
  the same submission, and the worker fills in the admin's `ORG-` ID once the bank has one (`organisation_link.py`).
- From testing: the entity type is just Bank for now; the Staff languages are A2C's (English, Amharic, Swahili, Oromo,
  Tigrinya); the Staff register has no branch; the contact labels name the grievance officer and the operations
  contact, and the contact groups are stacked so their labels show; the TIN label is "TIN"; the Partner ID sits below
  the record header; the record tabs are labelled "Details"; Active again and Inactive are checked on change requests
  only.
- Local stack: the db-seed image builds from its own openg2p-data pin, and the old DA Keycloak worker is off.
- The Staff register is the bank staff register: the people who act for an organisation, with A2C's fields for a team
  member (three names, gender, language, work email and phone), the organisation (an Active organisation's `ORG-`
  ID, kept for life), the role (Bank Admin, Bank Agent, Bank Helpdesk) and one woreda (required
  for a Bank Agent). IDs are `PS-` and 10 digits; the register's ids and its AWE policies
  (`registry.intake_form.pstaff`, `registry.change_request.pstaff`) are its own. An organisation cannot be made
  Inactive while it has active staff. The Ministry fields (department, designation, reports to, Fayda ID, dates,
  salutation, other phone numbers, home address) and the Ministry staff file import are gone, and so is
  da-registry's DA intake policy in the AWE seed.
- The Organisation register (mnemonic `Organisation`, IDs `ORG-` and 10 digits from the pool `organisation`): the
  form (legal identity, registered address, contacts, KYC document, and a record header with the status and the
  read-only Partner ID), A2C's field rules for a bank, one active organisation per TIN (checked on save, and a unique
  index on active records), and its own AWE policies `registry.intake_form.org` and `registry.change_request.org`.
  Not yet: file import, DCI output for A2C, and giving the Partner ID on approval.

### Removed

- The DA domain: the DA register and its child registers (education records, dependents), their forms, rules,
  file import and DCI output; the DA Services push, push status and exceptions list; the DA reporting views and their
  chart hooks; the sample DA loader; the DA sanity overlay; the DA import templates. da-registry's Ministry Staff
  register stays, as the starting point for the bank staff register, with the rules every register of people shares
  (required fields, dropdown values, one email and one phone number per person, approval only through the approval
  task). The Keycloak worker and the sanity hooks are off in the dev deploy until the registry's own versions exist.

### Changed

- Started from [da-registry](https://github.com/Centre-for-Open-Societal-Systems/da-registry) `develop` at
  `d17b942` (1.0.2), renamed for the Participant Registry: extension `participant-extension`
  (`openg2p_registry_participant_extension`), chart `openg2p-participant-registry`, images under
  `eoan/participant-registry`, release and namespace `participant-registry`. The DA domain is still in place and is
  replaced by the Organisation and Staff registers in later changes.
