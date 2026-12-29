"""A staff record holds its organisation twice: the ORG- ID and the platform's link.

A bank's first Bank Admin is entered in the Organisation registration form
(meta_data/zz-org/10_org_register.sql, section org_admin_section_05). The Staff
register's master register is the Organisation register, so the platform links
that staff record to the organisation of the same submission
(link_internal_record_id) and writes both to their registers when the submission
is approved. The organisation has a temporary ID (TEMP-...) until the platform's
worker allocates its ORG- ID (functional_id_allocation_worker), so the staff
record's organisation_id, the ORG- ID A2C reads, is filled in here, from the link.

Everyone else is registered with the ORG- ID (the Staff form, a file, A2C) and the
platform leaves their link empty. It finds an organisation's staff by that link
only: the Staff tab of the record page, and an export of organisations. So the
link is filled in here too, from the ORG- ID.

Run by the celery worker after each task that allocates or updates functional
IDs (the package's task_postrun hook); the admin's own may finish first. Also run
when the worker starts, for the records registered before this was done. Only an
ORG- ID is copied, and only over an empty or a temporary one; a link that is
there is never replaced.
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

LINK_SQL = (
    'UPDATE "public"."g2p_register_staffs" s SET "link_internal_record_id" = o."internal_record_id" '
    'FROM "public"."g2p_register_organisations" o '
    'WHERE s."organisation_id" = o."functional_record_id" '
    "AND COALESCE(s.\"link_internal_record_id\", '') = '' "
    "AND o.\"functional_record_id\" LIKE 'ORG-%'"
)


def fill(engine) -> tuple[int, int]:
    """Fill in what a staff record lacks: how many got their ORG- ID, how many their link."""
    with engine.begin() as conn:
        return conn.execute(text(FILL_SQL)).rowcount or 0, conn.execute(text(LINK_SQL)).rowcount or 0


def run_quietly() -> None:
    """One run from the worker; never raises into the task, or the start, that triggered it."""
    try:
        from openg2p_registry_celery_worker.engine import Engine

        ids, links = fill(Engine.get_engine())
        if ids or links:
            _logger.info("Organisation link: filled the ORG- ID of %d and the link of %d staff record(s)", ids, links)
    except Exception as error:  # noqa: BLE001
        _logger.error("Organisation link: run failed: %s", error)
