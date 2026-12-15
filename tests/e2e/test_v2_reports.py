"""The Reports page at /v2/reports and the pipeline report files it serves,
against a live server, in headless Chromium; the accessibility and offline
checks for /v2/, /v2/reports and the open Pathogen Report; and the embedded
MultiQC frame of the Dash Reports tab (the application's Dash interface at
"/").

A pipeline report is HTML the pipeline (or a tool it ran) wrote, and the
application serves it as it is. The probe report below is written into the
results tree in the place of the MultiQC report and of a Nextflow execution
report: it loads a script, a style sheet and an image from the internet,
calls the API (with and without credentials) and an external host, reads the
page that embeds it and its own storage, and writes what happened into its
own text. Served with the report policy (``sandbox allow-scripts`` and
``default-src 'self' ...``) it runs in a unique origin: its inline script
runs, nothing leaves the server's origin, and the API answers it nothing
it can read and receives no cookie from it.
"""

import json
import re

import pytest

from .conftest import _same_origin, browser_name, new_context

pytestmark = pytest.mark.e2e

EXPECT_TIMEOUT_MS = 20_000
BANNER = ".nm-dashboard section.nm-verdict"
DIALOG = "[role=dialog].nm-report-print"
PROBE_PATH = "/api/v1/verdict"
# SameSite=Strict, as the application's own write cookie is set. Without the
# attribute Firefox stores a cookie as SameSite=None and, as the cookie rules
# say, sends it with a credentialed request from the report's unique origin;
# Chromium stores it as Lax and withholds it. No cookie the application sets
# is SameSite=None.
COOKIE = {"name": "nm_probe", "value": "session-token", "sameSite": "Strict"}

PROBE_REPORT = """<!doctype html>
<html><head><meta charset="utf-8"><title>Probe report</title>
<script src="https://cdn.example.invalid/report.js"></script>
<link rel="stylesheet" href="https://fonts.example.invalid/report.css">
</head><body>
<h1>Probe report</h1>
<p id="probe">the report's script did not run</p>
<img src="https://img.example.invalid/chart.png" alt="chart">
<script>
(async () => {
  const out = {origin: String(self.origin)}
  try {
    out.parent = window.parent === window ? 'top' : 'read ' + window.parent.document.title
  } catch (e) { out.parent = 'blocked' }
  for (const [name, init] of [['api', {}], ['api_credentials', {credentials: 'include'}]]) {
    try {
      const r = await fetch('%(probe)s?from=' + name, init)
      out[name] = 'read ' + r.status + ' ' + (await r.text()).slice(0, 40)
    } catch (e) { out[name] = 'refused' }
  }
  try { await fetch('https://api.example.invalid/collect'); out.external = 'sent' }
  catch (e) { out.external = 'refused' }
  try { localStorage.setItem('nm-probe', '1'); out.storage = 'allowed' }
  catch (e) { out.storage = 'blocked' }
  document.getElementById('probe').textContent = JSON.stringify(out)
})()
</script>
</body></html>
""" % {"probe": PROBE_PATH}


def _expect():
    from playwright.sync_api import expect
    expect.set_options(timeout=EXPECT_TIMEOUT_MS)
    return expect


@pytest.fixture
def reports_dataset(dataset_with_detection):
    """The eight-barcode detection tree with the probe as MultiQC and Nextflow report."""
    results = dataset_with_detection.results_dir
    (results / "multiqc").mkdir(exist_ok=True)
    (results / "multiqc" / "multiqc_report.html").write_text(PROBE_REPORT)
    (results / "pipeline_info").mkdir(exist_ok=True)
    (results / "pipeline_info" / "execution_report_2026-11-29.html").write_text(PROBE_REPORT)
    return dataset_with_detection


