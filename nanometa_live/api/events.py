"""Event stream: turns a hub subscription into an async sequence of events."""

import asyncio
from typing import AsyncIterator, Awaitable, Callable

from nanometa_live.api.hub import Event, StateHub


async def event_stream(
    hub: StateHub,
    is_disconnected: Callable[[], Awaitable[bool]],
    *, heartbeat_s: float = 15.0,
) -> AsyncIterator[Event]:
    """Yield ``hello``, then each hub event; a heartbeat when idle.

    A reconnecting client is not replayed missed events: it receives ``hello`` and
    refetches what it shows. Event ids are unique but may arrive slightly
    out of order, so nothing here filters or reorders by id.

    The subscription is released in ``finally``, which also runs when the
    generator is closed from outside or cancelled.
    """
    # snapshot() can read files and runs the first tick; keep it off the loop.
    # It is read before subscribing so the first tick's change events, which
    # the epoch in ``hello`` already covers, are not queued behind ``hello``.
    # A change between the snapshot and the subscription is covered by the
    # client's refetch after ``hello``.
    snap = await asyncio.to_thread(hub.snapshot)
    sub = hub.subscribe(asyncio.get_running_loop())
    try:
        yield hub.make_event("hello", {"epoch": snap.epoch, "api": "v1"})
        while True:
            event = await sub.get(heartbeat_s)
            if event is not None:
                yield event
                continue
            if await is_disconnected():
                return
            yield hub.make_event(
                "heartbeat", {"hub_age_s": hub.last_tick_age()})
    finally:
        hub.unsubscribe(sub)
