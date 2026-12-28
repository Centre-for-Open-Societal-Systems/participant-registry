"""Fields that do not change once a record is in the register.

A widget marked "oan-fixed-after-registration" in a section's form is entered
when the person is registered and is read-only afterwards. The form disables it
on the record page (its widget-data-options); this is the same rule on the
server, for a change request made through an API. A value the register does
not hold yet can still be given once.

A Staff member's work email is such a field: it is their sign-in, and the
registry does not carry a new one to their Keycloak account (keycloak_users.py).
"""

from typing import Any

from sqlalchemy import text

from .required_fields import fields_in_schema

MARKER = "oan-fixed-after-registration"


def fixed_fields(sections: list[tuple[str, Any, bool]]) -> dict[str, str]:
    """{field: label} of the marked widgets of a register's sections."""
    found: dict[str, str] = {}

    def walk(node: Any) -> None:
        if isinstance(node, list):
            for item in node:
                walk(item)
        elif isinstance(node, dict):
            if node.get(MARKER):
                for field in fields_in_schema(node):
                    found[field] = str(node.get("widget-label") or field)
            for value in node.values():
                walk(value)

    for _name, schema, is_list in sections:
        if not is_list:
            walk(schema)
    return found


def _comparable(value: Any) -> str:
    return "" if value is None else str(value).strip().lower()


async def changed_fixed_field(
    table: str, record_id: str, record: dict, sections: list, session: Any = None
) -> str | None:
    """Why this row cannot be saved on the registered record with this id: it
    gives a fixed field another value. None when it does not, or when the
    register (`table`) does not hold the record yet."""
    fixed = {field: label for field, label in fixed_fields(sections).items() if field in record}
    if not record_id or not fixed:
        return None
    columns = ", ".join(f'"{field}"' for field in fixed)
    query = text(f'SELECT {columns} FROM "public"."{table}" WHERE "internal_record_id" = :id LIMIT 1')
    if session is None:
        from openg2p_fastapi_common.context import dbengine

        async with dbengine.get().connect() as conn:
            stored = (await conn.execute(query, {"id": record_id})).mappings().first()
    else:
        stored = (await session.execute(query, {"id": record_id})).mappings().first()
    for field, label in fixed.items():
        held = _comparable(stored[field]) if stored else ""
        if held and _comparable(record[field]) != held:
            return f"{label}: it cannot be changed after registration."
    return None


async def changed_fixed_field_by_change_request(
    table: str, change_request: Any, sections: list, session: Any
) -> str | None:
    """changed_fixed_field for a change request that is being applied."""
    from openg2p_registry_core.models import G2PRegisterChangeRequestPayload

    payload = await session.get(G2PRegisterChangeRequestPayload, change_request.change_request_id)
    for item in (payload.change_payload if payload else None) or []:
        if not isinstance(item, dict) or item.get("edit_action") in ("DELETE", "NO_CHANGE"):
            continue
        message = await changed_fixed_field(
            table, str(change_request.internal_record_id), item, sections, session
        )
        if message:
            return message
    return None
