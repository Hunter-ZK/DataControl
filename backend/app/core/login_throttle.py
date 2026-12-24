"""Bounded process-local login admission; not distributed account lockout."""
from __future__ import annotations

from collections import OrderedDict, deque
from threading import Lock
from time import monotonic

WINDOW_SECONDS = 60
MAX_PER_SOURCE = 20
MAX_SOURCES = 2048
_lock = Lock()
_attempts = OrderedDict()


def admit(source, *, shared_exit=False):
    from backend.app.core.shared_login_limit import SHARED_EXIT_LIMIT
    stamp = monotonic()
    with _lock:
        # Retain bounded source state. Existing sources cannot bypass their limit
        # by changing username; a full map refuses unknown sources until expiry.
        for key in list(_attempts):
            bucket = _attempts[key]
            while bucket and bucket[0] <= stamp - WINDOW_SECONDS:
                bucket.popleft()
            if not bucket:
                del _attempts[key]
        if source not in _attempts and len(_attempts) >= MAX_SOURCES:
            return False
        bucket = _attempts.setdefault(source, deque())
        if len(bucket) >= (SHARED_EXIT_LIMIT if shared_exit else MAX_PER_SOURCE):
            return False
        bucket.append(stamp)
        return True
