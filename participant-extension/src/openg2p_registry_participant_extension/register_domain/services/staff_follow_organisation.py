"""An organisation's staff follow its status.

When an organisation is made Inactive, its active staff are made Inactive with
it, in the transaction that approves the change, so there is never an
Inactive organisation whose people are still Active. When it is made Active
again, the people who were made Inactive with it are Active again; anyone made
Inactive on their own account before or since stays Inactive. The celery worker
then closes or opens their sign-ins (keycloak_users.py).

Each person gets a change request of their own, already approved, and a history
row that points to it: the portal's Version History shows the values of the
change request, so the organisation's own would show none of the person's. It
has the organisation's approval (awe_request_id), so the page shows who
approved it, and the ID of the organisation's change request in its payload
(WITH_CHANGE). The last status change of a person therefore says whether they
went with the organisation. No other mark is kept.

Two things can still arrive while the organisation is Inactive, because they
were sent while it was Active:

* a new staff member, approved now: written as Inactive, as if they had been
  there when the organisation was made Inactive, and Active with it again;
* a change that makes a person Active: refused when it is applied.

Both lock the organisation's row, so they and a change of its status take
turns. Someone whose phone number (or email) was taken in the meantime cannot be
Active again: they stay Inactive, the reason on the record says why, and they
are tried again the next time the organisation is made Active.

The Staff register sends nothing to subscribers (outgest_applicable is false),
so no outgoing row is written here.
"""

import importlib
import logging
import uuid
from datetime import datetime

from sqlalchemy import text

from ... import contact_uniqueness

_logger = logging.getLogger("staff-follow-organisation")

ORGANISATION_REGISTER_ID = "8b3e4f0a-6c9d-4e5f-9f4b-0d7c3a9e5b10"
STAFF_REGISTER_ID = "9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c10"
# Where the status of each register is kept in its history: the record header's section
# (meta_data/zz-org/10_org_register.sql, meta_data/zz-staff/10_staff_register.sql).
ORGANISATION_STATUS_SECTION = "org_record_section_00"
STAFF_STATUS_SECTION = "staff_record_section_00"
STAFF_TAB = "staff_details_tab"
REASON_MAX_LENGTH = 200  # as the two registers' own rule
# In the payload of a person's change request: the organisation's change request it was made with.
WITH_CHANGE = "organisation_change_request_id"

# A person is an organisation's by its ORG- ID, or by the link to its record until they have that ID
# (organisation_link.py).
_OF_THE_ORGANISATION = "(s.organisation_id = o.functional_record_id OR s.link_internal_record_id = o.internal_record_id)"

ACTIVE_STAFF = f"""
    SELECT s.internal_record_id
    FROM "public"."g2p_register_staffs" s
    JOIN "public"."g2p_register_organisations" o ON {_OF_THE_ORGANISATION}
    WHERE o.internal_record_id = :organisation AND s.record_status = 'ACTIVE'
    ORDER BY s.internal_record_id
"""

# Inactive staff whose last change of status is one of this organisation's.
STAFF_CLOSED_WITH_IT = f"""
    SELECT s.internal_record_id
    FROM "public"."g2p_register_staffs" s
    JOIN "public"."g2p_register_organisations" o ON {_OF_THE_ORGANISATION}
    JOIN LATERAL (
        SELECT h.record_status, h.change_request_id
        FROM "public"."g2p_register_history_staffs" h
        WHERE h.internal_record_id = s.internal_record_id AND h.section_id = :section
        ORDER BY h.approved_at DESC LIMIT 1
    ) last ON last.record_status = 'INACTIVE'
    JOIN "public"."g2p_register_change_request_payloads" p ON p.change_request_id = last.change_request_id
    JOIN "public"."g2p_register_change_requests" cr
      ON cr.change_request_id = p.change_payload -> 0 ->> '{WITH_CHANGE}'
    WHERE o.internal_record_id = :organisation AND s.record_status <> 'ACTIVE'
      AND cr.section_register_id = :register AND cr.internal_record_id = o.internal_record_id
    ORDER BY s.internal_record_id
"""

# FOR SHARE: waits for a change of the organisation's status that is being applied, and holds the next one back.
ORGANISATION_OF = """
    SELECT internal_record_id, functional_record_id, record_status, record_status_reason
    FROM "public"."g2p_register_organisations"
    WHERE functional_record_id = :organisation_id OR internal_record_id = :link
    ORDER BY (record_status = 'ACTIVE') DESC LIMIT 1
    FOR SHARE
"""

# The change request that made the organisation Inactive.
CLOSING_CHANGE = """
    SELECT cr.change_request_id, cr.change_request_source, cr.source_partner_id, cr.awe_request_id,
           cr.awe_request_status_summary
    FROM "public"."g2p_register_history_organisations" h
    JOIN "public"."g2p_register_change_requests" cr ON cr.change_request_id = h.change_request_id
    WHERE h.internal_record_id = :organisation AND h.section_id = :section AND h.record_status = 'INACTIVE'
    ORDER BY h.approved_at DESC LIMIT 1
"""


