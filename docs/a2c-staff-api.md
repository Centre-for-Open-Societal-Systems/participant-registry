# A2C ↔ Participant Registry: staff API

For the A2C team. How A2C adds, changes and disables a bank's people in the
Participant Registry when a Bank Admin does so in A2C (`/v1/banks/me/team`),
using the registry's **staff API**. The registry then creates the person's
sign-in account in Keycloak's `partner` realm and mails them a link to set their
password ([keycloak-users.md](keycloak-users.md)); A2C no longer creates users
or temporary passwords for bank staff.

The Bank Admin is the approver: what A2C sends is applied without an approval
stage in the registry. In return the registry accepts from A2C only what a Bank
Admin may do (section 5).

Every call below was run end to end against the local stack on
registry-platform `1.2.2-rc.614` (22 Dec 2026); the JSON is taken from those
runs and trimmed.

| | Local stack | Deployment |
|---|---|---|
| Staff API | `http://localhost:8101` | To be given by DevOps |
| Keycloak | `http://localhost:8090`, realm `staff` | The environment's Keycloak, realm `staff` |

---

## 1. Calling the staff API

### Token

A2C calls the registry server to server with its own **service account**: a
confidential client of the `staff` realm, with service accounts on, holding the
client roles `Intake Officer` and `Data Editor` on
`participant-reg-staff-portal` (it cannot approve). The registry treats the
calls of this client as an *admin app's* when its client id is in the staff
API's setting `STAFF_ADMIN_APP_CLIENT_IDS`. The client is `a2c-service`
everywhere. New Dev has it already, with its own secret, and commons-services gives
it the two roles. Another environment needs it created first, by its Keycloak
admin. The local stack makes it with the secret `dev-a2c-secret`.

```
POST http://localhost:8090/realms/staff/protocol/openid-connect/token
Content-Type: application/x-www-form-urlencoded

grant_type=client_credentials&client_id=a2c-service&client_secret=dev-a2c-secret
```

Send it on every call as `Authorization: Bearer <token>`.

The registry does not know which Bank Admin asked: A2C checks, as it does today,
that the caller is a Bank Admin of an Active bank, and takes the organisation
from the caller's bank, never from the form. Keep your own log of which Bank
Admin asked for each call.

### CSRF

Every POST carries a double-submit CSRF token: any random value, as a header and
as a cookie with the same name.

```
X-CSRF-Token: 4c1f0e9a7b2d4e65a0c3b8f1d2e7a6c9
Cookie: X-CSRF-Token=4c1f0e9a7b2d4e65a0c3b8f1d2e7a6c9
```

### Request and response envelope

All calls are `POST` with this body. Send `"sender_app_mnemonic": "a2c"`: the
registry records it as the creator of A2C's change requests.

```json
{
  "request_header": {
    "request_id": "6b0f2c…", "request_timestamp": "2026-12-22T09:00:00",
    "sender_app_mnemonic": "a2c", "sender_app_url": "https://a2c.example"
  },
  "request_body": {
    "request_payload": { "…": "call-specific" },
    "pagination_request": {"current_page": 1, "page_size": 20, "search_text": "", "sort_by": "", "filter_by": ""}
  }
}
```

`pagination_request` is only needed on search calls. Check
`response_header.response_status`, not only the HTTP code: a refusal comes back
as HTTP 200 with `"response_status": "ERROR"` and the reason, which can be shown
to the Bank Admin as it is:

```json
{"response_header": {"response_status": "ERROR", "response_error_code": "REQ-VAL-001",
  "response_error_message": "This email is already registered as TEMP-5939257df3ae4c979e09a4a3a8da8da9. Two people cannot share an email: enter this person's own email."},
 "response_body": {"response_payload": null}}
```

### Fixed ids

| Name | Value |
|---|---|
| `register_id` and `section_register_id` (Staff register) | `9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c10` |
| `form_id` (form "Staff added by an organisation admin") | `9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c13` |
| `tab_id` (record page, for change requests) | `staff_details_tab` |

---

## 2. Add a person (Bank Admin invites a team member)

