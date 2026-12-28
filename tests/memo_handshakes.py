"""Handshakes for the concurrency tests of the per-key memos.

The notices memo (``viewmodels.notices``) and the sample-table memo
(``viewmodels.dashboard``) hold one lock per key in flight. ``ArrivalLocks`` lets a test order
threads by events instead of by sleeps and elapsed time:

- ``ArrivalLocks`` replaces a memo's dict of in-flight locks and counts the
  readers that have reached a key's lock (``wait_for``), so a test can hold
  a computation until every reader is queued behind it.

A timeout is only the bound of a failing run; a passing run never waits
for one.
"""

import threading

TIMEOUT_S = 10.0


class _CountingLock:
    def __init__(self, lock, owner):
        self._lock, self._owner = lock, owner

    def __enter__(self):
        with self._owner.cond:
            self._owner.arrived += 1
            self._owner.cond.notify_all()
        self._lock.acquire()
        return self

    def __exit__(self, *exc):
        self._lock.release()
        return False


class ArrivalLocks(dict):
    """A dict of in-flight locks that counts arrivals at them."""

    def __init__(self):
        super().__init__()
        self.cond = threading.Condition()
        self.arrived = 0

    def setdefault(self, key, default=None):
        if key not in self:
            super().__setitem__(key, _CountingLock(default, self))
        return self[key]

    def wait_for(self, n: int) -> bool:
        with self.cond:
            return self.cond.wait_for(lambda: self.arrived >= n, TIMEOUT_S)
