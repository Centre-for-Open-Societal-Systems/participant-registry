"""The ORG- ID of a staff record that was entered with its organisation.

A bank's first Bank Admin is entered in the Organisation registration form
(meta_data/zz-org/10_org_register.sql, section org_admin_section_05). The Staff
register's master register is the Organisation register, so the platform links
that staff record to the organisation of the same submission
(link_internal_record_id) and writes both to their registers when the submission
is approved. The organisation's ORG- ID does not exist then: the platform's
worker allocates it afterwards (functional_id_allocation_worker), and the
organisation has a temporary ID (TEMP-...) until then. So the staff record's
organisation_id, the ORG- ID A2C reads, is filled in here, from the link, once
the organisation has its ORG- ID.

Run by the celery worker after each task that allocates or updates functional
IDs (the package's task_postrun hook). The admin's own ID task may finish before
the organisation's: only an ORG- ID is copied, never the temporary one. It
writes an organisation_id that is empty, or a temporary one that an earlier
version copied, so running it again changes nothing.
"""

import logging

from sqlalchemy import text

_logger = logging.getLogger("organisation-link")

# The platform's worker tasks after which a record may have its functional ID.
TRIGGER_TASKS = frozenset({"functional_id_allocation_worker", "functional_id_updation_worker"})

FILL_SQL = (
    'UPDATE "public"."g2p_register_staffs" s SET "organisation_id" = o."functional_record_id" '
    'FROM "public"."g2p_register_organisations" o '
    'WHERE s."link_internal_record_id"::text = o."internal_record_id"::text '
    "AND (COALESCE(s.\"organisation_id\", '') = '' OR s.\"organisation_id\" LIKE 'TEMP-%') "
    "AND o.\"functional_record_id\" LIKE 'ORG-%'"
)


def fill(engine) -> int:
    """Fill in the ORG- ID of linked staff records; how many were filled."""
    with engine.begin() as conn:
        return conn.execute(text(FILL_SQL)).rowcount or 0


def run_quietly() -> None:
    """One run from the worker; never raises into the task that triggered it."""
    try:
        from openg2p_registry_celery_worker.engine import Engine

        filled = fill(Engine.get_engine())
        if filled:
            _logger.info("Organisation link: filled the ORG- ID of %d staff record(s)", filled)
    except Exception as error:  # noqa: BLE001
        _logger.error("Organisation link: run failed: %s", error)
