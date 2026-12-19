"""Export from /v2 alone, in a browser (plan 4c Task 7): the Phase 4 exit
criterion's "exported".

Every server here is a real ``BackendManager`` whose workflow manager is a
``FakeWorkflow`` (tests/e2e/fake_workflow.py) that also writes a results
tree when a run starts, as a pipeline run would (``ResultsWorkflow``); the
readiness gate is the real one over a fixed checklist. Tests that need no
run start with that tree already in the results folder. The report is
written by the real ``ReportGenerator`` in the server's own process, through
``POST /api/v1/exports`` and its job; every sentence the tests expect about
an export's outcome is Python's (``nanometa_live.api.exports``,
``nanometa_live.api.jobs``).

Downloads are received by Playwright (``accept_downloads``, the default of a
new context). The opened report and the Taxonomy file are loaded from
``file://`` with every other request recorded and aborted, so nothing leaves
the machine while the test checks that nothing tries to.
"""

import os
import re
import struct
import time
import zlib
from pathlib import Path
from typing import Dict, List

import pytest

from .conftest import (WATCHED_ENTRY, backdate, new_context, write_watchlist)
from .fake_workflow import FakeWorkflow, ReadyChecker, end_run, run_control_config
from .test_v2_dashboard import wait_until
from .test_v2_run_control import (
    STOPPED, _badge, _button, _open as _open_run_control, _run)
from .test_v2_run_control_shell import _opened, _outside, _serious

pytestmark = pytest.mark.e2e

EXPECT_TIMEOUT_MS = 15_000
SEED = 20261203

# The dialog's words: Dash's, reproduced in frontend/src/dashboard/words.ts
# (WORDS) and held to Dash by tests/test_frontend_words_match_dash.py, and
# the page's own (OWN_WORDS) where Dash has none.
EXPORT_RESULTS = "Export Results"
OUTPUT_DIRECTORY = "Output Directory"
INCLUDE_RAW = "Include raw data files (kraken2, fastp, validation)"
GENERATE = "Generate Report"
CANCEL = "Cancel"
BROWSE = "Browse"
DOWNLOAD_REPORT = "Download report.html"
EXPORT_NOTICES = "Export notices"
# The folder browser (frontend/src/components/folderWords.ts).
SELECT_DIRECTORY = "Select Directory"
SELECT = "Select"
# Export Plots on the QC page (frontend/src/qc/words.ts).
EXPORT_PLOTS = "Export Plots"
EXPORT_PLOTS_TITLE = "Export QC Plots"
EXPORT_BUTTON = "Export"
PLOTS_SAVED = "Handed to the browser to download:"
#: The least share of an exported QC image drawn darker than luma 100: the
#: title, axis labels and ticks of the light scheme. Measured on 2026-12-03
#: (see the phase note's final fix wave); a pale dark-scheme rendering
#: draws none.
DARK_SHARE_MIN = 0.002
# Taxonomy's Export link (frontend/src/taxonomy/words.ts).
TAXONOMY_EXPORT = "Export"

#: The QC files, in Dash's order (app/tabs/qc_tab.py, _write_plot_images).
QC_PLOT_NAMES = ("cumul_reads", "cumul_bp", "batch_reads", "batch_bp")
#: The PNG's width: 700 user units at 2 pixels per unit (plan 4c, D7).
QC_PNG_WIDTH = 1400

#: Files of the slow raw copy: under multiqc/, the last folder the raw copy
#: takes and one the hub does not watch, so the tree slows the copy and
#: nothing else. Measured on this machine (2026-12-03): 20,000 files of 2 kB
#: copy in about 3 s with the machine idle.
BULK_DIRS = 60
BULK_FILES_PER_DIR = 1_000


def _expect():
    from playwright.sync_api import expect
    expect.set_options(timeout=EXPECT_TIMEOUT_MS)
    return expect


def _load() -> float:
    return round(os.getloadavg()[0], 2)


# --------------------------------------------------------------------------- #
# The results tree and the server
# --------------------------------------------------------------------------- #

