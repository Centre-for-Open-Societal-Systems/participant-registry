"""Staff register: its configuration, and that the form and the rules say the same.

Reads the repository files only (no platform import), so it runs on a bare host.
The rules themselves are in test_staff_domain_validation.py.
"""

import ast
import json
import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
SRC = ROOT / "participant-extension" / "src" / "openg2p_registry_participant_extension"
META = SRC / "meta_data"
SQL = (META / "zz-staff" / "10_staff_register.sql").read_text()
AWE = (SRC / "awe_meta_data" / "70_staff_approval.sql").read_text()
SERVICE = (SRC / "register_domain" / "services" / "g2p_register_domain_service_staff.py").read_text()
STAFF = "9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c10"
FORM = "9c4f5a1b-7d0e-4f6a-8b5c-1e8d4b0f6c11"

# The JSON values of the file, in the order they are written: the three list schemas of the register, the four
# sections, then the labels.
BLOCKS = [json.loads(text) for text in re.findall(r"\$staff\$(.*?)\$staff\$", SQL, re.S)]
DEDUPLICATE, SEARCH_RESULT, FILTERS = BLOCKS[:3]
RECORD, IDENTITY, CONTACT, BANK = BLOCKS[3:7]
LABELS = BLOCKS[7]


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


def service_constant(name: str):
    for node in ast.parse(SERVICE).body:
        if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", None) == name:
            return ast.literal_eval(node.value)
    raise KeyError(name)


class FileTests(unittest.TestCase):
    def test_the_file_holds_three_list_schemas_four_sections_and_the_labels(self):
        self.assertEqual(len(BLOCKS), 8)
        self.assertEqual([s["section-id"] for s in (RECORD, IDENTITY, CONTACT, BANK)],
                         ["staff_record", "staff_identity", "staff_contact", "staff_bank"])

    def test_every_insert_can_run_again(self):
        self.assertEqual(SQL.count("INSERT INTO"), SQL.count("ON CONFLICT"))
        self.assertEqual(AWE.count("INSERT INTO"), AWE.count("ON CONFLICT"))


class RegisterTests(unittest.TestCase):
    def test_the_mnemonic_names_the_classes(self):
        self.assertIn(f"('{STAFF}','Staff','Staff',", SQL)
        self.assertIn("class G2PRegisterDomainServiceStaff(", SERVICE)
        self.assertEqual(service_constant("STAFF_REGISTER_ID"), STAFF)

    def test_the_staff_id_is_ps_and_ten_digits(self):
        service = (SRC / "register_domain" / "id_generator" / "g2p_id_generator_service.py").read_text()
        self.assertIn('if mnemonic == "staff":\n            return IdAffix(prefix="PS-", suffix="")', service)
        pools = (ROOT / "docker" / "local-dev" / "id-generator.yaml").read_text()
        self.assertRegex(pools, r"\n    staff:\n      id_length: 10\n")

    def test_its_master_register_is_the_organisation_register(self):
        # So a first Bank Admin entered with the bank is linked to it (organisation_link.py).
        self.assertIn(f"('{STAFF}','Staff','Staff','Staff register: the people who act for an organisation',"
                      "'8b3e4f0a-6c9d-4e5f-9f4b-0d7c3a9e5b10',", SQL)
        self.assertIn('"master_register_id" = EXCLUDED."master_register_id"', SQL)

    def test_duplicates_are_found_by_email(self):
        self.assertEqual(DEDUPLICATE, [{"field_name": "email", "match_type": "exact", "weight": 1.0}])

    def test_the_list_shows_the_staff_id_first_and_names_the_roles(self):
        first = min(SEARCH_RESULT, key=lambda column: column["order"])
        self.assertEqual((first["field_name"], first["display_label"]), ("functional_record_id", "Staff ID"))
        self.assertEqual(LABELS["functional_record_id_staff"], "Staff ID")
        self.assertEqual({k.removesuffix("_staff"): v for k, v in LABELS.items() if k.startswith("BANK_")},
                         service_constant("ROLES"))

    def test_a_bank_agent_can_be_found_by_organisation_role_and_woreda_code(self):
        # A2C finds the agents for a lead by the farmer's woreda code.
        filters = {f["field_name"]: f for f in FILTERS}
        for name in ("organisation_id", "role", "woreda_code"):
            with self.subTest(name):
                self.assertIn("eq", filters[name]["allowed_operators"])


