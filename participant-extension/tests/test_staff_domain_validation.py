"""Staff domain rules (G2PRegisterDomainServiceStaff): formats, the role and
language, the organisation, the woreda by role, the status, required fields,
and the record name.

Imports openg2p_registry_core, so it runs in the container, not on a bare host.
"""

import asyncio
import json
import unittest
from unittest import mock

from openg2p_registry_core.errors import G2PRegistryException
from openg2p_registry_participant_extension.register_domain.services import g2p_register_domain_service_staff as staff
from openg2p_registry_participant_extension.register_domain.services import required_fields
from openg2p_registry_participant_extension.register_domain.services.change_target import change_target

Service = staff.G2PRegisterDomainServiceStaff
REG = staff.STAFF_REGISTER_ID
ORG = "ORG-1234567890"


def field(name: str, label: str, required=True, **more) -> dict:
    return {"widget": "input", "widget-id": name, "widget-label": label, "widget-required": required,
            "widget-data-path": f"{REG}.{name}", **more}


GEO = field("staff_geo_hierarchy", "Region, zone and woreda", required=False, **{
    "widget": "geo-hierarchy",
    "widget-data-path": {"value": f"{REG}.geo_lowest_level_value_id", "hierarchy": f"{REG}.geo_code_hierarchy_json"},
    "oan-location-depth": {"field": f"{REG}.role", "levels": dict.fromkeys(staff.ROLES, "woreda"),
                           "default": "woreda", "optional": ["BANK_ADMIN", "BANK_HELPDESK"]},
})
SECTIONS = [
    ("Personal details", {"panels": [{"widgets": [field("first_name", "Name")]}]}, False),
    ("Organisation, role and woreda", {"panels": [{"widgets": [field("organisation_id", "Organisation ID"),
                                                               field("role", "Role"), GEO]}]}, False),
]


def chain(down_to: str) -> dict:
    levels = [("country", "country-ET", "Ethiopia"), ("region", "region-ET04", "Oromia"),
              ("zone", "zone-ET0403", "Ilu Aba Bora"), ("woreda", "woreda-ET040301", "Darimu"),
              ("kebele", "kebele-ET040301888007", "Meti Guda")]
    levels = levels[: [name for name, _, _ in levels].index(down_to) + 1]
    return {"lowest_level_value_id": levels[-1][1],
            "hierarchy": [{"level_mnemonic": n, "level_value_id": i, "level_value_mnemonic": m} for n, i, m in levels]}


def place(down_to: str) -> dict:
    value = chain(down_to)
    return {"geo_lowest_level_value_id": value["lowest_level_value_id"], "geo_code_hierarchy_json": json.dumps(value)}


def validate(record: dict, organisations=None, stored=None, target=None, entity_type="BANK") -> dict:
    """Run every check the service runs, on one record. `organisations` maps an ORG- ID to its status."""
    organisations = {ORG: "ACTIVE"} if organisations is None else organisations
    required_fields.set_sections_for_tests(REG, SECTIONS)
    token = change_target.set(target)
    try:
        # No database: nobody else holds the email or the phone number (test_contact_uniqueness has the rules).
        with mock.patch.object(staff, "organisation_status", mock.AsyncMock(side_effect=organisations.get)), \
                mock.patch.object(staff, "organisation_type", mock.AsyncMock(return_value=entity_type)), \
                mock.patch.object(staff, "stored_values", mock.AsyncMock(return_value=stored or {})), \
                mock.patch.object(staff.contact_uniqueness, "find_owner", mock.AsyncMock(return_value=(None, None))):
            asyncio.run(Service.validate_domain_attributes(Service.__new__(Service), [record]))
    finally:
        change_target.reset(token)
        required_fields.set_sections_for_tests(REG, None)
    return record


def refused(test: unittest.TestCase, record: dict, message: str, **kwargs) -> None:
    with test.assertRaises(G2PRegistryException) as ctx:
        validate(record, **kwargs)
    test.assertIn(message, str(getattr(ctx.exception, "message", None) or ctx.exception))