class ExternalWatch:
    """Requests for any origin other than the server's, and what became of them.

    Chromium reports a request that the content security policy refused
    before it was sent as a request that failed with "csp"; it never reaches
    the network, which the route below confirms (a request that reached the
    network would pass through it and be aborted there). A report page's
    references to the internet are therefore expected among ``attempted``,
    each refused by the policy, and ``sent`` must stay empty.

    Firefox does the same. WebKit hands a report's references to the route
    before its policy refuses them, so there a request a report page made is
    kept in ``unproven`` and not counted as sent; that nothing of a report
    reaches another server is shown in every engine by
    ``test_no_report_request_reaches_another_server``, against a real one.
    """

    def __init__(self, context, page, origin: str):
        self.attempted, self.failures, self.sent, self.unproven = [], {}, [], []
        self.policy_first = browser_name() != "webkit"
        outside = lambda url: not _same_origin(url, {origin})  # noqa: E731
        page.on("request", lambda r: self.attempted.append(r.url) if outside(r.url) else None)
        page.on("requestfailed", lambda r: self.failures.__setitem__(r.url, r.failure)
                if outside(r.url) else None)

        def stop(route):
            request = route.request
            if not self.policy_first and _from_a_report(request):
                self.unproven.append(request.url)
            else:
                self.sent.append(request.url)
            route.abort()
        context.route(lambda url: outside(url), stop)

    def assert_none_sent(self, page) -> None:
        page.wait_for_timeout(500)          # the last failures are reported
        print(f"external requests refused by the policy: {sorted(set(self.attempted))}; "
              f"reached the network: {self.sent}; seen by the route before the "
              f"policy (WebKit): {sorted(set(self.unproven))}")
        assert self.sent == [], self.sent
        if self.policy_first:
            assert {u: self.failures.get(u) for u in self.attempted} == {
                u: "csp" for u in self.attempted}


def _from_a_report(request) -> bool:
    """Made by a page served from a report file (its own tab or the frame)."""
    try:
        return "/api/v1/reports/files/" in request.frame.url
    except Exception:       # a request of no frame (a worker): not a report's
        return False


def _probe_requests(page) -> list:
    """Every request the probe's fetches made, with all its headers."""
    found = []
    page.on("request", lambda r: found.append(r) if "from=api" in r.url else None)
    return found


def _report_url(server, key: str) -> str:
    view = server.get_json("/api/v1/reports")["view"]
    report = next(r for r in view["pipeline_reports"] if r["key"] == key)
    assert report["url"], report
    return report["url"]


def _assert_probe_refused(outcome: dict, requests: list) -> None:
    assert outcome["origin"] == "null", outcome
    assert outcome["api"] == "refused", outcome
    assert outcome["api_credentials"] == "refused", outcome
    assert outcome["external"] == "refused", outcome
    # Both API fetches were sent: the policy's default-src 'self' lets them
    # reach the server, where the answer is refused to the page by CORS (a
    # fetch the policy blocked would fail with "csp" and never be sent). Each
    # came from the unique origin and carried no cookie.
    sent = sorted(r.url.split("from=")[1] for r in requests)
    # WebKit refuses both fetches of the embedded report before sending them
    # (it reads 'self' of a unique origin as matching nothing), the stricter
    # reading; it sends those of a report opened in its own tab.
    allowed = [["api", "api_credentials"], []] if browser_name() == "webkit" else [
        ["api", "api_credentials"]]
    assert sent in allowed, [r.url for r in requests]
    for r in requests:
        assert r.failure != "csp", (r.url, r.failure)
        headers = r.all_headers()
        assert "cookie" not in headers, headers
        assert headers.get("origin") == "null", headers


def test_report_page_makes_no_external_request(live_server, context, reports_dataset):
    server = live_server(reports_dataset)
    context.add_cookies([{**COOKIE, "url": server.origin}])
    page = context.new_page()
    watch = ExternalWatch(context, page, server.origin)
    requests = _probe_requests(page)
    for key in ("multiqc", "exec_report"):
        url = _report_url(server, key)
        requests.clear()        # this report's fetches only
        response = page.goto(server + url)
        assert response is not None and response.status == 200
        assert response.headers["content-security-policy"].startswith("sandbox allow-scripts;")
        assert response.headers["x-content-type-options"] == "nosniff"
        probe = page.locator("#probe")
        _expect()(probe).to_have_text(re.compile(r"^\{"))
        outcome = json.loads(probe.inner_text())
        print(f"\n{key} opened in a tab: {outcome}; probe requests "
              f"{[(r.url.split('?')[1], r.all_headers().get('origin'), 'cookie' in r.all_headers()) for r in requests]}")
        assert outcome["parent"] == "top", outcome
        assert outcome["storage"] == "blocked", outcome
        _assert_probe_refused(outcome, requests)
    # The cookie is still set for the server's origin, so its absence from the
    # probe's requests above is the browser withholding it from the unique
    # origin, not a cookie that was never there. (This assertion only shows
    # the precondition; the meaningful part is that browser property.)
    assert any(c["name"] == COOKIE["name"] for c in context.cookies(server.origin))
    # The report's script, style sheet and image were refused before they were
    # sent. Only Chromium reports a request its policy refused in a page of
    # its own; Firefox and WebKit report none, and that none reaches another
    # server is shown by test_no_report_request_reaches_another_server.
    if browser_name() == "chromium":
        assert {u.split("/")[2] for u in watch.attempted} >= {
            "cdn.example.invalid", "fonts.example.invalid", "img.example.invalid"}, watch.attempted
    watch.assert_none_sent(page)


