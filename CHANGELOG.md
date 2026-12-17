# Changelog

Notable changes to the Participant Registry, newest first, in the format of
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/). Versions are the repository version in `init.yaml` (see
[release](docs/release.md)).

## [Unreleased]

### Added

- The Staff register is the bank staff register: the people who act for an organisation, with A2C's fields for a team
  member (three names, gender, language, work email and phone), the organisation (an Active organisation's `ORG-`
  ID, kept for life), the role (Bank Admin, Bank Agent, Bank Helpdesk), an optional branch and one woreda (required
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
