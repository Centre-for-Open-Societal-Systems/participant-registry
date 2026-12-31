"""Exact central chart consumer for the Participant Registry, following Crop Sown's verified archive contract.

No dependency resolution, local-chart fallback, extraction or environment writes.
"""
import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import re
import sys
import tarfile
import urllib.request

PROFILE = Path(__file__).with_name("oan-chart.json")
# Prod (ATI's oan-cluster): the chart a main build packaged, or the pinned chart for the operator actions; both with
# ATI's values from oan-helm environments/ati, at the commit and checksums of this pin.
PROD_PROFILE = Path(__file__).with_name("oan-chart-prod.json")
SOURCE_CHART = Path(__file__).resolve().parents[2] / "helm/openg2p-participant-registry/Chart.yaml"
OAN_HELM = "https://raw.githubusercontent.com/Centre-for-Open-Societal-Systems/oan-helm/"
CENTRAL_CACHE = Path(__file__).resolve().parents[2] / ".central-charts"


def yaml_document(data):
    try:
        import yaml
    except ModuleNotFoundError:
        # The deploy node runs the stock Python without site packages or a
        # container registry; ci/deploy/vendor carries the pure-Python PyYAML
        # (MIT, ci/deploy/vendor/yaml/LICENSE) of ci/deploy/requirements.txt.
        sys.path.append(str(Path(__file__).with_name("vendor")))
        try:
            import yaml
        except ModuleNotFoundError:
            raise ValueError('Install ci/deploy/requirements.txt before chart verification') from None
    try:
        return yaml.safe_load(data)
    except yaml.YAMLError:
        raise ValueError('Invalid packaged YAML metadata') from None

def profiles():
    return json.loads(PROFILE.read_text(encoding="utf-8"))

def validate_pin(pin):
    if not re.fullmatch(r"https://raw\.githubusercontent\.com/Centre-for-Open-Societal-Systems/oan-helm/[0-9a-f]{40}/repository/(?:staging/|main/)?",pin["repository"]):
        raise ValueError("Central chart URL must pin an immutable COSS oan-helm commit")
    if set(pin["repository"].split("/oan-helm/")[1].split("/")[0]) == {"0"}:
        raise ValueError("Central chart pin is still a placeholder: fill in the release commit and SHA-256 from the oan-helm release")
    # Values are fetched from the chart commit; a separate url that names another commit is never read.
    # No str.removesuffix here: the deploy node runs a Python older than 3.9.
    values = pin.get("values") or {}
    if values.get("url") and values["url"] != pin["repository"][:-len("repository/")] + values.get("path", ""):
        raise ValueError("Central public-values url must be the file at the pinned chart commit")
    return pin

def validate_chart(pin):
    """The pinned archive itself. Only a deploy by hand and prod read it: a develop build installs the chart it packaged,
    so the dev pin may leave the archive unpublished (version 0.0.0, SHA-256 all zeros) while its values are pinned."""
    validate_pin(pin)
    if set(pin["sha256"]) == {"0"} or pin["version"].startswith("0.0.0"):
        raise ValueError("Central chart pin is still a placeholder: no chart archive is pinned yet (a develop build installs the "
                         "chart it packaged); fill in the release commit, version and SHA-256 from the oan-helm release")
    if not re.fullmatch(r"[0-9a-f]{64}",pin["sha256"]):
        raise ValueError("Missing central chart SHA-256")
    if not re.fullmatch(r"[a-z0-9-]+",pin["name"]) or not re.fullmatch(r"\d+\.\d+\.\d+(?:-[a-zA-Z0-9.-]+)?",pin["version"]):
        raise ValueError("Invalid central chart identity/version")
    return pin

def url(pin):
    validate_chart(pin)
    return pin["repository"] + pin["name"] + "-" + pin["version"] + ".tgz"