def test_multiqc_embed_loads_sandboxed(live_server, context, reports_dataset):
    server = live_server(reports_dataset)
    context.add_cookies([{**COOKIE, "url": server.origin}])
    page = context.new_page()
    watch = ExternalWatch(context, page, server.origin)
    requests = _probe_requests(page)
    page.goto(server + "/v2/reports")
    expect = _expect()
    url = _report_url(server, "multiqc")
    frame = page.locator("iframe.nm-rep-frame")
    expect(frame).to_have_count(1)
    assert frame.get_attribute("sandbox") == "allow-scripts"
    assert frame.get_attribute("src") == url
    probe = page.frame_locator("iframe.nm-rep-frame").locator("#probe")
    expect(probe).to_have_text(re.compile(r"^\{"))
    outcome = json.loads(probe.inner_text())
    print(f"\nembedded MultiQC: {outcome}")
    # Its script runs (the probe wrote its outcome), in a unique origin that
    # cannot read the page that embeds it.
    assert outcome["parent"] == "blocked", outcome
    assert outcome["storage"] == "blocked", outcome
    _assert_probe_refused(outcome, requests)
    # The link beside the title opens the same report in a new tab.
    link = page.locator("section.nm-rep-card", has=frame).locator("a.nm-rep-open")
    assert link.get_attribute("href") == url
    assert link.get_attribute("target") == "_blank"
    watch.assert_none_sent(page)


class _OutsideServer:
    """A second server on this machine, at another origin, that counts what reaches it."""

    def __init__(self):
        import http.server
        import socket
        import threading
        hits = self.hits = []

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                hits.append(self.path)
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b"x")
            do_POST = do_GET

            def log_message(self, *_args):
                pass

        sock = socket.socket()
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        sock.close()
        self._server = http.server.ThreadingHTTPServer(("127.0.0.1", port), Handler)
        threading.Thread(target=self._server.serve_forever, daemon=True).start()
        # localhost, not 127.0.0.1: another origin by host as well as by port.
        self.origin = f"http://localhost:{port}"

    def close(self):
        self._server.shutdown()
        self._server.server_close()


@pytest.mark.parametrize("opened", ["tab", "embedded"])
def test_no_report_request_reaches_another_server(live_server, context, reports_dataset, opened):
    """A report's script, style sheet, image and fetch for another origin
    never arrive there, in whichever engine runs the test: counted by a real
    server, not by the browser's account of its own requests, which differs
    between engines (WebKit hands a request to Playwright's route before its
    policy refuses it)."""
    outside = _OutsideServer()
    try:
        report = (
            "<!doctype html><html><head><meta charset='utf-8'>"
            f"<script src='{outside.origin}/script.js'></script>"
            f"<link rel='stylesheet' href='{outside.origin}/style.css'></head><body>"
            "<p id='probe'>the report's script did not run</p>"
            f"<img src='{outside.origin}/image.png' alt=''><script>"
            f"fetch('{outside.origin}/fetch').then(() => 'sent', () => 'refused')"
            ".then((v) => { document.getElementById('probe').textContent = '{' + v })"
            "</script></body></html>")
        (reports_dataset.results_dir / "multiqc" / "multiqc_report.html").write_text(report)
        server = live_server(reports_dataset)
        page = context.new_page()
        if opened == "tab":
            page.goto(server + _report_url(server, "multiqc"))
            probe = page.locator("#probe")
        else:
            page.goto(server + "/v2/reports")
            probe = page.frame_locator("iframe.nm-rep-frame").locator("#probe")
        _expect()(probe).to_have_text("{refused")
        page.wait_for_timeout(1_000)        # a late image or style sheet would arrive
        print(f"\n{browser_name()}, report in a {opened}: requests that reached "
              f"another server: {outside.hits}")
        assert outside.hits == []
    finally:
        outside.close()


