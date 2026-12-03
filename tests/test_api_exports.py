"""The export routes of the API (plan 4c, Task 3).

``POST /exports`` checks the results folder and the destination within the
request and starts a cancellable job that writes the report into a new
subfolder of the chosen folder; ``GET /exports/{id}/report.html`` serves the
written ``report.html`` to this machine only; ``GET /exports/defaults`` gives
the dialog its default folder. The report screens the live watchlist
manager's entries, the ones the Dashboard's verdict screens (decision 8).
"""

import errno
import json
import os
import statistics
import threading
import time
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

pytestmark = pytest.mark.integration

PORT = 8050
LOCAL = f"http://127.0.0.1:{PORT}"
PEER = ("127.0.0.1", 50000)
LAN_PEER = ("192.168.1.9", 5555)
INDEX = '<!doctype html><html><body><div id="root"></div></body></html>'
EXPORTS = "/api/v1/exports"
_MGR_PATH = "nanometa_live.core.watchlist.watchlist_manager.get_watchlist_manager"

_REPORT = (
    " 10.00\t100\t100\tU\t0\tunclassified\n"
    " 90.00\t900\t10\tR\t1\troot\n"
    " 50.00\t500\t500\tS\t263\t    Francisella tularensis\n"
    " 39.00\t390\t390\tS\t562\t    Escherichia coli\n"
)


class Backend:
    def __init__(self, status=None, config=None):
        self.status, self.config = status or {}, config

    def get_status(self):
        return dict(self.status)


def _settle(base):
    back = time.time() - 120
    for root, dirs, files in os.walk(base):
        for name in files + dirs:
            os.utime(os.path.join(root, name), (back, back))
    os.utime(base, (back, back))


def _tree(base, *, report=True, subdirs=()):
    """A results tree: one Kraken2 report (barcode01) unless ``report`` is
    False, plus a small file in each of ``subdirs``."""
    (base / "kraken2").mkdir(parents=True, exist_ok=True)
    if report:
        (base / "kraken2" / "barcode01.kraken2.report.txt").write_text(_REPORT)
    for sub in subdirs:
        (base / sub).mkdir(parents=True, exist_ok=True)
        (base / sub / f"{sub}_file.txt").write_text("x")
    _settle(base)
    return base


