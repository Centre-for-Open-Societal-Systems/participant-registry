"""The salutation and the gender match (DA-593): Mr with Male; Mrs, Ms and
Miss with Female; Dr or no salutation with any gender. On a save and a change
request (which may carry only one of the two) of a staff member.

Imports openg2p_registry_core, so it runs in the container.
"""

import asyncio
import unittest
from unittest import mock

from openg2p_registry_core.errors import G2PRegistryException
from openg2p_registry_participant_extension.register_domain.services import g2p_register_domain_service_staff as staff
from openg2p_registry_participant_extension.register_domain.services import salutation_gender as sg

RULE = {"MR": ["Male"], "MRS": ["Female"], "MS": ["Female"], "MISS": ["Female"], "DR": []}
SECTIONS = [("Personal details", {"panels": [{"widgets": [
    {"widget": "select", "widget-id": "prefix", "widget-data-path": "reg.prefix", sg.KEY: RULE},
    {"widget": "select", "widget-id": "gender", "widget-data-path": "reg.gender"},
]}]}, False)]


def refused(prefix, gender) -> str:
    message = sg.problem(prefix, gender, RULE)
    assert message, (prefix, gender)
    return message


class RuleTests(unittest.TestCase):
    def test_matching_pairs_pass(self):
        for prefix, gender in (("MR", "MALE"), ("MRS", "FEMALE"), ("MS", "FEMALE"), ("MISS", "FEMALE"),
                               ("DR", "MALE"), ("DR", "FEMALE"), ("DR", "OTHER"), ("DR", "UNKNOWN"),
                               (None, "OTHER"), ("", "FEMALE"), ("MR", None), ("MR", "")):
            with self.subTest(prefix=prefix, gender=gender):
                self.assertIsNone(sg.problem(prefix, gender, RULE))

    def test_mr_with_female_is_refused_with_what_to_choose(self):
        self.assertEqual(
            refused("MR", "FEMALE"),
            "Salutation: Mr is used with gender Male, and the gender is Female. "
            "Choose Mrs, Ms, Miss or Dr as the salutation, or correct the gender.",
        )

    def test_ms_miss_and_mrs_with_male_are_refused(self):
        for prefix in ("MS", "MISS", "MRS"):
            with self.subTest(prefix=prefix):
                self.assertIn("Choose Mr or Dr as the salutation, or correct the gender.", refused(prefix, "MALE"))

    def test_a_gender_other_than_male_or_female_takes_dr_or_none(self):
        for prefix in ("MR", "MS", "MISS", "MRS"):
            for gender in ("OTHER", "UNKNOWN", "TRANSGENDER"):
                with self.subTest(prefix=prefix, gender=gender):
                    self.assertIn("choose Dr as the salutation or leave it empty.", refused(prefix, gender))
        self.assertEqual(
            refused("MR", "OTHER"),
            "Salutation: Mr is used with gender Male. With gender Other, choose Dr as the salutation or leave it empty.",
        )

    def test_codes_are_compared_without_regard_to_case(self):
        self.assertIsNone(sg.problem("Mr", "Male", RULE))
        self.assertIsNone(sg.problem("mr", " male ", RULE))
        self.assertIn("gender is Female", refused("MR", "Female"))

    def test_a_salutation_the_rule_does_not_list_goes_with_any_gender(self):
        self.assertIsNone(sg.problem("PROF", "FEMALE", RULE))

    def test_without_the_key_there_is_no_rule(self):
        self.assertEqual(sg.find_rule([("Personal", {"panels": []}, False)]), {})
        self.assertEqual(sg.find_rule(SECTIONS), RULE)


class StaffTests(unittest.TestCase):
    def test_staff_refuses_a_mismatch_and_reads_the_stored_record(self):
        read = mock.AsyncMock(return_value={"prefix": "MR", "gender": "MALE"})
        with mock.patch.object(staff, "stored_values", read):
            with self.assertRaises(G2PRegistryException):
                asyncio.run(staff.G2PRegisterDomainServiceStaff._validate_salutation_and_gender(
                    {"internal_record_id": "s1", "gender": "FEMALE"}, SECTIONS))
            read.assert_awaited_once_with("s1", ["prefix", "gender"])
            asyncio.run(staff.G2PRegisterDomainServiceStaff._validate_salutation_and_gender(
                {"internal_record_id": "s1", "gender": "MALE", "prefix": "DR"}, SECTIONS))

    def test_the_staff_form_states_the_same_rule(self):
        from test_staff_register import IDENTITY, widget

        self.assertEqual(widget(IDENTITY, "prefix")[sg.KEY], RULE)


if __name__ == "__main__":
    unittest.main()