def verify(path, pin):
    validate_chart(pin)
    if hashlib.sha256(Path(path).read_bytes()).hexdigest() != pin["sha256"]:
        raise ValueError("Central chart checksum mismatch")
    with tarfile.open(path,"r:gz") as archive:
        def read(name):
            member = archive.getmember(pin["name"] + "/" + name)
            if not member.isfile() or member.size > 1024*1024:
                raise ValueError("Invalid packaged chart metadata")
            return yaml_document(archive.extractfile(member))
        info = read("Chart.yaml")
        if info["name"] != pin["name"] or info["version"] != pin["version"]:
            raise ValueError("Wrong central chart name/version")
        if pin.get("platformVersion"):
            dependency = {"alias":"registry","name":"openg2p-registry", "repository":"https://openg2p.github.io/openg2p-helm",
                          "version":pin["platformVersion"]}
            if info.get("dependencies") != [dependency] or info.get("appVersion") != pin["platformVersion"]:
                raise ValueError("Central chart/platform pin mismatch")
            child = read("charts/openg2p-registry/Chart.yaml")
            if child["name"] != dependency["name"] or child["version"] != pin["platformVersion"]:
                raise ValueError("Wrong packaged native platform")
            if not pin["promotionReady"]:
                member = archive.extractfile(pin["name"] + "/templates/refactor-promotion-gate.yaml")
                if b'fail "develop-refactor is incomplete:' not in member.read():
                    raise ValueError("Blocked candidate lost its native render gate")
    return pin

def fetch(pin, destination):
    target_dir = Path(destination)
    target_dir.mkdir(parents=True,exist_ok=True)
    target = target_dir / (pin["name"] + "-" + pin["version"] + ".tgz")
    if target.exists():
        verify(target,pin)
        return target.resolve()
    cached = CENTRAL_CACHE / pin['sha256'] / target.name
    # Atomic replacement only after a successful bounded download/checksum.
    partial = target.with_suffix(".partial")
    try:
        if cached.exists():
            verify(cached,pin)
            data = cached.read_bytes()
        else:
            with urllib.request.urlopen(url(pin),timeout=30) as response:
                data = response.read(32*1024*1024+1)
        if len(data)>32*1024*1024:
            raise ValueError("Central chart exceeds approved size limit")
        partial.write_bytes(data)
        verify(partial,pin)
        partial.replace(target)
    finally:
        if partial.exists():
            partial.unlink()
    return target.resolve()

def is_deployable(pin, environment):
    validate_pin(pin)
    return pin.get("environment") == environment and pin.get("promotionReady") is True


def require_deployable(pin, environment):
    if not is_deployable(pin, environment):
        raise ValueError("Deployment blocked: refactor acceptance and environment preservation evidence are required; existing environments are unchanged")


def require_image_csp(document):
    """The staff UI's image CSP must name the object store's public host.

    The staff UI shows photos and documents through links signed for
    global.minioHost. Left unset, CSP_SRC_IMG falls back to the platform's
    default of that one host, so a change of host silently drops the links
    signed for the other one and nothing else (a second object-store host, map
    tiles) can be allowed. The values therefore set it themselves, with
    https://<minioHost> in it; values that name no object store are not checked.
    """
    host = str((document.get('global') or {}).get('minioHost') or '').strip()
    if not host:
        return
    staff_ui = ((document.get('registry') or {}).get('staffUi') or {}).get('envVars') or {}
    sources = str(staff_ui.get('CSP_SRC_IMG') or '').split()
    if not sources:
        raise ValueError('Deployment blocked: the public values set global.minioHost but not registry.staffUi.envVars.CSP_SRC_IMG; '
                         'set the staff UI image CSP explicitly, with https://' + host)
    if 'https://' + host not in sources:
        raise ValueError('Deployment blocked: registry.staffUi.envVars.CSP_SRC_IMG does not list the object store host https://'
                         + host + '; photos and documents would be blocked in the staff portal')


