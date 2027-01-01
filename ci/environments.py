"""Validate environment boundaries without printing credentials or private values.

Each environment has a contract, helm/environments/<environment>/delivery.yaml, as in the Farmer registry. It must say
what this file expects, so that changing where an environment lives takes a reviewed change in both places.

    python3 ci/environments.py <environment>                                    the contract is the expected one
    python3 ci/environments.py prod --kubeconfig <file> --credential <id>       the kubeconfig is prod's and reaches only prod
    python3 ci/environments.py prod --status <helm status json> --values <helm get values yaml>
                                                                                the running release is this environment's

The prod deploy and rollback (ci/deploy/prod-common.sh, ci/deploy/deploy-prod.sh) use the last two. The dev and
staging pipelines do not read their contracts yet; ci/validate.sh checks all three.
"""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
RELEASE = "participant-reg"
FIELDS = ("namespace", "kubeconfigCredential", "registryHostname", "staffIssuer")
EXPECTED = {
    "dev": ("participant-registry", "participant-registry-newdev-kubeconfig",
            "participant-registry.development.oanstaging.com", "https://keycloak.development.oanstaging.com/realms/staff"),
    "staging": ("participant-registry", "participant-registry-staging-kubeconfig",
                "participant-registry.qa.oanstaging.com", "https://keycloak.qa.oanstaging.com/realms/staff"),
    # Prod is ATI's oan-cluster, reached through Rancher; values come from oan-helm's environments/ati.
    "prod": ("participant-registry", "prod-participant-kubeconfig",
             "participant-registry-oan.ati.gov.et", "https://keycloak-oan.ati.gov.et/realms/staff"),
}
# The database names follow from the release name (the chart makes them from it).
RESOURCES = {
    # No API server: docs/newdev-cluster-setup.md leaves New Dev's address to the cluster administrator.
    "dev": {"registryDatabase": "participant_reg", "idGeneratorDatabase": "participant_reg_idgenerator"},
    "staging": {"registryDatabase": "participant_reg", "idGeneratorDatabase": "participant_reg_idgenerator",
                "apiServers": ["https://10.0.1.212:6443"]},
    "prod": {"registryDatabase": "participant_reg", "idGeneratorDatabase": "participant_reg_idgenerator",
             "apiServers": ["https://rancher.ati.gov.et/k8s/clusters/c-m-jxz2kvq4"]},
}


def load_yaml(text):
    try:
        import yaml
    except ModuleNotFoundError:
        # A deploy node may run the stock Python without site packages: ci/deploy/vendor carries PyYAML for it.
        sys.path.append(str(ROOT / "ci/deploy/vendor"))
        import yaml
    try:
        return yaml.safe_load(text)
    except yaml.YAMLError:
        raise ValueError("Not a YAML document") from None


def configuration(environment, root=ROOT):
    if environment not in EXPECTED:
        raise ValueError("Unknown delivery environment")
    path = root / "helm/environments" / environment / "delivery.yaml"
    data = load_yaml(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or data.get("environment") != environment or data.get("release") != RELEASE \
            or tuple(data.get(field) for field in FIELDS) != EXPECTED[environment]:
        raise ValueError("Delivery environment boundary changed; review its deployment contract")
    known = {"environment", "release", *FIELDS, *RESOURCES[environment]}
    if any(data.get(key) != value for key, value in RESOURCES[environment].items()) or set(data) - known:
        raise ValueError("Delivery resource boundary changed; review the environment pair")
    return data


def validate_cluster(environment, credential, context):
    """The kubeconfig is this environment's credential and reaches only this environment's API server."""
    expected = configuration(environment)
    if not expected.get("apiServers"):
        raise ValueError("No API server is recorded for this environment")
    if credential != expected["kubeconfigCredential"]:
        raise ValueError("Kubernetes credential belongs to another environment")
    clusters = (context or {}).get("clusters") or []
    if len(clusters) != 1 or (clusters[0].get("cluster") or {}).get("server") not in expected["apiServers"]:
        raise ValueError("Kubernetes server does not match the selected environment")


def validate_release(environment, status, values):
    """The release about to be upgraded is this environment's: deployed, in its namespace, at its web address."""
    expected = configuration(environment)
    found = (status.get("name"), status.get("namespace"), (status.get("info") or {}).get("status"))
    if found != (RELEASE, expected["namespace"], "deployed"):
        raise ValueError("Existing deployed release in the selected environment required")
    settings = (values or {}).get("global") or {}
    hostname = settings.get("registryHostname") or ""
    # Prod's values (oan-helm environments/ati) write hosts from the base domain, as the chart renders them.
    hostname = hostname.replace("{{ .Values.global.baseDomain }}", settings.get("baseDomain") or "")
    if hostname != expected["registryHostname"]:
        raise ValueError("Release hostname does not match the selected environment")


def main(argv=None):
    parser = argparse.ArgumentParser(description="Validate environment boundaries.")
    parser.add_argument("environment", choices=sorted(EXPECTED))
    parser.add_argument("--status", type=Path)
    parser.add_argument("--values", type=Path)
    parser.add_argument("--kubeconfig", type=Path)
    parser.add_argument("--credential")
    args = parser.parse_args(argv)
    if bool(args.status) != bool(args.values):
        parser.error("Provide both --status and --values")
    if bool(args.kubeconfig) != bool(args.credential):
        parser.error("Provide both --kubeconfig and --credential")
    try:
        configuration(args.environment)
        if args.kubeconfig:
            validate_cluster(args.environment, args.credential, load_yaml(args.kubeconfig.read_text(encoding="utf-8")))
            print("kubeconfig points at %s only" % args.environment)
        if args.status:
            validate_release(args.environment, json.loads(args.status.read_text(encoding="utf-8")),
                             load_yaml(args.values.read_text(encoding="utf-8")))
            print("the running release is the %s release" % args.environment)
        if not (args.kubeconfig or args.status):
            print(json.dumps({"environment": args.environment, "configurationVerified": True}))
    except (ValueError, OSError) as error:
        sys.exit("FAIL: %s" % error)


if __name__ == "__main__":
    main()
