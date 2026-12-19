"""The Preparation page from /v2 in a browser (plan 4e Task 11): the exit of plan 4e.

Every server is the end-to-end server of ``conftest.py`` (the API, the /v2
page and, with ``full_dash``, the application's Dash interface, in one
process). The fakes are those of ``tests/e2e/preparation_rig.py``: fake
``datasets``, ``makeblastdb`` and ``kraken2-inspect`` executables on PATH
(which Dash's spawned workers see too), a kingdom lookup that answers
"Viruses", a readiness checker that probes nothing, and a ``requests``
that refuses every request and records it. No request leaves the machine;
``rig.network`` stays empty in every test.

A fake tool can be held at its start until the test releases it, so a test
acts while a preparation is known to hold the installation's lock (in the
fake ``kraken2-inspect``) or while three genome fetches are known to be in
progress (in the fake ``datasets``), not after a guessed delay.

Expected sentences come from Python (the modules that write them) or from
the server's answers.
"""

import json
import os
import re
import signal
import time
from pathlib import Path

import pytest

from .conftest import (
    dialog_opened, new_context, outside_requests, serious_violations)
from .preparation_rig import Organism, PrepRig, wait_for
from .budgets import check_budget

pytestmark = pytest.mark.e2e

EXPECT_TIMEOUT_MS = 20_000
API = "/api/v1"
#: The budgets of a 129-entry watchlist (design: "at 129 watched organisms
#: the page reads in bounded time"; plan 4d's page budgets).
DOM_BUDGET = 3_000
PAYLOAD_BUDGET = 64 * 1024
#: A refusal "at once": the answer to a start refused by the lock. The
#: answer takes one request; the bound leaves room for a loaded machine.
REFUSAL_BOUND_S = 2.0
#: A Dash background worker is a spawned process that imports the
#: application before it reaches the lock.
DASH_WORKER_S = 60
#: An open Dash tab follows a /v2 job within one polling tick at the active
#: cadence (``update_interval_seconds``, 10 s), with a margin for a loaded
#: machine; job.done (job-announced) normally brings it at once.
DASH_FOLLOW_BUDGET_S = 15

LAN_PEER = ("192.168.1.9", 5555)

# The page's fixed words (frontend/src/preparation/words.ts).
RUN_TITLE = "Run Preparation"
RUN_ALL = "Run All Steps"
CANCEL = "Cancel"
REMOVE_ALL = "Remove All"
RUN_NOTICES = "Preparation task"
GENOME_NOTICES = "Genome notices"
STAGES = "Preparation stages"
GENOME_ROWS = "Genomes"
DOWNLOADED_GENOMES = "Downloaded Genomes"

ORGANISMS = [
    Organism("Francisella tularensis", 263),
    Organism("Yersinia pestis", 632),
    Organism("Brucella melitensis", 29459),
    Organism("Bacillus anthracis", 1392, enabled=False),
]


def _expect():
    from playwright.sync_api import expect
    expect.set_options(timeout=EXPECT_TIMEOUT_MS)
    return expect


def _load() -> float:
    return round(os.getloadavg()[0], 2)


@pytest.fixture
def prep(tmp_path, monkeypatch, dataset_clear):
    """``prep(organisms=ORGANISMS, **extra) -> PrepRig`` for this test."""
    made = []

    def make(organisms=ORGANISMS, **extra) -> PrepRig:
        rig = PrepRig(tmp_path / f"prep{len(made)}", dataset_clear.results_dir,
                      list(organisms), monkeypatch, extra=extra)
        made.append(rig)
        return rig
    try:
        yield make
    finally:
        for rig in made:
            rig.tools.release_all()      # a held fake ends at once
        PrepRig.forget()


def _serve(live_server, rig: PrepRig, *, full_dash: bool = False):
    server = live_server.with_config(rig.config, full_dash=full_dash)
    off = [o for o in rig.organisms if not o.enabled]
    if off:
        from nanometa_live.core.watchlist.service import get_watchlist_service
        ids = [_entry(server, o.name)["entry_id"] for o in off]
        assert get_watchlist_service().set_entries_enabled(ids, False).ok
    return server


# --------------------------------------------------------------------------- #
# What the server holds
# --------------------------------------------------------------------------- #

def _view(server, **params) -> dict:
    query = "&".join(f"{k}={v}" for k, v in params.items())
    return server.get_json(f"{API}/preparation" + (f"?{query}" if query else ""))


def _entry(server, name: str) -> dict:
    view = server.get_json(f"{API}/watchlist?q={name.replace(' ', '+')}")
    found = [e for e in view["entries"] if e["name"] == name]
    assert len(found) == 1, (name, found)
    return found[0]


def _job(server, job_id: str) -> dict:
    return server.get_json(f"{API}/jobs/{job_id}")


