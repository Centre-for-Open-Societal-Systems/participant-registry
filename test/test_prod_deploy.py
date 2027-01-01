"""The prod deploy and rollback scripts, run for real with stand-ins for docker (helm, kubectl), curl and git.

A push to main deploys the chart it built; the operator actions deploy the pinned one. Neither may change prod before
every check passed, and neither may move it to an older chart. No network, no cluster.
"""
import copy
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ci" / "deploy"))
sys.path.insert(0, str(ROOT / "ci"))
import environments  # noqa: E402
import oan_chart  # noqa: E402

COMMITTED = json.loads((ROOT / "ci/deploy/oan-chart-prod.json").read_text(encoding="utf-8"))["registry"]
PLATFORM = oan_chart.source_platform()
COMMIT = "a" * 40
CONTRACT = environments.configuration("prod")
SERVER = CONTRACT["apiServers"][0]

DOCKER = r"""#!/usr/bin/env bash
# Stand-in for docker: finds the helm or kubectl image in `docker run ...` and answers for that tool.
tool=""
while [ $# -gt 0 ]; do
  case "$1" in
    alpine/helm:*) tool=helm; shift; break ;;
    registry.k8s.io/kubectl:*) tool=kubectl; shift; break ;;
  esac
  shift
done
[ -n "$tool" ] || { echo "stand-in docker: no helm or kubectl image" >&2; exit 9; }
echo "$tool $*" >> "$LOG"
case "$tool $*" in
  "helm get metadata "*) [ -n "${STUB_METADATA:-}" ] && printf '%s' "$STUB_METADATA" || exit 1 ;;
  "helm status "*) printf '{"name": "participant-reg", "namespace": "%s", "info": {"status": "deployed"}}' "${STUB_NAMESPACE:-participant-registry}" ;;
  "helm get values "*) printf 'global:\n  baseDomain: %s\n  registryHostname: participant-registry-oan.{{ .Values.global.baseDomain }}\n' "${STUB_DOMAIN:-ati.gov.et}" ;;
  "helm history "*"-o json") printf '%s' "$STUB_HISTORY" ;;
  "helm history "*) echo "REVISION  STATUS" ;;
  "helm template "*) echo "host: ${STUB_HOST:-participant-registry-oan.ati.gov.et}" ;;
  "helm upgrade "*"--dry-run=server"*) printf 'kind: Deployment\n  name: participant-reg-staff-portal-api\n' ;;
  "helm upgrade "*) exit "${STUB_UPGRADE_EXIT:-0}" ;;
  "helm rollback "*) : ;;
  "kubectl "*" get secret "*) for word in "$@"; do [ "$word" = "${STUB_MISSING_SECRET:-}" ] && exit 1; done; echo secret ;;
  "kubectl -n db-proxy get deploy db-router"*) printf '%s' "${STUB_ROUTER_READY-1}" ;;
  "kubectl "*" logs "*) echo "db-seed done" ;;
  *) echo "stand-in docker: unexpected $tool $*" >&2; exit 9 ;;
esac
"""
CURL = r"""#!/usr/bin/env bash
# Stand-in for curl -fsSL --retry 3 -o <file> <url>: serves the files of $SERVED by their path in oan-helm.
while [ $# -gt 2 ]; do [ "$1" = -o ] && out=$2; shift; done
url=${!#}
echo "curl $url" >> "$LOG"
cp "$SERVED/${url#*/oan-helm/*/}" "$out"
"""
GIT = "#!/usr/bin/env bash\n[ \"$*\" = 'rev-parse --verify HEAD' ] && echo \"$STUB_COMMIT\" || exit 9\n"
HOSTS_CHECK = "#!/bin/sh\n# Stand-in for oan-helm's hosts-check.sh.\nif grep -q -- '-oan\\.'; then echo '   hosts: ok'; else echo 'STOP: web addresses without -oan' >&2; exit 1; fi\n"


def chart_archive(version, name=COMMITTED["name"], platform=PLATFORM, commit=COMMIT):
    def add(bundle, path, text):
        data = text.encode()
        info = tarfile.TarInfo(path)
        info.size = len(data)
        bundle.addfile(info, io.BytesIO(data))
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as bundle:
        add(bundle, name + "/Chart.yaml", "\n".join([
            "apiVersion: v2", "name: " + name, "version: " + version, "appVersion: " + platform,
            "annotations:", "  oan.org/source-commit: " + commit,
            "dependencies:", "- alias: registry", "  name: openg2p-registry",
            "  repository: https://openg2p.github.io/openg2p-helm", "  version: " + platform, ""]))
        add(bundle, name + "/charts/openg2p-registry/Chart.yaml", "name: openg2p-registry\nversion: %s\n" % platform)
    return buffer.getvalue()


