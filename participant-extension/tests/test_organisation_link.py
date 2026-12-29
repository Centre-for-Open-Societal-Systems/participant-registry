"""A staff record holds both its organisation's ORG- ID and the link to it (organisation_link.py).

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

    def test_it_links_by_the_org_id_and_never_replaces_a_link(self):
        sql = link.LINK_SQL
        self.assertIn('SET "link_internal_record_id" = o."internal_record_id"', sql)
        self.assertIn('s."organisation_id" = o."functional_record_id"', sql)
        self.assertIn("""COALESCE(s."link_internal_record_id", '') = ''""", sql)
        self.assertIn("""o."functional_record_id" LIKE 'ORG-%'""", sql)

    def test_it_reports_how_many_it_filled(self):
        conn = mock.MagicMock()
        conn.execute.side_effect = [mock.Mock(rowcount=2), mock.Mock(rowcount=3)]
        engine = mock.MagicMock()
        engine.begin.return_value.__enter__.return_value = conn
        self.assertEqual(link.fill(engine), (2, 3))
        self.assertEqual([str(call.args[0]) for call in conn.execute.call_args_list], [link.FILL_SQL, link.LINK_SQL])

    def test_a_failure_never_reaches_the_task(self):
        with mock.patch.dict("sys.modules", {"openg2p_registry_celery_worker.engine": None}):
            with self.assertLogs("organisation-link", "ERROR"):
                link.run_quietly()

    def test_it_runs_after_the_platforms_id_tasks(self):
        import openg2p_registry_participant_extension as package

        self.assertEqual(link.TRIGGER_TASKS, {"functional_id_allocation_worker", "functional_id_updation_worker"})
        source = inspect.getsource(package)
        after_task, at_start = source.split("def _retry_timers")
        self.assertIn("organisation_link.run_quietly()", after_task)
        # And when the worker starts, for the staff registered before the link was filled in.
        self.assertIn("organisation_link.run_quietly()", at_start)


if __name__ == "__main__":
    unittest.main()
