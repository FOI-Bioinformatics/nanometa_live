"""Dash's watchlist changes go through the watchlist service (plan 4d, Task 5;
design decisions 3, 4, 6, 11 and 12).

Each changing callback of the Watchlist tab and the two Organisms stars
calls one operation of ``WatchlistService``, keeps its C14 refusal and its
toast channel, states ``outcome.sentence`` when the operation is refused,
and bumps ``watchlist-tab-state`` after a change. A toggle sends the state
the control shows as wanted, never a flip. The fence at the end makes the
service the only caller of a manager mutator outside ``core/watchlist/``.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
import yaml
from dash.exceptions import PreventUpdate

from nanometa_live.core.watchlist.service import (
    WatchlistOutcome,
    WatchlistService,
    entry_values,
    get_watchlist_service,
    install_watchlist_service,
    reset_watchlist_service,
)
from nanometa_live.core.watchlist.state_file import stable_entry_id
from nanometa_live.core.watchlist.watchlist_manager import (
    WatchlistManager,
    _get_watchlist_loader,
    get_watchlist_manager,
    reset_watchlist_manager,
)
from tests.dash_test_utils import get_callback_fn, make_callback_app
from tests.test_watchlist_service import ALPHA, BETA, GAMMA, _write_list

pytestmark = pytest.mark.callback

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "nanometa_live"

TULARENSIS = stable_entry_id(263, None, "Francisella tularensis")
E_COLI = stable_entry_id(562, 4000001, "Escherichia coli")
REFUSED = WatchlistOutcome(ok=False, code="not_saved",
                           sentence="The change was not saved (OSError); "
                                    "the watchlist is unchanged.",
                           version="x-1")


# --------------------------------------------------------------------------- #
# Fixtures and helpers
# --------------------------------------------------------------------------- #

@pytest.fixture
def project(tmp_path, monkeypatch):
    """A project with two watchlists (alpha on) and an installed service."""
    project = tmp_path / "project"
    data = tmp_path / "data"
    project.mkdir()
    data.mkdir()
    monkeypatch.setenv("NANOMETA_DATA_DIR", str(data))
    monkeypatch.setenv("NANOMETA_PROJECT_DIR", str(project))
    _write_list(project / "watchlists", "alpha", ALPHA)
    _write_list(project / "watchlists", "beta", BETA)
    loader = _get_watchlist_loader()
    loader.invalidate_cache()
    reset_watchlist_manager()
    reset_watchlist_service()
    install_watchlist_service({"project_dir": str(project), "data_dir": str(data),
                               "watchlist": {"enabled": True, "builtin": ["alpha"]}})
    yield project
    reset_watchlist_service()
    reset_watchlist_manager()
    loader.set_project_dir(None)
    loader.invalidate_cache()


def _state_file(project: Path) -> dict:
    return yaml.safe_load((project / ".nanometa" / "watchlist_state.yaml").read_text())


def _key(entry_id):
    return get_watchlist_service().key_of(entry_id)


def _entry(entry_id):
    return get_watchlist_manager().get_all_entries()[_key(entry_id)]


@pytest.fixture
def wl_app():
    from nanometa_live.app.tabs.watchlist_tab import register_watchlist_callbacks
    return make_callback_app(register_watchlist_callbacks)


@pytest.fixture
def main_app():
    from nanometa_live.app.tabs.main_tab import register_main_callbacks
    return make_callback_app(register_main_callbacks)


class _ctx:
    """Patch the module-local ``ctx`` of a tab (and ``dash.ctx``)."""

    def __init__(self, module, triggered_id, value=1):
        import dash
        fake = MagicMock(triggered_id=triggered_id,
                         triggered=[{"prop_id": "x.n_clicks", "value": value}])
        self._patches = [patch.object(dash, "ctx", fake),
                         patch.object(module, "ctx", fake)]

    def __enter__(self):
        for p in self._patches:
            p.start()

    def __exit__(self, *exc):
        for p in self._patches:
            p.stop()


def _call(module, fn, trigger, *args, value=1):
    with _ctx(module, trigger, value):
        return fn(*args)


def _wt():
    from nanometa_live.app.tabs import watchlist_tab
    return watchlist_tab


def _refused_service():
    """A service whose every operation answers ``REFUSED``."""
    service = MagicMock()
    for name in ("set_list_enabled", "set_entries_enabled", "set_all_enabled",
                 "update_entry", "add_custom", "remove_custom"):
        getattr(service, name).return_value = REFUSED
    service.entry_id_of.side_effect = lambda key: f"id-{key}"
    return service


def _texts(result):
    out = []
    for item in result if isinstance(result, (tuple, list)) else [result]:
        if isinstance(item, dict) and "message" in item:
            out.append(str(item["message"]))
        elif hasattr(item, "to_plotly_json"):
            out.append(_component_text(item))
        elif isinstance(item, str):
            out.append(item)
    return out


def _component_text(component) -> str:
    children = getattr(component, "children", None)
    if children is None:
        return ""
    if isinstance(children, (list, tuple)):
        return " ".join(_component_text(c) if hasattr(c, "to_plotly_json") else str(c)
                        for c in children)
    if hasattr(children, "to_plotly_json"):
        return _component_text(children)
    return str(children)


def _ids(component, acc=None):
    """Every id (string or pattern dict) in a component tree."""
    acc = [] if acc is None else acc
    cid = getattr(component, "id", None)
    if cid is not None:
        acc.append(cid)
    children = getattr(component, "children", None)
    if isinstance(children, (list, tuple)):
        for child in children:
            if hasattr(child, "to_plotly_json"):
                _ids(child, acc)
    elif hasattr(children, "to_plotly_json"):
        _ids(children, acc)
    return acc


def _id_types(component):
    return [i.get("type") if isinstance(i, dict) else i for i in _ids(component)]


# --------------------------------------------------------------------------- #
# Quick start and the file switches: set_list_enabled
# --------------------------------------------------------------------------- #

QUICK = ["quick-start-clinical", "quick-start-foodborne", "quick-start-water",
         "quick-start-respiratory", "quick-start-cdc", "quick-start-who",
         "quick-start-nosocomial", "quick-start-wastewater", "quick-start-zoonotic"]


def _quick(wl_app, button, outline, service):
    wt = _wt()
    fn = get_callback_fn(wl_app, "quick-start-feedback.children",
                         input_contains="quick-start-clinical")
    clicks = [1 if b == button else None for b in QUICK]
    outlines = [outline if b == button else True for b in QUICK]
    with patch.object(wt, "get_watchlist_service", return_value=service):
        return _call(wt, fn, button, *clicks, *outlines, 0)


def test_quick_start_watchlist_goes_through_the_service(wl_app):
    service = _refused_service()
    ok = WatchlistOutcome(True, "ok", "cdc_bioterrorism is on.", "x-2")
    service.set_list_enabled.return_value = ok
    # An outlined button shows the list off: the click asks for it on.
    state, refresh, _feedback = _quick(wl_app, "quick-start-cdc", True, service)
    service.set_list_enabled.assert_called_once_with("cdc_bioterrorism", True)
    assert state["last_update"] and refresh == 1
    # A filled button shows it on: the click asks for it off, whatever the
    # manager holds (the state the button shows, not a flip).
    service.set_list_enabled.reset_mock()
    _quick(wl_app, "quick-start-cdc", False, service)
    service.set_list_enabled.assert_called_once_with("cdc_bioterrorism", False)


def test_a_refused_quick_start_states_the_sentence(wl_app):
    state, refresh, feedback = _quick(wl_app, "quick-start-who", True,
                                      _refused_service())
    from dash import no_update
    assert REFUSED.sentence in " ".join(_texts([feedback]))
    assert state is no_update and refresh is no_update


def test_toggle_watchlist_file_goes_through_the_service(project, wl_app):
    wt = _wt()
    fn = get_callback_fn(wl_app, "watchlist-table-refresh.data",
                         input_contains="watchlist-file-toggle")
    ids = [{"type": "watchlist-file-toggle", "index": "beta"}]
    state, refresh, toast = _call(wt, fn, ids[0], [True], ids, 0)
    assert "beta" in get_watchlist_service().state().enabled_lists
    assert _state_file(project)["enabled_lists"] == ["alpha", "beta"]
    assert state["last_update"] and refresh == 1

    # A refusal is stated as a toast and the switch is drawn again.
    ids = [{"type": "watchlist-file-toggle", "index": "alpha"}]
    with patch.object(get_watchlist_service(), "set_list_enabled",
                      return_value=REFUSED) as op:
        state, _refresh, toast = _call(wt, fn, ids[0], [False], ids, 1)
    op.assert_called_once_with("alpha", False)
    assert toast["message"] == REFUSED.sentence
    assert state["last_update"]


def test_a_refired_file_switch_changes_nothing(project, wl_app):
    wt = _wt()
    fn = get_callback_fn(wl_app, "watchlist-table-refresh.data",
                         input_contains="watchlist-file-toggle")
    ids = [{"type": "watchlist-file-toggle", "index": "alpha"}]
    with patch.object(get_watchlist_service(), "set_list_enabled") as op, \
            pytest.raises(PreventUpdate):
        _call(wt, fn, ids[0], [True], ids, 0)
    op.assert_not_called()


# --------------------------------------------------------------------------- #
# The entry switches: set_entries_enabled and set_all_enabled
# --------------------------------------------------------------------------- #

def test_toggle_nested_pathogen_goes_through_the_service(project, wl_app):
    wt = _wt()
    fn = get_callback_fn(wl_app, "watchlist-tab-state.data",
                         input_contains="watchlist-nested-pathogen-toggle")
    key = _key(TULARENSIS)
    ids = [{"type": "watchlist-nested-pathogen-toggle", "index": key,
            "watchlist": "alpha"}]
    with patch.object(get_watchlist_service(), "set_entries_enabled",
                      wraps=get_watchlist_service().set_entries_enabled) as op:
        state, toast = _call(wt, fn, ids[0], [False], ids)
    op.assert_called_once_with([TULARENSIS], False)
    assert not _entry(TULARENSIS).enabled
    assert state["last_update"]
    # The same value again is a re-fire, not a change.
    with pytest.raises(PreventUpdate):
        _call(wt, fn, ids[0], [False], ids)
    # A key the manager cannot resolve changes nothing.
    ids = [{"type": "watchlist-nested-pathogen-toggle", "index": 987654,
            "watchlist": "alpha"}]
    with pytest.raises(PreventUpdate):
        _call(wt, fn, ids[0], [False], ids)


def test_a_refused_nested_switch_is_stated_and_drawn_again(project, wl_app):
    wt = _wt()
    fn = get_callback_fn(wl_app, "watchlist-tab-state.data",
                         input_contains="watchlist-nested-pathogen-toggle")
    key = _key(TULARENSIS)
    ids = [{"type": "watchlist-nested-pathogen-toggle", "index": key,
            "watchlist": "alpha"}]
    with patch.object(get_watchlist_service(), "set_entries_enabled",
                      return_value=REFUSED):
        state, toast = _call(wt, fn, ids[0], [False], ids)
    assert toast["message"] == REFUSED.sentence
    assert state["last_update"]
    assert _entry(TULARENSIS).enabled


def test_toggle_all_pathogens_goes_through_the_service(project, wl_app):
    wt = _wt()
    fn = get_callback_fn(wl_app, "watchlist-table-refresh.data",
                         input_contains="watchlist-enable-all-btn")
    with patch.object(get_watchlist_service(), "set_all_enabled",
                      wraps=get_watchlist_service().set_all_enabled) as op:
        state, refresh, _toast = _call(wt, fn, "watchlist-disable-all-btn",
                                       None, 1, 0)
    op.assert_called_once_with(False)
    assert get_watchlist_manager().get_active_entries() == {}
    assert state["last_update"] and refresh == 1
    with patch.object(get_watchlist_service(), "set_all_enabled",
                      return_value=REFUSED):
        _state, _refresh, toast = _call(wt, fn, "watchlist-enable-all-btn",
                                        1, 1, 1)
    assert toast["message"] == REFUSED.sentence


def test_toggle_pathogen_entry_goes_through_the_service(project, wl_app):
    wt = _wt()
    fn = get_callback_fn(wl_app, "watchlist-table-refresh.data",
                         input_contains="watchlist-row-toggle")
    key = _key(TULARENSIS)
    ids = [{"type": "watchlist-row-toggle", "index": key}]
    # The button shows "on" and carries the wanted state "off". Two clicks
    # answered before the row is drawn again both ask for off.
    for clicks in (1, 2):
        state, refresh, _toast = _call(wt, fn, ids[0], [clicks], ids, ["off"], 0)
        assert not _entry(TULARENSIS).enabled
        assert state["last_update"] and refresh == 1
    with patch.object(get_watchlist_service(), "set_entries_enabled",
                      return_value=REFUSED) as op:
        _s, _r, toast = _call(wt, fn, ids[0], [3], ids, ["on"], 1)
    op.assert_called_once_with([TULARENSIS], True)
    assert toast["message"] == REFUSED.sentence


def test_the_row_switch_carries_the_wanted_state():
    from nanometa_live.app.layouts.watchlist_layout import create_pathogen_row
    for enabled, wanted in ((True, "off"), (False, "on")):
        row = create_pathogen_row({"name": "X", "taxid": 5, "manager_key": 5,
                                   "enabled": enabled}, 0)
        toggles = [c for c in _walk(row)
                   if isinstance(getattr(c, "id", None), dict)
                   and c.id.get("type") == "watchlist-row-toggle"]
        assert [t.value for t in toggles] == [wanted]


def _walk(component):
    yield component
    children = getattr(component, "children", None)
    if isinstance(children, (list, tuple)):
        for child in children:
            if hasattr(child, "to_plotly_json"):
                yield from _walk(child)
    elif hasattr(children, "to_plotly_json"):
        yield from _walk(children)


# --------------------------------------------------------------------------- #
# The edit dialog: update_entry with the values it opened with
# --------------------------------------------------------------------------- #

def _edit_fn(wl_app):
    return get_callback_fn(wl_app, "watchlist-edit-modal.is_open",
                           input_contains="watchlist-edit-save-btn")


def _open(wl_app, key):
    wt = _wt()
    trigger = {"type": "watchlist-row-edit", "index": key}
    return _call(wt, _edit_fn(wl_app), trigger,
                 [1], None, None, [trigger], False, None,
                 "", "moderate", "", 10, True, "", None, "", {})


def _save(wl_app, opened, *, common="", threat="moderate", bsl="", threshold=10,
          enabled=True, notes="", organism=None, annotation=""):
    wt = _wt()
    return _call(wt, _edit_fn(wl_app), "watchlist-edit-save-btn",
                 [0], 1, None, [], True, opened,
                 common, threat, bsl, threshold, enabled, notes, organism,
                 annotation, {})


def test_the_edit_dialog_sends_the_values_it_opened_with(project, wl_app):
    key = _key(TULARENSIS)
    opened_answer = _open(wl_app, key)
    is_open, opened = opened_answer[1], opened_answer[2]
    assert is_open is True
    assert opened["entry_id"] == TULARENSIS
    assert opened["values"] == entry_values(_entry(TULARENSIS))

    service = get_watchlist_service()
    with patch.object(service, "update_entry", wraps=service.update_entry) as op:
        answer = _save(wl_app, opened, common="tularemia", threat="critical",
                       bsl="3", threshold=25, notes="checked")
    entry_id, fields, sent_opened = op.call_args.args
    assert entry_id == TULARENSIS and sent_opened == opened["values"]
    assert fields["alert_threshold"] == 25 and fields["common_name"] == "tularemia"
    assert answer[1] is False                      # the dialog closes
    assert answer[0]["last_update"]                # tab state bumped
    assert _entry(TULARENSIS).alert_threshold == 25
    overrides = _state_file(project)["overrides"]
    assert overrides and overrides[0]["fields"]["alert_threshold"] == 25


def test_a_refused_edit_shows_the_current_values(project, wl_app):
    key = _key(TULARENSIS)
    opened = _open(wl_app, key)[2]
    # Another tab changes the entry while this dialog is open.
    assert get_watchlist_service().update_entry(
        TULARENSIS, {"alert_threshold": 77}, opened["values"]).ok
    answer = _save(wl_app, opened, threshold=25)
    is_open, held, threshold = answer[1], answer[2], answer[7]
    assert is_open is True
    assert threshold == 77                          # the current value is shown
    assert held["values"]["alert_threshold"] == 77  # and is what a Save sends
    from nanometa_live.core.watchlist.service import CHANGED_SENTENCE
    assert CHANGED_SENTENCE in " ".join(_texts(list(answer)))
    assert _entry(TULARENSIS).alert_threshold == 77


def test_handle_edit_modal_goes_through_the_service(wl_app):
    service = _refused_service()
    opened = {"entry_id": "id-5", "key": 5, "values": {"alert_threshold": 10}}
    with patch.object(_wt(), "get_watchlist_service", return_value=service):
        answer = _save(wl_app, opened)
    service.update_entry.assert_called_once()
    assert answer[1] is True                        # stays open
    assert REFUSED.sentence in " ".join(_texts(list(answer)))


# --------------------------------------------------------------------------- #
# Custom species: add_custom and remove_custom (D6)
# --------------------------------------------------------------------------- #

def _add_fn(wl_app):
    return get_callback_fn(wl_app, "watchlist-add-feedback.children",
                           input_contains="watchlist-add-btn")


def test_add_custom_species_goes_through_the_service(project, wl_app):
    service = get_watchlist_service()
    with patch.object(service, "add_custom", wraps=service.add_custom) as op:
        answer = _add_fn(wl_app)(1, "Examplea fictiva", 999991, None, "high", 5,
                                 None, "", None)
    sent = op.call_args.args[0]
    assert sent["name"] == "Examplea fictiva" and sent["taxid"] == 999991
    assert "Added: Examplea fictiva" in " ".join(_texts([answer[1]]))
    assert answer[0]["last_update"]
    assert [c["name"] for c in _state_file(project)["custom"]] == ["Examplea fictiva"]
    # A second addition is refused with the service's sentence.
    answer = _add_fn(wl_app)(1, "Examplea fictiva", 999991, None, "high", 5,
                             None, "", None)
    assert "already" in " ".join(_texts([answer[1]]))


def test_a_refused_addition_states_the_sentence(wl_app):
    with patch.object(_wt(), "get_watchlist_service",
                      return_value=_refused_service()):
        answer = _add_fn(wl_app)(1, "Examplea fictiva", 999991, None, "high", 5,
                                 None, "", None)
    assert REFUSED.sentence in " ".join(_texts([answer[1]]))


def _remove_fn(wl_app):
    return get_callback_fn(wl_app, "watchlist-remove-modal.is_open",
                           input_contains="watchlist-row-remove")


def test_remove_custom_species_in_dash(project, wl_app):
    wt = _wt()
    service = get_watchlist_service()
    assert service.add_custom({"name": "Examplea fictiva", "taxid": 999991}).ok
    custom_id = stable_entry_id(999991, None, "Examplea fictiva")
    custom_key = _key(custom_id)

    # The table offers Remove on the custom row only.
    table = get_callback_fn(wl_app, "watchlist-pathogens-table.children",
                            input_contains="watchlist-search-input")
    rows = _call(wt, table, "watchlist-tab-state", {}, 0, "", None, {}, 1, {})[0]
    removable = {i["index"] for row in rows for i in _ids(row)
                 if isinstance(i, dict) and i.get("type") == "watchlist-row-remove"}
    assert removable == {custom_key}

    # The click asks for a confirmation; nothing is removed yet.
    fn = _remove_fn(wl_app)
    trigger = {"type": "watchlist-row-remove", "index": custom_key}
    answer = _call(wt, fn, trigger, [1], None, None, None, 0)
    is_open, target = answer[0], answer[1]
    assert is_open is True and target["entry_id"] == custom_id
    assert "Examplea fictiva" in str(answer[2])
    assert _key(custom_id) is not None

    with patch.object(service, "remove_custom", wraps=service.remove_custom) as op:
        answer = _call(wt, fn, "watchlist-remove-confirm-btn",
                       [1], 1, None, target, 0)
    op.assert_called_once_with(custom_id)
    assert answer[0] is False and answer[3]["last_update"]
    assert answer[5]["message"] == f"Removed: Examplea fictiva"
    assert _key(custom_id) is None
    assert _state_file(project)["custom"] == []

    # Cancel closes the dialog and removes nothing.
    answer = _call(wt, fn, "watchlist-remove-cancel-btn", [1], None, 1, None, 0)
    assert answer[0] is False


def test_remove_is_not_offered_for_a_species_a_switched_on_list_holds(
        project, wl_app):
    """Removing the custom record of a species a switched-on list also holds
    would not remove the species, so the table offers no Remove for it."""
    from tests.test_watchlist_service import GAMMA
    wt = _wt()
    _write_list(project / "watchlists", "gamma", GAMMA)
    _get_watchlist_loader().invalidate_cache()
    service = get_watchlist_service()
    assert service.add_custom({"name": "Examplea fictiva", "taxid": 999991}).ok
    assert service.set_list_enabled("gamma", True).ok
    table = get_callback_fn(wl_app, "watchlist-pathogens-table.children",
                            input_contains="watchlist-search-input")
    rows = _call(wt, table, "watchlist-tab-state", {}, 0, "", None, {}, 1, {})[0]
    removable = [i for row in rows for i in _ids(row)
                 if isinstance(i, dict) and i.get("type") == "watchlist-row-remove"]
    assert removable == []
    # A Remove click for it (a page drawn before the list was switched on)
    # does not open the dialog.
    key = _key(stable_entry_id(999991, None, "Examplea fictiva"))
    trigger = {"type": "watchlist-row-remove", "index": key}
    with pytest.raises(PreventUpdate):
        _call(wt, _remove_fn(wl_app), trigger, [1], None, None, None, 0)


def test_a_refused_removal_states_the_sentence(wl_app):
    wt = _wt()
    service = _refused_service()
    with patch.object(wt, "get_watchlist_service", return_value=service):
        answer = _call(wt, _remove_fn(wl_app), "watchlist-remove-confirm-btn",
                       [1], 1, None, {"entry_id": "id-5", "name": "X"}, 0)
    service.remove_custom.assert_called_once_with("id-5")
    assert answer[5]["message"] == REFUSED.sentence


# --------------------------------------------------------------------------- #
# The table search (D12) and the inert controls (D11)
# --------------------------------------------------------------------------- #

def test_the_search_matches_category(project, wl_app):
    wt = _wt()
    service = get_watchlist_service()
    assert service.add_custom({"name": "Examplea fictiva", "taxid": 999991,
                               "category": "zoonotic_reservoir"}).ok
    table = get_callback_fn(wl_app, "watchlist-pathogens-table.children",
                            input_contains="watchlist-search-input")
    rows, count = _call(wt, table, "watchlist-search-input",
                        {}, 0, "zoonotic_res", None, {}, 1, {})[:2]
    assert count == "1"
    assert "Examplea fictiva" in " ".join(_component_text(r) for r in rows)


def test_the_three_inert_controls_are_gone():
    from nanometa_live.app.layouts.watchlist_layout import (
        _create_watchlist_pathogen_list, create_pathogen_row,
        create_watchlist_file_item)
    row = create_pathogen_row({"name": "X", "taxid": 5, "manager_key": 5,
                               "enabled": True}, 0,
                              {"confidence": "exact", "db_taxid": 5})
    nested = _create_watchlist_pathogen_list(
        [{"name": "X", "taxid": 5, "manager_key": 5, "enabled": True}], "alpha")
    item = create_watchlist_file_item({"id": "alpha", "name": "Alpha",
                                       "source": "user"})
    types = _id_types(row) + _id_types(nested) + _id_types(item)
    for gone in ("watchlist-file-view", "watchlist-nested-edit",
                 "watchlist-row-mapping"):
        assert gone not in types
    # The mapping status is still shown, as text.
    assert "Exact" in _component_text(row)


# --------------------------------------------------------------------------- #
# The unreadable-state notice
# --------------------------------------------------------------------------- #

def test_the_startup_note_waits_for_the_operator(wl_app):
    """Ruling G: the note is shown on every render of the tab, never
    consumed by one; only the operator's Dismiss removes it, and a page
    from another computer cannot."""
    from nanometa_live.core.watchlist.service import StartupNote
    from nanometa_live.app.utils.same_origin import LOOPBACK_SENTENCE
    from tests.test_configuration_dual_rendering import LAN_PEER, _request_from
    wt = _wt()
    render = get_callback_fn(wl_app, "watchlist-startup-note-text.children",
                             input_contains="watchlist-tab-state")
    dismiss = get_callback_fn(wl_app, "watchlist-startup-note-feedback.children",
                              input_contains="watchlist-startup-note-dismiss")
    sentence = "The watchlist state file could not be opened (PermissionError)."
    service = MagicMock()
    service.startup_note = StartupNote(source="unreadable", recovered_from=None,
                                       sentence=sentence)
    service.dismiss_startup_note.side_effect = lambda: setattr(
        service, "startup_note", None)
    with patch.object(wt, "get_watchlist_service", return_value=service):
        for _ in range(3):                   # renders never consume it
            is_open, text = render({})
            assert is_open is True and text == sentence
        service.dismiss_startup_note.assert_not_called()
        # A page from another computer cannot dismiss it.
        with _request_from(LAN_PEER):
            is_open, feedback = dismiss(1)
        assert is_open is not False
        assert LOOPBACK_SENTENCE in " ".join(_texts([feedback]))
        service.dismiss_startup_note.assert_not_called()
        # The operator's Dismiss removes it, for every later render.
        is_open, _feedback = dismiss(1)
        assert is_open is False
        service.dismiss_startup_note.assert_called_once()
        assert render({})[0] is False
    # The note is a component of the tab, not a toast.
    with pytest.raises(AssertionError):
        get_callback_fn(wl_app, "toast-message.data",
                        input_contains="watchlist-tab-state")


def test_the_manager_keeps_no_toggle_restore_warning():
    manager = get_watchlist_manager()
    assert not hasattr(manager, "consume_toggle_restore_warning")


# --------------------------------------------------------------------------- #
# The Organisms stars
# --------------------------------------------------------------------------- #

def _star(main_tab, fn, trigger, wanted, clicks=1):
    """A star click as Dash delivers it: the star's id and the state it
    asks for (its ``value``)."""
    return _call(main_tab, fn, trigger, [clicks], [trigger], [wanted], {}, {},
                 None, value=clicks)


def test_toggle_watch_species_goes_through_the_service(project, main_app):
    from nanometa_live.app.tabs import main_tab
    fn = get_callback_fn(main_app, "main-watchlist-store.data",
                         input_contains="toggle-watch")
    key = _key(TULARENSIS)
    service = get_watchlist_service()
    trigger = {"type": "toggle-watch", "taxid": 263}
    with patch.object(main_tab, "_entry_key_of_row", return_value=key), \
            patch.object(service, "set_entries_enabled",
                         wraps=service.set_entries_enabled) as op:
        store, _toast, state = _star(main_tab, fn, trigger, "off")
    op.assert_called_once_with([TULARENSIS], False)
    assert not _entry(TULARENSIS).enabled
    assert all(e["name"] != "Francisella tularensis" for e in store)
    assert state["last_update"]                     # the Watchlist tab follows

    # A row no entry is: a custom species is added.
    trigger = {"type": "toggle-watch", "taxid": 999991}
    with patch.object(main_tab, "_entry_key_of_row", return_value=None), \
            patch.object(main_tab.database_profile,
                         "loaded_database_taxids_are_ncbi", return_value=True), \
            patch.object(main_tab, "load_kraken_data", side_effect=OSError), \
            patch.object(service, "add_custom", wraps=service.add_custom) as add:
        store, _toast, _state = _star(main_tab, fn, trigger, "on")
    assert add.call_args.args[0]["taxid"] == 999991
    assert any(e["taxid"] == 999991 for e in store)

    # A refusal is a toast.
    trigger = {"type": "toggle-watch", "taxid": 263}
    with patch.object(main_tab, "_entry_key_of_row", return_value=key), \
            patch.object(service, "set_entries_enabled", return_value=REFUSED):
        store, toast, state = _star(main_tab, fn, trigger, "on")
    assert toast["message"] == REFUSED.sentence


def test_two_clicks_on_a_star_ask_for_the_same_state(project, main_app):
    """Two clicks answered before the cards are drawn again both carry the
    state the star showed: an entry switched off stays off, and an
    unwatched row's star adds the species once and leaves it on."""
    from nanometa_live.app.tabs import main_tab
    fn = get_callback_fn(main_app, "main-watchlist-store.data",
                         input_contains="toggle-watch")
    key = _key(TULARENSIS)
    trigger = {"type": "toggle-watch", "taxid": 263}
    with patch.object(main_tab, "_entry_key_of_row", return_value=key):
        for clicks in (1, 2):
            _star(main_tab, fn, trigger, "off", clicks)
    assert not _entry(TULARENSIS).enabled

    custom = stable_entry_id(999991, None, "Species (taxid: 999991)")
    trigger = {"type": "toggle-watch", "taxid": 999991}
    with patch.object(main_tab.database_profile,
                      "loaded_database_taxids_are_ncbi", return_value=True), \
            patch.object(main_tab, "load_kraken_data", side_effect=OSError):
        _star(main_tab, fn, trigger, "on", 1)
        with patch.object(main_tab, "_entry_key_of_row",
                          return_value=_key(custom)):
            _star(main_tab, fn, trigger, "on", 2)
    assert _entry(custom).enabled
    assert len(get_watchlist_service().state().custom) == 1

    # Watched cards: two clicks on "Watching" leave the entry off.
    entry_fn = get_callback_fn(main_app, "main-watchlist-store.data",
                               input_contains="toggle-watch-entry")
    trigger = {"type": "toggle-watch-entry", "key": _key(E_COLI)}
    for clicks in (1, 2):
        _star(main_tab, entry_fn, trigger, "off", clicks)
    assert not _entry(E_COLI).enabled


