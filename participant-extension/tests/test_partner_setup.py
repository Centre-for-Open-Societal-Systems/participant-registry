"""An approved organisation becomes a partner in Partner Management and the
Consent Manager (partner_setup.py)."""

import json
import os
import unittest
from unittest import mock

import httpx

from openg2p_registry_participant_extension import partner_setup as ps

BINDING = {"controller_id": "aggregation_layer", "allowed_purposes": ["loan_origination"],
           "allowed_data_scopes": ["FARMER_REGISTRY.farmer_personal_details", "LIVESTOCK_REGISTRY.livestock_details"],
           "required_auth_method": "otp"}
BINDINGS = [BINDING]
CFG = {"pm_url": "http://pm", "cm_url": "http://cm", "token_url": "http://kc/token", "client_id": "registry",
       "client_secret": "s", "bindings": BINDINGS, "batch": 10, "retry_delays": [120, 300], "max_attempts": 3,
       "retry_seconds": 600}
ORG = {"internal_record_id": "org-1", "functional_record_id": "ORG-8503961297", "legal_name": "Upload Test Bank"}


class Services:
    """Partner Management and the Consent Manager, as far as the setup uses them."""

    def __init__(self, pm_status=None, pm_open_request=False, cm_down=False, refuse_onboarding=None):
        self.pm = {} if pm_status is None else {"ORG-8503961297": {"partner_id": "ORG-8503961297", "status": pm_status}}
        self.requests = ([{"id": "req-0", "request_type": "onboarding", "partner_id": "ORG-8503961297",
                           "status": "created"}] if pm_open_request else [])
        self.bindings, self.policies, self.calls = {}, {}, []
        self.cm_down, self.refuse_onboarding = cm_down, refuse_onboarding
        self.onboarded = []
        self.hidden_lookups = 0  # lookups that miss a partner that is there (made by an earlier try meanwhile)

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path, method = request.url.path, request.method
        is_json = request.headers.get("content-type", "").startswith("application/json")
        body = json.loads(request.content) if request.content and is_json else None
        self.calls.append((method, request.url.host, path))
        if path == "/token":
            return httpx.Response(200, json={"access_token": "t"})
        if request.url.host == "pm":
            return self.partner_management(method, path, body, request)
        if self.cm_down:
            return httpx.Response(503)
        return self.consent_manager(method, path, body, request)

    def partner_management(self, method, path, body, request):
        if method == "POST" and path == "/partners/requests/onboarding":
            if self.refuse_onboarding:
                return httpx.Response(400, json={"errors": [{"code": self.refuse_onboarding}]})
            self.onboarded.append(body)
            self.pm[body["partner_id"]] = {"partner_id": body["partner_id"], "status": "created"}
            self.requests.append({"id": "req-1", "request_type": "onboarding", "partner_id": body["partner_id"],
                                  "status": "created"})
            return httpx.Response(200, json={"id": "req-1", "status": "created"})
        if method == "GET" and path == "/partners/requests":
            wanted = request.url.params
            return httpx.Response(200, json={"count": 1, "requests": [
                r for r in self.requests if r["status"] == wanted.get("status")
                and r["partner_id"] == wanted.get("partner_id")]})
        if method == "POST" and path.startswith("/partners/requests/") and path.endswith("/approve"):
            request_id = path.split("/")[3]
            found = next(r for r in self.requests if r["id"] == request_id)
            found["status"] = "approved"
            self.pm[found["partner_id"]]["status"] = "active"
            return httpx.Response(200, json=found)
        partner_id = path.split("/")[2]
        if method == "GET" and self.hidden_lookups:
            self.hidden_lookups -= 1
            return httpx.Response(404, json={"errors": [{"code": "PM-PRT-404"}]})
        if method == "GET":
            return (httpx.Response(200, json=self.pm[partner_id]) if partner_id in self.pm
                    else httpx.Response(404, json={"errors": [{"code": "PM-PRT-404"}]}))
        if method == "POST" and path.endswith(("/enable", "/disable")):
            if partner_id not in self.pm:
                return httpx.Response(404)
            self.pm[partner_id]["status"] = "active" if path.endswith("/enable") else "disabled"
            return httpx.Response(200, json=self.pm[partner_id])
        return httpx.Response(405)

    def consent_manager(self, method, path, body, request):
        rest = path.removeprefix("/consent/v1/partners")
        if rest == "" and method == "GET":
            controller = request.url.params.get("controller_id")
            return httpx.Response(200, json=[b for b in self.bindings.values()
                                             if controller is None or b["controller_id"] == controller])
        if rest == "" and method == "POST":
            if any(b["audience"] == body["audience"] for b in self.bindings.values()):
                return httpx.Response(500)  # ix_partners_audience: one binding per audience
            cm_id = f"cm-{len(self.bindings) + 1}"
            self.bindings[cm_id] = {**body, "id": cm_id, "status": "active"}
            return httpx.Response(201, json=self.bindings[cm_id])
        cm_id = rest.split("/")[1]
        if rest.endswith("/policy") and method == "GET":
            return (httpx.Response(200, json=self.policies[cm_id][-1]) if self.policies.get(cm_id)
                    else httpx.Response(404, json={"error": "not_found"}))
        if rest.endswith("/policy") and method == "PUT":
            versions = self.policies.setdefault(cm_id, [])
            versions.append({**body, "version": len(versions) + 1, "status": "active"})
            return httpx.Response(200, json=versions[-1])
        if method == "PATCH":
            self.bindings[cm_id].update(body)
            return httpx.Response(200, json=self.bindings[cm_id])
        return httpx.Response(405)