def _job_ended(server, job_id: str, timeout_s: float = 60) -> dict:
    def ended():
        job = _job(server, job_id)
        return job if job["state"] not in ("queued", "running") else None
    return wait_for(ended, timeout_s, f"job {job_id} to end")


def _token(context, server) -> dict:
    from nanometa_live.api.write_guard import cookie_name
    port = int(server.rsplit(":", 1)[1])
    token = {c["name"]: c["value"] for c in context.cookies()}[cookie_name(port)]
    return {"Origin": server.origin, "Cookie": f"{cookie_name(port)}={token}"}


# --------------------------------------------------------------------------- #
# The /v2 page
# --------------------------------------------------------------------------- #

def _open(page, server, query: str = ""):
    page.goto(server + "/v2/preparation" + query)
    _expect()(page.get_by_role("heading", name=RUN_TITLE)).to_be_visible()


def _stage(page, stage: str):
    return page.locator(f"li#prep-stage-{stage}")


def _answer(page, method: str, part: str):
    return page.expect_response(lambda r: r.request.method == method
                                and f"{API}{part}" in r.url)


def _region(page, label: str, assertive: bool = False):
    return page.get_by_role("alert" if assertive else "status", name=label)


def _run_button(page, label: str):
    return page.get_by_role("button", name=f"Run {label}", exact=True)


def _open_v2_watchlist(page, server, q: str = ""):
    page.goto(server + "/v2/watchlist" + (f"?q={q.replace(' ', '+')}" if q else ""))
    _expect()(page.get_by_role("heading", name="Monitored Pathogens")).to_be_visible()


def _v2_row(page, name: str):
    return page.locator("tr[data-entry-id]").filter(
        has=page.get_by_text(name, exact=True))


# --------------------------------------------------------------------------- #
# Dash's Watchlist & Preparation tab
# --------------------------------------------------------------------------- #

def _open_dash(page, server):
    # The welcome dialog is for a first visit (the local Store
    # ``welcome-shown``); these pages have seen it.
    page.add_init_script("try { localStorage.setItem('welcome-shown', 'true') } "
                         "catch (e) {}")
    page.goto(server + "/")
    # Dash renders its layout after its start-up callbacks: slow on a
    # loaded machine.
    page.locator(".tab-watchlist").click(timeout=DASH_WORKER_S * 1000)
    _expect()(page.locator("#start-prep-btn")).to_be_visible(timeout=DASH_WORKER_S * 1000)
    # No dialog opens by itself (test_dash_page_load.py).
    _expect()(page.locator(".modal.show")).to_have_count(0, timeout=DASH_WORKER_S * 1000)


def _dash_row(page, name: str):
    """A row of Dash's Monitored Pathogens table (``create_pathogen_row``)."""
    return page.locator(".row").filter(
        has=page.locator("span.fw-bold", has_text=re.compile(f"^{re.escape(name)}$")))


def _dash_stage_items(page):
    """The eight stage items of Dash's Run Preparation card, in order."""
    from nanometa_live.core.workflow.preparation_records import PrepStage
    items = page.locator("#prep-last-records li[id*='prep-last-record']")
    _expect()(items).to_have_count(len(PrepStage), timeout=DASH_WORKER_S * 1000)
    return [items.nth(i) for i in range(len(PrepStage))]


def _ended_at(job: dict) -> float:
    from datetime import datetime
    return datetime.fromisoformat(job["ended_at"]).timestamp()


def _open_dash_advanced(page):
    page.locator("#advanced-stages-accordion .accordion-button").click()
    _expect()(page.locator("#taxmap-rescan-btn")).to_be_visible()


# --------------------------------------------------------------------------- #
# 1. Run All from /v2 reaches the Watchlist pages and Dash
# --------------------------------------------------------------------------- #

