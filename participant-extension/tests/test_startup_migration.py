"""The startup schema steps take no table lock when nothing is missing, and
never wait on one without limit."""

import asyncio
import unittest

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
