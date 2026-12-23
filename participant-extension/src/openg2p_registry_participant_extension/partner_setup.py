"""An approved bank becomes a partner of OAN's partner APIs.

A bank in the Organisation register needs three things before its staff can
ask a farmer for consent and pull the farmer's data, and the registry sets up
all three once the organisation is approved and has its ORG- ID:

- Partner Management: the partner, under the partner ID, with a public key.
  Partner Management takes no partner without a key, and bank staff sign
  nothing (they call with a token and a consent ID), so the registry makes a
  key and keeps no private half: a key nobody can sign with. A bank that will
  sign its own requests later gets its real key through a key update there.
  The registry files the onboarding request and approves it with its own
  service account: the organisation was already approved in the registry.
- The Consent Manager: the partner's binding (PARTNER_SETUP_CM_BINDING),
  under the partner ID, with its policy: which purposes, which data scopes.
  The Consent Manager allows one binding per audience, so a bank has one: to
  the aggregation layer, whose scope ids name the registries
  (FARMER_REGISTRY.farmer_personal_details). A policy is sent only when it
  differs from the one in force, since every send makes a new policy version
  there.
- The organisation's partner_id: written last, once both are in place. It is
  what the Keycloak worker waits for (keycloak_users.py): every staff account
  carries it, the attribute the Consent Manager reads from the token.

The partner ID is the organisation's ORG- ID, the same in all of them.

An organisation that stops being active is disabled in Partner Management and
its binding suspended in the Consent Manager; one active again is enabled and
its binding made active. What was done is kept in the table
partner_setups, one row per organisation, so an organisation is not sent
twice and a failure can be read (status FAILED, last_error). A failure is
tried again by the same retry plan as the Keycloak worker's.

It is off unless PARTNER_SETUP_ENABLED is "true".

Settings (environment of the celery worker):
  PARTNER_SETUP_ENABLED        "true" to switch it on
  PARTNER_SETUP_PM_URL         Partner Management's admin API (staff portal API)
  PARTNER_SETUP_CM_URL         the Consent Manager's API
  PARTNER_SETUP_TOKEN_URL, PARTNER_SETUP_CLIENT_ID, PARTNER_SETUP_CLIENT_SECRET
                               a staff-realm service account holding Partner
                               Management's partner_manager role and the
                               Consent Manager's CONSENT_MANAGER_ADMIN; default:
                               the AWE / Master Data client the worker already
                               uses (register_domain/services/awe_service_token.py)
  PARTNER_SETUP_CM_BINDING     JSON object, the binding:
                               {"controller_id": "aggregation_layer",
                                "allowed_purposes": [...],
                                "allowed_data_scopes": [...], ...}; every key
                               but controller_id is the Consent Manager's
                               policy, sent as it is
  PARTNER_SETUP_BATCH          organisations per run, default 10
  PARTNER_SETUP_RETRY_SECONDS  default 600, PARTNER_SETUP_RETRY_DAYS default 7
"""

from __future__ import annotations

import json
import logging
import os
from typing import Any
from urllib.parse import quote

import httpx
from sqlalchemy import text

from .keycloak_users import retry_plan

_logger = logging.getLogger("partner-setup")

TABLE = "partner_setups"
TRIGGER_TASKS = frozenset({"functional_id_allocation_worker", "functional_id_updation_worker"})
_ADVISORY_LOCK = 760417212
# Partner Management's answer to an onboarding of a partner it already has.
PM_ALREADY_EXISTS = "PM-PRT-409"
# A closing or opening that failed is tried again after this many seconds.
CLOSE_WAIT = 900
STOP_AFTER = 3
DESCRIPTION = "Organisation approved in the Participant Registry"

