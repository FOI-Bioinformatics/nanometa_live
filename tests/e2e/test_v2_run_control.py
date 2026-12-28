"""Run control from /v2 end to end, with a real ``BackendManager`` and a fake
workflow (plan 4a Task 9).

Every server here is a real ``BackendManager`` whose workflow manager is
``FakeWorkflow`` (tests/e2e/fake_workflow.py): the start and stop
transitions, the run lock, the run record, the archive and the status
monitor are the backend's own; only Nextflow is replaced. The Start gate is
the real readiness gate over a fixed checklist (``ReadyChecker``,
``FailingChecker``). Every expected word comes from Python: the run status
fixtures (``run_status.starting``, ``run_status.stopped_operator``), the
start plan's sentences and the write guard's.

The two timing budgets of the plan (click Start to the header reading
starting within 1.5 s, confirm Stop to the header reading stopped within
3 s) are measured in the page, from the click event to the DOM mutation that
shows the state, and printed with the 1-minute load average.
"""

import json
import os
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.request import urlopen

import pytest

from .conftest import new_context
from .fake_workflow import TRACE_NAME, FailingChecker, run_control_config
from .test_v2_dashboard import wait_until
from .test_v2_run_control_shell import _fixture, _opened, _outside, _serious, _serve
from .budgets import check_budget

pytestmark = pytest.mark.e2e

REPO = Path(__file__).resolve().parents[2]
EXPECT_TIMEOUT_MS = 15_000
GROUP = "[role='group'][aria-label='Run control']"
NOTICES = "Run control notices"
START_BUDGET_MS = 1_500
STOP_BUDGET_MS = 3_000
# The title of a cancelled collision dialog: Dash's text
# (app/callbacks/start_stop.py handle_collision_choice), reproduced in
# frontend/src/run/words.ts cancelledTitle and held to it by
# tests/test_frontend_words_match_dash.py.
RUN_CANCELLED = "Run cancelled"
STARTING = _fixture("run_status.starting")
STOPPED = _fixture("run_status.stopped_operator")
COMPLETE = _fixture("run_status.complete_with_skipped_tasks")
RUNNING = _fixture("run_status.running_batch")
ERROR = _fixture("run_status.error")


def _expect():
    from playwright.sync_api import expect
    expect.set_options(timeout=EXPECT_TIMEOUT_MS)
    return expect


def _button(page):
    return page.locator(f"{GROUP} button")


def _badge(page):
    """The run state in the header (the Dashboard's figures repeat it)."""
    return page.get_by_role("banner").locator("[data-run-state]")


def _polite(page):
    return page.get_by_role("status", name=NOTICES)


def _alert(page):
    return page.get_by_role("alert", name=NOTICES)


def _load() -> float:
    return round(os.getloadavg()[0], 2)


# --------------------------------------------------------------------------- #
# Timing in the page: from the click event to the mutation showing a state
# --------------------------------------------------------------------------- #

_STARTING_SEEN = """() => {
  const badge = document.querySelector('header [data-run-state]');
  const button = document.querySelector("%(group)s button");
  if (!badge || !button) return false;
  const id = button.getAttribute('aria-describedby');
  const reason = id ? (document.getElementById(id) || {}).textContent : null;
  return badge.textContent === %(state)s && button.disabled && reason === %(reason)s;
}"""

_STOPPED_SEEN = """() => {
  const badge = document.querySelector('header [data-run-state]');
  const text = document.querySelector('header [data-header-text]');
  return !!badge && !!text && badge.textContent === %(state)s
    && text.textContent === %(text)s;
}"""


_RECORD_TOASTS = """() => {
  window.__nmToasts = [];
  const box = document.getElementById('toast-container');
  new MutationObserver((records) => {
    for (const record of records) for (const node of record.addedNodes) {
      if (node.classList && node.classList.contains('toast-notification'))
        window.__nmToasts.push(node.textContent);
    }
  }).observe(box, {childList: true});
}"""


