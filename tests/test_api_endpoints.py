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
    from nanometa_live.api.session import ActiveSession
    backend = Backend(status)
    boot = {"main_dir": str(main_dir)} if main_dir else None
    session = ActiveSession(backend, boot)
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


def test_run_status_serialises_non_json_status_values(tmp_path):
    class Opaque:
        pass

    response = _client(None, {"out": tmp_path, "obj": Opaque(), "running": False}).get(
        "/api/v1/run/status")
    assert response.status_code == 200
    assert response.json()["status"]["out"] == str(tmp_path)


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
