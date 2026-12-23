"""What the Keycloak worker does for bank staff beyond the DA worker it came
from (keycloak_users.py): the partner ID on every account, accounts only for
staff of a set-up organisation, and role changes carried to the account."""

import json
import unittest

import httpx

from openg2p_registry_participant_extension import keycloak_users as ku
from test_keycloak_users import CFG, INVITE, Admin, Conn, Engine, Rows, RunConn, StatusAdmin

STAFF = {"internal_record_id": "rec-7", "functional_record_id": "PS-7000000007", "first_name": "Almaz",
         "middle_name": "Bekele", "last_name": "", "email": "almaz@bank.test", "role": "BANK_ADMIN",
         "partner_id": "ORG-8503961297"}
ROLES = {"BANK_ADMIN": ["PARTNER_ADMIN", "a2c:Bank Admin"], "BANK_AGENT": ["PARTNER_OPERATOR", "a2c:Bank Agent"]}


class TheAccountCarriesTheBankTests(unittest.TestCase):
    def test_the_account_has_the_staff_id_and_the_banks_partner_id(self):
        user = ku.user_representation(STAFF, {**CFG, "partner_attribute": "partner_id"})
        self.assertEqual(user["username"], "PS-7000000007")
        self.assertEqual(user["attributes"], {"staff_id": ["PS-7000000007"], "partner_id": ["ORG-8503961297"]})

    def test_both_attributes_are_kept_on_the_account(self):
        admin = Admin()
        user_id, status = ku.ensure_user(admin, STAFF, {**CFG, "partner_attribute": "partner_id", "roles": ROLES})
        self.assertEqual(status, "CREATED")
        self.assertEqual(admin.users[user_id]["attributes"],
                         {"staff_id": ["PS-7000000007"], "partner_id": ["ORG-8503961297"]})
        self.assertEqual(admin.roles, [(user_id, [(None, "PARTNER_ADMIN"), ("a2c", "Bank Admin")])])

    def test_an_account_of_another_staff_member_is_not_taken(self):
        admin = Admin([{"id": "kc-1", "username": "ps-1", "email": "almaz@bank.test",
                        "attributes": {"staff_id": ["PS-1000000001"]}}], taken_emails={"almaz@bank.test"})
        with self.assertRaises(ValueError) as raised:
            ku.ensure_user(admin, STAFF, {**CFG, "partner_attribute": "partner_id"})
        self.assertIn("already belongs to another record (PS-1000000001)", str(raised.exception))


class OnlyStaffOfASetUpBankTests(unittest.TestCase):
    def test_a_staff_member_waits_for_an_active_bank_with_its_partner_id(self):
        self.assertIn('JOIN "public"."g2p_register_organisations" o ON o.functional_record_id = s.organisation_id',
                      ku.PENDING)
        self.assertIn("o.record_status = 'ACTIVE' AND o.entity_type = 'BANK' AND COALESCE(o.partner_id, '') <> ''", ku.PENDING)
        self.assertIn("o.partner_id", ku.PENDING.split("FROM")[0])

    def test_the_role_given_is_remembered_with_the_account(self):
        conn = RunConn(pending=[STAFF])
        ku.sync_pending(Engine(conn), {**INVITE, "roles": ROLES, "partner_attribute": "partner_id"}, admin=Admin())
        self.assertEqual((conn.records[0]["status"], conn.records[0]["role"]), ("CREATED", "BANK_ADMIN"))
        self.assertIn("role_given = COALESCE(EXCLUDED.role_given", ku.RECORD_OUTCOME)


class RoleAdmin(StatusAdmin):
    def __init__(self, fail=None):
        super().__init__()
        self.fail, self.taken, self.given = fail, [], []

    def take_roles(self, user_id, roles):
        if self.fail:
            raise self.fail
        self.taken.append((user_id, roles))

    def give_roles(self, user_id, roles):
        self.given.append((user_id, roles))


class RoleConn(Conn):
    def __init__(self, changed=()):
        super().__init__()
        self.changed, self.marks = list(changed), []

    def execute(self, statement, params=None):
        sql = str(statement)
        if sql == ku.ROLES_CHANGED:
            return Rows(self.changed)
        if sql == ku.ROLES_OUTCOME:
            self.marks.append(params)
            return Rows([])
        return super().execute(statement, params)


def promoted(n=1, old="BANK_AGENT", new="BANK_ADMIN"):
    return {"internal_record_id": f"rec-{n}", "functional_record_id": f"PS-{n}", "keycloak_user_id": f"kc-{n}",
            "role_given": old, "role": new}


