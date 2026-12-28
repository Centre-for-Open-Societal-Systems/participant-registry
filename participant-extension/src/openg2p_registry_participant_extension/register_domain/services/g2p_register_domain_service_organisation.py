"""Domain rules for the Organisation register.

Looked up by the platform through G2PRegisterDomainFactory as
G2PRegisterDomainService<register mnemonic>, so the register mnemonic must be
"Organisation".

An organisation is a bank, and later any other partner organisation, that
operators register after its on-ground check and its MOU with ATI. The field
rules are A2C's rules for a bank today (oan_a2c bank_profile.py), so a bank
A2C reads from here passes A2C's own checks:

* legal name, brand name and the two contacts' names: one line, at most
  TEXT_MAX_LENGTH characters;
* entity type: one of ENTITY_TYPES, the form's dropdown;
* TIN (A2C's bank_code): 9 or 10 digits, nothing else; only surrounding spaces
  are trimmed, so the stored value is what was typed;
* website: optional, A2C's pattern;
* street address: one line, at most TEXT_MAX_LENGTH characters; postal code:
  4 to 6 digits;
* the work email, and the work, grievance and operations phone numbers, as the
  Staff register checks an email and a phone number.

One organisation per TIN: a save (form, change request) is refused when the
TIN already belongs to an active organisation or to an organisation submission
that is waiting for approval; the record being saved is left out by its id.
The unique index on active records (startup_migration.py) is the last guard.

The status: the record header makes an organisation Inactive, or Active again.
Inactive needs a reason, and is refused while the organisation has active
staff: make them Inactive first. Active again is refused while another active
organisation holds the TIN.

The partner ID is given by the registry when the organisation is approved; a
save never sets or changes it.
"""

import logging
import re

from openg2p_registry_core.services import G2PRegisterDomainService
from sqlalchemy import text

from ...geo_codes import GEO_NAME_KEYS, geo_codes
from . import location_depth
from .change_target import change_target
from .domain_validation_utils import validation_error
from .required_fields import describe, is_blank, load_sections, problems

_logger = logging.getLogger("g2p-register-domain-service")

ORGANISATION_REGISTER_ID = "8b3e4f0a-6c9d-4e5f-9f4b-0d7c3a9e5b10"
REGISTER_TABLE = "g2p_register_organisations"
INTAKE_TABLE = "g2p_intake_form_organisations"

# ---------------------------------------------------------------- the rules --
TEXT_MAX_LENGTH = 140
TEXT_LABELS = {
    "legal_name": "Legal name",
    "brand_name": "Brand name",
    "gro_name": "Grievance officer's name",
    "ops_name": "Operations contact's name",
    "address_line_1": "Street address",
}

# The form's dropdown: just Bank for now (decided 18 Dec 2026); other entity types may be added later.
ENTITY_TYPES = {"BANK": "Bank"}

TIN_PATTERN = re.compile(r"^[0-9]{9,10}$")
POSTAL_CODE_PATTERN = re.compile(r"^[0-9]{4,6}$")
# A2C's website pattern (oan_a2c doctype_schemas.WEBSITE_REGEX).
WEBSITE_PATTERN = re.compile(
    r"^(https?:\/\/)?(www\.)?[-a-zA-Z0-9@:%._\+~#=]{1,256}\.[a-zA-Z0-9()]{2,6}\b([-a-zA-Z0-9()@:%_\+.~#?&//=]*)$"
)
EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
# Ethiopian phone number: 9 digits, optionally after the trunk 0 or +251.
PHONE_PATTERN = re.compile(r"^(\+251|0)?[1-9][0-9]{8}$")
PHONE_LABELS = {
    "mobile_number": "Phone number",
    "gro_mobile": "Grievance officer's phone number",
    "ops_mobile": "Operations contact's phone number",
}

STATUSES = ("ACTIVE", "INACTIVE")
REASON_MAX_LENGTH = 200

# A record from the web intake form is filled in by a person; required fields
# are checked for those. A record without a source counts as one.
INTERACTIVE_SOURCES = {"WEB_INTAKE"}

# The names and codes kept next to the registered address, for the list and its filters.
GEO_LEVELS = ("region", "zone", "woreda", "kebele")
FLAT_GEO_COLUMNS = tuple(f"{level}_name" for level in GEO_LEVELS) + tuple(f"{level}_code" for level in GEO_LEVELS)


def location_names(chain) -> dict:
    """The names and codes of the registered address, from its chain
    (geo_code_hierarchy_json, a dict or its JSON text); every one None when
    there is no address."""
    chain = location_depth.chain_of(chain)
    names = {}
    for entry in (chain or {}).get("hierarchy") or []:
        if isinstance(entry, dict):
            level = str(entry.get("level_mnemonic") or entry.get("level") or "").strip().lower()
            names[level] = next((entry.get(key) for key in GEO_NAME_KEYS if str(entry.get(key) or "").strip()), None)
    return {**{f"{level}_name": names.get(level) for level in GEO_LEVELS}, **geo_codes(chain)}


