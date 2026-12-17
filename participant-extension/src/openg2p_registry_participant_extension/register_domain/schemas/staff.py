from typing import Optional

from openg2p_registry_core.schemas import (
    G2PGeoHistorySchema,
    G2PGeoSchema,
    G2PIntakeFormSchemaBase,
    G2PPersonHistorySchema,
    G2PPersonSchema,
    G2PRegisterBaseSchema,
    G2PRegisterHistorySchema,
)


class G2PSchemaStaff:
    """The Staff register's own fields (see models/staff.py)."""

    mobile_number: Optional[str] = None
    email: Optional[str] = None
    language: Optional[str] = None

    organisation_id: Optional[str] = None  # the ORG- ID of the person's organisation
    role: Optional[str] = None  # BANK_ADMIN, BANK_AGENT or BANK_HELPDESK
    branch: Optional[str] = None
    source: Optional[str] = None

    region_name: Optional[str] = None
    zone_name: Optional[str] = None
    woreda_name: Optional[str] = None
    kebele_name: Optional[str] = None
    region_code: Optional[str] = None
    zone_code: Optional[str] = None
    woreda_code: Optional[str] = None
    kebele_code: Optional[str] = None


class G2PRegisterSchemaStaff(G2PRegisterBaseSchema, G2PPersonSchema, G2PGeoSchema, G2PSchemaStaff):
    """Schema for the Staff register."""


class G2PRegisterHistorySchemaStaff(
    G2PRegisterHistorySchema,
    G2PPersonHistorySchema,
    G2PGeoHistorySchema,
    G2PSchemaStaff,
):
    """Schema for Staff history."""


class G2PIntakeFormSchemaStaff(G2PIntakeFormSchemaBase, G2PRegisterBaseSchema, G2PPersonSchema, G2PGeoSchema, G2PSchemaStaff):
    """Schema for the Staff intake form."""
