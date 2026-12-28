# Keycloak accounts for bank staff

Bank Admins, Bank Agents and Bank Helpdesk users sign in to A2C, and call the
partner APIs, with an account in Keycloak's `partner` realm. The registry
creates that account when a staff record is approved, so nobody is onboarded
twice. The code is `participant-extension/src/openg2p_registry_participant_extension/keycloak_users.py`;
it runs in the celery worker.

It is **off by default**. Nothing changes in Keycloak until
`STAFF_KEYCLOAK_USERS_ENABLED` is `true`.

## Which records get an account

An Active staff record with its staff ID (`PS-`), whose organisation is an Active
bank (entity type Bank: every role is a bank's) and has its `partner_id`. The organisation gets its `partner_id` once it is set
up as a partner in Partner Management and the Consent Manager
([partner setup](partner-setup.md)); until then its staff wait, with no row in
the table. An account must never carry a partner the partner APIs do not know.

## What the registry creates

| Keycloak field | Value |
|---|---|
| Username | The staff ID, for example `PS-8017850697`. Keycloak stores usernames in lower case; sign-in is not case sensitive. |
| First name | The record's name |
| Last name | Father's name and grandfather's name |
| Email | The record's work email |
| Attribute `staff_id` | The staff ID: marks the account as this record's |
| Attribute `partner_id` | The organisation's partner ID (its `ORG-` ID). The Consent Manager reads it from the token, and A2C binds the person to their bank by it |
| Roles | By the record's role, from `STAFF_KEYCLOAK_ROLES`. By default Bank Admin gets `PARTNER_ADMIN`, Bank Agent and Bank Helpdesk `PARTNER_OPERATOR` (decided 18 Dec 2026; the Consent Manager accepts both alike) |
| Password | None. The registry never sets one, and no two accounts ever share one: the person sets their own through the invite mail. |

## The invite mail

Keycloak mails each account the registry has just created a link to set its
own password (Keycloak's "Update Your
Account" mail, action Update Password). The mail carries a link and no
password. The person opens the link, types a new password, and can then sign
in; the link works once, for `STAFF_KEYCLOAK_INVITE_LINK_SECONDS` (3 days by
default).

- The account has no password until then, so nobody can sign in before the
  link is used.
- Only an account created here is invited, and only once. An account Keycloak
  already had keeps its password and gets no mail, and so does every account
  made before the setting was switched on.
- A record without an email gets its account and no mail (`invite_status`
  `NO_EMAIL`); set the password in Keycloak for that person.
- The link goes to whoever reads the record's mailbox. Approvers should check
  the email on the record: a wrong address hands the account to someone else.
- The realm needs its email settings (Realm settings > Email). A mail that
  could not be sent does not undo the account; it is tried again for
  `STAFF_KEYCLOAK_RETRY_DAYS` (see "When it runs").
- `STAFF_KEYCLOAK_INVITE_EMAIL=false` switches the mail off, for a realm without
  email settings. Accounts are still created, without a password: an
  administrator sets each one in Keycloak (Users > Credentials), or sends the
  mail from there once the realm can send mail.

A username or an email Keycloak already has is not created again: the
attributes and the roles are put on that account, and its password is left
alone. One case is still invited: an account under the record's staff ID that has
nothing to sign in with (Users > Credentials is empty). An earlier run made
it and failed before its mail, for example on a role Keycloak did not have,
so once the record succeeds its row says `CREATED` and the mail is sent. An
account found by its email under another username is never mailed.

An account that already carries another record's id is not touched:
the record fails with the reason, because two people in the register share an
email. The registry refuses a shared email when a record is saved (README,
"One email and one phone number per person"), and it
compares active and inactive records, waiting submissions and change requests.
Records that shared an email before that rule are found here.

## When it runs

- Right after the platform's worker gives an approved record its staff ID.
- Every `STAFF_KEYCLOAK_RETRY_SECONDS` (default 600; the chart sets 120) it looks again for what is
  due: records without an account yet, and failures whose wait is over.
- First of all it closes the accounts of people who may no longer sign in, all
  of them in that run, however many there are.
- The rest in batches of `STAFF_KEYCLOAK_BATCH` (default 25), one run at a time across
  workers: records never tried first (oldest first), then the failures that are
  due. Switching it on in an environment that already has records creates their
  accounts batch by batch.

A failure, of an account or of a mail, is tried again after a wait that grows:
`STAFF_KEYCLOAK_RETRY_SECONDS` (not less than 2 minutes), then 5 minutes, 15
minutes, 1 hour, 3 hours, and every 6 hours after that, for
`STAFF_KEYCLOAK_RETRY_DAYS` (default 7). After that it is left for an
administrator ("Seeing what happened"). A mail server down for an afternoon, or
a right missing for a day, loses nobody: the next try after the repair goes
through.

One record never holds up the others. When Keycloak refuses a record's request
(403, or a 5xx), that record fails with the reason and the run goes on to the
next one. Three such refusals in a row are Keycloak's trouble, not the
records': the run stops there and the next one carries on. When Keycloak cannot
be reached at all, or gives the service account no token, no record is touched
and no try is counted.

An approval never waits for Keycloak and never fails because of it.

## A person who is made inactive

The account follows the record's status (the record header in the registry,
README "Active and inactive"). At its next run, so within
`STAFF_KEYCLOAK_RETRY_SECONDS`:

- The account of a person who is no longer active is **disabled** and its
  sessions are ended: no new sign-in, and no new token for a session that was
  open. Nothing is deleted: the account keeps its roles and its password.
- When the person is made active again, the account is **enabled** again. Only
  an account this code disabled is enabled: one an administrator disabled by
  hand stays as they left it.
- An account that is not the record's own is left alone. That is an account
  found by its email under another username when the record was linked: it may
  be someone's login for other work. The row says so in `account_error`.

The row of the record in `staff_keycloak_users` keeps it: `account_closed` (true
while this code holds the account disabled), `account_error` (what Keycloak
said when the last try failed, or why the account was left alone) and
`account_at`. A try that Keycloak refuses is made again after 15 minutes.
`STAFF_KEYCLOAK_FOLLOW_STATUS=false` switches this off.

### An organisation that is made inactive

Its active staff are made Inactive with it, in the approval of that change, and
their accounts are disabled at the next run. Each person's record says why.
Each also gets an approved change request of their own, with the organisation's
approvers, so their Version History shows the change. These count in the
portal's number of approved change requests.

When the organisation is made Active again, the people who went with it are
Active again and their accounts are enabled. Someone made Inactive on their own
account, before or while the organisation was Inactive, stays so. Someone whose
phone number was taken in the meantime stays Inactive too: the reason on their
record names who has it. Change the number, then make them Active.

What was sent while the organisation was Active and is approved after it is
Inactive cannot open an account: a new staff member is written as Inactive, and
comes back with the organisation; a change that makes a person Active is refused.

As a safeguard the worker reads the organisation's status as well: an account is
never open while its organisation is not active, whatever the person's record says.
A token a person already holds for the partner APIs works until it expires.

```sql
-- People who are not active and whose account is still open, or could not be closed:
SELECT d.functional_record_id, d.record_status, k.account_closed, k.account_error, k.account_at
FROM g2p_register_staffs d JOIN staff_keycloak_users k ON k.internal_record_id = d.internal_record_id
WHERE d.record_status <> 'ACTIVE' AND (NOT k.account_closed OR k.account_error IS NOT NULL);
```

## A changed role

When a staff member's role changes (a change request in the registry), the
next run takes from the account the roles of the old role that the new one does
not have, and gives those of the new one. The person gets them at their next
sign-in. A failure is recorded in `account_error` and tried again after 15
minutes. A person who moves to another bank gets a new staff record, so an
account's `partner_id` never changes.

## A changed name

A change of name in the register (an operator's change request, or a Bank
Admin's from A2C) is carried to the account the same way: the next run sets its
first name and last name again (the first name, and the father's and
grandfather's names). A2C reads the name from the token, so the person sees it
at their next sign-in. The name the account holds is kept in `name_given`; an
account made before that column existed takes its record's name at the first
run, and only a later change is carried.

## A changed email

The work email is the sign-in. An operator changes it in the registry; once the
change is approved, the next run sets it on the account, and the person signs in
with the new one. Their password, roles and links stay the same, and no mail is
sent, so tell the person. Someone who has not set a password yet gets the invite
mail again, at the new address. A2C cannot change an email
(`docs/a2c-staff-api.md`).

The email the account holds is kept in `email_given`. An account made before
that column existed is compared with Keycloak once, so one that still has an old
email is corrected at the first run. An account found by its email under another
username may be the person's own login for other work: its email is left as it
is, and `account_error` says so.

When another account has the new email, Keycloak refuses it: the register shows
the new email, the person still signs in with the old one, and `account_error`
says why. The registry refuses an email another person in it has, inactive
people included, so the holder is an account the registry did not make, or a
record that shared an email before that rule. Change the email on that account;
the change is tried again after 15 minutes.

An inactive person keeps their email: their account is disabled, not removed.
To give the email to someone else, an operator first changes it on the inactive
record, and the next run sets it on the disabled account. If that person has no
password yet, their invite waits until they are active again.

```sql
-- Staff whose account does not have their email yet, and why:
SELECT d.functional_record_id, k.email_given, d.email, k.account_error, k.account_at
FROM g2p_register_staffs d JOIN staff_keycloak_users k ON k.internal_record_id = d.internal_record_id
WHERE k.keycloak_user_id IS NOT NULL
  AND lower(btrim(d.email)) IS DISTINCT FROM k.email_given;
```

## What an administrator sets up once

1. **A client of the partner realm** for the registry (locally
   `participant-registry-users`), confidential, with a service account. Give the
   service account these roles of the client `realm-management`:
   `manage-users`, `view-users`, `query-users`, `view-realm` (needed to give
   the partner roles, which are realm roles) and `view-clients` (needed to
   give client roles). Its secret goes in `STAFF_KEYCLOAK_CLIENT_SECRET`.
2. **The attributes** `staff_id` and `partner_id` in the realm's user profile
   (Realm settings → User profile), with edit permission for **admin only**. A
   user who could edit them could point their account at another person, or
   another bank. With `partnerRealm.enabled` the chart adds the missing ones
   after every install and upgrade (`templates/partner-realm.yaml`), and warns
   in its log when users may edit one that was there already.
3. **The token.** For the Consent Manager and A2C to find `partner_id` in the
   token, the client people sign in with needs a "User attribute" mapper for
   it. `partnerRealm.tokenClaims` names that client and the attribute, and the
   same job adds the mapper: `{partner-portal: [partner_id]}`. The client is
   made by the keycloak-init of commons-services, as `staff-portal` is in the
   `staff` realm. `partnerRealm.clientRoles` adds missing roles to a client the
   same way, such as the A2C roles of bank staff on `a2c-service`.
4. **The partner roles** `PARTNER_OPERATOR` and `PARTNER_ADMIN` in the realm.
   `partnerRealm.enabled` adds these too when missing.
5. **The realm's email settings** (Realm settings → Email), by hand: Keycloak
   keeps them per realm, so those of another realm are not used here.
6. **Settings of the celery worker** (Helm: `registry.celeryWorker.envVars`):

| Setting | Meaning |
|---|---|
| `STAFF_KEYCLOAK_USERS_ENABLED` | `true` to switch it on |
| `STAFF_KEYCLOAK_TOKEN_URL`, `STAFF_KEYCLOAK_CLIENT_ID`, `STAFF_KEYCLOAK_CLIENT_SECRET` | The partner realm client of step 1 |
| `STAFF_KEYCLOAK_ADMIN_URL` | `https://<keycloak>/admin/realms/partner`; by default taken from the token URL |
| `STAFF_KEYCLOAK_ROLES` | JSON, role code → roles; `*` is every role. A role is `client-id:Role name` or a realm role, for example `{"BANK_ADMIN": ["PARTNER_ADMIN", "a2c:Bank Admin"], "BANK_AGENT": ["PARTNER_OPERATOR", "a2c:Bank Agent"]}`. Not set: the default above. Write a name as Keycloak has it. A name that differs only in upper and lower case is still found, with a warning in the worker's log |
| `STAFF_KEYCLOAK_INVITE_EMAIL` | On unless `false`: Keycloak mails each new account a link to set its own password (see "The invite mail"). Needs the realm's email settings. |
| `STAFF_KEYCLOAK_FOLLOW_STATUS` | On unless `false`: the account of a person who is made inactive is disabled, and enabled again when they are active again (see "A person who is made inactive") |
| `STAFF_KEYCLOAK_INVITE_ACTIONS` | Default `UPDATE_PASSWORD`; comma separated Keycloak required actions, for example `UPDATE_PASSWORD,VERIFY_EMAIL` |
| `STAFF_KEYCLOAK_INVITE_LINK_SECONDS` | How long the link works. Default 259200 (3 days) |
| `STAFF_KEYCLOAK_INVITE_CLIENT_ID`, `STAFF_KEYCLOAK_INVITE_REDIRECT_URI` | Optional, both together: where the person lands after the link, a client of the realm and one of its valid redirect URIs |
| `STAFF_KEYCLOAK_STAFF_ATTRIBUTE`, `STAFF_KEYCLOAK_PARTNER_ATTRIBUTE` | Defaults `staff_id` and `partner_id` |
| `STAFF_KEYCLOAK_BATCH`, `STAFF_KEYCLOAK_RETRY_SECONDS` | Defaults 25 and 600: records per run, and how often it looks again (also the first wait after a failure) |
| `STAFF_KEYCLOAK_RETRY_DAYS` | Default 7: for how long a failure is tried again, with growing waits |
| `STAFF_KEYCLOAK_MAX_ATTEMPTS` | Not set by default: the number of tries follows from the two settings above (34 with 120 seconds and 7 days). Set it only to cap the tries |

## Seeing what happened

The table `staff_keycloak_users` in the registry database has one row per record:

| Column | Meaning |
|---|---|
| `status` | `CREATED` (a new account), `LINKED` (an account Keycloak already had), `FAILED` |
| `keycloak_user_id` | The account's id in Keycloak |
| `attempts`, `last_error`, `updated_at` | For a failure: how often it was tried, why, and when |

A record still failing after `STAFF_KEYCLOAK_RETRY_DAYS` is not tried again; to
retry it, delete its row. Common reasons:

| `last_error` | What to do |
|---|---|
| `Keycloak did not keep the attribute 'staff_id': add it to the realm's user profile` | Step 2 above |
| `Keycloak has no role ...` / `Keycloak has no client ...` | Correct `STAFF_KEYCLOAK_ROLES`, or create the role. The record is tried again by itself and the person then gets the invite mail |
| `Keycloak has no role ..., and more than one that differs only in upper and lower case (...)` | Write the role's name in `STAFF_KEYCLOAK_ROLES` exactly as Keycloak has it |
| `the Keycloak account '...' already belongs to another record (...): two people cannot share an email` | Correct the email of one of the two records, then delete the failed row |
| `Keycloak refused the user (400): ...` | The record's name or email does not pass the realm's user profile rules |
| `POST /users answered 500: ...` (or another request) | Keycloak failed on this record's request; what it said follows the colon. If every record shows it, look at Keycloak itself |
| `the service account may not ... (403): it needs the realm-management roles ...` | Give the service account the roles of step 1 (`GET /roles/...` refused: `view-realm` is missing) |

The invite mail has its own columns on the same row: `invite_status`
(`PENDING`, `SENT`, `FAILED`, `NO_EMAIL`; empty for an account that is not
invited), `invite_attempts`, `invite_error` and `invite_at`. A failed mail is
tried again by the same growing waits, for `STAFF_KEYCLOAK_RETRY_DAYS`; to send
one again after that, set its `invite_status` to `PENDING` and
`invite_attempts` to 0 (or send it from Keycloak: Users > Credentials >
Credential reset).

| `invite_error` | What to do |
|---|---|
| `... execute-actions-email answered 500: ...` | The realm has no working email settings, or the mail server refused the mail; what Keycloak said follows the colon |
| `the service account may not PUT ... (403)` | The service account lacks `manage-users` |
| `Keycloak did not send the invite mail (400): ...` | The account has no email, or is disabled |

When Keycloak cannot be reached, or gives the service account no token, no
row of a record is written and no try is counted: the worker log says
`Keycloak users: stopped, ...`, the next run tries again, and the reason is
kept in the one row of the table `staff_keycloak_runs`:

| Column | Meaning |
|---|---|
| `last_run_at`, `last_ok_at` | The last run, and the last run that did not stop |
| `stopped_reason` | Why the last run stopped; empty when it did not |
| `stopped_since` | Since when the runs have been stopping |

The same row says so when a run stopped because Keycloak refused three records
(or three mails) in a row. Three questions answer "why did this person get no
account or no mail":

```sql
-- 1. Are the runs stopping, since when, and why?
SELECT last_run_at, last_ok_at, stopped_since, stopped_reason FROM staff_keycloak_runs;

-- 2. What is failing now, and what was given up (compare attempts with the number of tries)?
SELECT functional_record_id, status, attempts, last_error, updated_at,
       invite_status, invite_attempts, invite_error, invite_at
FROM staff_keycloak_users
WHERE status = 'FAILED' OR invite_status = 'FAILED'
ORDER BY updated_at;

-- 3. Approved staff with no row yet, and whether their bank has its partner_id (they wait for it):
SELECT d.functional_record_id, d.created_at, o.functional_record_id AS bank, o.partner_id
FROM g2p_register_staffs d
LEFT JOIN g2p_register_organisations o ON o.functional_record_id = d.organisation_id
LEFT JOIN staff_keycloak_users k ON k.internal_record_id = d.internal_record_id
WHERE d.record_status = 'ACTIVE' AND d.functional_record_id NOT LIKE 'TEMP-%' AND k.internal_record_id IS NULL;
```

## Not covered

- Accounts are not removed.

## Local stack

`docker/local-dev/keycloak-init.sh` makes a `partner` realm with the partner
roles, the `staff_id` and `partner_id` attributes, the client
`participant-registry-users` with its rights, a client `partner-local` to sign
in with (password grant) whose token carries `partner_id`, and points the
realm's email settings at the local mail catcher (`mailpit`). `docker-compose.yml` switches the worker's setting on. The
invite mails never leave the machine: read them, and open their links, at
http://localhost:8025.
