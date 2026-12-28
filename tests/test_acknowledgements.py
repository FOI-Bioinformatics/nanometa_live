"""The record of alert acknowledgements and the words it is shown with.

One line of ``<results>/logs/alert_acknowledgements.tsv`` per
acknowledgement is the record the cards, the line beside the verdict and the
exported report read (plan 4g, decisions 1 to 9). The tests write real files;
a failing disk is produced where the module calls the operating system.
"""

import errno
import fcntl
import os
import threading
from dataclasses import replace
from datetime import datetime, timedelta, timezone

import pytest

from nanometa_live.core.taxonomy.pseudo_taxid import stable_pseudo_taxid
from nanometa_live.core.workflow import acknowledgements as store
from nanometa_live.core.workflow.acknowledgements import (
    ACK_FILE, Acknowledgement, AckLog, append, belongs, latest, log_stamp,
    read_log,
)
from nanometa_live.viewmodels import acknowledgements as va
from nanometa_live.viewmodels.alerts import (
    ActionHit, EMPTY_ALERT_PANEL, build_alert_panel, failed_alert_panel,
)
from tests.test_viewmodels_pathogen_report import (  # noqa: F401
    _config, _panel, tree,
)

pytestmark = pytest.mark.unit

HEADER = "time\torganism\tncbi_taxid\tdb_taxid\tthreat_level\treads\tmade_in"
#: 14:32 today, in the machine's zone, as the cards state times.
NOW = datetime.now().astimezone().replace(
    hour=14, minute=32, second=5, microsecond=0)


@pytest.fixture(autouse=True)
def _fresh_memo():
    store.clear_ack_log_memo()
    yield
    store.clear_ack_log_memo()


@pytest.fixture()
def results(tmp_path):
    folder = tmp_path / "results"
    folder.mkdir()
    return str(folder)


@pytest.fixture()
def heard():
    """The number of times a listener was called."""
    calls = []
    remove = va.add_listener(lambda: calls.append(1))
    yield calls
    remove()


def _hit(name="Francisella tularensis", taxid=263, db_taxid=None, reads=1240,
         level="critical"):
    return {"name": name, "common_name": "", "taxid": taxid,
            "db_taxid": db_taxid, "detected_taxid": db_taxid or taxid,
            "reads": reads, "abundance": 1.0, "threat_level": level,
            "ambiguous_with": []}


def _panel_of(*hits):
    return build_alert_panel(list(hits), {}, None)


def _ack(name="Francisella tularensis", taxid=263, db_taxid=None, reads=1240,
         time=NOW, made_in="v2"):
    return Acknowledgement(time=time, name=name, taxid=taxid,
                           db_taxid=db_taxid, threat_level="critical",
                           reads=reads, made_in=made_in)


def _acknowledge(results, panel, identity=(263, None), reads=1240, **kwargs):
    return va.acknowledge(results_dir=results,
                          shown_dir=kwargs.pop("shown_dir", results),
                          identity=identity, reads=reads, panel=panel,
                          made_in=kwargs.pop("made_in", "v2"),
                          **{"verdict_state": "ACTION_REQUIRED",
                             "total_reads": 10_000, **kwargs})


def _state(panel, results, i=0, now=NOW):
    return va.ack_state(panel.action_hits[i], read_log(results), now=now)


def _lines(results):
    with open(os.path.join(results, ACK_FILE), encoding="utf-8") as handle:
        return handle.read().splitlines()


# --------------------------------------------------------------------------- #
# The file
# --------------------------------------------------------------------------- #

def test_a_line_survives_a_restart_and_is_readable_text(results):
    ack = _ack(db_taxid=4005020)
    append(results, ack)
    store.clear_ack_log_memo()
    log = read_log(results)
    assert log == AckLog(records=(ack,), skipped=0, error=None)
    assert _lines(results) == [HEADER, "\t".join([
        NOW.isoformat(), "Francisella tularensis", "263", "4005020",
        "critical", "1240", "v2"])]
    assert log.records[0].time.tzinfo is not None


