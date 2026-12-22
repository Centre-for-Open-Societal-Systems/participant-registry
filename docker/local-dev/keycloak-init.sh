#!/usr/bin/env bash
# Idempotently create the "staff" Keycloak realm, OIDC clients, roles, and
# demo users needed to run the DA Registry locally. Safe to re-run.
#
# Trimmed from openg2p-developer's multi-product keycloak-init.sh down to
# just what participant-registry needs: the IAM SSO client, the DA staff
# portal client + its roles, the AWE admin client + resolver, and three
# demo users (staff, plus the two AWE approvers seeded in awe_meta_data).
set -euo pipefail

KEYCLOAK_URL="${KEYCLOAK_URL:-http://keycloak:8080}"
KEYCLOAK_ADMIN="${KEYCLOAK_ADMIN:-admin}"
KEYCLOAK_ADMIN_PASSWORD="${KEYCLOAK_ADMIN_PASSWORD:-admin}"
KEYCLOAK_REALM="${KEYCLOAK_REALM:-staff}"
IAM_STAFF_PORT="${IAM_STAFF_PORT:-8120}"
DA_REGISTRY_UI_PORT="${DA_REGISTRY_UI_PORT:-3101}"
AWE_UI_PORT="${AWE_UI_PORT:-8131}"
KEYCLOAK_IAM_CLIENT_SECRET="${KEYCLOAK_IAM_CLIENT_SECRET:-dev-iam-staff-secret}"
KEYCLOAK_AWE_RESOLVER_CLIENT_SECRET="${KEYCLOAK_AWE_RESOLVER_CLIENT_SECRET:-dev-awe-resolver-secret}"
KEYCLOAK_DA_BACKEND_CLIENT_SECRET="${KEYCLOAK_DA_BACKEND_CLIENT_SECRET:-dev-da-backend-secret}"
KEYCLOAK_DEV_USER="${KEYCLOAK_DEV_USER:-staff}"
KEYCLOAK_DEV_PASSWORD="${KEYCLOAK_DEV_PASSWORD:-staff}"
# AWE demo approvers (Stage 1 / Stage 2) — matches awe_meta_data/30_approver_rule.sql.
KEYCLOAK_AWE_APPROVER_PASSWORD="${KEYCLOAK_AWE_APPROVER_PASSWORD:-pass}"
AWE_APPROVER_ROLES=(
  "Operations Administrator"
  "Technical Administrator"
)

# Registry staff portal client roles — keep in sync with the roles referenced
# by g2p_register_sections.sql / the staff portal's permission checks.
REGISTRY_STAFF_CLIENT_ROLES=(
  "Intake Officer"
  "Intake Validator"
  "Data Editor"
  "Data Validator"
  "Data Supervisor"
  "Integration Manager"
  "Operations Administrator"
  "Schema Designer"
  "Integration Specialist"
  "Reference Data Specialist"
  "Technical Administrator"
)

KCADM="${KCADM:-/opt/keycloak/bin/kcadm.sh}"

wait_for_keycloak() {
  local host="${KEYCLOAK_HOST:-keycloak}"
  local port="${KEYCLOAK_PORT:-8080}"
  local attempt

  for attempt in $(seq 1 60); do
    if (echo >"/dev/tcp/${host}/${port}") >/dev/null 2>&1; then
      return 0
    fi
    sleep 2
  done
  echo "Keycloak did not become ready at ${KEYCLOAK_URL}" >&2
  return 1
}

kc_login() {
  "${KCADM}" config credentials \
    --server "${KEYCLOAK_URL}" \
    --realm master \
    --user "${KEYCLOAK_ADMIN}" \
    --password "${KEYCLOAK_ADMIN_PASSWORD}" >/dev/null
}

realm_exists() {
  "${KCADM}" get "realms/${KEYCLOAK_REALM}" >/dev/null 2>&1
}

