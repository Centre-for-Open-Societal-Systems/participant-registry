"""An organisation's staff follow its status (staff_follow_organisation.py).

Imports openg2p_registry_core, so it runs in the container, not on a bare host.
"""

import asyncio
import json
import sys
import types
import unittest
from datetime import datetime
from unittest import mock

from openg2p_registry_core.errors import G2PRegistryException
from openg2p_registry_core.models import G2PRegisterChangeRequest, G2PRegisterChangeRequestPayload
from openg2p_registry_core.services import G2PRegisterDomainService

from openg2p_registry_participant_extension import contact_uniqueness
from openg2p_registry_participant_extension.register_domain import models
from openg2p_registry_participant_extension.register_domain.models import (
    G2PRegisterHistoryStaff,
    G2PRegisterOrganisation,
    G2PRegisterStaff,
)
from openg2p_registry_participant_extension.register_domain.services import staff_follow_organisation as follow
from openg2p_registry_participant_extension.register_domain.services.g2p_register_domain_service_organisation import (
    G2PRegisterDomainServiceOrganisation,
)
from openg2p_registry_participant_extension.register_domain.services.g2p_register_domain_service_staff import (
    G2PRegisterDomainServiceStaff,
)

# These tests load the models under this package's own name, as the others do; the platform loads them under its own.
the_platforms_model = follow._model
own_models = mock.patch.object(follow, "_model", lambda name: getattr(models, name))


def setUpModule():
    own_models.start()


def tearDownModule():
    own_models.stop()


WHEN = datetime(2026, 12, 28, 12, 0)
ORG = {"internal_record_id": "org-1", "functional_record_id": "ORG-1000000001", "record_status": "INACTIVE",
       "record_status_reason": "MOU ended"}


def person(n, status="ACTIVE", **more):
    values = {"internal_record_id": f"rec-{n}", "functional_record_id": f"PS-{n}", "record_status": status,
              "record_name": f"Person {n}", "organisation_id": "ORG-1000000001", "email": f"p{n}@bank.test", "mobile_number": f"091100000{n}",
              "created_by": "operator", "last_approved_by": "approver"}
    return G2PRegisterStaff(**{**values, **more})


def change(status=None, item=None):
    request = types.SimpleNamespace(
        change_request_id="CR-1", internal_record_id="org-1", change_request_source="STAFF_PORTAL",
        source_partner_id="Registry Staff Portal UI", awe_request_id="AWE-1", awe_request_status_summary="approved-stage2",
        created_by="operator", created_at=WHEN, approved_by="supervisor", approved_at=WHEN)
    rows = [item or {"edit_action": "UPDATE", "record_status": status}]
    return request, types.SimpleNamespace(change_payload=rows)


class Rows:
    def __init__(self, rows):
        self.rows = rows

    def scalars(self):
        return self

    def mappings(self):
        return self

    def all(self):
        return self.rows

    def first(self):
        return self.rows[0] if self.rows else None


class Session:
    """The approval's session, as far as the rule uses it."""

    def __init__(self, payload=None, people=(), organisation=None, closing=None, found=None):
        self.payload, self.organisation, self.closing = payload, organisation, closing
        self.people = {p.internal_record_id: p for p in people}
        self.found = list(self.people) if found is None else found
        self.queries, self.added = [], []

    async def get(self, model, key, **_):
        if model is G2PRegisterChangeRequestPayload:
            return self.payload
        if model is G2PRegisterOrganisation:
            return G2PRegisterOrganisation(**self.organisation)
        return self.people.get(key)

    async def execute(self, statement, params=None):
        sql = str(statement)
        self.queries.append(sql)
        if sql in (follow.ACTIVE_STAFF, follow.STAFF_CLOSED_WITH_IT):
            return Rows(self.found)
        if sql == follow.ORGANISATION_OF:
            return Rows([self.organisation] if self.organisation else [])
        if sql == follow.CLOSING_CHANGE:
            return Rows([self.closing] if self.closing else [])
        return Rows([])

    async def flush(self):
        pass

    def add(self, row):
        self.added.append(row)

    def of(self, model):
        return [row for row in self.added if isinstance(row, model)]

    def history(self):
        """Each history row's status, with the organisation's change request that its own one names."""
        payloads = {p.change_request_id: p.change_payload[0] for p in self.of(G2PRegisterChangeRequestPayload)}
        return [(row.record_status, payloads[row.change_request_id][follow.WITH_CHANGE])
                for row in self.of(G2PRegisterHistoryStaff)]


