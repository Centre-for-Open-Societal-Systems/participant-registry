import sys as _sys

__version__ = "1.0.3"
__variant__ = "da"

# The celery worker imports this package (REGISTRY_EXTENSION_MODULE) but never
# runs the extension Initializer, and from platform 1.2 its own Initializer
# builds core's domain factory instead of ours. Build ours in every pool process
# once the worker is set up: it registers the platform components the worker
# leaves out and registers the DA import approval workflow service. The DA intake
# service (da_intake_guard.py) goes in front of the platform's here too: a file
# row and a DA Services push are saved and submitted by the worker, so the
# submit-step checks (required fields; one email and one phone number per
# person, with the lock that makes two rows of one value take turns) run there
# as they do in the staff API. All steps are idempotent.
if "openg2p_registry_celery_worker" in _sys.modules:
    from celery.signals import worker_process_init as _worker_process_init

    @_worker_process_init.connect(weak=False)
    def _set_up_da_worker(**_kwargs):
        from .register_domain.factory import G2PRegisterDomainFactory
        from .register_domain.services.da_intake_guard import install_da_intake_guard

        G2PRegisterDomainFactory()
        install_da_intake_guard()

    # After the platform's task that gives a record its ID, in this order:
    # a first Bank Admin entered with the bank gets the bank's ORG- ID, and a
    # person registered with an ORG- ID the link to that organisation
    # (organisation_link.py); an approved organisation is set up as a partner
    # and gets its partner_id (partner_setup.py); each staff member of a set-up
    # organisation gets their Keycloak account (keycloak_users.py). The link
    # also runs when the worker starts, for the staff registered before it.
    # Partner setup and the accounts also run on a timer, for what failed. Each is off
    # unless switched on (PARTNER_SETUP_ENABLED, STAFF_KEYCLOAK_USERS_ENABLED).
    from celery.signals import task_postrun as _task_postrun
    from celery.signals import worker_ready as _worker_ready

    @_task_postrun.connect(weak=False)
    def _after_id_task(sender=None, **_kwargs):
        from . import keycloak_users, organisation_link, partner_setup

        name = getattr(sender, "name", "")
        if name in organisation_link.TRIGGER_TASKS:
            organisation_link.run_quietly()
        if name in partner_setup.TRIGGER_TASKS:
            partner_setup.run_quietly()
        if name in keycloak_users.TRIGGER_TASKS:
            keycloak_users.run_quietly()

    @_worker_ready.connect(weak=False)
    def _retry_timers(**_kwargs):
        from . import keycloak_users, organisation_link, partner_setup

        organisation_link.run_quietly()
        partner_setup.start_retry_timer()
        keycloak_users.start_retry_timer()