def _stopped_toasts(dash_page) -> list:
    return [text for text in dash_page.evaluate("window.__nmToasts")
            if text.startswith("Analysis Stopped")]


def _arm(page, predicate: str) -> None:
    """Record the time of the next click and of the first DOM change after it
    at which ``predicate`` holds. Evaluated through the debugging protocol,
    which the page's content security policy does not govern."""
    page.evaluate("""() => {
      const met = %s;
      const t = window.__nmTiming = {click: null, reached: null};
      document.addEventListener('click', () => {
        if (t.click === null) t.click = performance.now();
      }, {capture: true});
      const observer = new MutationObserver(() => {
        if (t.click !== null && t.reached === null && met()) {
          t.reached = performance.now();
          observer.disconnect();
        }
      });
      observer.observe(document.body, {subtree: true, childList: true,
                                       characterData: true, attributes: true});
    }""" % predicate)


def _elapsed_ms(page, what: str) -> float:
    wait_until(lambda: page.evaluate("window.__nmTiming.reached !== null"), 15,
               f"the page showing {what}")
    timing = page.evaluate("window.__nmTiming")
    return round(timing["reached"] - timing["click"], 1)


# --------------------------------------------------------------------------- #
# Steps
# --------------------------------------------------------------------------- #

def _start_available(server) -> None:
    """Wait until the server's controls offer Start (readiness checked)."""
    wait_until(lambda: server.get_json("/api/v1/run/status")["controls"]["start"]["available"],
               20, "Start to be available")


def _open(page, server) -> None:
    _start_available(server)
    page.goto(server + "/v2/")
    _expect()(_button(page)).to_have_text(STARTING["controls"]["start"]["label"])
    _expect()(_button(page)).to_be_enabled()


def _run(page, server) -> None:
    """Start from the page and wait until the run is active and may stop."""
    _button(page).click()
    stop_label = RUNNING["controls"]["stop"]["label"]
    _expect()(_button(page)).to_have_text(stop_label)
    _expect()(_button(page)).to_be_enabled()
    assert server.backend.get_status()["running"] is True


def _complete(page, server) -> None:
    """End the fake run cleanly and wait until the page reads it complete."""
    server.workflow.complete()
    _expect()(_badge(page)).to_have_text(COMPLETE["run"]["run_state"], timeout=20_000)
    _expect()(_button(page)).to_be_enabled()


def _newest_job(server) -> dict:
    jobs = server.get_json("/api/v1/jobs")["jobs"]
    return jobs[0]


def _done_job(server, kind: str) -> dict:
    def ended():
        job = _newest_job(server)
        return job if job["kind"] == kind and job["ended_at"] is not None else None
    return wait_until(ended, 20, f"the {kind} job to end")


def _archives(results: Path) -> list:
    return sorted(p for p in results.iterdir() if p.name.startswith("_archive_"))


def _collision(page):
    dialog = page.get_by_role("dialog", name="Results already exist in this folder")
    _expect()(dialog).to_be_visible()
    return dialog


# --------------------------------------------------------------------------- #
# Start and stop, with their budgets
# --------------------------------------------------------------------------- #

def test_start_from_v2_reaches_starting_within_1_5_s(run_control_server, page,
                                                    external_requests):
    from nanometa_live.api.run_control import START_PROGRESS
    server = run_control_server()
    _open(page, server)
    server.workflow.hold_start()          # the backend reports the start in flight
    _arm(page, _STARTING_SEEN % {
        "group": GROUP, "state": json.dumps(STARTING["run"]["run_state"]),
        "reason": json.dumps(STARTING["controls"]["start"]["reason"])})
    load = _load()
    _button(page).click()
    elapsed = _elapsed_ms(page, "the start in flight")
    print(f"\nTIMING start-to-starting {elapsed} ms, load {load}")
    # What the server says meanwhile: a start in flight, neither control
    # available.
    controls = server.get_json("/api/v1/run/status")["controls"]
    assert controls == STARTING["controls"]
    _expect()(_polite(page)).to_contain_text(START_PROGRESS)
    server.workflow.release_start()
    _expect()(_button(page)).to_have_text(RUNNING["controls"]["stop"]["label"])
    assert server.workflow.starts == [{"profile": "conda", "resume": False}]
    assert external_requests == []
    check_budget(elapsed < START_BUDGET_MS, f"{elapsed} ms at load {load}")