CREATE_TABLE = f"""
    CREATE TABLE IF NOT EXISTS "public"."{TABLE}" (
        internal_record_id VARCHAR PRIMARY KEY,
        partner_id VARCHAR NOT NULL,
        status VARCHAR NOT NULL,
        attempts INTEGER NOT NULL DEFAULT 0,
        last_error TEXT,
        cm_bindings JSONB NOT NULL DEFAULT '{{}}'::jsonb,
        updated_at TIMESTAMP NOT NULL DEFAULT now(),
        closed BOOLEAN NOT NULL DEFAULT false,
        close_error TEXT,
        close_at TIMESTAMP
    )
"""

# Active banks (the policy is a bank's) with their ORG- ID whose partner is not set up yet, or
# whose setup failed and is due again.
PENDING = f"""
    SELECT o.internal_record_id, o.functional_record_id, o.legal_name
    FROM "public"."g2p_register_organisations" o
    LEFT JOIN "public"."{TABLE}" p ON p.internal_record_id = o.internal_record_id
    WHERE o.record_status = 'ACTIVE' AND o.entity_type = 'BANK'
      AND o.functional_record_id LIKE 'ORG-%'
      AND (p.internal_record_id IS NULL
           OR (p.status = 'FAILED' AND p.attempts < :max_attempts
               AND p.updated_at < now() - make_interval(secs => (CAST(:delays AS integer[]))[LEAST(p.attempts, :steps)])))
    ORDER BY (p.internal_record_id IS NOT NULL), o.created_at
    LIMIT :batch
"""

OUTCOME = f"""
    INSERT INTO "public"."{TABLE}" (internal_record_id, partner_id, status, attempts, last_error, cm_bindings, updated_at)
    VALUES (:id, :partner_id, :status, 1, :error, CAST(:bindings AS jsonb), now())
    ON CONFLICT (internal_record_id) DO UPDATE SET
        partner_id = EXCLUDED.partner_id,
        status = EXCLUDED.status,
        attempts = "{TABLE}".attempts + 1,
        last_error = EXCLUDED.last_error,
        cm_bindings = "{TABLE}".cm_bindings || EXCLUDED.cm_bindings,
        updated_at = now()
"""

# The partner ID goes on the organisation once its partner is set up; it is
# never changed after that.
WRITE_PARTNER_ID = """
    UPDATE "public"."g2p_register_organisations"
    SET partner_id = :partner_id
    WHERE internal_record_id = :id AND COALESCE(partner_id, '') = ''
"""

_FOLLOW = f"""
    SELECT p.internal_record_id, p.partner_id, p.cm_bindings
    FROM "public"."{TABLE}" p
    JOIN "public"."g2p_register_organisations" o ON o.internal_record_id = p.internal_record_id
    WHERE p.status = 'DONE' AND {{which}}
      AND (p.close_error IS NULL OR p.close_at IS NULL OR p.close_at < now() - make_interval(secs => :wait))
    ORDER BY p.close_at NULLS FIRST, p.updated_at
    LIMIT :batch
"""
TO_CLOSE = _FOLLOW.format(which="o.record_status <> 'ACTIVE' AND NOT p.closed")
TO_OPEN = _FOLLOW.format(which="o.record_status = 'ACTIVE' AND p.closed")
CLOSE_OUTCOME = f"""
    UPDATE "public"."{TABLE}" SET closed = :closed, close_error = :error, close_at = now()
    WHERE internal_record_id = :id
"""


class Unavailable(RuntimeError):
    """A service could not be reached, or gave no token: nothing about an
    organisation is wrong, so the run stops and no attempt is counted."""


class Refused(RuntimeError):
    """A service refused one request (401, 403, 5xx, or an answer that makes no
    sense): the organisation fails with the reason and the run goes on."""


def _text(name: str, default: str = "") -> str:
    return os.environ.get(name, "").strip() or default


def _number(name: str, default: int) -> int:
    try:
        return int(_text(name) or default)
    except ValueError:
        return default


