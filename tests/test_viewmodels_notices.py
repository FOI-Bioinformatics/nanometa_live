"""The general alerts are computed once per results folder and epoch.

The alert engine is one object per process and keeps a history, so a list
computed once per reader (the hub, each Dash tab, each API request) would
advance that history once per reader and leave Dash and the API with
different lists. ``gather_notices`` computes the list once per (results
folder, freshness epoch, run state, watchlist, sample list) and hands every
reader the same ``NoticeList``.

The quality figures the alerts state are estimates (a 0 to 100 score from
the seqkit Q20 share or the NanoPlot mean quality, adjusted for read
length and the unclassified share, for the run; the table
grade mapped to a number for a sample); the messages say so and name the
source.
"""

import os
import random
import re
import threading
import time
import uuid
from unittest.mock import MagicMock, patch

from tests.memo_handshakes import TIMEOUT_S, ArrivalLocks, Gate

import pytest

from nanometa_live.app.tabs import dashboard_helpers as dh
from nanometa_live.app.tabs import dashboard_tab as dash_mod
from nanometa_live.app.tabs.dashboard_tab import register_dashboard_callbacks
from nanometa_live.core.testing.mock_data_generator import (
    MockDataScenario, generate_test_dataset,
)
from nanometa_live.core.utils import alert_engine as ae
from nanometa_live.core.utils import loader_utils
from nanometa_live.viewmodels import notices as nv
from dash_test_utils import get_callback_fn, make_callback_app

pytestmark = pytest.mark.unit

SAMPLES = ["barcode01", "barcode02", "barcode03"]
AVAILABLE = ["All Samples"] + SAMPLES

#: Watched entries for the three rare pathogens the mock scenario always
#: writes into every sample (Y. pestis 632, B. anthracis 1392, C. botulinum
#: 1491).
WATCHED = [
    {"name": "Yersinia pestis", "taxid": 632, "db_taxid": None,
     "common_name": "Plague", "threat_level": "critical",
     "alert_threshold": 1, "enabled": True},
    {"name": "Bacillus anthracis", "taxid": 1392, "db_taxid": None,
     "common_name": "Anthrax", "threat_level": "high",
     "alert_threshold": 1, "enabled": True},
    {"name": "Clostridium botulinum", "taxid": 1491, "db_taxid": None,
     "common_name": "", "threat_level": "moderate",
     "alert_threshold": 1, "enabled": True},
]

#: A finished run with one error and a backlog under the alert threshold.
STATUS = {"running": False, "completed": True, "errors": ["x"],
          "files_waiting": 3, "files_processed": 1}


@pytest.fixture(scope="module")
def tree(tmp_path_factory):
    d = tmp_path_factory.mktemp("notices_tree")
    state = random.getstate()
    random.seed(20261128)
    try:
        generate_test_dataset(str(d),
                              scenario=MockDataScenario.PATHOGEN_DETECTED,
                              num_samples=3)
    finally:
        random.setstate(state)
    old = time.time() - 30
    for dp, _dirs, files in os.walk(str(d)):
        for f in files:
            os.utime(os.path.join(dp, f), (old, old))
    return str(d)


@pytest.fixture(autouse=True)
def _fresh_state(monkeypatch):
    loader_utils.clear_all_loader_caches()
    nv.clear_notices_memo()
    monkeypatch.setattr(ae, "_alert_engine", ae.AlertEngine())
    monkeypatch.setattr(dh, "_get_active_watchlist_entries",
                        lambda config: [dict(e) for e in WATCHED])
    # The run-wide score is 50 (below the 55 target), as a run whose seqkit
    # Q20 share is 50% would give.
    monkeypatch.setattr(dh, "_estimate_quality_score", lambda *a, **k: 50)
    monkeypatch.setattr(loader_utils, "_freshness_epoch", 7)
    yield
    nv.clear_notices_memo()
    loader_utils.clear_all_loader_caches()


def _config(tree):
    return {"results_output_directory": tree}


def _gather(tree, status=STATUS, available=AVAILABLE):
    return nv.gather_notices(config=_config(tree), main_dir=tree,
                             status=status, available_samples=available)


