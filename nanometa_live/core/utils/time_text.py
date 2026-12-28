"""A moment as the interface words it: the time, with its date unless it is
today's. A time alone let a run of last week read as one of this morning
(operator review of 2026-12-24)."""
import time
from typing import Optional


def moment(at: float, now: Optional[float] = None) -> str:
    """``HH:MM:SS`` today, else ``YYYY-MM-DD HH:MM:SS``; local time."""
    then = time.localtime(at)
    today = time.localtime(time.time() if now is None else now)
    same_day = then[:3] == today[:3]
    return time.strftime("%H:%M:%S" if same_day else "%Y-%m-%d %H:%M:%S", then)