def metadata(version, status="deployed", chart=COMMITTED["name"]):
    return json.dumps({"name": "participant-reg", "chart": chart, "version": version, "status": status})


class Sandbox(unittest.TestCase):
    """A copy of the deploy scripts with a pin whose values and pinned chart are served by the stand-in curl."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.repo, self.bin, self.served = self.tmp / "repo", self.tmp / "bin", self.tmp / "served"
        for folder in (self.repo / "helm/openg2p-participant-registry", self.bin, self.served, self.tmp / "built"):
            folder.mkdir(parents=True)
        shutil.copytree(ROOT / "ci/deploy", self.repo / "ci/deploy", ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copy(ROOT / "ci/environments.py", self.repo / "ci/environments.py")
        shutil.copytree(ROOT / "helm/environments", self.repo / "helm/environments")
        shutil.copy(ROOT / "helm/openg2p-participant-registry/Chart.yaml", self.repo / "helm/openg2p-participant-registry/Chart.yaml")
        for name, body in (("docker", DOCKER), ("curl", CURL), ("git", GIT)):
            (self.bin / name).write_text(body)
            (self.bin / name).chmod(0o755)
        self.pin = copy.deepcopy(COMMITTED)
        self.pin["values"]["commit"] = "1" * 40
        self.pinned = chart_archive(self.pin["version"], commit=self.pin["sourceCommit"], platform=self.pin["platformVersion"])
        self.pin["sha256"] = hashlib.sha256(self.pinned).hexdigest()
        self.serve(self.pinned_path(), self.pinned)
        for entry in self.pin["values"]["files"]:
            text = ("# %s\n" % entry["path"]).encode()
            self.serve(entry["path"], text)
            entry["sha256"] = hashlib.sha256(text).hexdigest()
        self.serve(self.pin["values"]["hostsCheck"]["path"], HOSTS_CHECK.encode())
        self.pin["values"]["hostsCheck"]["sha256"] = hashlib.sha256(HOSTS_CHECK.encode()).hexdigest()
        self.write_pin()
        self.kubeconfig = self.tmp / "kubeconfig"
        self.kubeconfig.write_text("apiVersion: v1\nkind: Config\nclusters:\n- name: ati\n  cluster:\n    server: %s\n" % SERVER)
        self.log = self.tmp / "log"
        self.log.write_text("")

    def serve(self, path, data):
        target = self.served / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)

    def pinned_path(self):
        return "repository/staging/%s-%s.tgz" % (self.pin["name"], self.pin["version"])

    def write_pin(self):
        (self.repo / "ci/deploy/oan-chart-prod.json").write_text(json.dumps({"registry": self.pin}), encoding="utf-8")

    def built(self, version, **chart):
        path = self.tmp / "built" / ("%s-%s.tgz" % (COMMITTED["name"], version))
        path.write_bytes(chart_archive(version, **chart))
        return path

    def run_script(self, script, **env):
        base = {key: value for key, value in os.environ.items()
                if key not in ("BUILT_CHART_DIR", "DRY_RUN", "PROD_BACKUP_REF", "OAN_BUILT_CHART", "OAN_BUILT_SOURCE_COMMIT")}
        base.update(PATH=str(self.bin) + os.pathsep + os.environ["PATH"], LOG=str(self.log), SERVED=str(self.served),
                    KUBECONFIG=str(self.kubeconfig), STUB_COMMIT=COMMIT, **env)
        return subprocess.run(["bash", "ci/deploy/" + script], cwd=str(self.repo), env=base, text=True,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT)

    def calls(self, prefix=""):
        return [line for line in self.log.read_text().splitlines() if line.startswith(prefix)]

    def upgrades(self):
        return [line for line in self.calls("helm upgrade ") if "--dry-run" not in line]


class MainBuildDeployTests(Sandbox):
    """BUILT_CHART_DIR: what ci/pipelines/main.groovy runs, a dry run and then the upgrade."""

    def deploy(self, version="0.1.2-main.3", running="0.1.1-staging.2", **env):
        if version:
            self.built(version)
        env.setdefault("STUB_METADATA", metadata(running))
        return self.run_script("deploy-prod.sh", BUILT_CHART_DIR=str(self.tmp / "built"), **env)

    def test_dry_run_applies_nothing(self):
        result = self.deploy(DRY_RUN="1")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(len(self.calls("helm upgrade ")), 1)
        self.assertEqual(self.upgrades(), [])
        self.assertIn("dry run (nothing applied)", result.stdout)

    def test_upgrade_installs_the_built_chart_with_atis_values_and_no_backup_reference(self):
        result = self.deploy()
        self.assertEqual(result.returncode, 0, result.stdout)
        (upgrade,) = self.upgrades()
        words = upgrade.split()
        self.assertEqual(words[:3], ["helm", "upgrade", "participant-reg"])
        self.assertTrue(words[3].endswith("/openg2p-participant-registry-0.1.2-main.3.tgz"), words[3])
        self.assertEqual(words[4:6], ["-n", "participant-registry"])
        values = [Path(words[index + 1]).name for index, word in enumerate(words) if word == "-f"]
        self.assertEqual(values, ["1-domain.yaml", "2-participant-registry.yaml", "3-participant-registry.yaml"])
        self.assertEqual(words[-4:], ["--atomic", "--wait", "--timeout", "30m"])
        # The pinned chart is never downloaded for a main build; the values and the hosts check are.
        fetched = [line.rsplit("/", 1)[1] for line in self.calls("curl ")]
        self.assertEqual(fetched, ["domain.yaml", "participant-registry.yaml", "participant-registry.yaml", "hosts-check.sh"])

    def test_values_come_from_the_committed_pin(self):
        self.deploy()
        for line in self.calls("curl "):
            self.assertIn("/oan-helm/%s/environments/ati/" % ("1" * 40), line)

    def test_a_chart_older_than_the_running_one_is_refused(self):
        result = self.deploy(version="0.1.2-main.3", running="0.1.2-main.7")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("never moves prod to an older chart", result.stdout)
        self.assertEqual(self.calls("helm upgrade "), [])

    def test_main_at_the_release_of_the_staging_build_is_refused(self):
        # SemVer: 0.1.1-main.9 sorts before 0.1.1-staging.2, so main needs the bump of the staging promotion.
        result = self.deploy(version="0.1.1-main.9", running="0.1.1-staging.2")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("raise version in init.yaml", result.stdout)
        self.assertEqual(self.calls("helm upgrade "), [])

    def test_the_same_build_again_is_a_redeploy(self):
        result = self.deploy(version="0.1.2-main.3", running="0.1.2-main.3")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("redeploy", result.stdout)

    def test_a_release_whose_last_revision_failed_is_refused(self):
        result = self.deploy(STUB_METADATA=metadata("0.1.1-staging.2", status="failed"))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("not deployed", result.stdout)
        self.assertEqual(self.calls("helm upgrade "), [])

    def test_a_missing_release_is_never_installed(self):
        result = self.deploy(STUB_METADATA="")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("first install is oan-helm", result.stdout)
        self.assertEqual(self.calls("helm upgrade "), [])

    def test_a_chart_built_from_another_commit_is_refused(self):
        self.built("0.1.2-main.3", commit="b" * 40)
        result = self.deploy(version=None)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("packaged from commit", result.stdout)
        self.assertEqual(self.calls("helm "), [])

    def test_only_a_main_build_is_accepted(self):
        for version in ("0.1.2-develop.40", "0.1.2-staging.5"):
            shutil.rmtree(self.tmp / "built")
            (self.tmp / "built").mkdir()
            result = self.deploy(version=version)
            self.assertNotEqual(result.returncode, 0, version)
            self.assertIn("not a main build", result.stdout)
        self.assertEqual(self.calls("helm "), [])

    def test_a_chart_on_another_platform_is_refused(self):
        self.built("0.1.2-main.3", platform="9.9.9")
        result = self.deploy(version=None)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("platform pin mismatch", result.stdout)
        self.assertEqual(self.calls("helm upgrade "), [])

    def test_exactly_one_archive(self):
        self.built("0.1.2-main.4")
        result = self.deploy()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("exactly one", result.stdout)
        self.assertEqual(self.calls(), [])

    def test_a_missing_secret_stops_before_the_upgrade(self):
        result = self.deploy(STUB_MISSING_SECRET="master-data-db-user")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("missing Secrets in participant-registry: master-data-db-user", result.stdout)
        self.assertEqual(self.calls("helm upgrade "), [])

    def test_a_web_address_without_the_suffix_stops_before_the_upgrade(self):
        result = self.deploy(STUB_HOST="participant-registry.ati.gov.et")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.calls("helm upgrade "), [])

    def test_another_cluster_is_refused_before_helm_runs(self):
        self.kubeconfig.write_text("apiVersion: v1\nkind: Config\nclusters:\n- name: staging\n  cluster:\n    server: https://10.0.1.212:6443\n")
        result = self.deploy()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Kubernetes server does not match the selected environment", result.stdout)
        self.assertEqual(self.calls(), [])

    def test_a_release_at_another_web_address_is_refused(self):
        # The contract (helm/environments/prod/delivery.yaml) names prod's address: a release that answers elsewhere
        # is not the prod release, whatever the kubeconfig says.
        result = self.deploy(STUB_DOMAIN="qa.oanstaging.com")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Release hostname does not match the selected environment", result.stdout)
        self.assertEqual(self.calls("helm upgrade "), [])

    def test_a_release_in_another_namespace_is_refused(self):
        result = self.deploy(STUB_NAMESPACE="da-registry")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.calls("helm upgrade "), [])

    def test_prod_layers_of_this_repository_come_after_atis_values(self):
        common = self.repo / "ci/deploy/prod-common.sh"
        common.write_text(common.read_text().replace("prod_layers=()", "prod_layers=(participant-capacity)"))
        (self.repo / "helm/environments/prod/participant-capacity.yaml").write_text("registry: {}\n")
        result = self.deploy()
        self.assertEqual(result.returncode, 0, result.stdout)
        words = self.upgrades()[0].split()
        values = [words[index + 1] for index, word in enumerate(words) if word == "-f"]
        self.assertEqual([Path(value).name for value in values[:3]],
                         ["1-domain.yaml", "2-participant-registry.yaml", "3-participant-registry.yaml"])
        self.assertEqual(values[3:], ["helm/environments/prod/participant-capacity.yaml"])

    def test_a_failed_upgrade_fails_the_script(self):
        result = self.deploy(STUB_UPGRADE_EXIT="1")
        self.assertNotEqual(result.returncode, 0)

    def test_a_placeholder_values_pin_stops_a_main_build_too(self):
        self.pin["values"]["commit"] = "0" * 40
        self.write_pin()
        result = self.deploy()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("still a placeholder", result.stdout)
        self.assertEqual(self.calls(), [])


class PinnedChartDeployTests(Sandbox):
    """No BUILT_CHART_DIR: the operator actions prod-dry-run and prod-deploy."""

    def deploy(self, running=None, **env):
        env.setdefault("STUB_METADATA", metadata(running or self.pin["version"]))
        return self.run_script("deploy-prod.sh", **env)

    def test_upgrade_needs_a_backup_reference(self):
        result = self.deploy()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("PROD_BACKUP_REF", result.stdout)
        self.assertEqual(self.calls(), [])

    def test_dry_run_needs_none(self):
        result = self.deploy(DRY_RUN="1")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(self.upgrades(), [])

    def test_upgrade_installs_the_pinned_chart(self):
        result = self.deploy(PROD_BACKUP_REF="backup-20270101")
        self.assertEqual(result.returncode, 0, result.stdout)
        (upgrade,) = self.upgrades()
        self.assertIn("/openg2p-participant-registry-%s.tgz -n participant-registry" % self.pin["version"], upgrade)
        self.assertEqual(self.calls("curl ")[0].rsplit("/", 1)[1], "%s-%s.tgz" % (self.pin["name"], self.pin["version"]))
        self.assertIn("backup: backup-20270101", result.stdout)

    def test_a_changed_archive_is_refused(self):
        self.serve(self.pinned_path(), chart_archive(self.pin["version"], commit="c" * 40))
        result = self.deploy(PROD_BACKUP_REF="backup-20270101")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("does not match its pinned sha256", result.stdout)
        self.assertEqual(self.calls("helm "), [])

    def test_a_main_build_the_pin_does_not_name_is_not_replaced(self):
        result = self.deploy(running="0.1.2-main.3", PROD_BACKUP_REF="backup-20270101")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("neither the pinned", result.stdout)
        self.assertEqual(self.calls("helm upgrade "), [])


class RollbackTests(Sandbox):
    def rollback(self, revisions):
        history = json.dumps([{"revision": number, "status": status} for number, status in revisions])
        return self.run_script("rollback-prod.sh", STUB_HISTORY=history)

    def test_rolls_back_to_the_newest_earlier_revision_that_ran(self):
        result = self.rollback([(1, "superseded"), (2, "superseded"), (3, "failed"), (4, "deployed")])
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(self.calls("helm rollback "), ["helm rollback participant-reg 2 -n participant-registry --wait --timeout 30m"])

    def test_first_revision_has_nothing_to_go_back_to(self):
        result = self.rollback([(1, "deployed")])
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("no earlier revision", result.stdout)
        self.assertEqual(self.calls("helm rollback "), [])

    def test_a_release_without_a_deployed_revision_is_left_alone(self):
        result = self.rollback([(1, "superseded"), (2, "failed")])
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.calls("helm rollback "), [])

    def test_another_cluster_is_refused(self):
        self.kubeconfig.write_text("apiVersion: v1\nkind: Config\nclusters:\n- name: staging\n  cluster:\n    server: https://10.0.1.212:6443\n")
        result = self.rollback([(1, "superseded"), (2, "deployed")])
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.calls(), [])


if __name__ == "__main__":
    unittest.main()