A person is added on the **admin form** (`form_id` above), one call per section,
then sent with `finalize`. The form is A2C's alone: an operator who uses it in
the staff portal is refused, and A2C is refused on any other form.

### 2.1 Save each section

```
POST /intake-form-data/save_intake_form_submission
```

The first call creates the submission and the person's record; keep
`submission_id` and the record's `internal_record_id` from its response, and
send both in the next two calls.

```json
{
  "submission_id": null,
  "section_id": "staff_identity_section_01",
  "section_register_id": "9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c10",
  "form_id": "9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c13",
  "register_id": "9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c10",
  "section_payload": [{
    "edit_action": "ADD", "internal_record_id": "", "link_internal_record_id": "",
    "first_name": "Hanna", "middle_name": "Girma", "last_name": "Tesfaye",
    "gender": "Female", "language": "am"
  }]
}
```

Response (trimmed):

```json
{
  "submission_id": "43b07261-a131-4dc9-94b6-884678e62e7e",
  "application_reference": "2026DEC21-67990-1187",
  "form_id": "9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c13",
  "draft_status": "DRAFT", "approval_status": "PENDING",
  "section_payloads": [{"section_id": "staff_identity_section_01",
                        "records": [{"internal_record_id": "88a7b7f0-c908-4acf-84f8-9e1e4fe5267c", "…": "…"}]}]
}
```

Then the contact and the bank sections, with the same `submission_id` and
`internal_record_id`:

```json
{"submission_id": "43b07261-…", "section_id": "staff_contact_section_02", "…": "…",
 "section_payload": [{"edit_action": "ADD", "internal_record_id": "88a7b7f0-…", "link_internal_record_id": "",
                      "email": "hanna.girma@bank.example", "mobile_number": "0911000111"}]}
```

```json
{"submission_id": "43b07261-…", "section_id": "staff_bank_section_03", "…": "…",
 "section_payload": [{"edit_action": "ADD", "internal_record_id": "88a7b7f0-…", "link_internal_record_id": "",
                      "organisation_id": "ORG-8503961297", "role": "BANK_AGENT",
                      "geo_lowest_level_value_id": "woreda-ET010101",
                      "geo_code_hierarchy_json": {"lowest_level_value_id": "woreda-ET010101", "hierarchy": [
                        {"level": "region", "level_id": "level-region", "level_mnemonic": "region", "level_value_id": "region-ET01", "level_value_mnemonic": "Tigray"},
                        {"level": "zone", "level_id": "level-zone", "level_mnemonic": "zone", "level_value_id": "zone-ET0101", "level_value_mnemonic": "North Western"},
                        {"level": "woreda", "level_id": "level-woreda", "level_mnemonic": "woreda", "level_value_id": "woreda-ET010101", "level_value_mnemonic": "Tahtay Adiyabo"}]}}]}
```

| Field | Rule |
|---|---|
| `first_name`, `middle_name`, `last_name` | The person's name, father's name and grandfather's name. Required. Letters (Latin or Ethiopic), spaces, `'` and `-`, up to 100 characters each |
| `gender` | Master Data `GENDER`, for example `Female`, `Male`. Required |
| `language` | `en`, `am`, `sw`, `om` or `ti` (A2C's). Required |
| `email` | The work email; it becomes the person's sign-in. Required. One person per email, an inactive person's included: to bring someone back, enable them again (section 3) |
| `mobile_number` | An Ethiopian number: 9 digits, after `0` or `+251` if given. Required. One person per phone |
| `organisation_id` | The `ORG-` ID of the Bank Admin's bank, which must be Active. Required |
| `role` | `BANK_AGENT` or `BANK_HELPDESK`. A Bank Admin cannot add a Bank Admin: an operator does that in the registry |
| `geo_lowest_level_value_id`, `geo_code_hierarchy_json` | One woreda of Master Data, as above (`level-region` → `level-zone` → `level-woreda` from the Master Data API's `/geo/get_geo_level_values`). **Required for a Bank Agent**, whom A2C finds for a lead by the farmer's woreda; optional for Bank Helpdesk. A kebele is cut back to its woreda |

A duplicate email or phone, a missing required field or a wrong value is
refused at once on the save, with the reason. When the email is an inactive
person's, it is `This email is already registered as PS-… (inactive). If this
is the same person, make that record Active again; if not, enter another email.`

### 2.2 Send it

```
POST /intake-form-data/finalize_intake_form_submission
request_payload: {"submission_id": "43b07261-a131-4dc9-94b6-884678e62e7e"}
```

The response says `draft_status: FINAL`, `approval_status: PENDING`. The
registry opens the approval request, whose stage is skipped, so within a second
the submission is `APPROVED` and within a few seconds the person is in the
register:

```
POST /intake-form-data/get_intake_form_submission
request_payload: {"submission_id": "43b07261-a131-4dc9-94b6-884678e62e7e"}
```

```json
{"submission_id": "43b07261-…", "draft_status": "FINAL", "approval_status": "APPROVED",
 "approved_at": "2026-12-21T18:53:12.252393", "register_ingest_process_status": "PROCESSED",
 "awe_request_id": "69f10cc…"}
