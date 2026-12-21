"""Admin apps (A2C): who is one, what they may send, and the approval context
that lets their submissions skip the registry's stages (admin_apps.py,
admin_app_rules.py, admin_app_context.py). Imports the extension, so it runs in
the container."""

import asyncio
import base64
import json
from types import SimpleNamespace
from unittest import mock

import pytest

from openg2p_registry_participant_extension.register_domain.services import admin_app_rules as rules
from openg2p_registry_participant_extension.register_domain.services import admin_apps
from openg2p_registry_participant_extension.register_domain.services.admin_app_context import AdminAppContextMixin
from openg2p_registry_participant_extension.register_domain.services.da_change_request import DAChangeRequestService
from openg2p_registry_participant_extension.register_domain.services.da_intake_guard import DAIntakeFormDataService
from openg2p_registry_participant_extension.register_domain.services.import_approval_workflow import (
    DAAweIntegrationService,
    G2PAweIntegrationService,
)


def token(**claims):
    def part(data):
        return base64.urlsafe_b64encode(json.dumps(data).encode()).decode().rstrip("=")

    return f"{part({'alg': 'RS256'})}.{part(claims)}.signature"


A2C = token(azp="a2c-backend", preferred_username="service-account-a2c-backend")
OPERATOR = token(azp="participant-registry-staff-portal", preferred_username="nina.patel")


@pytest.fixture(autouse=True)
def admin_app_setting(monkeypatch):
    monkeypatch.setenv(admin_apps.SETTING, "a2c-backend, other-app")


# ------------------------------------------------------------ who is an admin app --
def test_the_client_is_the_tokens_authorised_party():
    assert admin_apps.token_client(A2C) == "a2c-backend"
    assert admin_apps.token_client(token(client_id="a2c-backend")) == "a2c-backend"


def test_a_token_that_cannot_be_read_has_no_client():
    for bad in (None, "", "not-a-jwt", "a.%%%.c", token(sub="x")):
        assert admin_apps.token_client(bad) is None


def test_admin_apps_are_the_listed_clients(monkeypatch):
    assert admin_apps.admin_app_clients() == {"a2c-backend", "other-app"}
    assert admin_apps.is_admin_app(A2C)
    assert not admin_apps.is_admin_app(OPERATOR)
    assert not admin_apps.is_admin_app(None)
    monkeypatch.delenv(admin_apps.SETTING)
    assert not admin_apps.is_admin_app(A2C)


# ------------------------------------------------------------ the approval context --
def _context_of(method, bearer):
    seen = {}

    async def platform_start(self, session, artifact, *args, **kwargs):
        seen["context"] = self._build_context({"register_mnemonic": "Staff"}, [], None)

    service = DAAweIntegrationService.__new__(DAAweIntegrationService)
    with mock.patch.object(G2PAweIntegrationService, method, platform_start):
        if method == "start_change_request_workflow":
            coro = service.start_change_request_workflow(object(), object(), [], bearer_token=bearer, requester="x")
        else:
            submission = SimpleNamespace(submission_source="STAFF_PORTAL", register_id="r", submission_id="s")
            coro = service.start_intake_submission_workflow(object(), submission, bearer_token=bearer, requester="x")
        asyncio.run(coro)
    return seen["context"]


@pytest.mark.parametrize("method", ["start_change_request_workflow", "start_intake_submission_workflow"])
def test_the_context_says_whether_an_admin_app_sent_it(method):
    assert _context_of(method, A2C) == {"register_mnemonic": "Staff", admin_apps.CONTEXT_KEY: True}
    assert _context_of(method, OPERATOR) == {"register_mnemonic": "Staff", admin_apps.CONTEXT_KEY: False}
    assert admin_apps.submitted_by_admin_app.get() is False


def test_the_awe_service_in_front_carries_the_context():
    assert DAAweIntegrationService.__mro__.index(AdminAppContextMixin) < DAAweIntegrationService.__mro__.index(
        G2PAweIntegrationService)