def test_a_star_added_to_the_page_changes_nothing(project, main_app):
    """Dash fires the star's ALL input when cards are added, with their
    current clicks: only a real click of the triggered star acts."""
    from nanometa_live.app.tabs import main_tab
    fn = get_callback_fn(main_app, "main-watchlist-store.data",
                         input_contains="toggle-watch")
    trigger = {"type": "toggle-watch", "taxid": 999991}
    service = get_watchlist_service()
    with patch.object(service, "add_custom") as add:
        answer = _call(main_tab, fn, trigger, [None, 3], [trigger, trigger],
                       ["on", "off"], {}, {}, None, value=None)
    add.assert_not_called()
    from dash import no_update
    assert all(item is no_update for item in answer)


def test_the_star_carries_the_state_it_asks_for():
    from nanometa_live.app.components.organism_components import OrganismCard
    for watched, wanted in ((True, "off"), (False, "on")):
        card = OrganismCard("Testus organismus", 1.0, 10, taxid=5,
                            is_watched=watched)
        stars = [c for c in _walk(card)
                 if isinstance(getattr(c, "id", None), dict)
                 and str(c.id.get("type", "")).startswith("toggle-watch")]
        assert [s.value for s in stars] == [wanted]


def test_toggle_watched_entry_goes_through_the_service(project, main_app):
    from nanometa_live.app.tabs import main_tab
    fn = get_callback_fn(main_app, "main-watchlist-store.data",
                         input_contains="toggle-watch-entry")
    key = _key(E_COLI)
    service = get_watchlist_service()
    trigger = {"type": "toggle-watch-entry", "key": key}
    with patch.object(service, "set_entries_enabled",
                      wraps=service.set_entries_enabled) as op:
        _store, _toast, state = _star(main_tab, fn, trigger, "off")
    op.assert_called_once_with([E_COLI], False)
    assert not _entry(E_COLI).enabled
    assert state["last_update"]
    with patch.object(service, "set_entries_enabled", return_value=REFUSED):
        _store, toast, _state = _star(main_tab, fn, trigger, "on", 2)
    assert toast["message"] == REFUSED.sentence


