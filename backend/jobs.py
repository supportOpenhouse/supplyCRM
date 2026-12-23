"""Background jobs, one switch each: JOB_<NAME>=1 turns a job on. Run: python -m backend.jobs [name]  (render cron, every 10 minutes)."""
import os
import sys
import traceback
from datetime import datetime

from .services import price_checks, reminders


def reminders_job(now: datetime | None = None) -> dict:
    """Morning before 14:00 IST, else evening (cron 04:30 and 12:30 UTC). Returns (and so prints) summary(): counts and POC names only."""
    hour = (now or datetime.now(reminders.IST)).astimezone(reminders.IST).hour
    return reminders.summary(reminders.run("morning" if hour < 14 else "evening"))


JOBS = {"price_checks": price_checks.save_new, "reminders": reminders_job}


def enabled(name: str) -> bool:
    return os.environ.get(f"JOB_{name.upper()}") == "1"


def main(argv: list[str]) -> int:
    if argv and argv[0] not in JOBS:
        print(f"unknown job {argv[0]!r}; known: {', '.join(JOBS)}")
        return 2
    names = argv[:1] or list(JOBS)
    if argv and not enabled(argv[0]):
        print(f"{argv[0]}: not enabled (set JOB_{argv[0].upper()}=1), not run")
        return 2
    names = [n for n in names if enabled(n)]
    if not names:
        print("no job enabled (set JOB_<NAME>=1), nothing run")
        return 1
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