# A TIN is held by an active organisation, or by an organisation submission that
# is waiting for approval or is approved and not yet written to the register.
_TIN_REGISTERED_SQL = (
    f'SELECT "functional_record_id" FROM "public"."{REGISTER_TABLE}" '
    'WHERE "tin" = :tin AND "record_status" = \'ACTIVE\' AND "internal_record_id"::text <> :own LIMIT 1'
)
_TIN_SUBMISSION_SQL = (
    f'SELECT s.application_reference FROM "public"."{INTAKE_TABLE}" f '
    "JOIN g2p_intake_form_submissions s ON s.submission_id::text = f.submission_id::text "
    "WHERE f.tin = :tin AND f.internal_record_id::text <> :own "
    "AND s.draft_status = 'FINAL' AND (s.approval_status = 'PENDING' OR "
    "(s.approval_status = 'APPROVED' AND s.register_ingest_process_status NOT IN ('PROCESSED', 'FAILED'))) "
    "ORDER BY s.finalized_at LIMIT 1"
)


async def find_tin_owner(tin: str, own_record_id: str) -> tuple[str | None, str | None]:
    """(ORG- ID of the active organisation, reference of another live
    submission) that already holds this TIN."""
    from openg2p_fastapi_common.context import dbengine

    params = {"tin": tin, "own": own_record_id or ""}
    async with dbengine.get().connect() as conn:
        row = (await conn.execute(text(_TIN_REGISTERED_SQL), params)).first()
        if row is not None:
            return str(row[0] or "another organisation"), None
        reference = (await conn.execute(text(_TIN_SUBMISSION_SQL), params)).scalar_one_or_none()
        return None, (str(reference) if reference else None)


def tin_duplicate_message(registered_id: str | None, other_reference: str | None) -> str | None:
    if registered_id:
        return (
            f"This TIN is already registered as {registered_id}. "
            "Open that organisation instead of registering it again."
        )
    if other_reference:
        return f"This TIN is already in submission {other_reference}, which is waiting for a decision."
    return None


# The active staff of an organisation, by the organisation record's id.
_ACTIVE_STAFF_SQL = (
    'SELECT COUNT(*) FROM "public"."g2p_register_staffs" s JOIN "public"."g2p_register_organisations" o '
    'ON s."organisation_id" = o."functional_record_id" '
    "WHERE o.\"internal_record_id\"::text = :id AND s.\"record_status\" = 'ACTIVE'"
)


async def active_staff_count(record_id: str) -> int:
    """How many active staff members the organisation with this record id has."""
    from openg2p_fastapi_common.context import dbengine

    async with dbengine.get().connect() as conn:
        return int((await conn.execute(text(_ACTIVE_STAFF_SQL), {"id": record_id})).scalar_one() or 0)


async def stored_values(record_id: str, fields: list[str]) -> dict:
    """The values the Organisation register holds for a record, else the
    latest ones of its intake form; {} when neither has the record."""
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


def _text(record: dict, field: str) -> str:
    value = record.get(field)
    return "" if value is None else str(value).strip()