def organisation_changed(status, people, **more):
    request, payload = change(status, more.pop("item", None))
    owner = more.pop("owner", (None, None))
    session = Session(payload, people, ORG, **more)
    with mock.patch.object(contact_uniqueness, "find_owner", mock.AsyncMock(return_value=owner)):
        asyncio.run(follow.organisation_changed(request, session))
    return session


class TheOrganisationIsMadeInactiveTests(unittest.TestCase):
    def test_its_active_staff_go_with_it(self):
        people = [person(1), person(2)]
        session = organisation_changed("INACTIVE", people)
        self.assertIn(follow.ACTIVE_STAFF, session.queries)
        for staff in people:
            self.assertEqual((staff.record_status, staff.record_status_reason, staff.last_approved_at, staff.last_approved_by),
                             ("INACTIVE", "Their organisation ORG-1000000001 was made Inactive: MOU ended", WHEN, "supervisor"))

    def test_each_has_a_history_row_and_an_approved_change_request_of_their_own(self):
        session = organisation_changed("INACTIVE", [person(1), person(2)])
        rows, requests = session.of(G2PRegisterHistoryStaff), session.of(G2PRegisterChangeRequest)
        self.assertEqual([r.change_request_id for r in rows], [r.change_request_id for r in requests])
        self.assertEqual(len({r.change_request_id for r in requests} - {"CR-1"}), 2)
        self.assertEqual(session.history(), [("INACTIVE", "CR-1")] * 2)
        for made in (rows[0], requests[0]):
            self.assertEqual((made.internal_record_id, made.section_id, made.tab_id, made.record_name),
                             ("rec-1", "staff_record_section_00", "staff_details_tab", "Person 1"))
            self.assertEqual((made.created_by, made.approved_by, made.approved_at), ("operator", "supervisor", WHEN))
        request = requests[0]
        # Nothing waits for it: no approval, and no duplicate check.
        self.assertEqual((request.approval_status, request.deduplication_register_status,
                          request.deduplication_change_request_status), ("APPROVED", "COMPLETED", "COMPLETED"))
        # The page shows the organisation's approvers.
        self.assertEqual((request.awe_request_id, request.awe_request_status_summary), ("AWE-1", "approved-stage2"))

    def test_the_change_request_has_the_values_the_version_history_shows(self):
        item = organisation_changed("INACTIVE", [person(1)]).of(G2PRegisterChangeRequestPayload)[0].change_payload[0]
        self.assertEqual((item["internal_record_id"], item["functional_record_id"], item["record_name"], item["record_status"],
                          item["record_status_reason"], item["last_approved_at"]),
                         ("rec-1", "PS-1", "Person 1", "INACTIVE",
                          "Their organisation ORG-1000000001 was made Inactive: MOU ended", WHEN.isoformat()))
        json.dumps(item)

    def test_the_reason_fits_the_registers_limit(self):
        self.assertEqual(len(follow.closed_reason("ORG-1000000001", "a" * 200)), 200)
        self.assertEqual(follow.closed_reason("ORG-1", None), "Their organisation ORG-1 was made Inactive")

    def test_a_change_of_something_else_touches_nobody(self):
        for item in ({"edit_action": "UPDATE", "brand_name": "X"}, {"edit_action": "NO_CHANGE", "record_status": "INACTIVE"}):
            with self.subTest(item):
                session = organisation_changed(None, [person(1)], item=item)
                self.assertEqual((session.queries, session.added), ([], []))


class TheOrganisationIsActiveAgainTests(unittest.TestCase):
    def test_the_people_who_went_with_it_are_active_again(self):
        staff = person(1, "INACTIVE", record_status_reason="Their organisation ...")
        session = organisation_changed("ACTIVE", [staff])
        self.assertIn(follow.STAFF_CLOSED_WITH_IT, session.queries)
        self.assertEqual((staff.record_status, staff.record_status_reason), ("ACTIVE", None))
        self.assertEqual(session.history(), [("ACTIVE", "CR-1")])

    def test_only_those_whose_last_status_change_is_the_organisations(self):
        query = " ".join(follow.STAFF_CLOSED_WITH_IT.split())
        self.assertIn("ORDER BY h.approved_at DESC LIMIT 1 ) last ON last.record_status = 'INACTIVE'", query)
        self.assertIn("cr.change_request_id = p.change_payload -> 0 ->> 'organisation_change_request_id'", query)
        self.assertIn("cr.section_register_id = :register AND cr.internal_record_id = o.internal_record_id", query)

    def test_someone_whose_phone_was_taken_stays_inactive_and_the_record_says_why(self):
        staff = person(1, "INACTIVE")
        with self.assertLogs("staff-follow-organisation", level="WARNING"):
            session = organisation_changed("ACTIVE", [staff], owner=("PS-9", None))
        self.assertEqual(staff.record_status, "INACTIVE")
        self.assertIn("is now registered as PS-9", staff.record_status_reason)
        # Their change names the organisation's, so the next time it is made Active they are tried again.
        self.assertEqual(session.history(), [("INACTIVE", "CR-1")])

    def test_an_inactive_holder_does_not_keep_them_out(self):
        staff = person(1, "INACTIVE")
        organisation_changed("ACTIVE", [staff], owner=("PS-9" + contact_uniqueness.INACTIVE, None))
        self.assertEqual(staff.record_status, "ACTIVE")


