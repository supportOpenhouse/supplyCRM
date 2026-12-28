"""Background jobs, one switch each: JOB_<NAME>=1 turns a job on. Run: python -m backend.jobs [name]  (render cron, every 10 minutes).
`python -m backend.jobs direct` = Direct Inventory's jobs (cron supply-crm-direct-crons), `... cp` = CP's status syncs
(cron supply-crm-cp-crons); a run with no argument leaves both groups out."""
import sys
import traceback
from datetime import datetime

from .services import price_checks, reminders
from .switches import enabled


def reminders_job(now: datetime | None = None) -> dict:
    """Morning before 14:00 IST, else evening (cron 04:30 and 12:30 UTC). Returns (and so prints) summary(): counts and POC names only."""
    hour = (now or datetime.now(reminders.IST)).astimezone(reminders.IST).hour
    return reminders.summary(reminders.run("morning" if hour < 14 else "evening"))


def _direct(name: str):
    """One of Direct's jobs (direct/jobs.py), imported only when it runs. A non-zero return code fails it, as in Direct's run_all_crons."""
    def job():
        from .direct import jobs as direct_jobs
        rc = getattr(direct_jobs, name)()
        if rc:
            raise RuntimeError(f"{name} exited {rc}")
        return "done"
    return job


def _cp(name: str):
    """One of CP's syncs (cp/jobs.py), imported only when it runs."""
    def job():
        from .cp import jobs as cp_jobs
        getattr(cp_jobs, name)()   # raises when the sync could not run
        return "done"
    return job


# A group runs its enabled jobs in this order. Direct's: as in its run_all_crons. CP's: as on its board load.
GROUPS = {"direct": [f"direct_{n}" for n in ("supply_sync", "assign_missing", "backfill_locality", "ai_call_push", "meeting_calls")],
          "cp": [f"cp_{n}" for n in ("visit_completed_sync", "unit_details_sync", "status_sync")]}

JOBS = {"price_checks": price_checks.save_new, "reminders": reminders_job,
        **{n: _direct(n.removeprefix("direct_")) for n in GROUPS["direct"]},
        **{n: _cp(n.removeprefix("cp_")) for n in GROUPS["cp"]}}


def main(argv: list[str]) -> int:
    group = GROUPS.get(argv[0]) if argv else None
    if argv and not group and argv[0] not in JOBS:
        print(f"unknown job {argv[0]!r}; known: {', '.join([*JOBS, *GROUPS])}")
        return 2
    if group:
        names = group
    elif argv:
        if not enabled(argv[0]):
            print(f"{argv[0]}: not enabled (set JOB_{argv[0].upper()}=1), not run")
            return 2
        names = argv[:1]
    else:
        names = [n for n in JOBS if not any(n in g for g in GROUPS.values())]
    names = [n for n in names if enabled(n)]
    if not names:
        print("no job enabled (set JOB_<NAME>=1), nothing run")
        return 0 if group else 1   # a group's jobs are all off until their swap day: not a failure
    failed = 0
    for name in names:
        try:
            print(f"{name}: {JOBS[name]()}")
        except Exception:
            failed += 1
            print(f"{name}: FAILED\n{traceback.format_exc()}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
