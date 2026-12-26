"""Direct's code imports these from `..db`: our pools, same names."""
from .. import db as _db
from ..db import get_conn, get_props_conn  # noqa: F401
from . import config


def get_cp_conn():
    """As Direct's: None when CP_DB_URL is unset (cp_match.py checks for it)."""
    return _db.get_cp_conn() if config.CP_DB_URL else None


def get_meetings_conn():
    """As Direct's: None when MEETINGS_DATABASE_URL is unset (the meeting-calls job just skips)."""
    return _db.get_meetings_conn() if config.MEETINGS_DATABASE_URL else None