def test_no_file_is_an_empty_log(results):
    assert read_log(results) == AckLog(records=(), skipped=0, error=None)
    assert log_stamp(results) is None
    assert read_log("") == AckLog(records=(), skipped=0, error=None)
    # Reading creates nothing: ``logs`` is one of the folders a Start asks
    # about.
    assert os.listdir(results) == []


def test_tabs_and_line_breaks_in_a_name_become_spaces(results):
    append(results, _ack(name="Bacillus\tanthracis\r\nAmes"))
    assert len(_lines(results)) == 2
    log = read_log(results)
    assert log.skipped == 0
    assert log.records[0].name == "Bacillus anthracis  Ames"
    assert latest(log, name="Bacillus\tanthracis\r\nAmes", taxid=263,
                  db_taxid=None)


def test_a_damaged_line_is_skipped_and_counted(results):
    append(results, _ack())
    path = os.path.join(results, ACK_FILE)
    with open(path, "ab") as handle:
        handle.write(b"not a record\n")
        handle.write(b"2026-12-10T14:32:05\tNo zone\t1\t\tcritical\t5\tv2\n")
        handle.write(b"0001-01-01T00:00:00+14:00\tYear one\t1\t\thigh\t5\tv2\n")
        handle.write(b"\xff\xfe\n")
        # A write that stopped part way: no line end, the last column cut.
        handle.write(NOW.isoformat().encode() + b"\tYersinia pestis\t632\t\t"
                     b"critical\t39\tda")
    append(results, _ack(name="Yersinia pestis", taxid=632, reads=3910))
    log = read_log(results)
    assert [(r.name, r.reads) for r in log.records] == [
        ("Francisella tularensis", 1240), ("Yersinia pestis", 3910)]
    assert log.skipped == 5
    assert log.error is None


def test_a_file_saved_by_a_spreadsheet_is_still_read(results):
    append(results, _ack())
    path = os.path.join(results, ACK_FILE)
    with open(path, "rb") as handle:
        data = handle.read()
    with open(path, "wb") as handle:
        handle.write(b"\xef\xbb\xbf" + data.replace(b"\n", b"\r\n") + b"\r\n")
    assert read_log(results) == AckLog((_ack(),), 0, None)


def test_the_memo_follows_the_file_and_holds_eight_folders(tmp_path,
                                                          monkeypatch):
    folders = []
    for i in range(9):
        folder = tmp_path / f"run{i}"
        folder.mkdir()
        append(str(folder), _ack(reads=i + 1))
        read_log(str(folder))
        folders.append(str(folder))
    assert len(store._log_memo) == 8

    reads = []
    real = store._parse
    monkeypatch.setattr(store, "_parse",
                        lambda data: reads.append(1) or real(data))
    first = read_log(folders[8])
    assert read_log(folders[8]) is first
    assert not reads
    append(folders[8], _ack(reads=50))
    assert [r.reads for r in read_log(folders[8]).records] == [9, 50]


def test_a_rewrite_within_one_stamp_is_not_hidden_by_the_memo(results,
                                                              monkeypatch):
    """``append`` drops the folder's entry, so a line is read back also where
    the file system's clock and the size say nothing changed."""
    append(results, _ack())
    read_log(results)
    monkeypatch.setattr(store, "_stamp_of", lambda st: (1, 1, 1))
    store.clear_ack_log_memo()
    assert len(read_log(results).records) == 1
    append(results, _ack(reads=3910))
    assert len(read_log(results).records) == 2


def test_both_reset_paths_empty_the_memo(results):
    from nanometa_live.core.utils.loader_utils import clear_all_loader_caches
    from scripts.perf.instrument import reset_caches
    append(results, _ack())
    for reset in (clear_all_loader_caches, reset_caches):
        read_log(results)
        assert store._log_memo
        reset()
        assert not store._log_memo, reset.__name__


# --------------------------------------------------------------------------- #
# Recording
# --------------------------------------------------------------------------- #

