"""Fayda ID (FAN) on the Staff form (DA-590): the form keeps digits only,
so a FAN typed or pasted the way the card prints it ("1234 5678 9012 3456",
or with dashes) is accepted, and the pattern still needs exactly 16 digits, as
the API does (validation_rules.FAYDA_FAN_PATTERN).

Reads the repository files only.
"""

import pathlib
import unittest

from test_staff_register import IDENTITY, widget

ROOT = pathlib.Path(__file__).resolve().parents[2]
META = ROOT / "participant-extension" / "src" / "openg2p_registry_participant_extension" / "meta_data"


class FaydaWidgetTests(unittest.TestCase):
    def check(self, config: dict) -> None:
        self.assertEqual(config["widget-data-validation"]["pattern"], "^[0-9]{16}$")
        self.assertEqual(config["widget-data-format"]["characterType"], "numeric")
        # 16 digits and three separators, so a pasted card number is not cut before the separators are dropped.
        self.assertGreaterEqual(config["widget-data-validation"]["maxLength"], 19)

    def test_no_overlay_changes_the_widget(self):
        for path in sorted((META / "zz-oan").glob("*.sql")):
            with self.subTest(path=path.name):
                self.assertNotIn("foundational_id", path.read_text())

    def test_the_staff_form_keeps_digits_only_and_needs_16(self):
        self.check(widget(IDENTITY, "foundational_id"))


if __name__ == "__main__":
    unittest.main()