class LateApprovalTests(unittest.TestCase):
    CLOSING = types.SimpleNamespace(change_request_id="CR-0", change_request_source="STAFF_PORTAL")

    def test_someone_added_after_the_organisation_closed_is_inactive_with_it(self):
        staff = person(1, functional_record_id="TEMP-1")
        session = Session(organisation=ORG, closing=self.CLOSING)
        asyncio.run(follow.staff_added(staff, session))
        self.assertEqual(staff.record_status, "INACTIVE")
        self.assertEqual(session.history(), [("INACTIVE", "CR-0")])
        item = session.of(G2PRegisterChangeRequestPayload)[0].change_payload[0]
        self.assertIsNone(item["functional_record_id"], "not the temporary number")

    def test_someone_added_to_an_organisation_that_was_never_active_is_inactive_too(self):
        staff, session = person(1), Session(organisation=ORG)
        asyncio.run(follow.staff_added(staff, session))
        self.assertEqual(session.history(), [("INACTIVE", None)])

    def test_someone_added_to_an_active_organisation_is_left_alone(self):
        for organisation in ({**ORG, "record_status": "ACTIVE"}, None):
            staff, session = person(1), Session(organisation=organisation)
            asyncio.run(follow.staff_added(staff, session))
            self.assertEqual((staff.record_status, session.added), ("ACTIVE", []))

    def test_active_again_is_refused_when_applied_to_someone_of_an_inactive_organisation(self):
        request, payload = change("ACTIVE")
        request.internal_record_id = "rec-1"
        session = Session(payload, [person(1, "INACTIVE")], ORG)
        self.assertEqual(asyncio.run(follow.why_not_active(request, session)),
                         "their organisation ORG-1000000001 is not Active.")
        session.organisation = {**ORG, "record_status": "ACTIVE"}
        self.assertIsNone(asyncio.run(follow.why_not_active(request, session)))

    def test_the_organisations_row_is_locked(self):
        self.assertIn("FOR SHARE", follow.ORGANISATION_OF)


class TheModelsAreThePlatformsTests(unittest.TestCase):
    def test_they_come_from_the_name_the_platform_loads_this_package_under(self):
        # Under our own name the tables would be defined twice, and every approval would fail.
        name = "openg2p_registry_extensions"
        loaded = types.SimpleNamespace(G2PRegisterStaff="the platform's")
        with mock.patch.dict(sys.modules, {name: types.ModuleType(name), f"{name}.register_domain.models": loaded,
                                           f"{name}.register_domain": types.ModuleType(f"{name}.register_domain")}):
            self.assertEqual(the_platforms_model("G2PRegisterStaff"), "the platform's")


class TheServicesCallItTests(unittest.TestCase):
    def test_after_an_organisations_change_is_applied(self):
        service = G2PRegisterDomainServiceOrganisation
        with mock.patch.object(G2PRegisterDomainService, "post_approve", mock.AsyncMock()), \
                mock.patch.object(follow, "organisation_changed", mock.AsyncMock()) as called:
            asyncio.run(service.post_approve(service.__new__(service), "cr", "session"))
        called.assert_awaited_once_with("cr", "session")

    def test_after_a_staff_member_is_written(self):
        service = G2PRegisterDomainServiceStaff
        with mock.patch.object(G2PRegisterDomainService, "post_ingest", mock.AsyncMock()), \
                mock.patch.object(follow, "staff_added", mock.AsyncMock()) as called:
            asyncio.run(service.post_ingest(service.__new__(service), "reg", "row", "session"))
        called.assert_awaited_once_with("row", "session")

    def test_before_a_staff_change_is_applied(self):
        service = G2PRegisterDomainServiceStaff
        request, payload = change("ACTIVE")
        with mock.patch.object(follow, "why_not_active", mock.AsyncMock(return_value="their organisation is not Active.")):
            with self.assertRaises(G2PRegistryException) as raised:
                asyncio.run(service.pre_approve(service.__new__(service), request, Session(payload)))
        self.assertIn("Cannot make this staff member Active", str(raised.exception.message))


if __name__ == "__main__":
    unittest.main()
