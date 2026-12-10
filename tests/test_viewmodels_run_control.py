"""The start plan: one decision of what a Start does, for Dash and the API.

``plan_start`` decides refuse, collision or launch with Python's words;
``run_controls`` says whether Start and Stop are available and why not.
The oracle (``tests/fixtures/run_control_oracle/``) holds what Dash's
callbacks showed before the plan existed; the plan states the same except
the corrections of plan 4a (R1, R2, R3, R6, R10).
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

from nanometa_live.core.workflow.bundle_import_marker import (
    EXPORT_WHAT,
    IMPORT_WHAT,
)
from nanometa_live.core.workflow.preparation_state import preparation_lock
from nanometa_live.core.workflow.validation_lock import validation_lock
from nanometa_live.core.workflow.validation_lock import validation_lock
from nanometa_live.viewmodels import run_control as rc
from nanometa_live.viewmodels.readiness import (
    ReadinessService,
    ReadinessSnapshot,
    not_checked_snapshot,
    readiness_fingerprint,
)
from tests.run_control_scenarios import (
    BASE_CONFIG,
    DECISION_CASES,
    EIGHT_ROWS,
    FAILING,
    ORPHAN,
    READY,
    ROOT_TOKEN,
    START_CASES,
    FakeBackend,
    body_cases,
    config_for,
    decision_button,
    decision_case,
    start_case,
    write_folder,
)

ORACLE = json.loads(
    (Path(__file__).parent / "fixtures" / "run_control_oracle" / "oracle.json")
    .read_text(encoding="utf-8"))
IDLE = {"running": False}


def snapshot(state, config, entries=()):
    """The service's snapshot of ``state``, checked for ``config``."""
    if state is None:
        return not_checked_snapshot()
    return ReadinessSnapshot(state=state, ts=1.0, checked=True,
                             fingerprint=readiness_fingerprint(config, list(entries)))


SHOWN = object()


def shown_key(config, backend, entries=()):
    """The key of the collision a ready first press of ``config`` shows."""
    first = rc.plan_start(config=config, status=IDLE,
                          readiness=snapshot(READY, config, entries),
                          entries=list(entries), backend=backend)
    return first.collision.key if first.collision is not None else None


def plan(config, backend, readiness=READY, *, readiness_for=None, entries=(),
         status=IDLE, decided_key=SHOWN, **kwargs):
    """``plan_start`` with a readiness result held for ``readiness_for``
    (the configuration itself by default). A decision carries the key of
    the collision the dialog showed for ``config`` unless a key is given."""
    held = snapshot(readiness, readiness_for if readiness_for is not None else config,
                    entries)
    if kwargs.get("decision") is not None:
        kwargs["decided_key"] = (shown_key(config, backend, entries) if config
                                 and decided_key is SHOWN else
                                 (None if decided_key is SHOWN else decided_key))
    return rc.plan_start(config=config, status=status, readiness=held,
                         entries=list(entries), backend=backend, **kwargs)


def norm(value, root):
    return json.loads(json.dumps(value).replace(str(root), ROOT_TOKEN))


def view_text(view):
    """The collision view as the text Dash's body shows, concatenated."""
    parts = []
    for _level, heading, sentence in view.sections:
        parts += [heading, " ", sentence]
    parts += list(view.settings_rows)
    parts += ["Output directory:", view.outdir,
              "The following result subdirectories already contain files "
              "from a previous run:"]
    parts += [f"{name}/" for name in view.found]
    parts += ["What would you like to do?",
              "Move existing & start fresh", " -- ", view.archive_text]
    if view.resume_text is not None:
        parts += ["Continue (resume)", " -- ", view.resume_text]
    parts += ["Cancel", " -- ", view.cancel_text]
    return "".join(parts)


def without_continue(texts):
    """Dash's body texts without the Continue item (R10 removes it)."""
    start = texts.index("Continue (resume)")
    end = texts.index("Cancel", start)
    return texts[:start] + texts[end:]


# ---------------------------------------------------------------------------
# The oracle
# ---------------------------------------------------------------------------