ensure_realm() {
  if realm_exists; then
    echo "[keycloak-init] Realm '${KEYCLOAK_REALM}' already exists"
    return 0
  fi

  echo "[keycloak-init] Creating realm '${KEYCLOAK_REALM}' ..."
  "${KCADM}" create realms \
    -s "realm=${KEYCLOAK_REALM}" \
    -s enabled=true \
    -s sslRequired=none \
    -s registrationAllowed=false \
    -s loginWithEmailAllowed=true \
    -s duplicateEmailsAllowed=false \
    -s resetPasswordAllowed=true \
    -s editUsernameAllowed=false \
    -s bruteForceProtected=false
}

client_internal_id() {
  local client_id="$1"
  "${KCADM}" get clients -r "${KEYCLOAK_REALM}" -q "clientId=${client_id}" --fields id 2>/dev/null \
    | sed -n 's/.*"id"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p' \
    | head -1
}

ensure_client() {
  local client_id="$1"
  shift
  local internal_id
  internal_id="$(client_internal_id "${client_id}" || true)"

  if [[ -z "${internal_id}" ]]; then
    echo "[keycloak-init]   + client ${client_id}"
    "${KCADM}" create clients -r "${KEYCLOAK_REALM}" -s "clientId=${client_id}" "$@"
  else
    echo "[keycloak-init]   ~ client ${client_id}"
    "${KCADM}" update "clients/${internal_id}" -r "${KEYCLOAK_REALM}" "$@"
  fi
}

ensure_client_role() {
  local client_id="$1"
  local role_name="$2"
  local client_uuid
  client_uuid="$(client_internal_id "${client_id}")"
  [[ -n "${client_uuid}" ]] || return 0

  if "${KCADM}" get "clients/${client_uuid}/roles/${role_name}" -r "${KEYCLOAK_REALM}" >/dev/null 2>&1; then
    return 0
  fi

  echo "[keycloak-init]   + client role ${client_id}/${role_name}"
  "${KCADM}" create "clients/${client_uuid}/roles" -r "${KEYCLOAK_REALM}" -s "name=${role_name}" >/dev/null 2>&1 || true
}

assign_client_role() {
  local username="$1"
  local client_id="$2"
  local role_name="$3"

  if ! "${KCADM}" get users -r "${KEYCLOAK_REALM}" -q "username=${username}" -q "exact=true" --fields id >/dev/null 2>&1; then
    return 0
  fi

  "${KCADM}" add-roles \
    -r "${KEYCLOAK_REALM}" \
    --uusername "${username}" \
    --cclientid "${client_id}" \
    --rolename "${role_name}" >/dev/null 2>&1 || true
}

group_internal_id() {
  local group_name="$1"
  "${KCADM}" get groups -r "${KEYCLOAK_REALM}" -q "search=${group_name}" -q "exact=true" --fields id,name 2>/dev/null \
    | sed -n 's/.*"id"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p' \
    | head -1
}

