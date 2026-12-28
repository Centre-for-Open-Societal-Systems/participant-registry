"""Derived values on the participant registers, kept in step on every way in.

validate_domain_attributes changes the records it is given. On the intake form
those are the rows that are saved; a change request validates a copy, so
pre_approve applies the same changes to the stored payload (the same pattern as
Farmer registry's services/derivations.py).
"""

import asyncio
import copy
import json
import logging

from openg2p_registry_core.models import G2PRegisterChangeRequestPayload
from openg2p_registry_core.models.enum import ChangeActionEnum
from sqlalchemy.orm import attributes

from ...geo_codes import GEO_NAME_KEYS, geo_codes
from . import location_depth
from .required_fields import is_blank

_logger = logging.getLogger("oan-derivations")

GEO_LEVELS = ("region", "zone", "woreda", "kebele")
FLAT_GEO_COLUMNS = tuple(f"{level}_name" for level in GEO_LEVELS) + tuple(f"{level}_code" for level in GEO_LEVELS)
GEO_KEYS = ("geo_lowest_level_value_id", "geo_code_hierarchy_json")

# The first read loads every level of the geography; later ones are cached.
GEO_READ_SECONDS = 30.0


def _geo_client():
    from openg2p_registry_core.helpers.master_data import MasterDataClient

    return MasterDataClient.get_component() or MasterDataClient()


async def _locate(record: dict) -> None:
    """Set the record's location chain from Master Data by its lowest unit, so
    the names and parents are Master Data's whatever the source sent. An
    unknown unit, or Master Data not answering, leaves it as sent."""
    unit_id = str(record.get("geo_lowest_level_value_id") or "").strip()
    if not unit_id:
        return
    try:
        hierarchy = await asyncio.wait_for(_geo_client().get_geo_hierarchy(unit_id), GEO_READ_SECONDS)
    except Exception as error:
        _logger.warning("Location names left as sent: Master Data could not be read (%s)", error or "timeout")
        return
    if not hierarchy:
        return
    sent = record.get("geo_code_hierarchy_json")
    record["geo_code_hierarchy_json"] = json.dumps(hierarchy, ensure_ascii=False) if isinstance(sent, str) else hierarchy


def location_names(chain) -> dict:
    """The names and codes of a location, from its chain
    (geo_code_hierarchy_json, a dict or its JSON text); every one None when
    there is no location."""
    chain = location_depth.chain_of(chain)
    names = {}
    for entry in (chain or {}).get("hierarchy") or []:
        if isinstance(entry, dict):
            level = str(entry.get("level_mnemonic") or entry.get("level") or "").strip().lower()
            names[level] = next((entry.get(key) for key in GEO_NAME_KEYS if str(entry.get(key) or "").strip()), None)
    return {**{f"{level}_name": names.get(level) for level in GEO_LEVELS}, **geo_codes(chain)}


def clean_phones(record: dict, fields: tuple[str, ...]) -> None:
    """Strip spaces and hyphens from phone fields present in the record."""
    for field in fields:
        if field not in record:
            continue
        value = str(record.get(field) or "").strip().replace(" ", "").replace("-", "")
        record[field] = value or None


def flatten_location(record: dict) -> None:
    """The names and codes next to the location follow it: taken from the
    chain the record carries, emptied with the location."""
    if "geo_lowest_level_value_id" not in record:
        return
    if is_blank(record.get("geo_lowest_level_value_id")):
        record.update({name: None for name in FLAT_GEO_COLUMNS})
    elif location_depth.chain_of(record.get("geo_code_hierarchy_json")):
        record.update(location_names(record["geo_code_hierarchy_json"]))


async def derive_record(
    record: dict,
    *,
    phone_fields: tuple[str, ...] = (),
    fit_location=None,
) -> None:
    """One shared derivation step for validate_domain_attributes and pre_approve:
    clean phones, look up the location chain in Master Data, cut the location
    back to its allowed depth (if fit_location is given), then derive the
    flat location names and codes."""
    clean_phones(record, phone_fields)
    if any(key in record for key in GEO_KEYS):
        await _locate(record)
        if fit_location is not None:
            result = fit_location(record)
            if asyncio.iscoroutine(result):
                await result
        flatten_location(record)


async def _payload_records(change_request, session):
    payload = await session.get(G2PRegisterChangeRequestPayload, change_request.change_request_id)
    if not payload or not payload.change_payload:
        return None, []
    skip = {ChangeActionEnum.DELETE.value, ChangeActionEnum.NO_CHANGE.value}
    return payload, [
        r for r in payload.change_payload
        if isinstance(r, dict) and r.get("edit_action") not in skip
    ]


async def derive_payload(
    change_request,
    session,
    *,
    phone_fields: tuple[str, ...] = (),
    fit_location=None,
) -> None:
    """Apply derive_record to the stored change-request payload rows before
    approval writes them."""
    payload, records = await _payload_records(change_request, session)
    if not records:
        return
    changed = False
    for record in records:
        before = copy.deepcopy(record)
        await derive_record(record, phone_fields=phone_fields, fit_location=fit_location)
        if record != before:
            changed = True
    if changed:
        attributes.flag_modified(payload, "change_payload")