# ------------------------------------------------------------ changes from an admin app --
def change(section, **fields):
    action = fields.pop("edit_action", "UPDATE")
    return SimpleNamespace(
        register_id=admin_apps.STAFF_REGISTER_ID, section_id=section, internal_record_id="rec-1",
        change_payload=[{"internal_record_id": "rec-1", "edit_action": action, **fields}])


@pytest.fixture
def agent_record():
    with mock.patch.object(rules, "stored_role", mock.AsyncMock(return_value="BANK_AGENT")) as stored, \
            mock.patch.object(rules, "pending_changes", mock.AsyncMock(return_value=0)):
        yield stored


@pytest.mark.parametrize("payload", [
    change("staff_identity_section_01", first_name="Almaz", last_name="Bekele"),
    change("staff_contact_section_02", mobile_number="0911000111"),
    change("staff_bank_section_03", role="BANK_HELPDESK"),
    change("staff_bank_section_03", role="BANK_AGENT", geo_lowest_level_value_id="w-1", geo_code_hierarchy_json={}),
    change("staff_record_section_00", record_status="INACTIVE", record_status_reason="Left the bank"),
])
def test_an_admin_app_may_change_name_phone_role_woreda_and_status(payload, agent_record):
    asyncio.run(rules.check_change(payload))


@pytest.mark.parametrize("payload, message", [
    (change("staff_contact_section_02", email="new@bank.test"), rules.SECTION_REFUSED),
    (change("staff_identity_section_01", gender="Female"), rules.SECTION_REFUSED),
    (change("staff_bank_section_03", organisation_id="ORG-1000000001"), rules.SECTION_REFUSED),
    (change("staff_bank_section_03", role="BANK_ADMIN"), rules.ROLE_REFUSED),
    (change("staff_identity_section_01", first_name="A", edit_action="ADD"), rules.ROW_ACTION_REFUSED),
    (change("org_identity_section_01", legal_name="X"), rules.SECTION_REFUSED),
])
def test_an_admin_app_may_not_change_anything_else(payload, message, agent_record):
    with pytest.raises(Exception) as raised:
        asyncio.run(rules.check_change(payload))
    assert message in str(getattr(raised.value, "message", raised.value))


def test_an_other_register_is_refused(agent_record):
    payload = change("staff_identity_section_01", first_name="A")
    payload.register_id = "8b3e4f0a-6c9d-4e5f-9f4b-0d7c3a9e5b10"
    with pytest.raises(Exception, match="name, phone, role and woreda"):
        asyncio.run(rules.check_change(payload))


def test_a_bank_admins_record_is_an_operators_to_change():
    with mock.patch.object(rules, "stored_role", mock.AsyncMock(return_value="BANK_ADMIN")), \
            mock.patch.object(rules, "pending_changes", mock.AsyncMock(return_value=0)):
        with pytest.raises(Exception) as raised:
            asyncio.run(rules.check_change(change("staff_record_section_00", record_status="INACTIVE",
                                                  record_status_reason="x")))
    assert rules.ADMIN_RECORD_REFUSED in str(getattr(raised.value, "message", raised.value))


def test_a_person_with_a_change_waiting_for_approval_is_not_changed_by_an_admin_app():
    with mock.patch.object(rules, "stored_role", mock.AsyncMock(return_value="BANK_AGENT")), \
            mock.patch.object(rules, "pending_changes", mock.AsyncMock(return_value=1)) as pending:
        with pytest.raises(Exception) as raised:
            asyncio.run(rules.check_change(change("staff_contact_section_02", mobile_number="0911000111")))
    assert rules.WAITING_REFUSED in str(getattr(raised.value, "message", raised.value))
    pending.assert_awaited_once_with("rec-1")
    assert "\"approval_status\" = 'PENDING'" in rules.PENDING_CHANGES


