"""Organisation domain rules (G2PRegisterDomainServiceOrganisation): formats, the
entity type, the TIN and its uniqueness, the status, required fields, the
partner ID, the address names and codes, and the record name.

Imports openg2p_registry_core, so it runs in the container, not on a bare host.
"""

import asyncio
import json
import unittest
from unittest import mock

from openg2p_registry_core.errors import G2PRegistryException
from openg2p_registry_participant_extension.register_domain.services import (
    g2p_register_domain_service_organisation as org,
)
from openg2p_registry_participant_extension.register_domain.services import required_fields
from openg2p_registry_participant_extension.register_domain.services.change_target import change_target

Service = org.G2PRegisterDomainServiceOrganisation
REG = org.ORGANISATION_REGISTER_ID


def field(name: str, label: str) -> dict:
    return {"widget": "input", "widget-id": name, "widget-label": label, "widget-required": True,
            "widget-data-path": f"{REG}.{name}"}


SECTIONS = [
    ("Organisation", {"panels": [{"widgets": [field("legal_name", "Legal name"), field("tin", "TIN")]}]}, False),
    ("Contacts", {"panels": [{"widgets": [field("email", "Work email")]}]}, False),
]

CHAIN = {
    "lowest_level_value_id": "kebele-ET040301888007",
    "hierarchy": [
        {"level_mnemonic": "country", "level_value_id": "country-ET", "level_value_mnemonic": "Ethiopia"},
        {"level_mnemonic": "region", "level_value_id": "region-ET04", "level_value_mnemonic": "Oromia"},
        {"level_mnemonic": "zone", "level_value_id": "zone-ET0403", "level_value_mnemonic": "Ilu Aba Bora"},
        {"level_mnemonic": "woreda", "level_value_id": "woreda-ET040301", "level_value_mnemonic": "Darimu"},
        {"level_mnemonic": "kebele", "level_value_id": "kebele-ET040301888007", "level_value_mnemonic": "Meti Guda"},
    ],
}


def validate(record: dict, owner=(None, None), stored=None, sections=SECTIONS, target=None) -> tuple[dict, mock.AsyncMock]:
    """Run every check the service runs, on one record. `owner` is who holds the TIN already; `target` is the
    record a change request is for."""
    required_fields.set_sections_for_tests(REG, sections)
    lookup = mock.AsyncMock(return_value=owner)
    token = change_target.set(target)
    try:
        with mock.patch.object(org, "find_tin_owner", lookup), mock.patch.object(
            org, "stored_values", mock.AsyncMock(return_value=stored or {})
        ):
            asyncio.run(Service.validate_domain_attributes(Service.__new__(Service), [record]))
    finally:
        change_target.reset(token)
        required_fields.set_sections_for_tests(REG, None)
    return record, lookup


def refused(test: unittest.TestCase, record: dict, message: str, **kwargs) -> None:
    with test.assertRaises(G2PRegistryException) as ctx:
        validate(record, **kwargs)
    test.assertIn(message, str(getattr(ctx.exception, "message", None) or ctx.exception))