def write_results(results: Path, *, bulk: int = 0) -> None:
    """Three barcodes of ``generate_test_dataset`` (B. anthracis above its
    threshold in each), back-dated past the loaders' stability window; with
    ``bulk``, that many dirs of 1,000 small files under ``multiqc/bulk``."""
    import random

    from nanometa_live.core.testing.mock_data_generator import (
        MockDataScenario, generate_test_dataset)
    state = random.getstate()
    random.seed(SEED)
    try:
        generate_test_dataset(str(results), scenario=MockDataScenario.PATHOGEN_DETECTED,
                              num_samples=3)
    finally:
        random.setstate(state)
    payload = b"x" * 2048
    for d in range(bulk):
        folder = results / "multiqc" / "bulk" / f"d{d:02d}"
        folder.mkdir(parents=True, exist_ok=True)
        for i in range(BULK_FILES_PER_DIR):
            (folder / f"f{i:04d}.txt").write_bytes(payload)
    backdate(results)


class ResultsWorkflow(FakeWorkflow):
    """A ``FakeWorkflow`` whose start also writes a results tree into the
    run's results folder, as a pipeline run leaves one."""

    def start(self, profile=None, resume=False):
        ok, message = super().start(profile, resume)
        if ok and self._outdir:
            write_results(Path(self._outdir))
        return ok, message


@pytest.fixture
def export_server(live_server, tmp_path, monkeypatch):
    """``export_server(*, populated=False, bulk=0, **values) -> LiveServer``.

    4a's run-control server (``run_control_config``, a real
    ``BackendManager``, the real readiness gate over ``ReadyChecker``) with
    a ``ResultsWorkflow``. ``populated`` writes the results tree before the
    server starts (no run needed to export it); ``bulk`` adds the slow raw
    copy's files; ``values`` replace configuration keys. The URL carries
    ``.backend``, ``.workflow``, ``.config``, ``.root`` and ``.results``.
    """
    from nanometa_live.core.workflow.backend_manager import BackendManager
    from nanometa_live.viewmodels import readiness

    rigs = []

    def make(*, populated: bool = False, bulk: int = 0, **values):
        monkeypatch.setattr(readiness, "_service",
                            readiness.ReadinessService(checker_factory=ReadyChecker))
        root = tmp_path / f"export{len(rigs)}"
        root.mkdir()
        watchlist = write_watchlist(root / "watchlist.yaml", [WATCHED_ENTRY])
        config = dict(run_control_config(root, watchlist), **values)
        results = Path(config["results_output_directory"])
        if populated:
            started = time.monotonic()
            write_results(results, bulk=bulk)
            print(f"\nresults tree written in {time.monotonic() - started:.1f} s "
                  f"(bulk {bulk * BULK_FILES_PER_DIR} files)")
        backend = BackendManager(config["data_dir"])
        workflow = ResultsWorkflow(config["data_dir"])
        backend.workflow_manager = workflow
        url = live_server.with_backend(backend, config)
        url.workflow, url.config, url.root, url.results = workflow, config, root, results
        rigs.append(url)
        return url

    try:
        yield make
    finally:
        for url in rigs:
            end_run(url.backend, url.workflow)


# --------------------------------------------------------------------------- #
# The export dialog
# --------------------------------------------------------------------------- #

def _dialog(page):
    return page.get_by_role("dialog", name=EXPORT_RESULTS)


def _folders(page):
    return page.get_by_role("dialog", name=SELECT_DIRECTORY)


def _polite(page):
    return _dialog(page).get_by_role("status", name=EXPORT_NOTICES)


def _assertive(page):
    return _dialog(page).get_by_role("alert", name=EXPORT_NOTICES)


def _open_export(page, server):
    """Open the Dashboard's export dialog and wait for its default folder."""
    if not page.url.startswith(server + "/v2"):
        page.goto(server + "/v2/")
    page.get_by_role("button", name=EXPORT_RESULTS).click()
    dialog = _dialog(page)
    _expect()(dialog).to_be_visible()
    default = server.get_json("/api/v1/exports/defaults")["folder"]
    _expect()(dialog.get_by_label(OUTPUT_DIRECTORY)).to_have_value(default)
    return dialog