def partners(services):
    return ps.Partners(dict(CFG), httpx.Client(transport=httpx.MockTransport(services)))


class SetUpTests(unittest.TestCase):
    def test_a_new_bank_is_onboarded_approved_and_bound_with_its_policies(self):
        services = Services()
        bindings = {}
        ps.set_up(partners(services), ORG, CFG, bindings)
        onboarded = services.onboarded[0]
        self.assertEqual((onboarded["partner_id"], onboarded["name"], onboarded["org_name"]),
                         ("ORG-8503961297", "Upload Test Bank", "Upload Test Bank"))
        self.assertEqual(services.pm["ORG-8503961297"]["status"], "active")
        self.assertEqual(bindings, {"aggregation_layer": "cm-1"})
        bound = services.bindings["cm-1"]
        self.assertEqual((bound["audience"], bound["partner_mgmt_id"], bound["controller_id"]),
                         ("ORG-8503961297", "ORG-8503961297", "aggregation_layer"))
        self.assertEqual(services.policies["cm-1"][-1]["allowed_data_scopes"], BINDING["allowed_data_scopes"])
        self.assertNotIn("controller_id", services.policies["cm-1"][-1])

    def test_a_bank_bound_to_another_controller_is_left_for_an_administrator(self):
        services = Services()
        services.bindings["cm-9"] = {"id": "cm-9", "audience": "ORG-8503961297", "controller_id": "farmer-registry",
                                     "status": "active"}
        with self.assertRaises(ps.Refused) as raised:
            ps.set_up(partners(services), ORG, CFG, {})
        self.assertIn("is bound to 'farmer-registry' in the Consent Manager, not 'aggregation_layer'",
                      str(raised.exception))
        self.assertEqual(len(services.bindings), 1)

    def test_the_key_is_a_public_key_with_no_private_half_sent(self):
        services = Services()
        ps.set_up(partners(services), ORG, CFG, {})
        key = services.onboarded[0]["keys"][0]
        self.assertEqual((key["kid"], key["algorithm"]), ("ORG-8503961297-registry", "ES256"))
        self.assertTrue(key["public_key"].startswith("-----BEGIN PUBLIC KEY-----"))
        self.assertNotIn("PRIVATE", json.dumps(services.onboarded[0]))

    def test_running_again_changes_nothing(self):
        services = Services()
        ps.set_up(partners(services), ORG, CFG, {})
        before = (len(services.onboarded), len(services.bindings), [len(v) for v in services.policies.values()])
        ps.set_up(partners(services), ORG, CFG, {})
        self.assertEqual((len(services.onboarded), len(services.bindings),
                          [len(v) for v in services.policies.values()]), before)

    def test_a_changed_policy_in_the_settings_is_sent_as_a_new_version(self):
        services = Services()
        ps.set_up(partners(services), ORG, CFG, {})
        wider = [{**BINDING, "allowed_purposes": ["loan_origination", "credit-assessment"]}]
        ps.set_up(partners(services), ORG, {**CFG, "bindings": wider}, {})
        self.assertEqual([p["version"] for p in services.policies["cm-1"]], [1, 2])

    def test_a_partner_waiting_for_approval_from_an_earlier_try_is_approved(self):
        services = Services(pm_status="created", pm_open_request=True)
        ps.set_up(partners(services), ORG, CFG, {})
        self.assertEqual((services.onboarded, services.pm["ORG-8503961297"]["status"]), ([], "active"))

    def test_a_partner_made_meanwhile_is_taken_as_it_is(self):
        services = Services(refuse_onboarding="PM-PRT-409")
        services.pm["ORG-8503961297"] = {"partner_id": "ORG-8503961297", "status": "active"}
        services.hidden_lookups = 1
        ps.set_up(partners(services), ORG, CFG, {})
        self.assertEqual((services.onboarded, services.pm["ORG-8503961297"]["status"]), ([], "active"))
        self.assertEqual([c for c in services.calls if c[2] == "/partners/requests/onboarding"],
                         [("POST", "pm", "/partners/requests/onboarding")])

    def test_a_disabled_partner_of_an_active_bank_is_enabled(self):
        services = Services(pm_status="disabled")
        ps.set_up(partners(services), ORG, CFG, {})
        self.assertEqual(services.pm["ORG-8503961297"]["status"], "active")

    def test_a_partner_waiting_with_no_open_request_is_left_for_a_partner_manager(self):
        services = Services(pm_status="created")
        with self.assertRaises(ps.Refused) as raised:
            ps.set_up(partners(services), ORG, CFG, {})
        self.assertIn("a partner manager has to look at it", str(raised.exception))

    def test_a_suspended_binding_is_made_active_again(self):
        services = Services()
        ps.set_up(partners(services), ORG, CFG, {})
        services.bindings["cm-1"]["status"] = "suspended"
        ps.set_up(partners(services), ORG, CFG, {})
        self.assertEqual(services.bindings["cm-1"]["status"], "active")

    def test_a_consent_manager_failure_keeps_what_was_made(self):
        services = Services(cm_down=True)
        bindings = {}
        with self.assertRaises(ps.Refused):
            ps.set_up(partners(services), ORG, CFG, bindings)
        self.assertEqual((services.pm["ORG-8503961297"]["status"], bindings), ("active", {}))


