import pytest
from fastapi.testclient import TestClient

pytestmark = pytest.mark.unit


class Backend:
    def __init__(self, status=None):
        self.status, self.config = status or {}, None

    def get_status(self):
        return dict(self.status)


def _client(main_dir=None, status=None):
    from nanometa_live.api.app import create_api
    from nanometa_live.api.hub import StateHub
    from nanometa_live.api.config_service import ConfigService
    backend = Backend(status)
    boot = {"main_dir": str(main_dir)} if main_dir else None
    session = ConfigService(boot, backend=backend)
    return TestClient(create_api(backend, session, StateHub(backend, session)))


def test_health():
    import nanometa_live
    body = _client().get("/api/v1/health").json()
    assert body == {"status": "ok", "version": nanometa_live.__version__, "api": "v1"}


def test_run_status(test_datasets):
    body = _client(test_datasets["single_species"], {"running": True}).get(
        "/api/v1/run/status").json()
    assert body["run"]["run_state"] == "ACTIVE"
    assert body["status"]["running"] is True
    assert body["epoch"] == 1


def _status_body(status):
    response = _client(None, status).get("/api/v1/run/status")
    assert response.status_code == 200
    return response.json()["status"]


def test_status_datetime_and_date_are_iso_strings():
    import datetime
    body = _status_body({
        "when": datetime.datetime(2026, 11, 26, 10, 0, 0),
        "day": datetime.date(2026, 11, 26)})
    assert body["when"] == "2026-11-26T10:00:00"
    assert body["day"] == "2026-11-26"


def test_status_set_is_a_sorted_list():
    assert _status_body({"tags": {"b", "a"}})["tags"] == ["a", "b"]


def test_status_tuple_is_a_list_and_tuple_key_a_string():
    body = _status_body({"pair": (1, 2), (1, 2): "v"})
    assert body["pair"] == [1, 2]
    assert body["(1, 2)"] == "v"


def test_status_non_finite_floats_are_null():
    body = _status_body({"a": float("nan"), "b": float("inf"), "c": 1.5})
    assert (body["a"], body["b"], body["c"]) == (None, None, 1.5)


def test_status_cycle_becomes_a_string():
    loop = {}
    loop["self"] = loop
    body = _status_body({"loop": loop})
    assert body["loop"] == {"self": "{'self': {...}}"}


def test_status_opaque_object_is_its_string(tmp_path):
    class Opaque:
        def __str__(self):
            return "opaque!"

    body = _status_body({"obj": Opaque(), "out": tmp_path})
    assert body["obj"] == "opaque!"
    assert body["out"] == str(tmp_path)


def test_status_bool_and_int_untouched():
    body = _status_body({"running": True, "completed": False, "n": 3})
    assert body["running"] is True and body["completed"] is False and body["n"] == 3


def test_status_pipeline_status_none_falls_back_to_default():
    body = _status_body({"pipeline_status": None, "running": True})
    assert body["pipeline_status"] == "stopped"
    assert body["running"] is True


def test_status_errors_as_bare_string_falls_back_to_default():
    assert _status_body({"errors": "boom"})["errors"] == []


def test_status_non_string_stop_reason_falls_back_to_default():
    assert _status_body({"stop_reason": 5})["stop_reason"] is None


def test_status_malformed_field_is_logged_once(caplog):
    import logging
    import nanometa_live.api.app as api_app
    api_app._warned_malformed_status = False
    with caplog.at_level(logging.WARNING, logger=api_app.logger.name):
        _status_body({"errors": "x"})
        _status_body({"errors": "x"})
    assert len([r for r in caplog.records if "malformed" in r.message]) == 1


# Each malformed status of the lenient-status tests above, and the ones the
# final review probed, with the header built from the fields that could be
# read: a dropped field takes the header's own default.
@pytest.mark.parametrize("status,header", [
    ({"pipeline_status": None, "running": True},
     ("green", "RUNNING", "Files processed: 0 / 0")),
    # Nothing readable is left: the header for an unknown status.
    ({"errors": "boom"},
     ("gray", "STANDBY", "Unable to determine backend status")),
    ({"stop_reason": 5},
     ("gray", "STANDBY", "Unable to determine backend status")),
    ({"running": "false", "stop_reason": "operator"},
     ("orange", "Stopped", "Run stopped (operator)")),
    ({"running": False, "pipeline_status": "error", "errors": [{"code": 1}]},
     ("red", "ERROR", "Unknown error")),
    ({"running": False, "pipeline_status": "error", "errors": None},
     ("red", "ERROR", "Unknown error")),
    ({"running": False, "pipeline_status": "error", "errors": "boom"},
     ("red", "ERROR", "Unknown error")),
    ({"running": True, "files_waiting": "12", "files_processed": 3},
     ("green", "RUNNING", "Files processed: 3 / 0")),
    ({"running": True, "files_waiting": 5, "files_processed": [3]},
     ("green", "RUNNING", "Files processed: 0 / 5")),
    ({"running": False, "pipeline_status": "completed",
      "processes_failed": "x"},
     ("blue", "Complete", "Pipeline finished successfully")),
    ({"running": False, "pipeline_status": "completed",
      "processes_failed": 2, "failed_tasks": 5},
     ("blue", "Complete",
      "Pipeline finished successfully -- 2 tasks failed (skipped)")),
], ids=["pipeline-status-none", "errors-string", "stop-reason-int",
        "running-string",
        "errors-dicts", "errors-none", "error-errors-string",
        "files-waiting-string", "files-processed-list",
        "processes-failed-string", "failed-tasks-int"])