def _check_start_case(name, tmp_path):
    root = tmp_path / "start"
    config, readiness, backend = start_case(name, str(root))
    result = norm_plan(plan(config, backend, readiness), tmp_path)
    rec = ORACLE["start"][name]
    if name == "visualization_only":
        # R3: Dash launched; the button's disabled state was the only guard.
        assert rec["start_calls"] and result["kind"] == "refuse"
        assert result["refusal"]["code"] == "visualization_only"
        return
    if rec["collision_open"]:
        assert result["kind"] == "collision", name
        assert result["outdir"] == rec["pending"]["outdir"]
        view = plan(config, backend, readiness).collision
        texts = rec["body"]
        if view.has_metadata and view.input_match is False:
            texts = without_continue(texts)          # R10
        assert norm(view_text(view), tmp_path) == "".join(texts), name
        assert result["collision"]["found"] == rec["pending"]["found"]
        return
    if rec["start_calls"]:
        call = rec["start_calls"][0]
        assert result["kind"] == "launch", name
        assert result["outdir"] == rec["backend_outdir"]
        assert result["config"]["results_output_directory"] == rec["backend_outdir"]
        assert result["resume"] is call["resume"]
        assert result["archive"] is bool(call["archive_outdir"])
        return
    assert result["kind"] == "refuse", name
    assert result["refusal"]["title"] == rec["toast"]["title"]
    assert result["refusal"]["message"] == rec["toast"]["message"]


def _check_decision_case(name, tmp_path):
    root = tmp_path / "decision"
    config, pending, backend = decision_case(name, str(root))
    decision = ("archive" if decision_button(name) == "collision-archive-btn"
                else "continue")
    readiness_for = config if config else BASE_CONFIG
    if name == "no_folder":
        with patch("nanometa_live.app.utils.outdir_resolution.resolve_run_outdir",
                   return_value=""):
            got = plan(config, backend, readiness_for=readiness_for,
                       decision=decision, decided_outdir=pending["outdir"])
    else:
        got = plan(config, backend, readiness_for=readiness_for,
                   decision=decision, decided_outdir=pending["outdir"])
    result = norm_plan(got, tmp_path)
    rec = ORACLE["decision"][name]
    if name == "continue_input_differs":
        # R10: Dash resumed over a different input.
        assert rec["start_calls"][0]["resume"] is True
        assert result["refusal"]["code"] == "input_differs"
        return
    if name == "continue_record_gone":
        # R2: Dash trusted the dialog's has_metadata; the plan reads the disk.
        assert rec["start_calls"][0]["resume"] is True
        assert result["refusal"]["code"] == "resume_without_record"
        return
    if rec["start_calls"]:
        call = rec["start_calls"][0]
        assert result["kind"] == "launch", name
        assert result["outdir"] == rec["backend_outdir"]
        assert result["resume"] is call["resume"]
        assert result["archive"] is bool(call["archive_outdir"])
        if call["archive_outdir"]:
            assert result["outdir"] == call["archive_outdir"]
        return
    assert result["kind"] == "refuse", name
    assert result["refusal"]["title"] == rec["toast"]["title"]
    assert result["refusal"]["message"] == rec["toast"]["message"]


def norm_plan(p, root):
    from dataclasses import asdict
    return norm(asdict(p), root)


def test_the_plan_states_what_dash_shows(tmp_path):
    for name in START_CASES:
        _check_start_case(name, tmp_path)
    for name in DECISION_CASES:
        if name == "cancel":
            continue           # Cancel never reaches the server
        _check_decision_case(name, tmp_path)
    for name, kwargs in body_cases():
        if not kwargs["found"]:
            continue           # Dash's defensive fallback; no collision then
        view = rc.collision_view(
            kwargs["outdir"], kwargs["found"],
            has_metadata=kwargs["has_metadata"],
            input_match=kwargs["input_match"],
            watchlist_match=kwargs["watchlist_match"],
            settings_diff=kwargs["settings_diff"],
            realtime=kwargs["realtime"])
        texts = ORACLE["body"][name]
        if kwargs["has_metadata"] and kwargs["input_match"] is False:
            texts = without_continue(texts)          # R10
        assert view_text(view) == "".join(texts), name


def test_sections_carry_dashs_levels():
    view = rc.collision_view(
        "/r", ["kraken2"], has_metadata=True, input_match=False,
        watchlist_match=False, settings_diff=[("QC tool", "a", "b")],
        realtime=False)
    assert [s[0] for s in view.sections] == ["danger", "warning", "warning"]
    foreign = rc.collision_view(
        "/r", ["kraken2"], has_metadata=False, input_match=None,
        watchlist_match=False, settings_diff=[("QC tool", "a", "b")],
        realtime=False)
    assert [s[0] for s in foreign.sections] == ["danger"]
    assert foreign.settings_rows == ()


# ---------------------------------------------------------------------------
# Refusals
# ---------------------------------------------------------------------------

