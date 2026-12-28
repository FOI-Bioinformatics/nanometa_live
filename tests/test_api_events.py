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
    from nanometa_live.api.config_service import ConfigService
    backend = Backend()
    return StateHub(backend, ConfigService({"main_dir": str(main_dir)}, backend=backend)), backend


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


def test_a_configuration_change_reaches_the_stream_as_config_changed(test_datasets):
    from nanometa_live.api.events import event_stream
    from nanometa_live.api.hub import StateHub
    from nanometa_live.api.config_service import ConfigService
    main_dir = str(test_datasets["single_species"])

    async def scenario():
        backend = Backend()
        session = ConfigService({"main_dir": main_dir}, backend=backend)
        hub = StateHub(backend, session)
        stream = event_stream(hub, _never)
        await stream.__anext__()
        session.adopt_launch({"main_dir": main_dir,
                            "negative_control_samples": ["x"]})
        await asyncio.to_thread(hub.tick)
        event = await asyncio.wait_for(stream.__anext__(), timeout=2)
        await stream.aclose()
        return event, hub.snapshot().epoch, session.version

    event, epoch, version = asyncio.run(scenario())
    assert event.type == "config.changed"
    assert event.data == {"epoch": epoch, "version": version,
                          "watchlist_version": ""}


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
    from nanometa_live.api.config_service import ConfigService
    backend = Backend()
    session = ConfigService(None, backend=backend)
    app = create_api(backend, session, StateHub(backend, session))
    # FastAPI 0.165 nests an included router in app.routes as one object
    # without a path; the OpenAPI schema lists every route.
    assert "/api/v1/events" in app.openapi()["paths"]


# --------------------------------------------------------------------------- #
# The stream ends when the server is told to stop (final review, Important 5)
# --------------------------------------------------------------------------- #

def test_the_stream_ends_soon_after_the_server_is_told_to_stop(test_datasets):
    # An open stream never ends by itself, so on Ctrl-C uvicorn waited its
    # whole grace period (5 s), cancelled the task and printed the
    # CancelledError traceback, and only then was the pipeline stopped.
    from nanometa_live.api.events import event_stream

    stopping = {"now": False}

    async def scenario():
        hub, _ = _hub(test_datasets["single_species"])
        stream = event_stream(hub, _never, heartbeat_s=15.0,
                              should_stop=lambda: stopping["now"], poll_s=0.05)
        first = await stream.__anext__()
        # The signal arrives while the stream is already waiting for the
        # next event, which is where a stream spends its time.
        waiting = asyncio.ensure_future(stream.__anext__())
        await asyncio.sleep(0.2)
        assert not waiting.done()
        stopping["now"] = True
        try:
            await asyncio.wait_for(waiting, timeout=1.0)
        except StopAsyncIteration:
            return first.type, hub.subscriber_count()
        except asyncio.TimeoutError:
            pass
        return "still streaming", hub.subscriber_count()

    assert asyncio.run(scenario()) == ("hello", 0)


def test_the_events_route_hands_the_stream_the_servers_flag(test_datasets):
    # serve() puts should_exit on app.state; the route has to pass it on,
    # or the stream never learns that the server is stopping.
    import threading
    from fastapi.testclient import TestClient
    from nanometa_live.api.app import create_api
    from nanometa_live.api.hub import StateHub
    from nanometa_live.api.config_service import ConfigService

    backend = Backend()
    session = ConfigService({"main_dir": str(test_datasets["single_species"])}, backend=backend)
    app = create_api(backend, session, StateHub(backend, session))
    app.state.should_exit = lambda: True
    seen = {}

    def request():
        with TestClient(app) as client:
            response = client.get("/api/v1/events")
            seen["status"] = response.status_code
            seen["events"] = response.text.count("event:")
            seen["hello"] = response.text.count("event: hello")

    thread = threading.Thread(target=request, daemon=True)
    thread.start()
    thread.join(15.0)
    assert seen == {"status": 200, "events": 1, "hello": 1}, \
        "the stream did not end when the server's flag was set"


def test_polling_for_the_stop_does_not_shorten_the_heartbeat(test_datasets):
    from nanometa_live.api.events import event_stream

    async def scenario():
        hub, _ = _hub(test_datasets["single_species"])
        stream = event_stream(hub, _never, heartbeat_s=0.4,
                              should_stop=lambda: False, poll_s=0.05)
        await stream.__anext__()                      # hello
        beats = 0
        loop = asyncio.get_running_loop()
        end = loop.time() + 1.0
        while loop.time() < end:
            try:
                ev = await asyncio.wait_for(stream.__anext__(),
                                            timeout=end - loop.time())
            except (asyncio.TimeoutError, StopAsyncIteration):
                break
            beats += ev.type == "heartbeat"
        await stream.aclose()
        return beats

    # One per 0.4 s, not one per 0.05 s poll.
    assert 1 <= asyncio.run(scenario()) <= 3
