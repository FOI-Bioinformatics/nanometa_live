import pytest
from unittest.mock import MagicMock
from fastapi.testclient import TestClient

pytestmark = pytest.mark.unit


def test_health():
    import nanometa_live
    from nanometa_live.api.app import create_api
    from nanometa_live.api.session import ActiveSession
    backend = MagicMock()
    client = TestClient(create_api(backend, ActiveSession(backend)))
    body = client.get("/api/v1/health").json()
    assert body == {"status": "ok", "version": nanometa_live.__version__, "api": "v1"}