def test_run_all_from_v2_reaches_the_watchlist_and_dash(live_server, context, prep):
    """Run All from /v2 runs the eight stages through the fakes: each
    stage's record is on the page with its level and sentence, as the
    records file holds it; an open /v2 Watchlist page's In Database and
    Genome/BLAST columns follow when the job ends (job.done), with no
    genome fetched for the switched-off organism and its mapping made
    (F5); a Dash tab left open during the run states each stage's record
    and the new genome counts without a reload, within one polling tick of
    the job's end (Task 11b); and Dash, opened after the run, states the
    same: its index banner is gone, its rows carry the same In Database
    label and the genome and BLAST database, and its genome counts are
    /v2's."""
    from nanometa_live.core.workflow.preparation_records import STAGE_LABELS, PrepStage
    from nanometa_live.viewmodels.watchlist_texts import (
        BLAST_LABELS, GENOME_LABELS, MAPPING_LABELS)
    rig = prep()
    server = _serve(live_server, rig, full_dash=True)
    on = [o for o in rig.organisms if o.enabled]
    off = [o for o in rig.organisms if not o.enabled]

    # Before: nothing prepared. Dash's banner says the index is missing, and
    # its Run Preparation card says no stage has run. This tab stays open.
    from nanometa_live.viewmodels.preparation_texts import NOT_RUN
    dash = context.new_page()
    _open_dash(dash, server)
    _expect()(dash.get_by_text("Taxonomy index is empty or stale.")).to_be_visible()
    for item in _dash_stage_items(dash):
        _expect()(item).to_contain_text(NOT_RUN)
    _expect()(dash.locator("#genome-stat-downloaded")).to_have_text("0")
    watchlist = context.new_page()
    _open_v2_watchlist(watchlist, server)
    for o in rig.organisms:
        row = _v2_row(watchlist, o.name)
        _expect()(row.locator(".nm-wl-badge[data-mapping]")).to_have_text(
            MAPPING_LABELS["unknown"])
    _expect()(_v2_row(watchlist, on[0].name)).to_contain_text(GENOME_LABELS[False])
    assert rig.records() == {}

    page = context.new_page()
    _open(page, server)
    for stage in PrepStage:
        _expect()(_stage(page, stage.value).locator(".nm-prep-level")).to_have_attribute(
            "data-level", "none")
    with _answer(page, "POST", "/preparation/run") as answer:
        page.get_by_role("button", name=RUN_ALL).click()
    assert answer.value.status == 202, answer.value.text()
    job_id = answer.value.json()["job"]["id"]
    done = _job_ended(server, job_id, timeout_s=120)
    observed = time.monotonic()
    assert done["state"] == "done", done
    _expect()(_region(page, RUN_NOTICES)).to_contain_text(done["outcome_text"])

    # The Dash tab left open follows without a reload: each stage's record
    # and the genome counts, within one polling tick of the job's end.
    for stage, item in zip(PrepStage, _dash_stage_items(dash)):
        _expect()(item).to_contain_text(rig.records()[stage.value].sentence,
                                        timeout=DASH_FOLLOW_BUDGET_S * 1000)
    _expect()(dash.locator("#genome-stat-downloaded")).to_have_text(
        str(len(on)), timeout=DASH_FOLLOW_BUDGET_S * 1000)
    _expect()(dash.locator("#genome-stat-missing")).to_have_text("0")
    # The job's end is stated to the second; the second figure counts from
    # when the test saw the job ended (a lower bound).
    followed_s = time.time() - _ended_at(done)
    print(f"\nTIMING /v2 Run All end to the open Dash tab: {followed_s:.2f} s "
          f"(from ended_at, to the second), "
          f"{time.monotonic() - observed:.2f} s from the job seen ended; "
          f"load {_load()}")
    check_budget(followed_s < DASH_FOLLOW_BUDGET_S, followed_s)
    _expect()(dash.locator("#start-prep-btn")).to_contain_text("Start Preparation")
    # Its index banner is gone and its rows carry the In Database labels:
    # the follow gave the tab's mapping Stores the collection in use.
    _expect()(dash.get_by_text("Taxonomy index is empty or stale.")).to_have_count(
        0, timeout=DASH_FOLLOW_BUDGET_S * 1000)
    for o in rig.organisms:
        _expect()(_dash_row(dash, o.name).locator(".kraken2-match-badge")).to_have_text(
            _entry(server, o.name)["mapping_label"])
    dash.close()

    # Every stage's record, as the records file holds it, on the page.
    records = rig.records()
    assert set(records) == {s.value for s in PrepStage}, records
    levels = {k: r.level for k, r in records.items()}
    assert levels["download_genomes"] == "done", records["download_genomes"]
    assert levels["build_blast_dbs"] == "done", records["build_blast_dbs"]
    assert records["download_genomes"].counts["fetched"] == len(on)
    assert records["generate_mappings"].level == "done"
    for stage in PrepStage:
        record = records[stage.value]
        item = _stage(page, stage.value)
        _expect()(item.locator("h3")).to_have_text(STAGE_LABELS[stage])
        _expect()(item.locator(".nm-prep-level")).to_have_attribute(
            "data-level", record.level)
        _expect()(item.locator(".nm-prep-record")).to_contain_text(record.sentence)
    # A genome for each switched-on organism, fetched once; none for the
    # switched-off one (F5).
    started = rig.tools.fetches_started()
    assert sorted(started) == sorted(str(o.taxid) for o in on), started
    assert sorted(p.name for p in rig.genomes_dir.iterdir()) == sorted(
        f"{o.taxid}.fasta" for o in on)
    counts = _view(server)["genomes"]["counts"]
    assert (counts["present"], counts["missing"], counts["with_blast"]) == (len(on), 0, len(on))

    # The open /v2 Watchlist page follows without a reload.
    for o in rig.organisms:
        entry = _entry(server, o.name)
        assert entry["mapping_state"] not in ("unknown", "unmapped"), entry
        row = _v2_row(watchlist, o.name)
        _expect()(row.locator(".nm-wl-badge[data-mapping]")).to_have_text(entry["mapping_label"])
        assert entry["genome_label"] == GENOME_LABELS[o.enabled], entry
        _expect()(row).to_contain_text(entry["genome_label"])
        if o.enabled:
            assert entry["blast_label"] == BLAST_LABELS[True], entry
            _expect()(row).to_contain_text(entry["blast_label"])

    # Dash, opened after the run, states the same.
    dash = context.new_page()
    _open_dash(dash, server)
    _expect()(dash.get_by_text("Taxonomy index is empty or stale.")).to_have_count(0)
    for o in rig.organisms:
        entry = _entry(server, o.name)
        row = _dash_row(dash, o.name)
        _expect()(row.locator(".kraken2-match-badge")).to_have_text(entry["mapping_label"])
        _expect()(row.locator("i[title^='Genome:']")).to_have_attribute(
            "title", GENOME_LABELS[o.enabled])
        if o.enabled:
            _expect()(row.locator("i[title^='BLAST DB:']")).to_have_attribute(
                "title", BLAST_LABELS[True])
    _expect()(dash.locator("#genome-stat-downloaded")).to_have_text(str(counts["present"]))
    _expect()(dash.locator("#genome-stat-missing")).to_have_text(str(counts["missing"]))
    assert off and all(_entry(server, o.name)["genome_label"] == GENOME_LABELS[False]
                       for o in off)
    assert rig.network == []
    assert rig.holder() is None


