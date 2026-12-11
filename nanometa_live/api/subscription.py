"""A client's queue of hub events (one per open event stream)."""

import asyncio
from typing import TYPE_CHECKING, Callable, Optional

if TYPE_CHECKING:
    from nanometa_live.api.event_types import Event


class Subscription:
    """One client's queue of events, owned by that client's event loop.

    The hub thread never touches the queue directly: it schedules
    ``_deliver`` on the loop with ``call_soon_threadsafe``, so publishing
    never blocks and the queue is only used from its own loop.
    """

    def __init__(self, loop: asyncio.AbstractEventLoop, maxsize: int,
                 make_resync: Callable[[], "Event"]):
        self.loop = loop
        self._queue: "asyncio.Queue[Event]" = asyncio.Queue(maxsize=maxsize)
        self._make_resync = make_resync

    def _deliver(self, event: "Event") -> None:
        """Queue ``event``; on a full queue, replace its contents by one resync."""
        try:
            self._queue.put_nowait(event)
        except asyncio.QueueFull:
            while True:
                try:
                    self._queue.get_nowait()
                except asyncio.QueueEmpty:
                    break
            self._queue.put_nowait(self._make_resync())

    async def get(self, timeout: float) -> Optional["Event"]:
        """The next event, or None when ``timeout`` seconds pass without one."""
        try:
            return await asyncio.wait_for(self._queue.get(), timeout)
        except asyncio.TimeoutError:
            return None
