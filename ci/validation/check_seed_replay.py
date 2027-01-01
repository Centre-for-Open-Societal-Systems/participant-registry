"""Migrate an empty, disposable PostgreSQL and run the DA seed on it, twice.

The seed job runs psql with ON_ERROR_STOP off, so a broken statement deploys without failing. Here
it fails. Takes the files the db-seed image ships, after the staff API image's own migration. Does
not touch any existing database. awe_meta_data/ belongs to the AWE database and is not run.

On the same tables it then runs the worker's statements that give a bank's first Bank Admin the bank's
ID, in both orders the two ID tasks can finish, and everyone else the link to their organisation
(organisation_link.py), and the two that pick what gets
a partner (partner_setup.py) and an account (keycloak_users.py): a bank's only.

The same server then serves the Celery worker's database connection test, which runs in the celery image.
"""
from __future__ import annotations

import os
from pathlib import Path
import subprocess
import tempfile
import time
import uuid

API_IMAGE = os.environ.get("SEED_REPLAY_API_IMAGE", "registry/staff-api:ci")
SEED_IMAGE = os.environ.get("SEED_REPLAY_SEED_IMAGE", "registry/db-seed:ci")
WORKER_IMAGE = "registry/celery:ci"
ROOT = Path(__file__).resolve().parents[2]
DATABASE = "seed_replay"


def command(*args: str, data: bytes | None = None) -> str:
    result = subprocess.run(args, input=data, capture_output=True)
    if result.returncode:
        raise RuntimeError((result.stderr or result.stdout).decode(errors="replace")[-4000:])
    return result.stdout.decode(errors="replace")


def check_first_admin_link(psql, fill_sql: str) -> None:
    """The admin gets the bank's ORG- ID, never its temporary one, whichever ID task finishes first."""
    bank, other_bank, admin, other_admin = (str(uuid.uuid4()) for _ in range(4))
    org, other_org = "ORG-1000000001", "ORG-1000000002"

    def expect(step: str, *wanted: str) -> None:
        psql(fill_sql)
        for record, value in zip((admin, other_admin), wanted, strict=True):
            found = psql("SELECT coalesce(organisation_id, '') FROM g2p_register_staffs "
                         f"WHERE internal_record_id = '{record}'").strip()
            if found != value:
                raise RuntimeError(f"First Bank Admin link, {step}: organisation_id is {found!r}, not {value!r}")

    def give_id(table: str, record: str, value: str) -> None:
        psql(f"UPDATE {table} SET functional_record_id = '{value}' WHERE internal_record_id = '{record}'")

    def add(table: str, record: str, link: str) -> None:
        psql(f"INSERT INTO {table} (internal_record_id, functional_record_id, link_internal_record_id, record_status, "
             "created_by, created_at, last_approved_by, last_approved_at) "
             f"VALUES ('{record}', 'TEMP-{record}', '{link}', 'ACTIVE', 'test', now(), 'test', now())")

    for record in (bank, other_bank):
        add("g2p_register_organisations", record, "")
    for record, link in ((admin, bank), (other_admin, other_bank)):
        add("g2p_register_staffs", record, link)

    give_id("g2p_register_staffs", admin, "PS-1000000001")
    expect("the admin's ID first", "", "")
    give_id("g2p_register_organisations", bank, org)
    expect("then the bank's", org, "")
    give_id("g2p_register_organisations", other_bank, other_org)
    expect("the bank's ID first", org, other_org)
    # A temporary ID that an earlier version copied is replaced; a real one is kept.
    psql(f"UPDATE g2p_register_staffs SET organisation_id = 'TEMP-{bank}' WHERE internal_record_id = '{admin}'")
    psql(f"UPDATE g2p_register_staffs SET organisation_id = '{org}' WHERE internal_record_id = '{other_admin}'")
    expect("a temporary ID copied before", org, org)


