"""The partner realm hook (files/partner-realm.py) against a fake Keycloak, and its chart render."""
import copy
import importlib.util
import io
import json
import os
import shutil
import subprocess
import tempfile
import threading
import unittest
import urllib.parse
from contextlib import redirect_stdout
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

CHART = Path(__file__).resolve().parents[1] / "helm/openg2p-participant-registry"
spec = importlib.util.spec_from_file_location("partner_realm", CHART / "files/partner-realm.py")
hook = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hook)

ADMIN_ONLY = {"view": ["admin"], "edit": ["admin"]}
EMAIL = {"name": "email", "displayName": "${email}", "permissions": {"view": ["admin", "user"], "edit": ["admin"]}}


class FakeKeycloak(BaseHTTPRequestHandler):
    state = None

    def log_message(self, *_):
        pass

    def reply(self, code, body=None):
        raw = b"" if body is None else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def body(self):
        return self.rfile.read(int(self.headers.get("Content-Length") or 0))

    def do_GET(self):
        s, path = self.state, self.path.removeprefix("/admin/realms/partner")
        if path == "":
            s["asked"] += 1
            return self.reply(200, {}) if s["asked"] > s["realmAfter"] else self.reply(404)
        if path == "/users/profile":
            return self.reply(200, s["profile"])
        if path.startswith("/clients?"):
            return self.reply(200, [{"id": "c1"}] if s["client"] else [])
        if path == "/clients/c1/protocol-mappers/models":
            return self.reply(200, s["mappers"])
        if path.startswith("/clients/c1/roles/"):
            name = urllib.parse.unquote(path.removeprefix("/clients/c1/roles/"))
            return self.reply(200, {}) if name in s["clientRoles"] else self.reply(404)
        return self.reply(200, {}) if path.removeprefix("/roles/") in s["roles"] else self.reply(404)

    def do_POST(self):
        s, raw = self.state, self.body()
        if "/protocol/" in self.path:
            return self.reply(200, {"access_token": "admin"})
        if "/protocol-mappers/" in self.path:
            s["mappers"].append(json.loads(raw))
        elif "/clients/" in self.path:
            s["clientRoles"].append(json.loads(raw)["name"])
        else:
            s["roles"].append(json.loads(raw)["name"])
        s["writes"] += 1
        return self.reply(201)

    def do_PUT(self):
        self.state["profile"] = json.loads(self.body())
        self.state["writes"] += 1
        return self.reply(200, self.state["profile"])