class Rows:
    def __init__(self, rows=()):
        self.rows = list(rows)

    def mappings(self):
        return self

    def all(self):
        return self.rows

    def scalar(self):
        return True


class Conn:
    def __init__(self, pending=(), to_close=(), to_open=()):
        self.pending, self.to_close, self.to_open = list(pending), list(to_close), list(to_open)
        self.outcomes, self.partner_ids, self.closes = [], [], []

    def execute(self, statement, params=None):
        sql = str(statement)
        if sql == ps.PENDING:
            return Rows(self.pending)
        if sql == ps.OUTCOME:
            self.outcomes.append(params)
        elif sql == ps.WRITE_PARTNER_ID:
            self.partner_ids.append(params)
        elif sql == ps.TO_CLOSE:
            return Rows(self.to_close)
        elif sql == ps.TO_OPEN:
            return Rows(self.to_open)
        elif sql == ps.CLOSE_OUTCOME:
            self.closes.append(params)
        return Rows()

    def commit(self):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False


class Engine:
    def __init__(self, conn):
        self.conn = conn

    def connect(self):
        return self.conn


class RunTests(unittest.TestCase):
    def test_a_set_up_bank_gets_its_partner_id(self):
        conn, services = Conn(pending=[ORG]), Services()
        counts = ps.sync_pending(Engine(conn), CFG, partners(services))
        self.assertEqual(counts["DONE"], 1)
        self.assertEqual(conn.outcomes[0]["status"], "DONE")
        self.assertEqual(json.loads(conn.outcomes[0]["bindings"]), {"aggregation_layer": "cm-1"})
        self.assertEqual(conn.partner_ids, [{"id": "org-1", "partner_id": "ORG-8503961297"}])

    def test_a_failed_bank_gets_no_partner_id_and_is_tried_again(self):
        conn, services = Conn(pending=[ORG]), Services(cm_down=True)
        with self.assertLogs("partner-setup", level="ERROR"):
            counts = ps.sync_pending(Engine(conn), CFG, partners(services))
        self.assertEqual((counts["FAILED"], conn.partner_ids), (1, []))
        self.assertIn("answered 503", conn.outcomes[0]["error"])
        self.assertIn("p.status = 'FAILED' AND p.attempts < :max_attempts", ps.PENDING)

    def test_no_token_touches_no_bank(self):
        def no_token(request):
            return httpx.Response(401) if request.url.path == "/token" else httpx.Response(500)

        conn = Conn(pending=[ORG])
        with self.assertLogs("partner-setup", level="WARNING"):
            counts = ps.sync_pending(Engine(conn), CFG, ps.Partners(dict(CFG), httpx.Client(transport=httpx.MockTransport(no_token))))
        self.assertEqual((counts["DONE"], counts["FAILED"], conn.outcomes), (0, 0, []))

    def test_the_partner_id_is_written_once_and_never_changed(self):
        self.assertIn("COALESCE(partner_id, '') = ''", ps.WRITE_PARTNER_ID)

    def test_only_active_banks_with_their_org_id_are_set_up(self):
        self.assertIn("o.record_status = 'ACTIVE' AND o.entity_type = 'BANK'", ps.PENDING)
        self.assertIn("o.functional_record_id LIKE 'ORG-%'", ps.PENDING)

    def test_an_inactive_bank_is_disabled_and_suspended_and_enabled_again_later(self):
        done = {"internal_record_id": "org-1", "partner_id": "ORG-8503961297",
                "cm_bindings": {"aggregation_layer": "cm-1"}}
        services = Services(pm_status="active")
        services.bindings["cm-1"] = {"id": "cm-1", "status": "active", "controller_id": "aggregation_layer",
                                     "audience": "ORG-8503961297"}
        conn = Conn(to_close=[done])
        counts = ps.sync_pending(Engine(conn), CFG, partners(services))
        self.assertEqual(counts["CLOSED"], 1)
        self.assertEqual((services.pm["ORG-8503961297"]["status"], services.bindings["cm-1"]["status"]),
                         ("disabled", "suspended"))
        self.assertEqual(conn.closes, [{"id": "org-1", "closed": True, "error": None}])
        conn = Conn(to_open=[done])
        counts = ps.sync_pending(Engine(conn), CFG, partners(services))
        self.assertEqual(counts["REOPENED"], 1)
        self.assertEqual((services.pm["ORG-8503961297"]["status"], services.bindings["cm-1"]["status"]),
                         ("active", "active"))