def test_each_refusal_is_its_own_code_and_sentence(tmp_path):
    clean = str(tmp_path / "clean")
    record = write_folder(str(tmp_path), "with_record",
                          record_config=config_for("x"))
    other = write_folder(str(tmp_path), "other_input", record_config=config_for(
        "x", nanopore_output_directory="/data/other"))
    foreign = write_folder(str(tmp_path), "foreign")
    refusals = {
        "no_config": plan(None, FakeBackend(), readiness_for=BASE_CONFIG),
        "not_ready": plan(config_for(clean), FakeBackend(), FAILING),
        "readiness_other_config": plan(
            config_for(clean), FakeBackend(),
            readiness_for=config_for(clean, kraken_db="/db/other")),
        "visualization_only": plan(config_for(clean, visualization_only=True),
                                   FakeBackend()),
        "in_progress": plan(config_for(clean), FakeBackend(transition=True)),
        "orphan": plan(config_for(clean), FakeBackend(orphan=ORPHAN)),
        "resume_without_record": plan(
            config_for(foreign), FakeBackend(), decision="continue",
            decided_outdir=foreign),
        "input_differs": plan(config_for(other), FakeBackend(),
                              decision="continue", decided_outdir=other),
        "not_understood": plan(config_for(record), FakeBackend(),
                               decision="maybe", decided_outdir=record),
    }
    data_dir = tmp_path / "data"
    with preparation_lock(data_dir, "v2", IMPORT_WHAT):
        refusals["import_running"] = plan(
            config_for(clean, data_dir=str(data_dir)), FakeBackend())
    with validation_lock(data_dir, holder="dash", organism="X"):
        refusals["validation_running"] = plan(
            config_for(clean, data_dir=str(data_dir)), FakeBackend())
    with patch("nanometa_live.app.utils.outdir_resolution.resolve_run_outdir",
               return_value=""):
        refusals["no_folder"] = plan(dict(BASE_CONFIG), FakeBackend())
    views = {}
    for code, p in refusals.items():
        assert p.kind == "refuse", code
        assert p.collision is None and p.config is None, code
        assert p.refusal.code == code, (code, p.refusal)
        assert p.refusal.title and p.refusal.message, code
        views[code] = p.refusal
    stop = rc.plan_stop(status=IDLE, backend=FakeBackend())
    assert stop.code == "not_running" and stop.title and stop.message
    views["not_running"] = stop
    assert set(views) == set(rc.REFUSAL_CODES)
    # Each code states its own sentence.
    assert len({v.message for v in views.values()}) == len(views)
    assert views["orphan"].message.startswith(
        "A pipeline started by an earlier Nanometa Live session is still running in")
    assert "kill 4242" in views["orphan"].message
    assert views["not_understood"].message == (
        "The decision was not understood; open the dialog again.")
    # An outdir that is not text is not understood either.
    assert plan(config_for(record), FakeBackend(), decision="archive",
                decided_outdir=["x"]).refusal.code == "not_understood"


def test_a_start_during_a_bundle_import_is_refused(tmp_path):
    """A run started while an import copies would read genomes, the conda
    cache and a configuration being replaced."""
    data_dir = tmp_path / "data"
    config = config_for(str(tmp_path / "clean"), data_dir=str(data_dir))
    with preparation_lock(data_dir, "v2", IMPORT_WHAT):
        p = plan(config, FakeBackend())
        # It is decided before readiness: an unchecked configuration is
        # refused for the import, not for readiness.
        unchecked = plan(config, FakeBackend(), None)
    assert p.kind == "refuse"
    assert p.refusal.code == "import_running"
    assert p.refusal.level == "warning"
    assert p.refusal.title == "Bundle import running"
    assert p.refusal.message == (
        "A bundle import is running; start the analysis after it ends.")
    assert unchecked.refusal.code == "import_running"
    # Another preparation does not refuse a start, nor does a lock released.
    with preparation_lock(data_dir, "v2", EXPORT_WHAT):
        assert plan(config, FakeBackend()).kind == "launch"
    assert plan(config, FakeBackend()).kind == "launch"


def test_a_stop_is_refused_while_a_transition_runs():
    refusal = rc.plan_stop(status={"running": True}, backend=FakeBackend(transition=True))
    assert refusal.code == "in_progress"
    assert refusal.message == "A start or stop is already in progress."
    assert rc.plan_stop(status={"running": True}, backend=FakeBackend()) is None