def test_an_acknowledgement_is_recorded_and_announced(results, heard):
    panel = _panel_of(_hit())
    outcome = _acknowledge(results, panel)
    assert outcome == va.AckOutcome(
        True, "recorded", "Acknowledged Francisella tularensis at 1,240 reads.")
    [record] = read_log(results).records
    assert (record.name, record.taxid, record.db_taxid, record.threat_level,
            record.reads, record.made_in) == (
        "Francisella tularensis", 263, None, "critical", 1240, "v2")
    assert abs(datetime.now(timezone.utc) - record.time) < timedelta(minutes=1)
    assert heard == [1]


def test_the_same_reads_are_recorded_once(results, heard):
    panel = _panel_of(_hit())
    assert _acknowledge(results, panel).code == "recorded"
    again = _acknowledge(results, panel, made_in="dash")
    assert (again.ok, again.code, again.sentence) == (
        True, "already",
        "Francisella tularensis was already acknowledged at 1,240 reads.")
    assert len(read_log(results).records) == 1
    assert heard == [1]


def test_two_clicks_at_once_write_one_line(results):
    """Dash and ``/v2`` at the same moment: the second is decided from the
    file as it is under the lock, not from a log read before."""
    panel = _panel_of(_hit())
    for _ in range(10):
        store.clear_ack_log_memo()
        with_file = os.path.join(results, ACK_FILE)
        if os.path.exists(with_file):
            os.unlink(with_file)
        barrier, outcomes = threading.Barrier(4), []

        def click():
            barrier.wait()
            outcomes.append(_acknowledge(results, panel))

        threads = [threading.Thread(target=click) for _ in range(4)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        assert sorted(o.code for o in outcomes) == [
            "already", "already", "already", "recorded"]
        assert all(o.ok for o in outcomes)
        assert len(_lines(results)) == 2


def test_more_reads_can_be_acknowledged_again(results):
    append(results, _ack())
    panel = _panel_of(_hit(reads=3910))
    state = _state(panel, results)
    assert state == va.AckState(
        can=True, text="Acknowledged 14:32 at 1,240 reads; now 3,910",
        button="Acknowledge again")
    assert _acknowledge(results, panel, reads=3910).code == "recorded"
    assert [r.reads for r in read_log(results).records] == [1240, 3910]
    assert _state(panel, results).button is None


def test_acknowledged_at_the_current_reads_offers_no_button(results):
    append(results, _ack())
    assert _state(_panel_of(_hit()), results) == va.AckState(
        can=False, text="Acknowledged 14:32 at 1,240 reads", button=None)


def test_an_unacknowledged_alert_offers_acknowledge(results):
    assert _state(_panel_of(_hit()), results) == va.AckState(
        can=True, text=None, button="Acknowledge")


def test_what_is_not_an_action_required_hit_offers_nothing(results):
    assert va.ack_state(None, read_log(results), now=NOW) == va.AckState(
        can=False, text=None, button=None)


def test_an_earlier_day_is_dated(results):
    append(results, _ack(time=NOW - timedelta(days=1)))
    day = (NOW - timedelta(days=1)).strftime("%Y-%m-%d")
    assert _state(_panel_of(_hit()), results).text.startswith(
        f"Acknowledged {day} ")


def test_times_are_stated_in_the_machines_zone(results):
    append(results, _ack(time=NOW.astimezone(timezone(timedelta(hours=-9)))))
    for now in (NOW, NOW.astimezone(timezone.utc), NOW.replace(tzinfo=None)):
        assert _state(_panel_of(_hit()), results, now=now).text == (
            "Acknowledged 14:32 at 1,240 reads")


def _fail_at(monkeypatch, call, error=errno.EROFS):
    def fail(*_args, **_kwargs):
        raise OSError(error, os.strerror(error), "/secret/path")
    monkeypatch.setattr(store.os, call, fail)


@pytest.mark.parametrize("call", ["open", "write", "fsync"])
@pytest.mark.parametrize("held", [0, 1])
def test_a_line_that_cannot_be_written_is_not_claimed(results, heard,
                                                      monkeypatch, call, held):
    if held:
        append(results, _ack(reads=100))
    before = read_log(results)
    panel = _panel_of(_hit())
    with monkeypatch.context() as patch:
        _fail_at(patch, call)
        outcome = _acknowledge(results, panel)
    assert (outcome.ok, outcome.code) == (False, "not_recorded")
    assert outcome.sentence == (
        "Not recorded: the acknowledgement could not be written (OSError). "
        "Nothing was changed.")
    store.clear_ack_log_memo()
    assert read_log(results) == before
    assert _state(panel, results).button == (
        "Acknowledge again" if held else "Acknowledge")
    assert heard == []
    # And the file is whole: the next acknowledgement is recorded.
    assert _acknowledge(results, panel).code == "recorded"


def test_a_process_started_during_a_write_does_not_keep_the_lock(results,
                                                                 monkeypatch):
    """A forked worker inherits the open file, and with it the lock, unless
    the lock is released before the close. A duplicate descriptor shares the
    open file the same way."""
    inherited = []
    real = store._write

    def write(fd, ack):
        inherited.append(os.dup(fd))
        real(fd, ack)

    monkeypatch.setattr(store, "_write", write)
    append(results, _ack())
    try:
        with open(os.path.join(results, ACK_FILE), "rb") as other:
            fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)
    finally:
        os.close(inherited[0])