# --------------------------------------------------------------------------- #
# The report command (D8b)
# --------------------------------------------------------------------------- #

def test_the_report_command_does_not_write_the_state_file(project, tmp_path):
    import os
    import time
    from nanometa_live.cli import report as report_cli

    state_path = project / ".nanometa" / "watchlist_state.yaml"
    before = state_path.read_bytes()
    stamp = os.stat(state_path).st_mtime_ns
    reset_watchlist_service()
    reset_watchlist_manager()

    results = tmp_path / "results"
    (results / "kraken2").mkdir(parents=True)
    (results / "kraken2" / "barcode01.kraken2.report.txt").write_text(
        " 0.00\t0\t0\tU\t0\tunclassified\n"
        "100.00\t100\t0\tR\t1\troot\n"
        "100.00\t100\t100\tS\t1392\t  Bacillus anthracis\n")
    back = time.time() - 60
    os.utime(results / "kraken2" / "barcode01.kraken2.report.txt", (back, back))
    config = tmp_path / "config.yaml"
    config.write_text(yaml.safe_dump({"project_dir": str(project),
                                      "data_dir": str(project.parent / "data")}))
    argv = ["nanometa-report", "--results", str(results), "--config", str(config),
            "--output", str(tmp_path / "report"), "--no-raw", "--watchlist", "beta"]
    service_calls = []
    from nanometa_live.core.watchlist import service as svc
    real = svc.WatchlistService.set_list_enabled

    def recording(self, list_id, on):
        service_calls.append((self.read_only, list_id, on))
        return real(self, list_id, on)

    with patch("sys.argv", argv), \
            patch.object(svc.WatchlistService, "set_list_enabled", recording):
        report_cli.main()
    assert service_calls == [(True, "beta", True)]
    # The list was on for the report (its organism is screened) ...
    assert "beta" in get_watchlist_service().state().enabled_lists
    # ... and the project's state file was not written.
    assert state_path.read_bytes() == before
    assert os.stat(state_path).st_mtime_ns == stamp


