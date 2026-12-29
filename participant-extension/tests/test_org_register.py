"""Organisation register: its configuration, and that the form and the rules say the same.

Reads the repository files only (no platform import), so it runs on a bare host.
The rules themselves are in test_org_domain_validation.py.
"""

import json
import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
SRC = ROOT / "participant-extension" / "src" / "openg2p_registry_participant_extension"
META = SRC / "meta_data"
SQL = (META / "zz-org" / "10_org_register.sql").read_text()
AWE = (SRC / "awe_meta_data" / "60_organisation_approval.sql").read_text()
SERVICE = (SRC / "register_domain" / "services" / "g2p_register_domain_service_organisation.py").read_text()
ORG = "8b3e4f0a-6c9d-4e5f-9f4b-0d7c3a9e5b10"
FORM = "8b3e4f0a-6c9d-4e5f-9f4b-0d7c3a9e5b11"

STAFF = "9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c10"
STAFF_SERVICE = (SRC / "register_domain" / "services" / "g2p_register_domain_service_staff.py").read_text()

# The JSON values of the file, in the order they are written: the three list schemas of the register, the five
# sections of the organisation, the Bank Admin and the staff sections (Staff register sections), then the labels.
BLOCKS = [json.loads(text) for text in re.findall(r"\$org\$(.*?)\$org\$", SQL, re.S)]
DEDUPLICATE, SEARCH_RESULT, FILTERS = BLOCKS[:3]
RECORD, IDENTITY, ADDRESS, CONTACT, DOCUMENTS, ADMIN, STAFF_LIST = BLOCKS[3:10]
LABELS = BLOCKS[10]


def walk(node):
    if isinstance(node, dict):
        yield node
        for value in node.values():
            yield from walk(value)
    elif isinstance(node, list):
        for value in node:
            yield from walk(value)


def widgets(section) -> list[dict]:
    return [node for node in walk(section) if "widget-id" in node]


def widget(section, widget_id: str) -> dict:
    return next(w for w in widgets(section) if w["widget-id"] == widget_id)


def service_constant(name: str, source: str = SERVICE):
    """A dict or a string constant of a service module, read from its source."""
    import ast

    for node in ast.parse(source).body:
        if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", None) == name:
            return ast.literal_eval(node.value)
    raise KeyError(name)


class FileTests(unittest.TestCase):
    def test_the_file_holds_three_list_schemas_seven_sections_and_the_labels(self):
        self.assertEqual(len(BLOCKS), 11)
        self.assertEqual([s["section-id"] for s in (RECORD, IDENTITY, ADDRESS, CONTACT, DOCUMENTS, ADMIN, STAFF_LIST)],
                         ["org_record", "org_identity", "org_address", "org_contact", "org_documents", "org_admin",
                          "org_staff"])

    def test_every_insert_can_run_again(self):
        self.assertEqual(SQL.count("INSERT INTO"), SQL.count("ON CONFLICT"))
        self.assertEqual(AWE.count("INSERT INTO"), AWE.count("ON CONFLICT"))


class RegisterTests(unittest.TestCase):
    def test_the_mnemonic_names_the_classes(self):
        # The platform finds the model, schema and domain service by name: G2PRegister<mnemonic>, ...
        self.assertIn(f"('{ORG}','Organisation','Organisation',", SQL)
        self.assertIn("class G2PRegisterDomainServiceOrganisation(", SERVICE)
        self.assertEqual(service_constant("ORGANISATION_REGISTER_ID"), ORG)

    def test_the_id_is_org_and_ten_digits_from_its_own_pool(self):
        service = (SRC / "register_domain" / "id_generator" / "g2p_id_generator_service.py").read_text()
        self.assertIn('if mnemonic == "organisation":\n            return IdAffix(prefix="ORG-", suffix="")', service)
        pools = (ROOT / "docker" / "local-dev" / "id-generator.yaml").read_text()
        self.assertRegex(pools, r"\n    organisation:\n      id_length: 10\n")
        values = (ROOT / "helm" / "openg2p-participant-registry" / "values.yaml").read_text()
        self.assertRegex(values, r"\n          organisation:\n            idLength: 10\n")

    def test_duplicates_are_found_by_tin(self):
        self.assertEqual(DEDUPLICATE, [{"field_name": "tin", "match_type": "exact", "weight": 1.0}])

    def test_the_list_shows_the_organisation_id_first(self):
        first = min(SEARCH_RESULT, key=lambda column: column["order"])
        self.assertEqual((first["field_name"], first["display_label"]), ("functional_record_id", "Organisation ID"))
        self.assertEqual(LABELS["functional_record_id_organisation"], "Organisation ID")


