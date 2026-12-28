"""Domain rules for the Staff register: the people who act for an organisation.

Looked up by the platform through G2PRegisterDomainFactory as
G2PRegisterDomainService<register mnemonic>, so the register mnemonic must be
"Staff".

A staff member is a bank's Bank Admin, Bank Agent or Bank Helpdesk user. Their
work email is their sign-in (the Keycloak account the registry makes for
them), so the rules are A2C's for a team member: names, work email and phone,
gender, language, and the role.

* The organisation: the ORG- ID of an Active organisation of the Organisation
  register. It does not change once the person is registered: working for
  another bank is a new staff record. A bank's first Bank Admin is entered with
  the bank, in the Organisation registration form: the record is linked to that
  organisation (link_internal_record_id) and needs no ORG- ID yet; it is filled
  in once the organisation has one (organisation_link.py).
* The role: one of ROLES, inside that organisation. Every one is a bank's role,
  so it is refused for an organisation of another type.
* The woreda: one woreda of Master Data, as the DA registry stores a place
  (the chain to the woreda, its names and its codes). Required for a Bank
  Agent, who is found for a lead by the farmer's woreda; optional for a Bank
  Admin and a Bank Helpdesk user. The form's geo widget says so under the
  "oan-location-depth" key (location_depth.py): every role ends at the woreda,
  and the optional roles are listed. A place below the woreda is cut back to it,
  and one above it is refused. The role and the woreda are in one section of
  the form (10_staff_register.sql), because a change request carries the fields
  of one section only: a change to Bank Agent must bring the woreda with it.
* One email and one phone number per person (contact_uniqueness.py).
* The status: the record header makes a person Inactive, with a reason, or
  Active again; Active again needs the organisation to be Active.
"""

import logging
import re

from openg2p_registry_core.services import G2PRegisterDomainService
from sqlalchemy import text

from ... import contact_uniqueness
from ...geo_codes import GEO_NAME_KEYS, geo_codes
from . import location_depth
from .change_target import change_target
from .fixed_fields import changed_fixed_field, changed_fixed_field_by_change_request
from .choice_check import move_renamed_codes, move_renamed_codes_when_applied
from .domain_validation_utils import validation_error
from .required_fields import condition_fields, describe, is_blank, load_sections, problems

_logger = logging.getLogger("g2p-register-domain-service")

STAFF_REGISTER_ID = "9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c10"
REGISTER_TABLE = "g2p_register_staffs"
INTAKE_TABLE = "g2p_intake_form_staffs"
ORGANISATION_TABLE = "g2p_register_organisations"


# ---------------------------------------------------------------- the rules --
# Latin plus Ethiopic (U+1200-U+137F), which covers Amharic and Afaan Oromo.
NAME_PATTERN = re.compile(r"^[A-Za-zሀ-፿][A-Za-zሀ-፿\s'-]*$")
NAME_MAX_LENGTH = 100
NAME_LABELS = {"first_name": "Name", "middle_name": "Father's name", "last_name": "Grandfather's name"}

# Ethiopian phone number: 9 digits, optionally after the trunk 0 or +251.
PHONE_PATTERN = re.compile(r"^(\+251|0)?[1-9][0-9]{8}$")
EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

ROLES = {"BANK_ADMIN": "Bank Admin", "BANK_AGENT": "Bank Agent", "BANK_HELPDESK": "Bank Helpdesk"}
ROLES_ENTITY_TYPE = "BANK"  # the type of organisation ROLES are for
# The language A2C talks to the person in: A2C's languages, as its Invite Team Member dropdown names them
# (oan_a2c/api/auth.py, _LANGUAGE_DISPLAY_NAMES).
LANGUAGES = {"en": "English", "am": "Amharic", "sw": "Swahili", "om": "Oromo", "ti": "Tigrinya"}

ORGANISATION_ID_PATTERN = re.compile(r"^ORG-[0-9]{10}$")

STATUSES = ("ACTIVE", "INACTIVE")
REASON_MAX_LENGTH = 200

# A record from the web intake form is filled in by a person; required fields
# are checked for those. A record without a source counts as one.
INTERACTIVE_SOURCES = {"WEB_INTAKE"}

# The names and codes kept next to the woreda, for the list, its filters and A2C's search.
GEO_LEVELS = ("region", "zone", "woreda", "kebele")
FLAT_GEO_COLUMNS = tuple(f"{level}_name" for level in GEO_LEVELS) + tuple(f"{level}_code" for level in GEO_LEVELS)


