# Partner setup: an approved organisation in Partner Management and the Consent Manager

A bank's staff ask a farmer for consent, and then pull the farmer's data, with their own sign-in. For that, the bank
must exist in three places, all under one partner ID:

| Where | What | Made by |
|---|---|---|
| Partner Management | The partner and a public key | This registry, when the organisation is approved |
| Consent Manager | The bank's binding to the aggregation layer, with its policy: purposes, and which registries' data (scope ids) | This registry, the same way |
| Keycloak `partner` realm | An account per staff member, carrying the partner ID | This registry's Keycloak worker ([keycloak-users.md](keycloak-users.md)) |

The partner ID is the organisation's `ORG-` ID, the same everywhere: Partner Management's `partner_id`, the Consent
Manager's `audience` and `partner_mgmt_id`, and the `partner_id` attribute of each staff account. The code is
`participant-extension/src/openg2p_registry_participant_extension/partner_setup.py`; it runs in the celery worker.

Only an organisation of entity type Bank is set up: the policy is for a bank's work.

It is **off by default**. Nothing changes in either service until `PARTNER_SETUP_ENABLED` is `true`.

## What happens when a bank is approved

After the platform's worker gives the organisation its `ORG-` ID:

1. **Partner Management.** The registry files an onboarding request for the partner, named by the organisation's
   legal name, and approves it with its own service account. The organisation was already approved in the
   registry's two stages, so nobody approves it a third time (decided 18 Dec 2026).
2. **The key.** Partner Management takes no partner without a public key. Bank staff sign nothing (they call with a
   token and a consent ID), so the registry makes a key and does not keep its private half: the key `<ORG-ID>-registry`,
   ES256, which nobody can sign with. A bank that will sign its own requests later gets its real key through a key
   update in Partner Management.
3. **The Consent Manager.** The registry makes the bank's binding (`PARTNER_SETUP_CM_BINDING`) and sends its
   policy. The Consent Manager allows one binding per partner, and banks pull farmer data through the Aggregation API,
   so the binding is to the aggregation layer (`aggregation_layer`), and the registries are named in the scope ids. On dev and staging the Consent Manager's approval step is off, so the policy
   is in force at once. If it is switched on, the policy waits there for the Consent Manager's approvers; the
   registry does not approve it.
4. **The partner ID.** Last, the registry writes the organisation's `partner_id`, shown in the record header. It
   is never changed after that. The organisation's staff get their accounts from then on.

Run again, it changes nothing: a partner that exists is left, a binding that exists is reused, and a policy is sent
only when it differs from the one in force (every send makes a new policy version in the Consent Manager). A bank
already bound to another controller is not touched: the row fails with the reason, for a Consent Manager
administrator. A changed `PARTNER_SETUP_CM_BINDING` reaches banks set up later; for one already set up, delete its row (below) and it is
set up again with the new policy.

## An organisation that stops being active

The partner is disabled in Partner Management and its binding is suspended in the Consent Manager. When the
organisation is active again, both are enabled again. Its staff are made Inactive with it, and their accounts are
disabled ([keycloak-users](keycloak-users.md), "An organisation that is made inactive").

## The policy

`PARTNER_SETUP_CM_BINDING` is one JSON object. `controller_id` is the aggregation layer as the Consent Manager knows
it (the Aggregation API's `AGGREGATION_LAYER_CM_DATA_CONTROLLER`, `aggregation_layer` on dev); every other key is the
Consent Manager's policy, sent as it is (see its `PUT /consent/v1/partners/{id}/policy`). Scope ids are
`<registryCode>.<block>`, as the Aggregation API's catalog names them. For now every bank gets A2C's policy on dev
(decided 18 Dec 2026): A2C's purposes, every block of the farmer, livestock and crop registries, and a one-time code
from the farmer:

```json
{"controller_id": "aggregation_layer",
 "allowed_purposes": ["loan_origination", "subsidy_verification", "credit-assessment"],
 "allowed_data_scopes": ["FARMER_REGISTRY.farmer_personal_details", "FARMER_REGISTRY.family_details", "...",
                         "LIVESTOCK_REGISTRY.livestock_details", "...", "CROPSOWN_REGISTRY.crop_sown_details", "..."],
 "required_auth_method": "otp"}
```

The full value is in `helm/openg2p-participant-registry/values.yaml` and `docker-compose.yml`. ATI can change it
without a release.

## What an administrator sets up once

1. **The service account's roles.** The worker calls both services as the staff-realm client it already uses for
   Master Data (`REGISTRY_CELERY_WORKERS_MASTER_DATA_CLIENT_ID`; another one can be named with
   `PARTNER_SETUP_TOKEN_URL`, `PARTNER_SETUP_CLIENT_ID` and `PARTNER_SETUP_CLIENT_SECRET`). Its token must carry
   Partner Management's `partner_manager` and the Consent Manager's `CONSENT_MANAGER_ADMIN` (realm roles, or client
   roles of the client each service names). `CONSENT_MANAGER_ADMIN` is broad: hold this client's secret as tightly
   as an administrator's.
2. **Settings of the celery worker** (Helm: `registry.celeryWorker.envVars`):

| Setting | Meaning |
|---|---|
| `PARTNER_SETUP_ENABLED` | `true` to switch it on |
| `PARTNER_SETUP_PM_URL` | Partner Management's admin API (its staff portal API) |
| `PARTNER_SETUP_CM_URL` | The Consent Manager's API |
| `PARTNER_SETUP_CM_BINDING` | The binding and its policy (above) |
| `PARTNER_SETUP_TOKEN_URL`, `PARTNER_SETUP_CLIENT_ID`, `PARTNER_SETUP_CLIENT_SECRET` | Only when the account is not the Master Data client |
| `PARTNER_SETUP_BATCH` | Default 10: organisations per run |
| `PARTNER_SETUP_RETRY_SECONDS`, `PARTNER_SETUP_RETRY_DAYS` | Defaults 600 and 7: how often it looks again, and for how long a failure is tried again with growing waits (the Keycloak worker's plan) |

## Seeing what happened

The table `partner_setups` in the registry database has one row per organisation:

| Column | Meaning |
|---|---|
| `status` | `DONE` or `FAILED` |
| `attempts`, `last_error`, `updated_at` | For a failure: how often it was tried, why, and when |
| `cm_bindings` | The Consent Manager's id of the binding, by controller |
| `closed`, `close_error`, `close_at` | Whether this code disabled the partner because the organisation is not active, and what went wrong when that last failed |

A failure keeps what was made: the next try finds it and goes on. To set an organisation up again, delete its row.

| `last_error` | What to do |
|---|---|
| `... answered 401` / `answered 403: the service account needs partner_manager and CONSENT_MANAGER_ADMIN` | Step 1 above |
| `... waits in Partner Management with no open onboarding request (rejected there?)` | A partner manager rejected it; decide there, then delete the row |
| `the Consent Manager refused the policy ...` | What the Consent Manager said follows; usually a value in `PARTNER_SETUP_CM_BINDING` |
| `... is bound to '...' in the Consent Manager, not '...'` | The bank already has a binding to another controller; a Consent Manager administrator decides, then delete the row |
| `settings missing: ...` | The named settings are empty |

## Local stack

`docker-compose.yml` builds Partner Management's admin API and the Consent Manager's API from their repositories at
pinned commits (the cluster images are in a private registry), on ports 8151 and 8152, with their databases in the
local Postgres. `docker/local-dev/keycloak-init.sh` gives `participant-registry-backend` the two admin roles and makes
the `partner` realm. Partner setup and the staff accounts are on.