class FormAndRulesTests(unittest.TestCase):
    """The form and the domain service state the same rules."""

    REQUIRED = {"legal_name", "entity_type", "tin", "address_line_1", "org_geo_hierarchy", "postal_code",
                "email", "mobile_number", "gro_name", "gro_mobile", "ops_name", "ops_mobile"}

    def test_the_required_fields(self):
        required = {w["widget-id"] for s in (IDENTITY, ADDRESS, CONTACT, DOCUMENTS) for w in widgets(s)
                    if w.get("widget-required")}  # the Bank Admin section has its own test
        self.assertEqual(required, self.REQUIRED)

    def test_the_entity_types_are_the_services(self):
        types = service_constant("ENTITY_TYPES")
        options = {o["value"]: o["label"] for o in widget(IDENTITY, "entity_type")["widget-data-source"]["options"]}
        self.assertEqual(options, types)
        entity_filter = next(f for f in FILTERS if f["field_name"] == "entity_type")
        self.assertEqual({o["value"]: o["label"] for o in entity_filter["options_source"]}, types)
        self.assertEqual({f"{code}_organisation": label for code, label in types.items()},
                         {k: v for k, v in LABELS.items() if k.removesuffix("_organisation") in types})

    def test_the_tin_postal_code_and_text_limits(self):
        self.assertEqual(widget(IDENTITY, "tin")["widget-data-validation"]["pattern"], "^[0-9]{9,10}$")
        self.assertIn('re.compile(r"^[0-9]{9,10}$")', SERVICE)
        self.assertEqual(widget(ADDRESS, "postal_code")["widget-data-validation"]["pattern"], "^[0-9]{4,6}$")
        self.assertIn('re.compile(r"^[0-9]{4,6}$")', SERVICE)
        limit = service_constant("TEXT_MAX_LENGTH")
        for section, name in ((IDENTITY, "legal_name"), (IDENTITY, "brand_name"), (ADDRESS, "address_line_1"),
                              (CONTACT, "gro_name"), (CONTACT, "ops_name")):
            with self.subTest(name):
                self.assertEqual(widget(section, name)["widget-data-validation"]["maxLength"], limit)
        self.assertEqual(set(service_constant("TEXT_LABELS")),
                         {"legal_name", "brand_name", "gro_name", "ops_name", "address_line_1"})

    def test_the_phone_fields_have_the_services_pattern(self):
        for name in service_constant("PHONE_LABELS"):
            with self.subTest(name):
                self.assertEqual(widget(CONTACT, name)["widget-data-validation"]["pattern"], "^(\\+251|0)?[1-9][0-9]{8}$")

    def test_the_contact_labels_name_the_person(self):
        # The portal draws no title for side-by-side columns, so each label says whose it is.
        labels = {w["widget-id"]: w["widget-label"] for w in widgets(CONTACT)}
        self.assertEqual(labels["gro_name"], "Grievance officer's name")
        self.assertEqual(labels["gro_mobile"], "Grievance officer's phone number")
        self.assertEqual(labels["ops_name"], "Operations contact's name")
        self.assertEqual(labels["ops_mobile"], "Operations contact's phone number")
        self.assertEqual(widget(IDENTITY, "tin")["widget-label"], "TIN")

    def test_the_contact_groups_are_stacked(self):
        # Side by side, the three groups cut their labels short.
        self.assertEqual(CONTACT["panels"][0]["panel-orientation"], "vertical")

    def test_the_partner_id_is_below_the_header(self):
        # Beside the header it squeezed the header's labels.
        self.assertEqual(RECORD["panels"][0]["panel-orientation"], "vertical")

    def test_the_partner_id_is_read_only_on_the_record_page_and_not_on_the_intake_form(self):
        self.assertTrue(widget(RECORD, "partner_id")["widget-readonly"])
        intake = re.search(r'"g2p_intake_form_ui_tab_sections".*?ON CONFLICT', SQL, re.S).group(0)
        self.assertNotIn("org_record_section_00", intake)
        for section in (IDENTITY, ADDRESS, CONTACT, DOCUMENTS):
            self.assertNotIn("partner_id", [w["widget-id"] for w in widgets(section)])

    def test_the_kyc_document_is_a_document_of_the_record(self):
        kyc = widget(DOCUMENTS, "kyc_document")
        self.assertEqual((kyc["widget"], kyc["widget-data-path"]), ("file", f"{ORG}.documents.kyc_document"))