def _generate(page, folder: Path, *, include_raw: bool) -> dict:
    """Type ``folder``, set Include raw, press Generate; the 202 answer."""
    dialog = _dialog(page)
    dialog.get_by_label(OUTPUT_DIRECTORY).fill(str(folder))
    raw = dialog.get_by_label(INCLUDE_RAW)
    if raw.is_checked() != include_raw:
        raw.click()
    with page.expect_response(lambda r: r.url.endswith("/api/v1/exports")
                              and r.request.method == "POST") as answer:
        dialog.get_by_role("button", name=GENERATE).click()
    assert answer.value.status == 202, answer.value.text()
    return answer.value.json()


def _written(page, server, started: dict) -> Path:
    """Wait for the export to end written; its subfolder, as the dialog states it."""
    from nanometa_live.api.exports import WRITTEN
    _expect()(_polite(page)).to_contain_text("The report was written to", timeout=60_000)
    status = server.get_json(f"/api/v1/exports/{started['export_id']}")
    assert status["state"] == "done", status
    assert status["report_available"] is True, status
    sub = Path(status["folder"])
    _expect()(_polite(page)).to_contain_text(WRITTEN.format(folder=sub))
    return sub


def _focused_dialog(page):
    """The title of the dialog that holds the focus, or None."""
    return page.evaluate("""() => {
      const el = document.activeElement;
      const d = el && el.closest('[role="dialog"]');
      if (!d) return null;
      const id = d.getAttribute('aria-labelledby');
      const title = id && document.getElementById(id);
      return title ? title.textContent : '';
    }""")


def _job(server, job_id: str) -> dict:
    return server.get_json(f"/api/v1/jobs/{job_id}")


# --------------------------------------------------------------------------- #
# The exit criterion: start, stop, export, download
# --------------------------------------------------------------------------- #

def test_a_run_is_exported_from_v2_alone(export_server, page, external_requests):
    from nanometa_live.api.exports import LINKS_NOTE, WRITTEN_SHORT

    from .fake_workflow import TRACE_NAME
    server = export_server()
    _open_run_control(page, server)
    _run(page, server)                     # the run writes its results tree
    _button(page).click()
    stop = page.get_by_role("dialog", name="Stop Analysis?")
    stop.get_by_role("button", name="Stop Analysis").click()
    _expect()(_badge(page)).to_have_text(STOPPED["run"]["run_state"])
    assert server.workflow.stops == 1
    assert (server.results / "kraken2").is_dir()

    dialog = _open_export(page, server)
    # The folder browser, stacked on the dialog: the focus moves into it,
    # Escape closes it alone and the focus comes back to the dialog.
    usb = server.root / "usb"
    (usb / "exports").mkdir(parents=True)
    dialog.get_by_label(OUTPUT_DIRECTORY).fill(str(usb))
    dialog.get_by_role("button", name=BROWSE).click()
    folders = _folders(page)
    _expect()(folders).to_be_visible()
    wait_until(lambda: _focused_dialog(page) == SELECT_DIRECTORY, 10,
               "the focus in the folder browser")
    page.keyboard.press("Escape")
    _expect()(folders).to_be_hidden()
    _expect()(dialog).to_be_visible()
    wait_until(lambda: _focused_dialog(page) == EXPORT_RESULTS, 10,
               "the focus back in the export dialog")
    # Chosen through the browser: open "exports", then Select.
    dialog.get_by_role("button", name=BROWSE).click()
    _expect()(folders).to_be_visible()
    folders.get_by_role("button", name="exports").click()
    _expect()(folders.get_by_label("Folder path")).to_have_value(
        os.path.realpath(usb / "exports"))
    folders.get_by_role("button", name=SELECT).click()
    _expect()(folders).to_be_hidden()
    chosen = Path(dialog.get_by_label(OUTPUT_DIRECTORY).input_value())
    assert chosen == Path(os.path.realpath(usb / "exports"))

    started = _generate(page, chosen, include_raw=True)
    assert started["folder"] == str(chosen)
    sub = _written(page, server, started)
    # The dialog states the subfolder, and that its links work from there.
    assert sub.parent == chosen and re.fullmatch(
        r"nanometa_report_\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2}(_\d+)?", sub.name), sub
    _expect()(_polite(page)).to_contain_text(LINKS_NOTE.format(folder=sub))
    assert sorted(p.name for p in chosen.iterdir()) == [sub.name]
    for name in ("report.html", "summary.json", "metadata.json"):
        assert (sub / name).is_file(), name
    assert (sub / "raw" / "kraken2").is_dir()
    assert (sub / "raw" / "pipeline_info" / TRACE_NAME).is_file()
    # The job's outcome, which any page reads, names no folder (ruling 7).
    job = _job(server, started["job"]["id"])
    assert (job["state"], job["outcome_text"]) == ("done", WRITTEN_SHORT), job
    assert str(chosen) not in str(job)

    # The download is the folder's file, unchanged.
    with page.expect_download() as download:
        _dialog(page).get_by_role("link", name=DOWNLOAD_REPORT).click()
    assert download.value.suggested_filename == "report.html"
    assert Path(download.value.path()).read_bytes() == (sub / "report.html").read_bytes()
    assert external_requests == []