class FormatTests(unittest.TestCase):
    def test_values_are_cleaned(self):
        record = validate({"first_name": "  Abebe ", "mobile_number": "0911 22 33 44", "email": "A@Coop.ET",
                           "organisation_id": "org-1234567890", "role": "BANK_ADMIN", "language": "am"})
        self.assertEqual((record["first_name"], record["mobile_number"], record["email"]),
                         ("Abebe", "0911223344", "a@coop.et"))
        self.assertEqual(record["organisation_id"], ORG)

    def test_names_phone_and_email(self):
        refused(self, {"first_name": "Abebe1"}, "Name: use letters")
        refused(self, {"middle_name": "a" * 101}, "Father's name: use 100 characters or fewer")
        refused(self, {"mobile_number": "12345"}, "Phone number: enter an Ethiopian phone number")
        refused(self, {"email": "abebe@"}, "Email: enter a valid email address")

    def test_role_and_language_are_one_of_their_lists(self):
        refused(self, {"role": "SUPERVISOR"}, "Role: choose one of Bank Admin, Bank Agent, Bank Helpdesk.")
        refused(self, {"language": "fr"}, "Language: choose one of English, Amharic, Swahili, Oromo, Tigrinya.")
        for code in ("en", "am", "sw", "om", "ti"):
            validate({"language": code})


class OrganisationTests(unittest.TestCase):
    def test_an_active_organisation_passes(self):
        validate({"organisation_id": ORG})

    def test_the_id_must_be_org_and_ten_digits(self):
        refused(self, {"organisation_id": "COOP"}, "Organisation: enter the organisation's ID, ORG- and 10 digits.")

    def test_an_unknown_or_inactive_organisation_is_refused(self):
        refused(self, {"organisation_id": ORG}, f"Organisation: {ORG} is not in the Organisation register.", organisations={})
        refused(self, {"organisation_id": ORG}, f"Organisation: {ORG} is not Active.", organisations={ORG: "INACTIVE"})

    def test_a_first_bank_admin_linked_to_its_bank_needs_no_org_id_yet(self):
        # Entered with the bank in the Organisation form: the whole row, as the platform checks it before submitting.
        row = {"first_name": "Abebe", "organisation_id": None, "role": "BANK_ADMIN", "geo_lowest_level_value_id": None,
               "link_internal_record_id": "org-intake-row"}
        validate(dict(row), organisations={})
        refused(self, {**row, "link_internal_record_id": None}, "fill in Organisation ID", organisations={})

    def test_active_again_reads_the_linked_organisation(self):
        record = {"record_status": "ACTIVE"}
        stored = {"organisation_id": None, "link_internal_record_id": "org-1"}
        with mock.patch.object(staff, "linked_organisation_status", mock.AsyncMock(return_value="INACTIVE")):
            refused(self, dict(record), "Cannot make this staff member Active: their organisation is not Active.",
                    stored=stored, target="rec-1")
        with mock.patch.object(staff, "linked_organisation_status", mock.AsyncMock(return_value="ACTIVE")):
            validate(dict(record), stored=stored, target="rec-1")

    def test_a_registered_person_keeps_their_organisation(self):
        other = "ORG-0000000002"
        refused(self, {"organisation_id": other}, "a staff member stays with their organisation",
                organisations={ORG: "ACTIVE", other: "ACTIVE"}, stored={"organisation_id": ORG}, target="rec-1")
        validate({"organisation_id": ORG}, stored={"organisation_id": ORG}, target="rec-1")


class RoleOfABankTests(unittest.TestCase):
    MESSAGE = "is a role in a bank, and this organisation is not a bank."

    def test_a_bank_role_is_refused_in_another_type_of_organisation(self):
        for role, label in staff.ROLES.items():
            refused(self, {"organisation_id": ORG, "role": role}, f"Role: {label} {self.MESSAGE}", entity_type="TEST_OTHER")
            validate({"organisation_id": ORG, "role": role})

    def test_a_change_of_role_alone_reads_the_registered_organisation(self):
        change = {"stored": {"organisation_id": ORG, "role": "BANK_AGENT"}, "target": "rec-1"}
        refused(self, {"role": "BANK_HELPDESK"}, self.MESSAGE, entity_type="TEST_OTHER", **change)
        validate({"role": "BANK_HELPDESK"}, **change)

    def test_other_details_can_still_be_changed(self):
        validate({"first_name": "Abebe"}, stored={"organisation_id": ORG}, target="rec-1", entity_type="TEST_OTHER")