ensure_group_with_client_roles() {
  # ensure_group_with_client_roles <group name> <client id> [<role> ...]
  # Creates the group when missing and grants it the client roles; members
  # get the roles through the group. Idempotent.
  local group_name="$1"
  local client_id="$2"
  shift 2

  if [[ -z "$(group_internal_id "${group_name}")" ]]; then
    echo "[keycloak-init]   + group ${group_name}"
    "${KCADM}" create groups -r "${KEYCLOAK_REALM}" -s "name=${group_name}" >/dev/null
  else
    echo "[keycloak-init]   ~ group ${group_name}"
  fi

  (( $# )) || return 0
  local args=()
  for role in "$@"; do
    args+=(--rolename "${role}")
  done
  "${KCADM}" add-roles -r "${KEYCLOAK_REALM}" --gname "${group_name}" \
    --cclientid "${client_id}" "${args[@]}" >/dev/null 2>&1 || true
}

assign_realm_management_role() {
  local service_account_username="$1"
  local role_name="$2"

  "${KCADM}" add-roles \
    -r "${KEYCLOAK_REALM}" \
    --uusername "${service_account_username}" \
    --cclientid realm-management \
    --rolename "${role_name}" >/dev/null 2>&1 || true
}

ensure_user_profile_attribute() {
  # ensure_user_profile_attribute <name> <display name>
  # Adds an attribute to the realm's user profile that only an administrator
  # (and so the registry's service account) can see and change: a user must
  # not be able to point their own account at another record.
  local name="$1"
  local display="$2"
  local profile

  profile="$("${KCADM}" get users/profile -r "${KEYCLOAK_REALM}" 2>/dev/null | tr -d '\n')" || return 0
  case "${profile}" in
    *"\"name\" : \"${name}\""*|*"\"name\":\"${name}\""*) return 0 ;;
  esac
  printf '%s' "${profile}" \
    | sed "s/\"attributes\"[[:space:]]*:[[:space:]]*\[/\"attributes\" : [ {\"name\":\"${name}\",\"displayName\":\"${display}\",\"permissions\":{\"view\":[\"admin\"],\"edit\":[\"admin\"]},\"multivalued\":false}, /" \
    > /tmp/user-profile.json
  "${KCADM}" update users/profile -r "${KEYCLOAK_REALM}" -f /tmp/user-profile.json >/dev/null 2>&1 || true
}

ensure_user() {
  # ensure_user <username> <password> <email> <firstName> <lastName>
  local username="$1"
  local password="$2"
  local email="$3"
  local first_name="$4"
  local last_name="$5"
  local user_id

  # Keycloak's username query is a substring match by default (exact=true
  # is required for an exact match) — without it, looking up "admin" can
  # match unrelated users like "service-account-awe-admin-resolver" and
  # cause this function to silently skip creating the real user.
  user_id="$("${KCADM}" get users -r "${KEYCLOAK_REALM}" -q "username=${username}" -q "exact=true" --fields id 2>/dev/null \
    | sed -n 's/.*"id"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p' \
    | head -1)"

  if [[ -z "${user_id}" ]]; then
    echo "[keycloak-init] Creating user '${username}'"
    "${KCADM}" create users -r "${KEYCLOAK_REALM}" \
      -s "username=${username}" \
      -s enabled=true \
      -s "email=${email}" \
      -s emailVerified=true \
      -s "firstName=${first_name}" \
      -s "lastName=${last_name}"
  else
    echo "[keycloak-init] User '${username}' already exists"
  fi

  "${KCADM}" set-password -r "${KEYCLOAK_REALM}" \
    --username "${username}" \
    --new-password "${password}" \
    --temporary=false
}

ensure_dev_user() {
  ensure_user \
    "${KEYCLOAK_DEV_USER}" \
    "${KEYCLOAK_DEV_PASSWORD}" \
    "${KEYCLOAK_DEV_USER}@localhost" \
    "Local" \
    "Developer"

  for role in "${REGISTRY_STAFF_CLIENT_ROLES[@]}"; do
    assign_client_role "${KEYCLOAK_DEV_USER}" "participant-registry-staff-portal" "${role}"
  done

  assign_client_role "${KEYCLOAK_DEV_USER}" "awe-admin-portal" "AWE_ADMIN"
}

# Staff-realm admin login, distinct from the Keycloak master-realm bootstrap
# admin (KC_BOOTSTRAP_ADMIN_USERNAME/PASSWORD, master realm only — can't log
# into the staff portal at all). This one is a real staff-portal user with
# every role, seeded as an additional AWE approver (see awe_meta_data).
KEYCLOAK_STAFF_ADMIN_USER="${KEYCLOAK_STAFF_ADMIN_USER:-admin}"
KEYCLOAK_STAFF_ADMIN_PASSWORD="${KEYCLOAK_STAFF_ADMIN_PASSWORD:-admin}"

ensure_staff_admin_user() {
  ensure_user \
    "${KEYCLOAK_STAFF_ADMIN_USER}" \
    "${KEYCLOAK_STAFF_ADMIN_PASSWORD}" \
    "${KEYCLOAK_STAFF_ADMIN_USER}@localhost" \
    "Staff" \
    "Admin"

  for role in "${REGISTRY_STAFF_CLIENT_ROLES[@]}"; do
    assign_client_role "${KEYCLOAK_STAFF_ADMIN_USER}" "participant-registry-staff-portal" "${role}"
  done

  assign_client_role "${KEYCLOAK_STAFF_ADMIN_USER}" "awe-admin-portal" "AWE_ADMIN"
}

# AWE seeded policies use alex.carter (Stage 1) and nina.patel (Stage 2).
ensure_awe_approver_users() {
  local username role

  echo "[keycloak-init] Ensuring AWE approver users (Op Admin + Tech Admin) ..."

  ensure_user "alex.carter" "${KEYCLOAK_AWE_APPROVER_PASSWORD}" \
    "alex.carter@email.com" "Alex" "Carter"
  ensure_user "nina.patel" "${KEYCLOAK_AWE_APPROVER_PASSWORD}" \
    "nina.patel@email.com" "Nina" "Patel"

  for username in alex.carter nina.patel; do
    for role in "${AWE_APPROVER_ROLES[@]}"; do
      assign_client_role "${username}" "participant-registry-staff-portal" "${role}"
    done
  done
}

# Three demo users for the two-level approval, one role each (password
# KEYCLOAK_DA_DEMO_PASSWORD, default "pass"):
#   da.officer    Intake Officer + Data Editor   enters / imports DAs
#   da.validator  Intake Validator + Data Validator   approves Stage 1
#   da.approver   Operations Administrator   approves Stage 2 (and Stage 1)
KEYCLOAK_DA_DEMO_PASSWORD="${KEYCLOAK_DA_DEMO_PASSWORD:-pass}"
ensure_da_demo_users() {
  ensure_user "da.officer" "${KEYCLOAK_DA_DEMO_PASSWORD}" "da.officer@localhost" "Intake" "Officer"
  assign_client_role "da.officer" "participant-registry-staff-portal" "Intake Officer"
  assign_client_role "da.officer" "participant-registry-staff-portal" "Data Editor"
  ensure_user "da.validator" "${KEYCLOAK_DA_DEMO_PASSWORD}" "da.validator@localhost" "Woreda" "Validator"
  assign_client_role "da.validator" "participant-registry-staff-portal" "Intake Validator"
  assign_client_role "da.validator" "participant-registry-staff-portal" "Data Validator"
  ensure_user "da.approver" "${KEYCLOAK_DA_DEMO_PASSWORD}" "da.approver@localhost" "Operations" "Approver"
  assign_client_role "da.approver" "participant-registry-staff-portal" "Operations Administrator"
}

ensure_awe_clients() {
  ensure_client "awe-admin-portal" \
    -s enabled=true \
    -s publicClient=true \
    -s standardFlowEnabled=true \
    -s directAccessGrantsEnabled=true \
    -s 'redirectUris=["http://localhost:'"${AWE_UI_PORT}"'/*"]' \
    -s 'webOrigins=["http://localhost:'"${AWE_UI_PORT}"'"]'

  ensure_client_role "awe-admin-portal" "AWE_ADMIN"
  ensure_client_role "awe-admin-portal" "AWE_VIEWER"

  ensure_client "awe-admin-resolver" \
    -s enabled=true \
    -s publicClient=false \
    -s secret="${KEYCLOAK_AWE_RESOLVER_CLIENT_SECRET}" \
    -s serviceAccountsEnabled=true \
    -s standardFlowEnabled=false \
    -s directAccessGrantsEnabled=false

  for role in view-users view-clients query-groups; do
    assign_realm_management_role "service-account-awe-admin-resolver" "${role}"
  done
}

echo "[keycloak-init] Waiting for Keycloak at ${KEYCLOAK_URL} ..."
wait_for_keycloak
kc_login
ensure_realm

# Local only: the realm sends its mail (the invite a new account gets, with the
# link to set its password) to the mail catcher of docker-compose.yml. Set on
# every run, so a realm made before this gets it too.
echo "[keycloak-init] Pointing the realm's email at the local mail catcher (${KEYCLOAK_SMTP_HOST:-mailpit}) ..."
"${KCADM}" update "realms/${KEYCLOAK_REALM}" \
  -s "smtpServer={\"host\":\"${KEYCLOAK_SMTP_HOST:-mailpit}\",\"port\":\"${KEYCLOAK_SMTP_PORT:-1025}\",\"from\":\"noreply@participant-registry.local\",\"fromDisplayName\":\"DA registry (local)\",\"auth\":\"false\",\"ssl\":\"false\",\"starttls\":\"false\"}"

echo "[keycloak-init] Ensuring OIDC clients in realm '${KEYCLOAK_REALM}' ..."

# IAM Staff Portal API — confidential client used for the browser SSO code flow.
IAM_POST_LOGOUT_REDIRECT_URIS="http://localhost:${DA_REGISTRY_UI_PORT}/*##http://localhost:${IAM_STAFF_PORT}/auth/callback"
IAM_CLIENT_ATTRIBUTES="$(printf '{"post.logout.redirect.uris":"%s"}' "${IAM_POST_LOGOUT_REDIRECT_URIS}")"
ensure_client "iam-staff-portal" \
  -s enabled=true \
  -s publicClient=false \
  -s secret="${KEYCLOAK_IAM_CLIENT_SECRET}" \
  -s standardFlowEnabled=true \
  -s directAccessGrantsEnabled=true \
  -s serviceAccountsEnabled=false \
  -s 'redirectUris=["http://localhost:'"${IAM_STAFF_PORT}"'/auth/callback","http://localhost:'"${DA_REGISTRY_UI_PORT}"'/*"]' \
  -s 'webOrigins=["+"]' \
  -s "attributes=${IAM_CLIENT_ATTRIBUTES}"

ensure_client "participant-registry-staff-portal" \
  -s enabled=true \
  -s publicClient=true \
  -s standardFlowEnabled=true \
  -s directAccessGrantsEnabled=true \
  -s 'redirectUris=["http://localhost:'"${DA_REGISTRY_UI_PORT}"'/*"]' \
  -s 'webOrigins=["http://localhost:'"${DA_REGISTRY_UI_PORT}"'"]'

# The DA registry services (staff API, partner API, celery) read geo levels and
# code lists from the Master Data API with this client's token (client
# credentials), as the livestock registry does on platform 1.2.
ensure_client "participant-registry-backend" \
  -s enabled=true \
  -s publicClient=false \
  -s secret="${KEYCLOAK_DA_BACKEND_CLIENT_SECRET}" \
  -s serviceAccountsEnabled=true \
  -s standardFlowEnabled=false \
  -s directAccessGrantsEnabled=false

ensure_awe_clients

ensure_da_demo_users

for role in "${REGISTRY_STAFF_CLIENT_ROLES[@]}"; do
  ensure_client_role "participant-registry-staff-portal" "${role}"
done

# DA Services (Frappe) calls the registry's staff API server to server with this
# client's service account (client credentials). A Development Agent signs in to
# DA Services only; DA Services fetches and changes only that DA's record (found
# by DA-ID) and the change request goes through the normal two-stage approval
# (docs/rbac-registry-roles.md section 5). Role Intake Officer: read the form
# layout, register a DA (save and finalize) and start a file import. Role Data
# Editor: view the register, create and view change requests. Role Integration
# Manager: read what came in, so DA Services can ask the status of its pushes
# and the exceptions list (staff API /da/get_push_status, /da/search_exceptions).
# It cannot approve. Local value of the secret only.
KEYCLOAK_DA_SERVICES_CLIENT_SECRET="${KEYCLOAK_DA_SERVICES_CLIENT_SECRET:-dev-da-services-secret}"
ensure_client "da-services-backend" \
  -s enabled=true \
  -s publicClient=false \
  -s secret="${KEYCLOAK_DA_SERVICES_CLIENT_SECRET}" \
  -s serviceAccountsEnabled=true \
  -s standardFlowEnabled=false \
  -s directAccessGrantsEnabled=false
assign_client_role "service-account-da-services-backend" "participant-registry-staff-portal" "Intake Officer"
assign_client_role "service-account-da-services-backend" "participant-registry-staff-portal" "Data Editor"
assign_client_role "service-account-da-services-backend" "participant-registry-staff-portal" "Integration Manager"
# A2C calls the staff API server to server with this client's service account when
# a Bank Admin adds or changes a person of their bank (docs/a2c-staff-api.md). It is
# an admin app (STAFF_ADMIN_APP_CLIENT_IDS of the staff API): it adds people on the
# Staff register's admin form and changes them with no registry approval stage.
# Role Intake Officer: the form layout, save and finalize. Role Data Editor: view
# the register, create and view change requests. It cannot approve. Local client
# id and secret only; an environment's client is created by its Keycloak admin.
KEYCLOAK_A2C_CLIENT_SECRET="${KEYCLOAK_A2C_CLIENT_SECRET:-dev-a2c-secret}"
ensure_client "a2c-service" \
  -s enabled=true \
  -s publicClient=false \
  -s secret="${KEYCLOAK_A2C_CLIENT_SECRET}" \
  -s serviceAccountsEnabled=true \
  -s standardFlowEnabled=false \
  -s directAccessGrantsEnabled=false
assign_client_role "service-account-a2c-service" "participant-registry-staff-portal" "Intake Officer"
assign_client_role "service-account-a2c-service" "participant-registry-staff-portal" "Data Editor"
# The db-seed sample loader submits the pack's sample DAs through the intake
# API with the backend client's service account (docker/db-seed/load_sample_data.py).
assign_client_role "service-account-participant-registry-backend" "participant-registry-staff-portal" "Intake Officer"

# DA Services roles -> DA registry roles (docs/rbac-registry-roles.md).
# A DA Services user is put in the group of their role; the group carries the
# registry roles. Where a user may act (their Woreda / Zone / Region) is a
# separate DP_ data-policy role (scripts/da-scope-local.sh).
echo "[keycloak-init] Ensuring DA Services role groups ..."
ensure_group_with_client_roles "DA Services - Development Agent" "participant-registry-staff-portal" \
  "Data Editor"
ensure_group_with_client_roles "DA Services - Supervisor" "participant-registry-staff-portal" \
  "Intake Officer" "Intake Validator" "Data Editor" "Data Validator" "Data Supervisor"
ensure_group_with_client_roles "DA Services - Executive" "participant-registry-staff-portal" \
  "Data Supervisor"
ensure_group_with_client_roles "DA Services - OAN Administrator" "participant-registry-staff-portal" \
  "Operations Administrator" "Intake Officer" "Intake Validator" "Data Editor" "Data Validator" "Data Supervisor"
# No registry roles: Communications Officers do not see DA records.
ensure_group_with_client_roles "DA Services - Communications Officer" "participant-registry-staff-portal"

ensure_dev_user
ensure_staff_admin_user
ensure_awe_approver_users

ensure_realm_role() {
  local role_name="$1"
  if "${KCADM}" get "roles/${role_name}" -r "${KEYCLOAK_REALM}" >/dev/null 2>&1; then
    return 0
  fi
  echo "[keycloak-init]   + realm role ${role_name}"
  "${KCADM}" create roles -r "${KEYCLOAK_REALM}" -s "name=${role_name}" >/dev/null
}

assign_realm_role() {
  "${KCADM}" add-roles -r "${KEYCLOAK_REALM}" --uusername "$1" --rolename "$2" >/dev/null 2>&1 || true
}

# Partner setup (participant-extension partner_setup.py): the celery worker sets
# up an approved organisation in Partner Management and the Consent Manager with
# the backend client, whose staff-realm token must carry their admin roles.
echo "[keycloak-init] Giving the backend client the Partner Management and Consent Manager admin roles ..."
ensure_realm_role "partner_manager"
ensure_realm_role "CONSENT_MANAGER_ADMIN"
assign_realm_role "service-account-participant-registry-backend" "partner_manager"
assign_realm_role "service-account-participant-registry-backend" "CONSENT_MANAGER_ADMIN"

# The partner realm, where bank staff sign in (participant-extension
# keycloak_users.py). On the clusters it is made by the Consent Manager's
# keycloak-init and setup-partner-realm.sh; locally, the parts the registry
# needs: the partner roles, the staff_id and partner_id attributes of the user
# profile, a mapper that puts partner_id in the token, the registry's client
# that creates the accounts, and the realm's mail to the mail catcher.
KEYCLOAK_PARTNER_USERS_CLIENT_SECRET="${KEYCLOAK_PARTNER_USERS_CLIENT_SECRET:-dev-partner-users-secret}"
KEYCLOAK_REALM=partner
ensure_realm
"${KCADM}" update "realms/${KEYCLOAK_REALM}" \
  -s "smtpServer={\"host\":\"${KEYCLOAK_SMTP_HOST:-mailpit}\",\"port\":\"${KEYCLOAK_SMTP_PORT:-1025}\",\"from\":\"noreply@participant-registry.local\",\"fromDisplayName\":\"Participant registry (local)\",\"auth\":\"false\",\"ssl\":\"false\",\"starttls\":\"false\"}"
ensure_realm_role "PARTNER_OPERATOR"
ensure_realm_role "PARTNER_ADMIN"
ensure_user_profile_attribute "staff_id" "Staff ID"
ensure_user_profile_attribute "partner_id" "Partner ID"
ensure_client "participant-registry-users" \
  -s enabled=true \
  -s publicClient=false \
  -s secret="${KEYCLOAK_PARTNER_USERS_CLIENT_SECRET}" \
  -s serviceAccountsEnabled=true \
  -s standardFlowEnabled=false \
  -s directAccessGrantsEnabled=false
# view-realm reads the partner roles (realm roles) it gives; view-clients, client roles.
for role in manage-users view-users query-users view-realm view-clients; do
  assign_realm_management_role "service-account-participant-registry-users" "${role}"
done
# A client to sign in with locally (password grant), whose token carries partner_id.
ensure_client "partner-local" \
  -s enabled=true \
  -s publicClient=true \
  -s standardFlowEnabled=false \
  -s directAccessGrantsEnabled=true
partner_local_uuid="$(client_internal_id partner-local)"
if ! "${KCADM}" get "clients/${partner_local_uuid}/protocol-mappers/models" -r "${KEYCLOAK_REALM}" 2>/dev/null | grep -q '"name" : "partner_id"'; then
  "${KCADM}" create "clients/${partner_local_uuid}/protocol-mappers/models" -r "${KEYCLOAK_REALM}" \
    -s name=partner_id -s protocol=openid-connect -s protocolMapper=oidc-usermodel-attribute-mapper \
    -s 'config={"user.attribute":"partner_id","claim.name":"partner_id","jsonType.label":"String","access.token.claim":"true","id.token.claim":"true","userinfo.token.claim":"true"}' >/dev/null
fi
KEYCLOAK_REALM=staff

echo "[keycloak-init] Done. Realm: ${KEYCLOAK_URL}/realms/${KEYCLOAK_REALM}"
echo "[keycloak-init] Dev login: ${KEYCLOAK_DEV_USER} / ${KEYCLOAK_DEV_PASSWORD}"
echo "[keycloak-init] Staff admin login: ${KEYCLOAK_STAFF_ADMIN_USER} / ${KEYCLOAK_STAFF_ADMIN_PASSWORD}"
echo "[keycloak-init] AWE Stage 1 approver: alex.carter / ${KEYCLOAK_AWE_APPROVER_PASSWORD}"
echo "[keycloak-init] AWE Stage 2 approver: nina.patel / ${KEYCLOAK_AWE_APPROVER_PASSWORD}"