class FormatTests(unittest.TestCase):
    def test_values_are_cleaned(self):
        record, _ = validate({
            "legal_name": "  Cooperative Bank of Oromia ", "tin": " 0012345678 ", "email": "Info@CoopBank.ET",
            "mobile_number": "0911 22 33 44", "gro_mobile": "+251 911-223-345", "postal_code": " 1000 ",
            "entity_type": "BANK", "website": "https://coopbankoromia.com.et",
        })
        self.assertEqual(record["legal_name"], "Cooperative Bank of Oromia")
        self.assertEqual(record["tin"], "0012345678")
        self.assertEqual(record["email"], "info@coopbank.et")
        self.assertEqual(record["mobile_number"], "0911223344")
        self.assertEqual(record["gro_mobile"], "+251911223345")
        self.assertEqual(record["postal_code"], "1000")

    def test_a_blank_optional_value_is_stored_as_empty(self):
        record, _ = validate({"brand_name": "  ", "website": ""})
        self.assertIsNone(record["brand_name"])
        self.assertIsNone(record["website"])

    def test_the_tin_is_9_or_10_digits_and_nothing_else(self):
        for good in ("123456789", "1234567890"):
            with self.subTest(good=good):
                self.assertEqual(validate({"tin": good})[0]["tin"], good)
        for bad in ("12345678", "12345678901", "1234-56789", "12345 6789", "ABCDEFGHIJ", "١٢٣٤٥٦٧٨٩"):
            with self.subTest(bad=bad):
                refused(self, {"tin": bad}, "TIN: enter 9 or 10 digits")

    def test_the_entity_type_is_one_of_the_list(self):
        for code in org.ENTITY_TYPES:
            with self.subTest(code=code):
                self.assertEqual(validate({"entity_type": code})[0]["entity_type"], code)
        refused(self, {"entity_type": "Microfinance Institution"}, "Entity type: choose one of")

    def test_texts_are_one_line_of_at_most_140(self):
        validate({"legal_name": "a" * 140})
        refused(self, {"legal_name": "a" * 141}, "Legal name: use 140 characters or fewer (this one has 141).")
        refused(self, {"address_line_1": "Bole\nAddis Ababa"}, "Street address: write it on one line")

    def test_postal_code_website_email_and_phones(self):
        refused(self, {"postal_code": "123"}, "Postal code: enter 4 to 6 digits.")
        refused(self, {"postal_code": "1234567"}, "Postal code: enter 4 to 6 digits.")
        refused(self, {"website": "not a site"}, "Website: enter a web address")
        refused(self, {"email": "info@"}, "Email: enter a valid email address")
        for field_name, label in org.PHONE_LABELS.items():
            with self.subTest(field_name):
                refused(self, {field_name: "12345"}, f"{label}: enter an Ethiopian phone number")


class PartnerIdTests(unittest.TestCase):
    def test_a_save_never_sets_or_changes_the_partner_id(self):
        record, _ = validate({"legal_name": "Coop", "partner_id": "PARTNER_SOMEONE_ELSE"})
        self.assertNotIn("partner_id", record)


class StatusTests(unittest.TestCase):
    def test_active_and_inactive_with_a_reason(self):
        validate({"record_status": "ACTIVE"})
        validate({"record_status": "INACTIVE", "record_status_reason": "MOU ended"})

    def test_inactive_needs_a_reason_of_at_most_200(self):
        refused(self, {"record_status": "INACTIVE"}, "Reason: say why the organisation is made Inactive.")
        refused(self, {"record_status": "INACTIVE", "record_status_reason": "a" * 201}, "Reason: use 200 characters")

    def test_another_status_is_refused(self):
        refused(self, {"record_status": "ARCHIVED"}, "Status: choose Active or Inactive.")

    def test_active_again_is_refused_while_another_organisation_holds_the_tin(self):
        refused(self, {"record_status": "ACTIVE"},
                "Cannot make this organisation Active: its TIN is now registered as ORG-1234567890.",
                owner=("ORG-1234567890", None), stored={"tin": "1234567890"}, target="rec-1")

    def test_a_new_records_active_is_no_status_change(self):
        _, lookup = validate({"record_status": "ACTIVE"}, owner=("ORG-1234567890", None), stored={"tin": "1234567890"})
        lookup.assert_not_awaited()

    def test_inactive_is_refused_while_the_organisation_has_active_staff(self):
        record = {"record_status": "INACTIVE", "record_status_reason": "MOU ended"}
        with mock.patch.object(org, "active_staff_count", mock.AsyncMock(return_value=3)):
            refused(self, dict(record), "Cannot make this organisation Inactive: 3 of its staff are still Active.",
                    target="rec-1")
        with mock.patch.object(org, "active_staff_count", mock.AsyncMock(return_value=0)) as count:
            validate(dict(record), target="rec-1")
        count.assert_awaited_once_with("rec-1")

    def test_active_again_with_a_free_tin_passes(self):
        validate({"record_status": "ACTIVE"}, stored={"tin": "1234567890"}, target="rec-1")


