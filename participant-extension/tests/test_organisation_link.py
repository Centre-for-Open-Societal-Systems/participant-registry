"""A first Bank Admin entered with the bank gets the bank's ORG- ID once it has one (organisation_link.py).

Imports the package only, so it runs on a bare host too.
"""

import inspect
import unittest
from unittest import mock

from openg2p_registry_participant_extension import organisation_link as link


class FillTests(unittest.TestCase):
    # Both orders of the two ID tasks run on a real database in ci/validation/check_seed_replay.py.
    def test_it_copies_only_an_org_id_and_never_replaces_one(self):
        sql = link.FILL_SQL
        self.assertIn('UPDATE "public"."g2p_register_staffs"', sql)
        self.assertIn('s."link_internal_record_id"::text = o."internal_record_id"::text', sql)
        self.assertIn("""(COALESCE(s."organisation_id", '') = '' OR s."organisation_id" LIKE 'TEMP-%')""", sql)
        self.assertIn("""o."functional_record_id" LIKE 'ORG-%'""", sql)
        self.assertIn('SET "organisation_id" = o."functional_record_id"', sql)

    def test_it_reports_how_many_it_filled(self):
        conn = mock.MagicMock()
        conn.execute.return_value.rowcount = 2
        engine = mock.MagicMock()
        engine.begin.return_value.__enter__.return_value = conn
        self.assertEqual(link.fill(engine), 2)
        self.assertEqual(str(conn.execute.call_args.args[0]), link.FILL_SQL)

    def test_a_failure_never_reaches_the_task(self):
        with mock.patch.dict("sys.modules", {"openg2p_registry_celery_worker.engine": None}):
            with self.assertLogs("organisation-link", "ERROR"):
                link.run_quietly()

    def test_it_runs_after_the_platforms_id_tasks(self):
        import openg2p_registry_participant_extension as package

        self.assertEqual(link.TRIGGER_TASKS, {"functional_id_allocation_worker", "functional_id_updation_worker"})
        self.assertIn("organisation_link.run_quietly()", inspect.getsource(package))


if __name__ == "__main__":
    unittest.main()