def test_stop_from_v2_reaches_stopped_within_3_s_and_dash_says_stopped(
        run_control_server, context, external_requests, page):
    server = run_control_server(full_dash=True)
    _open(page, server)
    _run(page, server)

    # A Dash tab beside it, which has seen the run active (R4: the Stop is
    # made in another tab).
    dash_page = context.new_page()
    try:
        dash_page.goto(server + "/")
        _expect()(dash_page.locator("#status-text")).to_have_text(
            RUNNING["header"]["text"], timeout=30_000)

        # Every toast the Dash tab adds from here on (the page's own script
        # removes a toast's node after 5 s).
        dash_page.evaluate(_RECORD_TOASTS)
        page.bring_to_front()
        _button(page).click()
        dialog = page.get_by_role("dialog", name="Stop Analysis?")
        _expect()(dialog).to_be_visible()
        _arm(page, _STOPPED_SEEN % {"state": json.dumps(STOPPED["run"]["run_state"]),
                                    "text": json.dumps(STOPPED["header"]["text"])})
        load = _load()
        dialog.get_by_role("button", name="Stop Analysis").click()
        elapsed = _elapsed_ms(page, "the run stopped")
        print(f"\nTIMING stop-to-stopped {elapsed} ms, load {load}")

        # The Dash tab announces a stop, not a completion, and shows both of
        # its announcements: the stop's outcome and the run's end (RUN-49;
        # one of the two was dropped when one renderer took both channels).
        ended = f"{server.config['analysis_name']} was stopped before it finished."
        wait_until(lambda: len(_stopped_toasts(dash_page)) >= 2, 30,
                   "two Analysis Stopped toasts in the Dash tab")
        stopped = _stopped_toasts(dash_page)
        assert len(stopped) == 2, stopped
        assert sum(ended in text for text in stopped) == 1, stopped
        assert not any("has finished" in text
                       for text in dash_page.evaluate("window.__nmToasts")), stopped
    finally:
        dash_page.close()
    assert server.workflow.stops == 1
    record = json.loads((Path(server.config["results_output_directory"])
                         / ".nanometa.run.json").read_text())
    assert record["final_status"] == "stopped" and record["stop_reason"] == "operator"
    assert external_requests == []
    check_budget(elapsed < STOP_BUDGET_MS, f"{elapsed} ms at load {load}")


def test_a_run_that_ends_in_error_is_one_error_toast_in_dash(
        run_control_server, context, external_requests, page):
    """The status that ends a run in error used to fire two writers of
    toast-message (the error toast and the completion toast "has finished.
    Results are up to date."); now the error toast alone announces it."""
    error = "Process KRAKEN2 (barcode01) terminated with an error exit status (1)"
    server = run_control_server(full_dash=True)
    _open(page, server)
    _run(page, server)
    dash_page = context.new_page()
    try:
        dash_page.goto(server + "/")
        _expect()(dash_page.locator("#status-text")).to_have_text(
            RUNNING["header"]["text"], timeout=30_000)
        dash_page.evaluate(_RECORD_TOASTS)
        server.workflow.fail([error])
        _expect()(_badge(page)).to_have_text(ERROR["run"]["run_state"], timeout=20_000)
        wait_until(lambda: not server.backend.get_status()["running"], 20,
                   "the monitor thread to end the run")
        wait_until(lambda: any(t.startswith("Analysis error")
                               for t in dash_page.evaluate("window.__nmToasts")),
                   30, "the error toast in the Dash tab")
        # Two more polls of the Dash tab's status (10 s while a run is
        # active), so a late completion toast would have been drawn.
        dash_page.wait_for_timeout(12_000)
        toasts = dash_page.evaluate("window.__nmToasts")
    finally:
        dash_page.close()
    assert [t for t in toasts if t.startswith("Analysis error")] != [], toasts
    assert all(error in t for t in toasts if t.startswith("Analysis error")), toasts
    assert not any("has finished" in t or t.startswith("Analysis Complete")
                   for t in toasts), toasts
    record = json.loads((Path(server.config["results_output_directory"])
                         / ".nanometa.run.json").read_text())
    assert record["final_status"] == "error"
    assert external_requests == []