class _CountingEngine:
    """Counts calls into the process engine's ``generate_alerts``."""

    def __init__(self, gate=None):
        """``gate`` is called inside each computation, so a test holds the
        computation on an Event or Barrier instead of on the clock."""
        self.calls = 0
        self.gate = gate
        self._lock = threading.Lock()
        engine = ae.get_alert_engine()
        self._real = engine.generate_alerts
        engine.generate_alerts = self

    def __call__(self, *args, **kwargs):
        with self._lock:
            self.calls += 1
        if self.gate is not None:
            self.gate()
        return self._real(*args, **kwargs)


def _history_messages():
    return [a.message for a in ae.get_alert_engine().alert_history]


# --------------------------------------------------------------------------- #
# One computation per epoch
# --------------------------------------------------------------------------- #

def test_one_computation_per_epoch_whatever_the_readers(tree):
    counting = _CountingEngine()
    hub, dash_tab, api_request = _gather(tree), _gather(tree), _gather(tree)
    assert counting.calls == 1
    assert hub is dash_tab is api_request
    first_order = _history_messages()
    assert len(first_order) == len(hub.notices) > 0

    # The same three readers in another order leave the same history.
    ae._alert_engine = ae.AlertEngine()
    nv.clear_notices_memo()
    counting = _CountingEngine()
    lists = [_gather(tree) for _ in range(3)][::-1]
    assert counting.calls == 1
    assert _history_messages() == first_order
    assert [n.message for n in lists[0].notices] == [
        n.message for n in hub.notices]


def _gated_engine(together=1):
    """The process engine's ``generate_alerts`` held at a ``Gate``."""
    engine = ae.get_alert_engine()
    gate = Gate(engine.generate_alerts, together)
    engine.generate_alerts = gate
    return gate


def _start(target, *args):
    thread = threading.Thread(target=target, args=args, daemon=True)
    thread.start()
    return thread


