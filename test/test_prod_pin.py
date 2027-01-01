"""The prod pin: a chart staging ran or a main build deployed, ATI's pinned values, and moves between reviewed versions.

A push to main deploys the chart it built instead (test_prod_deploy.py); it takes only the values from this pin."""
import copy
import json
from pathlib import Path
import re
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ci" / "deploy"))
sys.path.insert(0, str(ROOT / "ci"))
import environments  # noqa: E402
import oan_chart  # noqa: E402

CONTRACT = environments.configuration("prod")

COMMITTED = json.loads((ROOT / "ci/deploy/oan-chart-prod.json").read_text(encoding="utf-8"))["registry"]
# Until oan-helm has ATI's values for this registry, the committed values commit is all zeros and no prod action can
# start from the pin (CommittedProdPinTests). Every other rule is then checked with a stand-in commit.
PLACEHOLDER = set(COMMITTED["values"]["commit"]) == {"0"}
PIN = copy.deepcopy(COMMITTED)
if PLACEHOLDER:
    PIN["values"]["commit"] = "1" * 40
def metadata(version, chart="openg2p-participant-registry"):
    return json.dumps({"name": "participant-reg", "chart": chart, "version": version, "status": "deployed"})


class CommittedProdPinTests(unittest.TestCase):
    def test_committed_pin_is_a_staging_or_main_build_with_atis_values(self):
        pin = oan_chart.validate_prod(copy.deepcopy(PIN))
        self.assertRegex(pin["repository"], r"/repository/(staging|main)/$")
        self.assertRegex(pin["version"], r"^\d+\.\d+\.\d+-(staging|rc|main)\.\d+$")
        self.assertEqual([url.rsplit("/environments/", 1)[1] for url, _ in oan_chart.prod_values_files(pin)],
                         ["ati/values/domain.yaml", "ati/values/hosts/participant-registry.yaml",
                          "ati/values/participant-registry.yaml"])
        self.assertTrue(oan_chart.is_deployable(pin, "prod"))
        self.assertFalse(oan_chart.is_deployable(pin, "staging"))

    def test_committed_pin_deploys_only_once_its_values_commit_is_set(self):
        if PLACEHOLDER:
            with self.assertRaisesRegex(ValueError, "still a placeholder"):
                oan_chart.prod_profile()
        else:
            self.assertTrue(oan_chart.is_deployable(oan_chart.prod_profile(), "prod"))

    def test_placeholder_values_commit_blocks_every_prod_action(self):
        pin = copy.deepcopy(PIN)
        pin["values"]["commit"] = "0" * 40
        with self.assertRaisesRegex(ValueError, "still a placeholder"):
            oan_chart.validate_prod(pin)

    def test_values_and_hosts_check_come_from_one_oan_helm_commit(self):
        commit = PIN["values"]["commit"]
        urls = [url for url, _ in oan_chart.prod_values_files(PIN)] + [oan_chart.prod_hosts_check(PIN)[0]]
        self.assertEqual({re.search(r"oan-helm/([0-9a-f]{40})/", url).group(1) for url in urls}, {commit})

    def test_dev_pin_is_not_the_prod_pin(self):
        dev = json.loads((ROOT / "ci/deploy/oan-chart.json").read_text(encoding="utf-8"))["registry"]
        self.assertFalse(oan_chart.is_deployable(dev, "prod"))
        with self.assertRaises(ValueError):
            oan_chart.validate_prod(dev)


class ProdPinRulesTests(unittest.TestCase):
    def setUp(self):
        self.pin = copy.deepcopy(PIN)

    def rejected(self, pattern):
        with self.assertRaisesRegex(ValueError, pattern):
            oan_chart.validate_prod(self.pin)

    def test_develop_channel_is_rejected(self):
        self.pin["repository"] = re.sub(r"/repository/(staging|main)/$", "/repository/", self.pin["repository"])
        self.rejected("staging or main channel")

    def test_each_channel_holds_its_own_builds(self):
        # repository/main/ has the charts main builds deployed; repository/staging/ the staging builds.
        self.pin["repository"] = re.sub(r"/repository/(staging|main)/$", "/repository/main/", self.pin["repository"])
        self.pin.update(version="0.1.2-main.3", upgradeFrom=["0.1.1-staging.2"])
        self.assertIs(oan_chart.validate_prod(self.pin), self.pin)
        self.pin["version"] = "0.1.2-staging.3"
        self.rejected("main build")
        self.pin["repository"] = re.sub(r"/repository/main/$", "/repository/staging/", self.pin["repository"])
        self.pin["version"] = "0.1.2-main.3"
        self.rejected("staging build")

    def test_develop_build_is_rejected(self):
        self.pin["version"] = "0.1.1-develop.14"
        self.rejected("staging build")

    def test_both_staging_channel_lines_are_accepted(self):
        for version, previous in (("0.1.1-staging.2", []), ("0.1.1-rc.4", ["0.1.1-staging.2"])):
            self.pin.update(version=version, upgradeFrom=previous)
            self.assertIs(oan_chart.validate_prod(self.pin), self.pin)

    def test_develop_build_in_upgrade_from_is_rejected(self):
        self.pin["upgradeFrom"] = ["0.1.1-develop.14"]
        self.rejected("upgradeFrom")

    def test_moving_commit_is_rejected(self):
        self.pin["repository"] = re.sub(r"[0-9a-f]{40}", "main", self.pin["repository"])
        self.rejected("immutable")

    def test_values_outside_ati_are_rejected(self):
        self.pin["values"]["files"][2]["path"] = "environments/staging/values/participant-registry.yaml"
        self.rejected("environments/ati")

    def test_unpinned_values_are_rejected(self):
        self.pin["values"]["files"][0]["sha256"] = ""
        self.rejected("sha256")

    def test_upgrade_from_itself_is_rejected(self):
        self.pin["upgradeFrom"] = [self.pin["version"]]
        self.rejected("upgradeFrom")

    def test_other_release_is_rejected(self):
        self.pin["namespace"] = "farmer"
        self.rejected("namespace participant-registry")