# --------------------------------------------------------------------------- #
# A populated folder: Continue and Archive
# --------------------------------------------------------------------------- #

def test_the_keyboard_focus_stays_on_the_run_control(run_control_server, page):
    """The control waits while its request is unanswered, and a browser takes
    the focus from a control that is disabled: a keyboard user was left at the
    top of the page after Start, after Stop and after Escape in either dialog
    (operator review of 2026-12-24)."""
    server = run_control_server()
    expect = _expect()
    _open(page, server)
    button = _button(page)
    button.focus()
    page.keyboard.press("Enter")
    expect(button).to_have_text(RUNNING["controls"]["stop"]["label"])
    expect(button).to_be_focused()

    page.keyboard.press("Enter")
    dialog = page.get_by_role("dialog", name="Stop Analysis?")
    expect(dialog).to_be_visible()
    page.keyboard.press("Escape")
    expect(dialog).to_have_count(0)
    expect(button).to_be_focused()

    page.keyboard.press("Enter")
    dialog.get_by_role("button", name="Stop Analysis").focus()
    page.keyboard.press("Enter")
    expect(button).to_have_text("Start Analysis")
    expect(button).to_be_enabled()
    expect(button).to_be_focused()

    page.keyboard.press("Enter")                    # the folder holds the run
    dialog = _collision(page)
    page.keyboard.press("Escape")
    expect(dialog).to_have_count(0)
    expect(button).to_be_focused()


def test_continue_at_a_populated_folder(run_control_server, page, external_requests):
    from nanometa_live.core.workflow.transition_outcomes import RESUME_FELL_BACK
    server = run_control_server()
    results = Path(server.config["results_output_directory"])
    _open(page, server)
    _run(page, server)
    _complete(page, server)

    _button(page).click()
    dialog = _collision(page)
    _expect()(dialog).to_contain_text("pipeline_info/")
    dialog.get_by_role("button", name="Continue (resume)").click()
    _expect()(dialog).to_be_hidden()
    job = _done_job(server, "start")
    assert job["state"] == "done", job
    _expect()(_polite(page)).to_contain_text(job["outcome_text"])
    _expect()(_button(page)).to_have_text(RUNNING["controls"]["stop"]["label"])

    assert server.workflow.starts == [{"profile": "conda", "resume": False},
                                      {"profile": "conda", "resume": True}]
    assert RESUME_FELL_BACK not in job["outcome_text"]   # a work directory existed
    assert _archives(results) == []
    trace = (results / "pipeline_info" / TRACE_NAME).read_text().splitlines()
    assert trace == ["run 1 resume=False", "run 2 resume=True"]
    assert external_requests == []