class PartnerRealmTests(unittest.TestCase):
    def setUp(self):
        self.state = {"asked": 0, "realmAfter": 0, "writes": 0, "roles": [], "client": True, "clientRoles": ["A2C Bank Admin"],
                      "mappers": [{"name": "email", "config": {"claim.name": "email"}}],
                      "profile": {"attributes": [EMAIL], "groups": [{"name": "g"}], "unmanagedAttributePolicy": "ENABLED"}}
        FakeKeycloak.state = self.state
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), FakeKeycloak)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def run_hook(self, wait="5", claims="{}", client_roles="{}"):
        env = {"KEYCLOAK_URL": f"http://127.0.0.1:{self.server.server_port}/", "KEYCLOAK_USER": "admin",
               "KEYCLOAK_PASSWORD": "not-printed", "REALM": "partner", "WAIT_SECONDS": wait, "DELAY_SECONDS": "0.01",
               "ATTRIBUTES": '{"staff_id": "Staff ID", "partner_id": "Partner ID"}',
               "ROLES": '["PARTNER_ADMIN", "PARTNER_OPERATOR"]', "TOKEN_CLAIMS": claims,
               "CLIENT_ROLES": client_roles}
        out = io.StringIO()
        with mock.patch.dict(os.environ, env), redirect_stdout(out):
            self.assertEqual(hook.main(), 0)
        self.assertNotIn("not-printed", out.getvalue())
        return out.getvalue()

    def test_adds_what_is_missing_and_keeps_the_rest(self):
        self.run_hook()
        profile = self.state["profile"]
        self.assertEqual(profile["attributes"][0], EMAIL)
        self.assertEqual({a["name"]: a["permissions"] for a in profile["attributes"][1:]},
                         {"staff_id": ADMIN_ONLY, "partner_id": ADMIN_ONLY})
        self.assertEqual((profile["groups"], profile["unmanagedAttributePolicy"]), ([{"name": "g"}], "ENABLED"))
        self.assertEqual(self.state["roles"], ["PARTNER_ADMIN", "PARTNER_OPERATOR"])

    def test_a_second_run_writes_nothing(self):
        self.run_hook()
        after, writes = copy.deepcopy(self.state["profile"]), self.state["writes"]
        self.run_hook()
        self.assertEqual((self.state["profile"], self.state["writes"]), (after, writes))

    def test_an_attribute_users_can_edit_is_reported_and_left(self):
        theirs = {"name": "partner_id", "permissions": {"view": ["admin", "user"], "edit": ["admin", "user"]}}
        self.state["profile"]["attributes"].append(theirs)
        out = self.run_hook()
        self.assertIn("WARNING: users can edit their own partner_id", out)
        self.assertIn(theirs, self.state["profile"]["attributes"])
        self.assertEqual([a["name"] for a in self.state["profile"]["attributes"]], ["email", "partner_id", "staff_id"])

    def test_the_login_client_gets_the_partner_id_in_its_token_once(self):
        claims = '{"partner-portal": ["partner_id"]}'
        self.run_hook(claims=claims)
        self.assertEqual([m["name"] for m in self.state["mappers"]], ["email", "partner_id"])
        added = self.state["mappers"][1]["config"]
        self.assertEqual((added["user.attribute"], added["claim.name"], added["access.token.claim"]),
                         ("partner_id", "partner_id", "true"))
        writes = self.state["writes"]
        self.run_hook(claims=claims)
        self.assertEqual(self.state["writes"], writes)

    def test_a_client_that_is_there_gets_only_the_roles_it_lacks(self):
        roles = '{"a2c-service": ["A2C Bank Admin", "A2C Bank Agent", "A2C Bank Helpdesk"]}'
        out = self.run_hook(client_roles=roles)
        self.assertEqual(self.state["clientRoles"], ["A2C Bank Admin", "A2C Bank Agent", "A2C Bank Helpdesk"])
        self.assertIn("partner/a2c-service: role A2C Bank Admin is there", out)
        writes = self.state["writes"]
        self.run_hook(client_roles=roles)
        self.assertEqual(self.state["writes"], writes)

    def test_a_login_client_that_never_comes_does_not_fail_the_release(self):
        self.state["client"] = False
        out = self.run_hook(wait="0.05", claims='{"partner-portal": ["partner_id"]}')
        self.assertIn("client partner-portal does not exist, left for the next upgrade", out)
        self.assertEqual(self.state["roles"], ["PARTNER_ADMIN", "PARTNER_OPERATOR"])

    def test_waits_for_the_realm(self):
        self.state["realmAfter"] = 3
        self.run_hook()
        self.assertEqual(self.state["roles"], ["PARTNER_ADMIN", "PARTNER_OPERATOR"])

    def test_a_realm_that_never_comes_does_not_fail_the_release(self):
        self.state["realmAfter"] = 10**9
        self.assertIn("the realm does not exist, left for the next upgrade", self.run_hook(wait="0.05"))
        self.assertEqual(self.state["writes"], 0)

    def test_runs_non_root_in_docker_with_readonly_root(self):
        if not shutil.which("docker"):
            self.skipTest("docker not available")
        import yaml
        vals = yaml.safe_load((CHART / "values.yaml").read_text(encoding="utf-8"))["partnerRealm"]
        pod_sc = vals["podSecurityContext"]
        sc = vals["securityContext"]
        self.assertIs(pod_sc["runAsNonRoot"], True)
        self.assertGreater(pod_sc["runAsUser"], 0)
        self.assertIn("ALL", sc["capabilities"]["drop"])
        self.assertIs(sc["allowPrivilegeEscalation"], False)
        self.assertIs(sc["readOnlyRootFilesystem"], True)
        with tempfile.TemporaryDirectory() as tmp:
            job_dir = Path(tmp) / "job"
            job_dir.mkdir()
            job_dir.chmod(0o755)
            sp = job_dir / "partner_realm.py"
            sp.write_text((CHART / "files/partner-realm.py").read_text(encoding="utf-8"), encoding="utf-8")
            sp.chmod(0o644)
            cmd = [
                "docker", "run", "--rm", "--network", "host",
                "--user", f"{pod_sc['runAsUser']}:{pod_sc['runAsGroup']}",
                "--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--read-only",
                "-v", f"{job_dir}:/job:ro",
                "-e", f"KEYCLOAK_URL=http://127.0.0.1:{self.server.server_port}/",
                "-e", "KEYCLOAK_USER=admin", "-e", "KEYCLOAK_PASSWORD=not-printed",
                "-e", "REALM=partner", "-e", "WAIT_SECONDS=5", "-e", "DELAY_SECONDS=0.01",
                "-e", 'ATTRIBUTES={"staff_id": "Staff ID", "partner_id": "Partner ID"}',
                "-e", 'ROLES=["PARTNER_ADMIN", "PARTNER_OPERATOR"]',
                "-e", 'TOKEN_CLAIMS={"partner-portal": ["partner_id"]}',
                "-e", 'CLIENT_ROLES={"a2c-service": ["A2C Bank Admin", "A2C Bank Agent"]}',
                "--entrypoint", "python", vals["image"], "-B", "/job/partner_realm.py",
            ]
            res = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
            self.assertEqual(self.state["roles"], ["PARTNER_ADMIN", "PARTNER_OPERATOR"])
            self.assertIn("partner_id", [m["name"] for m in self.state["mappers"]])
            print(f"[non-root] partner-realm OK as {pod_sc['runAsUser']}:{pod_sc['runAsGroup']}; no writable mounts", flush=True)


@unittest.skipUnless(shutil.which("helm"), "helm not installed")
class ChartRenderTests(unittest.TestCase):
    def render(self, *args):
        # Only this template with the chart's values, so it renders without the chart's dependencies (CI has none).
        with tempfile.TemporaryDirectory() as tmp:
            for name in ("values.yaml", "files/partner-realm.py", "templates/partner-realm.yaml"):
                (Path(tmp) / name).parent.mkdir(exist_ok=True)
                shutil.copy(CHART / name, Path(tmp) / name)
            (Path(tmp) / "Chart.yaml").write_text("apiVersion: v2\nname: openg2p-participant-registry\nversion: 0.0.0\n")
            result = subprocess.run(["helm", "template", "participant-reg", tmp, "-n", "participant-registry", *args],
                                    capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def test_off_by_default(self):
        self.assertNotIn("partner-realm", self.render())

    def test_on_renders_the_hook_with_the_script(self):
        out = self.render("--set", "partnerRealm.enabled=true")
        self.assertIn("name: participant-reg-partner-realm", out)
        self.assertIn("def add_attributes(", out)
        self.assertIn('\\"staff_id\\":\\"Staff ID\\"', out)


if __name__ == "__main__":
    unittest.main()