# --------------------------------------------------------------------------- #
# Cancel during the raw copy
# --------------------------------------------------------------------------- #

def _copied(target: Path) -> int:
    return sum(len(files) for _r, _d, files in os.walk(target))


def test_cancel_during_the_raw_copy_leaves_nothing(export_server, page, external_requests):
    from nanometa_live.api.jobs import CANCELLED_TEXT
    server = export_server(populated=True, bulk=BULK_DIRS)
    total = BULK_DIRS * BULK_FILES_PER_DIR
    target = server.root / "out"
    _open_export(page, server)
    started = _generate(page, target, include_raw=True)
    # The dialog shows the copy of the large folder.
    _expect()(_polite(page)).to_contain_text("Copying raw result files: multiqc",
                                             timeout=60_000)
    bulk_copies = list(target.glob("nanometa_report_*/raw/multiqc/bulk"))
    assert len(bulk_copies) == 1, bulk_copies
    copied_at_click = _copied(bulk_copies[0])
    load = _load()
    clicked = time.monotonic()
    _dialog(page).get_by_role("button", name=CANCEL).click()
    _expect()(_polite(page)).to_contain_text(CANCELLED_TEXT, timeout=30_000)
    ended = round(time.monotonic() - clicked, 2)
    print(f"\nTIMING cancel-to-cancelled {ended} s with {copied_at_click} of {total} "
          f"bulk files copied at the click, load {load}")
    # The click came early in the copy: the cancel stopped it, not its end.
    assert copied_at_click < total * 0.75, copied_at_click

    status = server.get_json(f"/api/v1/exports/{started['export_id']}")
    assert (status["state"], status["sentence"], status["report_available"]) == (
        "cancelled", CANCELLED_TEXT, False), status
    assert _job(server, started["job"]["id"])["state"] == "cancelled"
    # Nothing is left: no subfolder, no partial copy.
    assert list(target.glob("nanometa_report_*")) == []
    assert not target.exists() or list(target.iterdir()) == []
    assert _dialog(page).get_by_role("link", name=DOWNLOAD_REPORT).count() == 0
    # Generate is offered again.
    _expect()(_dialog(page).get_by_role("button", name=GENERATE)).to_be_enabled()
    assert external_requests == []


