"""Environment contracts (helm/environments/<environment>/delivery.yaml) must not cross the dev, staging and prod boundaries."""
import copy
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ci"))
import environments  # noqa: E402

ENVIRONMENTS = ("dev", "staging", "prod")


def status(namespace="participant-registry", name="participant-reg", state="deployed"):
    return {"name": name, "namespace": namespace, "info": {"status": state}}


def kubeconfig(*servers):
    return {"clusters": [{"name": "c%d" % number, "cluster": {"server": server}} for number, server in enumerate(servers)]}


class ContractTests(unittest.TestCase):
    def test_every_environment_has_the_contract_this_repository_expects(self):
        for environment in ENVIRONMENTS:
            config = environments.configuration(environment)
            self.assertEqual(config["environment"], environment)
            self.assertEqual((config["namespace"], config["release"]), ("participant-registry", "participant-reg"))
        self.assertEqual(sorted(path.parent.name for path in (ROOT / "helm/environments").glob("*/delivery.yaml")),
                         sorted(ENVIRONMENTS))

    def test_a_changed_contract_is_refused_until_this_file_agrees(self):
        work = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, work, ignore_errors=True)
        shutil.copytree(ROOT / "helm/environments", work / "helm/environments")
        contract = work / "helm/environments/prod/delivery.yaml"
        original = contract.read_text(encoding="utf-8")
        for old, new in (("namespace: participant-registry", "namespace: da-registry"),
                         ("kubeconfigCredential: prod-participant-kubeconfig", "kubeconfigCredential: prod-da-kubeconfig"),
                         ("registryHostname: participant-registry-oan.ati.gov.et", "registryHostname: participant-registry.qa.oanstaging.com"),
                         ("release: participant-reg", "release: participant-registry"),
                         ("  - https://rancher.ati.gov.et/k8s/clusters/c-m-jxz2kvq4", "  - https://10.0.1.212:6443"),
                         ("registryDatabase: participant_reg", "registryDatabase: da_registry"),
                         ("environment: prod", "environment: prod\nconnectorRelease: surprise")):
            self.assertIn(old, original)
            contract.write_text(original.replace(old, new, 1), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "boundary changed"):
                environments.configuration("prod", root=work)
        contract.write_text(original, encoding="utf-8")
        self.assertEqual(environments.configuration("prod", root=work), environments.configuration("prod"))

    def test_contracts_hold_no_credentials(self):
        for environment in ENVIRONMENTS:
            text = (ROOT / "helm/environments" / environment / "delivery.yaml").read_text(encoding="utf-8").lower()
            for word in ("password", "token:", "secret:", "client_secret", "-----begin"):
                self.assertNotIn(word, text, environment)

    def test_unknown_environment(self):
        with self.assertRaisesRegex(ValueError, "Unknown delivery environment"):
            environments.configuration("uat")


class BoundaryTests(unittest.TestCase):
    def test_prod_shares_no_cluster_credential_or_address_with_dev_or_staging(self):
        prod = environments.configuration("prod")
        for other in ("dev", "staging"):
            config = environments.configuration(other)
            self.assertNotEqual(prod["kubeconfigCredential"], config["kubeconfigCredential"])
            self.assertNotEqual(prod["registryHostname"], config["registryHostname"])
            self.assertNotEqual(prod["staffIssuer"], config["staffIssuer"])
            self.assertFalse(set(prod["apiServers"]) & set(config.get("apiServers") or []))

    def test_prod_kubeconfig(self):
        prod = environments.configuration("prod")
        environments.validate_cluster("prod", prod["kubeconfigCredential"], kubeconfig(prod["apiServers"][0]))

    def test_another_environments_credential_is_refused(self):
        prod = environments.configuration("prod")
        for other in ("dev", "staging"):
            with self.assertRaisesRegex(ValueError, "credential"):
                environments.validate_cluster("prod", environments.configuration(other)["kubeconfigCredential"],
                                              kubeconfig(prod["apiServers"][0]))

    def test_another_cluster_is_refused(self):
        prod = environments.configuration("prod")
        staging = environments.configuration("staging")["apiServers"][0]
        for context in (kubeconfig(staging), kubeconfig(prod["apiServers"][0], staging), kubeconfig(), {}, None):
            with self.assertRaisesRegex(ValueError, "server does not match"):
                environments.validate_cluster("prod", prod["kubeconfigCredential"], context)

    def test_an_environment_without_a_recorded_api_server_cannot_be_checked(self):
        dev = environments.configuration("dev")
        self.assertNotIn("apiServers", dev)
        with self.assertRaisesRegex(ValueError, "No API server"):
            environments.validate_cluster("dev", dev["kubeconfigCredential"], kubeconfig("https://203.0.113.5:6443"))