def test_visualization_only_is_refused(tmp_path):
    clean = str(tmp_path / "clean")
    backend = FakeBackend()
    for readiness in (READY, None, FAILING):
        p = plan(config_for(clean, visualization_only=True), backend, readiness)
        assert p.kind == "refuse"
        assert p.refusal.code == "visualization_only"
        assert p.refusal.message == (
            "Not available in visualization mode - displaying existing "
            "results only")
    record = write_folder(str(tmp_path), "r", record_config=config_for("x"))
    p = plan(config_for(record, visualization_only=True), backend,
             decision="archive", decided_outdir=record)
    assert p.refusal.code == "visualization_only"
    assert backend.start_calls == []


def test_readiness_for_another_configuration_does_not_open_the_gate(tmp_path):
    """Review Focus 5: a result held for configuration A does not let B start."""
    clean = str(tmp_path / "clean")
    config_b = config_for(clean)
    config_a = config_for(clean, kraken_db="/db/other")
    p = plan(config_b, FakeBackend(), READY, readiness_for=config_a)
    assert p.kind == "refuse"
    assert p.refusal.code == "readiness_other_config"
    assert p.refusal.message == rc.READINESS_OTHER_CONFIG
    assert "readiness_other_config" in rc.READINESS_REFUSAL_CODES
    assert "not_ready" in rc.READINESS_REFUSAL_CODES
    # A watchlist toggled since the check is another configuration too.
    entries = [{"taxid": 263, "enabled": True}]
    p = rc.plan_start(config=config_b, status=IDLE,
                      readiness=snapshot(READY, config_b, entries=[]),
                      entries=entries, backend=FakeBackend())
    assert p.refusal.code == "readiness_other_config"
    # The fingerprint is taken before the folder is derived: the result held
    # for the configuration as passed opens the gate although the plan adds
    # results_output_directory to the configuration it launches.
    p = plan(config_b, FakeBackend(), READY)
    assert p.kind == "launch"
    assert p.config["results_output_directory"] == clean
    # The contract: the caller submits the configuration it planned for, and
    # the service's next result describes it.

    class Checker:
        def check_readiness(self, config, watchlist_entries=None, reload_genomes=False):
            from nanometa_live.core.workflow.readiness_checker import (
                CheckResult, ReadinessReport, Severity)
            return ReadinessReport(checks=[CheckResult(
                "Kraken2 Database", True, Severity.CRITICAL, "found")])

    service = ReadinessService(checker_factory=Checker)
    service.submit(config_a, entries)
    service._probe_once()
    assert rc.plan_start(config=config_b, status=IDLE, readiness=service.latest(),
                         entries=entries, backend=FakeBackend()
                         ).refusal.code == "readiness_other_config"
    service.submit(config_b, entries)
    service._probe_once()
    assert rc.plan_start(config=config_b, status=IDLE, readiness=service.latest(),
                         entries=entries, backend=FakeBackend()).kind == "launch"


def test_the_readiness_override_opens_the_gate(tmp_path):
    clean = str(tmp_path / "clean")
    config = config_for(clean, start_without_readiness=True)
    assert plan(config, FakeBackend(), None).kind == "launch"
    assert plan(config, FakeBackend(), READY,
                readiness_for=config_for(clean)).kind == "launch"


def test_the_decision_asks_readiness_again(tmp_path):
    """R1: Archive and Continue ask the readiness gate at the decision."""
    record = write_folder(str(tmp_path), "r", record_config=config_for("x"))
    config = config_for(record)
    for decision in ("archive", "continue"):
        backend = FakeBackend(watchlist_match=True)
        p = plan(config, backend, FAILING, decision=decision, decided_outdir=record)
        assert p.kind == "refuse" and p.refusal.code == "not_ready", decision
        p = plan(config, backend, READY, readiness_for=config_for(record, kraken_db="/x"),
                 decision=decision, decided_outdir=record)
        assert p.refusal.code == "readiness_other_config", decision
        assert os.path.isdir(os.path.join(record, "kraken2"))