def test_concurrent_first_readers_compute_once(tree, monkeypatch):
    arrived = threading.Event()
    seen = []
    real_signature = nv._signature

    def signature(*args, **kwargs):
        key = real_signature(*args, **kwargs)
        seen.append(key)
        if len(seen) == 3:
            arrived.set()          # all three readers hold their key
        return key

    monkeypatch.setattr(nv, "_signature", signature)
    # The computation waits until every reader has asked, so a missing
    # per-key lock lets the others compute as well.
    counting = _CountingEngine(gate=lambda: arrived.wait(10))
    barrier = threading.Barrier(3)
    results = []

    def reader():
        barrier.wait()
        results.append(_gather(tree))

    threads = [threading.Thread(target=reader) for _ in range(3)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert arrived.is_set()
    assert counting.calls == 1
    assert results[0] is results[1] is results[2]
    assert len(_history_messages()) == len(results[0].notices)


def test_a_new_epoch_computes_again(tree, monkeypatch):
    counting = _CountingEngine()
    first = _gather(tree)
    monkeypatch.setattr(loader_utils, "_freshness_epoch", 8)
    second = _gather(tree)
    _gather(tree)
    assert counting.calls == 2
    assert first is not second
    assert len(_history_messages()) == len(first.notices) + len(second.notices)


def test_a_run_state_change_computes_again_in_one_epoch(tree):
    counting = _CountingEngine()
    finished = _gather(tree)
    running = _gather(tree, status={**STATUS, "running": True,
                                    "completed": False})
    assert counting.calls == 2
    assert any(n.message.startswith("Analysis completed")
               for n in finished.notices)
    assert not any(n.message.startswith("Analysis completed")
                   for n in running.notices)


def test_a_watchlist_change_computes_again_in_one_epoch(tree, monkeypatch):
    counting = _CountingEngine()
    before = _gather(tree)
    monkeypatch.setattr(dh, "_get_active_watchlist_entries",
                        lambda config: [dict(WATCHED[0])])
    after = _gather(tree)
    assert counting.calls == 2
    assert sum(n.kind == "pathogen" for n in before.notices) == 3
    assert sum(n.kind == "pathogen" for n in after.notices) == 1


def test_epoch_zero_bypasses_the_memo(tree, monkeypatch):
    monkeypatch.setattr(loader_utils, "_freshness_epoch", 0)
    counting = _CountingEngine()
    _gather(tree)
    _gather(tree)
    assert counting.calls == 2


def test_the_memo_holds_at_most_four_entries(tree):
    for n in range(6):
        _gather(tree, status={**STATUS, "errors": ["x"] * (n + 1)})
    assert len(nv._notices_memo) == 4


@pytest.mark.parametrize("other", [
    {"files_processed": 2},                      # technical details only
    {"files_waiting": 10},                       # backlog under the threshold
    {"completed": True, "running": False, "files_processed": 40},
], ids=["processed", "pending_below_threshold", "processed_at_end"])
def test_status_fields_that_change_no_notice_share_a_key(tree, other):
    counting = _CountingEngine()
    first = _gather(tree)
    second = _gather(tree, status={**STATUS, **other})
    assert counting.calls == 1
    assert second is first
    assert len(_history_messages()) == len(first.notices)


def test_a_running_flag_without_completion_shares_a_key(tree):
    counting = _CountingEngine()
    idle = {**STATUS, "completed": False, "running": False}
    _gather(tree, status=idle)
    _gather(tree, status={**idle, "running": True})
    assert counting.calls == 1


@pytest.mark.parametrize("a,b", [
    ({"errors": ["x"]}, {"errors": ["x", "y"]}),
    ({"files_waiting": 70}, {"files_waiting": 80}),
    ({"files_waiting": 3}, {"files_waiting": 80}),
], ids=["error_count", "pending_above_threshold", "pending_crosses"])
def test_status_fields_that_change_a_notice_compute_again(tree, a, b):
    counting = _CountingEngine()
    first = _gather(tree, status={**STATUS, **a})
    second = _gather(tree, status={**STATUS, **b})
    assert counting.calls == 2
    assert {n.message for n in first.notices} != {
        n.message for n in second.notices}


def test_a_hit_never_waits_behind_another_key(tree):
    hit_status = {**STATUS, "errors": []}
    _gather(tree, status=hit_status)          # key A is now kept
    inside = threading.Event()
    release = threading.Event()

    def gate():
        inside.set()
        release.wait(10)

    _CountingEngine(gate=gate)                # a computation holds until released
    other = threading.Thread(target=_gather, args=(tree,))
    other.start()                              # key B, computing and held
    try:
        assert inside.wait(10)
        hit = threading.Thread(target=_gather, args=(tree, hit_status))
        hit.start()
        hit.join(10)
        waited = hit.is_alive()               # still blocked while B is held
    finally:
        release.set()
        other.join()
    assert not waited, "a hit for A waited behind the computation of B"


def test_two_keys_compute_side_by_side_and_each_once(tree):
    # Both computations must be inside the engine at once to pass the
    # barrier; computed one after the other the first never meets the
    # second, the barrier breaks and the test fails.
    both_inside = threading.Barrier(2)
    counting = _CountingEngine(gate=lambda: both_inside.wait(10))
    barrier = threading.Barrier(4)
    statuses = [STATUS, STATUS, {**STATUS, "errors": []},
                {**STATUS, "errors": []}]
    results = {}

    def reader(i):
        barrier.wait()
        results[i] = _gather(tree, status=statuses[i])

    threads = [threading.Thread(target=reader, args=(i,)) for i in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not both_inside.broken, "the two keys did not compute together"
    assert counting.calls == 2
    assert results[0] is results[1] and results[2] is results[3]


def test_counts_are_read_only(tree):
    view = _gather(tree)
    with pytest.raises(TypeError):
        view.counts["total"] = 0
    with pytest.raises(TypeError):
        nv.EMPTY_NOTICES.counts["total"] = 1


def test_memo_is_reset_by_both_paths(tree):
    from scripts.perf import instrument

    _gather(tree)
    assert nv._notices_memo
    loader_utils.clear_all_loader_caches()
    assert not nv._notices_memo
    _gather(tree)
    assert nv._notices_memo
    instrument.reset_caches()
    assert not nv._notices_memo


# --------------------------------------------------------------------------- #
# The correction: estimated quality is worded as an estimate
# --------------------------------------------------------------------------- #

def test_quality_message_says_estimated(tree):
    """Both quality figures the alerts state say they are estimates and
    name their source.

    A sample graded "Good" is handed to the engine as 80 with the grade as
    its source; no grade maps below the engine's critical floor of 40 (Poor
    is 40), so the per-sample message is checked on the engine with the
    source ``_generate_alerts`` sends.
    """
    seen = {}
    engine = ae.get_alert_engine()
    real = engine.generate_alerts

    def spy(status, samples, *args, **kwargs):
        seen["samples"] = samples
        return real(status, samples, *args, **kwargs)

    engine.generate_alerts = spy
    view = _gather(tree)
    quality = [n.message for n in view.notices if n.kind == "quality"]
    assert ("Overall quality is estimated at 50.0% (from the seqkit Q20 "
            "share or the NanoPlot mean quality, adjusted for read length "
            "(N50) and the unclassified share; target: >55%)") in quality
    good = [s for s in seen["samples"] if s["name"] == "barcode01"][0]
    assert good["pass_rate"] == 80
    assert good["pass_rate_source"] == "the sample's classification grade"

    alerts = ae.AlertEngine().generate_alerts(
        {"running": True},
        [{**good, "pass_rate": 25.0}])
    low = [a["message"] for a in alerts if a["category"] == "quality"]
    assert low == ["Low quality detected in 1 sample(s): barcode01 "
                   "(estimated 25.0% from the sample's classification grade)"]


def test_a_measured_pass_rate_keeps_its_wording():
    """The exported report hands the engine a measured QC pass share and no
    source: that message is not an estimate and keeps its wording."""
    alerts = ae.AlertEngine().generate_alerts(
        {}, [{"name": "barcode01", "pass_rate": 25.0, "reads": 500}],
        qc_stats={"total_reads": 10, "pass_rate": 50.0,
                  "classified_rate": None})
    messages = [a["message"] for a in alerts]
    assert "Overall quality is 50.0% (target: >55%)" in messages
    assert ("Low quality detected in 1 sample(s): barcode01 (25.0%)"
            in messages)


# --------------------------------------------------------------------------- #
# The oracle: today's Dash callbacks
# --------------------------------------------------------------------------- #

def _dash_items(panel):
    """(heading, icon, message, time) per alert of Dash's rendered list."""
    items, heading = [], None
    for item in panel.children:
        child = item.children
        if not isinstance(child, list):
            heading = child.children
            continue
        icon_el, span = child[0].children
        icon = [c for c in icon_el.className.split() if c.startswith("bi-")][0]
        items.append((heading, icon, span.children, child[1].children))
    return items


def test_notices_equal_todays_list_otherwise(tree):
    app = make_callback_app(register_dashboard_callbacks)
    config = _config(tree)
    fake = MagicMock(triggered_id="results-fingerprint",
                     triggered=[{"prop_id": "results-fingerprint.data"}])
    with patch.object(dash_mod, "ctx", fake):
        cache = get_callback_fn(app, "dashboard-overall-status-cache")(
            f"fp-{uuid.uuid4()}", 0, None, config, STATUS, AVAILABLE)
    panel, count, _colour = get_callback_fn(app, "dashboard-alerts-panel")(
        cache, config, AVAILABLE)
    dash_items = _dash_items(panel)

    view = _gather(tree)
    assert count == str(len(view.notices)) == str(view.counts["total"])
    assert sorted((icon, msg) for _h, icon, msg, _t in dash_items) == sorted(
        (n.icon, n.message) for n in view.notices)
    # Every kind of notice the tree raises is present: three pathogens, the
    # run-wide quality estimate, the error, the completion.
    kinds = [n.kind for n in view.notices]
    assert kinds.count("pathogen") == 3
    assert {"quality", "system", "completion"} <= set(kinds)
    # Most severe first, as the engine orders them.
    order = ["critical", "warning", "info", "success"]
    assert [order.index(n.level) for n in view.notices] == sorted(
        order.index(n.level) for n in view.notices)
    for level in order:
        assert view.counts[level] == sum(n.level == level
                                         for n in view.notices)
    # The time is Dash's text, and the number it came from.
    for n in view.notices:
        assert re.fullmatch(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}", n.at_text)
        assert time.strftime("%Y-%m-%d %H:%M:%S",
                             time.localtime(n.at)) == n.at_text
    for (_h, _i, _m, dash_time) in dash_items:
        assert re.fullmatch(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}", dash_time)


def test_the_kinds_are_the_engine_categories(tree):
    view = _gather(tree)
    by_message = {n.message: n.kind for n in view.notices}
    assert by_message["1 error(s) detected during processing"] == "system"
    assert [k for m, k in by_message.items()
            if m.startswith("Analysis completed")] == ["completion"]
    assert [k for m, k in by_message.items()
            if m.startswith("CRITICAL PATHOGEN")] == ["pathogen"]
    assert [k for m, k in by_message.items()
            if m.startswith("Overall quality")] == ["quality"]


def test_the_groups_are_dashs_headings_in_dashs_order(tree):
    """Five categories: pathogen and quality first, then system, data and
    completion in their order of appearance, under Dash's own headings.

    barcode99 is listed but has no report, so its row reads 0 reads and the
    engine raises the data category's low-yield notice.
    """
    available = AVAILABLE + ["barcode99"]
    app = make_callback_app(register_dashboard_callbacks)
    config = _config(tree)
    fake = MagicMock(triggered_id="results-fingerprint",
                     triggered=[{"prop_id": "results-fingerprint.data"}])
    with patch.object(dash_mod, "ctx", fake):
        cache = get_callback_fn(app, "dashboard-overall-status-cache")(
            f"fp-{uuid.uuid4()}", 0, None, config, STATUS, available)
    panel, _count, _colour = get_callback_fn(app, "dashboard-alerts-panel")(
        cache, config, available)
    dash_items = [(h, icon, msg) for h, icon, msg, _t in _dash_items(panel)]

    view = _gather(tree, available=available)
    ours = [(g.heading, n.icon, n.message)
            for g in view.groups for n in g.notices]
    assert ours == dash_items
    assert [g.heading for g in view.groups] == [
        "Pathogen Alerts", "Quality Alerts", "System Alerts", "Data Alerts",
        "Completion Alerts"]
    assert [g.kind for g in view.groups] == [
        "pathogen", "quality", "system", "data", "completion"]
    for group in view.groups:
        assert all(n.kind == group.kind for n in group.notices)
    assert sorted(id(n) for g in view.groups for n in g.notices) == sorted(
        id(n) for n in view.notices)


def test_no_notice_is_resolved(tree):
    """The engine never marks an alert resolved; the flag Dash's list reads
    is carried and is always false."""
    view = _gather(tree)
    assert view.notices
    assert not any(n.resolved for n in view.notices)


# --------------------------------------------------------------------------- #
# States
# --------------------------------------------------------------------------- #

def test_no_results_folder_is_an_empty_list(tmp_path):
    view = nv.gather_notices(config={}, main_dir=str(tmp_path / "missing"),
                             status={"running": False},
                             available_samples=["All Samples"])
    assert view.notices == ()
    assert view.counts == {"total": 0, "critical": 0, "warning": 0,
                           "info": 0, "success": 0}


def test_a_failed_computation_is_a_notice_and_is_not_kept(tree, monkeypatch):
    def broken(*_a, **_k):
        raise OSError("disk went away")

    monkeypatch.setattr(dh, "_calculate_overall_status", broken)
    view = _gather(tree)
    assert [(n.kind, n.level, n.message) for n in view.notices] == [
        ("pipeline", "critical",
         "The alerts could not be computed: disk went away")]
    notice = view.notices[0]
    assert notice.at_text == time.strftime("%Y-%m-%d %H:%M:%S",
                                           time.localtime(notice.at))
    assert [(g.kind, g.heading) for g in view.groups] == [
        ("pipeline", "Pipeline Alerts")]
    assert view.counts["critical"] == 1
    assert not nv._notices_memo


def test_a_failure_is_logged_once_per_message(tree, monkeypatch, caplog):
    message = {"text": "disk went away"}

    def broken(*_a, **_k):
        raise OSError(message["text"])

    monkeypatch.setattr(dh, "_calculate_overall_status", broken)
    caplog.set_level("DEBUG", logger=nv.logger.name)

    def records(level):
        return [r for r in caplog.records
                if r.name == nv.logger.name and r.levelname == level]

    for _ in range(5):
        _gather(tree)
    assert len(records("WARNING")) == 1
    assert "disk went away" in records("WARNING")[0].getMessage()
    assert records("WARNING")[0].exc_info is None
    assert records("ERROR") == []
    assert all(r.exc_info for r in records("DEBUG"))
    assert len(records("DEBUG")) == 5

    message["text"] = "permission denied"
    _gather(tree)
    _gather(tree)
    assert len(records("WARNING")) == 2
    assert "permission denied" in records("WARNING")[1].getMessage()

    monkeypatch.undo()
    monkeypatch.setattr(ae, "_alert_engine", ae.AlertEngine())
    monkeypatch.setattr(dh, "_get_active_watchlist_entries",
                        lambda config: [dict(e) for e in WATCHED])
    monkeypatch.setattr(dh, "_estimate_quality_score", lambda *a, **k: 50)
    monkeypatch.setattr(loader_utils, "_freshness_epoch", 7)
    _gather(tree)
    recovered = [r for r in records("INFO") if "again" in r.getMessage()]
    assert len(recovered) == 1
    # A failure after the recovery is logged again (a new epoch: the
    # recovered list is kept for epoch 7).
    message["text"] = "disk went away"
    monkeypatch.setattr(dh, "_calculate_overall_status", broken)
    monkeypatch.setattr(loader_utils, "_freshness_epoch", 8)
    _gather(tree)
    assert len(records("WARNING")) == 3
    assert len(nv._logged_failures) <= nv._LOGGED_FAILURES_MAX


# --------------------------------------------------------------------------- #
# The pathogen group is capped as the alert panel is
# --------------------------------------------------------------------------- #

def _notice(kind, level, message, subject=None):
    return nv.Notice(kind=kind, level=level, icon=nv.LEVEL_ICONS[level],
                     message=message, at=0.0, at_text="", subject=subject)


def _pathogen_notices(n):
    """``n`` pathogen notices in threat order (a third critical), each
    naming its organism, and 35 quality notices."""
    out = [_notice("pathogen", "critical" if i < n // 3 else "warning",
                   f"Organism {i:03d} detected", f"Organism {i:03d}")
           for i in range(n)]
    out += [_notice("quality", "warning", f"Sample {i} quality")
            for i in range(35)]
    return tuple(out)


def test_the_pathogen_group_is_capped_with_the_panels_words():
    from nanometa_live.app.tabs.dashboard_helpers import ALERT_PANEL_CARD_CAP
    from nanometa_live.viewmodels.alerts import overflow_sentence
    notices = _pathogen_notices(ALERT_PANEL_CARD_CAP + 99)
    listed = nv._notice_list(notices)
    pathogen, quality = listed.groups
    assert len(pathogen.notices) == ALERT_PANEL_CARD_CAP
    assert [n.subject for n in pathogen.notices] == [
        f"Organism {i:03d}" for i in range(ALERT_PANEL_CARD_CAP)]
    assert pathogen.hidden_count == 99
    assert pathogen.hidden_text == overflow_sentence(
        99, ("Organism 030", "Organism 031", "Organism 032"))
    assert pathogen.hidden_text.startswith(
        "...and 99 more watched organisms above threshold (Organism 030, ")
    # Other groups are not capped, and the counts cover every notice.
    assert (len(quality.notices), quality.hidden_count,
            quality.hidden_text) == (35, 0, None)
    assert listed.counts["total"] == ALERT_PANEL_CARD_CAP + 99 + 35
    assert len(listed.notices) == listed.counts["total"]


def test_under_the_cap_nothing_changes():
    from nanometa_live.app.tabs.dashboard_helpers import ALERT_PANEL_CARD_CAP
    notices = _pathogen_notices(ALERT_PANEL_CARD_CAP)
    pathogen, _quality = nv._notice_list(notices).groups
    assert len(pathogen.notices) == ALERT_PANEL_CARD_CAP
    assert (pathogen.hidden_count, pathogen.hidden_text) == (0, None)


def test_the_panels_overflow_row_reads_the_one_sentence():
    """Dash's overflow row and the notices' hidden count are one wording."""
    from nanometa_live.app.tabs.dashboard_helpers import _overflow_row
    from nanometa_live.viewmodels.alerts import (
        EMPTY_ALERT_PANEL, overflow_sentence)
    import dataclasses
    panel = dataclasses.replace(EMPTY_ALERT_PANEL, overflow_count=4,
                                overflow_names=("A", "B", "C"))
    assert _overflow_row(panel).children == overflow_sentence(4, ("A", "B",
                                                                  "C"))


def test_a_pathogen_notice_names_its_organism(tree):
    view = _gather(tree)
    pathogens = [n for n in view.notices if n.kind == "pathogen"]
    assert pathogens
    assert all(n.subject and n.subject in n.message for n in pathogens)
    assert all(n.subject is None for n in view.notices
               if n.kind != "pathogen")