def location_names(chain) -> dict:
    """The names and codes of the person's place, from its chain
    (geo_code_hierarchy_json, a dict or its JSON text); every one None when
    there is no place."""
    chain = location_depth.chain_of(chain)
    names = {}
    for entry in (chain or {}).get("hierarchy") or []:
        if isinstance(entry, dict):
            level = str(entry.get("level_mnemonic") or entry.get("level") or "").strip().lower()
            names[level] = next((entry.get(key) for key in GEO_NAME_KEYS if str(entry.get(key) or "").strip()), None)
    return {**{f"{level}_name": names.get(level) for level in GEO_LEVELS}, **geo_codes(chain)}


async def stored_values(record_id: str, fields: list[str]) -> dict:
    """The values the Staff register holds for a record, else the latest ones
    of its intake form; {} when neither has the record."""
    from openg2p_fastapi_common.context import dbengine

    if not record_id:
        return {}
    columns = ", ".join(f'"{field}"' for field in fields)
    async with dbengine.get().connect() as conn:
        for table, order in ((REGISTER_TABLE, ""), (INTAKE_TABLE, ' ORDER BY "created_at" DESC')):
            row = (
                await conn.execute(
                    text(f'SELECT {columns} FROM "public"."{table}" WHERE "internal_record_id" = :id{order} LIMIT 1'),
                    {"id": record_id},
                )
            ).mappings().first()
            if row:
                return dict(row)
    return {}


async def linked_organisation_status(internal_record_id: str) -> str | None:
    """The record status of the organisation a staff record is linked to (its
    internal record id); None when the Organisation register does not hold it
    yet (an organisation still waiting for approval)."""
    from openg2p_fastapi_common.context import dbengine

    async with dbengine.get().connect() as conn:
        row = (
            await conn.execute(
                text(f'SELECT "record_status" FROM "public"."{ORGANISATION_TABLE}" WHERE "internal_record_id"::text = :id'),
                {"id": internal_record_id},
            )
        ).first()
    return None if row is None else str(row[0])


async def organisation_status(organisation_id: str) -> str | None:
    """The record status of the organisation with this ORG- ID, its active
    record first; None when the Organisation register has no such organisation."""
    from openg2p_fastapi_common.context import dbengine

    async with dbengine.get().connect() as conn:
        row = (
            await conn.execute(
                text(
                    f'SELECT "record_status" FROM "public"."{ORGANISATION_TABLE}" '
                    'WHERE "functional_record_id" = :id ORDER BY ("record_status" = \'ACTIVE\') DESC LIMIT 1'
                ),
                {"id": organisation_id},
            )
        ).first()
    return None if row is None else str(row[0])


async def organisation_type(organisation_id: str) -> str | None:
    """The entity type of the organisation with this ORG- ID, its active record first."""
    from openg2p_fastapi_common.context import dbengine

    async with dbengine.get().connect() as conn:
        return (
            await conn.execute(
                text(
                    f'SELECT "entity_type" FROM "public"."{ORGANISATION_TABLE}" '
                    'WHERE "functional_record_id" = :id ORDER BY ("record_status" = \'ACTIVE\') DESC LIMIT 1'
                ),
                {"id": organisation_id},
            )
        ).scalar()


def role_type_problem(role: str, entity_type: str | None) -> str | None:
    """Why this role cannot be given in an organisation of this type; None when it can."""
    if not role or entity_type == ROLES_ENTITY_TYPE:
        return None
    return f"Role: {ROLES.get(role, role)} is a role in a bank, and this organisation is not a bank."


def _text(record: dict, field: str) -> str:
    value = record.get(field)
    return "" if value is None else str(value).strip()