def closed_reason(organisation_id: str | None, reason: str | None) -> str:
    """The reason on a person's record, within the register's limit."""
    said = f"Their organisation {organisation_id or ''}".rstrip() + " was made Inactive"
    return (f"{said}: {reason.strip()}" if reason and reason.strip() else said)[:REASON_MAX_LENGTH]


def _model(name: str):
    """A model class as the platform has it: it loads this package under the
    name openg2p_registry_extensions, and a second import under our own name
    would define the tables twice."""
    return getattr(importlib.import_module("openg2p_registry_extensions.register_domain.models"), name)


def _shown(staff) -> dict:
    """The rest of the record header, as a change made in the portal has it."""
    number = staff.functional_record_id
    return {
        # A new person has a temporary number until the worker gives them their own.
        "functional_record_id": None if (number or "").startswith("TEMP-") else number,
        "created_by": staff.created_by,
        "created_at": staff.created_at.isoformat() if staff.created_at else None,
        "last_approved_by": staff.last_approved_by,
        "last_approved_at": staff.last_approved_at.isoformat() if staff.last_approved_at else None,
    }


def _record_change(session, staff, organisation_change, *, created_by, created_at, approved_by, approved_at) -> None:
    """The person's own change request and history row for the status they now
    have. organisation_change is the change request of the organisation it was
    made with; None when the register has none."""
    from openg2p_registry_core.models import G2PRegisterChangeRequest, G2PRegisterChangeRequestPayload

    change_request_id = str(uuid.uuid4())
    source = getattr(organisation_change, "change_request_source", None) or "STAFF_PORTAL"
    values = {
        "internal_record_id": staff.internal_record_id,
        "functional_record_id": staff.functional_record_id,
        "record_name": staff.record_name,
        "record_status": staff.record_status,
        "record_status_reason": staff.record_status_reason,
    }
    made = {"created_by": created_by, "created_at": created_at, "approved_by": approved_by, "approved_at": approved_at}
    session.add(
        G2PRegisterChangeRequest(
            change_request_id=change_request_id,
            record_name=staff.record_name,
            register_id=STAFF_REGISTER_ID,
            tab_id=STAFF_TAB,
            section_id=STAFF_STATUS_SECTION,
            section_register_id=STAFF_REGISTER_ID,
            internal_record_id=staff.internal_record_id,
            no_of_verifications_required=0,
            no_of_verifications_done=0,
            # Applied already: nothing for the duplicate jobs to look at.
            deduplication_register_status="COMPLETED",
            deduplication_change_request_status="COMPLETED",
            approval_status="APPROVED",
            change_request_source=source,
            source_partner_id=getattr(organisation_change, "source_partner_id", None) or "system",
            awe_request_id=getattr(organisation_change, "awe_request_id", None),
            awe_request_status_summary=getattr(organisation_change, "awe_request_status_summary", None),
            **made,
        )
    )
    session.add(
        G2PRegisterChangeRequestPayload(
            change_request_id=change_request_id,
            change_payload=[
                {
                    **values,
                    **_shown(staff),
                    "edit_action": "UPDATE",
                    WITH_CHANGE: getattr(organisation_change, "change_request_id", None),
                }
            ],
            search_text=" ".join(filter(None, (staff.record_name, staff.functional_record_id))),
        )
    )
    session.add(
        _model("G2PRegisterHistoryStaff")(
            history_record_id=str(uuid.uuid4()),
            subject_internal_record_id=staff.internal_record_id,
            tab_id=STAFF_TAB,
            section_id=STAFF_STATUS_SECTION,
            is_primary_section=False,
            change_request_id=change_request_id,
            change_request_source=source,
            **values,
            **made,
        )
    )


async def _staff(session, query: str, organisation: str, **params) -> list:
    """The people a query finds, each read again under a lock."""
    ids = (await session.execute(text(query), {"organisation": organisation, **params})).scalars().all()
    people = [
        await session.get(_model("G2PRegisterStaff"), record_id, with_for_update=True, populate_existing=True)
        for record_id in ids
    ]
    return [person for person in people if person is not None]


def _apply(session, staff, change_request, status: str, reason: str | None) -> None:
    approved_by = change_request.approved_by or "system"
    staff.record_status = status
    staff.record_status_reason = reason
    staff.last_approved_at = change_request.approved_at
    staff.last_approved_by = approved_by
    _record_change(
        session,
        staff,
        change_request,
        created_by=change_request.created_by,
        created_at=change_request.created_at,
        approved_by=approved_by,
        approved_at=change_request.approved_at,
    )


