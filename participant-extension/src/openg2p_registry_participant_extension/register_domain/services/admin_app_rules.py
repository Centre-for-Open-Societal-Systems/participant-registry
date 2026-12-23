"""What an admin app may send, and who may use the admin intake form.

Admin apps (admin_apps.py) add and change people with no approval stage in the
registry, so what they may send is narrower than an operator's:

Adding a person (finalize of an intake submission):

* an admin app adds people on the admin intake form only, and that form is for
  admin apps only: an operator who finalizes it in the staff portal, or a file
  import, is refused and pointed to the Staff registration form;
* the role is Bank Agent or Bank Helpdesk: a Bank Admin is made by an operator.

Changing a person (a change request from an admin app):

* only the Staff register, and in it only ALLOWED_CHANGES: the name, the phone,
  the role and woreda, and the status with its reason; an update of an
  existing person, never an added or deleted row;
* a new role is Bank Agent or Bank Helpdesk;
* not a Bank Admin's record: their role, name, phone and status are an
  operator's to change;
* not while the person has a change that is not applied yet: an operator's
  waiting for approval, or the app's own previous one, which is applied within
  a second or two. The platform applies a record's changes in order, so the
  app's change would be approved by the workflow and then wait, unapplied,
  until the earlier one is done (and be lost once the workflow stops retrying
  its callback). It is refused at once instead: the app sends one change at a
  time and waits for it to be applied before the next.

Everything else (the organisation must be Active, one email and one phone per
person, a Bank Agent needs a woreda, Inactive needs a reason) is the Staff
register's rule for every caller (g2p_register_domain_service_staff.py).

Saving a draft is not checked: the staff API gives the save no token, and a
draft changes nothing; the submission is checked when it is sent (finalized).
"""

from __future__ import annotations

from typing import Any

from .admin_apps import (
    ADMIN_APP_ROLES,
    ADMIN_FORM_ID,
    ADMIN_ROLE,
    ALLOWED_CHANGES,
    STAFF_REGISTER_ID,
    STRUCTURAL_KEYS,
    is_admin_app,
)
from .domain_validation_utils import validation_error

ADMIN_FORM_ONLY = (
    "An app that acts for an organisation's admin adds people on the form "
    "\"Staff added by an organisation admin\" only."
)
ADMIN_FORM_REFUSED = (
    "This form is for apps that act for an organisation's admin (A2C). "
    "Add the person on the Staff registration form."
)
ROLE_REFUSED = "Role: an organisation's admin can give Bank Agent or Bank Helpdesk only. A Bank Admin is made in the registry."
SECTION_REFUSED = (
    "An app that acts for an organisation's admin may change a person's name, phone, role and woreda, "
    "and status only."
)
ADMIN_RECORD_REFUSED = "A Bank Admin's details are changed in the registry, not by an organisation's admin."
ROW_ACTION_REFUSED = "An app that acts for an organisation's admin may update a person only, not add or delete rows."
WAITING_REFUSED = (
    "This person has a change that is not applied yet. "
    "Try again once it is applied, or approved or rejected in the registry."
)
PENDING_CHANGES = (
    'SELECT count(*) FROM "public"."g2p_register_change_requests" '
    "WHERE \"internal_record_id\" = :id AND \"approval_status\" = 'PENDING'"
)


def _value(item: Any, key: str) -> Any:
    return item.get(key) if isinstance(item, dict) else getattr(item, key, None)


def _data_keys(item: Any) -> set[str]:
    """The field names a change payload item sets, its structural keys left out."""
    if isinstance(item, dict):
        keys = set(item)
    else:
        keys = set(getattr(item, "model_extra", None) or {})
        if _value(item, "documents"):
            keys.add("documents")
    return keys - STRUCTURAL_KEYS


def _bearer(args: tuple, kwargs: dict, position: int) -> str | None:
    if "bearer_token" in kwargs:
        return kwargs["bearer_token"]
    return args[position] if len(args) > position else None


def check_new_person_roles(records: list[dict]) -> None:
    for record in records:
        role = str(record.get("role") or "").strip()
        if role and role not in ADMIN_APP_ROLES:
            validation_error(ROLE_REFUSED)


async def check_change(payload: Any) -> None:
    """Refuse what an admin app may not change; see the module docstring."""
    section_id = str(_value(payload, "section_id") or "")
    register_id = str(_value(payload, "register_id") or STAFF_REGISTER_ID)
    allowed = ALLOWED_CHANGES.get(section_id)
    if register_id != STAFF_REGISTER_ID or allowed is None:
        validation_error(SECTION_REFUSED)
    items = _value(payload, "change_payload") or []
    for item in items:
        if str(_value(item, "edit_action") or "").upper() != "UPDATE":
            validation_error(ROW_ACTION_REFUSED)
        if _data_keys(item) - allowed:
            validation_error(SECTION_REFUSED)
        role = _value(item, "role")
        if role is not None and str(role).strip() not in ADMIN_APP_ROLES:
            validation_error(ROLE_REFUSED)
    record_id = str(_value(payload, "internal_record_id") or "")
    if await stored_role(record_id) == ADMIN_ROLE:
        validation_error(ADMIN_RECORD_REFUSED)
    if await pending_changes(record_id):
        validation_error(WAITING_REFUSED)


async def stored_role(record_id: str) -> str | None:
    from .g2p_register_domain_service_staff import stored_values

    role = (await stored_values(record_id, ["role"])).get("role")
    return str(role).strip() if role else None


async def pending_changes(record_id: str) -> int:
    """How many change requests of this record wait for their approval."""
    from openg2p_fastapi_common.context import dbengine
    from sqlalchemy import text

    if not record_id:
        return 0
    async with dbengine.get().connect() as conn:
        return int((await conn.execute(text(PENDING_CHANGES), {"id": record_id})).scalar() or 0)


class AdminAppIntakeMixin:
    """Ahead of the platform's intake service: the admin form's checks at finalize."""

    async def finalize_submission_with_session(self, submission_id, session, *args, **kwargs):
        admin_app = is_admin_app(_bearer(args, kwargs, 1))
        submission = await self._get_submission_or_error(submission_id, session)
        on_admin_form = str(submission.form_id) == ADMIN_FORM_ID
        if admin_app and not on_admin_form:
            validation_error(ADMIN_FORM_ONLY)
        if on_admin_form and not admin_app:
            validation_error(ADMIN_FORM_REFUSED)
        if admin_app:
            sections = await self._build_section_payloads(submission, session)
            check_new_person_roles(
                [record for section in sections for record in (section.records or []) if isinstance(record, dict)]
            )
        return await super().finalize_submission_with_session(submission_id, session, *args, **kwargs)


class AdminAppChangeRequestMixin:
    """Ahead of the platform's change request service: an admin app's changes checked."""

    async def create_change_request(self, change_request_request_payload, *args, **kwargs):
        # The platform's order: payload, source_partner_id, created_by, change_request_source, bearer_token.
        if is_admin_app(_bearer(args, kwargs, 3)):
            await check_change(change_request_request_payload)
        return await super().create_change_request(change_request_request_payload, *args, **kwargs)