def fetch_values(pin, destination):
    """Retrieve reviewed public values from the same immutable central commit."""
    validate_pin(pin)
    values = pin['values']
    if not re.fullmatch(r'environments/dev/values/[a-z0-9-]+\.yaml',values['path']):
        raise ValueError('Invalid central public-values path')
    if not re.fullmatch(r'[a-f0-9]{64}',values['sha256']):
        raise ValueError('Missing central public-values checksum')
    cached = CENTRAL_CACHE / values['sha256'] / Path(values['path']).name
    if cached.exists():
        data = cached.read_bytes()
    else:
        uri = pin['repository'][:-len('repository/')]+values['path']
        with urllib.request.urlopen(uri,timeout=30) as response:
            data = response.read(1024*1024+1)
    if len(data)>1024*1024 or hashlib.sha256(data).hexdigest()!=values['sha256']:
        raise ValueError('Central public-values checksum mismatch')
    document = yaml_document(data)
    if not isinstance(document,dict):
        raise ValueError('Invalid central public-values document')
    require_image_csp(document)
    target=Path(destination)
    target.parent.mkdir(parents=True,exist_ok=True)
    target.write_bytes(data)
    return target.resolve()

# The charts the prod pin may name. From oan-helm's staging channel: <version>-staging.<n>, the staging build (the
# first install), or <version>-rc.<n>, the line staging published before. From its main channel: <version>-main.<n>,
# a chart a main build already deployed. Develop builds are not among them.
STAGING_VERSION = r"\d+\.\d+\.\d+-(?:staging|rc)\.\d+"
MAIN_VERSION = r"\d+\.\d+\.\d+-main\.\d+"
PROD_VERSION = r"(?:%s|%s)" % (STAGING_VERSION, MAIN_VERSION)


def prod_values_files(pin):
    """ATI's values files in the order Helm applies them (domain, web addresses, the release's own), each with the
    sha256 it must have, all read at one pinned oan-helm commit: a change in oan-helm reaches prod only through a new pin."""
    values = pin.get("values") or {}
    commit, files = values.get("commit") or "", values.get("files") or []
    if not re.fullmatch(r"[0-9a-f]{40}", commit) or not files:
        raise ValueError("Prod values are not pinned (commit and files required)")
    if set(commit) == {"0"}:
        raise ValueError("Prod values pin is still a placeholder: set values.commit to the oan-helm commit that has "
                         "ATI's values for this registry (environments/ati/values/participant-registry.yaml)")
    result = []
    for entry in files:
        path, digest = entry.get("path") or "", entry.get("sha256") or ""
        if not (re.fullmatch(r"environments/ati/values/[a-z-]+(?:/[a-z-]+)?\.yaml", path)
                and re.fullmatch(r"[0-9a-f]{64}", digest)):
            raise ValueError("Prod values are not pinned (environments/ati path and sha256 required)")
        result.append((OAN_HELM + commit + "/" + path, digest))
    return result


def prod_hosts_check(pin):
    """oan-helm's own web address check (every host <name>-oan.<domain>), from the same commit as the values."""
    values = pin.get("values") or {}
    check = values.get("hostsCheck") or {}
    if check.get("path") != "environments/ati/install/hosts-check.sh" or not re.fullmatch(r"[0-9a-f]{64}", check.get("sha256") or ""):
        raise ValueError("Prod hosts check is not pinned (path and sha256 required)")
    return OAN_HELM + values["commit"] + "/" + check["path"], check["sha256"]


def validate_prod(pin):
    """The prod pin: a chart that staging ran or a main build deployed, ATI's values, and the releases it may
    upgrade."""
    validate_chart(pin)
    channel = re.search(r"/repository/(staging|main)/$", pin["repository"])
    if not channel:
        raise ValueError("Prod must pin a chart of oan-helm's staging or main channel (repository/staging/ or repository/main/)")
    if not re.fullmatch(MAIN_VERSION if channel.group(1) == "main" else STAGING_VERSION, pin["version"]):
        raise ValueError("Prod must pin a staging build (<version>-staging.<n> or <version>-rc.<n>, repository/staging/) "
                         "or a main build (<version>-main.<n>, repository/main/)")
    previous = pin.get("upgradeFrom")
    if not isinstance(previous, list) or any(not isinstance(v, str) or not re.fullmatch(PROD_VERSION, v) for v in previous) \
            or pin["version"] in previous:
        raise ValueError("upgradeFrom must list the staging and main builds prod may run before this pin, other than the pin itself")
    return validate_prod_target(pin)


