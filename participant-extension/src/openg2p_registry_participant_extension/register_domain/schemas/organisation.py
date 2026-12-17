from typing import Optional

from openg2p_registry_core.schemas import (
    G2PGeoHistorySchema,
    G2PGeoSchema,
    G2PIntakeFormSchemaBase,
    G2PRegisterBaseSchema,
    G2PRegisterHistorySchema,
)


class G2PSchemaOrganisation:
    """The Organisation register's own fields (see models/organisation.py)."""

    legal_name: Optional[str] = None
    brand_name: Optional[str] = None
    entity_type: Optional[str] = None
    tin: Optional[str] = None
    website: Optional[str] = None

    email: Optional[str] = None
    mobile_number: Optional[str] = None
    gro_name: Optional[str] = None
    gro_mobile: Optional[str] = None
    ops_name: Optional[str] = None
    ops_mobile: Optional[str] = None

    # The street address and postal code. The platform's own columns; its register and intake schemas do not
    # carry them, so they are declared here.
    address_line_1: Optional[str] = None
    postal_code: Optional[str] = None

    partner_id: Optional[str] = None
    source: Optional[str] = None

    region_name: Optional[str] = None
    zone_name: Optional[str] = None
    woreda_name: Optional[str] = None
    kebele_name: Optional[str] = None
    region_code: Optional[str] = None
    zone_code: Optional[str] = None
    woreda_code: Optional[str] = None
    kebele_code: Optional[str] = None


class G2PRegisterSchemaOrganisation(G2PRegisterBaseSchema, G2PGeoSchema, G2PSchemaOrganisation):
    """Schema for the Organisation register."""


class G2PRegisterHistorySchemaOrganisation(G2PRegisterHistorySchema, G2PGeoHistorySchema, G2PSchemaOrganisation):
    """Schema for Organisation history."""


class G2PIntakeFormSchemaOrganisation(
    G2PIntakeFormSchemaBase, G2PRegisterBaseSchema, G2PGeoSchema, G2PSchemaOrganisation
):
    """Schema for the Organisation intake form."""