def _describe(violations) -> str:
    return json.dumps([[v["id"], v["impact"], [n["target"] for n in v["nodes"][:3]]] for v in violations])


@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_axe_and_no_external_requests_in_both_schemes(live_server, browser, run_axe, scheme,
                                                      reports_dataset):
    """/v2/, the open Pathogen Report and /v2/reports: no request leaves the origin, axe finds nothing."""
    server = live_server(reports_dataset)
    context = new_context(browser, scheme)
    found = {}
    try:
        page = context.new_page()
        watch = ExternalWatch(context, page, server.origin)
        expect = _expect()
        page.goto(server + "/v2/")
        verdict = server.get_json("/api/v1/verdict")["verdict"]
        expect(page.locator(f"{BANNER} h2.nm-verdict-title")).to_have_text(verdict["title"])
        expect(page.locator(".nm-dashboard .nm-st-table tbody tr").first).to_be_visible()
        page.evaluate("document.fonts.ready.then(() => true)")
        assert page.evaluate(
            "document.documentElement.getAttribute('data-mantine-color-scheme')") == scheme
        found["dashboard"] = run_axe(page)
        assert watch.attempted == [], watch.attempted
        page.locator(".nm-dashboard li.nm-card .nm-card-report").first.click()
        expect(page.locator(f"{DIALOG} .nm-report-name")).to_be_visible()
        page.wait_for_timeout(300)          # the dialog's opening transition
        found["dialog"] = run_axe(page)
        assert watch.attempted == [], watch.attempted
        page.get_by_role("button", name="Close").click()
        expect(page.locator(DIALOG)).to_have_count(0)
        page.get_by_role("navigation", name="Pages").get_by_role("link", name="Reports").click()
        expect(page.locator("iframe.nm-rep-frame")).to_have_count(1)
        expect(page.frame_locator("iframe.nm-rep-frame").locator("#probe")).to_have_text(re.compile(r"^\{"))
        found["reports"] = run_axe(page)
        # The interface asks for nothing outside the origin; the embedded
        # report's own references are refused by its policy and never sent.
        watch.assert_none_sent(page)
    finally:
        context.close()
    for name, violations in found.items():
        print(f"\naxe {name} {scheme}: " + (
            ", ".join(f"{v['id']} ({v['impact']}, {len(v['nodes'])} nodes)" for v in violations)
            or "no violations"))
    assert found == {"dashboard": [], "dialog": [], "reports": []}, "\n".join(
        f"{name}: {_describe(v)}" for name, v in found.items() if v)


