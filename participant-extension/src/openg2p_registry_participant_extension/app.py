# ruff: noqa: E402
import asyncio
import logging

from .config import Settings

_config = Settings.get_config()

from openg2p_fastapi_common.app import Initializer as BaseInitializer
from openg2p_fastapi_common.context import dbengine
from openg2p_registry_core.app import Initializer as CoreInitializer

from .register_domain.factory import G2PRegisterDomainFactory
from .register_domain.models import (
    G2PIntakeFormOrganisation,
    G2PIntakeFormStaff,
    G2PRegisterHistoryOrganisation,
    G2PRegisterHistoryStaff,
    G2PRegisterOrganisation,
    G2PRegisterStaff,
)
from .register_domain.services import (
    G2PRegisterDomainServiceOrganisation,
    G2PRegisterDomainServiceStaff,
    install_da_attribute_value_validator,
    install_da_awe_proxy_service,
    install_da_change_request_service,
    install_da_import_approval_workflow,
    install_da_intake_guard,
)

from .schema_migration import add_missing_mapped_columns
from .startup_migration import LOCK_TIMEOUT, migrate, retry_on_lock_timeout, unique_active_on, unique_fayda_on

_logger = logging.getLogger(_config.logging_default_logger_name)


class Initializer(BaseInitializer):
    def initialize(self, **kwargs):
        super().initialize()
        CoreInitializer().initialize()

        # The temporary in-process workarounds for platform gaps, all in one
        # module; see register_domain/temporary_platform_overrides.py.
        from .register_domain.temporary_platform_overrides import install_temporary_platform_overrides

        install_temporary_platform_overrides()

        # File import / partner ingestion: open the approval workflow with a
        # service token, since no user token exists. Approval itself stays
        # with the approvers. See services/import_approval_workflow.py.
        install_da_import_approval_workflow()

        # A change request is approved only through its approval task.
        # See services/direct_approval.py.
        install_da_change_request_service()

        # A code the openg2p-data pack renamed (GENDER MALE -> Male) passes the
        # platform's coded-value check as its list has it. See
        # services/renamed_code_validator.py.
        install_da_attribute_value_validator()

        # A form cannot be saved with its required fields left out or sent for
        # approval incomplete; required = widget-required in the register
        # metadata. See services/da_intake_guard.py.
        install_da_intake_guard()

        # A rejection carries a remark: the staff API refuses a reject decision
        # without a comment. See services/reject_needs_comment.py.
        install_da_awe_proxy_service()

        G2PRegisterDomainFactory()
        G2PRegisterDomainServiceOrganisation()
        G2PRegisterDomainServiceStaff()

    async def fastapi_app_startup(self, app):
        # Also run the idempotent migration on startup, not only on the CLI
        # `migrate` step: a deployment that overrides the container command can
        # skip that step and would then serve against a stale schema. Runs here
        # (inside the ASGI lifespan's event loop) rather than in initialize(),
        # which can fire more than once per process.
        await self._migrate_extension_tables()

    def migrate_database(self, args):
        asyncio.run(self._migrate_extension_tables())

    async def _migrate_extension_tables(self):
        _logger.info("Migrating extension tables")

        await G2PRegisterOrganisation.create_migrate()
        await G2PRegisterHistoryOrganisation.create_migrate()
        await G2PIntakeFormOrganisation.create_migrate()
        await G2PRegisterStaff.create_migrate()
        await G2PRegisterHistoryStaff.create_migrate()
        await G2PIntakeFormStaff.create_migrate()

        # Add-only: any mapped column a table created by an older release lacks.
        # The catalog is read first; an ALTER runs only for a missing column,
        # with a lock timeout and retries (see startup_migration.py).
        models = [
            G2PRegisterOrganisation,
            G2PRegisterHistoryOrganisation,
            G2PIntakeFormOrganisation,
            G2PRegisterStaff,
            G2PRegisterHistoryStaff,
            G2PIntakeFormStaff,
        ]
        await retry_on_lock_timeout(
            lambda: add_missing_mapped_columns(dbengine.get(), models, lock_timeout=LOCK_TIMEOUT)
        )

        # Columns, defaults, indexes and triggers added after the first release,
        # then the data backfills: only what is missing, never waiting on a
        # table lock without limit. See startup_migration.py.
        # One active record per Fayda ID in the Staff register, and one per TIN in the Organisation register.
        unique_fayda_on(G2PRegisterStaff.__tablename__)
        unique_active_on(G2PRegisterOrganisation.__tablename__, "tin")
        await migrate(dbengine.get())
