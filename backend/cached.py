"""A value that is slow to load, kept in memory and refreshed behind the reader's back.

Younger than `minutes`: returned as it is. Up to 3x that: returned at once while a background thread loads a new one.
Older still (nobody has looked for a while), or never loaded: the caller waits for a fresh one. One per worker process.
"""
from __future__ import annotations

import logging
import threading
import time
from typing import Callable

log = logging.getLogger(__name__)


def in_background(fn: Callable) -> None:
    def run():
        try:
            fn()
        except Exception:
            log.exception("background refresh failed; the last good data stays until it is too old")
    threading.Thread(target=run, daemon=True).start()


class Cached:
    def __init__(self, load: Callable, minutes: float):
        self._load, self._ttl = load, minutes * 60
        self._value, self._at = None, 0.0
        self._loading, self._swap = threading.Lock(), threading.Lock()

    def get(self):
        age = time.time() - self._at
        if age > self._ttl * 3:
            self.refresh()
        elif age > self._ttl and not self._loading.locked():
            in_background(self.refresh)
        return self._value

    def refresh(self) -> None:
        asked = time.time()
        with self._loading:
            if self._at >= asked:               # someone else loaded it while we waited
                return
            value = self._load()
            with self._swap:
                self._value, self._at = value, time.time()

    def replace(self, old, new) -> None:
        """Put `new` in place of `old`, unless a refresh got there first."""
        with self._swap:
            if self._value is old:
                self._value = new
