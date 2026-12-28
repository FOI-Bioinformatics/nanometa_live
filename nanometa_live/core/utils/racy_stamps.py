"""Whether a cache entry was stored too close to its file stamps to be trusted.

A cache keyed on a file's or folder's time stamps misses a change that leaves
the stamp unchanged. On Linux the kernel stamps files from a clock that
advances once per tick (1 ms at ``CONFIG_HZ=1000``, 10 ms at 100), so a file
added within the same tick as a cached read leaves the folder's mtime where
it was: measured on 2026-12-15 in an Ubuntu 24.04 arm64 container, 400
writes into one folder gave 7 distinct folder mtimes. macOS stamps with
nanoseconds and does not show it.

The rule is git's rule for "racy" index entries: an entry whose stamps are
not clearly older than the moment its read started may describe a state
that was changing while it was read, and is read again on the next lookup.
A read that starts more than ``RACY_WINDOW_NS`` after the last change is
trusted until the folder changes again. The cost: a lookup within the window
after a change is not served from the cache, and the first read after the
window is one read more than before; a folder quiet for longer than the
window costs nothing.
The watchlist state file uses a different rule (re-read any file younger
than 2 s, ``core/watchlist/service.RACY_WINDOW_NS``), which is affordable
there because that file changes rarely; here it would bypass the caches
for most of an active run.

The window covers the gap between the kernel's coarse clock, which stamps
files, and ``time.time_ns()``, which can be ahead of it by one tick. A stamp
in the future (a network volume whose server clock is ahead) keeps the
entry untrusted until this machine's clock has passed it by the window.
"""

from __future__ import annotations

import time
from typing import Iterable, Optional

#: 50 ms: five ticks at ``CONFIG_HZ=100``, the coarsest common kernel clock.
RACY_WINDOW_NS = 50_000_000


def read_started_ns() -> int:
    """The time to record with an entry; take it BEFORE the stamps are read."""
    return time.time_ns()


def stored_too_close(stamps_ns: Iterable[Optional[int]],
                     started_ns: int) -> bool:
    """True when a stamp is not clearly older than the read that stored the
    entry, so the entry may miss a change made in the same clock tick.
    ``None`` (a path that did not exist) is never racy."""
    edge = started_ns - RACY_WINDOW_NS
    return any(s is not None and s >= edge for s in stamps_ns)