# --------------------------------------------------------------------------- #
# Readiness follows a watchlist change (ruling F)
# --------------------------------------------------------------------------- #

def test_a_watchlist_change_resubmits_readiness(project):
    from nanometa_live.api.config_service import (
        install_config_service, set_config_service)
    from nanometa_live.viewmodels.readiness import (
        get_readiness_service, watchlist_change_hook)
    from nanometa_live.viewmodels.run_control import readiness_refusal

    config = {"project_dir": str(project),
              "data_dir": str(project.parent / "data")}
    backend = MagicMock()
    backend.get_status.return_value = {"running": False}
    backend.status = {"running": False}
    backend.config = None
    backend.transition_in_progress.return_value = False
    config_service = install_config_service(config, backend=backend)
    try:
        readiness = get_readiness_service()
        wake = MagicMock()
        get_watchlist_service().on_change = watchlist_change_hook(
            readiness, config_service, wake)
        def refusal_code():
            refusal = readiness_refusal(effective, readiness.latest(), None)
            return refusal.code if refusal is not None else None

        readiness.submit(config_service.effective_config())
        readiness._probe_once()
        effective = config_service.effective_config()
        # (This configuration names no database, so the checklist may
        # refuse it as not ready; the question here is only whether the
        # result describes the configuration and watchlist being started.)
        assert refusal_code() != "readiness_other_config"

        with patch.object(readiness, "submit", wraps=readiness.submit) as submit:
            assert get_watchlist_service().set_list_enabled("beta", True).ok
        submit.assert_called_once()
        wake.assert_called_once()
        # Until the probe for the new watchlist is done, Start reads
        # "readiness for another configuration"; once it is, it does not.
        assert refusal_code() == "readiness_other_config"
        readiness._probe_once()
        assert refusal_code() != "readiness_other_config"
    finally:
        set_config_service(None)


