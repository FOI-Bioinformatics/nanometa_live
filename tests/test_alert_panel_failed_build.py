"""A failed alert-panel build keeps what the verdict decided.

Final review of plan 3b, finding I2. A build that raised returned
``EMPTY_ALERT_PANEL`` with the error, in the view and in Dash. That dropped
``action_required`` and ``above_threshold``, which the Pathogen Report's
tone reads, so the dialog of an organism under ACTION REQUIRED read amber
(or grey); and an alert card's click, on a database whose taxids are not
NCBI's, gave the sentence for a card the panel no longer shows. The error
panel now holds the identity sets of the verdict's hits, and an alert click
while the panel could not be built is an error report that names the
failure.
"""

from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from nanometa_live.viewmodels.alerts import entry_identity
from tests.test_viewmodels_pathogen_report import (  # noqa: F401
    _config, _dash_outputs, _dash_texts, _panel, _report, _row_report, tree,
)

pytestmark = pytest.mark.unit

#: F. tularensis: critical, 966 reads across samples, ACTION REQUIRED.
TULARENSIS = entry_identity(263, None)
FAILURE = "validation lookup gone"


def _failing_build():
    """The validation lookup the build reads raises (as an unreadable
    validation_results.json would make it)."""
    from nanometa_live.app.tabs import dashboard_helpers
    return patch.object(dashboard_helpers, "_load_validation_lookup",
                        side_effect=RuntimeError(FAILURE))


def _non_ncbi(monkeypatch):
    monkeypatch.setattr(
        "nanometa_live.core.taxonomy.database_profile."
        "loaded_database_taxids_are_ncbi", lambda: False)


def _tularensis_key(tree):
    [card] = [c for c in _panel(tree).cards if c.taxid == 263]
    return card.report_key


def test_the_error_panel_keeps_the_verdicts_identities(tree):
    with _failing_build():
        panel = _panel(tree)
    assert panel.cards == ()
    assert FAILURE in panel.error
    assert TULARENSIS in panel.action_required
    assert TULARENSIS in panel.above_threshold


def test_the_dialog_of_an_action_required_organism_stays_alarm(tree):
    with _failing_build():
        panel = _panel(tree)
    assert _row_report(tree, 263, panel=panel).tone == "alarm"


def test_an_alert_click_during_a_failed_build_states_the_failure(
        tree, monkeypatch):
    _non_ncbi(monkeypatch)
    key = _tularensis_key(tree)
    with _failing_build():
        panel = _panel(tree)
    report = _report(tree, key, panel=panel)
    assert report is not None
    assert report.state == "error"
    assert any(FAILURE in note for note in report.notes)


def test_the_dash_dialog_keeps_its_alarm_colour(tree):
    key = _tularensis_key(tree)
    with _failing_build():
        out = _dash_outputs(tree, key, None)
    assert _dash_texts(out)["action_level"] == "danger"


def test_the_dash_dialog_states_the_failure(tree, monkeypatch):
    _non_ncbi(monkeypatch)
    key = _tularensis_key(tree)
    with _failing_build():
        notes = _dash_texts(_dash_outputs(tree, key, None))["notes"]
    assert FAILURE in notes


def _client(tree):
    from nanometa_live.api.app import create_api
    from nanometa_live.api.hub import StateHub
    from nanometa_live.api.config_service import ConfigService
    from tests.test_api_dashboard import Backend
    backend = Backend()
    session = ConfigService(_config(tree), backend=backend)
    hub = StateHub(backend, session)
    return TestClient(create_api(backend, session, hub))


def test_the_route_states_the_failure(tree, monkeypatch):
    _non_ncbi(monkeypatch)
    key = _tularensis_key(tree)
    with _failing_build():
        client = _client(tree)
        response = client.get(f"/api/v1/alerts/{key}/report")
    assert response.status_code == 200, response.text
    report = response.json()["report"]
    assert report["state"] == "error"
    assert any(FAILURE in note for note in report["notes"])


def test_the_routes_dialog_keeps_its_alarm_tone(tree):
    with _failing_build():
        client = _client(tree)
        response = client.get("/api/v1/organisms/263/report")
    assert response.status_code == 200, response.text
    assert response.json()["report"]["tone"] == "alarm"
