"""Tell the approval workflow when a request comes from an admin app.

The context the registry sends with each approval request names the register,
the section or form, the record and the request's id; it does not say who
asked. The Staff change policy skips its stages for a change an organisation's
admin made in their app (A2C), and keeps them for an operator's change, so this
mixin adds `submitted_by_admin_app` (true or false) to the context of every
request it opens: true when the caller's token was issued to an admin app
(admin_apps.py). AWE's skip_if reads it (awe_meta_data/70_staff_approval.sql).

Placed ahead of the platform's AWE integration service with the import approval
workflow (import_approval_workflow.py); a worker's call (no user token) is never
from an admin app.
"""

from __future__ import annotations

from typing import Any

from .admin_apps import CONTEXT_KEY, is_admin_app, submitted_by_admin_app


class AdminAppContextMixin:
    async def start_change_request_workflow(self, session, change_request, change_payload, *args, **kwargs):
        reset = submitted_by_admin_app.set(is_admin_app(kwargs.get("bearer_token")))
        try:
            return await super().start_change_request_workflow(session, change_request, change_payload, *args, **kwargs)
        finally:
            submitted_by_admin_app.reset(reset)

    async def start_intake_submission_workflow(self, session, submission, *args, **kwargs):
        reset = submitted_by_admin_app.set(is_admin_app(kwargs.get("bearer_token")))
        try:
            return await super().start_intake_submission_workflow(session, submission, *args, **kwargs)
        finally:
            submitted_by_admin_app.reset(reset)

    @staticmethod
    def _build_context(base: dict[str, Any], source_data, context_field_names) -> dict[str, Any]:
        from openg2p_registry_core.services.g2p_awe_integration_service import G2PAweIntegrationService

        context = G2PAweIntegrationService._build_context(base, source_data, context_field_names)
        context[CONTEXT_KEY] = bool(submitted_by_admin_app.get())
        return context
