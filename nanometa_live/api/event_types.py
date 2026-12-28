"""The events of the stream: their types and the record of one."""

from dataclasses import dataclass

from nanometa_live.api.jobs import JOB_EVENT_TYPES

#: Published when an alert was acknowledged, in either interface (data
#: ``{}``). It is no change of results: the verdict, the cards and their
#: counts are what they were.
ACKNOWLEDGED_EVENT = "alerts.acknowledged"

#: Every event type the hub publishes or a stream makes. ``Event`` refuses any
#: other type, so a new one cannot be emitted without being added here. The
#: browser clients (``app/assets/sse_client.js`` and
#: ``frontend/src/api/events.ts``) list the same types and drop any other;
#: ``tests/test_frontend_contract.py`` compares the three lists.
HUB_EVENT_TYPES = frozenset({
    "hello", "run.status", "results.changed", "config.changed",
    "samples.changed", "verdict.changed", "readiness.changed", "resync",
    "heartbeat", ACKNOWLEDGED_EVENT,
}) | JOB_EVENT_TYPES


@dataclass(frozen=True)
class Event:
    id: int
    type: str   # one of HUB_EVENT_TYPES
    data: dict

    def __post_init__(self):
        if self.type not in HUB_EVENT_TYPES:
            raise ValueError(f"unknown event type {self.type!r}; add it to HUB_EVENT_TYPES "
                             "and to both browser clients")
