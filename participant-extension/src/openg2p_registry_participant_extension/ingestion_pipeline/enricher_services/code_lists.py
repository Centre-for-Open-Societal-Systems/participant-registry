"""Master Data code lists, read through the Master Data API.

The values come from the Master Data API (`/attributes/get_attribute_values`)
with the worker's client credentials (master_data_api.py), never from its
database, and are cached for a few minutes. The dropdown check
(register_domain/services/choice_check.py) reads them; which list a field uses
comes from the register metadata (widget-data-source.params.attribute_id).
"""

from __future__ import annotations

import json
import logging
import threading
import time
from typing import Any


from . import master_data_api

_logger = logging.getLogger("code-lists")

CACHE_SECONDS = 300

_lock = threading.Lock()
_value_cache: dict[str, tuple[float, dict[str, str]]] = {}                 # attribute -> (expires, code->display)


def _label_map(schema: Any) -> dict[str, str]:
    """{field: widget label} from a section schema, for error messages."""
    out: dict[str, str] = {}

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            path = node.get("widget-data-path")
            if isinstance(path, str) and "." in path:
                out.setdefault(path.rsplit(".", 1)[-1], str(node.get("widget-label") or ""))
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    walk(schema)
    return out


def _values_from_api(attribute_id: str, timeout: float | None = None) -> dict[str, str]:
    payload = master_data_api.post(
        "/attributes/get_attribute_values", {"attribute_id": attribute_id},
        {"current_page": 1, "page_size": 1000}, timeout=timeout,
    ) or {}
    rows = payload.get("attribute_values") if isinstance(payload, dict) else payload
    out: dict[str, str] = {}
    for row in rows or []:
        value_id = row.get("value_id")
        if not value_id:
            continue
        out[value_id] = row.get("value_display") or row.get("value_code") or value_id
        out.setdefault("__i18n__" + value_id, json.dumps(row.get("display_name_i18n") or row.get("display_i18n") or {}))
        if row.get("value_code") and row["value_code"] != value_id:
            out.setdefault("__code__" + row["value_code"], value_id)
    return out


MAX_CHOICES_SHOWN = 10


def format_choices(displays: list[str]) -> str:
    """The choices for an error message: at most ten, then "and N more"."""
    shown = ", ".join(displays[:MAX_CHOICES_SHOWN])
    extra = len(displays) - MAX_CHOICES_SHOWN
    return f"{shown} and {extra} more" if extra > 0 else shown


def attribute_values(attribute_id: str, timeout: float | None = None) -> dict[str, str]:
    """{value_id: display} for a Master Data list, cached. Entries prefixed
    __code__ and __i18n__ carry alternate codes and translated displays. An
    empty list is not cached, so a list published a moment later is seen."""
    with _lock:
        hit = _value_cache.get(attribute_id)
        if hit and hit[0] > time.monotonic():
            return hit[1]
    values = _values_from_api(attribute_id, timeout)
    if not any(not k.startswith("__") for k in values):
        _logger.warning("Master Data list %s has no values; not cached", attribute_id)
        return values
    with _lock:
        _value_cache[attribute_id] = (time.monotonic() + CACHE_SECONDS, values)
    return values


def invalidate() -> None:
    with _lock:
        _value_cache.clear()