# --------------------------------------------------------------------------- #
# 2. Cancel during the genome stage (Review Focus 3)
# --------------------------------------------------------------------------- #

def test_cancel_during_the_genome_stage(live_server, context, prep):
    """Six genomes to fetch, three at a time. With the first three fetches
    held in the fake ``datasets``, Cancel is pressed; then they end (one of
    them a transfer cut off midway). No fourth fetch starts, the job ends
    cancelled stating how many genomes were fetched, and the cut-off one is
    neither on disk nor counted as present."""
    from nanometa_live.core.workflow.preparation_records import STAGE_LABELS, PrepStage
    organisms = [Organism(f"Testvirus number{i}", 900_100 + i) for i in range(6)]
    rig = prep(organisms)
    server = _serve(live_server, rig)
    stage = PrepStage.DOWNLOAD_GENOMES
    label = STAGE_LABELS[stage]
    rig.tools.hold("datasets")

    page = context.new_page()
    _open(page, server)
    with _answer(page, "POST", "/preparation/run") as answer:
        _run_button(page, label).click()
    assert answer.value.status == 202, answer.value.text()
    job_id = answer.value.json()["job"]["id"]
    in_progress = wait_for(lambda: len(rig.tools.fetches_started()) >= 3 and
                           rig.tools.fetches_started(), 30, "three fetches to start")
    time.sleep(0.5)                       # a fourth would have started by now
    assert len(rig.tools.fetches_started()) == 3, rig.tools.fetches_started()
    region = _region(page, RUN_NOTICES)
    _expect()(region).to_contain_text(label)
    # One of the fetches in progress ends with a transfer cut off midway.
    cut = next(o for o in organisms if str(o.taxid) == in_progress[0])
    rig.tools.plan_datasets(truncate=[str(cut.taxid), cut.name])

    with _answer(page, "POST", f"/jobs/{job_id}/cancel") as cancel:
        region.get_by_role("button", name=CANCEL).click()
    assert cancel.value.status == 202, cancel.value.text()
    pressed = time.monotonic()
    rig.tools.release("datasets")
    done = _job_ended(server, job_id)
    took = time.monotonic() - pressed
    assert done["state"] == "cancelled", done
    _expect()(region).to_contain_text(done["outcome_text"])

    record = rig.records()[stage.value]
    print(f"\ncancel to the job's end: {took:.2f} s; {done['outcome_text']} "
          f"(load {_load()})")
    assert record.level == "cancelled", record
    assert record.counts["fetched"] == 2, record
    assert record.counts["not_attempted"] == 3, record
    assert done["outcome_text"] == f"{label}: {record.sentence}", done
    assert cut.name in " ".join([record.sentence, *record.details]), record
    # No fourth fetch ever started; the cut-off transfer left nothing.
    assert sorted(rig.tools.fetches_started()) == sorted(in_progress), \
        rig.tools.fetches_started()
    fetched = {f"{t}.fasta" for t in in_progress if t != str(cut.taxid)}
    assert {p.name for p in rig.genomes_dir.iterdir()} == fetched
    view = _view(server)
    assert view["genomes"]["counts"]["present"] == 2, view["genomes"]
    assert view["genomes"]["counts"]["missing"] == 4, view["genomes"]
    missing = {row["genome_taxid"] for row in view["genomes"]["rows"]}
    assert cut.taxid in missing, missing
    _expect()(_stage(page, stage.value).locator(".nm-prep-level")).to_have_attribute(
        "data-level", "cancelled")
    _expect()(page.get_by_role("list", name="Genome counts")).to_contain_text("2 downloaded")
    assert rig.holder() is None
    assert rig.network == []