def test_a_reload_finds_the_running_export_and_cancels_it(export_server, page,
                                                          monkeypatch,
                                                          external_requests):
    """F-I2 of plan 4c's final review: after a reload, the dialog follows
    the running export the server names (GET /exports/defaults ``running``):
    its progress, Close and Cancel. The export is held in the server's own
    process until the cancel is asked, so the test does not race a copy."""
    import threading

    from nanometa_live.api import exports as exports_module
    from nanometa_live.api.jobs import CANCELLED_TEXT
    server = export_server(populated=True)
    real = exports_module.ReportGenerator.generate
    asked, release = threading.Event(), threading.Event()

    def held(self, *args, **kwargs):
        kwargs["progress_cb"](5, "SENTINEL held export")
        asked.set()
        release.wait(60)
        return real(self, *args, **kwargs)

    monkeypatch.setattr(exports_module.ReportGenerator, "generate", held)
    try:
        target = server.root / "out"
        _open_export(page, server)
        started = _generate(page, target, include_raw=False)
        assert asked.wait(30)
        _expect()(_polite(page)).to_contain_text("SENTINEL held export (5%)")
        page.reload()
        page.get_by_role("button", name=EXPORT_RESULTS).click()
        dialog = _dialog(page)
        _expect()(dialog).to_be_visible()
        _expect()(_polite(page)).to_contain_text("SENTINEL held export (5%)",
                                                 timeout=30_000)
        _expect()(dialog.get_by_role("button", name="Close")).to_be_enabled()
        with page.expect_response(lambda r: r.url.endswith(
                f"/api/v1/jobs/{started['job']['id']}/cancel")) as cancel:
            dialog.get_by_role("button", name=CANCEL).click()
        assert cancel.value.status == 202, cancel.value.text()
    finally:
        release.set()
    _expect()(_polite(page)).to_contain_text(CANCELLED_TEXT, timeout=30_000)
    assert list(target.glob("nanometa_report_*")) == []
    assert external_requests == []


# --------------------------------------------------------------------------- #
# Offline: the report and the Taxonomy file load nothing from elsewhere
# --------------------------------------------------------------------------- #

_LOADS_ELSEWHERE = re.compile(
    r"<(?:script|link|img|iframe|source|embed|object)\b[^>]*?\b(?:src|href|data)\s*=\s*"
    r"[\"']?\s*(?:https?:)?//", re.IGNORECASE)
_CSS_ELSEWHERE = re.compile(r"(?:url\(|@import)\s*[\"']?\s*(?:https?:)?//", re.IGNORECASE)


def _no_cdn_reference(text: str, plotly_js: str, what: str) -> None:
    """No CDN URL and no element that loads from another place, in ``text``
    with the inlined plotly.js bundle taken out (the bundle itself names
    map-tile and font services it would use only for map charts)."""
    assert plotly_js in text, f"{what} does not inline the local plotly.js"
    rest = text.replace(plotly_js, "")
    for cdn in ("cdn.plot.ly", "cdn.jsdelivr.net", "unpkg.com", "cdnjs.cloudflare.com",
                "fonts.googleapis.com"):
        assert cdn not in rest, f"{what} names {cdn}"
    assert _LOADS_ELSEWHERE.findall(rest) == [], f"{what} loads from elsewhere"
    assert _CSS_ELSEWHERE.findall(rest) == [], f"{what} styles from elsewhere"


def _open_offline(browser, path: Path, wait_for: str) -> List[str]:
    """Open ``path`` from file:// with every request that is not a file,
    data or blob URL recorded and aborted; the URLs recorded."""
    context = browser.new_context()
    tried: List[str] = []
    try:
        def refuse(route):
            tried.append(route.request.url)
            route.abort()
        context.route(re.compile(r"^(?!file:|data:|blob:).*"), refuse)
        page = context.new_page()
        page.on("request", lambda r: tried.append(r.url) if not r.url.startswith(
            ("file:", "data:", "blob:", "about:")) else None)
        page.goto(path.as_uri())
        page.wait_for_load_state("load")
        page.wait_for_function(wait_for, timeout=EXPECT_TIMEOUT_MS)
        page.wait_for_timeout(1_000)       # anything a script starts after load
    finally:
        context.close()
    return sorted(set(tried))