def cm_bindings(raw: str) -> list[dict]:
    """PARTNER_SETUP_CM_BINDING, as the list of the one binding to make (none
    when unset). Anything that is not a JSON object with a controller_id gives
    none and a logged error: the Consent Manager allows one binding per
    audience, so a list is refused too."""
    if not raw:
        return []
    try:
        value = json.loads(raw)
    except ValueError:
        _logger.error("PARTNER_SETUP_CM_BINDING is not valid JSON; no Consent Manager binding will be made")
        return []
    if not isinstance(value, dict) or not str(value.get("controller_id") or "").strip():
        _logger.error("PARTNER_SETUP_CM_BINDING must be one JSON object with a controller_id (the Consent Manager "
                      "allows one binding per partner); no Consent Manager binding will be made")
        return []
    return [value]


def settings() -> dict:
    from .register_domain.services.awe_service_token import service_token_settings

    shared = service_token_settings()
    delays = retry_plan(_number("PARTNER_SETUP_RETRY_SECONDS", 600), _number("PARTNER_SETUP_RETRY_DAYS", 7))
    return {
        "enabled": _text("PARTNER_SETUP_ENABLED").lower() == "true",
        "pm_url": _text("PARTNER_SETUP_PM_URL").rstrip("/"),
        "cm_url": _text("PARTNER_SETUP_CM_URL").rstrip("/"),
        "token_url": _text("PARTNER_SETUP_TOKEN_URL", shared["token_url"]),
        "client_id": _text("PARTNER_SETUP_CLIENT_ID", shared["client_id"]),
        "client_secret": _text("PARTNER_SETUP_CLIENT_SECRET", shared["client_secret"]),
        "bindings": cm_bindings(_text("PARTNER_SETUP_CM_BINDING")),
        "batch": _number("PARTNER_SETUP_BATCH", 10),
        "retry_seconds": _number("PARTNER_SETUP_RETRY_SECONDS", 600),
        "retry_delays": delays,
        "max_attempts": len(delays) + 1,
    }


def throwaway_key(partner_id: str) -> dict:
    """A public key whose private half is never kept: Partner Management
    requires a key, and nothing the registry sets up signs with it."""
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    public = ec.generate_private_key(ec.SECP256R1()).public_key()
    pem = public.public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
    return {"public_key": pem.decode(), "kid": f"{partner_id}-registry", "algorithm": "ES256"}


def _codes(body: Any) -> set[str]:
    """Partner Management puts its own error code in the body (HTTP 400 with PM-PRT-409, say)."""
    if isinstance(body, dict):
        return {str(item.get("code")) for item in body.get("errors") or [] if isinstance(item, dict)}
    return set()


def _items(body: Any) -> list:
    if isinstance(body, list):
        return body
    if isinstance(body, dict):
        for key in ("requests", "items", "data"):
            if isinstance(body.get(key), list):
                return body[key]
    return []


