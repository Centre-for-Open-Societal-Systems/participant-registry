"""The record a change request being created is for.

A change request carries only the fields that changed, so a rule that needs
another field of the record (the Work location depends on the designation)
reads it from the stored record. The id of that record is kept here while the
change request is created (ChangeTargetMixin below sets it for every
register); None outside one.
"""

import contextvars
from typing import Any

change_target: contextvars.ContextVar = contextvars.ContextVar("change_target", default=None)

# Ids of the table rows the change request deletes. The platform drops DELETE
# rows before a domain service sees the payload, so a rule about the list as it
# will be after the change reads them here. Empty outside one.
change_deleted: contextvars.ContextVar = contextvars.ContextVar("change_deleted", default=frozenset())


class ChangeTargetMixin:
    """Placed ahead of the platform's change request service: remembers which
    record a change request is for while it is created, and the ids of the
    table rows it deletes (change_deleted)."""

    async def create_change_request(self, change_request_request_payload, *args, **kwargs):
        target = str(getattr(change_request_request_payload, "internal_record_id", None) or "")
        items = getattr(change_request_request_payload, "change_payload", None) or []
        deleted = frozenset(
            str(_item_value(item, "internal_record_id") or "")
            for item in items
            if _item_value(item, "edit_action") == "DELETE"
        ) - {""}
        token = change_target.set(target)
        deleted_token = change_deleted.set(deleted)
        try:
            return await super().create_change_request(change_request_request_payload, *args, **kwargs)
        finally:
            change_deleted.reset(deleted_token)
            change_target.reset(token)


def _item_value(item: Any, key: str) -> Any:
    return item.get(key) if isinstance(item, dict) else getattr(item, key, None)