class G2PRegisterDomainServiceStaff(G2PRegisterDomainService):
    async def validate_domain_attributes(self, records: list[dict]):
        self._one_row_per_change_request(records)
        sections = await load_sections(STAFF_REGISTER_ID) if records else []
        for record in records:
            self._normalise_source(record)
            self._validate_names(record)
            self._validate_phone(record)
            self._validate_email(record)
            await self._keep_fixed_fields(record, sections)
            self._validate_choice(record, "language", "Language", LANGUAGES)
            self._validate_choice(record, "role", "Role", ROLES)
            self._validate_status(record)
            context = await self._condition_context(record, sections)
            self._fit_location(record, sections, context)
            self._validate_required(record, sections, context)
            await self._woreda_reaches_new_role(record, sections)
            await self._validate_organisation(record)
            await self._role_fits_the_organisation(record)
            await self._active_again_needs_an_active_organisation(record)
            # A renamed Master Data code (GENDER MALE -> Male) is stored as the list has it (choice_check.py).
            await move_renamed_codes(record, sections)
            await self._check_contacts_unique(record)
            self._flatten_location(record)

    # ------------------------------------------------------------ validation --
    @staticmethod
    def _one_row_per_change_request(records: list[dict]) -> None:
        """Every section of the Staff form holds one record, and a change
        request is checked row by row: a second row could change the woreda
        after the row that changed the role was checked, and the platform
        applies both. So a change request carries one row of changes."""
        if not change_target.get():
            return
        changed = [r for r in records if str(r.get("edit_action") or "") not in ("NO_CHANGE", "DELETE")]
        if len(changed) > 1:
            validation_error("A change request for a staff member carries one row of changes. Send the changes in one row.")

    @staticmethod
    def _normalise_source(record: dict) -> None:
        """Drop a blank source so an insert takes the column default and an
        update leaves the stored value alone."""
        if "source" in record and not _text(record, "source"):
            record.pop("source")

    @staticmethod
    def _validate_names(record: dict) -> None:
        for field, label in NAME_LABELS.items():
            if field not in record:  # a partial update of other fields
                continue
            value = _text(record, field)
            if not value:
                continue
            if len(value) > NAME_MAX_LENGTH:
                validation_error(f"{label}: use {NAME_MAX_LENGTH} characters or fewer (this one has {len(value)}).")
            if not NAME_PATTERN.match(value):
                validation_error(f"{label}: use letters (Latin or Ethiopic), spaces, hyphens and apostrophes only.")
            record[field] = value

    @staticmethod
    def _validate_phone(record: dict) -> None:
        if "mobile_number" not in record:
            return
        value = _text(record, "mobile_number").replace(" ", "").replace("-", "")
        if not value:
            record["mobile_number"] = None
            return
        if not PHONE_PATTERN.match(value):
            validation_error("Phone number: enter an Ethiopian phone number, for example 0911234567.")
        record["mobile_number"] = value

    @staticmethod
    def _validate_email(record: dict) -> None:
        if "email" not in record:
            return
        value = _text(record, "email")
        if not value:
            record["email"] = None
            return
        if not EMAIL_PATTERN.match(value):
            validation_error("Email: enter a valid email address, for example name@example.org.")
        record["email"] = value.lower()

    @staticmethod
    async def _keep_fixed_fields(record: dict, sections: list) -> None:
        """A registered person's sign-in email stays as it is (fixed_fields.py)."""
        record_id = change_target.get() or str(record.get("internal_record_id") or "")
        message = await changed_fixed_field(REGISTER_TABLE, record_id, record, sections)
        if message:
            validation_error(message)

    @staticmethod
    def _validate_choice(record: dict, field: str, label: str, choices: dict) -> None:
        if field not in record:
            return
        value = _text(record, field)
        if not value:
            record[field] = None
            return
        if value not in choices:
            validation_error(f"{label}: choose one of " + ", ".join(choices.values()) + ".")
        record[field] = value

    @staticmethod
    def _validate_status(record: dict) -> None:
        """The record header's status: ACTIVE or INACTIVE, written so; Inactive
        needs a reason."""
        if "record_status" not in record:
            return
        status = _text(record, "record_status")
        if status not in STATUSES:
            validation_error("Status: choose Active or Inactive.")
        reason = _text(record, "record_status_reason")
        if len(reason) > REASON_MAX_LENGTH:
            validation_error(f"Reason: use {REASON_MAX_LENGTH} characters or fewer (this one has {len(reason)}).")
        if status == "INACTIVE" and not reason:
            validation_error("Reason: say why the staff member is made Inactive.")

    @staticmethod
    async def _validate_organisation(record: dict) -> None:
        """The ORG- ID of an Active organisation. A registered person keeps
        their organisation: a change request that names another one is
        refused, since working for another bank is a new staff record."""
        if "organisation_id" not in record:
            return
        value = _text(record, "organisation_id").upper()
        if not value:
            # A first Bank Admin entered with the bank is linked to it instead (organisation_link.py).
            record["organisation_id"] = None
            return
        if not ORGANISATION_ID_PATTERN.match(value):
            validation_error("Organisation: enter the organisation's ID, ORG- and 10 digits.")
        target = change_target.get()
        if target:
            stored = _text(await stored_values(target, ["organisation_id"]), "organisation_id")
            if stored and stored != value:
                validation_error(
                    "Organisation: a staff member stays with their organisation. "
                    "Register the person again for the other organisation."
                )
        status = await organisation_status(value)
        if status is None:
            validation_error(f"Organisation: {value} is not in the Organisation register.")
        if status != "ACTIVE":
            validation_error(f"Organisation: {value} is not Active.")
        record["organisation_id"] = value

    @staticmethod
    async def _role_fits_the_organisation(record: dict) -> None:
        """A bank's role for a bank's people only. A change of role alone does
        not carry the organisation: the register's is read. A first admin has
        no ORG- ID yet; the submit check compares the two (required_fields_mixin.py)."""
        role = _text(record, "role")
        if not role:
            return
        organisation_id = _text(record, "organisation_id") or _text(
            await stored_values(change_target.get(), ["organisation_id"]), "organisation_id")
        if ORGANISATION_ID_PATTERN.match(organisation_id):
            problem = role_type_problem(role, await organisation_type(organisation_id))
            if problem:
                validation_error(problem)

    @staticmethod
    async def _active_again_needs_an_active_organisation(record: dict) -> None:
        """A change request that makes a person Active again (the record
        header). A new record's ACTIVE is the column default, not a change."""
        target = change_target.get()
        if not target or _text(record, "record_status") != "ACTIVE" or record.get("organisation_id"):
            return
        stored = await stored_values(target, ["organisation_id", "link_internal_record_id"])
        organisation_id = _text(stored, "organisation_id")
        if organisation_id:
            if await organisation_status(organisation_id) != "ACTIVE":
                validation_error(
                    f"Cannot make this staff member Active: their organisation {organisation_id} is not Active."
                )
        elif _text(stored, "link_internal_record_id"):
            if await linked_organisation_status(_text(stored, "link_internal_record_id")) != "ACTIVE":
                validation_error("Cannot make this staff member Active: their organisation is not Active.")

    @staticmethod
    async def _check_contacts_unique(record: dict) -> None:
        """One email and one phone number per person: refuse a value that an
        active record or a live submission of any register of people already
        holds (see contact_uniqueness)."""
        # The record a change request is for, when the row does not name it:
        # a section is sent whole, so a row carries the record's own number.
        own = change_target.get() or str(record.get("internal_record_id") or "")
        message = await contact_uniqueness.taken({**record, "internal_record_id": own})
        if message:
            validation_error(message)

    @staticmethod
    async def _condition_context(record: dict, sections: list) -> dict:
        """The stored values of the fields the form's conditions read and the
        record does not carry: a save of the woreda alone does not carry the
        role its rule depends on. Read from the record a change request is for,
        else from the record with this record's id (the register, then the
        intake form). Empty when there is nothing to read."""
        wanted = sorted({
            field for _name, schema, is_list in sections if not is_list
            for field in condition_fields(schema)
            if field not in record and field.replace("_", "").isalnum()
        })
        if not wanted:
            return {}
        target = change_target.get() or str(record.get("internal_record_id") or "")
        if not target:
            return {}
        return await stored_values(target, wanted)

    @staticmethod
    def _fit_location(record: dict, sections: list, context: dict | None = None) -> None:
        """The place goes down to the woreda and no further (location_depth.py):
        what is deeper is cut back, and a place that stops above the woreda is
        refused with the level to choose."""
        rule = location_depth.find_rule(sections)
        if not rule:
            return
        problem = location_depth.fit_record(record, rule, context)
        if problem:
            validation_error(problem.replace("Work location", "Woreda", 1))

    @staticmethod
    async def _woreda_reaches_new_role(record: dict, sections: list) -> None:
        """A change request that makes a registered person a Bank Agent: the
        woreda the record will have (the one the request carries, else the one
        the register holds) must be there, since nothing adds it once the
        request is approved. A role sent as the register has it is not a
        change and is not checked."""
        target = change_target.get()
        rule = location_depth.find_rule(sections)
        if not target or not rule:
            return
        field = location_depth.position_field(rule)
        role = _text(record, field)
        if not role or role in location_depth.optional_positions(rule):
            return
        depth = location_depth.depth_for(rule, record)
        if depth == location_depth.NONE:
            return
        keys = ("geo_lowest_level_value_id", "geo_code_hierarchy_json")
        stored = await stored_values(target, [field, *keys])
        if not stored or _text(stored, field) == role:
            return
        place = record if any(key in record for key in keys) else stored
        chain = location_depth.chain_of(place.get("geo_code_hierarchy_json"))
        if chain and not is_blank(place.get("geo_lowest_level_value_id")) and location_depth.cut(chain, depth):
            return
        level = location_depth.label(depth)
        validation_error(f"Woreda: choose the {level}. A {ROLES.get(role, role)} needs one; send it with the role.")

    @staticmethod
    def _validate_required(record: dict, sections: list, context: dict | None = None) -> None:
        """Required fields (widget-required in the Staff form, with its show /
        hide / require conditions), for a record a person fills in. Only keys
        present in the record are checked here: the form saves one section at
        a time. A form left incomplete is refused when it is sent for approval.
        `context` gives the stored values a condition reads and the record
        does not carry: whether the woreda is required depends on the role."""
        source = _text(record, "source").upper()
        if source and source not in INTERACTIVE_SOURCES:
            return
        seen = {**{k: v for k, v in (context or {}).items() if k not in record and not is_blank(v)}, **record}
        if is_blank(seen.get("organisation_id")) and not is_blank(seen.get("link_internal_record_id")):
            # Linked to its organisation (a first Bank Admin entered with the bank): the ORG- ID comes later.
            seen["organisation_id"] = "linked"
        found = []
        for name, schema, is_list in sections:
            if is_list:
                continue
            phrases = problems(schema, seen, absent_is_missing=False)
            if phrases:
                found.append(describe(name, phrases))
        if found:
            validation_error("Required: " + "; ".join(found))

    @staticmethod
    def _flatten_location(record: dict) -> None:
        """The names and codes next to the woreda follow it: taken from the
        chain the record carries, emptied with the place."""
        if "geo_lowest_level_value_id" not in record:
            return
        if is_blank(record.get("geo_lowest_level_value_id")):
            record.update({name: None for name in FLAT_GEO_COLUMNS})
        elif location_depth.chain_of(record.get("geo_code_hierarchy_json")):
            record.update(location_names(record["geo_code_hierarchy_json"]))

    # ------------------------------------------------ after a change request --
    async def pre_approve(self, change_request, session):
        """One email and one phone number per person (contact_uniqueness),
        asked again when the change is applied: the value was free when the
        change request was made, and someone may have taken it while the
        request waited for its approvers. A renamed Master Data code (GENDER
        MALE -> Male) is applied as the list has it (choice_check.py)."""
        await super().pre_approve(change_request, session)
        await move_renamed_codes_when_applied(change_request, session, lambda: load_sections(STAFF_REGISTER_ID))
        fixed = await changed_fixed_field_by_change_request(
            REGISTER_TABLE, change_request, await load_sections(STAFF_REGISTER_ID), session
        )
        if fixed:
            validation_error("Cannot apply this change. " + fixed)
        message = await contact_uniqueness.taken_by_change_request(change_request, session)
        if message:
            validation_error("Cannot apply this change. " + message)

    # --------------------------------------------------- search / record name --
    _NAME_KEYS = ("first_name", "middle_name", "last_name")
    _SEARCH_KEYS = (
        "functional_record_id", "first_name", "middle_name", "last_name", "mobile_number", "email",
        "organisation_id", "role", "region_name", "zone_name", "woreda_name",
    )

    @staticmethod
    def _joined(payload: dict, keys, extra: list[str] | None) -> str:
        parts = [str(item).strip() for item in (extra or []) if str(item).strip()]
        parts.extend(str(payload.get(key) or "").strip() for key in keys if str(payload.get(key) or "").strip())
        return " ".join(parts).strip()

    def construct_search_text(self, payload: dict, extra: list[str] = None) -> str:
        return self._joined(payload, self._SEARCH_KEYS, extra)

    def construct_record_name(self, payload: dict, extra: list[str] = None) -> str:
        return self._joined(payload, self._NAME_KEYS, extra)