def test_the_werkzeug_server_resubmits_readiness_on_a_watchlist_change(tmp_path):
    from nanometa_live.api.config_service import set_config_service
    from nanometa_live.app import __main__ as entry
    from nanometa_live.viewmodels.readiness import get_readiness_service

    readiness = get_readiness_service()
    try:
        entry._install_werkzeug_config_service(
            {"data_dir": str(tmp_path / "data")}, MagicMock(), None)
        with patch.object(readiness, "submit") as submit:
            get_watchlist_service().on_change()
        submit.assert_called_once()
    finally:
        set_config_service(None)
    # The API server's composition: tests/test_server_composition.py::
    # test_a_watchlist_change_wakes_the_hub_and_resubmits_readiness.



# --------------------------------------------------------------------------- #
# Import, list delete and verification (Task 6)
# --------------------------------------------------------------------------- #

FICTIVA = stable_entry_id(999991, None, "Examplea fictiva")


def _boot_config(project: Path) -> dict:
    return {"project_dir": str(project), "data_dir": str(project.parent / "data")}


def _restart(project: Path):
    """A new process on the same project: the service boots from the file."""
    reset_watchlist_service()
    reset_watchlist_manager()
    _get_watchlist_loader().invalidate_cache()
    return install_watchlist_service(_boot_config(project))