def test_archive_at_a_populated_folder(run_control_server, page, external_requests):
    from nanometa_live.api.run_control import ARCHIVE_NOTE
    server = run_control_server()
    results = Path(server.config["results_output_directory"])
    _open(page, server)
    _run(page, server)
    _complete(page, server)

    _button(page).click()
    dialog = _collision(page)
    dialog.get_by_role("button", name="Move existing & start fresh").click()
    _expect()(dialog).to_be_hidden()
    job = _done_job(server, "start")
    assert job["state"] == "done", job
    archive_note = ARCHIVE_NOTE.strip()
    _expect()(_polite(page)).to_contain_text(archive_note)
    _expect()(_button(page)).to_have_text(RUNNING["controls"]["stop"]["label"])

    archives = _archives(results)
    assert len(archives) == 1, archives
    assert f"{ARCHIVE_NOTE.lstrip()}{archives[0]}" in job["outcome_text"]
    assert (archives[0] / "pipeline_info" / TRACE_NAME).read_text() == "run 1 resume=False\n"
    assert (results / "pipeline_info" / TRACE_NAME).read_text() == "run 2 resume=False\n"
    assert server.workflow.starts[-1] == {"profile": "conda", "resume": False}
    # Two decisions in flight archiving twice is pinned in
    # tests/test_api_run_control.py::test_two_starts_at_once_launch_one_run.
    time.sleep(1.0)
    assert _archives(results) == archives               # archived once
    assert [j["kind"] for j in server.get_json("/api/v1/jobs")["jobs"]] == ["start", "start"]
    assert external_requests == []


# --------------------------------------------------------------------------- #
# A refusal
# --------------------------------------------------------------------------- #

def test_start_is_refused_when_not_ready_with_pythons_sentence(run_control_server, page,
                                                              external_requests):
    from nanometa_live.app.utils.start_gate import readiness_blocks_start, refusal_message
    from nanometa_live.viewmodels import run_control as rc

    from .fake_workflow import FAILING
    server = run_control_server(checker=FailingChecker)
    sentence = refusal_message(readiness_blocks_start(FAILING))
    wait_until(lambda: server.get_json("/api/v1/run/status")["controls"]["start"]["reason"]
               == sentence, 20, "the failing checklist to be held")

    # The control is disabled with Python's sentence as its reason.
    page.goto(server + "/v2/")
    button = _button(page)
    _expect()(button).to_be_disabled()
    described = page.evaluate(
        "(b) => document.getElementById(b.getAttribute('aria-describedby')).textContent",
        button.element_handle())
    assert described == sentence

    # A press that reaches the server anyway (a run status that offered
    # Start) is refused by the server with the same sentence.
    _serve(page, "/run/status", _fixture("run_status.standby"))
    page.goto(server + "/v2/")
    _expect()(button).to_be_enabled()
    with page.expect_response(lambda r: r.url.endswith("/api/v1/run/start")) as answer:
        button.click()
    assert answer.value.status == 409
    refusal = answer.value.json()["refusal"]
    assert refusal["code"] == "not_ready"
    assert (refusal["title"], refusal["message"]) == (rc.NOT_READY_TITLE, sentence)
    alert = _alert(page)
    _expect()(alert).to_contain_text(rc.NOT_READY_TITLE)
    _expect()(alert).to_contain_text(" ".join(sentence.split()))
    assert server.workflow.starts == []
    assert not Path(server.config["results_output_directory"]).exists()
    assert external_requests == []


# --------------------------------------------------------------------------- #
# A restart, and another origin
# --------------------------------------------------------------------------- #

def _second_process(port: int, root: Path):
    """The server restarted: another process on the same port, with a run."""
    config = run_control_config(root)
    config_file = root / "config.json"
    config_file.write_text(json.dumps(config))
    env = dict(os.environ, NANOMETA_DATA_DIR=str(root / "nmdata"),
               PYTHONPATH=str(REPO))
    log = open(root / "server.log", "w")
    proc = subprocess.Popen(
        [sys.executable, "-m", "tests.e2e.fake_workflow", "--port", str(port),
         "--config", str(config_file)],
        cwd=str(REPO), env=env, stdout=log, stderr=subprocess.STDOUT)
    return proc, log


