"""Admin apps: services that add and change people for an organisation's admin.

A2C is the first. A Bank Admin adds, renames, moves or disables their bank's
people in A2C, and A2C sends each of those to this registry through the staff
API with its own service account (a confidential client of the staff realm). The
Bank Admin is the approver, so the registry adds no approval stage of its own:

* a new person comes in on the Staff register's "added by an organisation's
  admin" intake form (ADMIN_FORM_ID), whose approval policy skips its stage
  (awe_meta_data/70_staff_approval.sql);
* a change carries `submitted_by_admin_app` in the context the registry sends
  the approval workflow (admin_app_context.py), and the stages of the Staff
  change policy are skipped when it is true. An operator's change in the staff
  portal still has both stages.

Which callers are admin apps is a setting of the staff API,
STAFF_ADMIN_APP_CLIENT_IDS: the client ids, separated by commas or spaces. A
caller is one when its token was issued to one of them (the token's `azp`, else
`client_id`). Unset, there are no admin apps: the admin form is refused to
everyone and every change keeps its stages.

The registry trusts an admin app as it trusts DA Services: it does not know
which Bank Admin asked, and the app checks that the caller is a Bank Admin of
the organisation they act for. What the registry does check, for admin apps
only, is in ALLOWED_CHANGES and admin_app_rules.py.
"""

from __future__ import annotations

import base64
import contextvars
import json
import os
import re

SETTING = "STAFF_ADMIN_APP_CLIENT_IDS"
CONTEXT_KEY = "submitted_by_admin_app"

STAFF_REGISTER_ID = "9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c10"
OPERATOR_FORM_ID = "9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c11"
ADMIN_FORM_ID = "9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c13"

# The roles an organisation's admin may give: a role lower than their own. A Bank
# Admin is made by an operator in the registry (high-level plan, "A Bank Admin adds
# a user").
ADMIN_APP_ROLES = frozenset({"BANK_AGENT", "BANK_HELPDESK"})
ADMIN_ROLE = "BANK_ADMIN"

# What an admin app may change on a person, by section: the name, the phone, the
# role and woreda, and the status. Not the email (the sign-in), the gender or the
# language, and never the organisation.
ALLOWED_CHANGES = {
    "staff_identity_section_01": frozenset({"first_name", "middle_name", "last_name"}),
    "staff_contact_section_02": frozenset({"mobile_number"}),
    "staff_bank_section_03": frozenset({"role", "geo_lowest_level_value_id", "geo_code_hierarchy_json"}),
    "staff_record_section_00": frozenset({"record_status", "record_status_reason"}),
}
# Keys every change payload item carries, whatever its section.
STRUCTURAL_KEYS = frozenset({"internal_record_id", "link_internal_record_id", "edit_action"})

# True while the registry opens an approval request for a call made by an admin
# app; read when the approval context is built (admin_app_context.py).
submitted_by_admin_app: contextvars.ContextVar = contextvars.ContextVar(CONTEXT_KEY, default=False)


def admin_app_clients() -> frozenset[str]:
    """The client ids of STAFF_ADMIN_APP_CLIENT_IDS; empty when it is unset."""
    raw = os.environ.get(SETTING, "")
    return frozenset(part for part in re.split(r"[\s,]+", raw) if part)


def token_client(bearer_token: str | None) -> str | None:
    """The client a token was issued to (`azp`, else `client_id`).

    The token is read, not verified: it reaches this code only after the staff
    API's auth middleware has verified it.
    """
    token = (bearer_token or "").strip()
    parts = token.split(".")
    if len(parts) < 2:
        return None
    try:
        payload = parts[1] + "=" * (-len(parts[1]) % 4)
        claims = json.loads(base64.urlsafe_b64decode(payload))
    except (ValueError, TypeError):
        return None
    if not isinstance(claims, dict):
        return None
    for key in ("azp", "client_id"):
        value = str(claims.get(key) or "").strip()
        if value:
            return value
    return None


def is_admin_app(bearer_token: str | None) -> bool:
    client = token_client(bearer_token)
    return bool(client) and client in admin_app_clients()
