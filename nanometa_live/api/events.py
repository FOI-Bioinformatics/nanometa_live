"""Event stream: turns a hub subscription into an async sequence of events."""

import asyncio
from typing import AsyncIterator, Awaitable, Callable, Optional

from nanometa_live.api.event_types import Event
from nanometa_live.api.hub import StateHub


async def event_stream(
    hub: StateHub,
    is_disconnected: Callable[[], Awaitable[bool]],
    *, heartbeat_s: float = 15.0,
    should_stop: Optional[Callable[[], bool]] = None,
    poll_s: float = 1.0,
) -> AsyncIterator[Event]:
    """Yield ``hello``, then each hub event; a heartbeat when idle.

    ``should_stop`` is asked at most every ``poll_s`` seconds and ends the
    stream when it answers true. The server passes "am I shutting down":
    an open stream never ends by itself, so without it a Ctrl-C waited the
    whole shutdown grace period, cancelled this task with a traceback, and
    only then reached the handler that stops the pipeline.

    A reconnecting client is not replayed missed events: it receives ``hello`` and
    refetches what it shows. Events published by a hub tick reach each
    subscriber in the order they were made; ``hello``, ``heartbeat`` and
    ``resync`` are made by a stream for its own client and their ids
    interleave with the hub's. Ids serve for de-duplication and logging,
    so nothing here filters or reorders by id.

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
        wait = heartbeat_s if should_stop is None else min(poll_s, heartbeat_s)
        idle = 0.0
        while True:
            if should_stop is not None and should_stop():
                return
            event = await sub.get(wait)
            if event is not None:
                idle = 0.0
                yield event
                continue
            idle += wait
            if idle < heartbeat_s:
                continue
            idle = 0.0
            if await is_disconnected():
                return
            yield hub.make_event(
                "heartbeat", {"hub_age_s": hub.last_tick_age()})
    finally:
        hub.unsubscribe(sub)