def test_a_change_payload_model_is_read_by_its_extra_fields(agent_record):
    from openg2p_registry_core.schemas.change_request import ChangePayload

    allowed = ChangePayload(internal_record_id="rec-1", edit_action="UPDATE", mobile_number="0911000111")
    payload = SimpleNamespace(register_id=admin_apps.STAFF_REGISTER_ID, section_id="staff_contact_section_02",
                              internal_record_id="rec-1", change_payload=[allowed])
    asyncio.run(rules.check_change(payload))
    payload.change_payload = [ChangePayload(internal_record_id="rec-1", edit_action="UPDATE", email="x@bank.test")]
    with pytest.raises(Exception, match="name, phone, role and woreda"):
        asyncio.run(rules.check_change(payload))


class _ChangeBase:
    async def create_change_request(self, payload, *args, **kwargs):
        return "created"


class _ChangeProbe(rules.AdminAppChangeRequestMixin, _ChangeBase):
    pass


def test_only_an_admin_apps_change_is_checked():
    email_change = change("staff_contact_section_02", email="new@bank.test")
    assert asyncio.run(_ChangeProbe().create_change_request(email_change, bearer_token=OPERATOR)) == "created"
    with pytest.raises(Exception):
        asyncio.run(_ChangeProbe().create_change_request(email_change, bearer_token=A2C))
    # The platform's positional order: payload, source_partner_id, created_by, change_request_source, bearer_token.
    with pytest.raises(Exception):
        asyncio.run(_ChangeProbe().create_change_request(email_change, None, "a2c", "STAFF_PORTAL", A2C))


def test_the_change_request_service_in_front_checks_admin_apps():
    assert rules.AdminAppChangeRequestMixin in DAChangeRequestService.__mro__


# ------------------------------------------------------------ the admin intake form --
class _IntakeBase:
    async def finalize_submission_with_session(self, submission_id, session, *args, **kwargs):
        return "finalized"


class _IntakeProbe(rules.AdminAppIntakeMixin, _IntakeBase):
    def __init__(self, form_id, roles=("BANK_AGENT",)):
        self.submission = SimpleNamespace(submission_id="s-1", form_id=form_id)
        self.sections = [SimpleNamespace(records=[{"role": role} for role in roles])]

    async def _get_submission_or_error(self, submission_id, session):
        return self.submission

    async def _build_section_payloads(self, submission, session):
        return self.sections


def finalize(probe, bearer):
    return asyncio.run(probe.finalize_submission_with_session("s-1", object(), "someone", bearer_token=bearer))


def test_an_admin_app_adds_a_bank_agent_or_helpdesk_user_on_the_admin_form():
    assert finalize(_IntakeProbe(admin_apps.ADMIN_FORM_ID, ("BANK_AGENT",)), A2C) == "finalized"
    assert finalize(_IntakeProbe(admin_apps.ADMIN_FORM_ID, ("BANK_HELPDESK",)), A2C) == "finalized"


def test_an_admin_app_cannot_add_a_bank_admin():
    with pytest.raises(Exception) as raised:
        finalize(_IntakeProbe(admin_apps.ADMIN_FORM_ID, ("BANK_ADMIN",)), A2C)
    assert rules.ROLE_REFUSED in str(getattr(raised.value, "message", raised.value))


def test_an_admin_app_uses_the_admin_form_only():
    with pytest.raises(Exception) as raised:
        finalize(_IntakeProbe(admin_apps.OPERATOR_FORM_ID), A2C)
    assert rules.ADMIN_FORM_ONLY in str(getattr(raised.value, "message", raised.value))


@pytest.mark.parametrize("bearer", [OPERATOR, None])
def test_the_admin_form_is_refused_to_operators_and_imports(bearer):
    with pytest.raises(Exception) as raised:
        finalize(_IntakeProbe(admin_apps.ADMIN_FORM_ID), bearer)
    assert rules.ADMIN_FORM_REFUSED in str(getattr(raised.value, "message", raised.value))


def test_an_operator_still_adds_any_role_on_the_staff_registration_form():
    assert finalize(_IntakeProbe(admin_apps.OPERATOR_FORM_ID, ("BANK_ADMIN",)), OPERATOR) == "finalized"


def test_the_intake_service_in_front_checks_the_admin_form():
    assert DAIntakeFormDataService.__mro__[1] is rules.AdminAppIntakeMixin