def test_an_offline_export_references_no_cdn(export_server, page, browser, tmp_path,
                                             external_requests):
    from nanometa_live.core.export.report_charts import find_local_plotly_js
    server = export_server(populated=True, offline_mode=True)
    plotly_js = find_local_plotly_js(True)
    assert plotly_js, "no local plotly.js: the offline report cannot draw its charts"

    _open_export(page, server)
    started = _generate(page, server.root / "out", include_raw=False)
    sub = _written(page, server, started)
    report = (sub / "report.html").read_text(encoding="utf-8")
    _no_cdn_reference(report, plotly_js, "report.html")
    with page.expect_download() as download:
        _dialog(page).get_by_role("link", name=DOWNLOAD_REPORT).click()
    downloaded = tmp_path / "downloaded_report.html"
    download.value.save_as(downloaded)
    assert downloaded.read_bytes() == (sub / "report.html").read_bytes()

    page.goto(server + "/v2/taxonomy")
    link = page.locator("[data-tax-part='export']").get_by_role("link", name=TAXONOMY_EXPORT)
    _expect()(link).to_be_visible(timeout=30_000)
    with page.expect_download() as download:
        link.click()
    taxonomy = tmp_path / download.value.suggested_filename
    download.value.save_as(taxonomy)
    _no_cdn_reference(taxonomy.read_text(encoding="utf-8"), plotly_js, taxonomy.name)

    # Opened as an operator opens them on an offline machine: from disk.
    assert _open_offline(browser, sub / "report.html",
                         "() => typeof window.Plotly === 'object'") == []
    assert _open_offline(browser, downloaded,
                         "() => typeof window.Plotly === 'object'") == []
    assert _open_offline(browser, taxonomy,
                         "() => !!document.querySelector('.js-plotly-plot')") == []
    assert external_requests == []


# --------------------------------------------------------------------------- #
# The chart files: four QC plot images and the Taxonomy file
# --------------------------------------------------------------------------- #

