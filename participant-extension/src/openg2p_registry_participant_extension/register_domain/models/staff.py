"""Staff register: the people who act for an organisation (a bank's admins, agents and helpdesk), in its own tables."""

from openg2p_registry_core.models import (
    G2PGeo,
    G2PGeoHistory,
    G2PPerson,
    G2PPersonHistory,
    G2PRegister,
    G2PRegisterHistory,
)
from openg2p_registry_core.models.g2p_intake_form import G2PIntakeForm
from sqlalchemy import String
from sqlalchemy.orm import Mapped, mapped_column

from ..services import G2PRegisterDomainServiceStaff

SOURCE_WEB_INTAKE = "WEB_INTAKE"


class G2PStaff:
    """A bank's staff member.

    Columns inherited from the platform and used as-is:
      G2PPerson  first_name (Name), middle_name (Father's name), last_name
                 (Grandfather's name), gender
      G2PGeo     geo_lowest_level_value_id, geo_code_hierarchy_json (the woreda)
      G2PRegister functional_record_id (the PS- ID), record_name, search_text,
                 record_status, record_status_reason
    """

    # The work email is the person's sign-in; one email and one phone number per person (contact_uniqueness.py).
    mobile_number: Mapped[str] = mapped_column(String, nullable=True)
    email: Mapped[str] = mapped_column(String, nullable=True)
    # The language A2C talks to the person in: one of LANGUAGES (g2p_register_domain_service_staff.py).
    language: Mapped[str] = mapped_column(String, nullable=True)

    # The ORG- ID of the organisation the person acts for; it does not change (another bank is a new record).
    # A bank's first Bank Admin, entered with the bank, is linked to it by link_internal_record_id instead, and
    # gets the ORG- ID once the organisation has one. Everyone else gets the link from it (organisation_link.py).
    organisation_id: Mapped[str] = mapped_column(String, nullable=True, index=True)
    # BANK_ADMIN, BANK_AGENT or BANK_HELPDESK: the role inside that organisation.
    role: Mapped[str] = mapped_column(String, nullable=True, index=True)

    # A record that arrives without a source came in through the web intake form.
    source: Mapped[str] = mapped_column(
        String, nullable=True, default=SOURCE_WEB_INTAKE, server_default=SOURCE_WEB_INTAKE
    )

    # Names and Master Data codes of the woreda the person serves, for the list view, its filters and A2C's search
    # for the agents of a farmer's woreda.
    region_name: Mapped[str] = mapped_column(String, nullable=True)
    zone_name: Mapped[str] = mapped_column(String, nullable=True)
    woreda_name: Mapped[str] = mapped_column(String, nullable=True)
    kebele_name: Mapped[str] = mapped_column(String, nullable=True)
    region_code: Mapped[str] = mapped_column(String, nullable=True, index=True)
    zone_code: Mapped[str] = mapped_column(String, nullable=True, index=True)
    woreda_code: Mapped[str] = mapped_column(String, nullable=True, index=True)
    kebele_code: Mapped[str] = mapped_column(String, nullable=True, index=True)


# All Register classes should have the prefix G2PRegister
class G2PRegisterStaff(G2PRegister, G2PPerson, G2PGeo, G2PStaff):
    __tablename__ = "g2p_register_staffs"

    def get_record_name_fields(self) -> str:
        return G2PRegisterDomainServiceStaff().construct_record_name(self.to_dict())

    def get_search_text_fields(self) -> str:
        return G2PRegisterDomainServiceStaff().construct_search_text(self.to_dict())


# All Register History classes should have the prefix G2PRegisterHistory
class G2PRegisterHistoryStaff(G2PRegisterHistory, G2PPersonHistory, G2PGeoHistory, G2PStaff):
    __tablename__ = "g2p_register_history_staffs"


# All Intake Form classes should have the prefix G2PIntakeForm
class G2PIntakeFormStaff(G2PIntakeForm, G2PRegister, G2PPerson, G2PGeo, G2PStaff):
    __tablename__ = "g2p_intake_form_staffs"

    def get_record_name_fields(self) -> str:
        return G2PRegisterDomainServiceStaff().construct_record_name(self.to_dict())

    def get_search_text_fields(self) -> str:
        return G2PRegisterDomainServiceStaff().construct_search_text(self.to_dict())
