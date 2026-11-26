import asyncio
import pytest

pytestmark = pytest.mark.unit


class Backend:
    def __init__(self):
        self.status, self.config = {}, None

    def get_status(self):
        return dict(self.status)


def _hub(main_dir):
    from nanometa_live.api.hub import StateHub
    from nanometa_live.api.session import ActiveSession
    backend = Backend()
    return StateHub(backend, ActiveSession(backend, {"main_dir": str(main_dir)})), backend


async def _never():
    return False


def test_hello_comes_first(test_datasets):
    from nanometa_live.api.events import event_stream

    async def scenario():
        hub, _ = _hub(test_datasets["single_species"])
        stream = event_stream(hub, _never)
        first = await stream.__anext__()
        await stream.aclose()
        return first, hub.subscriber_count()

    first, remaining = asyncio.run(scenario())
    assert first.type == "hello" and first.data["epoch"] == 1
    assert remaining == 0


def test_a_change_reaches_the_stream(test_datasets):
    from nanometa_live.api.events import event_stream

    async def scenario():
        hub, backend = _hub(test_datasets["single_species"])
        stream = event_stream(hub, _never)
        await stream.__anext__()
        backend.status = {"running": True}
        hub.tick()
        event = await asyncio.wait_for(stream.__anext__(), timeout=2)
        await stream.aclose()
        return event

    assert asyncio.run(scenario()).type == "run.status"


def test_heartbeat_reports_hub_age(test_datasets):
    from nanometa_live.api.events import event_stream

    async def scenario():
        hub, _ = _hub(test_datasets["single_species"])
        stream = event_stream(hub, _never, heartbeat_s=0.05)
        await stream.__anext__()
        beat = await asyncio.wait_for(stream.__anext__(), timeout=2)
        await stream.aclose()
        return beat

    beat = asyncio.run(scenario())
    assert beat.type == "heartbeat" and beat.data["hub_age_s"] >= 0


def test_a_gone_client_ends_the_stream(test_datasets):
    from nanometa_live.api.events import event_stream

    async def gone():
        return True

    async def scenario():
        hub, _ = _hub(test_datasets["single_species"])
        events = [e async for e in event_stream(hub, gone, heartbeat_s=0.05)]
        return events, hub.subscriber_count()

    events, remaining = asyncio.run(scenario())
    assert [e.type for e in events] == ["hello"]
    assert remaining == 0


def test_events_route_is_registered():
    from nanometa_live.api.app import create_api
    from nanometa_live.api.hub import StateHub
    from nanometa_live.api.session import ActiveSession
    backend = Backend()
    session = ActiveSession(backend, None)
    app = create_api(backend, session, StateHub(backend, session))
    # FastAPI 0.165 nests an included router in app.routes as one object
    # without a path; the OpenAPI schema lists every route.
    assert "/api/v1/events" in app.openapi()["paths"]