def check_staff_link(psql, link_sql: str) -> None:
    """Staff registered with an ORG- ID get the link to that organisation; a link that is there is kept."""
    psql("DELETE FROM g2p_register_staffs; DELETE FROM g2p_register_organisations")
    bank, other_bank = str(uuid.uuid4()), str(uuid.uuid4())
    common = "'test', 'ACTIVE', 'test', now(), 'test', now()"
    columns = "search_text, record_status, created_by, created_at, last_approved_by, last_approved_at"
    for record, org in ((bank, "ORG-3000000001"), (other_bank, "TEMP-3000000002")):
        psql(f"INSERT INTO g2p_register_organisations (internal_record_id, functional_record_id, {columns}) "
             f"VALUES ('{record}', '{org}', {common})")
    # What the record holds before (ORG- ID, link), and the link it must have after.
    cases = {
        "no link": ("'ORG-3000000001'", "NULL", bank), "an empty link": ("'ORG-3000000001'", "''", bank),
        "another link": ("'ORG-3000000001'", f"'{other_bank}'", other_bank),
        "a temporary ID": ("'TEMP-3000000002'", "NULL", ""), "an unknown ID": ("'ORG-3999999999'", "NULL", ""),
        "no ID": ("NULL", "NULL", ""),
    }
    for number, (org, link, _) in enumerate(cases.values()):
        psql(f"INSERT INTO g2p_register_staffs (internal_record_id, functional_record_id, organisation_id, "
             f"link_internal_record_id, {columns}) VALUES ('staff-{number}', 'PS-300000000{number}', {org}, {link}, {common})")
    for run in ("first", "second"):
        psql(link_sql)
        for number, (case, (_, _, wanted)) in enumerate(cases.items()):
            found = psql("SELECT coalesce(link_internal_record_id, '') FROM g2p_register_staffs "
                         f"WHERE internal_record_id = 'staff-{number}'").strip()
            if found != wanted:
                raise RuntimeError(f"Staff link, {case}, {run} run: {found!r}, not {wanted!r}")


# The worker's own tables and the statements that pick what is due, with values in place of their parameters.
PICKS = """
from openg2p_registry_participant_extension import keycloak_users as ku, partner_setup as ps
for module in (ps, ku):
    sql = module.PENDING
    for name, value in (("max_attempts", "3"), ("delays", "'{60}'"), ("steps", "1"), ("batch", "50")):
        sql = sql.replace(":" + name, value)
    print(module.CREATE_TABLE, ";", sql.rstrip(), ";", "--next--")
"""


def check_only_banks(psql, picks: str) -> None:
    """A bank and its staff are picked; an organisation of another type and its staff are not."""
    psql("DELETE FROM g2p_register_staffs; DELETE FROM g2p_register_organisations")
    ids = {name: str(uuid.uuid4()) for name in ("bank", "other", "bank staff", "other staff")}
    common = "'test', 'ACTIVE', 'test', now(), 'test', now()"
    columns = "search_text, record_status, created_by, created_at, last_approved_by, last_approved_at"
    for number, (name, kind) in enumerate((("bank", "BANK"), ("other", "TEST_OTHER")), 1):
        org = f"ORG-200000000{number}"
        psql(f"INSERT INTO g2p_register_organisations (internal_record_id, functional_record_id, link_internal_record_id, "
             f"entity_type, partner_id, {columns}) VALUES ('{ids[name]}', '{org}', '', '{kind}', '{org}', {common})")
        psql(f"INSERT INTO g2p_register_staffs (internal_record_id, functional_record_id, link_internal_record_id, "
             f"organisation_id, role, {columns}) VALUES ('{ids[name + ' staff']}', 'PS-200000000{number}', '', '{org}', "
             f"'BANK_ADMIN', {common})")
    for what, sql, wanted in zip(("partner", "account"), picks.split("--next--"), ("bank", "bank staff"), strict=False):
        picked = [line.split("|")[0] for line in psql(sql).splitlines() if "|" in line]
        if picked != [ids[wanted]]:
            raise RuntimeError(f"Banks only, {what}: picked {picked}, not only the {wanted} {ids[wanted]}")


def check_worker_connections(network: str, database: str) -> None:
    """The worker's tasks one after another in one process, on a database of their own in the same server."""
    command("docker", "build", "--quiet", "--load", "-f", str(ROOT / "docker/celery/Dockerfile"), "-t", WORKER_IMAGE,
            str(ROOT))
    run = subprocess.run(
        ["docker", "run", "--rm", "--network", network, "-v", f"{ROOT}:/repo:ro", "--entrypoint", "python",
         "-e", f"PARTICIPANT_TEST_DATABASE_URL=postgresql+asyncpg://postgres:unused@{database}/postgres", WORKER_IMAGE,
         "/repo/participant-extension/tests/test_worker_database_connections.py"], capture_output=True, text=True)
    output = run.stdout + run.stderr
    if run.returncode or "Ran 1 test" not in output or "skipped" in output:
        raise RuntimeError(output[-8000:])
    print(output)