def test_continue_needs_a_run_record_on_disk(tmp_path):
    """R2: whether the folder has a run record is read from disk."""
    foreign = write_folder(str(tmp_path), "foreign")
    first = plan(config_for(foreign), FakeBackend())
    assert first.kind == "collision"
    assert first.collision.has_metadata is False
    assert first.collision.can_continue is False
    assert first.collision.resume_text is None
    p = plan(config_for(foreign), FakeBackend(), decision="continue",
             decided_outdir=foreign)
    assert p.refusal.code == "resume_without_record"
    assert p.refusal.message == (
        "This folder has no Nanometa Live run record, so resuming could "
        "clobber unrelated data. Choose 'Move existing & start fresh' or cancel.")
    record = write_folder(str(tmp_path), "record", record_config=config_for("x"))
    p = plan(config_for(record), FakeBackend(), decision="continue",
             decided_outdir=record)
    assert p.kind == "launch" and p.resume is True and p.archive is False
    os.remove(os.path.join(record, ".nanometa.run.json"))
    p = plan(config_for(record), FakeBackend(), decision="continue",
             decided_outdir=record)
    assert p.refusal.code == "resume_without_record"


def test_continue_over_a_different_input_is_refused(tmp_path):
    """R10: no Continue over a different input; Archive stays offered."""
    other = write_folder(str(tmp_path), "other", record_config=config_for(
        "x", nanopore_output_directory="/data/other"))
    first = plan(config_for(other), FakeBackend())
    view = first.collision
    assert view.input_match is False and view.has_metadata is True
    assert view.can_continue is False and view.resume_text is None
    assert view.sections[0][1] == "Input differs from the previous run."
    p = plan(config_for(other), FakeBackend(), decision="continue",
             decided_outdir=other)
    assert p.refusal.code == "input_differs"
    assert p.refusal.message == (
        "Continuing would mix results from two different inputs. Move the "
        "existing results to a subfolder, or choose another results folder.")
    p = plan(config_for(other), FakeBackend(), decision="archive",
             decided_outdir=other)
    assert p.kind == "launch" and p.archive is True and p.resume is False
    assert p.outdir == other
    # The same input keeps Continue.
    same = write_folder(str(tmp_path), "same", record_config=config_for("x"))
    assert plan(config_for(same), FakeBackend()).collision.can_continue is True


def test_a_changed_folder_is_a_new_collision(tmp_path):
    shown = write_folder(str(tmp_path), "shown", record_config=config_for("x"))
    now = write_folder(str(tmp_path), "now", record_config=config_for("x"))
    backend = FakeBackend()
    for decision in ("archive", "continue"):
        p = plan(config_for(now), backend, decision=decision, decided_outdir=shown)
        assert p.kind == "collision", decision
        assert p.collision.outdir == now and p.outdir == now
        p = plan(config_for(now), backend, decision=decision, decided_outdir=None)
        assert p.kind == "collision", decision
    # The same folder written differently is the same folder.
    p = plan(config_for(now), backend, decision="archive",
             decided_outdir=now + os.sep)
    assert p.kind == "launch" and p.archive is True
    # A folder emptied since the dialog: nothing to archive or continue, so
    # the decision launches a fresh run there, as a first Start would.
    emptied = write_folder(str(tmp_path), "emptied", record_config=config_for("x"))
    key = shown_key(config_for(emptied), backend)
    import shutil
    for sub in ("kraken2", "fastp"):
        shutil.rmtree(os.path.join(emptied, sub))
    p = plan(config_for(emptied), backend, decision="continue",
             decided_outdir=emptied, decided_key=key)
    assert p.kind == "launch" and p.resume is False and p.archive is False
    assert backend.start_calls == []


def test_a_decision_for_another_folder_never_launches(tmp_path):
    """I2: the run was renamed after the dialog; the new folder is empty."""
    shown = write_folder(str(tmp_path), "shown", record_config=config_for("x"))
    key = shown_key(config_for(shown), FakeBackend())
    renamed = str(tmp_path / "renamed")
    for decision in ("archive", "continue"):
        p = plan(config_for(renamed), FakeBackend(), decision=decision,
                 decided_outdir=shown, decided_key=key)
        assert p.kind == "refuse", decision
        assert p.refusal.code == "not_understood"
        assert p.refusal.message == (
            "The decision was not understood; open the dialog again.")