def _user_dir(project: Path) -> Path:
    """The operator watchlist folder of the project (uploads land here)."""
    return project / ".nanometa" / "watchlists"


def test_an_import_is_adopted_through_the_service_and_survives_a_restart(
        project, wl_app):
    dest = _write_list(_user_dir(project), "gamma", GAMMA)
    pending = _user_dir(project) / ".pending" / "gamma.yaml"
    pending.parent.mkdir(parents=True)
    pending.write_text("x")
    service = get_watchlist_service()
    fn = get_callback_fn(wl_app, "watchlist-tab-state.data",
                         input_contains="watchlist-import-result")
    result = {"success": True, "path": str(pending), "dest_dir": str(dest.parent),
              "dest_name": "gamma.yaml", "filename": "gamma.yaml", "count": 1,
              "watchlist_id": "gamma"}
    with patch.object(service, "adopt_imported_list",
                      wraps=service.adopt_imported_list) as op:
        state, alert = fn(result)
    op.assert_called_once_with(dest)
    assert state["last_update"] == "upload-gamma.yaml"
    assert "Imported: gamma.yaml" in _component_text(alert)
    assert not pending.exists()
    assert _key(FICTIVA) is not None
    assert "gamma" in _state_file(project)["enabled_lists"]

    _restart(project)
    assert _key(FICTIVA) is not None
    assert "gamma" in get_watchlist_service().state().enabled_lists


def test_a_replaced_import_withdraws_the_entries_it_dropped(project, wl_app):
    fn = get_callback_fn(wl_app, "watchlist-tab-state.data",
                         input_contains="watchlist-import-result")
    dest = _write_list(_user_dir(project), "gamma", GAMMA)
    result = {"success": True, "dest_dir": str(dest.parent),
              "dest_name": "gamma.yaml", "filename": "gamma.yaml"}
    fn(result)
    assert _key(FICTIVA) is not None
    replaced = {**GAMMA, "pathogens": [
        {"name": "Examplea altera", "taxid_ncbi": 999_993,
         "threat_level": "high", "alert_threshold": 5}]}
    _write_list(_user_dir(project), "gamma", replaced)
    fn(dict(result, overwrite=True))
    assert _key(FICTIVA) is None
    assert _key(stable_entry_id(999993, None, "Examplea altera")) is not None


def test_a_refused_import_states_the_sentence(project, wl_app):
    dest = _write_list(_user_dir(project), "gamma", GAMMA)
    service = _refused_service()
    service.adopt_imported_list.return_value = REFUSED
    fn = get_callback_fn(wl_app, "watchlist-tab-state.data",
                         input_contains="watchlist-import-result")
    with patch.object(_wt(), "get_watchlist_service", return_value=service):
        state, alert = fn({"success": True, "dest_dir": str(dest.parent),
                           "dest_name": "gamma.yaml", "filename": "gamma.yaml"})
    from dash import no_update
    assert state is no_update
    assert REFUSED.sentence in _component_text(alert)


def _delete(wl_app, list_id):
    fn = get_callback_fn(wl_app, "watchlist-upload-feedback.children",
                         input_contains="watchlist-file-delete")
    return _call(_wt(), fn, {"type": "watchlist-file-delete", "index": list_id}, [1])


def test_deleting_a_custom_list_removes_its_entries_and_survives_a_restart(
        project, wl_app):
    path = _write_list(_user_dir(project), "gamma", GAMMA)
    service = get_watchlist_service()
    assert service.adopt_imported_list(path).ok
    assert _key(FICTIVA) is not None

    with patch.object(service, "delete_list", wraps=service.delete_list) as op:
        state, alert = _delete(wl_app, "gamma")
    op.assert_called_once_with("gamma")
    assert state["last_update"] == "delete-gamma"
    assert "Removed: Gamma list" in _component_text(alert)
    assert not path.exists()
    assert _key(FICTIVA) is None
    assert "gamma" not in _state_file(project)["enabled_lists"]

    _restart(project)
    assert _key(FICTIVA) is None
    assert "gamma" not in get_watchlist_service().state().enabled_lists


def test_a_builtin_list_cannot_be_deleted(project, wl_app):
    from dash import no_update
    from nanometa_live.core.watchlist.service import BUILTIN_LIST_SENTENCE

    builtin = next(meta for meta in _get_watchlist_loader().discover_watchlists()
                   if meta.source == "builtin")
    before = _state_file(project)
    state, alert = _delete(wl_app, builtin.id)
    assert state is no_update
    assert BUILTIN_LIST_SENTENCE in _component_text(alert)
    assert Path(builtin.file_path).exists()
    assert _state_file(project) == before
    # A list of the project's own folder is not deletable either.
    state, alert = _delete(wl_app, "alpha")
    assert state is no_update
    assert BUILTIN_LIST_SENTENCE in _component_text(alert)
    assert (project / "watchlists" / "alpha.yaml").exists()


def test_a_refused_delete_states_the_sentence(wl_app):
    from dash import no_update

    service = _refused_service()
    service.delete_list.return_value = REFUSED
    service.version = REFUSED.version  # a refusal that changed nothing
    with patch.object(_wt(), "get_watchlist_service", return_value=service):
        state, alert = _delete(wl_app, "gamma")
    assert state is no_update
    assert REFUSED.sentence in _component_text(alert)


