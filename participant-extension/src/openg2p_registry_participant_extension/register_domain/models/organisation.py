"""Organisation register: the organisations that work with OAN, starting with banks, in their own tables.

An organisation is not a person, so the tables carry the platform's register and geo columns but not its person
columns.
"""

from openg2p_registry_core.models import G2PGeo, G2PGeoHistory, G2PRegister, G2PRegisterHistory
from openg2p_registry_core.models.g2p_intake_form import G2PIntakeForm
from sqlalchemy import String
from sqlalchemy.orm import Mapped, mapped_column

from ..services import G2PRegisterDomainServiceOrganisation

SOURCE_WEB_INTAKE = "WEB_INTAKE"


class G2POrganisation:
    """Organisation profile.

    Columns inherited from the platform and used as-is:
      G2PGeo      address_line_1 (street address), postal_code, geo_lowest_level_value_id,
                  geo_code_hierarchy_json (the registered address down to the kebele)
      G2PRegister functional_record_id (the ORG- ID), record_name (the legal name), record_status,
                  record_status_reason, record_image_document_id (the logo), search_text
    """

    legal_name: Mapped[str] = mapped_column(String, nullable=True)
    brand_name: Mapped[str] = mapped_column(String, nullable=True)
    # One of ENTITY_TYPES (g2p_register_domain_service_organisation.py), the form's dropdown.
    entity_type: Mapped[str] = mapped_column(String, nullable=True, index=True)
    # Tax identification number: 9 or 10 digits, one active organisation each. A2C keeps it as bank_code.
    tin: Mapped[str] = mapped_column(String, nullable=True, index=True)
    website: Mapped[str] = mapped_column(String, nullable=True)

    # The organisation's work email and phone.
    email: Mapped[str] = mapped_column(String, nullable=True)
    mobile_number: Mapped[str] = mapped_column(String, nullable=True)
    # Grievance redress officer and operations contact, as A2C asks for them.
    gro_name: Mapped[str] = mapped_column(String, nullable=True)
    gro_mobile: Mapped[str] = mapped_column(String, nullable=True)
    ops_name: Mapped[str] = mapped_column(String, nullable=True)
    ops_mobile: Mapped[str] = mapped_column(String, nullable=True)

    # The organisation's ID in Partner Management, the Consent Manager and Keycloak; given on approval.
    partner_id: Mapped[str] = mapped_column(String, nullable=True, index=True)

    # A record that arrives without a source came in through the web intake form.
    source: Mapped[str] = mapped_column(
        String, nullable=True, default=SOURCE_WEB_INTAKE, server_default=SOURCE_WEB_INTAKE
    )

    # Names and Master Data codes of the registered address, for the list view and filters.
    region_name: Mapped[str] = mapped_column(String, nullable=True)
    zone_name: Mapped[str] = mapped_column(String, nullable=True)
    woreda_name: Mapped[str] = mapped_column(String, nullable=True)
    kebele_name: Mapped[str] = mapped_column(String, nullable=True)
    region_code: Mapped[str] = mapped_column(String, nullable=True, index=True)
    zone_code: Mapped[str] = mapped_column(String, nullable=True, index=True)
    woreda_code: Mapped[str] = mapped_column(String, nullable=True, index=True)
    kebele_code: Mapped[str] = mapped_column(String, nullable=True, index=True)


# All Register classes should have the prefix G2PRegister
class G2PRegisterOrganisation(G2PRegister, G2PGeo, G2POrganisation):
    __tablename__ = "g2p_register_organisations"

    def get_record_name_fields(self) -> str:
        return G2PRegisterDomainServiceOrganisation().construct_record_name(self.to_dict())

    def get_search_text_fields(self) -> str:
        return G2PRegisterDomainServiceOrganisation().construct_search_text(self.to_dict())


# All Register History classes should have the prefix G2PRegisterHistory
class G2PRegisterHistoryOrganisation(G2PRegisterHistory, G2PGeoHistory, G2POrganisation):
    __tablename__ = "g2p_register_history_organisations"


# All Intake Form classes should have the prefix G2PIntakeForm
class G2PIntakeFormOrganisation(G2PIntakeForm, G2PRegister, G2PGeo, G2POrganisation):
    __tablename__ = "g2p_intake_form_organisations"

    def get_record_name_fields(self) -> str:
        return G2PRegisterDomainServiceOrganisation().construct_record_name(self.to_dict())

    def get_search_text_fields(self) -> str:
        return G2PRegisterDomainServiceOrganisation().construct_search_text(self.to_dict())