@pytest.fixture
def _isolated(monkeypatch, tmp_path):
    from nanometa_live.api.export_registry import reset_export_registry
    from nanometa_live.app.tabs import dashboard_helpers
    from nanometa_live.app.utils import organisms_memo
    from nanometa_live.core.utils import loader_utils
    from nanometa_live.core.utils.loader_utils import clear_all_loader_caches
    from nanometa_live.core.utils.sample_detector import (
        invalidate_sample_cache,
    )
    from nanometa_live.core.watchlist.watchlist_manager import (
        reset_watchlist_manager,
    )

    def _clear():
        clear_all_loader_caches()
        invalidate_sample_cache()
        organisms_memo._memo.clear()
        dashboard_helpers._pathogen_check_memo.clear()
        reset_watchlist_manager()
        reset_export_registry()

    monkeypatch.setenv("NANOMETA_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setattr(loader_utils, "_freshness_epoch", 0)
    monkeypatch.setattr(
        "nanometa_live.core.taxonomy.taxid_mapping.get_mapping_collection",
        lambda: None,
    )
    _clear()
    yield
    _clear()


def _watch_tularensis():
    """The live manager watches F. tularensis at critical level."""
    from nanometa_live.core.watchlist.watchlist_manager import (
        WatchlistManager, get_watchlist_manager)
    with patch.object(WatchlistManager, "_save_toggle_state",
                      lambda self: None):
        manager = get_watchlist_manager()
        manager._entries.clear()
        manager._name_index.clear()
        manager.add_custom_entry({
            "taxid": 263, "name": "Francisella tularensis",
            "threat_level": "critical", "enabled": True,
            "alert_threshold": 10,
        })
        manager._loaded = True
    return manager


class Rig:
    """The API over a real hub, configuration service and job manager, with
    a client holding the page's write cookie."""

    def __init__(self, tmp_path, results, *, status=None):
        from nanometa_live.api.app import create_api
        from nanometa_live.api.config_service import ConfigService
        from nanometa_live.api.hub import StateHub
        from nanometa_live.api.jobs import JobManager

        dist = tmp_path / "dist"
        dist.mkdir(exist_ok=True)
        (dist / "index.html").write_text(INDEX)
        self.boot = {"main_dir": str(results)} if results is not None else None
        self.backend = Backend(status, config=dict(self.boot or {}))
        self.service = ConfigService(self.boot, backend=self.backend)
        self.hub = StateHub(self.backend, self.service)
        self.jobs = JobManager(self.hub)
        self.app = create_api(self.backend, self.service, self.hub,
                              frontend_dist=dist, jobs=self.jobs)
        self.client = TestClient(self.app, base_url=LOCAL, client=PEER)
        assert self.client.get("/v2/").status_code == 200   # the write cookie
        self.hub.tick()

    def post(self, path, body=None, *, raw=None, client=None):
        client = client or self.client
        headers = {"Origin": LOCAL}
        if raw is not None:
            return client.post(path, content=raw, headers=headers)
        if body is None:
            return client.post(path, headers=headers)
        return client.post(path, json=body, headers=headers)

    def export(self, folder, include_raw=False):
        return self.post(EXPORTS, {"folder": str(folder),
                                   "include_raw": include_raw})

    def job(self, job_id, timeout=30.0):
        """The job once it has ended."""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            view = self.jobs.get(job_id)
            if view is not None and view.state not in ("queued", "running"):
                return view
            time.sleep(0.02)
        raise AssertionError(f"job {job_id} did not end: {self.jobs.get(job_id)}")

    def close(self):
        self.jobs.shutdown()


@pytest.fixture
def make_rig(_isolated, tmp_path):
    rigs = []

    def make(results, **kwargs):
        rig = Rig(tmp_path, results, **kwargs)
        rigs.append(rig)
        return rig

    yield make
    for rig in rigs:
        rig.close()


def api_routes(app):
    """Every /api/v1 route, the included router's too (FastAPI nests an
    included router in ``app.routes`` as one object)."""
    from fastapi.routing import APIRoute

    def walk(routes):
        for r in routes:
            inner = getattr(r, "original_router", None)
            if inner is not None:
                yield from walk(inner.routes)
            elif isinstance(r, APIRoute) and r.path.startswith("/api/v1"):
                yield r
    return list(walk(app.routes))


def _refusal(answer, code):
    assert answer.status_code == 409, answer.text
    body = answer.json()
    assert body["code"] == code, body
    assert body["title"] and body["detail"].endswith("."), body
    return body


def _no_path_and_no_message(text, *paths, message=None):
    """The job's outcome (readable by any page through GET /jobs/{id}, S-M5)
    names no folder and no exception message."""
    for path in paths:
        assert str(path) not in text, (path, text)
    assert "/" not in text, text
    if message:
        assert message not in text, text


def _status(rig, export_id, client=None):
    return (client or rig.client).get(f"{EXPORTS}/{export_id}")


def _summary(report_html: Path) -> dict:
    return json.loads((report_html.parent / "summary.json").read_text())


# --------------------------------------------------------------------------- #
# Writing and downloading
# --------------------------------------------------------------------------- #

def test_an_export_writes_the_report_and_offers_its_download(make_rig, tmp_path):
    from nanometa_live.core.utils.reports_loader import REPORT_FILE_CSP
    results = _tree(tmp_path / "results")
    rig = make_rig(results)

    defaults = rig.client.get(f"{EXPORTS}/defaults")
    assert defaults.status_code == 200
    assert defaults.json() == {"folder": str(results / "reports"),
                               "results_dir": str(results), "running": None}

    out = tmp_path / "out"
    answer = rig.export(out)
    assert answer.status_code == 202, answer.text
    body = answer.json()
    assert body["folder"] == str(out)
    assert body["job"]["kind"] == "export"
    assert body["job"]["cancellable"] is True
    export_id = body["export_id"]
    assert len(export_id) >= 16

    job = rig.job(body["job"]["id"])
    assert job.state == "done", job.outcome_text
    (written,) = list(out.glob("nanometa_report_*/report.html"))
    _no_path_and_no_message(job.outcome_text, out, written.parent)
    assert job.outcome_text.startswith("The report was written.")
    assert job.progress_text.endswith("(100%)")

    status = _status(rig, export_id)
    assert status.status_code == 200
    assert status.json() == {
        "export_id": export_id, "state": "done",
        "folder": str(written.parent), "report_available": True,
        "sentence": (f"The report was written to {written.parent}. Links to "
                     "the pipeline reports and raw files work from the "
                     f"report in {written.parent}.")}

    download = rig.client.get(f"{EXPORTS}/{export_id}/report.html")
    assert download.status_code == 200
    assert download.headers["content-security-policy"] == REPORT_FILE_CSP
    assert download.headers["x-content-type-options"] == "nosniff"
    assert download.headers["content-disposition"] == \
        'attachment; filename="report.html"'
    assert download.content == written.read_bytes()


def test_a_second_export_while_one_runs_is_refused_busy(make_rig, tmp_path):
    from nanometa_live.core.export.report_generator import ReportGenerator
    results = _tree(tmp_path / "results")
    rig = make_rig(results)
    hold, inside = threading.Event(), threading.Event()
    real = ReportGenerator.generate

    def held(self, *args, **kwargs):
        inside.set()
        hold.wait(10)
        return real(self, *args, **kwargs)

    try:
        with patch.object(ReportGenerator, "generate", held):
            first = rig.export(tmp_path / "first")
            assert first.status_code == 202
            assert inside.wait(10)
            second = rig.export(tmp_path / "second")
            body = _refusal(second, "busy")
            assert str(tmp_path / "first") in body["detail"]
            assert len(rig.jobs.list()) == 1
            # Not yet written: the download says so.
            pending = rig.client.get(
                f"{EXPORTS}/{first.json()['export_id']}/report.html")
            assert pending.status_code == 404
            assert pending.json()["detail"].endswith(".")
            hold.set()
            assert rig.job(first.json()["job"]["id"]).state == "done"
        # Once it ended, a new export is taken.
        third = rig.export(tmp_path / "third")
        assert third.status_code == 202
        assert rig.job(third.json()["job"]["id"]).state == "done"
    finally:
        hold.set()


def test_the_folder_is_checked_before_a_job_starts(make_rig, tmp_path,
                                                    monkeypatch):
    results = _tree(tmp_path / "results")
    rig = make_rig(results)

    body = _refusal(rig.export("exports/today"), "folder_relative")
    assert "exports/today" in body["detail"]

    a_file = tmp_path / "a_file.txt"
    a_file.write_text("x")
    _refusal(rig.export(a_file), "folder_not_folder")
    # A file above a folder that does not exist yet: it cannot be made.
    _refusal(rig.export(a_file / "below"), "folder_not_folder")

    if os.geteuid() != 0:
        locked = tmp_path / "locked"
        locked.mkdir()
        locked.chmod(0o500)
        try:
            _refusal(rig.export(locked), "folder_not_writable")
            _refusal(rig.export(locked / "new" / "deeper"),
                     "folder_not_writable")
        finally:
            locked.chmod(0o700)

    assert rig.jobs.list() == ()

    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    answer = rig.export("~/field exports/run 1")
    assert answer.status_code == 202, answer.text
    assert answer.json()["folder"] == str(home / "field exports" / "run 1")
    job = rig.job(answer.json()["job"]["id"])
    assert job.state == "done", job.outcome_text
    assert list((home / "field exports" / "run 1").glob(
        "nanometa_report_*/report.html"))


def test_a_results_folder_without_reports_is_refused(make_rig, tmp_path):
    empty = _tree(tmp_path / "empty", report=False)
    rig = make_rig(empty)
    body = _refusal(rig.export(tmp_path / "out"), "no_results")
    assert "Kraken2" in body["detail"]
    assert not (tmp_path / "out").exists()

    never = make_rig(tmp_path / "never_created")
    _refusal(never.export(tmp_path / "out"), "no_results")

    nothing = make_rig(None)
    _refusal(nothing.export(tmp_path / "out"), "no_results")
    assert nothing.client.get(f"{EXPORTS}/defaults").json() == {
        "folder": "", "results_dir": "", "running": None}
    assert rig.jobs.list() == () and never.jobs.list() == ()


def test_a_full_or_read_only_destination_ends_failed_and_leaves_nothing(
        make_rig, tmp_path):
    results = _tree(tmp_path / "results", subdirs=("pipeline_info",))
    rig = make_rig(results)
    out = tmp_path / "usb stick"
    for code, words in ((errno.ENOSPC, "full"), (errno.EROFS, "read-only")):
        def broken(*_args, **_kwargs):
            raise OSError(code, os.strerror(code))

        with patch("nanometa_live.core.export.raw_copy.shutil.copytree",
                   broken):
            answer = rig.export(out, include_raw=True)
            assert answer.status_code == 202, answer.text
            job = rig.job(answer.json()["job"]["id"])
        assert job.state == "failed"
        _no_path_and_no_message(job.outcome_text, out,
                                message=os.strerror(code))
        assert job.outcome_text == \
            "The report could not be written (OSError). Nothing was kept."
        assert list(out.glob("nanometa_report_*")) == []
        status = _status(rig, answer.json()["export_id"]).json()
        assert status["state"] == "failed"
        assert status["folder"] is None and status["report_available"] is False
        assert str(out) in status["sentence"] and words in status["sentence"]
        assert status["sentence"].endswith("Nothing was kept.")
        lan = TestClient(rig.app, base_url=LOCAL, client=LAN_PEER)
        assert _status(rig, answer.json()["export_id"], lan).status_code == 403
        gone = rig.client.get(
            f"{EXPORTS}/{answer.json()['export_id']}/report.html")
        assert gone.status_code == 404


def test_a_cancelled_export_ends_cancelled_and_leaves_nothing(make_rig,
                                                             tmp_path):
    from nanometa_live.api.jobs import CANCELLED_TEXT
    from nanometa_live.core.export.report_generator import ReportGenerator
    results = _tree(tmp_path / "results", subdirs=("pipeline_info",))
    rig = make_rig(results)
    copying = threading.Event()

    def slow_copy(self, output_dir):
        copying.set()
        for _ in range(500):
            self._report(20, "Copying raw result files: kraken2 (1 of 2)...")
            time.sleep(0.01)
        return [], None

    out = tmp_path / "out"
    with patch.object(ReportGenerator, "_copy_raw_files_verbose", slow_copy):
        answer = rig.export(out, include_raw=True)
        assert answer.status_code == 202
        assert copying.wait(10)
        cancel = rig.post(f"/api/v1/jobs/{answer.json()['job']['id']}/cancel")
        assert cancel.status_code == 202, cancel.text
        job = rig.job(answer.json()["job"]["id"])
    assert job.state == "cancelled"
    assert job.outcome_text == CANCELLED_TEXT
    assert list(out.glob("nanometa_report_*")) == []
    status = _status(rig, answer.json()["export_id"]).json()
    assert (status["state"], status["sentence"], status["folder"],
            status["report_available"]) == ("cancelled", CANCELLED_TEXT,
                                             None, False)


def test_an_export_during_a_run_states_an_interim_snapshot(make_rig, tmp_path):
    results = _tree(tmp_path / "results")
    (results / ".nanometa.run.json").write_text(json.dumps(
        {"written_at": "2026-12-03T10:00:00"}))
    (results / ".nanometa.lock").write_text("pid 1")
    rig = make_rig(results, status={"running": True})
    # The run's folder pin does not move the default destination.
    assert rig.client.get(f"{EXPORTS}/defaults").json()["folder"] == \
        str(results / "reports")
    answer = rig.export(tmp_path / "out")
    assert answer.status_code == 202, answer.text
    job = rig.job(answer.json()["job"]["id"])
    assert job.state == "done", job.outcome_text
    (written,) = list((tmp_path / "out").glob("nanometa_report_*/report.html"))
    assert "interim snapshot" in written.read_text()


# --------------------------------------------------------------------------- #
# The watchlist the report screens
# --------------------------------------------------------------------------- #

def test_the_report_screens_the_managers_entries_like_the_verdict(make_rig,
                                                                  tmp_path):
    results = _tree(tmp_path / "results")
    _watch_tularensis()
    rig = make_rig(results)
    verdict = rig.client.get("/api/v1/verdict").json()["verdict"]
    assert verdict["state"] == "ACTION_REQUIRED"
    assert "Francisella tularensis" in " ".join(verdict["triggering_pathogens"])

    answer = rig.export(tmp_path / "out")
    job = rig.job(answer.json()["job"]["id"])
    assert job.state == "done", job.outcome_text
    assert "not screened" not in job.outcome_text
    (written,) = list((tmp_path / "out").glob("nanometa_report_*/report.html"))
    summary = _summary(written)
    assert [w["name"] for w in summary["watched_species_detected"]] == [
        "Francisella tularensis"]
    assert summary["watchlist_load_error"] is None
    assert "ACTION REQUIRED" in written.read_text()


def test_a_watchlist_that_fails_to_load_is_stated_in_the_outcome(make_rig,
                                                                 tmp_path):
    results = _tree(tmp_path / "results")
    rig = make_rig(results)
    broken = MagicMock()
    broken._loaded = True
    broken.get_active_entries.side_effect = OSError("disk gone")
    with patch(_MGR_PATH, return_value=broken):
        answer = rig.export(tmp_path / "out")
        job = rig.job(answer.json()["job"]["id"])
    assert job.state == "done"
    (written,) = list((tmp_path / "out").glob("nanometa_report_*/report.html"))
    assert "NOT SCREENED" in written.read_text()
    # GET /jobs/{id}, which any page can read, holds the type only.
    outcome = rig.client.get(f"/api/v1/jobs/{job.id}").json()["outcome_text"]
    _no_path_and_no_message(outcome, tmp_path, written.parent,
                            message="disk gone")
    assert outcome == ("The report was written. It is not screened: the "
                       "watchlist could not be loaded (OSError).")
    # This machine reads the folder and the reason.
    status = _status(rig, answer.json()["export_id"])
    assert status.status_code == 200
    sentence = status.json()["sentence"]
    assert str(written.parent) in sentence
    assert ("The watchlist could not be loaded (OSError: disk gone); "
            "this report is not screened.") in sentence
    lan = TestClient(rig.app, base_url=LOCAL, client=LAN_PEER)
    refused = _status(rig, answer.json()["export_id"], lan)
    assert refused.status_code == 403
    assert "disk gone" not in refused.text


def test_dash_and_the_api_write_the_same_summary(make_rig, tmp_path):
    """Goal 4: Dash's export and the /v2 job, from the same manager state
    and the same configuration, write equal summary.json files apart from
    the time they were generated."""
    from tests.dash_test_utils import get_callback_fn, make_callback_app
    from nanometa_live.app.tabs.dashboard_tab import (
        register_dashboard_callbacks)
    results = _tree(tmp_path / "results")
    _watch_tularensis()
    rig = make_rig(results)

    answer = rig.export(tmp_path / "api")
    assert rig.job(answer.json()["job"]["id"]).state == "done"
    (api_report,) = list((tmp_path / "api").glob("nanometa_report_*/report.html"))

    app = make_callback_app(register_dashboard_callbacks)
    gate = get_callback_fn(app, "export-request.data",
                           input_contains="export-generate-btn")
    worker = get_callback_fn(app, "export-status-message",
                             input_contains="export-request")
    with patch("nanometa_live.app.utils.remote_gate.remote_refusal",
               return_value=None):
        request = gate(1)[2]
    status, toast = worker(lambda _payload: None, request,
                           str(tmp_path / "dash"), False,
                           rig.service.effective_config())
    assert toast["color"] == "success", status
    (dash_report,) = list((tmp_path / "dash").glob(
        "nanometa_report_*/report.html"))

    api_summary, dash_summary = _summary(api_report), _summary(dash_report)
    for summary in (api_summary, dash_summary):
        summary.pop("generated_at")
    assert api_summary == dash_summary
    assert api_summary["watched_species_detected"]


# --------------------------------------------------------------------------- #
# Guards and refusals
# --------------------------------------------------------------------------- #

def test_the_download_is_refused_from_another_machine_and_the_post_is_guarded(
        make_rig, tmp_path):
    results = _tree(tmp_path / "results")
    rig = make_rig(results)
    answer = rig.export(tmp_path / "out")
    export_id = answer.json()["export_id"]
    assert rig.job(answer.json()["job"]["id"]).state == "done"

    lan = TestClient(rig.app, base_url=LOCAL, client=LAN_PEER)
    for path in (f"{EXPORTS}/{export_id}/report.html", f"{EXPORTS}/defaults",
                 f"{EXPORTS}/{export_id}"):
        refused = lan.get(path)
        assert refused.status_code == 403, path
        assert refused.json()["code"] == "loopback"
    # A loopback peer that addressed another name (DNS rebinding).
    rebound = TestClient(rig.app, base_url="http://evil.example:8050",
                         client=PEER)
    assert rebound.get(f"{EXPORTS}/{export_id}/report.html").status_code == 403

    without_token = TestClient(rig.app, base_url=LOCAL, client=PEER)
    refused = rig.post(EXPORTS, {"folder": str(tmp_path / "other")},
                       client=without_token)
    assert refused.status_code == 403
    assert refused.json()["code"] == "token"
    refused = lan.post(EXPORTS, json={"folder": str(tmp_path / "other")},
                       headers={"Origin": LOCAL})
    assert refused.status_code == 403
    assert len(rig.jobs.list()) == 1
    assert not (tmp_path / "other").exists()

    from nanometa_live.api.write_guard import (
        require_local_export_read, require_write)
    routes = {(r.path, tuple(sorted(r.methods))): r
              for r in api_routes(rig.app)
              if r.path.startswith("/api/v1/exports")}

    def deps(path, method):
        return {d.call for d in routes[(path, (method,))].dependant.dependencies}
    assert require_write in deps("/api/v1/exports", "POST")
    assert require_local_export_read in deps(
        "/api/v1/exports/{export_id}/report.html", "GET")
    assert require_local_export_read in deps("/api/v1/exports/defaults", "GET")
    assert require_local_export_read in deps("/api/v1/exports/{export_id}",
                                             "GET")


def test_an_unknown_export_is_404_with_a_sentence(make_rig, tmp_path):
    from nanometa_live.api.exports import UNKNOWN_EXPORT
    rig = make_rig(_tree(tmp_path / "results"))
    answer = rig.client.get(f"{EXPORTS}/not-an-export/report.html")
    assert answer.status_code == 404
    assert answer.json() == {"detail": UNKNOWN_EXPORT}
    assert answer.headers["x-content-type-options"] == "nosniff"
    assert UNKNOWN_EXPORT.endswith(".") and "restart" in UNKNOWN_EXPORT
    status = rig.client.get(f"{EXPORTS}/not-an-export")
    assert status.status_code == 404
    assert status.json() == {"detail": UNKNOWN_EXPORT}
    assert status.headers["x-content-type-options"] == "nosniff"


def test_a_running_export_states_that_it_runs(make_rig, tmp_path):
    from nanometa_live.core.export.report_generator import ReportGenerator
    rig = make_rig(_tree(tmp_path / "results"))
    hold, inside = threading.Event(), threading.Event()
    real = ReportGenerator.generate

    def held(self, *args, **kwargs):
        inside.set()
        hold.wait(10)
        return real(self, *args, **kwargs)

    try:
        with patch.object(ReportGenerator, "generate", held):
            answer = rig.export(tmp_path / "out")
            assert inside.wait(10)
            status = _status(rig, answer.json()["export_id"]).json()
            assert status["state"] == "running"
            assert status["folder"] is None
            assert status["report_available"] is False
            assert status["sentence"].endswith(".")
            hold.set()
            rig.job(answer.json()["job"]["id"])
    finally:
        hold.set()


def test_a_deleted_report_is_404_with_a_sentence(make_rig, tmp_path):
    rig = make_rig(_tree(tmp_path / "results"))
    answer = rig.export(tmp_path / "out")
    assert rig.job(answer.json()["job"]["id"]).state == "done"
    (written,) = list((tmp_path / "out").glob("nanometa_report_*/report.html"))
    written.unlink()
    gone = rig.client.get(f"{EXPORTS}/{answer.json()['export_id']}/report.html")
    assert gone.status_code == 404
    assert gone.json()["detail"].endswith(".")


@pytest.mark.parametrize("raw", [
    b"not json", b"[]", b"null", b"", b'{"folder": 3}',
    b'{"include_raw": true}', b'{"folder": "/tmp/x", "include_raw": "yes"}',
    b'{"folder": "/tmp/a\\u0000b"}'])
def test_a_malformed_body_is_a_refusal_never_422(make_rig, tmp_path, raw):
    rig = make_rig(_tree(tmp_path / "results"))
    _refusal(rig.post(EXPORTS, raw=raw), "not_understood")
    assert rig.jobs.list() == ()


def test_an_exception_while_deciding_is_the_unexpected_refusal(make_rig,
                                                               tmp_path):
    rig = make_rig(_tree(tmp_path / "results"))
    with patch.object(rig.hub, "snapshot", side_effect=RuntimeError("boom")):
        body = _refusal(rig.export(tmp_path / "out"), "unexpected")
    assert body["detail"] == "The export could not be completed: RuntimeError."
    assert "boom" not in json.dumps(body)


def test_routes_answer_within_200_ms(make_rig, tmp_path, capsys):
    from nanometa_live.core.export.report_generator import ReportGenerator
    results = _tree(tmp_path / "results")
    rig = make_rig(results)

    def quick(self, output_dir, **_kwargs):
        folder = Path(output_dir) / f"nanometa_report_{time.monotonic_ns()}"
        folder.mkdir(parents=True)
        (folder / "report.html").write_text("<html></html>")
        return folder / "report.html"

    timings = {"POST /exports": [], "GET /exports/defaults": [],
               "GET report.html": [], "GET /exports/{id}": [],
               "POST cancel (ended)": []}
    with patch.object(ReportGenerator, "generate", quick):
        for i in range(5):
            began = time.perf_counter()
            answer = rig.export(tmp_path / f"out{i}")
            timings["POST /exports"].append(time.perf_counter() - began)
            assert answer.status_code == 202, answer.text
            job_id = answer.json()["job"]["id"]
            rig.job(job_id)
            for name, call in (
                    ("GET /exports/defaults",
                     lambda: rig.client.get(f"{EXPORTS}/defaults")),
                    ("GET report.html", lambda: rig.client.get(
                        f"{EXPORTS}/{answer.json()['export_id']}/report.html")),
                    ("GET /exports/{id}", lambda: rig.client.get(
                        f"{EXPORTS}/{answer.json()['export_id']}")),
                    ("POST cancel (ended)", lambda: rig.post(
                        f"/api/v1/jobs/{job_id}/cancel"))):
                began = time.perf_counter()
                call()
                timings[name].append(time.perf_counter() - began)
    medians = {name: statistics.median(t) for name, t in timings.items()}
    with capsys.disabled():
        print(f"\nexport route medians (s): {medians}; load {os.getloadavg()}")
    assert all(m < 0.2 for m in medians.values()), medians


def test_routes_add_nothing_to_the_tick(make_rig, tmp_path):
    """A real tick calls none of the routes' checks and submits no job.
    Recording mocks: the hub catches Exception, so a patch that raised
    could not fail this test."""
    rig = make_rig(_tree(tmp_path / "results"))
    names = ["nanometa_live.api.exports.check_destination",
             "nanometa_live.api.exports.results_problem",
             "nanometa_live.api.exports.ReportGenerator"]
    patches = [patch(n) for n in names]
    mocks = [p.start() for p in patches]
    submit = patch.object(rig.jobs, "submit").start()
    try:
        rig.hub.tick()
        rig.hub.tick()
    finally:
        patch.stopall()
    assert [m.call_count for m in mocks] == [0] * len(names)
    assert submit.call_count == 0


def test_the_registry_keeps_20_outlives_a_run_and_is_reset_for_tests(tmp_path):
    """D10: the download lives as long as the process, so a run boundary
    (clear_all_loader_caches, at Archive and at every Start) keeps the
    registry; the perf harness's cold reset empties it (ruling 6)."""
    from nanometa_live.api.exports import (
        ExportRegistry, get_export_registry, reset_export_registry)
    registry = ExportRegistry()
    ids = [registry.add(tmp_path, f"job{i}") for i in range(25)]
    assert len(registry) == 20
    assert not registry.known(ids[0]) and registry.known(ids[-1])
    assert registry.folder(ids[-1]) is None
    registry.attach(ids[-1], tmp_path / "sub")
    assert registry.folder(ids[-1]) == tmp_path / "sub"

    from nanometa_live.core.utils.loader_utils import clear_all_loader_caches
    shared = get_export_registry()
    reset_export_registry()
    kept = shared.add(tmp_path, "job")
    clear_all_loader_caches()
    assert shared.known(kept) and len(shared) == 1

    from scripts.perf import instrument
    shared.add(tmp_path, "job")
    instrument.reset_caches()
    assert len(shared) == 0
    reset_export_registry()


def test_the_export_job_fixtures_name_no_folder_and_no_message():
    """The job outcomes the React client is tested against hold no path and
    no exception message (ruling 7); the status fixtures hold both."""
    fixtures = Path(__file__).resolve().parent / "fixtures" / "api"
    outcomes = [json.loads(p.read_text())["outcome_text"]
                for p in fixtures.glob("jobs.export_*.json")]
    assert len(outcomes) == 5
    for text in filter(None, outcomes):
        assert "/" not in text and "Errno" not in text, text
    status = json.loads(
        (fixtures / "exports.status_done_not_screened.json").read_text())
    assert "/results/demo/reports/" in status["sentence"]
    assert "Errno 5" in status["sentence"]


# --------------------------------------------------------------------------- #
# Final fix wave of plan 4c
# --------------------------------------------------------------------------- #

def test_a_report_that_cannot_be_read_is_stated_not_as_no_watchlist(make_rig,
                                                                    tmp_path):
    """S-I1: results_problem accepts a Kraken2 report it does not read. With
    active watched entries and no report read, the report and the export's
    sentences say that no Kraken2 report could be read, never that no
    watchlist was active."""
    from nanometa_live.core.export.report_inputs import NO_REPORT_READ
    results = tmp_path / "results"
    (results / "kraken2").mkdir(parents=True)
    (results / "kraken2" / "barcode01.kraken2.report.txt").write_text(
        "this is not a Kraken2 report\nnor is this line\n")
    _settle(results)
    _watch_tularensis()
    rig = make_rig(results)
    answer = rig.export(tmp_path / "out")
    assert answer.status_code == 202, answer.text
    job = rig.job(answer.json()["job"]["id"])
    assert job.state == "done", job.outcome_text
    assert job.outcome_text == ("The report was written. It is not screened: "
                                "no Kraken2 report could be read.")
    (written,) = list((tmp_path / "out").glob("nanometa_report_*/report.html"))
    html = written.read_text()
    assert NO_REPORT_READ in html
    assert "no watchlist was active" not in html
    assert NO_REPORT_READ in _status(rig, answer.json()["export_id"]).json()[
        "sentence"]


def test_an_empty_folder_is_refused_as_a_missing_folder(make_rig, tmp_path):
    """S-M6: an empty folder names no folder; it is not a request that was
    not understood."""
    from nanometa_live.core.export.destination import FOLDER_MISSING
    rig = make_rig(_tree(tmp_path / "results"))
    for raw in (b'{"folder": ""}', b'{"folder": "  "}'):
        body = _refusal(rig.post(EXPORTS, raw=raw), "folder_missing")
        assert body["detail"] == FOLDER_MISSING
        assert body["title"] == "Folder not usable"
    assert rig.jobs.list() == ()


def test_a_folder_inside_a_copied_result_folder_is_refused(make_rig, tmp_path):
    """S-M2: an export into <results>/kraken2/out would copy kraken2/ into
    its own subtree; it is refused before any job starts."""
    results = _tree(tmp_path / "results", subdirs=("pipeline_info",))
    rig = make_rig(results)
    for folder in (results / "kraken2" / "out", results / "kraken2",
                   results / "pipeline_info" / "a" / "b"):
        body = _refusal(rig.export(folder, include_raw=True),
                        "folder_in_copied")
        assert str(folder) in body["detail"]
    assert rig.jobs.list() == ()
    assert not (results / "kraken2" / "out").exists()
    # The default destination, <results>/reports, is not a copied folder.
    answer = rig.export(results / "reports", include_raw=True)
    assert answer.status_code == 202, answer.text
    assert rig.job(answer.json()["job"]["id"]).state == "done"


def test_the_defaults_name_the_running_export(make_rig, tmp_path):
    """F-I2: a page that lost the export it started (a reload, another tab)
    finds the running export, its id and its job, in the defaults."""
    from nanometa_live.core.export.report_generator import ReportGenerator
    rig = make_rig(_tree(tmp_path / "results"))
    assert rig.client.get(f"{EXPORTS}/defaults").json()["running"] is None
    hold, inside = threading.Event(), threading.Event()
    real = ReportGenerator.generate

    def held(self, *args, **kwargs):
        inside.set()
        hold.wait(10)
        return real(self, *args, **kwargs)

    try:
        with patch.object(ReportGenerator, "generate", held):
            answer = rig.export(tmp_path / "out")
            assert inside.wait(10)
            running = rig.client.get(f"{EXPORTS}/defaults").json()["running"]
            assert running == {"export_id": answer.json()["export_id"],
                               "job_id": answer.json()["job"]["id"],
                               "folder": str(tmp_path / "out")}
            busy = _refusal(rig.export(tmp_path / "other"), "busy")
            assert "cancel it" not in busy["detail"]
            assert "Export Results" in busy["detail"]
            hold.set()
            assert rig.job(answer.json()["job"]["id"]).state == "done"
    finally:
        hold.set()
    assert rig.client.get(f"{EXPORTS}/defaults").json()["running"] is None


def test_the_export_reads_refuse_with_their_own_sentence(make_rig, tmp_path):
    """The download's 403 names the export, not the configuration."""
    from nanometa_live.api.write_guard import (
        EXPORT_READ_LOOPBACK_SENTENCE, READ_LOOPBACK_SENTENCE)
    rig = make_rig(_tree(tmp_path / "results"))
    answer = rig.export(tmp_path / "out")
    export_id = answer.json()["export_id"]
    assert rig.job(answer.json()["job"]["id"]).state == "done"
    lan = TestClient(rig.app, base_url=LOCAL, client=LAN_PEER)
    for path in (f"{EXPORTS}/{export_id}/report.html", f"{EXPORTS}/defaults",
                 f"{EXPORTS}/{export_id}"):
        refused = lan.get(path)
        assert refused.status_code == 403, path
        assert refused.json() == {"detail": EXPORT_READ_LOOPBACK_SENTENCE,
                                  "code": "loopback", "reload": False}
    assert "configuration" not in EXPORT_READ_LOOPBACK_SENTENCE
    assert lan.get("/api/v1/config").json()["detail"] == READ_LOOPBACK_SENTENCE


def test_an_unknown_export_says_its_outcome_is_unknown(make_rig, tmp_path):
    """F-M3: an export the server no longer holds (a restart) is not said to
    have left its report in a folder; its outcome is unknown."""
    from nanometa_live.api.exports import UNKNOWN_EXPORT
    assert "unknown" in UNKNOWN_EXPORT and "restart" in UNKNOWN_EXPORT
    assert "the report stays" not in UNKNOWN_EXPORT
    assert "partial" in UNKNOWN_EXPORT


def test_a_destination_that_fills_during_one_file_copy_ends_failed(make_rig,
                                                                   tmp_path):
    """The per-file path of the raw copy (raw_copy._throttled_copy): a file
    copy that meets a full disk inside copytree ends the export failed,
    with nothing kept, not as a partial omission (Task 3 deferred minor)."""
    import shutil as _shutil
    results = _tree(tmp_path / "results", subdirs=("pipeline_info",))
    rig = make_rig(results)
    real_copy2 = _shutil.copy2
    calls = []

    def full(src, dst, *args, **kwargs):
        if "/raw/" in str(dst):
            calls.append(dst)
            raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC), str(dst))
        return real_copy2(src, dst, *args, **kwargs)

    out = tmp_path / "usb stick"
    with patch("nanometa_live.core.export.raw_copy.shutil.copy2", full):
        answer = rig.export(out, include_raw=True)
        assert answer.status_code == 202, answer.text
        job = rig.job(answer.json()["job"]["id"])
    assert calls, "the per-file copy was not reached"
    assert job.state == "failed", job.outcome_text
    assert job.outcome_text == \
        "The report could not be written (OSError). Nothing was kept."
    assert list(out.glob("nanometa_report_*")) == []
    status = _status(rig, answer.json()["export_id"]).json()
    assert "the disk is full" in status["sentence"]