```

Refusals at this step:

| Case | `response_error_message` |
|---|---|
| A2C sends another form than the admin form | `An app that acts for an organisation's admin adds people on the form "Staff added by an organisation admin" only.` |
| The role is `BANK_ADMIN` | `Role: an organisation's admin can give Bank Agent or Bank Helpdesk only. A Bank Admin is made in the registry.` |
| A section was not saved, or a required field is empty | `Cannot submit for approval. Required: …` |

### 2.3 The Staff ID and the sign-in account

The person's **Staff ID** (`PS-` and 10 digits) is given shortly after the
register write; until then the record shows a `TEMP-…` id. Read it with a search
(section 4) once `functional_record_id` starts with `PS-`. Store the record's
`internal_record_id`: it is how A2C names the person in every change.

The registry then creates the person's account in Keycloak's `partner` realm
(username = the Staff ID, attribute `partner_id` = the bank's `ORG-` ID, roles
by role) and Keycloak mails them a link to set their password, once the bank
has its `partner_id` ([keycloak-users.md](keycloak-users.md)). Nobody, A2C
included, sets or sees the password.

---

## 3. Change a person

A change is a change request on one section of the person's record, with only
the fields that change. It is applied within a few seconds, with no approval
stage.

```
POST /change-requests/create_change_request
request_payload: {
  "register_id": "9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c10",
  "tab_id": "staff_details_tab",
  "section_id": "staff_contact_section_02",
  "section_register_id": "9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c10",
  "internal_record_id": "88a7b7f0-c908-4acf-84f8-9e1e4fe5267c",
  "change_payload": [{"internal_record_id": "88a7b7f0-c908-4acf-84f8-9e1e4fe5267c",
                      "edit_action": "UPDATE", "mobile_number": "0913131313"}]
}
```

Response (trimmed): `{"change_request_id": "61eea52f-…", "approval_status": "PENDING", "created_by": "a2c"}`.
A few seconds later:

```
POST /change-requests/get_change_request
request_payload: {"change_request_id": "61eea52f-bd4a-4814-afe9-525a43d3c923"}
```

```json
{"change_request_id": "61eea52f-…", "approval_status": "APPROVED", "approved_at": "2026-12-21T18:53:26.426099"}
```

Read `approval_status`, not `awe_request_status_summary`.

**One change at a time.** Each section is its own change request, and the
registry applies a person's changes in order. When a Bank Admin changes several
things at once (name and phone, say), send the first, wait until
`get_change_request` says `APPROVED` (a second or two), then send the next. A
change sent while the previous one is not applied yet is refused, with the
reason below, and nothing is stored: send it again.

| Bank Admin action | `section_id` | Fields |
|---|---|---|
| Change the name | `staff_identity_section_01` | `first_name`, `middle_name`, `last_name` |
| Change the phone | `staff_contact_section_02` | `mobile_number` |
| Change the role (and woreda) | `staff_bank_section_03` | `role` (`BANK_AGENT` or `BANK_HELPDESK`), and the woreda fields; a change to Bank Agent must bring the woreda if the person has none |
| Disable | `staff_record_section_00` | `record_status: "INACTIVE"`, `record_status_reason` (why, up to 200 characters) |
| Enable again | `staff_record_section_00` | `record_status: "ACTIVE"` |