def test_verification_results_are_applied_through_the_service_and_survive_a_restart(
        project, wl_app):
    from nanometa_live.core.watchlist.service import ensure_manager_loaded
    from nanometa_live.core.watchlist.watchlist_manager import WatchlistManager

    wt = _wt()
    config = _boot_config(project)
    live = get_watchlist_manager()
    key = _key(TULARENSIS)

    # The worker runs in its own process: an empty manager there, loaded
    # from the project's state file through ensure_manager_loaded.
    worker_manager = WatchlistManager()
    loads = []

    def load(cfg):
        loads.append(cfg)
        ensure_manager_loaded(cfg, manager=worker_manager)

    def verify(taxids, use_ncbi, use_gtdb, progress_callback, offline_mode):
        for taxid in taxids:
            entry = worker_manager._entries[int(taxid)]
            entry.validated = True
            entry.validation_date = "2026-12-03"
            entry.ncbi_link = "https://www.ncbi.nlm.nih.gov/taxonomy/263"
            entry.api_sciname = "Francisella tularensis"
        return {"validated": len(taxids), "failed": 0}

    worker_manager.bulk_validate_entries = verify
    worker = get_callback_fn(wl_app, "watchlist-validation-results.data")
    with patch.object(wt, "ensure_manager_loaded", side_effect=load), \
            patch.object(wt, "get_watchlist_manager", return_value=worker_manager):
        payload = worker(lambda *_a: None, {"scope": "row", "taxid": key},
                         ["ncbi"], config)
    assert loads == [config]
    assert [p["entry_id"] for p in payload["results"]] == [TULARENSIS]
    # Nothing reached the live manager from the worker.
    assert not live.get_all_entries()[key].validated

    service = get_watchlist_service()
    finalize = get_callback_fn(wl_app, "toast-message.data",
                               input_contains="watchlist-validation-results")
    with patch.object(service, "apply_verification",
                      wraps=service.apply_verification) as op:
        tab_state, refresh, toast = finalize(payload, 0)
    op.assert_called_once_with(payload["results"])
    assert tab_state["last_update"] and refresh == 1
    assert "Validated 1 of 1 entries" in toast["message"]
    assert "1 verification result saved." in toast["message"]
    assert get_watchlist_manager().get_all_entries()[key].validated
    records = _state_file(project)["verification"]
    assert [r["name"] for r in records] == ["Francisella tularensis"]

    _restart(project)
    entry = _entry(TULARENSIS)
    assert entry.validated and entry.ncbi_link.endswith("/263")


def test_a_verification_that_fills_a_taxid_is_applied_to_its_entry(project, wl_app):
    """Verification can fill an entry's NCBI taxid (a name-only entry found
    by name), which changes its stable id. The worker takes each id before
    the check, so the main process names the entry it holds (Ruling I)."""
    from nanometa_live.core.watchlist.service import ensure_manager_loaded
    from nanometa_live.core.watchlist.watchlist_manager import WatchlistManager

    _write_list(project / "watchlists", "delta", {
        "version": "2.0", "metadata": {"name": "Delta list"},
        "pathogens": [{"name": "Examplea nomen", "threat_level": "high",
                       "alert_threshold": 5}]})
    _get_watchlist_loader().invalidate_cache()
    service = get_watchlist_service()
    assert service.set_list_enabled("delta", True).ok
    nomen = stable_entry_id(None, None, "Examplea nomen")
    key = _key(nomen)
    assert key is not None

    wt = _wt()
    worker_manager = WatchlistManager()

    def verify(taxids, use_ncbi, use_gtdb, progress_callback, offline_mode):
        for taxid in taxids:
            entry = worker_manager._entries[int(taxid)]
            entry.taxid = 999_994          # found by name
            entry.validated = True
            entry.api_sciname = "Examplea nomen"
        return {"validated": len(taxids), "failed": 0}

    worker_manager.bulk_validate_entries = verify
    worker = get_callback_fn(wl_app, "watchlist-validation-results.data")
    with patch.object(wt, "ensure_manager_loaded",
                      side_effect=lambda cfg: ensure_manager_loaded(
                          cfg, manager=worker_manager)), \
            patch.object(wt, "get_watchlist_manager", return_value=worker_manager):
        payload = worker(lambda *_a: None, {"scope": "row", "taxid": key},
                         ["ncbi"], _boot_config(project))
    assert [p["entry_id"] for p in payload["results"]] == [nomen]

    finalize = get_callback_fn(wl_app, "toast-message.data",
                               input_contains="watchlist-validation-results")
    _tab, _refresh, toast = finalize(payload, 0)
    assert "1 verification result saved." in toast["message"]
    assert toast["type"] == "success"
    assert get_watchlist_manager().get_all_entries()[key].validated


def test_a_verification_that_names_no_entry_is_a_warning(project, wl_app):
    finalize = get_callback_fn(wl_app, "toast-message.data",
                               input_contains="watchlist-validation-results")
    _tab, _refresh, toast = finalize(
        {"results": [{"entry_id": "0" * 20, "name": "Nothing held",
                      "validated": True}],
         "validated": 1, "failed": 0, "total": 1, "apis": ["NCBI"]}, 0)
    assert "No verification result named an entry." in toast["message"]
    assert toast["type"] == "warning"


def test_a_refused_verification_states_the_sentence(wl_app):
    from dash import no_update

    service = _refused_service()
    service.apply_verification.return_value = REFUSED
    finalize = get_callback_fn(wl_app, "toast-message.data",
                               input_contains="watchlist-validation-results")
    with patch.object(_wt(), "get_watchlist_service", return_value=service):
        tab_state, refresh, toast = finalize(
            {"results": [{"entry_id": TULARENSIS}], "validated": 1, "total": 1}, 0)
    assert tab_state is no_update and refresh is no_update
    assert toast["message"] == REFUSED.sentence


# --------------------------------------------------------------------------- #
# The fence
# --------------------------------------------------------------------------- #

#: The manager methods that change the watchlist.
MANAGER_MUTATORS = ("toggle_entry", "set_entries_enabled", "enable_watchlist",
                    "disable_watchlist", "add_custom_entry", "remove_entry",
                    "apply_validation_results", "update_entry_threshold",
                    "toggle_category", "reload_custom_yaml_file", "load_config")

def _receiver_is_allowed(method: str, receiver: str, rel: str) -> bool:
    """A call on the watchlist service, or a configuration file loader's
    ``load_config`` (``ConfigLoader``), which is not the manager's."""
    if re.search(r"\bservice\b|watchlist_service|get_watchlist_service\(\)", receiver):
        return True
    if method == "load_config":
        return ("loader" in receiver.lower() or "ConfigLoader(" in receiver
                or (receiver == "self" and rel == "core/config/config_loader.py"))
    return False


