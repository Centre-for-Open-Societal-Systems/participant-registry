"""The startup schema steps take no table lock when nothing is missing, and
never wait on one without limit."""

import asyncio
import unittest
from unittest import mock

from sqlalchemy.exc import DBAPIError

from openg2p_registry_participant_extension import startup_migration as sm


def complete_catalog():
    return {"columns": {sm.OUTGOING_TOPICS: dict.fromkeys(sm.OUTGOING_TOPICS_COLUMNS)}, "indexes": set()}


class PendingDdlTests(unittest.TestCase):
    def test_a_complete_schema_needs_no_statement(self):
        self.assertEqual(sm.pending_ddl(complete_catalog()), [])

    def test_platform_tables_are_touched_only_when_they_lack_something(self):
        catalog = complete_catalog()
        del catalog["columns"][sm.OUTGOING_TOPICS]["partner_id"]
        plan = sm.pending_ddl(catalog)
        self.assertEqual(len(plan), 1)
        self.assertIn("outgoing_topics", plan[0])

    def test_a_table_that_does_not_exist_is_left_to_the_platform(self):
        self.assertEqual(sm.pending_ddl({"columns": {}, "indexes": set()}), [])

    def test_no_statement_drops_anything(self):
        empty = {"columns": {sm.OUTGOING_TOPICS: {}}, "indexes": set()}
        for statement in sm.pending_ddl(empty):
            self.assertNotIn("DROP TRIGGER", statement)
            self.assertNotIn("DROP TABLE", statement)
            self.assertNotIn("DROP INDEX", statement)


class _CountConn:
    """Answers how many values active records share."""

    def __init__(self, shared=0):
        self.shared, self.asked = shared, []

    async def execute(self, statement, *_):
        self.asked.append(str(statement))
        result = mock.Mock()
        result.scalar_one.return_value = self.shared
        result.scalars.return_value.all.return_value = []
        return result


class UniqueActiveTests(unittest.TestCase):
    """One active record per value (unique_active_on), such as an organisation's TIN."""

    TABLE, INDEX = "g2p_register_organisations", "ux_g2p_register_organisations_tin_active"

    def setUp(self):
        saved = dict(sm.ACTIVE_UNIQUE)
        self.addCleanup(lambda: (sm.ACTIVE_UNIQUE.clear(), sm.ACTIVE_UNIQUE.update(saved)))
        sm.unique_active_on(self.TABLE, "tin")

    def plan(self, columns=("tin",), indexes=(), shared=0):
        catalog = {"columns": {self.TABLE: dict.fromkeys(columns)}, "indexes": set(indexes)}
        with mock.patch.object(sm, "read_catalog", mock.AsyncMock(return_value=catalog)), mock.patch.object(
            sm, "pending_ddl", return_value=[]
        ), mock.patch.object(sm.contact_uniqueness, "REGISTERS", ()):
            return asyncio.run(sm._plan(_CountConn(shared)))

    def test_the_index_is_on_active_records(self):
        sm.unique_active_on(self.TABLE, "tin")  # twice changes nothing
        self.assertEqual(sm.ACTIVE_UNIQUE, {(self.TABLE, "tin"): self.INDEX})
        self.assertEqual(self.plan(), [
            f'CREATE UNIQUE INDEX IF NOT EXISTS "{self.INDEX}" ON "public"."{self.TABLE}" '
            "(\"tin\") WHERE record_status = 'ACTIVE' AND \"tin\" IS NOT NULL"])

    def test_an_index_that_exists_or_a_missing_column_is_left_alone(self):
        self.assertEqual(self.plan(indexes=[self.INDEX]), [])
        self.assertEqual(self.plan(columns=()), [])

    def test_shared_values_leave_the_index_out_and_do_not_stop_startup(self):
        with self.assertLogs(sm._logger, "WARNING") as logs:
            self.assertEqual(self.plan(shared=2), [])
        self.assertIn(f"Not adding the unique index {self.INDEX}: 2 values of tin", logs.output[0])

    def test_the_app_names_the_organisation_tin(self):
        import inspect

        from openg2p_registry_participant_extension import app

        source = inspect.getsource(app.Initializer._migrate_extension_tables)
        self.assertLess(source.index('unique_active_on(G2PRegisterOrganisation.__tablename__, "tin")'),
                        source.index("await migrate(dbengine.get())"))


class _LockTimeout(Exception):
    sqlstate = "55P03"


def lock_timeout_error():
    return DBAPIError("ALTER TABLE x", {}, _LockTimeout("canceling statement due to lock timeout"))


class RetryTests(unittest.TestCase):
    def test_a_lock_timeout_is_recognised_and_other_errors_are_not(self):
        self.assertTrue(sm.is_lock_timeout(lock_timeout_error()))
        self.assertFalse(sm.is_lock_timeout(DBAPIError("x", {}, ValueError("duplicate key"))))

    def test_the_step_is_tried_again_and_then_succeeds(self):
        calls = []

        async def step():
            calls.append(1)
            if len(calls) < 3:
                raise lock_timeout_error()
            return "done"

        self.assertEqual(asyncio.run(sm.retry_on_lock_timeout(step, attempts=4, retry_seconds=0)), "done")
        self.assertEqual(len(calls), 3)

    def test_after_the_last_attempt_startup_fails_with_what_to_look_for(self):
        async def step():
            raise lock_timeout_error()

        with self.assertRaises(RuntimeError) as raised:
            asyncio.run(sm.retry_on_lock_timeout(step, attempts=2, retry_seconds=0))
        self.assertIn("idle in transaction", str(raised.exception))

    def test_another_database_error_is_not_retried(self):
        calls = []

        async def step():
            calls.append(1)
            raise DBAPIError("x", {}, ValueError("syntax error"))

        with self.assertRaises(DBAPIError):
            asyncio.run(sm.retry_on_lock_timeout(step, attempts=5, retry_seconds=0))
        self.assertEqual(len(calls), 1)


if __name__ == "__main__":
    unittest.main()
