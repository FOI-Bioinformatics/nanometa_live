"""Tests for the readiness pure helpers (viewmodels/readiness.py) + the badge renderer."""

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from dash import Dash
import dash_bootstrap_components as dbc

from nanometa_live.app.callbacks.readiness import register_readiness
from nanometa_live.viewmodels.readiness import (
    serialize_report,
    empty_readiness_state,
    readiness_fingerprint,
    readiness_unchanged,
)
from dash_test_utils import get_callback_fn


def _fake_report(ready=True):
    check = SimpleNamespace(
        name="Kraken2 DB", passed=ready,
        severity=SimpleNamespace(value="critical"), message="db ok",
    )
    return SimpleNamespace(
        ready=ready,
        summary=lambda: {"total": 1, "passed": 1 if ready else 0,
                         "failed": 0 if ready else 1,
                         "critical_failures": 0 if ready else 1, "warnings": 0},
        checks=[check],
    )


# --------------------------------------------------------------------------- #
# serialize_report / empty_readiness_state
# --------------------------------------------------------------------------- #

def test_serialize_report():
    out = serialize_report(_fake_report(ready=True))
    assert out["ready"] is True
    assert out["error"] is None
    assert out["summary"]["total"] == 1
    assert out["checks"][0] == {
        "name": "Kraken2 DB", "passed": True, "severity": "critical", "message": "db ok",
    }
    assert "computed_at" in out


def test_empty_readiness_state():
    out = empty_readiness_state("No configuration loaded")
    assert out["ready"] is False
    assert out["error"] == "No configuration loaded"
    assert out["checks"] == []
    assert out["summary"]["total"] == 0


# --------------------------------------------------------------------------- #
# readiness_fingerprint
# --------------------------------------------------------------------------- #

def test_fingerprint_no_config():
    assert readiness_fingerprint(None) == "no-config"


def test_fingerprint_changes_with_watchlist():
    cfg = {"kraken_db": "/db"}
    fp_none = readiness_fingerprint(cfg, [])
    fp_one = readiness_fingerprint(cfg, [{"taxid": 562, "enabled": True}])
    assert fp_none != fp_one
    # disabled entries do not affect the fingerprint
    fp_disabled = readiness_fingerprint(cfg, [{"taxid": 562, "enabled": False}])
    assert fp_disabled == fp_none


def test_fingerprint_stable_for_same_inputs():
    cfg = {"kraken_db": "/db", "blast_validation": True}
    wl = [{"taxid": 1, "enabled": True}]
    assert readiness_fingerprint(cfg, wl) == readiness_fingerprint(cfg, wl)


# --------------------------------------------------------------------------- #
# readiness_unchanged
# --------------------------------------------------------------------------- #

def test_readiness_unchanged():
    a = serialize_report(_fake_report(ready=True))
    b = serialize_report(_fake_report(ready=True))   # differs only in computed_at
    assert readiness_unchanged(a, b) is True
    assert readiness_unchanged(None, b) is False
    c = serialize_report(_fake_report(ready=False))
    assert readiness_unchanged(a, c) is False


# --------------------------------------------------------------------------- #
# render_readiness_badge
# --------------------------------------------------------------------------- #

@pytest.fixture(scope="module")
def rd_app():
    app = Dash(__name__, external_stylesheets=[dbc.themes.BOOTSTRAP], suppress_callback_exceptions=True)
    register_readiness(app, MagicMock())
    return app


def test_badge_ready(rd_app):
    fn = get_callback_fn(rd_app, "readiness-badge")
    children, color, _ = fn(serialize_report(_fake_report(ready=True)))
    assert color == "success"
    assert "Ready" in str(children)


def test_badge_not_ready_critical(rd_app):
    fn = get_callback_fn(rd_app, "readiness-badge")
    children, color, _ = fn(serialize_report(_fake_report(ready=False)))
    assert color == "danger"
    assert "1 blocking" in str(children)


def test_badge_not_configured(rd_app):
    fn = get_callback_fn(rd_app, "readiness-badge")
    children, color, _ = fn(empty_readiness_state("No configuration loaded"))
    assert color == "secondary"
    assert "Not configured" in str(children)


def test_badge_checking_initial(rd_app):
    fn = get_callback_fn(rd_app, "readiness-badge")
    children, color, _ = fn({})
    assert "Checking" in str(children)