class Partners:
    """The Partner Management and Consent Manager admin calls this needs, with
    the service account's token."""

    def __init__(self, cfg: dict, client: httpx.Client | None = None):
        self.cfg = cfg
        self.http = client or httpx.Client(timeout=30)
        self._token: str | None = None

    def _bearer(self) -> str:
        if self._token:
            return self._token
        missing = [k for k in ("pm_url", "cm_url", "token_url", "client_id", "client_secret") if not self.cfg.get(k)]
        if missing:
            raise Unavailable("settings missing: " + ", ".join(missing))
        try:
            response = self.http.post(self.cfg["token_url"], data={
                "grant_type": "client_credentials",
                "client_id": self.cfg["client_id"],
                "client_secret": self.cfg["client_secret"],
            })
        except httpx.HTTPError as error:
            raise Unavailable(f"token request failed: {error}") from error
        if response.status_code >= 400:
            raise Unavailable(f"the service account was refused a token ({response.status_code})")
        self._token = response.json()["access_token"]
        return self._token

    def call(self, method: str, url: str, **kwargs) -> tuple[int, Any]:
        try:
            response = self.http.request(method, url, headers={"Authorization": "Bearer " + self._bearer()}, **kwargs)
        except httpx.HTTPError as error:
            raise Unavailable(f"{method} {url.split('?')[0]} failed: {error}") from error
        if response.status_code == 401:
            self._token = None  # an expired token: the next call gets a new one
        if response.status_code in (401, 403) or response.status_code >= 500:
            raise Refused(f"{method} {url.split('?')[0]} answered {response.status_code}"
                          + (": the service account needs partner_manager and CONSENT_MANAGER_ADMIN"
                             if response.status_code in (401, 403) else ""))
        try:
            body = response.json() if response.content else None
        except ValueError:
            body = None
        return response.status_code, body

    # Partner Management

    def pm(self, method: str, path: str, **kwargs) -> tuple[int, Any]:
        return self.call(method, self.cfg["pm_url"] + path, **kwargs)

    def pm_partner(self, partner_id: str) -> dict | None:
        status, body = self.pm("GET", "/partners/" + quote(partner_id, safe=""))
        if status == 404:
            return None
        if status != 200 or not isinstance(body, dict):
            raise Refused(f"Partner Management lookup of {partner_id} answered {status}")
        return body

    def pm_approve(self, partner_id: str, request_id: str) -> None:
        status, body = self.pm("POST", f"/partners/requests/{quote(str(request_id), safe='')}/approve", json={})
        if status >= 300:
            raise Refused(f"Partner Management refused to approve the onboarding of {partner_id} "
                          f"({status} {sorted(_codes(body))})")

    def ensure_pm_partner(self, partner_id: str, name: str) -> str:
        """Make the partner active in Partner Management; what was done."""
        found = self.pm_partner(partner_id)
        if found is None:
            status, body = self.pm("POST", "/partners/requests/onboarding", json={
                "partner_id": partner_id, "name": name, "org_name": name, "description": DESCRIPTION,
                "keys": [throwaway_key(partner_id)]})
            if status < 300 and isinstance(body, dict) and body.get("id"):
                self.pm_approve(partner_id, body["id"])
                return "onboarded"
            if PM_ALREADY_EXISTS not in _codes(body):
                raise Refused(f"Partner Management refused the onboarding of {partner_id} ({status} {sorted(_codes(body))})")
            found = self.pm_partner(partner_id)  # made meanwhile, by an earlier try
            if found is None:
                raise Refused(f"Partner Management says {partner_id} exists but does not show it")
        state = found.get("status")
        if state == "active":
            return "active"
        if state == "created":
            status, body = self.pm("GET", "/partners/requests",
                                   params={"status": "created", "partner_id": partner_id})
            open_requests = [r for r in _items(body) if r.get("request_type") in (None, "onboarding")
                             and r.get("partner_id") in (None, partner_id)]
            if status != 200 or not open_requests:
                raise Refused(f"{partner_id} waits in Partner Management with no open onboarding request "
                              "(rejected there?): a partner manager has to look at it")
            self.pm_approve(partner_id, open_requests[0]["id"])
            return "approved"
        if state == "disabled":
            self.set_pm_enabled(partner_id, True)
            return "enabled"
        raise Refused(f"{partner_id} is {state!r} in Partner Management")

    def set_pm_enabled(self, partner_id: str, enabled: bool) -> None:
        action = "enable" if enabled else "disable"
        status, body = self.pm("POST", f"/partners/{quote(partner_id, safe='')}/{action}", json={})
        if status == 404:
            return  # nothing to switch off; nothing to switch on is found on the next setup
        if status >= 300:
            raise Refused(f"Partner Management did not {action} {partner_id} ({status} {sorted(_codes(body))})")

    # Consent Manager

    def cm(self, method: str, path: str, **kwargs) -> tuple[int, Any]:
        return self.call(method, self.cfg["cm_url"] + "/consent/v1/partners" + path, **kwargs)

    def ensure_cm_binding(self, partner_id: str, name: str, binding: dict) -> str:
        """The Consent Manager id of the partner's binding to this controller,
        active and with the wanted policy in force."""
        controller = str(binding["controller_id"])
        # By audience, whatever controller it names: the Consent Manager has at
        # most one binding per audience.
        status, body = self.cm("GET", "")
        if status != 200:
            raise Refused(f"the Consent Manager did not list its bindings ({status})")
        found = next((b for b in _items(body) if b.get("audience") == partner_id), None)
        if found is not None and found.get("controller_id") != controller:
            raise Refused(f"{partner_id} is bound to {found.get('controller_id')!r} in the Consent Manager, not "
                          f"{controller!r}: a Consent Manager administrator has to decide which it is")
        if found is None:
            status, body = self.cm("POST", "", json={
                "audience": partner_id, "controller_id": controller, "partner_mgmt_id": partner_id, "name": name})
            if status >= 300 or not isinstance(body, dict) or not body.get("id"):
                raise Refused(f"the Consent Manager refused the binding of {partner_id} to {controller} ({status})")
            found = body
        cm_id = str(found["id"])
        if found.get("status") not in (None, "active"):
            self.set_cm_active(cm_id, True)
        wanted = {k: v for k, v in binding.items() if k != "controller_id"}
        status, current = self.cm("GET", f"/{quote(cm_id, safe='')}/policy")
        in_force = current if status == 200 and isinstance(current, dict) else {}
        if any(in_force.get(k) != v for k, v in wanted.items()):
            status, body = self.cm("PUT", f"/{quote(cm_id, safe='')}/policy", json=wanted)
            if status >= 300:
                raise Refused(f"the Consent Manager refused the policy of {partner_id} for {controller} ({status}: "
                              f"{str(body)[:200]})")
            if isinstance(body, dict) and body.get("status") == "pending":
                _logger.info("Partner setup: the policy of %s for %s waits for approval in the Consent Manager",
                             partner_id, controller)
        return cm_id

    def set_cm_active(self, cm_id: str, active: bool) -> None:
        status, _ = self.cm("PATCH", f"/{quote(cm_id, safe='')}",
                            json={"status": "active" if active else "suspended"})
        if status == 404:
            return
        if status >= 300:
            raise Refused(f"the Consent Manager did not {'reactivate' if active else 'suspend'} binding {cm_id} ({status})")


