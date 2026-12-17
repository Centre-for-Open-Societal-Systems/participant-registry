"""Schema steps of the extension at startup, without freezing the tables.

Every API and worker process runs these when it starts. They used to run
`ALTER TABLE ... ADD COLUMN IF NOT EXISTS`, `SET DEFAULT`, `CREATE INDEX IF
NOT EXISTS` and `DROP / CREATE TRIGGER` on every start. Each of those takes a
strong lock on its table even when there is nothing to change, and waits for
it without limit. One long-open transaction on a register table was then enough to
keep a new pod from ever becoming ready, and while the pod waited, every other
query on that table queued behind it, so the running API hung as well.

So the DDL reads the catalog first and runs a statement only for what is
missing. A complete schema takes no lock at all. What remains runs with a
`lock_timeout` and is tried again a few times; if the lock cannot be had,
startup fails with a clear message instead of holding the tables.

Several processes start together; an advisory lock lets one of them do the
work, and the others then find nothing missing.
"""

import asyncio
import logging
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from . import contact_uniqueness

_logger = logging.getLogger("startup-migration")

LOCK_TIMEOUT = "5s"
DDL_ATTEMPTS = 6
RETRY_SECONDS = 5

# Platform 1.2 core no longer exports a migration lock key; this is the value
# the older core used.
MIGRATION_LOCK_KEY = 7428190001

OUTGOING_TOPICS = "outgoing_topics"
OUTGOING_TOPICS_COLUMNS = ("topic_type", "partner_id")
NATIVE_COMPAT_SQL = Path(__file__).with_name("native_schema_compat.sql")

# Register tables that hold one active record per Fayda ID, with the index that
# says so. The app adds the registers of people it starts (unique_fayda_on).
FAYDA_UNIQUE: dict[str, str] = {}


def unique_fayda_on(table: str) -> None:
    """Keep one active record per Fayda ID on another register table."""
    FAYDA_UNIQUE.setdefault(table, f"ux_{table}_foundational_id_active")


# Other values one active record holds alone, (table, column) -> index, such as an
# organisation's TIN. The app adds them as it starts (unique_active_on).
ACTIVE_UNIQUE: dict[tuple[str, str], str] = {}


def unique_active_on(table: str, column: str) -> None:
    """Keep one active record per value of `column` on a register table."""
    ACTIVE_UNIQUE.setdefault((table, column), f"ux_{table}_{column}_active")



def is_lock_timeout(error: BaseException) -> bool:
    """Whether a database error is a lock that could not be had in time
    (SQLSTATE 55P03, lock_not_available)."""
    original = getattr(error, "orig", None)
    for candidate in (error, original, getattr(original, "__cause__", None)):
        code = getattr(candidate, "sqlstate", None) or getattr(candidate, "pgcode", None)
        if code == "55P03":
            return True
    return "lock timeout" in str(error).lower()


def pending_ddl(catalog: dict) -> list[str]:
    """The DDL statements a database still needs, from what its catalog holds.

    catalog: {"columns": {table: {column: default or None}}, "indexes": {index name}}
    A table missing from "columns" does not exist; nothing is planned for it
    (the platform creates tables). The unique Fayda ID index is planned
    separately, because it depends on the data.
    """
    columns = catalog.get("columns", {})
    plan: list[str] = []

    if OUTGOING_TOPICS in columns and any(
        column not in columns[OUTGOING_TOPICS] for column in OUTGOING_TOPICS_COLUMNS
    ):
        plan.append(NATIVE_COMPAT_SQL.read_text(encoding="utf-8"))

    return plan


async def read_catalog(conn) -> dict:
    """Columns (with defaults) and indexes of the tables these steps touch.
    Catalog reads only: no lock on the tables themselves."""
    tables = [OUTGOING_TOPICS] + [table for table in FAYDA_UNIQUE if table != OUTGOING_TOPICS]
    tables += [table for table, _column in ACTIVE_UNIQUE if table not in tables]
    tables += [r.register_table for r in contact_uniqueness.REGISTERS if r.register_table not in tables]
    columns: dict[str, dict] = {}
    rows = await conn.execute(
        text(
            "SELECT table_name, column_name, column_default FROM information_schema.columns "
            "WHERE table_schema = 'public' AND table_name = ANY(:tables)"
        ),
        {"tables": tables},
    )
    for table, column, default in rows:
        columns.setdefault(table, {})[column] = default
    indexes = set(
        (
            await conn.execute(
                text("SELECT indexname FROM pg_indexes WHERE schemaname = 'public' AND tablename = ANY(:tables)"),
                {"tables": tables},
            )
        ).scalars()
    )
    return {"columns": columns, "indexes": indexes}


def contact_index_ddl(rule: contact_uniqueness.Rule, register: contact_uniqueness.Register) -> str:
    key = rule.key_of(f'"{rule.column}"')
    return (
        f'CREATE UNIQUE INDEX IF NOT EXISTS "{rule.index(register)}" ON "public"."{register.register_table}" '
        f"(({key})) WHERE {rule.held_sql}"
    )