A new name or role reaches the person's Keycloak account at the worker's next
run (every 2 minutes in our chart, `STAFF_KEYCLOAK_RETRY_SECONDS`), and they see
it at their next sign-in. A disabled person's account is disabled at that run
too, so they can no longer sign in; enabled again, it is opened again.
A person is never deleted.

Refusals (`REQ-VAL-001`):

| Case | `response_error_message` |
|---|---|
| Any other field or section: the email, the gender, the language, the organisation | `An app that acts for an organisation's admin may change a person's name, phone, role and woreda, and status only.` |
| A new role `BANK_ADMIN` | `Role: an organisation's admin can give Bank Agent or Bank Helpdesk only. A Bank Admin is made in the registry.` |
| The person is a Bank Admin | `A Bank Admin's details are changed in the registry, not by an organisation's admin.` |
| The person has a change that is not applied yet: A2C's previous one (applied within a second or two), or an operator's waiting for approval | `This person has a change that is not applied yet. Try again once it is applied, or approved or rejected in the registry.` |
| An `ADD` or `DELETE` row | `An app that acts for an organisation's admin may update a person only, not add or delete rows.` |

The Staff register's own rules apply too, for every caller: one email and one
phone per person, Inactive needs a reason, Active again only while the bank is
Active and the phone is free. When a bank is made Inactive in the registry, its
people become Inactive with it; when it is Active again, so are those people,
and nobody who was disabled on their own account.

A changed email is not sent by A2C: the email is the sign-in, and an operator
changes it in the registry.

---

## 4. Find a person

```
POST /register-data/search_in_a_register
request_payload: {"register_id": "9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c10"}
pagination_request: {"current_page": 1, "page_size": 20, "search_text": "hanna.girma@bank.example", "sort_by": "", "filter_by": ""}
```

```json
[{"internal_record_id": "88a7b7f0-c908-4acf-84f8-9e1e4fe5267c", "functional_record_id": "PS-…",
  "record_name": "Hanna Girma Tesfaye", "last_approved_at": "2026-12-21T18:53:26.426099", "display_fields": ["…"]}]
```

`search_text` is a partial match (Staff ID, names, email, phone): keep only the
item whose email or Staff ID equals the one searched for. `record_status`
filters inactive people in or out, as for DA Services
(`"filter_by": "{\"record_status\": {\"eq\": \"INACTIVE\"}}"`).

Listing a bank's people, or the Bank Agents of a woreda for a lead, is meant to
go through the partner API's DCI search (signed with A2C's Partner Management
key). The search fields are set (organisation, role, woreda names and codes,
status, `last_approved_at`), but **the Staff register has no DCI response
template yet**, so that search answers `rjct` today. The template, and the shape
of a staff record in it, is the next piece to agree with A2C.

---

## 5. What the registry checks, and what it leaves to A2C

| | Who checks |
|---|---|
| The caller is a Bank Admin of an Active bank, and acts for their own bank | A2C |
| Which Bank Admin asked | A2C (the registry records the change requests as `a2c`) |
| Only the admin form, only Bank Agent / Bank Helpdesk, only name, phone, role, woreda and status, not a Bank Admin's record | The registry, for A2C's client |
| The bank is Active; one email and one phone per person; required fields and values | The registry, for every caller |
| The person's account, its password, its disabling | The registry and Keycloak |

## 6. Not covered yet

- **Reads through the partner API** (section 4): the Staff register's DCI
  response template.
- **The creator of a new person** shows as `Unknown` in the registry, because
  the service account's token carries no name. Giving the client's
  service-account user a first and last name in Keycloak (for example "A2C")
  makes the record show it.
- **A2C's sign-in for bank staff** through Keycloak's `partner` realm, and the
  step that binds a signed-in person to their bank by `partner_id`, are A2C's
  (Participant Registry high-level plan).