def main() -> None:
    name = f"da-seed-replay-{uuid.uuid4().hex[:10]}"
    database, container = f"{name}-db", f"{name}-seed"

    def psql(sql: str | bytes) -> str:
        return command("docker", "exec", "-i", database, "psql", "-X", "-U", "postgres", "-d", DATABASE,
                       "-v", "ON_ERROR_STOP=1", "-At", data=sql.encode() if isinstance(sql, str) else sql)

    def snapshot() -> dict[str, str]:
        """A hash of each table's rows, without the columns a second run is allowed to move."""
        tables = psql("SELECT table_name FROM information_schema.tables "
                      "WHERE table_schema = 'public' AND table_type = 'BASE TABLE'").split()
        return {table: psql(
            f"SELECT md5(coalesce(string_agg(row, chr(10) ORDER BY row), '')) FROM "
            f"(SELECT (to_jsonb(t) - ARRAY['created_at', 'updated_at'])::text AS row FROM \"{table}\" t) rows"
        ).strip() for table in tables}

    try:
        command("docker", "network", "create", name)
        command("docker", "run", "--detach", "--name", database, "--network", name,
                "-e", "POSTGRES_HOST_AUTH_METHOD=trust", "-e", f"POSTGRES_DB={DATABASE}", "postgres:15-alpine@sha256:9b8a3e9df409af98166c2faa940273f65a7a09fe4d5639c12027106aaaf3f8c1")
        for _ in range(120):
            # A query over TCP: the first-boot server restarts before it accepts connections.
            ready = subprocess.run(["docker", "exec", database, "psql", "-X", "-h", "127.0.0.1", "-U", "postgres",
                                    "-d", DATABASE, "-Atc", "SELECT 1"], capture_output=True)
            if ready.returncode == 0:
                break
            time.sleep(0.5)
        else:
            raise RuntimeError("Disposable PostgreSQL did not start")
        psql("CREATE EXTENSION IF NOT EXISTS pg_trgm;")

        settings = {"HOSTNAME": database, "DBNAME": DATABASE, "USERNAME": "postgres", "PASSWORD": "unused"}
        env = [arg for key, value in settings.items()
               for arg in ("-e", f"REGISTRY_STAFF_PORTAL_API_DB_{key}={value}")]
        command("docker", "run", "--rm", "--network", name, *env,
                "-e", "REGISTRY_EXTENSION_MODULE=openg2p_registry_participant_extension",
                "--entrypoint", "python", API_IMAGE, "-m", "openg2p_registry_staff_api.main", "migrate")

        with tempfile.TemporaryDirectory() as directory:
            command("docker", "create", "--name", container, SEED_IMAGE)
            command("docker", "cp", f"{container}:/seed/meta_data", directory)
            root = Path(directory) / "meta_data"
            files = sorted(root.rglob("*.sql"), key=lambda path: path.relative_to(root).as_posix())
            if not files:
                raise RuntimeError("The db-seed image holds no seed SQL")
            snapshots = []
            for attempt in (1, 2):
                for path in files:
                    try:
                        psql(path.read_bytes())
                    except RuntimeError as error:
                        raise RuntimeError(f"pass {attempt}, {path.relative_to(root).as_posix()}: {error}") from error
                snapshots.append(snapshot())
        first, second = snapshots
        changed = sorted(table for table in first if first[table] != second.get(table))
        if changed:
            raise RuntimeError(f"A second seed run changed: {', '.join(changed)}")
        print(f"seed replay PASS: {len(files)} files, run twice; {len(second)} tables, none changed by the second run")

        # The statements of the image under test, as the worker runs them.
        check_first_admin_link(psql, command(
            "docker", "run", "--rm", "--entrypoint", "python", API_IMAGE, "-c",
            "from openg2p_registry_participant_extension.organisation_link import FILL_SQL; print(FILL_SQL)"))
        print("first Bank Admin link PASS: the bank's ORG- ID in both orders, never its temporary ID")
        check_staff_link(psql, command(
            "docker", "run", "--rm", "--entrypoint", "python", API_IMAGE, "-c",
            "from openg2p_registry_participant_extension.organisation_link import LINK_SQL; print(LINK_SQL)"))
        print("staff link PASS: linked by the ORG- ID, never over a link or by a temporary ID")
        check_only_banks(psql, command("docker", "run", "--rm", "--entrypoint", "python", API_IMAGE, "-c", PICKS))
        print("banks only PASS: another type of organisation gets no partner, and its staff no account")
        check_worker_connections(name, database)
    finally:
        subprocess.run(["docker", "rm", "--force", container, database], capture_output=True)
        subprocess.run(["docker", "network", "rm", name], capture_output=True)


if __name__ == "__main__":
    main()
