"""One switch per job: JOB_<NAME>=1 turns it on. Its own module so code guarded by a switch doesn't import the job runner."""
import os


def enabled(name: str) -> bool:
    return os.environ.get(f"JOB_{name.upper()}") == "1"
