"""Send switches: SEND_<CHANNEL>=1 turns a channel on; the Supply Forms channels are always on on our Render web service. Every send goes through route()."""
import os

from . import config

CHANNELS = ("whatsapp", "gmail", "calendar", "bonvoice")
TEST_UIDS = frozenset({"OHGC1001", "OHGD1818"})


def allowed(channel: str) -> bool:
    if channel not in CHANNELS:
        raise ValueError(f"unknown channel {channel!r}")
    return (config.LIVE_WEB and channel != "bonvoice") or os.environ.get(f"SEND_{channel.upper()}") == "1"


def route(channel: str, to: str, uid: str) -> str | None:
    """Where to send: None = don't send. Test flats always go to TEST_<CHANNEL>_TO (None when unset), never the real recipient."""
    if not allowed(channel):
        return None
    if (uid or "").strip().upper() in TEST_UIDS:
        return os.environ.get(f"TEST_{channel.upper()}_TO") or None
    return to or None
