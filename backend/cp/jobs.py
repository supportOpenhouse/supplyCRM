"""CP's three status syncs as jobs: `python -m backend.jobs cp`, each off until JOB_CP_<NAME>=1.

CP runs all three on its board load (routes/admin.py, copied; the same switches gate them there) and only the status one
on a cron (its cron_sync_cp_status.py, every 5 minutes). That entrypoint calls Config.validate() and init_pools() first:
neither is needed here, our pools open on first use and validate() is for the partner side (CP_PARTNER_API, cp.register).

The copied functions log and swallow their own errors and return 0, so a job fails here when one was logged.
"""
import logging

log = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")   # CP's cron's


class _Errors(logging.Handler):
    def __init__(self):
        super().__init__(logging.ERROR)
        self.seen = False

    def emit(self, record):
        self.seen = True


def _run(func: str, tag: str) -> int:
    """0 on success, like a cron's exit code; raises when the sync could not run."""
    from .routes import admin
    if not admin.properties_configured():   # CP returns 0 here: a cron set up without it must not look green
        raise RuntimeError("PROPERTIES_DB_URL is not set")
    errors = _Errors()
    admin.log.addHandler(errors)
    try:
        updated = getattr(admin, func)()
    finally:
        admin.log.removeHandler(errors)
    if errors.seen:
        raise RuntimeError(f"{func} failed (logged above)")
    log.info("[%s] done — updated %d submission(s)", tag, updated)
    return 0


def visit_completed_sync() -> int:
    return _run("_sync_visit_completed_from_properties", "cron_sync_visit_completed")


def unit_details_sync() -> int:
    return _run("_sync_unit_details_from_properties", "cron_sync_unit_details")


def status_sync() -> int:
    return _run("_sync_status_from_cp_inventory", "cron_sync_cp_status")