def set_up(partners: Partners, org: dict, cfg: dict, bindings: dict) -> None:
    """Partner Management, then each Consent Manager binding. `bindings`
    (controller -> Consent Manager id) is filled as they are made, so a
    failure halfway keeps what was done."""
    partner_id = str(org["functional_record_id"])
    name = str(org.get("legal_name") or partner_id).strip() or partner_id
    partners.ensure_pm_partner(partner_id, name)
    for binding in cfg["bindings"]:
        bindings[str(binding["controller_id"])] = partners.ensure_cm_binding(partner_id, name, binding)


def follow_status(conn, partners: Partners, cfg: dict) -> tuple[int, int, str | None]:
    """Disable the partner of an organisation that is no longer active, and
    enable again one this code disabled when the organisation is active
    again: (closed, reopened, why the step stopped or None)."""
    params = {"batch": cfg["batch"], "wait": CLOSE_WAIT}
    done, refused = {False: 0, True: 0}, 0
    for query, enabled in ((TO_CLOSE, False), (TO_OPEN, True)):
        for row in conn.execute(text(query), params).mappings().all():
            outcome = {"id": row["internal_record_id"], "closed": not enabled, "error": None}
            try:
                partners.set_pm_enabled(row["partner_id"], enabled)
                for cm_id in (row["cm_bindings"] or {}).values():
                    partners.set_cm_active(str(cm_id), enabled)
                done[enabled] += 1
                refused = 0
            except Unavailable as error:
                return done[False], done[True], str(error)[:500]
            except Exception as error:  # noqa: BLE001 - one organisation must not stop the others
                outcome["closed"], outcome["error"] = enabled, str(error)[:500]
                refused = refused + 1 if isinstance(error, Refused) else 0
                _logger.error("Partner setup: %s was not %s: %s", row["partner_id"],
                              "enabled" if enabled else "disabled", outcome["error"])
            conn.execute(text(CLOSE_OUTCOME), outcome)
            conn.commit()
            if refused >= STOP_AFTER:
                return done[False], done[True], f"{STOP_AFTER} refusals in a row, the last: {outcome['error']}"[:500]
    return done[False], done[True], None


