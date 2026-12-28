"""An attribution failure keeps what the verdict decided, in Dash as in the API.

Re-review of plan 3b, I2 in Dash. ``_dash_alert_panel`` caught only a
failure of ``build_alert_panel``; the per-sample attribution ran before that
``try``, so when it raised, the dialog was read against ``EMPTY_ALERT_PANEL``.
The ACTION REQUIRED identities were gone: the *F. tularensis* dialog read
"warning" from the alert card and from the organism card, against "danger"
otherwise, and nothing named the failure. The API's ``gather_alert_panel``
builds the cards without samples and sets ``error``; Dash now does the
same, and the dialog states that its per-sample counts could not be read.
"""

from contextlib import contextmanager
from unittest.mock import patch

import pytest

from nanometa_live.core.workflow.acknowledgements import EMPTY_LOG
from nanometa_live.viewmodels.alerts import entry_identity
from tests.test_alert_panel_failed_build import _non_ncbi, _tularensis_key
from tests.test_dashboard_dual_rendering import (  # noqa: F401
    _api_report, _api_texts, _click, _ROUTES, _same_minute, app,
)
from tests.test_viewmodels_pathogen_report import (  # noqa: F401
    _config, _dash_outputs, _dash_texts, _panel, _report, tree,
)

pytestmark = pytest.mark.unit

TULARENSIS = entry_identity(263, None)
FAILURE = "per-sample reports are not readable"


@contextmanager
def _failing_attribution():
    """The per-sample organisms read raises, under every name it is called
    by (Dash binds it at import; the views read the module's attribute)."""
    from nanometa_live.app.tabs import dashboard_tab
    from nanometa_live.app.utils import organisms_memo

    def boom(*_a, **_k):
        raise OSError(FAILURE)

    with patch.object(dashboard_tab, "get_per_sample_organisms_cached", boom), \
            patch.object(organisms_memo, "get_per_sample_organisms_cached",
                         boom):
        yield


def _dash_panel(tree):
    from nanometa_live.app.tabs.dashboard_tab import _dash_alert_panel
    return _dash_alert_panel(str(tree), None, _config(tree))


def test_the_dash_panel_keeps_its_cards_and_names_the_failure(tree):
    with _failing_attribution():
        panel = _dash_panel(tree)
    assert panel is not None
    assert FAILURE in (panel.error or "")
    assert TULARENSIS in panel.action_required
    assert TULARENSIS in panel.above_threshold
    assert any(c.taxid == 263 for c in panel.cards)
    assert all(not c.samples for c in panel.cards)


def test_the_dash_alert_dialog_keeps_its_alarm_colour(tree):
    key = _tularensis_key(tree)
    with _failing_attribution():
        out = _dash_outputs(tree, key, None)
    assert _dash_texts(out)["action_level"] == "danger"


def test_the_dash_organism_dialog_keeps_its_alarm_colour(tree):
    with _failing_attribution():
        out = _dash_outputs(tree, 263, None, source="organism-view-report")
    assert _dash_texts(out)["action_level"] == "danger"


@pytest.mark.parametrize("profile", ["ncbi", "not_ncbi"])
def test_the_dash_alert_dialog_names_the_failure(tree, monkeypatch, profile):
    if profile == "not_ncbi":
        _non_ncbi(monkeypatch)
    key = _tularensis_key(tree)
    with _failing_attribution():
        texts = _dash_texts(_dash_outputs(tree, key, None))
    assert FAILURE in texts["notes"]
    assert texts["action_level"] == "danger"


def test_the_rendered_dash_panel_states_the_error(tree):
    """React shows ``panel.error`` beside the cards; Dash now does too."""
    from nanometa_live.app.tabs.dashboard_helpers import render_alert_panel
    from tests.test_reports_helpers import _all_text
    with _failing_attribution():
        panel = _dash_panel(tree)
    rendered, style = render_alert_panel(panel, EMPTY_LOG)
    assert style == {"display": "block"}
    assert panel.error in _all_text(rendered)


def test_the_view_panel_names_the_failure_in_the_dialog(tree):
    """The API side, for the record: the dialog read against the hub's
    panel states the same failure."""
    key = _tularensis_key(tree)
    with _failing_attribution():
        panel = _panel(tree)
        report = _report(tree, key, panel=panel)
    assert FAILURE in panel.error
    assert report.tone == "alarm"
    assert any(FAILURE in note for note in report.notes)


# --------------------------------------------------------------------------- #
# Dash and the API agree
# --------------------------------------------------------------------------- #

def test_dash_and_the_view_hold_the_same_panel(tree):
    with _failing_attribution():
        dash = _dash_panel(tree)
        view = _panel(tree)
    assert dash == view


@pytest.mark.parametrize("source,taxid_of", [
    ("pathogen-view-report", _tularensis_key),
    ("organism-view-report", lambda tree: 263),
])
def test_the_dialog_states_what_the_api_states(app, tree, source, taxid_of):
    config = _config(tree)
    key = taxid_of(tree)
    with _failing_attribution():
        out = _click(app, {"type": source, "taxid": key}, config, None)
        report = _api_report(config, _ROUTES[source], key, None)
    assert report["tone"] == "alarm"
    assert any(FAILURE in note for note in report["notes"])
    assert _same_minute(_dash_texts(out)) == _same_minute(_api_texts(report))