class ReleaseTests(unittest.TestCase):
    def test_each_environments_release_is_accepted_only_at_its_own_address(self):
        for environment in ENVIRONMENTS:
            config = environments.configuration(environment)
            values = {"global": {"registryHostname": config["registryHostname"]}}
            environments.validate_release(environment, status(), values)
            other = "staging" if environment == "dev" else "dev"
            with self.assertRaisesRegex(ValueError, "hostname"):
                environments.validate_release(environment, status(),
                                              {"global": {"registryHostname": environments.configuration(other)["registryHostname"]}})

    def test_another_release_namespace_or_a_release_that_did_not_deploy_is_refused(self):
        values = {"global": {"registryHostname": environments.configuration("prod")["registryHostname"]}}
        for altered in (status(namespace="da-registry"), status(name="participant-registry"), status(state="failed"),
                        status(state="pending-upgrade"), {}):
            with self.assertRaisesRegex(ValueError, "Existing deployed release"):
                environments.validate_release("prod", altered, values)

    def test_prod_release_values_may_write_the_hostname_from_the_base_domain(self):
        # oan-helm's environments/ati writes every host as <name>-oan.{{ .Values.global.baseDomain }}.
        templated = {"global": {"baseDomain": "ati.gov.et", "registryHostname": "participant-registry-oan.{{ .Values.global.baseDomain }}"}}
        environments.validate_release("prod", status(), templated)
        moved = copy.deepcopy(templated)
        moved["global"]["baseDomain"] = "qa.oanstaging.com"
        with self.assertRaisesRegex(ValueError, "hostname"):
            environments.validate_release("prod", status(), moved)
        with self.assertRaisesRegex(ValueError, "hostname"):
            environments.validate_release("prod", status(), {})


class WiringTests(unittest.TestCase):
    def test_contracts_name_what_the_pipelines_and_pins_use(self):
        def text(path):
            return (ROOT / path).read_text(encoding="utf-8")
        self.assertIn('DEV_KUBECONFIG_CRED_ID = "%s"' % environments.configuration("dev")["kubeconfigCredential"], text("ci/pipelines/dev.groovy"))
        self.assertIn("credentialsId: '%s'" % environments.configuration("staging")["kubeconfigCredential"], text("ci/pipelines/staging.groovy"))
        self.assertIn("credentialsId: '%s'" % environments.configuration("prod")["kubeconfigCredential"], text("ci/pipelines/main.groovy"))
        dev = json.loads(text("ci/deploy/oan-chart.json"))["registry"]
        prod = json.loads(text("ci/deploy/oan-chart-prod.json"))["registry"]
        for environment, pin in (("dev", dev), ("prod", prod)):
            config = environments.configuration(environment)
            self.assertEqual((pin["environment"], pin["namespace"], pin["release"]),
                             (environment, config["namespace"], config["release"]))

    def test_every_prod_layer_is_listed_and_every_listed_layer_exists(self):
        # A values file dropped into helm/environments/prod is applied only when ci/deploy/prod-common.sh lists it.
        import re
        listed = re.search(r"(?m)^prod_layers=\(([^)]*)\)$", (ROOT / "ci/deploy/prod-common.sh").read_text(encoding="utf-8")).group(1).split()
        present = sorted(path.stem for path in (ROOT / "helm/environments/prod").glob("*.yaml") if path.name != "delivery.yaml")
        self.assertEqual(sorted(listed), present)

    def test_the_offline_gate_checks_every_contract(self):
        gate = (ROOT / "ci/validate.sh").read_text(encoding="utf-8")
        for environment in ENVIRONMENTS:
            self.assertIn("python ci/environments.py %s\n" % environment, gate + "\n")


if __name__ == "__main__":
    unittest.main()