class FormAndRulesTests(unittest.TestCase):
    """The form and the domain service state the same rules."""

    def test_the_required_fields(self):
        required = {w["widget-id"] for s in (IDENTITY, CONTACT, BANK) for w in widgets(s) if w.get("widget-required")}
        self.assertEqual(required, {"first_name", "middle_name", "gender", "language", "email", "mobile_number",
                                    "organisation_id", "role"})

    def test_the_roles_and_languages_are_the_services(self):
        for section, name, constant in ((BANK, "role", "ROLES"), (IDENTITY, "language", "LANGUAGES")):
            with self.subTest(name):
                options = {o["value"]: o["label"] for o in widget(section, name)["widget-data-source"]["options"]}
                self.assertEqual(options, service_constant(constant))
        role_filter = next(f for f in FILTERS if f["field_name"] == "role")
        self.assertEqual({o["value"]: o["label"] for o in role_filter["options_source"]}, service_constant("ROLES"))

    def test_the_woreda_is_required_for_a_bank_agent_only(self):
        geo = widget(BANK, "staff_geo_hierarchy")
        self.assertFalse(geo["widget-required"])
        rule = geo["oan-location-depth"]
        self.assertEqual(rule["field"], f"{STAFF}.role")
        self.assertEqual(rule["levels"], {role: "woreda" for role in service_constant("ROLES")})
        self.assertEqual(rule["default"], "woreda")
        self.assertEqual(sorted(rule["optional"]), ["BANK_ADMIN", "BANK_HELPDESK"])

    def test_the_languages_are_a2cs(self):
        # oan_a2c/api/auth.py _LANGUAGE_DISPLAY_NAMES, which A2C's Invite Team Member dropdown uses.
        self.assertEqual(service_constant("LANGUAGES"),
                         {"en": "English", "am": "Amharic", "sw": "Swahili", "om": "Oromo", "ti": "Tigrinya"})

    def test_there_is_no_branch(self):
        self.assertNotIn("branch", {w["widget-id"] for s in (IDENTITY, CONTACT, BANK) for w in widgets(s)})

    def test_the_role_and_the_woreda_are_one_section(self):
        # A change request carries the fields of one section: a change to Bank Agent must bring the woreda.
        self.assertTrue({"role", "staff_geo_hierarchy"} <= {w["widget-id"] for w in widgets(BANK)})

    def test_the_organisation_id_and_name_patterns(self):
        self.assertEqual(widget(BANK, "organisation_id")["widget-data-validation"]["pattern"], "^ORG-[0-9]{10}$")
        self.assertIn('re.compile(r"^ORG-[0-9]{10}$")', SERVICE)
        for name in ("first_name", "middle_name", "last_name"):
            with self.subTest(name):
                self.assertEqual(widget(IDENTITY, name)["widget-data-validation"]["maxLength"],
                                 service_constant("NAME_MAX_LENGTH"))

    def test_gender_is_the_master_data_list(self):
        self.assertEqual(widget(IDENTITY, "gender")["widget-data-source"]["params"]["attribute_id"], "GENDER")


class ApprovalTests(unittest.TestCase):
    def test_adding_and_changing_have_their_own_policies(self):
        self.assertIn(f"'REGISTER','{STAFF}','','','registry.change_request','registry.change_request.pstaff.validator-supervisor',NULL", SQL)
        self.assertIn(f"'INTAKE_FORM','{STAFF}','{FORM}','','registry.intake_form','registry.intake_form.pstaff.validator-supervisor'", SQL)
        for key in ("registry.intake_form.pstaff.validator-supervisor", "registry.change_request.pstaff.validator-supervisor"):
            self.assertIn(f"'{key}', 1, ", AWE)

    def test_the_awe_ids_are_the_registrys_own(self):
        # AWE is shared: another registry's ids would update its policies.
        ids = set(re.findall(r"'([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})'", AWE))
        self.assertTrue(ids)
        self.assertTrue(all(i.startswith("9c4f5a1b-") for i in ids), ids)


if __name__ == "__main__":
    unittest.main()
