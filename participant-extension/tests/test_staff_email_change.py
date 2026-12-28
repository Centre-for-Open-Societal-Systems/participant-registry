"""A changed work email, the sign-in, is carried to the Keycloak account."""

import inspect
import json
import unittest

import httpx

from openg2p_registry_participant_extension import keycloak_users as ku
from test_keycloak_users import INVITE, Conn, Rows

ROW = {"internal_record_id": "rec-1", "functional_record_id": "PS-1", "keycloak_user_id": "kc-1",
       "status": "CREATED", "email": "new@bank.test"}


class EmailConn(Conn):
    def __init__(self, row):
        super().__init__()
        self.row, self.marks = row, []

    def execute(self, statement, params=None):
        sql = str(statement)
        if sql == ku.EMAILS_CHANGED:
            return Rows([self.row])
        if sql == ku.EMAILS_OUTCOME:
            self.marks.append(params)
            return Rows([])
        return super().execute(statement, params)


class EmailChangeTests(unittest.TestCase):
    def follow(self, username="ps-1", held="old@bank.test", credentials=("password",), put=204, row=ROW):
        puts = []

        def handle(request):
            path = request.url.path
            if path.endswith("/token"):
                return httpx.Response(200, json={"access_token": "t", "expires_in": 300})
            if path.endswith("/credentials"):
                return httpx.Response(200, json=[{"type": c} for c in credentials])
            if request.method == "PUT":
                puts.append(json.loads(request.content))
                return httpx.Response(put)
            return httpx.Response(200, json={"id": "kc-1", "username": username, "email": held, "firstName": "Almaz"})

        conn = EmailConn(row)
        admin = ku.KeycloakAdmin(dict(INVITE), httpx.Client(transport=httpx.MockTransport(handle)))
        changed, stopped = ku.follow_emails(conn, admin, INVITE)
        self.assertIsNone(stopped)
        return changed, puts, conn.marks[0]

    def test_the_account_gets_the_new_email_and_keeps_the_rest(self):
        changed, puts, mark = self.follow()
        self.assertEqual(changed, 1)
        self.assertEqual((puts[0]["id"], puts[0]["email"], puts[0]["firstName"]), ("kc-1", "new@bank.test", "Almaz"))
        self.assertEqual(mark, {"id": "rec-1", "email": "new@bank.test", "error": None, "invite": None})

    def test_someone_without_a_password_is_invited_again(self):
        self.assertEqual(self.follow(credentials=())[2]["invite"], "PENDING")

    def test_an_inactive_person_s_email_is_carried_and_their_invite_waits(self):
        self.assertNotIn("record_status", ku.EMAILS_CHANGED)
        self.assertIn("record_status = 'ACTIVE'", ku.INVITES_PENDING)
        self.assertIn("NOT account_closed", ku.INVITES_PENDING)

    def test_the_password_is_looked_for_before_the_email_is_set(self):
        source = inspect.getsource(ku.follow_emails)
        self.assertLess(source.index("has_credentials("), source.index("set_email("))

    def test_an_account_that_has_it_already_is_not_written(self):
        changed, puts, mark = self.follow(held="new@bank.test", credentials=())
        self.assertEqual((changed, puts, mark["email"], mark["invite"]), (0, [], "new@bank.test", None))

    def test_an_email_another_account_has_is_recorded_and_tried_again(self):
        changed, _, mark = self.follow(put=409)
        self.assertEqual((changed, mark["email"]), (0, None))
        self.assertIn("another Keycloak account already has this email", mark["error"])

    def test_a_linked_account_that_has_the_email_is_no_trouble(self):
        _, puts, mark = self.follow(username="someone", held="new@bank.test", row={**ROW, "status": "LINKED"})
        self.assertEqual((puts, mark["email"], mark["error"]), ([], "new@bank.test", None))

    def test_the_email_is_set_before_the_invite_mails_go_out(self):
        source = inspect.getsource(ku.sync_pending)
        self.assertLess(source.index("follow_emails("), source.index("send_waiting_invites("))

    def test_an_account_under_another_username_is_left_alone(self):
        _, puts, mark = self.follow(username="someone", row={**ROW, "status": "LINKED"})
        self.assertEqual(puts, [])
        self.assertIn("another username", mark["error"])


if __name__ == "__main__":
    unittest.main()