# --------------------------------------------------------------------------- #
# 3. /v2 and Dash refuse each other while one runs (Review Focus 2)
# --------------------------------------------------------------------------- #

def test_v2_and_dash_refuse_each_other_while_one_runs(live_server, context, prep):
    """Dash's Scan Database holds the installation's lock (its worker waits
    in the fake ``kraken2-inspect``): /v2's Run All and a single stage are
    refused at once naming Dash, and no job starts. Then the reverse: a /v2
    Run All holds the lock and Dash's Start Preparation is refused naming
    /v2 while the /v2 job still runs, so Dash did not wait for it."""
    from nanometa_live.core.workflow.preparation_records import STAGE_LABELS, PrepStage
    from nanometa_live.core.workflow.preparation_state import busy_sentence
    rig = prep()
    server = _serve(live_server, rig, full_dash=True)
    page, dash = context.new_page(), context.new_page()
    _open(page, server)
    _open_dash(dash, server)

    # Dash runs, /v2 is refused.
    rig.tools.hold("kraken2-inspect")
    _open_dash_advanced(dash)
    dash.locator("#taxmap-rescan-btn").click()
    held = wait_for(rig.holder, DASH_WORKER_S, "Dash's Scan Database to hold the lock")
    assert held == ("dash", "Scan Database"), held
    wait_for(lambda: rig.tools.calls("kraken2-inspect"), 30, "the index build to start")
    sentence = busy_sentence("dash", "Scan Database")
    jobs_before = server.get_json(f"{API}/jobs")["jobs"]
    for button in (page.get_by_role("button", name=RUN_ALL),
                   _run_button(page, STAGE_LABELS[PrepStage.DOWNLOAD_GENOMES])):
        asked = time.monotonic()
        with _answer(page, "POST", "/preparation/run") as answer:
            button.click()
        took = time.monotonic() - asked
        assert answer.value.status == 409, answer.value.text()
        assert (answer.value.json()["code"], answer.value.json()["detail"]) == (
            "busy", sentence)
        assert took < REFUSAL_BOUND_S, took
        _expect()(_region(page, RUN_NOTICES, assertive=True)).to_contain_text(sentence)
        print(f"\n/v2 refused while Dash runs: {took:.3f} s (load {_load()})")
    assert server.get_json(f"{API}/jobs")["jobs"] == jobs_before
    # The page states who runs, read from the lock.
    page.reload()
    _expect()(page.get_by_text(sentence)).to_be_visible()

    # Dash's Cancel ends its worker; the lock is released with it.
    dash.locator("#taxmap-rescan-cancel-btn").click()
    wait_for(lambda: rig.holder() is None, 30, "Dash's worker to release the lock")
    # The worker's held kraken2-inspect is let go (it wrote to the worker's
    # pipe, so nothing of it reaches the database folder).
    rig.tools.release("kraken2-inspect")
    assert rig.records() == {}                 # a killed worker writes no record

    # /v2 runs, Dash is refused.
    (rig.db / "inspect.txt").unlink(missing_ok=True)
    rig.tools.hold("kraken2-inspect")
    with _answer(page, "POST", "/preparation/run") as answer:
        page.get_by_role("button", name=RUN_ALL).click()
    assert answer.value.status == 202, answer.value.text()
    job_id = answer.value.json()["job"]["id"]
    held = wait_for(rig.holder, 30, "the /v2 job to hold the lock")
    assert held[0] == "v2", held
    sentence = busy_sentence(*held)
    dash.locator("#start-prep-btn").click()
    _expect()(dash.locator("#prep-result-area")).to_contain_text(
        sentence, timeout=DASH_WORKER_S * 1000)
    assert _job(server, job_id)["state"] == "running"   # Dash did not wait for it
    assert rig.holder()[0] == "v2"

    # The /v2 job is cancelled between stages: its verify stage ends when
    # the fake is released, and no later stage starts.
    region = _region(page, RUN_NOTICES)
    with _answer(page, "POST", f"/jobs/{job_id}/cancel") as cancel:
        region.get_by_role("button", name=CANCEL).click()
    assert cancel.value.status == 202, cancel.value.text()
    rig.tools.release("kraken2-inspect")
    done = _job_ended(server, job_id)
    assert done["state"] == "cancelled", done
    assert set(rig.records()) == {PrepStage.VERIFY_DB.value}, rig.records()
    assert rig.holder() is None
    assert rig.network == []


# --------------------------------------------------------------------------- #
# 4. Delete All after the cache changed (Review Focus 4)
# --------------------------------------------------------------------------- #

