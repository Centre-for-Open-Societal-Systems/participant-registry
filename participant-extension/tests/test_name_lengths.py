"""Names take up to 100 characters, on the form and in the API: the three
names of a staff member (DA-599).

Imports openg2p_registry_core, so it runs in the container.
"""

import unittest

from openg2p_registry_core.errors import G2PRegistryException
from openg2p_registry_participant_extension.register_domain.services import g2p_register_domain_service_staff as staff
from openg2p_registry_participant_extension.register_domain.services.validation_rules import NAME_MAX_LENGTH

NAMES = ("first_name", "middle_name", "last_name")


def message(error) -> str:
    return str(getattr(error, "message", None) or error)


class LimitTests(unittest.TestCase):
    def test_the_limit_is_100(self):
        self.assertEqual(NAME_MAX_LENGTH, 100)
        self.assertEqual(staff.NAME_MAX_LENGTH, 100)


class StaffNameTests(unittest.TestCase):
    def test_101_is_refused_and_100_accepted(self):
        record = {"first_name": "a" * 100}
        staff.G2PRegisterDomainServiceStaff._validate_names(record)
        with self.assertRaises(G2PRegistryException) as ctx:
            staff.G2PRegisterDomainServiceStaff._validate_names({"last_name": "a" * 101})
        self.assertEqual(message(ctx.exception), "Grandfather's name: use 100 characters or fewer (this one has 101).")

    def test_the_form_states_the_same_limit(self):
        from test_staff_register import IDENTITY, widget

        for field in NAMES:
            with self.subTest(field=field):
                self.assertEqual(widget(IDENTITY, field)["widget-data-validation"]["maxLength"], staff.NAME_MAX_LENGTH)


if __name__ == "__main__":
    unittest.main()