class RoleChangesReachTheAccountTests(unittest.TestCase):
    def test_the_old_roles_go_and_the_new_ones_come(self):
        conn, admin = RoleConn([promoted()]), RoleAdmin()
        changed, stopped = ku.follow_roles(conn, admin, {**CFG, "roles": ROLES})
        self.assertEqual((changed, stopped), (1, None))
        self.assertEqual(admin.taken, [("kc-1", [(None, "PARTNER_OPERATOR"), ("a2c", "Bank Agent")])])
        self.assertEqual(admin.given, [("kc-1", [(None, "PARTNER_ADMIN"), ("a2c", "Bank Admin")])])
        self.assertEqual(conn.marks, [{"id": "rec-1", "role": "BANK_ADMIN", "error": None}])

    def test_a_role_both_have_is_not_taken_away(self):
        roles = {"*": ["a2c:Bank staff"], **ROLES}
        conn, admin = RoleConn([promoted()]), RoleAdmin()
        ku.follow_roles(conn, admin, {**CFG, "roles": roles})
        self.assertNotIn(("a2c", "Bank staff"), admin.taken[0][1])

    def test_a_failure_is_recorded_and_the_role_is_tried_again(self):
        conn, admin = RoleConn([promoted()]), RoleAdmin(fail=ValueError("Keycloak has no role 'x'"))
        changed, stopped = ku.follow_roles(conn, admin, {**CFG, "roles": ROLES})
        self.assertEqual((changed, stopped), (0, None))
        # role stays as it was (None keeps role_given), so the change is found again after the wait.
        self.assertEqual(conn.marks, [{"id": "rec-1", "role": None, "error": "Keycloak has no role 'x'"}])
        self.assertIn("COALESCE(:role, role_given)", ku.ROLES_OUTCOME)
        self.assertIn("d.role IS DISTINCT FROM k.role_given", ku.ROLES_CHANGED)

    def test_keycloak_out_of_reach_marks_nothing(self):
        conn, admin = RoleConn([promoted()]), RoleAdmin(fail=ku.KeycloakUnavailable("no token"))
        changed, stopped = ku.follow_roles(conn, admin, {**CFG, "roles": ROLES})
        self.assertEqual((changed, stopped, conn.marks), (0, "no token", []))


class TakeRolesCallTests(unittest.TestCase):
    def test_a_realm_role_is_taken_with_a_delete_and_a_missing_one_is_no_error(self):
        calls = []

        def handle(request: httpx.Request) -> httpx.Response:
            calls.append((request.method, request.url.path))
            if request.url.path.endswith("/token"):
                return httpx.Response(200, json={"access_token": "t", "expires_in": 300})
            if request.url.path.endswith("/roles/PARTNER_OPERATOR"):
                return httpx.Response(200, json={"id": "r1", "name": "PARTNER_OPERATOR"})
            if request.method == "GET" and "/roles" in request.url.path:
                return httpx.Response(404 if "/roles/" in request.url.path else 200, json=[])
            return httpx.Response(204)

        admin = ku.KeycloakAdmin(dict(INVITE), httpx.Client(transport=httpx.MockTransport(handle)))
        admin.take_roles("kc-1", [(None, "PARTNER_OPERATOR"), (None, "GONE_ROLE")])
        deletes = [c for c in calls if c[0] == "DELETE"]
        self.assertEqual(deletes, [("DELETE", "/admin/realms/staff/users/kc-1/role-mappings/realm")])


class ARunFollowsRolesTests(unittest.TestCase):
    def test_a_run_carries_role_changes_after_the_status(self):
        class Both(RunConn):
            def __init__(self):
                super().__init__()
                self.role_marks = []

            def execute(self, statement, params=None):
                sql = str(statement)
                if sql in (ku.ACCOUNTS_TO_CLOSE, ku.ACCOUNTS_TO_OPEN):
                    return Rows([])
                if sql == ku.ROLES_CHANGED:
                    return Rows([promoted()])
                if sql == ku.ROLES_OUTCOME:
                    self.role_marks.append(params)
                    return Rows([])
                return super().execute(statement, params)

        conn, admin = Both(), RoleAdmin()
        counts = ku.sync_pending(Engine(conn), {**INVITE, "follow_status": True, "roles": ROLES}, admin=admin)
        self.assertEqual(counts["ROLES"], 1)
        self.assertEqual(json.dumps(conn.role_marks), json.dumps([{"id": "rec-1", "role": "BANK_ADMIN", "error": None}]))



class NameAdmin(StatusAdmin):
    def __init__(self, fail=None):
        super().__init__()
        self.fail, self.names = fail, []

    def set_names(self, user_id, first, last):
        if self.fail:
            raise self.fail
        self.names.append((user_id, first, last))


