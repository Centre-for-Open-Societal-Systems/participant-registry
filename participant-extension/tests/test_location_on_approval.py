"""A change of address applied by a change request carries its names and codes."""

import asyncio
import unittest
from unittest import mock

from openg2p_registry_participant_extension.register_domain.services.g2p_register_domain_service_organisation import (
    G2PRegisterDomainServiceOrganisation,
)
from openg2p_registry_participant_extension.register_domain.services.g2p_register_domain_service_staff import (
    G2PRegisterDomainServiceStaff,
)

SERVICES = (G2PRegisterDomainServiceOrganisation, G2PRegisterDomainServiceStaff)
WOREDA = {
    "geo_lowest_level_value_id": "woreda-ET010101",
    "geo_code_hierarchy_json": {
        "lowest_level_value_id": "woreda-ET010101",
        "hierarchy": [
            {"level_mnemonic": "region", "level_value_id": "region-ET01", "level_value_name": "Tigray"},
            {"level_mnemonic": "zone", "level_value_id": "zone-ET0101", "level_value_name": "North Western"},
            {"level_mnemonic": "woreda", "level_value_id": "woreda-ET010101", "level_value_name": "Tahtay Adiyabo"},
        ],
    },
}


class LocationOnApprovalTests(unittest.TestCase):
    def stored_after_pre_approve(self, service, row):
        payload = mock.Mock(change_payload=[row])
        session = mock.Mock(get=mock.AsyncMock(return_value=payload), execute=mock.AsyncMock())
        change_request = mock.Mock(change_request_id="CR-1", internal_record_id="rec-1")
        with mock.patch.object(service.__mro__[1], "pre_approve", new=mock.AsyncMock()), \
                mock.patch("sqlalchemy.orm.attributes.flag_modified") as flagged:
            asyncio.run(service.__new__(service).pre_approve(change_request, session))
        return payload.change_payload[0], flagged

    def test_the_names_and_codes_follow_the_new_address(self):
        for service in SERVICES:
            with self.subTest(service.__name__):
                row, flagged = self.stored_after_pre_approve(service, {"edit_action": "UPDATE", **WOREDA})
                self.assertEqual((row["region_name"], row["zone_name"], row["woreda_name"]),
                                 ("Tigray", "North Western", "Tahtay Adiyabo"))
                self.assertEqual((row["region_code"], row["zone_code"], row["woreda_code"]),
                                 ("ET01", "ET0101", "ET010101"))
                self.assertIsNone(row["kebele_name"])
                flagged.assert_called_once()

    def test_an_emptied_address_empties_them(self):
        for service in SERVICES:
            with self.subTest(service.__name__):
                row, _ = self.stored_after_pre_approve(
                    service, {"edit_action": "UPDATE", "geo_lowest_level_value_id": None})
                self.assertIsNone(row["woreda_name"])
                self.assertIsNone(row["woreda_code"])

    def test_a_change_of_other_fields_leaves_them_alone(self):
        for service in SERVICES:
            with self.subTest(service.__name__):
                row, flagged = self.stored_after_pre_approve(service, {"edit_action": "UPDATE", "brand_name": "X"})
                self.assertNotIn("woreda_name", row)
                flagged.assert_not_called()


if __name__ == "__main__":
    unittest.main()