class RequireCurrentTests(unittest.TestCase):
    def setUp(self):
        self.pin = copy.deepcopy(PIN)
        # The next move by hand: ATI runs the staging build of the first install, the pin names a newer staging build.
        self.pin.update(version="0.1.2-staging.4", upgradeFrom=["0.1.1-staging.2"])

    def test_committed_pin_redeploys_what_ati_runs(self):
        self.assertIn("redeploy", oan_chart.require_current(PIN, metadata(PIN["version"])))

    def test_redeploy_of_the_pinned_chart(self):
        self.assertIn("redeploy", oan_chart.require_current(self.pin, metadata("0.1.2-staging.4")))

    def test_upgrade_from_a_listed_version(self):
        self.assertIn("upgrade", oan_chart.require_current(self.pin, metadata("0.1.1-staging.2")))

    def test_unlisted_version_is_blocked(self):
        with self.assertRaisesRegex(ValueError, "neither the pinned"):
            oan_chart.require_current(self.pin, metadata("0.1.1-staging.1"))

    def test_downgrade_is_blocked(self):
        self.pin.update(version="0.1.1-staging.2", upgradeFrom=[])
        with self.assertRaisesRegex(ValueError, "neither the pinned"):
            oan_chart.require_current(self.pin, metadata("0.1.2-staging.4"))

    def test_pinned_chart_never_replaces_a_main_build_it_does_not_name(self):
        # After main delivered prod, the operator's pinned chart needs a reviewed pin again.
        self.pin.update(version="0.1.1-staging.2", upgradeFrom=[])
        with self.assertRaisesRegex(ValueError, "neither the pinned"):
            oan_chart.require_current(self.pin, metadata("0.1.2-main.3"))

    def test_missing_release_is_blocked(self):
        with self.assertRaisesRegex(ValueError, "no prod release.*participant-registry.sh"):
            oan_chart.require_current(self.pin, "")

    def test_other_chart_is_blocked(self):
        with self.assertRaisesRegex(ValueError, "runs chart"):
            oan_chart.require_current(self.pin, metadata("0.1.2-staging.4", chart="openg2p-farmer-registry"))