class NameConn(Conn):
    def __init__(self, changed=()):
        super().__init__()
        self.changed, self.marks = list(changed), []

    def execute(self, statement, params=None):
        sql = str(statement)
        if sql == ku.NAMES_CHANGED:
            return Rows(self.changed)
        if sql == ku.NAMES_OUTCOME:
            self.marks.append(params)
            return Rows([])
        return super().execute(statement, params)


def renamed(n=1):
    record = {"internal_record_id": f"rec-{n}", "functional_record_id": f"PS-{n}", "keycloak_user_id": f"kc-{n}",
              "first_name": "Almaz", "middle_name": "Tadesse", "last_name": "Bekele"}
    return {**record, "name": ku.name_given(record)}


class NameChangesReachTheAccountTests(unittest.TestCase):
    def test_the_account_gets_the_first_name_and_the_two_other_names(self):
        conn, admin = NameConn([renamed()]), NameAdmin()
        changed, stopped = ku.follow_names(conn, admin, CFG)
        self.assertEqual((changed, stopped), (1, None))
        self.assertEqual(admin.names, [("kc-1", "Almaz", "Tadesse Bekele")])
        self.assertEqual(conn.marks, [{"id": "rec-1", "name": "Almaz\nTadesse Bekele", "error": None}])

    def test_accounts_made_before_take_their_current_name_first(self):
        conn = NameConn()
        ku.follow_names(conn, NameAdmin(), CFG)
        self.assertEqual(conn.statements[0], ku.NAMES_BASELINE)
        self.assertIn("k.name_given IS NULL", ku.NAMES_BASELINE)
        self.assertIn("k.name_given IS NOT NULL", ku.NAMES_CHANGED)

    def test_a_failure_is_recorded_and_the_name_is_tried_again(self):
        conn, admin = NameConn([renamed()]), NameAdmin(fail=ValueError("Keycloak refused the name (400): x"))
        changed, stopped = ku.follow_names(conn, admin, CFG)
        self.assertEqual((changed, stopped), (0, None))
        self.assertEqual(conn.marks, [{"id": "rec-1", "name": None, "error": "Keycloak refused the name (400): x"}])
        self.assertIn("COALESCE(:name, name_given)", ku.NAMES_OUTCOME)

    def test_keycloak_out_of_reach_marks_nothing(self):
        conn, admin = NameConn([renamed()]), NameAdmin(fail=ku.KeycloakUnavailable("no token"))
        changed, stopped = ku.follow_names(conn, admin, CFG)
        self.assertEqual((changed, stopped, conn.marks), (0, "no token", []))

    def test_the_name_given_is_remembered_with_a_new_account(self):
        conn = RunConn(pending=[STAFF])
        ku.sync_pending(Engine(conn), {**INVITE, "roles": ROLES, "partner_attribute": "partner_id"}, admin=Admin())
        self.assertEqual(conn.records[0]["name"], "Almaz\nBekele")
        self.assertIn("name_given = COALESCE(EXCLUDED.name_given", ku.RECORD_OUTCOME)

    def test_the_sql_name_is_built_as_the_account_name(self):
        # NAME_GIVEN (SQL) and name_given (Python) must agree, or every account would look renamed.
        self.assertIn("btrim(coalesce(d.first_name, '')) || E'\\n' ||", ku.NAME_GIVEN)
        self.assertIn("btrim(btrim(coalesce(d.middle_name, '')) || ' ' || btrim(coalesce(d.last_name, '')))",
                      ku.NAME_GIVEN)
        self.assertEqual(ku.name_given({"first_name": " Almaz ", "middle_name": "", "last_name": "Bekele"}),
                         "Almaz\nBekele")


class SetNamesCallTests(unittest.TestCase):
    def test_the_names_are_put_with_the_rest_of_the_account_as_keycloak_has_it(self):
        calls = []

        def handle(request: httpx.Request) -> httpx.Response:
            calls.append((request.method, request.url.path, request.content))
            if request.url.path.endswith("/token"):
                return httpx.Response(200, json={"access_token": "t", "expires_in": 300})
            if request.method == "GET":
                return httpx.Response(200, json={"id": "kc-1", "username": "ps-1", "firstName": "Old",
                                                 "lastName": "Name", "attributes": {"staff_id": ["PS-1"]}})
            return httpx.Response(204)

        admin = ku.KeycloakAdmin(dict(INVITE), httpx.Client(transport=httpx.MockTransport(handle)))
        admin.set_names("kc-1", "Almaz", "Tadesse Bekele")
        put = [c for c in calls if c[0] == "PUT"]
        self.assertEqual(len(put), 1)
        self.assertEqual(json.loads(put[0][2]), {"id": "kc-1", "username": "ps-1", "firstName": "Almaz",
                                                 "lastName": "Tadesse Bekele", "attributes": {"staff_id": ["PS-1"]}})


if __name__ == "__main__":
    unittest.main()