def validate_prod_target(pin):
    """What a pinned chart and a built chart share: the prod release and ATI's pinned values. The cluster and its
    credential are in helm/environments/prod/delivery.yaml (ci/environments.py)."""
    if (pin.get("environment"), pin.get("namespace"), pin.get("release")) != ("prod", "participant-registry", "participant-reg"):
        raise ValueError("Prod pin must name environment prod, namespace participant-registry and release participant-reg")
    if pin.get("promotionReady") is not True:
        raise ValueError("Prod pin must be promotion ready")
    if not re.fullmatch(r"[0-9a-f]{40}", pin.get("sourceCommit") or ""):
        raise ValueError("Prod pin must record the chart's source commit")
    prod_values_files(pin)
    prod_hosts_check(pin)
    return pin


def source_platform():
    """The platform this checkout builds on: appVersion of helm/openg2p-participant-registry/Chart.yaml."""
    match = re.search(r"""(?m)^appVersion:\s*["']?([^"'\s]+)""", SOURCE_CHART.read_text(encoding="utf-8"))
    if not match:
        raise ValueError("%s has no appVersion" % SOURCE_CHART.name)
    return match.group(1)


def built_prod_pin(path, committed, source_commit=None):
    """The pin of a chart a main build packaged (ci/pipelines/main.groovy), which deploys it instead of the pinned one.

    The chart part is read from the archive itself: its version, checksum and the commit it records. The ATI values
    and the release stay those of the committed pin, so a values change reaches prod only through a pull request. The archive must be a main build (<version>-main.<n>) of this chart, on the platform this checkout
    builds on and, when source_commit is given, from that commit.
    """
    data = Path(path).read_bytes()
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
        member = archive.getmember(committed["name"] + "/Chart.yaml")
        if not member.isfile() or member.size > 1024 * 1024:
            raise ValueError("Invalid packaged chart metadata")
        info = yaml_document(archive.extractfile(member))
    if not isinstance(info, dict) or info.get("name") != committed["name"]:
        raise ValueError("Built chart is not %s" % committed["name"])
    version = str(info.get("version") or "")
    if not re.fullmatch(MAIN_VERSION, version):
        raise ValueError("Built chart %r is not a main build (<version>-main.<n>): only main delivers prod" % version)
    recorded = str((info.get("annotations") or {}).get("oan.org/source-commit") or "")
    if source_commit and recorded != source_commit:
        raise ValueError("Built chart was packaged from commit %r, this checkout is %r" % (recorded, source_commit))
    pin = {key: value for key, value in committed.items() if key not in ("promotedFrom", "upgradeFrom")}
    pin.update(version=version, sha256=hashlib.sha256(data).hexdigest(), sourceCommit=recorded,
               platformVersion=source_platform(), built=True)
    return validate_prod_target(validate_chart(pin))


def prod_profile():
    committed = json.loads(PROD_PROFILE.read_text(encoding="utf-8"))["registry"]
    built = os.environ.get("OAN_BUILT_CHART")
    if built:
        return built_prod_pin(built, committed, os.environ.get("OAN_BUILT_SOURCE_COMMIT") or None)
    return validate_prod(committed)


def _semver(version):
    """Sort key of a SemVer 2.0 version: release numbers, then pre-release identifiers (a release sorts last)."""
    match = re.fullmatch(r"(\d+)\.(\d+)\.(\d+)(?:-([0-9A-Za-z.-]+))?(?:\+[0-9A-Za-z.-]+)?", version or "")
    if not match:
        raise ValueError("Not a chart version: %r" % version)
    release = tuple(int(part) for part in match.group(1, 2, 3))
    if match.group(4) is None:
        return release, (1,)
    # Numeric identifiers sort numerically and before alphanumeric ones (SemVer 11.4).
    identifiers = tuple((0, int(part), "") if part.isdigit() else (1, 0, part) for part in match.group(4).split("."))
    return release, (0, identifiers)