def _png_pixels(data: bytes):
    """(width, height, rows of RGBA tuples) of an 8-bit, non-interlaced RGB
    or RGBA PNG: enough to read the canvas's own output."""
    assert data[:8] == b"\x89PNG\r\n\x1a\n", "not a PNG"
    pos, chunks = 8, {}
    idat = b""
    while pos < len(data):
        length, kind = struct.unpack(">I4s", data[pos:pos + 8])
        body = data[pos + 8:pos + 8 + length]
        crc = struct.unpack(">I", data[pos + 8 + length:pos + 12 + length])[0]
        assert zlib.crc32(kind + body) & 0xFFFFFFFF == crc, f"bad CRC in {kind!r}"
        if kind == b"IDAT":
            idat += body
        else:
            chunks.setdefault(kind, body)
        pos += 12 + length
        if kind == b"IEND":
            break
    width, height, depth, colour, _c, _f, interlace = struct.unpack(">IIBBBBB", chunks[b"IHDR"])
    assert depth == 8 and colour in (2, 6) and interlace == 0, (depth, colour, interlace)
    bpp = 4 if colour == 6 else 3
    raw = zlib.decompress(idat)
    stride = width * bpp
    rows, previous = [], bytearray(stride)
    for y in range(height):
        kind = raw[y * (stride + 1)]
        line = bytearray(raw[y * (stride + 1) + 1:(y + 1) * (stride + 1)])
        for i in range(stride):
            a = line[i - bpp] if i >= bpp else 0
            b = previous[i]
            c = previous[i - bpp] if i >= bpp else 0
            if kind == 1:
                line[i] = (line[i] + a) & 0xFF
            elif kind == 2:
                line[i] = (line[i] + b) & 0xFF
            elif kind == 3:
                line[i] = (line[i] + (a + b) // 2) & 0xFF
            elif kind == 4:
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                pred = a if pa <= pb and pa <= pc else (b if pb <= pc else c)
                line[i] = (line[i] + pred) & 0xFF
        rows.append(bytes(line))
        previous = line
    return width, height, bpp, rows


def _png_summary(data: bytes) -> Dict[str, float]:
    width, height, bpp, rows = _png_pixels(data)
    white = (255, 255, 255)
    painted = dark = 0
    for row in rows:
        for x in range(0, width * bpp, bpp):
            r, g, b = row[x:x + 3]
            if (r, g, b) != white:
                painted += 1
            # Rec. 601 luma: the light scheme draws its text and axes in a
            # dark token; a leak of the dark scheme draws them pale.
            if 0.299 * r + 0.587 * g + 0.114 * b < 100:
                dark += 1
    return {"width": width, "height": height, "corner": tuple(rows[0][:3]),
            "painted": painted / (width * height),
            "dark": dark / (width * height)}


def test_qc_plots_and_the_taxonomy_file_download(export_server, browser):
    server = export_server(populated=True)
    # The dark scheme: the images are made in the light one, on white (D7).
    context = new_context(browser, "dark")
    outside: list = []
    downloads = []
    try:
        page = context.new_page()
        page.on("request", _outside(server.origin, outside))
        page.on("download", lambda d: downloads.append(d))
        page.goto(server + "/v2/qc")
        page.get_by_role("button", name=EXPORT_PLOTS).click()
        dialog = page.get_by_role("dialog", name=EXPORT_PLOTS_TITLE)
        _expect()(dialog).to_be_visible()
        dialog.get_by_role("button", name=EXPORT_BUTTON).click()
        # The section opens, the charts are drawn and the four files saved.
        _expect()(page.locator("[data-qc-chart]")).to_have_count(4)
        status = page.locator("p.nm-qc-plots-status")
        _expect()(status).to_contain_text(PLOTS_SAVED, timeout=30_000)
        deadline = time.monotonic() + 30
        while len(downloads) < 4 and time.monotonic() < deadline:
            page.wait_for_timeout(100)
        names = [d.suggested_filename for d in downloads]
        assert len(downloads) == 4, (names, status.text_content())
        files = {d.suggested_filename: Path(d.path()).read_bytes() for d in downloads}

        page.goto(server + "/v2/taxonomy")
        link = page.locator("[data-tax-part='export']").get_by_role("link", name=TAXONOMY_EXPORT)
        _expect()(link).to_be_visible(timeout=30_000)
        with page.expect_download() as download:
            link.click()
        taxonomy_name = download.value.suggested_filename
        taxonomy = Path(download.value.path()).read_text(encoding="utf-8")
    finally:
        context.close()

    stamps = set()
    for name, plot in zip(names, QC_PLOT_NAMES):
        match = re.fullmatch(rf"qc_plots_{plot}_(\d{{8}}_\d{{6}})\.png", name)
        assert match, (name, names)
        stamps.add(match.group(1))
    assert len(stamps) == 1, names
    summaries = {name: _png_summary(data) for name, data in files.items()}
    print(f"\nQC PNGs: {summaries}")
    for name, s in summaries.items():
        assert s["width"] == QC_PNG_WIDTH and s["height"] > 200, (name, s)
        assert s["corner"] == (255, 255, 255), (name, s)       # white, not dark
        assert 0.005 < s["painted"] < 0.9, (name, s)           # a chart was drawn
        # Text in the light scheme's dark token, not pale dark-scheme text
        # (final review of plan 4c, F-M1).
        assert s["dark"] > DARK_SHARE_MIN, (name, s)

    assert re.fullmatch(r"taxonomy_sankey_all_samples_\d{8}_\d{6}\.html", taxonomy_name), \
        taxonomy_name
    assert '"type":"sankey"' in taxonomy and "Plotly" in taxonomy
    assert outside == []


# --------------------------------------------------------------------------- #
# Another computer cannot export or download
# --------------------------------------------------------------------------- #

LAN_PEER = ("192.168.1.9", 5555)


def test_a_lan_peer_cannot_export_or_download(export_server, page, context,
                                              external_requests):
    """A request from a network peer reaches the same app as the page; the
    peer address is the one a LAN connection gives (the server is bound to
    127.0.0.1, so the peer is set through the ASGI client address, as
    tests/test_write_guard.py does), with the Host, Origin and write cookie
    a page of this machine holds."""
    from fastapi.testclient import TestClient

    from nanometa_live.api.write_guard import (
        EXPORT_READ_LOOPBACK_SENTENCE, LOOPBACK_SENTENCE, cookie_name)
    server = export_server(populated=True)
    _open_export(page, server)
    started = _generate(page, server.root / "out", include_raw=False)
    sub = _written(page, server, started)
    report = (sub / "report.html").read_bytes()
    export_id = started["export_id"]

    port = int(server.rsplit(":", 1)[1])
    token = {c["name"]: c["value"] for c in context.cookies()}[cookie_name(port)]
    lan = TestClient(server.app, base_url=server.origin, client=LAN_PEER)
    jobs_before = server.get_json("/api/v1/jobs")["jobs"]
    other = server.root / "lan_out"
    posted = lan.post("/api/v1/exports",
                      json={"folder": str(other), "include_raw": True},
                      headers={"Origin": server.origin,
                               "Cookie": f"{cookie_name(port)}={token}"})
    assert posted.status_code == 403, posted.text
    assert (posted.json()["code"], posted.json()["detail"]) == ("loopback", LOOPBACK_SENTENCE)
    for path in (f"/api/v1/exports/{export_id}/report.html",
                 f"/api/v1/exports/{export_id}", "/api/v1/exports/defaults"):
        refused = lan.get(path, headers={"Cookie": f"{cookie_name(port)}={token}"})
        assert refused.status_code == 403, (path, refused.text)
        assert refused.json()["code"] == "loopback", path
        assert refused.json()["detail"] == EXPORT_READ_LOOPBACK_SENTENCE, path
        assert refused.headers["x-content-type-options"] == "nosniff", path
        assert b"<html" not in refused.content.lower(), path
    # Nothing was written and no job started.
    assert not other.exists()
    assert server.get_json("/api/v1/jobs")["jobs"] == jobs_before
    assert (sub / "report.html").read_bytes() == report
    assert sorted(p.name for p in (server.root / "out").iterdir()) == [sub.name]
    # The page of this machine still downloads it.
    with page.expect_download() as download:
        _dialog(page).get_by_role("link", name=DOWNLOAD_REPORT).click()
    assert Path(download.value.path()).read_bytes() == report
    assert external_requests == []


# --------------------------------------------------------------------------- #
# Accessibility
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_the_export_dialog_has_no_axe_violations_in_both_schemes(export_server, browser,
                                                                run_axe, scheme):
    server = export_server(populated=True)
    context = new_context(browser, scheme)
    outside: list = []
    found = {}
    try:
        page = context.new_page()
        page.on("request", _outside(server.origin, outside))
        page.goto(server + "/v2/")
        dialog = _open_export(page, server)
        assert page.evaluate(
            "document.documentElement.getAttribute('data-mantine-color-scheme')") == scheme
        _opened(page)
        found["dialog"] = run_axe(page)

        # The folder browser stacked on it.
        dialog.get_by_label(OUTPUT_DIRECTORY).fill(str(server.root))
        dialog.get_by_role("button", name=BROWSE).click()
        _expect()(_folders(page).get_by_role("button", name="results")).to_be_visible()
        _opened(page)
        found["folders"] = run_axe(page)
        page.keyboard.press("Escape")
        _expect()(_folders(page)).to_be_hidden()

        # A refusal (a relative folder), then a written export.
        dialog.get_by_label(OUTPUT_DIRECTORY).fill("relative/exports")
        with page.expect_response(lambda r: r.url.endswith("/api/v1/exports")) as answer:
            dialog.get_by_role("button", name=GENERATE).click()
        assert answer.value.status == 409
        _expect()(_assertive(page)).to_contain_text(answer.value.json()["title"])
        found["refusal"] = run_axe(page)
        started = _generate(page, server.root / "out", include_raw=False)
        _written(page, server, started)
        _expect()(dialog.get_by_role("link", name=DOWNLOAD_REPORT)).to_be_visible()
        found["written"] = run_axe(page)
    finally:
        context.close()
    assert {name: _serious(v) for name, v in found.items()} == {
        "dialog": [], "folders": [], "refusal": [], "written": []}
    assert outside == []