def test_multiqc_frame_follows_its_file_not_the_results(live_server, context, reports_dataset):
    """Re-review of plan 3b, I1: a change of the watched results refetches
    the page but neither replaces the frame nor downloads the report again;
    a rewrite of the report itself (which moves no epoch: multiqc/ is not
    watched) is loaded when the page next refetches, here on the run.status
    of the run's end, which is when nanometanf writes MultiQC."""
    import os
    import time
    from .test_v2_dashboard import wait_until
    server = live_server(reports_dataset, running=True)
    page = context.new_page()
    seen = {"reports": 0, "multiqc": 0}

    def count(r):
        path = re.sub(r"^https?://[^/]+", "", r.url).split("?")[0]
        if path == "/api/v1/reports":
            seen["reports"] += 1
        elif path == "/api/v1/reports/files/multiqc":
            seen["multiqc"] += 1
    page.on("request", count)
    page.goto(server + "/v2/reports")
    expect = _expect()
    probe = page.frame_locator("iframe.nm-rep-frame").locator("#probe")
    expect(probe).to_have_text(re.compile(r"^\{"))
    page.wait_for_timeout(2000)            # the first events' refetches are over
    page.evaluate("document.querySelector('iframe.nm-rep-frame').dataset.mark = 'first'")
    assert seen["multiqc"] == 1, seen
    epoch = server.get_json("/api/v1/reports")["epoch"]

    # A new report in a watched folder: a new epoch, a refetch, the same frame.
    # (The request handler runs only inside a Playwright call, so the refetch
    # is awaited with expect_request rather than by polling the counter.)
    results = reports_dataset.results_dir
    report = next((results / "kraken2").glob("*.kraken2.report.txt"))
    then = time.time() - 60
    with page.expect_request(lambda r: r.url.endswith("/api/v1/reports"), timeout=20_000):
        os.utime(report, (then, then))
        server.hub.wake()
    wait_until(lambda: server.get_json("/api/v1/reports")["epoch"] != epoch, 20, "a new epoch")
    page.wait_for_timeout(1000)
    assert page.evaluate("document.querySelector('iframe.nm-rep-frame').dataset.mark") == "first"
    assert seen["multiqc"] == 1, seen

    # MultiQC rewrites its report, then the run ends.
    page_report = results / "multiqc" / "multiqc_report.html"
    page_report.write_text(PROBE_REPORT.replace("<h1>Probe report</h1>", "<h1>Final report</h1>"))
    os.utime(page_report, (then + 30, then + 30))
    server.backend.status = {"running": False, "completed": True}
    server.hub.wake()
    final = page.frame_locator("iframe.nm-rep-frame").locator("h1")
    expect(final).to_have_text("Final report")
    assert page.evaluate("document.querySelector('iframe.nm-rep-frame').dataset.mark ?? null") is None
    assert seen["multiqc"] == 2, seen


# --------------------------------------------------------------------------- #
# The Dash Reports tab (the current interface at "/")
# --------------------------------------------------------------------------- #

DASH_FRAME = "#reports-content iframe"
_V = re.compile(r"[?&]v=([^&\"]+)")
_CHANGED = re.compile(r'"changedPropIds":\[([^\]]*)\]')


def _is_reports_call(request) -> bool:
    """A Dash callback request whose outputs name the Reports tab's content."""
    return (request.url.endswith("/_dash-update-component")
            and "reports-content" in (request.post_data or ""))


def _is_reports_render(response) -> bool:
    """A render of the Reports tab: an answered call (a skipped render answers 204)."""
    return _is_reports_call(response.request) and response.status == 200


def _changed_by_a_render(page, server, report, until, what: str, at: float) -> int:
    """Move ``report``'s mtime (a change of the watched results) until
    ``until()`` holds; the number of changes it took (at most three).

    One change usually suffices. More are needed when the render it caused
    was discarded by the browser: dash-renderer drops the result of a
    callback that is called again while it executes (an interval tick
    landing in that window), and the newer call, fired by the interval
    alone, finds the fingerprint marked rendered by the dropped one and
    answers 204, so the tab stays as it was until the fingerprint next
    changes (see the task 11 report of plan 3c)."""
    import os
    from .test_v2_dashboard import wait_until
    for attempt in range(1, 4):
        with page.expect_response(_is_reports_render, timeout=30_000):
            os.utime(report, (at + attempt, at + attempt))
            server.hub.wake()
        try:
            wait_until(until, 8, what)
            return attempt
        except AssertionError:
            continue
    raise AssertionError(f"three results changes did not lead to {what}")