def test_a_description_changed_in_the_same_folder_is_a_new_collision(tmp_path):
    """I1: the dialog showed no warning; the settings or the watchlist changed
    since, in the same folder."""
    folder = write_folder(str(tmp_path), "f", record_config=config_for("x"))
    backend = FakeBackend(watchlist_match=True)
    shown = plan(config_for(folder), backend).collision
    assert shown.sections == () and shown.key
    # Another tab applied another Kraken2 confidence.
    changed = config_for(folder, kraken2_confidence=0.3)
    for decision in ("archive", "continue"):
        p = plan(changed, backend, decision=decision, decided_outdir=folder,
                 decided_key=shown.key)
        assert p.kind == "collision", decision
        assert p.collision.settings_rows == (
            "Kraken2 confidence: 0.05 \u2192 0.3",)
        assert p.collision.key != shown.key
        assert plan(changed, backend, decision=decision, decided_outdir=folder,
                    decided_key=p.collision.key).kind == "launch"
    # Another watchlist.
    p = plan(config_for(folder), FakeBackend(watchlist_match=False),
             decision="continue", decided_outdir=folder, decided_key=shown.key)
    assert p.kind == "collision"
    # The same description gives the same key.
    assert isinstance(shown.key, str)
    assert plan(config_for(folder), backend).collision.key == shown.key
    # A subfolder that was not listed.
    os.makedirs(os.path.join(folder, "validation"))
    with open(os.path.join(folder, "validation", "v.json"), "w") as fh:
        fh.write("{}")
    p = plan(config_for(folder), backend, decision="archive",
             decided_outdir=folder, decided_key=shown.key)
    assert p.kind == "collision" and "validation" in p.collision.found
    # No key: the description shown is unknown.
    p = plan(config_for(folder), backend, decision="archive",
             decided_outdir=folder, decided_key=None)
    assert p.kind == "collision"


def test_a_press_during_a_launch_is_told_a_start_is_in_progress(tmp_path):
    """I3: Dash's Start and R8 write the derived folder into the
    configuration, which moves the readiness fingerprint; a second press
    during or after the launch is told a start is in progress, not that
    readiness is being checked."""
    clean = str(tmp_path / "clean")
    checked = config_for(clean)
    rewritten = dict(checked, results_output_directory=clean)
    assert readiness_fingerprint(checked, []) != readiness_fingerprint(rewritten, [])
    p = plan(rewritten, FakeBackend(transition=True), readiness_for=checked)
    assert p.refusal.code == "in_progress"
    assert p.refusal.message == "A start or stop is already in progress."
    p = plan(rewritten, FakeBackend(), readiness_for=checked,
             status={"running": True})
    assert p.refusal.code == "in_progress"
    assert p.refusal.message == "An analysis is already running."
    # The header's reason agrees with the plan.
    for status in ({"running": True}, {"running": True, "starting": True}):
        reason = rc.run_controls(config=rewritten, status=status,
                                 readiness=snapshot(READY, checked), entries=[])
        assert reason["start"]["reason"] in (
            "An analysis is already running.",
            "A start or stop is already in progress.")


def test_each_refusal_has_dashs_level(tmp_path):
    """M1: a refusal carries its colour as a level, Dash's where Dash had one."""
    levels = {}
    for name in START_CASES:
        config, readiness, backend = start_case(name, str(tmp_path / "s"))
        p = plan(config, backend, readiness)
        rec = ORACLE["start"][name]
        if p.kind == "refuse":
            levels[p.refusal.code] = p.refusal.level
            if rec["toast"] and not rec["start_calls"]:
                assert p.refusal.level == rec["toast"]["color"], name
    for name in DECISION_CASES:
        if name == "cancel":
            continue
        config, pending, backend = decision_case(name, str(tmp_path / "d"))
        decision = ("archive" if decision_button(name) == "collision-archive-btn"
                    else "continue")
        if name == "no_folder":
            with patch("nanometa_live.app.utils.outdir_resolution.resolve_run_outdir",
                       return_value=""):
                p = plan(config, backend, readiness_for=BASE_CONFIG,
                         decision=decision, decided_outdir=pending["outdir"])
        else:
            p = plan(config, backend, readiness_for=config or BASE_CONFIG,
                     decision=decision, decided_outdir=pending["outdir"])
        rec = ORACLE["decision"][name]
        if p.kind == "refuse" and rec["toast"] and not rec["start_calls"]:
            assert p.refusal.level == rec["toast"]["color"], name
    stop = rc.plan_stop(status=IDLE, backend=FakeBackend())
    for refusal in [stop] + [rc.plan_stop(status={"running": True},
                                          backend=FakeBackend(transition=True))]:
        assert refusal.level in ("danger", "warning", "info")
    assert all(level in ("danger", "warning", "info") for level in levels.values())


def test_an_orphan_pipeline_refuses_before_the_collision(tmp_path):
    record = write_folder(str(tmp_path), "r", record_config=config_for("x"))
    p = plan(config_for(record), FakeBackend(orphan=ORPHAN))
    assert p.refusal.code == "orphan"
    assert record in p.refusal.message