async def _plan(conn) -> list[str]:
    catalog = await read_catalog(conn)
    plan = pending_ddl(catalog)
    # Last line of defence for "one Fayda ID, one person" in a register: the
    # checks at save time catch duplicates first, this stops one reaching the
    # register anyway. Active records only, so deactivating a wrong record
    # frees its Fayda ID for the real owner. Skipped (with a warning) where
    # duplicates already exist, so startup never fails on old data.
    for table, index in FAYDA_UNIQUE.items():
        if "foundational_id" not in catalog["columns"].get(table, {}) or index in catalog["indexes"]:
            continue
        duplicates = (
            await conn.execute(
                text(
                    f'SELECT foundational_id FROM "public"."{table}" '
                    "WHERE record_status = 'ACTIVE' AND foundational_id IS NOT NULL "
                    "GROUP BY foundational_id HAVING COUNT(*) > 1 LIMIT 5"
                )
            )
        ).scalars().all()
        if duplicates:
            _logger.warning(
                "Not adding the unique Fayda ID index on %s: active records share Fayda IDs %s. "
                "Resolve them and restart.",
                table,
                duplicates,
            )
        else:
            plan.append(
                f'CREATE UNIQUE INDEX IF NOT EXISTS "{index}" ON "public"."{table}" '
                '("foundational_id") WHERE record_status = \'ACTIVE\' AND foundational_id IS NOT NULL'
            )
    # The same last line of defence for the other values one active record holds
    # alone (ACTIVE_UNIQUE), such as an organisation's TIN.
    for (table, column), index in ACTIVE_UNIQUE.items():
        if column not in catalog["columns"].get(table, {}) or index in catalog["indexes"]:
            continue
        shared = (
            await conn.execute(
                text(
                    f'SELECT COUNT(*) FROM (SELECT 1 FROM "public"."{table}" '
                    f"WHERE record_status = 'ACTIVE' AND \"{column}\" IS NOT NULL "
                    f'GROUP BY "{column}" HAVING COUNT(*) > 1) shared'
                )
            )
        ).scalar_one()
        if shared:
            _logger.warning(
                "Not adding the unique index %s: %s values of %s are shared by active records. Resolve them and restart.",
                index,
                shared,
                column,
            )
        else:
            plan.append(
                f'CREATE UNIQUE INDEX IF NOT EXISTS "{index}" ON "public"."{table}" '
                f"(\"{column}\") WHERE record_status = 'ACTIVE' AND \"{column}\" IS NOT NULL"
            )
    # The same last line of defence for "one email and one phone number per
    # person", on each register of people (contact_uniqueness). An index
    # covers one table: a value shared between two registers is stopped by the
    # check at save time only. Skipped where active records already share one.
    for rule in contact_uniqueness.RULES:
        for register in contact_uniqueness.REGISTERS:
            table = register.register_table
            if rule.column not in catalog["columns"].get(table, {}) or rule.index(register) in catalog["indexes"]:
                continue
            key = rule.key_of(f'"{rule.column}"')
            shared = (
                await conn.execute(
                    text(
                        f'SELECT COUNT(*) FROM (SELECT 1 FROM "public"."{table}" '
                        f"WHERE {rule.held_sql} GROUP BY {key} HAVING COUNT(*) > 1) shared"
                    )
                )
            ).scalar_one()
            if shared:
                # The values themselves are not logged: they are personal data.
                _logger.warning(
                    "Not adding the unique index %s: %s %s are shared by active records. Resolve them and restart.",
                    rule.index(register),
                    shared,
                    rule.plural,
                )
            else:
                plan.append(contact_index_ddl(rule, register))
    return plan


async def _lock(conn) -> None:
    await conn.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": MIGRATION_LOCK_KEY})


async def retry_on_lock_timeout(step, *, attempts: int = DDL_ATTEMPTS, retry_seconds: float = RETRY_SECONDS):
    """Run `step()` (a coroutine function doing DDL under a lock_timeout); when
    a lock cannot be had in time, wait and try again, and after the last
    attempt fail with a message that says what to look for."""
    for attempt in range(1, attempts + 1):
        try:
            return await step()
        except DBAPIError as error:
            if not is_lock_timeout(error):
                raise
            if attempt == attempts:
                raise RuntimeError(
                    f"Schema changes are pending, but a table lock could not be had within {LOCK_TIMEOUT} "
                    f"in {attempts} attempts. A long-open transaction is holding a register table: look for "
                    "'idle in transaction' sessions in pg_stat_activity, end them and start again."
                ) from error
            _logger.warning(
                "Schema: a table is locked by another session (attempt %d of %d); trying again in %s s",
                attempt, attempts, retry_seconds,
            )
            await asyncio.sleep(retry_seconds)


async def apply_pending_ddl(engine, *, attempts: int = DDL_ATTEMPTS, retry_seconds: float = RETRY_SECONDS) -> list[str]:
    """Run the DDL the schema still needs; the statements that ran."""

    async def step() -> list[str]:
        async with engine.begin() as conn:
            if not await _plan(conn):
                return []
            await conn.execute(text(f"SET LOCAL lock_timeout = '{LOCK_TIMEOUT}'"))
            await _lock(conn)
            # Another process may have done it while this one waited.
            plan = await _plan(conn)
            for statement in plan:
                await conn.execute(text(statement))
        if plan:
            _logger.info("Schema: applied %d statement(s)", len(plan))
        return plan

    return await retry_on_lock_timeout(step, attempts=attempts, retry_seconds=retry_seconds)


async def migrate(engine) -> None:
    await apply_pending_ddl(engine)