class WoredaTests(unittest.TestCase):
    def test_a_bank_agent_needs_a_woreda(self):
        # A save checks the fields it carries; the submit check asks for the ones left out.
        refused(self, {"organisation_id": ORG, "role": "BANK_AGENT", "geo_lowest_level_value_id": None},
                "Required: Organisation, role and woreda")
        for role in ("BANK_ADMIN", "BANK_HELPDESK"):
            validate({"organisation_id": ORG, "role": role, "geo_lowest_level_value_id": None})
        validate({"organisation_id": ORG, "role": "BANK_AGENT", **place("woreda")})

    def test_the_other_roles_may_leave_it_out(self):
        for role in ("BANK_ADMIN", "BANK_HELPDESK"):
            with self.subTest(role):
                validate({"organisation_id": ORG, "role": role, "first_name": "Abebe"})

    def test_a_kebele_is_cut_back_to_its_woreda_and_the_names_follow(self):
        record = validate({"role": "BANK_AGENT", **place("kebele")})
        self.assertEqual(record["geo_lowest_level_value_id"], "woreda-ET040301")
        self.assertEqual((record["woreda_name"], record["woreda_code"], record["kebele_name"]),
                         ("Darimu", "ET040301", None))

    def test_a_place_above_the_woreda_is_refused(self):
        refused(self, {"role": "BANK_AGENT", **place("zone")}, "Woreda: choose the Woreda")

    def test_a_change_to_bank_agent_must_bring_the_woreda(self):
        stored = {"role": "BANK_HELPDESK", "geo_lowest_level_value_id": None, "geo_code_hierarchy_json": None}
        refused(self, {"role": "BANK_AGENT"}, "Woreda: choose the Woreda. A Bank Agent needs one", stored=stored,
                target="rec-1")
        validate({"role": "BANK_AGENT", **place("woreda")}, stored=stored, target="rec-1")


class StatusTests(unittest.TestCase):
    def test_inactive_needs_a_reason(self):
        refused(self, {"record_status": "INACTIVE"}, "Reason: say why the staff member is made Inactive.")
        validate({"record_status": "INACTIVE", "record_status_reason": "Left the bank"})

    def test_active_again_needs_an_active_organisation(self):
        refused(self, {"record_status": "ACTIVE"},
                f"Cannot make this staff member Active: their organisation {ORG} is not Active.",
                organisations={ORG: "INACTIVE"}, stored={"organisation_id": ORG}, target="rec-1")
        validate({"record_status": "ACTIVE"}, stored={"organisation_id": ORG}, target="rec-1")

    def test_a_new_records_active_is_no_status_change(self):
        # A new record carries the column default ACTIVE; its organisation may still be waiting for approval.
        validate({"record_status": "ACTIVE", "link_internal_record_id": "org-intake-row"}, organisations={})


class ChangeRequestTests(unittest.TestCase):
    def test_a_change_request_carries_one_row_of_changes(self):
        token = change_target.set("rec-1")
        try:
            with self.assertRaises(G2PRegistryException):
                asyncio.run(Service.validate_domain_attributes(Service.__new__(Service), [
                    {"edit_action": "UPDATE", "branch": "A"}, {"edit_action": "UPDATE", "branch": "B"}]))
        finally:
            change_target.reset(token)


class NameTests(unittest.TestCase):
    PAYLOAD = {"first_name": "Abebe", "middle_name": "Kebede", "last_name": "Tesfaye", "functional_record_id": "PS-1234567890",
               "email": "abebe@coop.et", "organisation_id": ORG, "woreda_name": "Darimu"}

    def test_the_record_name_is_the_three_names(self):
        self.assertEqual(Service.construct_record_name(Service.__new__(Service), self.PAYLOAD), "Abebe Kebede Tesfaye")

    def test_search_text_finds_the_person_by_id_email_organisation_and_woreda(self):
        text = Service.construct_search_text(Service.__new__(Service), self.PAYLOAD)
        for value in self.PAYLOAD.values():
            self.assertIn(value, text)


class TablesTests(unittest.TestCase):
    def test_the_tables_hold_the_bank_staff_fields(self):
        from openg2p_registry_participant_extension.register_domain import models, schemas

        for model in (models.G2PRegisterStaff, models.G2PRegisterHistoryStaff, models.G2PIntakeFormStaff):
            with self.subTest(model.__name__):
                columns = set(model.__table__.columns.keys())
                self.assertLessEqual({"organisation_id", "role", "language", "email", "mobile_number",
                                      "woreda_code"}, columns)
                self.assertFalse({"department", "position", "reports_to", "joined_date", "branch"} & columns)
        self.assertLessEqual({"organisation_id", "role", "language"}, set(schemas.G2PRegisterSchemaStaff.model_fields))

    def test_a_staff_id_starts_with_ps(self):
        from openg2p_registry_participant_extension.register_domain.id_generator.g2p_id_generator_service import (
            G2PIdGeneratorService,
        )

        self.assertEqual(G2PIdGeneratorService.__new__(G2PIdGeneratorService).generate_prefix_suffix(None, "Staff").prefix, "PS-")


if __name__ == "__main__":
    unittest.main()