class G2PRegisterDomainServiceOrganisation(G2PRegisterDomainService):
    async def validate_domain_attributes(self, records: list[dict]):
        sections = await load_sections(ORGANISATION_REGISTER_ID) if records else []
        for record in records:
            self._normalise_source(record)
            self._keep_partner_id(record)
            self._validate_texts(record)
            self._validate_entity_type(record)
            self._validate_tin(record)
            self._validate_website(record)
            self._validate_email(record)
            self._validate_phones(record)
            self._validate_postal_code(record)
            self._validate_status(record)
            self._validate_required(record, sections)
            await self._check_tin_unique(record)
            await self._active_again_keeps_the_tin_free(record)
            await self._inactive_has_no_active_staff(record)
            self._flatten_location(record)

    # ------------------------------------------------ after a change request --
    async def pre_approve(self, change_request, session):
        """The names and codes are applied with the address they follow."""
        await super().pre_approve(change_request, session)
        await location_depth.flatten_when_applied(change_request, session, self._flatten_location)

    # ------------------------------------------------------------ validation --
    @staticmethod
    def _normalise_source(record: dict) -> None:
        """Drop a blank source so an insert takes the column default and an
        update leaves the stored value alone."""
        if "source" in record and not _text(record, "source"):
            record.pop("source")

    @staticmethod
    def _keep_partner_id(record: dict) -> None:
        """The partner ID is the registry's to give, on approval: whatever a
        save carries for it is left out, so the stored value stays."""
        record.pop("partner_id", None)

    @staticmethod
    def _validate_texts(record: dict) -> None:
        for field, label in TEXT_LABELS.items():
            if field not in record:  # a partial update of other fields
                continue
            value = _text(record, field)
            if not value:
                record[field] = None
                continue
            if "\n" in value or "\r" in value:
                validation_error(f"{label}: write it on one line, without line breaks.")
            if len(value) > TEXT_MAX_LENGTH:
                validation_error(f"{label}: use {TEXT_MAX_LENGTH} characters or fewer (this one has {len(value)}).")
            record[field] = value

    @staticmethod
    def _validate_entity_type(record: dict) -> None:
        if "entity_type" not in record:
            return
        value = _text(record, "entity_type")
        if not value:
            record["entity_type"] = None
            return
        if value not in ENTITY_TYPES:
            validation_error("Entity type: choose one of " + ", ".join(ENTITY_TYPES.values()) + ".")
        record["entity_type"] = value

    @staticmethod
    def _validate_tin(record: dict) -> None:
        """9 or 10 digits. Only surrounding spaces are trimmed: a TIN typed with
        a dash or an inner space is refused rather than changed."""
        if "tin" not in record:
            return
        value = _text(record, "tin")
        if not value:
            record["tin"] = None
            return
        if not TIN_PATTERN.match(value):
            validation_error("TIN: enter 9 or 10 digits, with no spaces or other signs.")
        record["tin"] = value

    @staticmethod
    def _validate_website(record: dict) -> None:
        if "website" not in record:
            return
        value = _text(record, "website")
        if not value:
            record["website"] = None
            return
        if not WEBSITE_PATTERN.match(value):
            validation_error("Website: enter a web address, for example www.example.com.")
        record["website"] = value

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
    def _validate_phones(record: dict) -> None:
        for field, label in PHONE_LABELS.items():
            if field not in record:
                continue
            value = _text(record, field).replace(" ", "").replace("-", "")
            if not value:
                record[field] = None
                continue
            if not PHONE_PATTERN.match(value):
                validation_error(f"{label}: enter an Ethiopian phone number, for example 0911234567.")
            record[field] = value

    @staticmethod
    def _validate_postal_code(record: dict) -> None:
        if "postal_code" not in record:
            return
        value = _text(record, "postal_code")
        if not value:
            record["postal_code"] = None
            return
        if not POSTAL_CODE_PATTERN.match(value):
            validation_error("Postal code: enter 4 to 6 digits.")
        record["postal_code"] = value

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
            validation_error("Reason: say why the organisation is made Inactive.")

    @staticmethod
    def _validate_required(record: dict, sections: list) -> None:
        """Required fields (widget-required in the Organisation form), for a
        record a person fills in. Only keys present in the record are checked
        here: the form saves one section at a time. A form left incomplete is
        refused when it is sent for approval."""
        source = _text(record, "source").upper()
        if source and source not in INTERACTIVE_SOURCES:
            return
        found = []
        for name, schema, is_list in sections:
            if is_list:
                continue
            phrases = problems(schema, record, absent_is_missing=False)
            if phrases:
                found.append(describe(name, phrases))
        if found:
            validation_error("Required: " + "; ".join(found))

    @staticmethod
    async def _check_tin_unique(record: dict) -> None:
        """One organisation per TIN: refuse a TIN another active organisation
        or another live organisation submission already holds."""
        tin = record.get("tin")
        if not tin:
            return
        registered, other = await find_tin_owner(str(tin), str(record.get("internal_record_id") or ""))
        message = tin_duplicate_message(registered, other)
        if message:
            validation_error(message)

    @staticmethod
    async def _active_again_keeps_the_tin_free(record: dict) -> None:
        """Active again is refused while another active organisation holds the
        TIN: it was free for someone else while this one was Inactive. Only a
        change request (the record header) makes a record Active again; a new
        record's ACTIVE is the column default."""
        record_id = change_target.get()
        if not record_id or _text(record, "record_status") != "ACTIVE" or record.get("tin"):
            return
        tin = (await stored_values(record_id, ["tin"])).get("tin") if record_id else None
        if not tin:
            return
        registered, _ = await find_tin_owner(str(tin), record_id)
        if registered:
            validation_error(
                f"Cannot make this organisation Active: its TIN is now registered as {registered}."
            )

    @staticmethod
    async def _inactive_has_no_active_staff(record: dict) -> None:
        """An organisation is made Inactive once its staff are: an active staff
        member of an inactive organisation could still sign in."""
        record_id = change_target.get()
        if not record_id or _text(record, "record_status") != "INACTIVE":
            return
        count = await active_staff_count(record_id) if record_id else 0
        if count:
            validation_error(
                f"Cannot make this organisation Inactive: {count} of its staff are still Active. "
                "Make them Inactive first."
            )

    @staticmethod
    def _flatten_location(record: dict) -> None:
        """The names and codes next to the registered address follow it: taken
        from the chain the record carries, emptied with the address."""
        if "geo_lowest_level_value_id" not in record:
            return
        if is_blank(record.get("geo_lowest_level_value_id")):
            record.update({name: None for name in FLAT_GEO_COLUMNS})
        elif location_depth.chain_of(record.get("geo_code_hierarchy_json")):
            record.update(location_names(record["geo_code_hierarchy_json"]))

    # --------------------------------------------------- search / record name --
    _NAME_KEYS = ("legal_name",)
    _SEARCH_KEYS = (
        "functional_record_id", "legal_name", "brand_name", "tin", "partner_id", "email", "mobile_number",
        "region_name", "zone_name", "woreda_name",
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
