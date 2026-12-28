"""GET /api/v1/run/readiness.

The route serialises the readiness result the state hub read from the
readiness service, and states what the server-side Start gate
(``readiness_blocks_start``) would answer for it, so a client never decides
on its own whether a run may start.
"""

from typing import get_args

import pytest
from fastapi.testclient import TestClient

from nanometa_live.app.utils.start_gate import (
    NOT_CHECKED_MESSAGE,
    readiness_blocks_start,
)
from nanometa_live.core.workflow.readiness_checker import Severity

pytestmark = pytest.mark.unit


class Backend:
    def __init__(self):
        self.status, self.config = {}, None

    def get_status(self):
        return dict(self.status)


def _client(service, boot=None):
    from nanometa_live.api.app import create_api
    from nanometa_live.api.hub import StateHub
    from nanometa_live.api.config_service import ConfigService
    backend = Backend()
    session = ConfigService(boot, backend=backend)
    hub = StateHub(backend, session, readiness=service)
    return TestClient(create_api(backend, session, hub))


@pytest.fixture
def service():
    from nanometa_live.viewmodels.readiness import ReadinessService
    return ReadinessService()


@pytest.fixture
def client(service):
    return _client(service)


def _state(checks, computed_at=5000.0, error=None):
    failed = [c for c in checks if not c["passed"]]
    critical = [c for c in failed if c["severity"] == "critical"]
    return {
        "ready": not critical,
        "summary": {"total": len(checks), "passed": len(checks) - len(failed),
                    "failed": len(failed),
                    "critical_failures": len(critical),
                    "warnings": len(failed) - len(critical)},
        "checks": checks,
        "computed_at": computed_at,
        "error": error,
    }


_DB_MISSING = {"name": "Kraken2 Database", "passed": False,
               "severity": "critical",
               "message": "Database not found at /db"}
_DB_OK = {"name": "Kraken2 Database", "passed": True, "severity": "critical",
          "message": "Database found"}
_DOCKER_WARN = {"name": "Docker", "passed": False, "severity": "warning",
                "message": "Docker is not running"}


def test_not_checked_blocks_start_with_the_gate_message(client):
    body = client.get("/api/v1/run/readiness").json()
    assert body["checked"] is False and body["blocks_start"] == [NOT_CHECKED_MESSAGE]
    assert body["ready"] is False
    assert body["checks"] == []
    assert body["computed_at"] is None
    assert body["error"] is None


def test_critical_failure_is_named_as_the_gate_names_it(client, service):
    state = _state([_DB_MISSING, _DOCKER_WARN])
    assert service.adopt(state, "fp")
    body = client.get("/api/v1/run/readiness").json()
    assert body["checked"] is True
    assert body["ready"] is False
    assert body["blocks_start"] == readiness_blocks_start(state, {})
    assert body["blocks_start"] == ["Kraken2 Database: Database not found at /db"]
    assert body["summary"] == {"total": 2, "passed": 0, "failed": 2,
                               "critical_failures": 1, "warnings": 1}
    assert body["checks"] == [_DB_MISSING, _DOCKER_WARN]
    assert body["computed_at"] == 5000.0


def test_ready_state(client, service):
    assert service.adopt(_state([_DB_OK, _DOCKER_WARN]), "fp")
    body = client.get("/api/v1/run/readiness").json()
    assert body["ready"] is True
    assert body["blocks_start"] == []
    assert body["checks"][1]["message"] == "Docker is not running"


def test_an_errored_check_is_reported_as_the_gate_reports_it(client, service):
    state = _state([], error="docker info hung")
    state["ready"] = False
    assert service.adopt(state, "fp")
    body = client.get("/api/v1/run/readiness").json()
    assert body["checked"] is True
    assert body["error"] == "docker info hung"
    assert body["blocks_start"] == ["Readiness check failed: docker info hung"]


def test_the_operator_override_is_applied_as_the_gate_applies_it(service):
    client = _client(service, {"start_without_readiness": True})
    body = client.get("/api/v1/run/readiness").json()
    assert body["checked"] is False
    assert body["blocks_start"] == []


def test_severity_literal_matches_the_checker():
    from nanometa_live.api.models import SeverityName
    assert set(get_args(SeverityName)) == {s.value for s in Severity}


@pytest.mark.parametrize("bad", [
    {"severity": "fatal"}, {"message": None}, {"name": None}])
def test_a_malformed_adopt_attempt_leaves_the_route_answering(client, service, bad):
    good = _state([_DB_OK])
    assert service.adopt(good, "fp")
    malformed = _state([dict(_DB_OK, **bad)], computed_at=6000.0)
    assert service.adopt(malformed, "fp") is False
    response = client.get("/api/v1/run/readiness")
    assert response.status_code == 200
    assert response.json()["checks"] == [_DB_OK]


def test_a_malformed_first_adopt_leaves_readiness_not_checked(client, service):
    malformed = _state([_DB_OK])
    malformed["checks"] = "Kraken2 Database"
    assert service.adopt(malformed, "fp") is False
    response = client.get("/api/v1/run/readiness")
    assert response.status_code == 200
    assert response.json()["checked"] is False