def test_a_running_run_is_not_started_again(tmp_path):
    record = write_folder(str(tmp_path), "r", record_config=config_for("x"))
    p = plan(config_for(record), FakeBackend(), status={"running": True})
    assert p.kind == "refuse" and p.refusal.code == "in_progress"
    assert p.refusal.message == "An analysis is already running."


def test_the_settings_rows_are_pythons():
    rows = rc.settings_rows(EIGHT_ROWS)
    assert len(rows) == 7
    assert rows[0] == "Kraken2 confidence: 0.05 \u2192 0.3"
    assert rows[4] == "Maximum read length: not set \u2192 50000"
    assert rows[-1] == "...and 2 more"
    assert rc.settings_rows([("QC tool", "", None)]) == ("QC tool: not set \u2192 not set",)
    assert rc.settings_rows(None) == () and rc.settings_rows([]) == ()
    # Dash's dialog shows the rows Python made, arrow included.
    from nanometa_live.app.components.collision_modal import render_collision_body
    from tests.fixtures.run_control_oracle.record_oracle import texts
    body = "".join(texts(render_collision_body(rc.collision_view(
        "/r", ["kraken2"], settings_diff=EIGHT_ROWS))))
    for row in rows:
        assert row in body
    with patch.object(rc, "settings_rows", return_value=("SENTINEL ROW",)):
        body = "".join(texts(render_collision_body(rc.collision_view(
            "/r", ["kraken2"], settings_diff=EIGHT_ROWS))))
    assert "SENTINEL ROW" in body and "\u2192" not in body


def test_dash_reads_the_dialogs_sentences_from_the_view_model():
    from nanometa_live.app.components.collision_modal import render_collision_body
    from tests.fixtures.run_control_oracle.record_oracle import texts
    sentinels = {
        "NO_RECORD_SENTENCE": dict(has_metadata=False),
        "INPUT_DIFFERS_SENTENCE": dict(input_match=False),
        "WATCHLIST_DIFFERS_SENTENCE": dict(watchlist_match=False),
        "SETTINGS_DIFFER_SENTENCE": dict(settings_diff=[("QC tool", "a", "b")]),
        "ARCHIVE_TEXT": {},
        "CANCEL_TEXT": {},
    }
    for name, kwargs in sentinels.items():
        with patch.object(rc, name, f"SENTINEL {name}"):
            body = "".join(texts(render_collision_body(rc.collision_view("/r", ["kraken2"], **kwargs))))
        assert f"SENTINEL {name}" in body, name
    with patch.object(rc, "resume_text", return_value="SENTINEL RESUME"):
        body = "".join(texts(render_collision_body(rc.collision_view("/r", ["kraken2"]))))
    assert "SENTINEL RESUME" in body


# ---------------------------------------------------------------------------
# The header's controls
# ---------------------------------------------------------------------------

def test_run_controls_say_why_start_is_not_available(tmp_path):
    config = config_for(str(tmp_path / "clean"))

    def controls(config=config, status=IDLE, state=READY, readiness_for=None):
        held = snapshot(state, readiness_for if readiness_for is not None else config)
        return rc.run_controls(config=config, status=status, readiness=held,
                               entries=[])

    ready = controls()
    assert ready == {"start": {"available": True, "label": "Start Analysis",
                               "reason": None, "recheck": False},
                     "stop": {"available": False, "label": "Stop Analysis"}}
    assert controls(config=None, readiness_for=BASE_CONFIG)["start"]["reason"] == (
        "No configuration loaded. Please load or configure settings first.")
    vis = controls(config=dict(config, visualization_only=True))["start"]
    assert vis["available"] is False
    assert vis["reason"] == ("Not available in visualization mode - displaying "
                             "existing results only")
    running = controls(status={"running": True})
    assert running["start"] == {"available": False, "label": "Start Analysis",
                                "reason": "An analysis is already running.",
                                "recheck": False}
    assert running["stop"] == {"available": True, "label": "Stop Analysis"}
    starting = controls(status={"running": True, "starting": True})
    assert starting["start"]["reason"] == "A start or stop is already in progress."
    assert starting["stop"]["available"] is False
    # The readiness reasons are the plan's own sentences.
    failing = controls(state=FAILING)["start"]
    assert failing["available"] is False
    assert failing["reason"] == plan(config, FakeBackend(), FAILING).refusal.message
    other = controls(readiness_for=dict(config, kraken_db="/x"))["start"]
    assert other["reason"] == rc.READINESS_OTHER_CONFIG
    unchecked = controls(state=None)["start"]
    assert "Readiness has not been checked yet." in unchecked["reason"]
    data_dir = tmp_path / "data"
    importing = dict(config, data_dir=str(data_dir))
    with preparation_lock(data_dir, "v2", IMPORT_WHAT):
        held = controls(config=importing)["start"]
    assert held == {"available": False, "label": "Start Analysis",
                    "reason": rc.IMPORT_RUNNING, "recheck": True}
    assert controls(config=importing)["start"]["available"] is True