def test_delete_all_with_a_changed_cache(live_server, context, prep):
    """The confirmation shows two genomes; another process adds a third
    before the confirming click. The delete is refused with the new count
    and nothing is deleted; the next confirmation shows three, and deleting
    them leaves the cache empty."""
    from nanometa_live.viewmodels import preparation_texts as texts
    rig = prep()
    rig.add_genome(263, "Francisella tularensis")
    rig.add_genome(562, "Escherichia coli")          # on no watchlist
    server = _serve(live_server, rig)
    shown = _view(server)["delete_all"]
    assert (shown["count"], shown["outside_watchlist"]) == (2, 1), shown

    page = context.new_page()
    _open(page, server)
    page.get_by_role("button", name=REMOVE_ALL).click()
    dialog = page.get_by_role("dialog")
    _expect()(dialog).to_contain_text(shown["sentence"])
    rig.add_genome(632, "Yersinia pestis")           # written by another process
    before = rig.cache_state()
    with _answer(page, "DELETE", "/preparation/genomes") as answer:
        dialog.get_by_role("button", name=REMOVE_ALL).click()
    assert answer.value.status == 409, answer.value.text()
    body = answer.value.json()
    assert body["code"] == "count_changed", body
    assert texts.delete_all_sentence(3, 1) in body["detail"], body
    alert = _region(page, GENOME_NOTICES, assertive=True)
    _expect()(alert).to_contain_text(body["title"])
    _expect()(alert).to_contain_text(texts.delete_all_sentence(3, 1))
    assert rig.cache_state() == before
    assert "count=2" in answer.value.url

    # The next confirmation states the cache as it is now. The refused
    # dialog's own Remove All stays in the page until its close transition
    # ends (on a CI runner it was still there, PR #104).
    _expect()(page.get_by_role("dialog")).to_have_count(0)
    page.get_by_role("button", name=REMOVE_ALL).click()
    dialog = page.get_by_role("dialog")
    _expect()(dialog).to_contain_text(texts.delete_all_sentence(3, 1))
    with _answer(page, "DELETE", "/preparation/genomes") as answer:
        dialog.get_by_role("button", name=REMOVE_ALL).click()
    assert answer.value.status == 200, answer.value.text()
    _expect()(_region(page, GENOME_NOTICES)).to_contain_text(answer.value.json()["sentence"])
    assert list(rig.genomes_dir.glob("*.fasta")) == []
    assert list(rig.blast_dir.iterdir()) == []
    assert _view(server)["delete_all"]["count"] == 0
    assert rig.holder() is None
    assert rig.network == []


# --------------------------------------------------------------------------- #
# 5. A page from another computer changes nothing (Review Focus 5)
# --------------------------------------------------------------------------- #

def _dash_body(page, act, wanted) -> str:
    """The body of the first Dash callback request ``wanted(body)`` accepts
    that ``act`` causes; that request is aborted, so it changes nothing."""
    held: list = []

    def handle(route):
        request = route.request
        try:
            body = json.loads(request.post_data or "{}")
        except ValueError:
            body = {}
        if request.method == "POST" and not held and wanted(body):
            held.append(request.post_data)
            route.abort()
        else:
            route.fallback()
    page.route("**/_dash-update-component", handle)
    try:
        act()
        deadline = time.monotonic() + 60
        while not held:
            if time.monotonic() > deadline:
                raise AssertionError("no such Dash request")
            page.wait_for_timeout(100)
    finally:
        page.unroute("**/_dash-update-component", handle)
    return held[0]


def _clicked(component: str):
    def wanted(body) -> bool:
        for group in body.get("inputs") or []:
            for item in group if isinstance(group, list) else [group]:
                if (item.get("id") == component and item.get("property") == "n_clicks"
                        and item.get("value")):
                    return True
        return False
    return wanted


def _fired_by(prop: str):
    return lambda body: prop in (body.get("changedPropIds") or [])