class SettingsTests(unittest.TestCase):
    def test_it_is_off_until_switched_on_and_never_raises(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertFalse(ps.settings()["enabled"])
            with mock.patch.object(ps, "sync_pending") as sync:
                ps.run_quietly()
            sync.assert_not_called()

    def test_the_binding_comes_from_the_settings(self):
        env = {"PARTNER_SETUP_ENABLED": "true", "PARTNER_SETUP_CM_BINDING": json.dumps(BINDING),
               "PARTNER_SETUP_PM_URL": "http://pm/", "PARTNER_SETUP_CM_URL": "http://cm"}
        with mock.patch.dict(os.environ, env, clear=True):
            cfg = ps.settings()
        self.assertEqual((cfg["enabled"], cfg["pm_url"], cfg["bindings"]), (True, "http://pm", BINDINGS))

    def test_a_binding_that_makes_no_sense_gives_none_and_an_error(self):
        # A list too: the Consent Manager allows one binding per partner.
        for raw in ("not json", '[{"controller_id": "x"}]', '{"allowed_purposes": []}'):
            with self.assertLogs("partner-setup", level="ERROR"):
                self.assertEqual(ps.cm_bindings(raw), [], raw)
        self.assertEqual(ps.cm_bindings(""), [])

    def test_missing_settings_stop_the_run_before_any_call(self):
        with self.assertRaises(ps.Unavailable) as raised:
            ps.Partners({**CFG, "pm_url": ""}).pm_partner("ORG-1")
        self.assertIn("settings missing: pm_url", str(raised.exception))


if __name__ == "__main__":
    unittest.main()