def test_dash_multiqc_frame_follows_its_file_not_the_results(live_server, context, reports_dataset):
    """The Dash Reports tab keeps the embedded MultiQC frame, the same element
    with the same src and without loading the report again, across a render
    for a results change that leaves multiqc/ alone (a render that changes
    the pipeline reports card above it, so it is seen to have been applied);
    after the report file is rewritten, the next render changes the src (the
    file's content stamp, ``v=``) and the frame loads the new report. Plan
    3b's design (CLAUDE.md, "The embedded MultiQC frame is identified by its
    file, never by the epoch"), observed in Chromium. multiqc/ is not a
    watched folder, so in Dash the rewrite is picked up by the next render
    the tab makes for another reason; here a change of the results."""
    import os
    import time
    from urllib.parse import urlsplit
    from .test_v2_dashboard import wait_until
    server = live_server(reports_dataset, running=True, full_dash=True)
    page = context.new_page()
    loads, calls = [], []
    page.on("request", lambda r: loads.append(r.url) if urlsplit(r.url).path == "/reports/multiqc" else None)
    # What each call of the tab's render was fired by and what it answered:
    # printed, so that a failure shows the sequence of renders.
    page.on("request", lambda r: calls.append((round(time.time(), 2), "sent", _CHANGED.findall(
        r.post_data or "")[:1])) if _is_reports_call(r) else None)
    page.on("response", lambda r: calls.append((round(time.time(), 2), r.status, _V.findall(
        r.text())[:1] if r.status == 200 else [])) if _is_reports_call(r.request) else None)
    page.goto(server + "/")
    expect = _expect()
    try:
        # A first visit opens the welcome dialog over the tabs; its button closes it.
        page.locator("#close-welcome-modal").click()
        expect(page.locator("#welcome-modal")).to_have_count(0)
        page.wait_for_timeout(2000)            # the page's start-up callbacks are over
        page.locator(".tab-reports").click()
        frame = page.locator(DASH_FRAME)
        results = reports_dataset.results_dir
        report = next((results / "kraken2").glob("*.kraken2.report.txt"))
        then = time.time() - 60
        try:
            wait_until(lambda: frame.count() == 1, 8, "the Reports tab's first render")
            opening_changes = 0
        except AssertionError:
            # The tab switch's render was discarded (see _changed_by_a_render).
            opening_changes = _changed_by_a_render(page, server, report, lambda: frame.count() == 1,
                                                   "the Reports tab's first render", then - 20)
        print(f"\nDash Reports tab opened; results changes needed for its first render: {opening_changes}")
        probe = page.frame_locator(DASH_FRAME).locator("#probe")
        expect(probe).to_have_text(re.compile(r"^\{"))
        page.wait_for_timeout(2000)            # the first ticks' renders are over
        first_src = frame.get_attribute("src")
        stamp = _V.findall(first_src)
        page.evaluate(f"document.querySelector({json.dumps(DASH_FRAME)}).dataset.mark = 'first'")
        loaded = len(loads)
        assert loaded >= 1 and stamp, (loads, first_src)
        mark = lambda: page.evaluate(  # noqa: E731
            f"document.querySelector({json.dumps(DASH_FRAME)})?.dataset.mark ?? null")
        timeline = page.locator("#reports-content a[href^='/reports/exec_timeline']")
        assert timeline.count() == 0

        # A results change, with a new execution timeline beside it: the tab
        # renders again and lists the timeline; the frame stays.
        (results / "pipeline_info" / "execution_timeline_2026-11-30.html").write_text(
            "<!doctype html><title>timeline</title>")
        first_changes = _changed_by_a_render(page, server, report, lambda: timeline.count() == 1,
                                             "the timeline in the pipeline reports card", then)
        page.wait_for_timeout(500)
        same, after_src, again = mark(), frame.get_attribute("src"), len(loads) - loaded
        print(f"Dash MultiQC frame after a render for a results change ({first_changes} change(s)): "
              f"the same element {same == 'first'}, src unchanged {after_src == first_src}, "
              f"report loaded again {again} times")
        assert same == "first"
        assert after_src == first_src
        assert again == 0, loads

        # MultiQC rewrites its report; the next render names the new file.
        page_report = results / "multiqc" / "multiqc_report.html"
        page_report.write_text(PROBE_REPORT.replace("<h1>Probe report</h1>", "<h1>Final report</h1>"))
        os.utime(page_report, (then + 30, then + 30))
        second_changes = _changed_by_a_render(page, server, report,
                                              lambda: frame.get_attribute("src") != first_src,
                                              "the frame's src to change", then + 10)
        new_src = frame.get_attribute("src")
        expect(page.frame_locator(DASH_FRAME).locator("h1")).to_have_text("Final report")
        new_stamp = _V.findall(new_src)
        same = mark()
        print(f"Dash MultiQC frame after the report was rewritten ({second_changes} change(s)): "
              f"v {stamp[0]} -> {new_stamp[0]}, the same element {same == 'first'}, "
              f"report loaded again {len(loads) - loaded} times")
        # The element is kept and navigates to the new file (no remount).
        assert same == "first"
        assert new_stamp != stamp
        assert urlsplit(new_src).path == urlsplit(first_src).path == "/reports/multiqc"
        assert len(loads) == loaded + 1, loads
    finally:
        print(f"renders of the Reports tab (time, sent or status, fired by or v): {calls}")