def test_a_results_folder_that_is_gone_is_not_made_again(tmp_path):
    gone = str(tmp_path / "gone")
    outcome = _acknowledge(gone, _panel_of(_hit()))
    assert outcome.code == "not_recorded"
    assert "FileNotFoundError" in outcome.sentence
    assert str(tmp_path) not in outcome.sentence
    assert not os.path.exists(gone)


def test_a_listener_that_fails_does_not_fail_the_acknowledgement(results,
                                                                 heard):
    def broken():
        raise RuntimeError("listener")
    remove = va.add_listener(broken)
    try:
        assert _acknowledge(results, _panel_of(_hit())).code == "recorded"
    finally:
        remove()
    remove()  # removing twice is harmless
    late = []
    va.add_listener(lambda: late.append(1))()
    assert _acknowledge(results, _panel_of(_hit(reads=2000)), reads=2000).ok
    assert heard == [1, 1]
    assert late == []


def test_the_recorded_reads_are_the_ones_shown(results):
    ahead = _panel_of(_hit(reads=1300))
    assert _acknowledge(results, ahead, reads=1240).code == "recorded"
    assert read_log(results).records[-1].reads == 1240
    assert _state(ahead, results).text.endswith("; now 1,300")


def test_more_reads_than_the_alert_has_are_refused(results, heard):
    """A page that still shows an earlier run of the same folder: recorded,
    its figure would count as seen until this run's alert had passed it."""
    outcome = _acknowledge(results, _panel_of(_hit(reads=120)), reads=34_096)
    _refused(outcome, "alert_changed",
             "Not recorded: Francisella tularensis has 120 reads in the "
             "current results, fewer than the 34,096 this page showed. Look "
             "at the alert again.", results, heard)


def test_an_older_page_does_not_lower_what_was_acknowledged(results):
    panel = _panel_of(_hit(reads=3910))
    _acknowledge(results, panel, reads=3910)
    outcome = _acknowledge(results, panel, reads=1240)
    assert (outcome.code, outcome.sentence) == (
        "already",
        "Francisella tularensis was already acknowledged at 3,910 reads.")
    assert len(read_log(results).records) == 1


# --------------------------------------------------------------------------- #
# Refusals
# --------------------------------------------------------------------------- #

def _refused(outcome, code, sentence, results, heard):
    assert (outcome.ok, outcome.code, outcome.sentence) == (
        False, code, sentence)
    assert read_log(results).records == ()
    assert heard == []


def test_another_folder_is_refused(results, tmp_path, heard):
    other = tmp_path / "earlier"
    other.mkdir()
    for shown in (str(other), str(tmp_path / "nowhere")):
        _refused(_acknowledge(results, _panel_of(_hit()), shown_dir=shown),
                 "folder_changed",
                 "Not recorded: this page showed another results folder. "
                 "Reload it and look at the alert again.", results, heard)