class ProdPipelineTests(unittest.TestCase):
    def test_operator_pipeline_quotes_are_balanced(self):
        # Jenkins compiles operator.groovy only when someone runs it: an apostrophe inside a single-quoted string ends
        # the string, and every operator action then fails to start.
        lines = (ROOT / "ci/pipelines/operator.groovy").read_text(encoding="utf-8").splitlines()
        odd = [n for n, line in enumerate(lines, 1)
               if not line.lstrip().startswith("//") and len(re.findall(r"(?<!\\)'", line)) % 2]
        self.assertEqual(odd, [], "lines with an unbalanced single quote in ci/pipelines/operator.groovy")

    def test_pipelines_bind_the_credential_of_the_prod_contract(self):
        credential = CONTRACT["kubeconfigCredential"]
        for name in ("ci/pipelines/prod.groovy", "ci/pipelines/main.groovy", "ci/deploy/prod-common.sh"):
            text = (ROOT / name).read_text(encoding="utf-8")
            self.assertEqual(set(re.findall(r"prod-[a-z-]+-kubeconfig", text)), {credential}, name)

    def test_pin_and_contract_name_the_same_release(self):
        # helm/environments/prod/delivery.yaml says where prod is; the pin says what runs there.
        self.assertEqual((PIN["environment"], PIN["namespace"], PIN["release"]),
                         (CONTRACT["environment"], CONTRACT["namespace"], CONTRACT["release"]))
        self.assertNotIn("cluster", COMMITTED)

    def test_rollback_is_an_operator_action_of_its_own(self):
        operator = (ROOT / "ci/pipelines/operator.groovy").read_text(encoding="utf-8")
        self.assertIn("env.PROD_ACTION = params.OPERATOR_ACTION == 'prod-rollback' ? 'rollback' : 'deploy'", operator)
        prod = (ROOT / "ci/pipelines/prod.groovy").read_text(encoding="utf-8")
        self.assertIn("sh(env.PROD_ACTION == 'rollback' ? 'bash ci/deploy/rollback-prod.sh' : 'bash ci/deploy/deploy-prod.sh')", prod)

    def test_prod_actions_run_only_on_main_and_deploy_needs_a_backup(self):
        operator = (ROOT / "ci/pipelines/operator.groovy").read_text(encoding="utf-8")
        self.assertIn("env.BRANCH_NAME == 'main' ? ['prod-dry-run', 'prod-deploy', 'prod-rollback'] : []", operator)
        self.assertIn("prod-deploy needs PROD_BACKUP_REF", operator)
        self.assertIn("submitter: 'admin'", operator)

    def test_operator_job_runs_only_on_main_and_loads_only_prod(self):
        operator = (ROOT / "ci/pipelines/operator.groovy").read_text(encoding="utf-8")
        self.assertIn("env.CHANGE_ID || env.BRANCH_NAME != 'main'", operator)
        self.assertIn("load('ci/pipelines/prod.groovy')", operator)
        self.assertEqual(re.findall(r"load\(([^)]*)\)", operator), ["'ci/pipelines/prod.groovy'"])
        self.assertIn("load('ci/pipelines/operator.groovy')", (ROOT / "Jenkinsfile.operator").read_text(encoding="utf-8"))
        # The merge job never deploys prod.
        self.assertNotIn("prod", (ROOT / "Jenkinsfile").read_text(encoding="utf-8"))

    def test_deploy_script_names_the_pinned_release(self):
        # Helm reads the release by this name: the script once named another release than the pin and the docs.
        common = (ROOT / "ci/deploy/prod-common.sh").read_text(encoding="utf-8")
        names = re.search(r"(?m)^ns=(\S+) release=(\S+) chart_name=(\S+)$", common)
        self.assertEqual(names.groups(), (PIN["namespace"], PIN["release"], PIN["name"]))
        for name in ("ci/deploy/deploy-prod.sh", "ci/deploy/rollback-prod.sh"):
            script = (ROOT / name).read_text(encoding="utf-8")
            self.assertIn("source ci/deploy/prod-common.sh", script, name)
            self.assertEqual(re.findall(r"(?m)^\s*(?:ns|release|chart_name)=", script), [], name)
        self.assertIn('"job/$release-db-seed"', (ROOT / "ci/deploy/deploy-prod.sh").read_text(encoding="utf-8"))

    def test_deploy_script_checks_what_the_install_script_checks(self):
        # oan-helm environments/ati/install/participant-registry.sh: the Secrets the rendered release reads and does
        # not create. DA's own (da-keycloak-users) and its sanity job's (audit-manager, consent-manager) are not among them.
        script = (ROOT / "ci/deploy/deploy-prod.sh").read_text(encoding="utf-8")
        wanted = ("registry-db-admin", "commons-keycloak", "master-data-db-user", "awe-db-user",
                  "commons-services-staff-portal", "commons-minio", "ecr-creds")
        listed = re.search(r"for s in ([^;]+); do", script).group(1).replace("\\\n", " ").split()
        self.assertEqual(sorted(listed), sorted(wanted))
        self.assertIn("db-proxy get deploy db-router", script)
        self.assertNotIn("da.sh", script)

    def test_deploy_script_checks_before_it_upgrades(self):
        script = (ROOT / "ci/deploy/deploy-prod.sh").read_text(encoding="utf-8")
        self.assertIn('python3 ci/environments.py prod --kubeconfig "$KUBECONFIG"',
                      (ROOT / "ci/deploy/prod-common.sh").read_text(encoding="utf-8"))
        order = ["\ncheck_cluster\n", "require-deployable prod", "verify prod", "values-files prod",
                 "require-current prod", "ci/environments.py prod --status", "hosts-check prod", "--dry-run=server",
                 "--atomic --wait"]
        positions = [script.index(step) for step in order]
        self.assertEqual(positions, sorted(positions))
        self.assertIn("PROD_BACKUP_REF", script)
        self.assertNotIn("--reuse-values", script)
        self.assertNotIn("--reset-values", script)


if __name__ == "__main__":
    unittest.main()