def test_a_lan_peer_changes_nothing(live_server, context, prep, tmp_path):
    """Every Preparation write route, the cancel of a running preparation,
    and Dash's Start Preparation and Cancel (their gates and the worker
    itself) are refused for a page from another computer; the records file,
    the genome cache and the lock are unchanged. The same Dash requests from
    this machine are not refused, so the refusal was the peer's."""
    from fastapi.testclient import TestClient

    from nanometa_live.api.write_guard import LOOPBACK_SENTENCE
    from nanometa_live.app.utils.config_follow import REMOTE_REFUSAL_TITLE
    from nanometa_live.core.workflow.preparation_records import (
        PrepStage, make_record)
    from nanometa_live.core.workflow.preparation_state import write_record
    rig = prep()
    rig.add_genome(263, "Francisella tularensis")
    write_record(rig.project_state, make_record(
        PrepStage.VERIFY_DB, "done", "The database was verified."))
    folder = tmp_path / "import_me"
    folder.mkdir()
    (folder / "632.fasta").write_text(">NC_632.1 Yersinia pestis\nACGT\n")
    server = _serve(live_server, rig, full_dash=True)
    page, dash = context.new_page(), context.new_page()
    _open(page, server)                             # the write cookie
    headers = _token(context, server)

    writes = [
        ("POST", "/preparation/run", {"json": {"stage": "all"}}),
        ("POST", "/preparation/genomes/download", {"json": {"genome_taxid": 632}}),
        ("DELETE", "/preparation/genomes/263", {}),
        ("DELETE", "/preparation/genomes?count=1", {}),
        ("POST", "/preparation/genomes/import",
         {"json": {"kind": "folder", "path": str(folder)}}),
        ("POST", "/preparation/genomes/import-mapped",
         {"json": {"files": [{"name": "632.fasta", "taxid": 632}]}}),
        ("PUT", "/preparation/profile-override",
         {"json": {"taxids_are_ncbi": True, "nomenclature": "ncbi"}}),
        ("DELETE", "/preparation/profile-override", {}),
        ("POST", "/preparation/readiness-check", {}),
    ]
    # Every Preparation write route the application registers is listed.
    paths = server.get_json(f"{API}/openapi.json")["paths"]
    registered = {(m.upper(), re.sub(r"\{[a-z_]+\}", "{x}", path))
                  for path, item in paths.items() if path.startswith(f"{API}/preparation")
                  for m in item if m not in ("get", "head")}
    listed = {(m, f"{API}" + re.sub(r"/263$", "/{x}", p.split("?")[0]))
              for m, p, _ in writes}
    assert registered == listed, registered ^ listed

    # Dash's Start Preparation and Cancel as this machine's page sends them:
    # the gate of each click, and the worker the Start gate starts.
    _open_dash(dash, server)
    start_gate = _dash_body(dash, lambda: dash.locator("#start-prep-btn").click(),
                            _clicked("start-prep-btn"))
    cancel_gate = _dash_body(
        dash, lambda: dash.evaluate("document.getElementById('cancel-prep-btn').click()"),
        _clicked("cancel-prep-btn"))
    worker = _dash_body(dash, lambda: dash.locator("#start-prep-btn").click(),
                        _fired_by("prep-request.data"))

    records, cache = rig.records_text(), rig.cache_state()
    jobs_before = server.get_json(f"{API}/jobs")["jobs"]
    lan = TestClient(server.app, base_url=server.origin, client=LAN_PEER)
    for method, path, body in writes:
        refused = lan.request(method, API + path, headers=headers, **body)
        assert refused.status_code == 403, (method, path, refused.text)
        assert (refused.json()["code"], refused.json()["detail"]) == (
            "loopback", LOOPBACK_SENTENCE), (method, path)
    dash_headers = {"Origin": server.origin, "Content-Type": "application/json"}
    for body in (start_gate, cancel_gate):
        refused = lan.post("/_dash-update-component", content=body, headers=dash_headers)
        assert refused.status_code == 200, refused.text
        assert REMOTE_REFUSAL_TITLE in refused.text, refused.text
        assert LOOPBACK_SENTENCE in refused.text, refused.text
    refused = lan.post("/_dash-update-component", content=worker, headers=dash_headers)
    # Refused where the job would start (``refuse_remote_job`` raises
    # PreventUpdate in ``call_job_fn``): no process is started. That the
    # same request from this machine does start one is shown at the end.
    assert refused.status_code == 204, (refused.status_code, refused.text)
    assert rig.holder() is None
    assert rig.records_text() == records
    assert rig.cache_state() == cache
    assert server.get_json(f"{API}/jobs")["jobs"] == jobs_before

    # The cancel of a running preparation is refused for the peer too.
    (rig.db / "inspect.txt").unlink(missing_ok=True)
    rig.tools.hold("kraken2-inspect")
    with _answer(page, "POST", "/preparation/run") as answer:
        page.get_by_role("button", name=RUN_ALL).click()
    job_id = answer.value.json()["job"]["id"]
    wait_for(lambda: rig.tools.calls("kraken2-inspect"), 30, "the run to start")
    refused = lan.post(f"{API}/jobs/{job_id}/cancel", headers=headers)
    assert refused.status_code == 403, refused.text
    assert _job(server, job_id)["state"] == "running"
    assert _job(server, job_id).get("cancel_requested") in (None, False)
    local = TestClient(server.app, base_url=server.origin, client=("127.0.0.1", 50000))
    assert local.post(f"{API}/jobs/{job_id}/cancel", headers=headers).status_code == 202
    rig.tools.release("kraken2-inspect")
    assert _job_ended(server, job_id)["state"] == "cancelled"

    # The same Dash gate requests from this machine are not refused.
    for body in (start_gate, cancel_gate):
        answer = local.post("/_dash-update-component", content=body, headers=dash_headers)
        assert answer.status_code == 200, answer.text
        assert REMOTE_REFUSAL_TITLE not in answer.text, answer.text

    # The worker request the peer sent, replayed from this machine, starts
    # Dash's Run Preparation: its worker takes the lock (held in the fake
    # kraken2-inspect of the verify stage). It is then ended by its pid,
    # as Dash's Cancel ends a worker.
    (rig.db / "inspect.txt").unlink(missing_ok=True)
    rig.tools.hold("kraken2-inspect")
    answer = local.post("/_dash-update-component", content=worker, headers=dash_headers)
    assert answer.status_code in (200, 202), (answer.status_code, answer.text)
    held = wait_for(rig.holder, DASH_WORKER_S, "the replayed worker to take the lock")
    assert held == ("dash", "Run Preparation"), held
    pid = json.loads((rig.data / "preparation.lock").read_text())["pid"]
    assert pid != os.getpid()
    os.kill(pid, signal.SIGKILL)
    wait_for(lambda: rig.holder() is None, 30, "the killed worker to release the lock")
    rig.tools.release("kraken2-inspect")
    assert rig.network == []


