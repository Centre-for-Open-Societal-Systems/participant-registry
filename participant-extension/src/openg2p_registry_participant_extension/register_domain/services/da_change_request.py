"""The change-request service: approvals only through the approval task.

Registered ahead of the platform's G2PRegisterChangeRequestService, so its
`approve_change_request` (the direct approval behind the staff endpoints)
is refused; the workflow decision path is untouched (direct_approval.py).
While a change request is created it also keeps the id of the record the
request is for, which the Work location rule reads (change_target.py), and
refuses what an admin app (A2C) may not change (admin_app_rules.py).
"""

from openg2p_registry_core.services.g2p_register_change_request_service import G2PRegisterChangeRequestService

from .admin_app_rules import AdminAppChangeRequestMixin
from .change_target import ChangeTargetMixin
from .component_registration import register_ahead_of_platform
from .direct_approval import DirectApprovalClosed


class DAChangeRequestService(AdminAppChangeRequestMixin, ChangeTargetMixin, DirectApprovalClosed, G2PRegisterChangeRequestService):
    pass


def install_da_change_request_service() -> DAChangeRequestService:
    return register_ahead_of_platform(DAChangeRequestService)
