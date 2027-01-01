"""A push to main delivers prod as the Farmer registry's does: build from main, dry run, deploy, then publish.

The pipeline itself cannot run here, so these check its wiring, and run its image script with stand-ins for docker and
the ECR settings script. The deploy script is run in test_prod_deploy.py.
"""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ci"))
import environments  # noqa: E402
import image_names  # noqa: E402

PIN = json.loads((ROOT / "ci/deploy/oan-chart-prod.json").read_text(encoding="utf-8"))["registry"]
CREDENTIAL = environments.configuration("prod")["kubeconfigCredential"]
COMPONENTS = ["staff-api", "staff-ui", "partner-api", "celery", "db-seed", "sanity-tests"]


def text(path):
    return (ROOT / path).read_text(encoding="utf-8")


class JenkinsfileTests(unittest.TestCase):
    def test_each_delivery_branch_loads_its_own_pipeline(self):
        jenkinsfile = text("Jenkinsfile")
        self.assertIn("env.BRANCH_NAME == 'staging' && !env.CHANGE_ID ? 'staging' :", jenkinsfile)
        self.assertIn("env.BRANCH_NAME == 'main' && !env.CHANGE_ID ? 'main' : 'dev'", jenkinsfile)
        self.assertIn('load("ci/pipelines/${environment}.groovy")', jenkinsfile)
        for name in ("dev", "staging", "main"):
            self.assertTrue((ROOT / "ci/pipelines" / (name + ".groovy")).is_file(), name)


class MainPipelineTests(unittest.TestCase):
    def setUp(self):
        self.text = text("ci/pipelines/main.groovy")
        self.stages = re.findall(r"stage\('([^']+)'\)", self.text)

    def stage(self, name):
        start = self.text.index("stage('%s')" % name)
        following = self.stages.index(name) + 1
        end = self.text.index("stage('%s')" % self.stages[following]) if following < len(self.stages) else self.text.index("post {")
        return self.text[start:end]

    def test_stages_in_order(self):
        self.assertEqual(self.stages, ["Checkout", "Validate chart pin", "Check deploy script", "Checks green", "ECR Login",
                                       "Build & Push", "Package chart", "Deploy prod", "Publish chart"])

    def test_only_a_push_to_main_delivers_prod(self):
        self.assertIn("if (env.BRANCH_NAME != 'main' || env.CHANGE_ID) { error('Prod delivery requires the main branch') }",
                      self.stage("Checkout"))

    def test_images_and_chart_are_versioned_as_a_main_build(self):
        self.assertIn("python3 ci/image_names.py tag main \"$BUILD_NUMBER\"", self.stage("Checkout"))
        self.assertRegex(image_names.tag("main", "3"), r"^\d+\.\d+\.\d+-main\.3$")
        self.assertIn('bash ci/build/images.sh "$IMAGE_TAG"', self.stage("Build & Push"))
        self.assertIn("bash ci/deploy/package-chart.sh", self.stage("Package chart"))

    def test_platform_version_is_not_repeated_here(self):
        # dev.groovy carries RP_VERSION for the lockstep test; this pipeline reads the chart's appVersion.
        self.assertIn("python3 ci/image_names.py platform", self.stage("Checkout"))
        self.assertNotRegex(self.text, r'RP_VERSION\s*=\s*"')

    def test_checks_of_this_repository_must_be_green_before_anything_is_built(self):
        gate = 'bash ci/deploy/require-green-checks.sh Centre-for-Open-Societal-Systems/participant-registry "$SOURCE_COMMIT"'
        self.assertIn(gate, self.stage("Checks green"))
        self.assertNotIn("when {", self.text)

    def test_deploy_runs_on_the_controller_with_the_credential_of_the_prod_contract(self):
        deploy = self.stage("Deploy prod")
        self.assertIn("agent { label 'ati-prod-deploy' }", deploy)
        self.assertIn("withCredentials([file(credentialsId: '%s', variable: 'KUBECONFIG')])" % CREDENTIAL, deploy)
        self.assertIn('KUBECONFIG_CREDENTIAL = "%s"' % CREDENTIAL, self.text)
        self.assertIn("unstash 'built-chart'", deploy)
        self.assertIn("stash name: 'built-chart', includes: 'built-chart/**'", self.stage("Package chart"))

    def test_the_dry_run_goes_first_and_stops_the_deploy(self):
        deploy = self.stage("Deploy prod")
        dry = 'BUILT_CHART_DIR="$PWD/built-chart" DRY_RUN=1 bash ci/deploy/deploy-prod.sh'
        real = 'BUILT_CHART_DIR="$PWD/built-chart" DRY_RUN=0 bash ci/deploy/deploy-prod.sh'
        self.assertLess(deploy.index(dry), deploy.index(real))
        # One shell with set -e: a failed dry run never reaches the upgrade.
        shell = deploy[deploy.index("sh '''"):deploy.index(real)]
        self.assertIn("set -eu", shell)
        self.assertNotIn("||", shell)

    def test_publishing_is_last_follows_the_deploy_and_cannot_fail_the_build(self):
        self.assertEqual(self.stages[-2:], ["Deploy prod", "Publish chart"])
        publish = self.stage("Publish chart")
        self.assertIn("catchError(buildResult: 'UNSTABLE', stageResult: 'UNSTABLE')", publish)
        self.assertIn("bash ci/deploy/publish-chart.sh", publish)
        self.assertNotIn("catchError", self.stage("Deploy prod"))

    def test_main_builds_what_develop_builds(self):
        # ci/build/images.sh is the stage 'Build & Push' of dev.groovy as a script: the same components.
        develop = re.findall(r"\[name: '([a-z-]+)',", text("ci/pipelines/dev.groovy"))
        script = re.search(r"for component in ([a-z -]+); do", text("ci/build/images.sh")).group(1).split()
        self.assertEqual(script, develop)
        self.assertEqual(script, COMPONENTS)
        packaged = re.findall(r"(?m)^\s+([a-z-]+)\) paths=", text("ci/deploy/package-chart.sh"))
        self.assertEqual(sorted(packaged), sorted(COMPONENTS))