def test_only_a_reason_no_event_announces_is_to_be_asked_again(tmp_path):
    """``recheck``: the end of a bundle import or an on-demand validation
    started elsewhere is announced by no event, so a page that shows one of
    these reasons has to ask again. Every other reason changes with the
    run status, the configuration or the readiness result."""
    data_dir = tmp_path / "data"
    config = dict(config_for(str(tmp_path / "clean")), data_dir=str(data_dir))

    def start(config=config, status=IDLE, state=READY):
        return rc.run_controls(
            config=config, status=status,
            readiness=snapshot(state, config or BASE_CONFIG),
            entries=[])["start"]

    for other in (start(), start(config=None), start(state=FAILING),
                  start(state=None), start(status={"running": True}),
                  start(status={"running": True, "starting": True}),
                  start(config=dict(config, visualization_only=True))):
        assert other["recheck"] is False
    with validation_lock(data_dir, holder="dash", organism="A"):
        assert start()["recheck"] is True
        # A running analysis is the reason then, and it is announced.
        assert start(status={"running": True})["recheck"] is False
    with preparation_lock(data_dir, "cli", IMPORT_WHAT):
        assert start()["recheck"] is True
    with preparation_lock(data_dir, "cli", "Verify"):
        assert start() == {"available": True, "label": "Start Analysis",
                           "reason": None, "recheck": False}


def test_the_module_imports_no_web_framework():
    code = (
        "import sys\n"
        "import nanometa_live.viewmodels.run_control as rc\n"
        "bad = [m for m in ('dash', 'flask', 'fastapi', 'pydantic', 'starlette',"
        " 'uvicorn') if m in sys.modules]\n"
        "assert not bad, bad\n"
        "rc.run_controls(config={'analysis_name': 'x'}, status={}, readiness=None,"
        " entries=[])\n"
        "bad = [m for m in ('fastapi', 'pydantic', 'starlette', 'uvicorn')"
        " if m in sys.modules]\n"
        "assert not bad, bad\n"
    )
    root = Path(__file__).resolve().parents[1]
    result = subprocess.run([sys.executable, "-c", code], cwd=str(root),
                            capture_output=True, text=True, timeout=120)
    assert result.returncode == 0, result.stderr


def test_dashs_dialog_text_is_unchanged_by_the_move():
    """Dash draws the view model's dialog and shows what it showed, except
    the Continue item over a different input (R10, plan 4a Task 7)."""
    from nanometa_live.app.components.collision_modal import render_collision_body
    from tests.fixtures.run_control_oracle.record_oracle import texts
    for name, kwargs in body_cases():
        expected = ORACLE["body"][name]
        if kwargs.get("has_metadata", True) and kwargs.get("input_match") is False:
            expected = without_continue(expected)
        assert "".join(texts(render_collision_body(rc.collision_view(**kwargs)))) == "".join(
            expected), name


def test_a_decision_on_a_changed_description_says_so(tmp_path):
    """Ruling 3: a decision whose folder or description changed is answered
    with the new description and a sentence saying why; a first press
    carries none."""
    record = write_folder(str(tmp_path), "r", record_config=config_for("x"))
    config = config_for(record)
    first = plan(config, FakeBackend())
    assert first.collision.notice is None
    stale = plan(config, FakeBackend(), decision="archive",
                 decided_outdir=record, decided_key="0" * 16)
    assert stale.kind == "collision"
    assert stale.collision.notice == rc.COLLISION_CHANGED == (
        "The results folder changed since this dialog opened; review and "
        "choose again.")
    assert stale.collision.key == first.collision.key
    other = write_folder(str(tmp_path), "o", record_config=config_for("x"))
    moved = plan(config_for(other), FakeBackend(), decision="archive",
                 decided_outdir=record, decided_key=first.collision.key)
    assert moved.kind == "collision" and moved.collision.notice == rc.COLLISION_CHANGED