def test_a_malformed_status_gives_a_header_not_a_500(status, header):
    response = _client(None, status).get("/api/v1/run/status")
    assert response.status_code == 200, response.text
    body = response.json()["header"]
    assert (body["color"], body["text"], body["details"]) == header


def test_a_header_that_cannot_be_built_is_the_unknown_status_header(
        monkeypatch):
    import nanometa_live.api.app as api_app
    real = api_app.header_status

    def fails_on_a_status(status, config, **kw):
        if status is not None:
            raise RuntimeError("unexpected status shape")
        return real(status, config, **kw)

    monkeypatch.setattr(api_app, "header_status", fails_on_a_status)
    response = _client(None, {"running": True}).get("/api/v1/run/status")
    assert response.status_code == 200
    header = response.json()["header"]
    assert (header["color"], header["text"], header["details"]) == (
        "gray", "STANDBY", "Unable to determine backend status")


def test_samples(test_datasets):
    body = _client(test_datasets["medium_diversity"]).get("/api/v1/samples").json()
    assert body["samples"] and "All Samples" not in [s["name"] for s in body["samples"]]


def test_verdict_has_the_three_core_fields(test_datasets):
    body = _client(test_datasets["pathogen_detected"]).get("/api/v1/verdict").json()
    assert body["results_dir"] == str(test_datasets["pathogen_detected"])
    assert {"state", "title", "subtitle"} <= set(body["verdict"])


@pytest.mark.parametrize("make_dir", ["none", "missing"])
def test_verdict_never_500(tmp_path, make_dir):
    main_dir = None if make_dir == "none" else tmp_path / "gone"
    response = _client(main_dir).get("/api/v1/verdict")
    assert response.status_code == 200
    assert response.json()["verdict"]["state"] == "STANDBY"


def test_run_status_carries_the_header(tmp_path):
    body = _client(tmp_path, {"running": False}).get("/api/v1/run/status").json()
    assert body["header"]["text"] == "STANDBY"
    assert body["header"]["color"] == "gray"


def test_verdict_carries_its_tone(tmp_path):
    body = _client(None).get("/api/v1/verdict").json()
    assert body["verdict"]["state"] == "STANDBY"
    assert body["verdict"]["tone"] == "neutral"


def test_throughput_in_run_status(test_datasets):
    body = _client(test_datasets["single_species"], {"running": True}).get(
        "/api/v1/run/status").json()
    assert body["throughput"] == {
        "state": "idle", "text": "--- reads/min --- files/min",
        "reads_per_min": None, "reads_text": "--- reads/min",
        "files_per_min": None, "files_text": "--- files/min",
        "last_data_age_s": None, "last_data_text": None, "last_data_at": None}


def _endpoint_with_view(test_datasets, steps):
    """/run/status after the hub's buffer was advanced through ``steps``."""
    from nanometa_live.api.app import create_api
    from nanometa_live.api.hub import StateHub
    from nanometa_live.api.config_service import ConfigService
    backend = Backend({"running": True})
    session = ConfigService({"main_dir": str(test_datasets["single_species"])}, backend=backend)
    hub = StateHub(backend, session)
    hub.tick()
    for now, files, reads in steps:
        hub._throughput_buffer.advance(
            {"running": True, "files_processed": files}, now, "/r",
            total_reads=reads)
    hub._throughput = hub._throughput_buffer.view()
    client = TestClient(create_api(backend, session, hub))
    return client.get("/api/v1/run/status").json()["throughput"]


def test_throughput_in_run_status_normal(test_datasets):
    body = _endpoint_with_view(test_datasets, [
        (0.0, 0, 0), (10.0, 2, 1000), (20.0, 4, 2000)])
    assert body["state"] == "normal"
    assert body["reads_per_min"] == 6000.0 and body["reads_text"] == "6,000 reads/min"
    assert body["files_per_min"] == 12.0 and body["files_text"] == "12 files/min"
    assert body["text"] == "6,000 reads/min 12 files/min"


def test_throughput_in_run_status_stalled(test_datasets):
    body = _endpoint_with_view(test_datasets, [
        (0.0, 0, 0), (10.0, 1, 100), (20.0, 1, 100), (212.0, 1, 100)])
    assert body["state"] == "stalled"
    assert body["last_data_text"] == "3m22s"
    assert body["text"] == "Throughput stalled 0 reads/min last data 3m22s"


def test_throughput_in_run_status_dates_the_stall(test_datasets):
    body = _endpoint_with_view(test_datasets, [
        (0.0, 0, 0), (10.0, 1, 100), (20.0, 1, 100), (212.0, 1, 100)])
    assert body["state"] == "stalled"
    assert body["last_data_at"] == 10.0


def test_run_status_carries_the_servers_clock(test_datasets):
    import time as _time
    before = _time.time()
    body = _client(test_datasets["single_species"], {"running": True}).get(
        "/api/v1/run/status").json()
    assert before <= body["server_time"] <= _time.time()