class PackageChartTests(unittest.TestCase):
    def test_a_main_build_names_atis_values_and_every_other_branch_new_devs(self):
        script = text("ci/deploy/package-chart.sh")
        self.assertIn("main) overlay=%s ;;" % PIN["values"]["files"][-1]["path"], script)
        self.assertIn("*) overlay=environments/dev/values/participant-registry.yaml ;;", script)
        self.assertIn('--overlay "$overlay" --branch "$BRANCH_NAME"', script)


DOCKER = r"""#!/usr/bin/env bash
# Stand-in for docker build and docker push.
echo "docker $*" >> "$LOG"
if [ "$1" = push ]; then
  case "$2" in *"${STUB_NO_DIGEST:-none}"*) echo "pushed without a digest line"; exit 0 ;; esac
  [ "${STUB_PUSH_FAILS:-}" = 1 ] && { echo "denied: not authorized"; exit 1; }
  echo "${2##*:}: digest: sha256:$(printf '%s' "$2" | sha256sum | cut -d' ' -f1) size: 1234"
fi
"""
ECR = "import os, sys\nopen(os.environ['LOG'], 'a').write('ecr ' + ' '.join(sys.argv[1:]) + '\\n')\n"


class BuildImagesTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.repo, self.bin = self.tmp / "repo", self.tmp / "bin"
        for folder in (self.repo / "ci/build", self.repo / "helm/openg2p-participant-registry", self.bin):
            folder.mkdir(parents=True)
        shutil.copy(ROOT / "ci/build/images.sh", self.repo / "ci/build/images.sh")
        shutil.copy(ROOT / "ci/image_names.py", self.repo / "ci/image_names.py")
        shutil.copy(ROOT / "init.yaml", self.repo / "init.yaml")
        shutil.copy(ROOT / "helm/openg2p-participant-registry/Chart.yaml", self.repo / "helm/openg2p-participant-registry/Chart.yaml")
        (self.repo / "ci/ecr_repository.py").write_text(ECR)
        (self.bin / "docker").write_text(DOCKER)
        (self.bin / "docker").chmod(0o755)
        self.log = self.tmp / "log"
        self.log.write_text("")
        self.tag = image_names.tag("main", "3")

    def build(self, *arguments, **env):
        base = dict(os.environ, PATH=str(self.bin) + os.pathsep + os.environ["PATH"], LOG=str(self.log),
                    ECR_REGISTRY="123456789012.dkr.ecr.ap-south-1.amazonaws.com")
        base.update(env)
        return subprocess.run(["bash", "ci/build/images.sh", *arguments], cwd=str(self.repo), env=base, text=True,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT)

    def calls(self, prefix):
        return [line for line in self.log.read_text().splitlines() if line.startswith(prefix)]

    def test_builds_pushes_and_records_every_component(self):
        result = self.build(self.tag)
        self.assertEqual(result.returncode, 0, result.stdout)
        platform = image_names.platform()
        rows = [line.split("\t") for line in (self.repo / ".build/image-digests.tsv").read_text().splitlines()]
        self.assertEqual([row[0] for row in rows], COMPONENTS)
        for component, repository, digest in rows:
            self.assertEqual(repository, image_names.repository(component))
            self.assertRegex(digest, r"^sha256:[0-9a-f]{64}$")
        builds, pushes = self.calls("docker build "), self.calls("docker push ")
        self.assertEqual(len(builds), 6)
        for component, build, push in zip(COMPONENTS, builds, pushes):
            image = "123456789012.dkr.ecr.ap-south-1.amazonaws.com/%s:%s" % (image_names.repository(component), self.tag)
            self.assertTrue(build.endswith("-f docker/%s/Dockerfile -t %s ." % (component, image)), build)
            self.assertEqual("--build-arg RP_VERSION=%s" % platform in build, component != "staff-ui", build)
            self.assertEqual(push, "docker push " + image)

    def test_every_repository_gets_the_standard_settings_before_its_push(self):
        self.build(self.tag)
        lines = self.log.read_text().splitlines()
        for component in COMPONENTS:
            ensure = "ecr ensure %s %s" % (image_names.repository(component), image_names.legacy(component))
            push = [line for line in lines if line.startswith("docker push ") and "/%s:" % image_names.repository(component) in line][0]
            self.assertLess(lines.index(ensure), lines.index(push))

    def test_nothing_pushes_a_moving_tag(self):
        self.build(self.tag)
        self.assertEqual({line.rsplit(":", 1)[1] for line in self.calls("docker push ")}, {self.tag})

    def test_a_failed_push_stops_the_build(self):
        result = self.build(self.tag, STUB_PUSH_FAILS="1")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("denied: not authorized", result.stdout)
        self.assertEqual(len(self.calls("docker push ")), 1)

    def test_a_push_without_a_digest_stops_the_build(self):
        result = self.build(self.tag, STUB_NO_DIGEST="partner-api")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("no digest in the push output of partner-api", result.stdout)
        self.assertEqual(len(self.calls("docker push ")), 3)

    def test_needs_a_tag_and_a_registry(self):
        self.assertNotEqual(self.build().returncode, 0)
        self.assertNotEqual(self.build(self.tag, ECR_REGISTRY="").returncode, 0)
        self.assertEqual(self.calls("docker "), [])


class TrackedFilesTests(unittest.TestCase):
    def test_git_tracks_every_script_the_prod_pipelines_run(self):
        # .gitignore has build/, which also matches ci/build/, where the image script lives as in the Farmer registry:
        # without the exception the script would never be committed, and the pipeline would not find it.
        scripts = re.findall(r"bash (ci/[A-Za-z0-9_./-]+\.sh)", text("ci/pipelines/main.groovy") + text("ci/pipelines/prod.groovy"))
        self.assertIn("ci/build/images.sh", scripts)
        for script in scripts:
            self.assertTrue((ROOT / script).is_file(), script)
        rules = text(".gitignore").splitlines()
        self.assertIn("!/ci/build/", rules)
        self.assertLess(rules.index("build/"), rules.index("!/ci/build/"))
        if shutil.which("git") and (ROOT / ".git").exists():
            ignored = subprocess.run(["git", "check-ignore", *sorted(set(scripts))], cwd=str(ROOT), text=True,
                                     stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            self.assertEqual((ignored.returncode, ignored.stdout), (1, ""), "git ignores a pipeline script")


if __name__ == "__main__":
    unittest.main()
