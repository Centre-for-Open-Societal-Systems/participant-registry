"""Shared derivations for Organisation and Staff (services/derivations.py):
phone clean-up, staff kebele-to-woreda cut, and Master Data location lookup
in both validate_domain_attributes and pre_approve.

Imports openg2p_registry_core, so it runs in the container, not on a bare host.
"""

import asyncio
import json
import unittest
from unittest import mock

from openg2p_registry_participant_extension import contact_uniqueness
from openg2p_registry_participant_extension.register_domain.services import derivations, required_fields
from openg2p_registry_participant_extension.register_domain.services.g2p_register_domain_service_organisation import (
    G2PRegisterDomainServiceOrganisation,
)
from openg2p_registry_participant_extension.register_domain.services.g2p_register_domain_service_staff import (
    STAFF_REGISTER_ID,
    G2PRegisterDomainServiceStaff,
)

KEBELE_CHAIN = {
    "lowest_level_value_id": "kebele-ET040301888007",
    "hierarchy": [
        {"level_mnemonic": "region", "level_value_id": "region-ET04", "level_value_name": "Oromia"},
        {"level_mnemonic": "zone", "level_value_id": "zone-ET0403", "level_value_name": "Ilu Aba Bora"},
        {"level_mnemonic": "woreda", "level_value_id": "woreda-ET040301", "level_value_name": "Darimu"},
        {"level_mnemonic": "kebele", "level_value_id": "kebele-ET040301888007", "level_value_name": "Meti Guda"},
    ],
}

WOREDA_CHAIN = {
    "lowest_level_value_id": "woreda-ET010101",
    "hierarchy": [
        {"level_mnemonic": "region", "level_value_id": "region-ET01", "level_value_name": "Tigray"},
        {"level_mnemonic": "zone", "level_value_id": "zone-ET0101", "level_value_name": "North Western"},
        {"level_mnemonic": "woreda", "level_value_id": "woreda-ET010101", "level_value_name": "Tahtay Adiyabo"},
    ],
}

STAFF_GEO_SECTIONS = [
    ("Organisation, role and woreda", {"panels": [{"widgets": [{
        "widget": "geo-hierarchy",
        "widget-id": "staff_geo_hierarchy",
        "widget-label": "Region, zone and woreda",
        "widget-required": False,
        "widget-data-path": {
            "value": f"{STAFF_REGISTER_ID}.geo_lowest_level_value_id",
            "hierarchy": f"{STAFF_REGISTER_ID}.geo_code_hierarchy_json",
        },
        "oan-location-depth": {
            "field": f"{STAFF_REGISTER_ID}.role",
            "levels": {"BANK_ADMIN": "woreda", "BANK_AGENT": "woreda", "BANK_HELPDESK": "woreda"},
            "default": "woreda",
            "optional": ["BANK_ADMIN", "BANK_HELPDESK"],
        },
    }]}]}, False),
]


def _run_pre_approve(service, row, geo_client=None):
    payload = mock.Mock(change_payload=[row])
    session = mock.Mock(get=mock.AsyncMock(return_value=payload), execute=mock.AsyncMock())
    change_request = mock.Mock(change_request_id="CR-1", internal_record_id="rec-1")
    client = geo_client if geo_client is not None else mock.Mock(get_geo_hierarchy=mock.AsyncMock(return_value=None))
    with mock.patch.object(service.__mro__[1], "pre_approve", new=mock.AsyncMock()), \
            mock.patch.object(derivations, "_geo_client", return_value=client), \
            mock.patch.object(contact_uniqueness, "taken_by_change_request", new=mock.AsyncMock(return_value=None)), \
            mock.patch("sqlalchemy.orm.attributes.flag_modified") as flagged:
        asyncio.run(service.__new__(service).pre_approve(change_request, session))
    return payload.change_payload[0], flagged


class DerivationsTests(unittest.TestCase):
    def test_phone_cleanup_runs_on_pre_approve(self):
        for service, field in (
            (G2PRegisterDomainServiceOrganisation, "mobile_number"),
            (G2PRegisterDomainServiceOrganisation, "gro_mobile"),
            (G2PRegisterDomainServiceOrganisation, "ops_mobile"),
            (G2PRegisterDomainServiceStaff, "mobile_number"),
        ):
            with self.subTest(service=service.__name__, field=field):
                row, flagged = _run_pre_approve(service, {"edit_action": "UPDATE", field: "0911 234-567"})
                self.assertEqual(row[field], "0911234567")
                flagged.assert_called_once()

    def test_staff_kebele_is_cut_back_to_woreda_before_names(self):
        required_fields.set_sections_for_tests(STAFF_REGISTER_ID, STAFF_GEO_SECTIONS)
        try:
            row, flagged = _run_pre_approve(
                G2PRegisterDomainServiceStaff,
                {
                    "edit_action": "UPDATE",
                    "role": "BANK_AGENT",
                    "geo_lowest_level_value_id": "kebele-ET040301888007",
                    "geo_code_hierarchy_json": KEBELE_CHAIN,
                },
            )
        finally:
            required_fields.set_sections_for_tests(STAFF_REGISTER_ID, None)
        self.assertEqual(row["geo_lowest_level_value_id"], "woreda-ET040301")
        self.assertEqual((row["region_name"], row["zone_name"], row["woreda_name"]), ("Oromia", "Ilu Aba Bora", "Darimu"))
        self.assertEqual((row["region_code"], row["zone_code"], row["woreda_code"]), ("ET04", "ET0403", "ET040301"))
        self.assertIsNone(row["kebele_name"])
        self.assertIsNone(row["kebele_code"])
        flagged.assert_called_once()

    def test_master_data_lookup_populates_chain_when_only_id_is_sent(self):
        client = mock.Mock(get_geo_hierarchy=mock.AsyncMock(return_value=WOREDA_CHAIN))
        for service in (G2PRegisterDomainServiceOrganisation, G2PRegisterDomainServiceStaff):
            with self.subTest(service.__name__):
                row, flagged = _run_pre_approve(
                    service,
                    {"edit_action": "UPDATE", "geo_lowest_level_value_id": "woreda-ET010101"},
                    geo_client=client,
                )
                self.assertEqual(row["geo_code_hierarchy_json"], WOREDA_CHAIN)
                self.assertEqual((row["region_name"], row["zone_name"], row["woreda_name"]),
                                 ("Tigray", "North Western", "Tahtay Adiyabo"))
                self.assertEqual((row["region_code"], row["zone_code"], row["woreda_code"]),
                                 ("ET01", "ET0101", "ET010101"))
                flagged.assert_called_once()

    def test_master_data_failure_keeps_sent_chain(self):
        client = mock.Mock(get_geo_hierarchy=mock.AsyncMock(side_effect=RuntimeError("master data unavailable")))
        sent = json.dumps(WOREDA_CHAIN)
        row, flagged = _run_pre_approve(
            G2PRegisterDomainServiceOrganisation,
            {
                "edit_action": "UPDATE",
                "geo_lowest_level_value_id": "woreda-ET010101",
                "geo_code_hierarchy_json": sent,
            },
            geo_client=client,
        )
        self.assertEqual(row["geo_code_hierarchy_json"], sent)
        self.assertEqual(row["woreda_name"], "Tahtay Adiyabo")
        self.assertEqual(row["woreda_code"], "ET010101")
        flagged.assert_called_once()


if __name__ == "__main__":
    unittest.main()