class BankAdminSectionTests(unittest.TestCase):
    """The organisation's first admin is entered with it, as a Staff register record."""

    def test_the_heading_names_no_type_of_organisation(self):
        self.assertIn('"section-title": "Organisation Admin"', SQL)
        self.assertNotIn('"section-title": "Bank', SQL)

    def test_the_section_saves_into_the_staff_register_and_is_on_the_intake_form(self):
        self.assertIn(f"('{ORG}','org_admin_section_05','{STAFF}',FALSE,'org_admin',", SQL)
        intake = re.search(r'"g2p_intake_form_ui_tab_sections".*?ON CONFLICT', SQL, re.S).group(0)
        self.assertIn("org_admin_section_05", intake)

    def test_its_fields_are_staff_columns_under_widget_ids_of_their_own(self):
        # The form keeps values by widget id: the organisation's email and phone widgets are "email" and
        # "mobile_number", which the admin's must not share.
        fields = {w["widget-id"]: w["widget-data-path"] for w in widgets(ADMIN)}
        self.assertTrue(all(i.startswith("admin_") for i in fields), fields)
        self.assertEqual(set(fields.values()), {f"{STAFF}.{f}" for f in (
            "first_name", "middle_name", "last_name", "gender", "language", "role", "email", "mobile_number")})
        others = {w["widget-id"] for s in (RECORD, IDENTITY, ADDRESS, CONTACT, DOCUMENTS) for w in widgets(s)}
        self.assertFalse(set(fields) & others)

    def test_the_admin_is_a_bank_admin_with_the_staff_registers_languages(self):
        role = widget(ADMIN, "admin_role")["widget-data-source"]["options"]
        self.assertEqual(role, [{"label": "Bank Admin", "value": "BANK_ADMIN"}])
        languages = {o["value"]: o["label"] for o in widget(ADMIN, "admin_language")["widget-data-source"]["options"]}
        self.assertEqual(languages, service_constant("LANGUAGES", STAFF_SERVICE))

    def test_the_required_admin_fields(self):
        required = {w["widget-id"] for w in widgets(ADMIN) if w.get("widget-required")}
        self.assertEqual(required, {"admin_first_name", "admin_middle_name", "admin_gender", "admin_language",
                                    "admin_role", "admin_email", "admin_mobile_number"})


class StaffTabTests(unittest.TestCase):
    """The Staff tab of the record page: the organisation's people, read-only."""

    TABLE = widget(STAFF_LIST, "organisation_staff")

    def test_the_tab_holds_only_the_staff_list_and_the_form_does_not(self):
        self.assertIn(f"('org_staff_tab','{ORG}','org_staff',1,'TRUE')", SQL)
        self.assertEqual(LABELS["org_staff"], "Staff")
        # Once as the section, once on the tab: not on the intake form.
        self.assertEqual(re.findall(r"^\('.*'org_staff_section_06'.*$", SQL, re.M),
                         [f"('{ORG}','org_staff_section_06','{STAFF}',FALSE,'org_staff',"
                          "'Staff of the organisation (Staff register records, read-only)',FALSE,0,TRUE,0,",
                          f"('org_tab_section_staff','{ORG}','org_staff_tab','org_staff_section_06',5)"])

    def test_the_table_lists_the_linked_staff_records(self):
        # A list section's rows are under "<register>.records".
        self.assertEqual(self.TABLE["widget-data-path"], f"{STAFF}.records")
        self.assertEqual([c["column-key"] for c in self.TABLE["widget-data-columns"]],
                         ["record_name", "functional_record_id", "record_status", "role", "email", "mobile_number",
                          "woreda_name"])

    def test_nothing_can_be_changed_in_it(self):
        self.assertTrue(self.TABLE["widget-readonly"])
        self.assertEqual(set(self.TABLE["widget-data-operations"].values()), {False})
        self.assertTrue(STAFF_LIST["section-hide-edit-button"])

    def test_the_roles_are_the_staff_registers(self):
        role = next(c for c in self.TABLE["widget-data-columns"] if c["column-key"] == "role")
        self.assertEqual({o["value"]: o["label"] for o in role["widget-data-source"]["options"]},
                         service_constant("ROLES", STAFF_SERVICE))


class ApprovalTests(unittest.TestCase):
    def test_registration_and_change_have_their_own_policies(self):
        self.assertIn(f"'REGISTER','{ORG}','','','registry.change_request','registry.change_request.org.validator-supervisor',NULL", SQL)
        self.assertIn(f"'INTAKE_FORM','{ORG}','{FORM}','','registry.intake_form','registry.intake_form.org.validator-supervisor'", SQL)
        for key in ("registry.intake_form.org.validator-supervisor", "registry.change_request.org.validator-supervisor"):
            self.assertIn(f"'{key}', 1, ", AWE)

    def test_the_awe_ids_are_the_registrys_own(self):
        # AWE is shared: another registry's ids would update its policies.
        ids = set(re.findall(r"'([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})'", AWE))
        self.assertTrue(ids)
        self.assertTrue(all(i.startswith("8b3e4f0a-") for i in ids), ids)


if __name__ == "__main__":
    unittest.main()
