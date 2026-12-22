"""Give the Keycloak realm of bank staff what their accounts need, after every install and upgrade.

The registry's worker makes an account in this realm for each approved bank staff member
(docs/keycloak-users.md). It needs two attributes in the realm's user profile and two realm roles, and
keycloak-init, which makes the realm's client, cannot add either. This adds what is missing and changes
nothing that is there: the Consent Manager's partner portal uses the same realm. An added attribute can be
viewed and edited by admins only, because a user who could edit it could move their account to another
person or another bank. An existing one that users may edit is reported, not changed.

It does the same for clients that keycloak-init made or that were there before: it adds missing roles
(CLIENT_ROLES), which keycloak-init adds to a new client only, and puts attributes in the token of a client
people sign in with (TOKEN_CLAIMS), so that an app can read the person's partner_id. A client's secret,
addresses and other settings are never changed.

Input: KEYCLOAK_URL, KEYCLOAK_USER and KEYCLOAK_PASSWORD (master realm, admin-cli), REALM, ATTRIBUTES (JSON
object, name to display name), ROLES (JSON list of realm roles), CLIENT_ROLES (JSON object, client id to
its roles), TOKEN_CLAIMS (JSON object, client id to the attributes in its token), WAIT_SECONDS (how long to
wait for Keycloak and for keycloak-init to create the realm and those clients), DELAY_SECONDS.
"""
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request


def call(method, url, token=None, form=None, body=None):
    headers, data = {}, None
    if form is not None:
        data = urllib.parse.urlencode(form).encode()
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    elif body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    if token:
        headers["Authorization"] = f"Bearer {token}"
    with urllib.request.urlopen(urllib.request.Request(url, data=data, headers=headers, method=method), timeout=30) as r:
        raw = r.read()
    return json.loads(raw) if raw else None


def admin(base, deadline, delay):
    form = {"grant_type": "password", "client_id": "admin-cli",
            "username": os.environ["KEYCLOAK_USER"], "password": os.environ["KEYCLOAK_PASSWORD"]}
    while True:
        try:
            return call("POST", f"{base}/realms/master/protocol/openid-connect/token", form=form)["access_token"]
        except (urllib.error.URLError, KeyError, ValueError) as error:
            if time.monotonic() > deadline:
                raise SystemExit(f"Could not get a Keycloak admin token: {error}")
            print(f"Keycloak admin token not ready: {error}", flush=True)
            time.sleep(delay)


def exists(url, token):
    try:
        call("GET", url, token)
        return True
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return False
        raise


def add_attributes(realm_url, realm, token, wanted):
    profile = call("GET", f"{realm_url}/users/profile", token)
    present = {a["name"]: a for a in profile.get("attributes") or []}
    for name in wanted:
        if name in present:
            print(f"{realm}: attribute {name} is there", flush=True)
            if "user" in ((present[name].get("permissions") or {}).get("edit") or []):
                print(f"{realm}: WARNING: users can edit their own {name}; allow only admin to edit it", flush=True)
    missing = [name for name in wanted if name not in present]
    if not missing:
        return
    added = [{"name": name, "displayName": wanted[name], "multivalued": False,
              "permissions": {"view": ["admin"], "edit": ["admin"]}} for name in missing]
    call("PUT", f"{realm_url}/users/profile", token,
         body={**profile, "attributes": (profile.get("attributes") or []) + added})
    print(f"{realm}: added attribute {', '.join(missing)} (admin only)", flush=True)


def add_roles(owner_url, where, token, wanted):
    for role in wanted:
        if exists(f"{owner_url}/roles/{urllib.parse.quote(role, safe='')}", token):
            print(f"{where}: role {role} is there", flush=True)
            continue
        call("POST", f"{owner_url}/roles", token, body={"name": role})
        print(f"{where}: added role {role}", flush=True)


def client_url(realm_url, token, client):
    found = call("GET", f"{realm_url}/clients?{urllib.parse.urlencode({'clientId': client})}", token)
    return f"{realm_url}/clients/{found[0]['id']}" if found else None


def add_token_claims(url, realm, token, client, wanted):
    """Add a mapper for each attribute the client's token lacks."""
    mappers = f"{url}/protocol-mappers/models"
    claims = {(m.get("config") or {}).get("claim.name") for m in call("GET", mappers, token) or []}
    for name in wanted:
        if name in claims:
            print(f"{realm}: {name} is in the token of {client}", flush=True)
            continue
        call("POST", mappers, token, body={
            "name": name, "protocol": "openid-connect", "protocolMapper": "oidc-usermodel-attribute-mapper",
            "config": {"user.attribute": name, "claim.name": name, "jsonType.label": "String",
                       "access.token.claim": "true", "id.token.claim": "true", "userinfo.token.claim": "true",
                       "introspection.token.claim": "true"}})
        print(f"{realm}: added {name} to the token of {client}", flush=True)


def main():
    base = os.environ["KEYCLOAK_URL"].rstrip("/")
    realm = os.environ.get("REALM", "partner")
    delay = float(os.environ.get("DELAY_SECONDS", "10"))
    deadline = time.monotonic() + float(os.environ.get("WAIT_SECONDS", "600"))
    realm_url = f"{base}/admin/realms/{urllib.parse.quote(realm, safe='')}"
    while not exists(realm_url, admin(base, deadline, delay)):
        if time.monotonic() > deadline:
            # Not a failure of the release: the worker records why it can make no account, and tries again.
            print(f"{realm}: the realm does not exist, left for the next upgrade", flush=True)
            return 0
        print(f"{realm}: waiting for keycloak-init to create the realm", flush=True)
        time.sleep(delay)
    token = admin(base, deadline, delay)
    add_attributes(realm_url, realm, token, json.loads(os.environ.get("ATTRIBUTES", "{}")))
    add_roles(realm_url, realm, token, json.loads(os.environ.get("ROLES", "[]")))
    client_roles = json.loads(os.environ.get("CLIENT_ROLES", "{}"))
    token_claims = json.loads(os.environ.get("TOKEN_CLAIMS", "{}"))
    for client in sorted({*client_roles, *token_claims}):
        token = admin(base, deadline, delay)
        while not (url := client_url(realm_url, token, client)):
            if time.monotonic() > deadline:
                print(f"{realm}: client {client} does not exist, left for the next upgrade", flush=True)
                break
            print(f"{realm}: waiting for keycloak-init to create the client {client}", flush=True)
            time.sleep(delay)
            token = admin(base, deadline, delay)
        if url:
            add_roles(url, f"{realm}/{client}", token, client_roles.get(client, []))
            add_token_claims(url, realm, token, client, token_claims.get(client, []))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