def _status_at(base: str):
    try:
        with urlopen(base + "/api/v1/run/status", timeout=5) as response:
            return json.loads(response.read())
    except OSError:
        return None


def test_a_write_after_a_restart_offers_reload(run_control_server, page, tmp_path):
    from nanometa_live.api.jobs import UNKNOWN_JOB
    from nanometa_live.api.run_control import START_PROGRESS
    from nanometa_live.api.write_guard import RESTART_SENTENCE

    first = run_control_server()
    _open(page, first)
    first.workflow.hold_start()
    _button(page).click()
    _expect()(_polite(page)).to_contain_text(START_PROGRESS)

    # The server stops; another process takes its port, with a run active.
    port = int(first.rsplit(":", 1)[1])
    first.stop()
    first._socket.close()
    root = tmp_path / "second"
    root.mkdir()
    proc, log = _second_process(port, root)
    try:
        base = str(first)
        wait_until(lambda: (_status_at(base) or {}).get("controls", {}).get("stop", {})
                   .get("available"), 90, "the second server process with its run")

        # The job the page followed is not known to the new process.
        _expect()(_polite(page)).to_contain_text(UNKNOWN_JOB, timeout=60_000)
        _expect()(_polite(page)).not_to_contain_text(START_PROGRESS)

        # Its Stop carries the earlier process's token: refused, and Reload offered.
        _expect()(_button(page)).to_have_text(RUNNING["controls"]["stop"]["label"],
                                              timeout=60_000)
        _expect()(_button(page)).to_be_enabled(timeout=60_000)
        _button(page).click()
        dialog = page.get_by_role("dialog", name="Stop Analysis?")
        with page.expect_response(lambda r: r.url.endswith("/api/v1/run/stop")) as answer:
            dialog.get_by_role("button", name="Stop Analysis").click()
        assert answer.value.status == 403
        alert = _alert(page)
        _expect()(alert).to_contain_text(RESTART_SENTENCE)
        assert _status_at(base)["controls"]["stop"]["available"] is True   # still running

        # After the reload the Stop works.
        with page.expect_navigation():
            alert.get_by_role("button", name="Reload").click()
        _expect()(_button(page)).to_have_text(RUNNING["controls"]["stop"]["label"])
        _expect()(_button(page)).to_be_enabled()
        _button(page).click()
        dialog = page.get_by_role("dialog", name="Stop Analysis?")
        with page.expect_response(lambda r: r.url.endswith("/api/v1/run/stop")) as answer:
            dialog.get_by_role("button", name="Stop Analysis").click()
        assert answer.value.status == 202, answer.value.text()
        _expect()(_badge(page)).to_have_text(STOPPED["run"]["run_state"])
        assert _status_at(base)["header"]["text"] == STOPPED["header"]["text"]
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=20)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=10)
        log.close()


_ATTACK = """<!doctype html><html><head><title>Another origin</title></head><body>
<form id="form" method="POST" action="%(target)s" enctype="text/plain">
<input name="a" value="b"></form>
<iframe sandbox="allow-scripts" srcdoc="<script>fetch('%(target)s', {method: 'POST',
 mode: 'no-cors', credentials: 'include', body: 'x'})</script>"></iframe>
<script>
window.attack = () => fetch('%(target)s', {method: 'POST', mode: 'no-cors',
  credentials: 'include', headers: {'Content-Type': 'text/plain'}, body: 'x'});
</script></body></html>"""


def _wait_in(page, predicate, timeout_s: float, what: str) -> None:
    """``wait_until`` that lets Playwright deliver the page's events between
    checks (the sync API dispatches them only inside its own calls)."""
    deadline = time.monotonic() + timeout_s
    while not predicate():
        if time.monotonic() > deadline:
            raise AssertionError(f"timed out after {timeout_s} s waiting for {what}")
        page.wait_for_timeout(50)


def _other_origin(html: str):
    body = html.encode("utf-8")

    class Page(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Page)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