async def _value_taken(staff, session) -> str | None:
    """Why this person cannot be Active again: a value of theirs that someone
    else has now. contact_uniqueness.taken is no help here: it does not ask
    about a value the record already has."""
    for rule in contact_uniqueness.RULES:
        value = rule.key(getattr(staff, rule.column, None))
        if not value:
            continue
        await session.execute(text(rule.lock_sql), {"value": value})
        registered, other = await contact_uniqueness.find_owner(rule, value, str(staff.internal_record_id), session)
        if registered and not registered.endswith(contact_uniqueness.INACTIVE):
            return f"their {rule.label.lower()} is now registered as {registered}"
        if other:
            return f"their {rule.label.lower()} is now in {other}"
    return None


def _status_in(payload) -> str | None:
    """The status a change request gives the organisation; None when it is about something else."""
    for item in (payload.change_payload if payload else None) or []:
        if isinstance(item, dict) and item.get("edit_action") not in ("DELETE", "NO_CHANGE") and item.get("record_status"):
            return str(item["record_status"])
    return None


async def organisation_changed(change_request, session) -> None:
    """After an organisation's change is applied, in the same transaction:
    its staff follow a change of its status."""
    from openg2p_registry_core.models import G2PRegisterChangeRequestPayload

    status = _status_in(await session.get(G2PRegisterChangeRequestPayload, change_request.change_request_id))
    if status is None:
        return
    # The organisation's own row first: from here on its row is locked, and a staff change waits (ORGANISATION_OF).
    await session.flush()
    organisation = str(change_request.internal_record_id)
    if status == "ACTIVE":
        await _open(change_request, session, organisation)
    else:
        await _close(change_request, session, organisation)
    await session.flush()


async def _close(change_request, session, organisation: str) -> None:
    people = await _staff(session, ACTIVE_STAFF, organisation)
    if not people:
        return
    record = await session.get(_model("G2PRegisterOrganisation"), organisation)
    reason = closed_reason(record.functional_record_id, record.record_status_reason)
    for staff in people:
        _apply(session, staff, change_request, "INACTIVE", reason)
    _logger.info("%s was made Inactive, and %d of its staff with it", record.functional_record_id, len(people))


async def _open(change_request, session, organisation: str) -> None:
    people = await _staff(
        session, STAFF_CLOSED_WITH_IT, organisation, section=STAFF_STATUS_SECTION, register=ORGANISATION_REGISTER_ID
    )
    opened = 0
    for staff in people:
        problem = await _value_taken(staff, session)
        if problem:
            reason = f"Not made Active again with their organisation: {problem}"[:REASON_MAX_LENGTH]
            _apply(session, staff, change_request, "INACTIVE", reason)
            _logger.warning("%s stays Inactive: %s", staff.functional_record_id, problem)
        else:
            _apply(session, staff, change_request, "ACTIVE", None)
            opened += 1
        # The next person's phone number is compared with this one's.
        await session.flush()
    if people:
        _logger.info("%d of %d staff are Active again with their organisation", opened, len(people))


async def organisation_of(session, organisation_id: str | None, link: str | None) -> dict | None:
    """The person's organisation, its row locked against a change of status
    until this transaction ends; None when the register does not have it."""
    if not organisation_id and not link:
        return None
    row = (
        await session.execute(text(ORGANISATION_OF), {"organisation_id": organisation_id or "", "link": link or ""})
    ).mappings().first()
    return dict(row) if row else None


async def staff_added(staff, session) -> None:
    """A new staff member is written to the register: Inactive when their
    organisation became so while they waited for approval."""
    if staff.record_status != "ACTIVE":
        return
    organisation = await organisation_of(session, staff.organisation_id, staff.link_internal_record_id)
    if organisation is None or organisation["record_status"] == "ACTIVE":
        return
    closing = (
        await session.execute(
            text(CLOSING_CHANGE),
            {"organisation": organisation["internal_record_id"], "section": ORGANISATION_STATUS_SECTION},
        )
    ).first()
    reason = closed_reason(organisation["functional_record_id"], organisation["record_status_reason"])
    staff.record_status, staff.record_status_reason = "INACTIVE", reason
    now = datetime.now()
    _record_change(
        session,
        staff,
        closing,
        created_by=staff.created_by,
        created_at=now,
        approved_by=staff.last_approved_by or "system",
        approved_at=now,
    )
    _logger.info("A new staff member of %s was written as Inactive, as it is", organisation["functional_record_id"])


async def why_not_active(change_request, session) -> str | None:
    """Why a change that makes a person Active cannot be applied now; None when it can, or is about something else."""
    from openg2p_registry_core.models import G2PRegisterChangeRequestPayload

    if _status_in(await session.get(G2PRegisterChangeRequestPayload, change_request.change_request_id)) != "ACTIVE":
        return None
    staff = await session.get(_model("G2PRegisterStaff"), str(change_request.internal_record_id))
    if staff is None:
        return None
    organisation = await organisation_of(session, staff.organisation_id, staff.link_internal_record_id)
    if organisation is None or organisation["record_status"] == "ACTIVE":
        return None
    return f"their organisation {organisation['functional_record_id'] or ''}".rstrip() + " is not Active."