def test_only_the_service_calls_a_manager_mutator():
    found = []
    for path in sorted(PACKAGE.rglob("*.py")):
        rel = str(path.relative_to(PACKAGE))
        if rel.startswith("core/watchlist/"):
            continue
        tree = ast.parse(path.read_text())
        for func in ast.walk(tree):
            if not isinstance(func, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for call in ast.walk(func):
                if not (isinstance(call, ast.Call)
                        and isinstance(call.func, ast.Attribute)
                        and call.func.attr in MANAGER_MUTATORS):
                    continue
                receiver = ast.unparse(call.func.value)
                if _receiver_is_allowed(call.func.attr, receiver, rel):
                    continue
                found.append((rel, func.name, call.func.attr, call.lineno))
    # A nested function is walked from its enclosing one too: one row per
    # (file, line), named by the innermost function.
    by_line = {}
    for rel, name, method, line in found:
        by_line[(rel, line)] = (rel, name, method)
    assert by_line == {}, sorted(by_line.values())


# --------------------------------------------------------------------------- #
# An open tab follows a change made elsewhere (Task 12b, fix round 1)
# --------------------------------------------------------------------------- #
# An open Dash Watchlist tab follows a watchlist change made elsewhere
# (plan 4d Task 12b; design goal 4, decision 12), and renders a change made
# in the tab itself once.
#
# ``follow_watchlist_service`` (Inputs ``config-announced``, which
# ``sse_client.js`` marks on ``config.changed``, and the polling tick)
# notices that the service's version is past both the one this tab recorded
# (``watchlist-version-seen``) and the one its ``watchlist-tab-state``
# carries (every writer puts the version its change produced there,
# ``app/utils/watchlist_follow.tab_state``) and arms one check;
# ``render_watchlist_followed`` bumps ``watchlist-tab-state`` at the check
# if the version is still past. A change made in the tab sends its
# ``config.changed`` before its own answer arrives (measured in Chromium);
# by the check the answer has arrived. Browser checks:
# ``tests/e2e/test_v2_watchlist.py::test_an_open_dash_watchlist_tab_follows_a_change_from_v2``
# and ``::test_a_change_made_in_the_dash_tab_is_rendered_once``.

TAB = PACKAGE / "app" / "tabs" / "watchlist_tab.py"


def _notice(app):
    return get_callback_fn(app, "watchlist-follow-check", input_contains="config-announced")


def _render(app):
    return get_callback_fn(app, "watchlist-tab-state",
                           input_contains="watchlist-follow-check")


def _record(app):
    return get_callback_fn(app, "watchlist-version-seen", input_contains="watchlist-tab-state")


def _changed_here(tag):
    """The ``watchlist-tab-state`` a change callback of the tab answers with."""
    from nanometa_live.app.utils.watchlist_follow import tab_state
    return tab_state(tag)


def test_the_tab_records_the_version_its_renders_read(project, wl_app):
    assert _record(wl_app)({}) == get_watchlist_service().version


def test_a_change_made_elsewhere_is_noticed_and_rendered(project, wl_app):
    service = get_watchlist_service()
    seen = _record(wl_app)({})
    held = _changed_here("page load")
    assert service.set_list_enabled("beta", True).ok          # as /v2 does
    assert _notice(wl_app)({"version": "x"}, None, seen, held, 0) == (False, 1)
    state, recorded, disabled = _render(wl_app)(1, seen, held)
    assert recorded == service.version != seen and disabled is True
    assert state == {"last_update": f"followed-{service.version}",
                     "version": service.version}


def test_the_polling_tick_alone_notices_a_change(project, wl_app):
    """Without an event stream ``config-announced`` never moves; the tick
    picks the change up and arms one more check than has fired."""
    service = get_watchlist_service()
    seen = _record(wl_app)({})
    assert service.set_list_enabled("beta", True).ok
    assert _notice(wl_app)(None, 7, seen, {}, 3) == (False, 4)


def test_nothing_new_is_neither_noticed_nor_rendered(project, wl_app):
    from dash import no_update
    seen = _record(wl_app)({})
    with pytest.raises(PreventUpdate):
        _notice(wl_app)(None, 3, seen, {}, 0)
    with pytest.raises(PreventUpdate):
        _notice(wl_app)({"version": "x"}, None, seen, {}, 0)
    assert _render(wl_app)(1, seen, {}) == (no_update, no_update, True)
    with pytest.raises(PreventUpdate):
        _render(wl_app)(0, seen, {})                        # armed, not fired


def test_a_change_this_tab_made_is_rendered_once_when_its_event_comes_first(
        project, wl_app):
    """The usual order (measured in Chromium): the change's config.changed
    reaches the page while its own answer is on the way, so the notice sees
    neither the recorded nor the carried version and arms the check. The
    answer then arrives carrying the version it produced, and the check
    renders nothing."""
    from dash import no_update
    service = get_watchlist_service()
    seen = _record(wl_app)({})
    before = _changed_here("page load")
    assert service.set_list_enabled("beta", True).ok          # the click's change
    assert _notice(wl_app)({"version": "x"}, None, seen, before, 0) == (False, 1)
    answer = _changed_here("enable-beta")                     # the click's answer
    assert answer["version"] == service.version
    assert _render(wl_app)(1, seen, answer) == (no_update, no_update, True)


def test_a_change_this_tab_made_is_rendered_once_when_its_answer_comes_first(
        project, wl_app):
    service = get_watchlist_service()
    seen = _record(wl_app)({})
    assert service.set_list_enabled("beta", True).ok
    answer = _changed_here("enable-beta")
    with pytest.raises(PreventUpdate):
        _notice(wl_app)({"version": "x"}, None, seen, answer, 0)
    with pytest.raises(PreventUpdate):                         # and once recorded
        _notice(wl_app)({"version": "x"}, None, _record(wl_app)(answer), {}, 0)


def test_the_tick_takes_on_another_instances_change(project, wl_app):
    """D2b: another instance on the project writes the state file; the
    tick's ``refresh_if_changed`` loads it and the tab notices."""
    service = get_watchlist_service()
    seen = _record(wl_app)({})
    other = WatchlistService(manager=WatchlistManager())
    other.boot({"project_dir": str(project),
                "data_dir": str(project.parent / "data")})
    assert other.set_list_enabled("beta", True).ok
    assert _notice(wl_app)(None, 9, seen, {}, 0) == (False, 1)
    assert service.version != seen
    assert "beta" in service.manager.enabled_watchlist_ids()


def test_the_follow_is_synchronous_and_keeps_no_module_state():
    """Both callbacks run in the main process (the notice takes the per-tick
    Input, so a background callback would spawn a process per tick), and
    what the tab rendered lives in its Stores, never a module variable."""
    tree = ast.parse(TAB.read_text())
    for name, needs in (("follow_watchlist_service", ("update-interval", "config-announced")),
                        ("render_watchlist_followed", ("watchlist-follow-check",))):
        fn = next(n for n in ast.walk(tree)
                  if isinstance(n, ast.FunctionDef) and n.name == name)
        decorator = ast.unparse(fn.decorator_list[0])
        assert all(n in decorator for n in needs), name
        assert "background" not in decorator, name
        assert "State('watchlist-version-seen'" in decorator, name
        assert "State('watchlist-tab-state'" in decorator, name
        assert not [n for n in ast.walk(fn) if isinstance(n, (ast.Global, ast.Nonlocal))]


def test_every_writer_of_the_tab_state_carries_the_version():
    """A ``watchlist-tab-state`` value written without the version its change
    produced would make the follow render that change a second time."""
    literal = re.compile(r"""\{\s*["']last_update["']""")
    offenders = [f"{path.relative_to(ROOT)}:{n}"
                 for path in (PACKAGE / "app").rglob("*.py")
                 if path.name != "watchlist_follow.py"
                 for n, line in enumerate(path.read_text().splitlines(), 1)
                 if literal.search(line)]
    assert offenders == []