class TinUniquenessTests(unittest.TestCase):
    def test_a_free_tin_passes_and_the_record_itself_is_left_out(self):
        _, lookup = validate({"internal_record_id": "rec-1", "tin": "1234567890"})
        lookup.assert_awaited_once_with("1234567890", "rec-1")

    def test_a_tin_of_an_active_organisation_is_refused(self):
        refused(self, {"tin": "1234567890"}, "This TIN is already registered as ORG-1234567890.",
                owner=("ORG-1234567890", None))

    def test_a_tin_of_a_submission_waiting_for_approval_is_refused(self):
        refused(self, {"tin": "1234567890"}, "This TIN is already in submission REF-1, which is waiting for a decision.",
                owner=(None, "REF-1"))

    def test_a_record_without_a_tin_skips_the_lookup(self):
        _, lookup = validate({"legal_name": "Coop"})
        lookup.assert_not_awaited()

    def test_the_queries_read_the_organisation_tables_and_only_live_holders(self):
        self.assertIn('"g2p_register_organisations"', org._TIN_REGISTERED_SQL)
        self.assertIn("\"record_status\" = 'ACTIVE'", org._TIN_REGISTERED_SQL)
        self.assertIn('"internal_record_id"::text <> :own', org._TIN_REGISTERED_SQL)
        self.assertIn('"g2p_intake_form_organisations"', org._TIN_SUBMISSION_SQL)
        self.assertIn("s.approval_status = 'PENDING'", org._TIN_SUBMISSION_SQL)


class RequiredTests(unittest.TestCase):
    def test_a_required_field_sent_empty_from_the_form_is_refused(self):
        refused(self, {"legal_name": " "}, "Required: Organisation: fill in Legal name")

    def test_a_record_from_another_source_is_not_asked(self):
        validate({"legal_name": "", "source": "CSV_IMPORT"})


class LocationTests(unittest.TestCase):
    def test_the_names_and_codes_follow_the_address(self):
        record, _ = validate({"geo_lowest_level_value_id": CHAIN["lowest_level_value_id"],
                              "geo_code_hierarchy_json": json.dumps(CHAIN)})
        self.assertEqual((record["region_name"], record["woreda_name"], record["kebele_name"]),
                         ("Oromia", "Darimu", "Meti Guda"))
        self.assertEqual((record["region_code"], record["woreda_code"]), ("ET04", "ET040301"))

    def test_an_emptied_address_empties_them(self):
        record, _ = validate({"geo_lowest_level_value_id": None})
        self.assertTrue(all(record[name] is None for name in org.FLAT_GEO_COLUMNS))


class NameTests(unittest.TestCase):
    PAYLOAD = {"legal_name": "Cooperative Bank of Oromia", "brand_name": "Coopbank", "tin": "1234567890",
               "functional_record_id": "ORG-1234567890", "region_name": "Oromia"}

    def test_the_record_name_is_the_legal_name(self):
        self.assertEqual(Service.construct_record_name(Service.__new__(Service), self.PAYLOAD), "Cooperative Bank of Oromia")

    def test_search_text_finds_it_by_id_names_and_tin(self):
        text = Service.construct_search_text(Service.__new__(Service), self.PAYLOAD)
        for value in self.PAYLOAD.values():
            self.assertIn(value, text)


class TablesTests(unittest.TestCase):
    def test_the_register_has_three_tables_of_its_own_and_no_person_columns(self):
        from openg2p_registry_participant_extension.register_domain import models

        for model, table in ((models.G2PRegisterOrganisation, "g2p_register_organisations"),
                             (models.G2PRegisterHistoryOrganisation, "g2p_register_history_organisations"),
                             (models.G2PIntakeFormOrganisation, "g2p_intake_form_organisations")):
            with self.subTest(table):
                self.assertEqual(model.__tablename__, table)
                columns = set(model.__table__.columns.keys())
                self.assertLessEqual({"legal_name", "tin", "entity_type", "partner_id", "postal_code",
                                      "address_line_1", "gro_name", "ops_mobile", "region_code"}, columns)
                self.assertFalse({"foundational_id", "first_name", "gender"} & columns)

    def test_the_api_schemas_carry_the_address(self):
        from openg2p_registry_participant_extension.register_domain import schemas

        for schema in (schemas.G2PRegisterSchemaOrganisation, schemas.G2PIntakeFormSchemaOrganisation):
            with self.subTest(schema.__name__):
                self.assertLessEqual({"address_line_1", "postal_code", "tin", "partner_id"}, set(schema.model_fields))


class OrganisationIdTests(unittest.TestCase):
    def test_an_organisation_id_starts_with_org(self):
        from openg2p_registry_participant_extension.register_domain.id_generator.g2p_id_generator_service import (
            G2PIdGeneratorService,
        )

        service = G2PIdGeneratorService.__new__(G2PIdGeneratorService)
        self.assertEqual(service.generate_prefix_suffix(None, "Organisation").prefix, "ORG-")


if __name__ == "__main__":
    unittest.main()