def test_the_same_folder_by_another_path_is_accepted(results, tmp_path):
    link = tmp_path / "link"
    link.symlink_to(results)
    assert _acknowledge(results, _panel_of(_hit()),
                        shown_dir=str(link) + os.sep).code == "recorded"


def test_a_session_without_a_results_folder_records_nothing(tmp_path,
                                                            monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert _acknowledge("", _panel_of(_hit()),
                        shown_dir=str(tmp_path)).code == "folder_changed"
    assert os.listdir(tmp_path) == []


def test_an_organism_no_longer_an_alert_is_refused(results, heard):
    watched = _hit("Escherichia coli", 562, reads=50, level="moderate")
    panel = _panel_of(_hit(), watched)
    _refused(_acknowledge(results, panel, identity=(562, None), reads=50),
             "not_an_alert",
             "Not recorded: Escherichia coli no longer needs action in the "
             "current results.", results, heard)
    _refused(_acknowledge(results, EMPTY_ALERT_PANEL, identity=(999, 998)),
             "not_an_alert",
             "Not recorded: this organism no longer needs action in the "
             "current results.", results, heard)


@pytest.mark.parametrize("change", [
    {"identity": None}, {"identity": "263"}, {"identity": (263,)},
    {"identity": ("263", None)}, {"identity": (True, None)},
    {"identity": (None, None)}, {"identity": {"taxid": 263}},
    {"reads": None}, {"reads": "1240"}, {"reads": -1}, {"reads": 10 ** 15},
    {"reads": True}, {"reads": 12.5}, {"reads": float("nan")},
    {"shown_dir": None}, {"shown_dir": ""}, {"shown_dir": 7},
    {"shown_dir": "/a\0b"},
])
def test_a_malformed_request_is_invalid(results, heard, change):
    _refused(_acknowledge(results, _panel_of(_hit()), **change), "invalid",
             "Not recorded: the request could not be read.", results, heard)


# --------------------------------------------------------------------------- #
# Which organism a line belongs to
# --------------------------------------------------------------------------- #

def test_fork_entries_sharing_an_ncbi_taxid_keep_their_own(results):
    forks = [_hit("Escherichia coli", 562, None),
             _hit("Escherichia coli_E", 562, 11),
             _hit("Escherichia coli_F", 562, 12)]
    panel = _panel_of(*forks)
    assert len(panel.action_hits) == 3
    assert _acknowledge(results, panel, identity=(562, 11)).ok
    assert [_state(panel, results, i).button for i in range(3)] == [
        "Acknowledge", None, "Acknowledge"]
    assert va.summary_line(panel, read_log(results)) == (
        "1 of 3 alerts acknowledged")
    assert _acknowledge(results, panel, identity=(562, None)).sentence == (
        "Acknowledged Escherichia coli at 1,240 reads.")


@pytest.mark.parametrize("requested,name,held", [
    ((562, 11), "Escherichia coli", (562, None)),
    ((562, None), "Escherichia coli_F", (562, 12)),
    ((None, 12), "Escherichia coli_F", (562, 12)),
    ((562, 11), "Escherichia coli_F", (562, 12)),
])
def test_only_the_exact_entry_is_acknowledged(results, heard, requested, name,
                                              held):
    """The organism the page showed is no longer a hit (its entry left the
    watchlist, say) and a fork entry with its NCBI taxid is one: nothing is
    written, because the operator has not looked at that organism. A taxid
    filled in since the page was drawn is refused the same way."""
    panel = _panel_of(_hit(name, *held))
    _refused(_acknowledge(results, panel, requested, 22), "not_an_alert",
             "Not recorded: this organism no longer needs action in the "
             "current results.", results, heard)
    assert not os.path.exists(os.path.join(results, ACK_FILE))


def test_a_taxid_filled_in_later_keeps_the_acknowledgement():
    ack = _ack("Bacillus anthracis", 1392, None)
    assert belongs(ack, name="bacillus ANTHRACIS", taxid=1392, db_taxid=4005020)
    assert not belongs(ack, name="Bacillus cereus", taxid=1392,
                       db_taxid=4005020)
    assert not belongs(ack, name="Bacillus anthracis", taxid=1396,
                       db_taxid=4005020)
    # Two entries that both lack a database taxid are told apart by name.
    assert not belongs(ack, name="Bacillus cereus", taxid=1392, db_taxid=None)
    both = _ack("Bacillus anthracis", 1392, 4005020)
    assert belongs(both, name="Bacillus_A anthracis", taxid=1392,
                   db_taxid=4005020)
    assert not belongs(both, name="Bacillus anthracis", taxid=1392,
                       db_taxid=4005021)


def test_a_synthetic_taxid_is_written_empty_and_still_matches_by_name(results):
    name = "Francisella sp. nov."
    pseudo = stable_pseudo_taxid(name)
    panel = _panel_of(_hit(name, pseudo, 4100000))
    assert _acknowledge(results, panel, identity=(pseudo, 4100000)).ok
    assert _lines(results)[1].split("\t")[1:4] == [name, "", "4100000"]
    store.clear_ack_log_memo()
    log = read_log(results)
    assert log.records[0].taxid is None
    assert _state(panel, results).button is None
    # A taxid found later keeps it; another organism without one does not
    # take it.
    assert latest(log, name=name, taxid=263, db_taxid=4100000)
    other = "Francisella sp. alia"
    assert latest(log, name=other, taxid=stable_pseudo_taxid(other),
                  db_taxid=None) is None


# --------------------------------------------------------------------------- #
# The line beside the verdict
# --------------------------------------------------------------------------- #

def test_an_unreadable_file_is_stated_never_unacknowledged(results):
    os.makedirs(os.path.join(results, ACK_FILE))
    log = read_log(results)
    assert log == AckLog(records=(), skipped=0, error="IsADirectoryError")
    panel = _panel_of(_hit())
    sentence = "The acknowledgements could not be read"
    assert va.summary_line(panel, log) == sentence
    assert va.ack_state(panel.action_hits[0], log, now=NOW) == va.AckState(
        can=False, text=sentence, button=None)
    assert _acknowledge(results, panel).code == "not_recorded"


def test_an_unreadable_file_is_read_again(results):
    append(results, _ack())
    store.clear_ack_log_memo()
    with pytest.MonkeyPatch.context() as patch:
        _fail_at(patch, "open", errno.EIO)
        assert read_log(results).error == "OSError"
    assert len(read_log(results).records) == 1


def test_the_summary_states_how_many_have_more_reads(results):
    hits = [_hit("Organism A", 1, reads=10), _hit("Organism B", 2, reads=20),
            _hit("Organism C", 3, reads=30, level="high")]
    panel = _panel_of(*hits)
    for taxid, reads in ((1, 10), (2, 20)):
        assert _acknowledge(results, panel, (taxid, None), reads).ok
    log = read_log(results)
    assert va.summary_line(panel, log) == "2 of 3 alerts acknowledged"
    for more, words in ((1, "1 has more reads since"),
                        (2, "2 have more reads since")):
        grown = [dict(h, reads=h["reads"] + (5 if i < more else 0))
                 for i, h in enumerate(hits)]
        assert va.summary_line(_panel_of(*grown), log) == (
            f"2 of 3 alerts acknowledged; {words}")


def test_the_summary_is_absent_without_an_action_required_hit(results):
    watched = _panel_of(_hit(level="moderate"))
    assert watched.action_hits == ()
    for panel in (EMPTY_ALERT_PANEL, watched):
        assert va.summary_line(panel, read_log(results)) is None
        assert va.summary_line(panel, AckLog((), 0, "OSError")) is None


def test_the_summary_counts_hits_the_cap_hides(results):
    hits = [_hit(f"Organism {i:02d}", 1000 + i, reads=900 - i)
            for i in range(31)]
    panel = _panel_of(*hits)
    assert len(panel.cards) == 30 and len(panel.action_hits) == 31
    assert va.summary_line(panel, read_log(results)) == (
        "No alerts acknowledged yet")
    assert _acknowledge(results, panel, (1030, None), 870).ok
    assert va.summary_line(panel, read_log(results)) == (
        "1 of 31 alerts acknowledged")


# --------------------------------------------------------------------------- #
# The panel's hits
# --------------------------------------------------------------------------- #

def test_the_panel_lists_each_action_required_hit_once_in_threat_order():
    hits = [_hit("Critical", 1, 11, 500), _hit("High", 2, None, 900, "high"),
            _hit("High risk", 3, None, 40, "high_risk"),
            _hit("Critical twice", 1, 11, 20),
            _hit("Watched", 4, None, 800, "moderate")]
    expected = (ActionHit("Critical", (1, 11), "critical", 500),
                ActionHit("High", (2, None), "high", 900),
                ActionHit("High risk", (3, None), "high_risk", 40))
    for panel in (_panel_of(*hits), failed_alert_panel(hits, "gone")):
        assert panel.action_hits == expected
        assert {h.identity for h in panel.action_hits} == panel.action_required


# --------------------------------------------------------------------------- #
# The run
# --------------------------------------------------------------------------- #

def test_archive_moves_the_log(results):
    from nanometa_live.core.workflow.backend_manager import BackendManager
    append(results, _ack())
    assert read_log(results).records
    archive = BackendManager.archive_existing_results(results)
    assert read_log(results) == AckLog((), 0, None)
    assert read_log(archive).records == (_ack(),)
    assert va.summary_line(_panel_of(_hit()), read_log(results)) == (
        "No alerts acknowledged yet")


def test_an_acknowledgement_changes_no_verdict(tree):
    from nanometa_live.core.utils.sample_detector import get_available_samples
    from nanometa_live.viewmodels.verdict import gather_verdict

    def verdict():
        return gather_verdict(
            config=_config(tree), status={"running": False, "completed": True},
            dir_seen=True, validation_has_results=True,
            available_samples=get_available_samples(str(tree)))

    verdict_before, panel_before = verdict(), _panel(tree)
    for hit in panel_before.action_hits:
        assert _acknowledge(str(tree), panel_before, hit.identity,
                            hit.reads).code == "recorded"
    after = verdict()
    assert after.descriptor == verdict_before.descriptor
    assert after.dangerous == verdict_before.dangerous
    assert _panel(tree) == panel_before


# --------------------------------------------------------------------------- #
# No hit: no longer an alert, or results that were not read
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("panel, verdict_state, total_reads, code", [
    (EMPTY_ALERT_PANEL, "RESULTS_UNAVAILABLE", None, "results_unread"),
    (EMPTY_ALERT_PANEL, "RESULTS_UNREADABLE", None, "results_unread"),
    (EMPTY_ALERT_PANEL, "PIPELINE_ERROR", None, "results_unread"),
    (replace(EMPTY_ALERT_PANEL, error="not built"), "ACTION_REQUIRED", 900,
     "results_unread"),
    (EMPTY_ALERT_PANEL, "PIPELINE_ERROR", 900, "not_an_alert"),
    (EMPTY_ALERT_PANEL, "ALL_CLEAR", 900, "not_an_alert"),
    (EMPTY_ALERT_PANEL, "SCREENING", None, "not_an_alert"),
    (failed_alert_panel([_hit("Escherichia coli", 562)], "not built"),
     "ACTION_REQUIRED", 900, "not_an_alert"),
])
def test_results_not_read_are_never_worded_as_an_alert_that_is_over(
        results, panel, verdict_state, total_reads, code):
    outcome = _acknowledge(results, panel, verdict_state=verdict_state,
                           total_reads=total_reads)
    assert (outcome.ok, outcome.code) == (False, code)
    assert ("no longer" in outcome.sentence) == (code == "not_an_alert")
    if code == "results_unread":
        assert outcome.sentence == (
            "Not recorded: the results could not be read. Look at the alert "
            "again when they can be.")
    assert not os.path.exists(os.path.join(results, ACK_FILE))


def test_a_start_refuses_and_a_stop_does_not():
    assert va.starting_refusal({}, "start").code == "starting"
    assert va.starting_refusal({"starting": True}, None).code == "starting"
    for status, kind in (({"running": True}, "stop"), (None, None)):
        assert va.starting_refusal(status, kind) is None