# --------------------------------------------------------------------------- #
# 6. The 129-entry page within the budgets
# --------------------------------------------------------------------------- #

def test_the_129_entry_page_is_within_budgets(live_server, context, prep):
    from tests.watchlist_lists import bioshield_list
    entries = bioshield_list()["pathogens"]
    organisms = [Organism(e["name"], int(e.get("db_taxid") or e["taxid_ncbi"]))
                 for e in entries]
    rig = prep(organisms)
    # The list as the shipped exercise file writes it, not the rig's copy.
    from .watchlist_rig import write_list
    write_list(rig.project / "watchlists" / f"{rig.list_id}.yaml", bioshield_list())
    server = _serve(live_server, rig)
    asked = time.monotonic()
    payload = server.get_bytes(f"{API}/preparation")
    took = time.monotonic() - asked
    view = json.loads(payload)
    assert view["state"] == "ok", view
    assert view["genomes"]["counts"]["wanted"] >= 100, view["genomes"]["counts"]

    page = context.new_page()
    _open(page, server)
    _expect()(page.get_by_role("list", name=GENOME_ROWS).locator("li")).to_have_count(25)
    _expect()(page.get_by_role("list", name=STAGES).locator(":scope > li")).to_have_count(8)
    elements = page.evaluate("document.getElementsByTagName('*').length")
    print(f"\n129 entries: {elements} elements; GET /preparation {len(payload)} bytes "
          f"in {took * 1000:.0f} ms (load {_load()})")
    assert elements <= DOM_BUDGET, elements
    assert len(payload) <= PAYLOAD_BUDGET, len(payload)
    assert rig.network == []


# --------------------------------------------------------------------------- #
# 7. Accessibility in both schemes
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_the_preparation_page_has_no_axe_violations_in_both_schemes(
        live_server, browser, run_axe, prep, scheme):
    """The page with a record of every level (done, warnings, failed,
    skipped, cancelled), the present list and the Remove All dialog."""
    from nanometa_live.core.workflow.preparation_records import (
        PrepStage, make_record)
    from nanometa_live.core.workflow.preparation_state import write_record
    rig = prep()
    rig.add_genome(263, "Francisella tularensis")
    rig.add_genome(632, "Yersinia pestis", blast=False)
    for stage, level in ((PrepStage.VERIFY_DB, "done"),
                         (PrepStage.BUILD_INDEX, "skipped"),
                         (PrepStage.DOWNLOAD_GENOMES, "warnings"),
                         (PrepStage.BUILD_BLAST_DBS, "failed"),
                         (PrepStage.CACHE_TAXONOMY, "cancelled")):
        write_record(rig.project_state, make_record(
            stage, level, f"A {level} record written by the test.",
            details=[f"A detail of the {level} record."]))
    server = _serve(live_server, rig)
    context = new_context(browser, scheme)
    outside: list = []
    found = {}
    try:
        page = context.new_page()
        page.on("request", outside_requests(server.origin, outside))
        _open(page, server)
        assert page.evaluate(
            "document.documentElement.getAttribute('data-mantine-color-scheme')") == scheme
        for level in ("done", "skipped", "warnings", "failed", "cancelled"):
            _expect()(page.locator(f".nm-prep-level[data-level='{level}']")).to_have_count(1)
        found["page"] = run_axe(page)

        page.get_by_role("button", name=DOWNLOADED_GENOMES).click()
        _expect()(page.get_by_role("list", name=GENOME_ROWS).locator("li")).to_have_count(2)
        found["present"] = run_axe(page)

        page.get_by_role("button", name=REMOVE_ALL).click()
        dialog_opened(page)
        found["remove all"] = run_axe(page)
    finally:
        context.close()
    assert {k: serious_violations(v) for k, v in found.items()} == {
        "page": [], "present": [], "remove all": []}
    assert outside == []
    assert rig.network == []