def test_a_cross_origin_page_cannot_stop_the_run(run_control_server, context, page,
                                                 monkeypatch):
    from nanometa_live.api.write_guard import CROSS_ORIGIN_SENTENCE, WriteGuard, cookie_name

    server = run_control_server()
    _open(page, server)
    _run(page, server)

    # What the write guard received and decided, recorded in the server.
    decided = []
    check = WriteGuard.check

    def recording(guard, request):
        answer = check(guard, request)
        if request.url.path == "/api/v1/run/stop":
            decided.append((request.headers.get("origin"),
                            cookie_name(guard.port) in request.cookies, answer))
        return answer
    monkeypatch.setattr(WriteGuard, "check", recording)

    target = server + "/api/v1/run/stop"
    httpd = _other_origin(_ATTACK % {"target": target})
    other_origin = f"http://127.0.0.1:{httpd.server_port}"
    other = context.new_page()
    statuses = []
    other.on("response", lambda r: statuses.append(r.status) if r.url == target else None)
    try:
        # A sandboxed frame (Origin: null), a fetch with credentials, a form post.
        other.goto(other_origin + "/attack.html")
        _wait_in(other, lambda: len(statuses) >= 1, 15, "the sandboxed frame's request")
        other.evaluate("window.attack()")
        _wait_in(other, lambda: len(statuses) >= 2, 15, "the page's fetch")
        with other.expect_navigation():
            other.evaluate("document.getElementById('form').submit()")
        _wait_in(other, lambda: len(statuses) >= 3, 15, "the form's post")
        _expect()(other.locator("body")).to_contain_text(CROSS_ORIGIN_SENTENCE)
    finally:
        other.close()
        httpd.shutdown()
        httpd.server_close()

    assert statuses == [403, 403, 403]
    assert sorted(origin for origin, _cookie, _answer in decided) == sorted(
        ["null", other_origin, other_origin]), decided
    assert {answer for _origin, _cookie, answer in decided} == {CROSS_ORIGIN_SENTENCE}
    # The other port is the same site, so the page's write cookie went with
    # the fetch and the form: the Origin check refused them on its own.
    assert [cookie for origin, cookie, _answer in decided if origin == other_origin] == [True, True]
    assert server.workflow.stops == 0
    assert server.backend.get_status()["running"] is True
    _expect()(_button(page)).to_have_text(RUNNING["controls"]["stop"]["label"])


# --------------------------------------------------------------------------- #
# The dialogs with the server's own answers, in both schemes
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_the_dialogs_with_the_servers_answers_pass_axe(run_control_server, browser,
                                                       run_axe, scheme):
    server = run_control_server()
    _start_available(server)
    context = new_context(browser, scheme)
    outside: list = []
    found = {}
    try:
        page = context.new_page()
        page.on("request", _outside(server.origin, outside))
        _open(page, server)
        _run(page, server)

        _button(page).click()
        stop = page.get_by_role("dialog", name="Stop Analysis?")
        _expect()(stop).to_be_visible()
        _opened(page)
        found["stop"] = run_axe(page)
        stop.get_by_role("button", name="Stop Analysis").click()
        _expect()(_badge(page)).to_have_text(STOPPED["run"]["run_state"])
        _expect()(_button(page)).to_be_enabled()

        _button(page).click()
        dialog = _collision(page)
        _expect()(dialog.get_by_role("button", name="Continue (resume)")).to_be_visible()
        _opened(page)
        found["collision"] = run_axe(page)
        dialog.get_by_role("button", name="Cancel").click()
        _expect()(dialog).to_be_hidden()
        _expect()(_polite(page)).to_contain_text(RUN_CANCELLED)
        found["notice"] = run_axe(page)
    finally:
        context.close()
    assert {name: _serious(v) for name, v in found.items()} == {
        "stop": [], "collision": [], "notice": []}
    assert outside == []