def sync_pending(engine, cfg: dict | None = None, partners: Partners | None = None) -> dict:
    """Set up the partner of every organisation that still needs one, up to a
    batch, then follow status changes. Returns counts by outcome."""
    cfg = cfg or settings()
    counts = {"DONE": 0, "FAILED": 0, "CLOSED": 0, "REOPENED": 0}
    delays = cfg["retry_delays"]
    due = {"max_attempts": cfg["max_attempts"], "delays": delays, "steps": len(delays), "batch": cfg["batch"]}
    with engine.connect() as conn:
        if not conn.execute(text("SELECT pg_try_advisory_lock(:key)"), {"key": _ADVISORY_LOCK}).scalar():
            return counts
        try:
            conn.execute(text(CREATE_TABLE))
            conn.commit()
            rows = conn.execute(text(PENDING), due).mappings().all()
            partners = partners or Partners(cfg)
            stopped, refused = None, 0
            for row in rows:
                org = dict(row)
                bindings: dict[str, str] = {}
                outcome = {"id": org["internal_record_id"], "partner_id": org["functional_record_id"],
                           "status": "FAILED", "error": None}
                try:
                    set_up(partners, org, cfg, bindings)
                    outcome["status"] = "DONE"
                    refused = 0
                except Unavailable as error:
                    stopped = str(error)[:500]
                    break
                except Exception as error:  # noqa: BLE001 - one organisation must not stop the others
                    outcome["error"] = str(error)[:500]
                    refused = refused + 1 if isinstance(error, Refused) else 0
                    _logger.error("Partner setup of %s failed: %s", org["functional_record_id"], outcome["error"])
                conn.execute(text(OUTCOME), {**outcome, "bindings": json.dumps(bindings)})
                if outcome["status"] == "DONE":
                    conn.execute(text(WRITE_PARTNER_ID), {"id": outcome["id"], "partner_id": outcome["partner_id"]})
                conn.commit()
                counts[outcome["status"]] += 1
                if refused >= STOP_AFTER:
                    stopped = f"{STOP_AFTER} organisations refused in a row, the last: {outcome['error']}"[:500]
                    break
            if stopped is None:
                counts["CLOSED"], counts["REOPENED"], stopped = follow_status(conn, partners, cfg)
            if stopped is not None:
                _logger.warning("Partner setup: stopped, %s (runs again later)", stopped)
        finally:
            conn.execute(text("SELECT pg_advisory_unlock(:key)"), {"key": _ADVISORY_LOCK})
            conn.commit()
    if any(counts.values()):
        _logger.info("Partner setup: %s set up, %s failed, %s disabled, %s enabled again",
                     counts["DONE"], counts["FAILED"], counts["CLOSED"], counts["REOPENED"])
    return counts


def run_quietly() -> None:
    """One run from the worker; never raises into the task that triggered it."""
    try:
        cfg = settings()
        if not cfg["enabled"]:
            return
        from openg2p_registry_celery_worker.engine import Engine

        sync_pending(Engine.get_engine(), cfg)
    except Exception as error:  # noqa: BLE001
        _logger.error("Partner setup: run failed: %s", error)


def start_retry_timer() -> None:
    """A daemon thread in the worker's main process that runs again every
    PARTNER_SETUP_RETRY_SECONDS, for organisations that failed while a service was down."""
    import threading
    import time

    cfg = settings()
    if not cfg["enabled"]:
        return

    def loop() -> None:
        while True:
            time.sleep(max(cfg["retry_seconds"], 60))
            run_quietly()

    threading.Thread(target=loop, name="partner-setup", daemon=True).start()