def require_current(pin, metadata_text):
    """Prod is never moved to an older chart, and the pinned chart moves it only between reviewed versions.

    A built chart (a push to main) follows the Farmer registry's rule: it must not be older than the chart prod runs,
    by SemVer order. At the same release <version>-main.<n> sorts before <version>-staging.<n>, so main must carry a
    higher init.yaml version than the staging build prod was installed from; the bump of each staging promotion keeps
    it ahead. The pinned chart (operator actions) is the running one again, or names the running one in upgradeFrom:
    there version order says nothing, because the pin may name a staging build whose Jenkins counter restarted.
    metadata_text is `helm get metadata -o json` of the running release.
    """
    text = (metadata_text or "").strip()
    if not text:
        raise ValueError("Deployment blocked: there is no prod release; the first install is oan-helm "
                         "environments/ati/install/participant-registry.sh")
    running = json.loads(text)
    if running.get("chart") != pin["name"]:
        raise ValueError("Deployment blocked: the release runs chart %r, the pin names %r" % (running.get("chart"), pin["name"]))
    version = running.get("version")
    if pin.get("built"):
        if running.get("status") != "deployed":
            raise ValueError("Deployment blocked: the prod release is %r, not deployed; a main build upgrades only a "
                             "release whose last revision succeeded" % running.get("status"))
        if _semver(pin["version"]) < _semver(version):
            raise ValueError("Deployment blocked: prod runs %s %s, newer than this build's %s. A main build never moves "
                             "prod to an older chart: raise version in init.yaml (the staging promotion does) and build again."
                             % (pin["name"], version, pin["version"]))
        if version == pin["version"]:
            return "prod runs this build's %s %s: redeploy" % (pin["name"], version)
        return "prod runs %s, older than this build: upgrade to %s" % (version, pin["version"])
    if version == pin["version"]:
        return "prod runs the pinned %s %s: redeploy" % (pin["name"], version)
    if version in pin["upgradeFrom"]:
        return "prod runs %s, listed in upgradeFrom: upgrade to %s" % (version, pin["version"])
    raise ValueError("Deployment blocked: prod runs %s %s, which is neither the pinned %s nor in its upgradeFrom %s. "
                     "Pin the chart prod runs, or add it to upgradeFrom after reviewing the change between them."
                     % (pin["name"], version, pin["version"], pin["upgradeFrom"]))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action",choices=("url","verify","fetch","values","prefetch","require-deployable","is-deployable","platform","version","release","namespace",
                                          "values-files","hosts-check","require-current"))
    parser.add_argument("role",choices=("registry","prod"))
    parser.add_argument("argument",nargs="?")
    args = parser.parse_args()
    if args.role == "prod":
        pin = prod_profile()
        if args.action == "values-files":
            for item in prod_values_files(pin): print(*item)
            return
        if args.action == "hosts-check":
            print(*prod_hosts_check(pin))
            return
        if args.action == "require-current":
            print(require_current(pin, Path(args.argument).read_text(encoding="utf-8")))
            return
        if args.action in ("values", "prefetch"):
            raise ValueError("prod values come from values-files")
    elif args.action in ("values-files", "hosts-check", "require-current"):
        raise ValueError(args.action + " is a prod action")
    else:
        pin = validate_pin(profiles()[args.role])
    if args.action=="url": print(url(pin))
    elif args.action=="verify": verify(args.argument,pin); print("PASS: central chart checksum, identity and native platform")
    elif args.action=="fetch": print(fetch(pin,args.argument))
    elif args.action=="values": print(fetch_values(pin,args.argument))
    elif args.action=="prefetch":
        fetch(pin,CENTRAL_CACHE / pin['sha256'])
        fetch_values(pin,CENTRAL_CACHE / pin['values']['sha256'] / Path(pin['values']['path']).name)
        print('PASS: central archive and public values verified for offline deploy transport')
    elif args.action=="require-deployable": require_deployable(pin,args.argument or "dev")
    elif args.action=="is-deployable": print("true" if is_deployable(pin,args.argument or "dev") else "false")
    elif args.action=="platform": print(pin["platformVersion"])
    elif args.action=="version": print(pin["version"])
    elif args.action=="release": print(pin["release"])
    elif args.action=="namespace": print(pin["namespace"])

if __name__=="__main__":
    try:
        main()
    except (ValueError,OSError,KeyError,tarfile.TarError) as error:
        raise SystemExit("FAIL: " + str(error)) from None
