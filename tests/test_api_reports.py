"""GET /api/v1/reports and GET /api/v1/reports/files/{key}, and the Dash
route /reports/<key>: report files come from the session's results folder,
only through the fixed report table, inside that folder, in a sandbox."""

import os
import threading
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from nanometa_live.core.utils import reports_loader

pytestmark = pytest.mark.unit

REPORT_CSP = ("sandbox allow-scripts; default-src 'self' 'unsafe-inline' "
              "'unsafe-eval' data: blob:")


class Backend:
    def __init__(self):
        self.status, self.config = {}, None

    def get_status(self):
        return dict(self.status)


def _build(main_dir=None):
    from nanometa_live.api.app import create_api
    from nanometa_live.api.hub import StateHub
    from nanometa_live.api.session import ActiveSession
    backend = Backend()
    boot = {"main_dir": str(main_dir)} if main_dir else None
    session = ActiveSession(backend, boot)
    hub = StateHub(backend, session)
    return TestClient(create_api(backend, session, hub)), hub, session


def _folder(root: Path, tag: str) -> Path:
    """A results folder whose every report names ``tag``."""
    (root / "multiqc").mkdir(parents=True)
    (root / "multiqc" / "multiqc_report.html").write_text(
        f"<html><body>MQC-{tag}</body></html>")
    info = root / "pipeline_info"
    info.mkdir()
    (info / "execution_report_2026-11-29.html").write_text(f"<html>ER-{tag}</html>")
    (info / "execution_trace_2026-11-29.txt").write_text(
        f"task_id\tname\n1\tTRACE-{tag}\n")
    return root


@pytest.fixture
def outside(tmp_path):
    d = tmp_path / "outside"
    d.mkdir()
    (d / "secret.html").write_text("OUTSIDE-SECRET")
    (d / "multiqc_report.html").write_text("OUTSIDE-SECRET")
    return d


def test_report_file_comes_from_the_sessions_folder(tmp_path):
    a = _folder(tmp_path / "a", "A")
    b = _folder(tmp_path / "b", "B")
    client, hub, session = _build(a)
    r = client.get("/api/v1/reports/files/multiqc")
    assert r.status_code == 200 and "MQC-A" in r.text
    assert client.get("/api/v1/reports").json()["results_dir"] == str(a)

    session.set_config({"main_dir": str(b)})
    hub.tick()
    assert hub.snapshot().results_dir == session.results_dir() == str(b)
    for key, text in (("multiqc", "MQC-B"), ("exec_report", "ER-B"),
                      ("exec_trace", "TRACE-B")):
        r = client.get(f"/api/v1/reports/files/{key}")
        assert r.status_code == 200 and text in r.text, key
        assert "-A" not in r.text
    listing = client.get("/api/v1/reports").json()
    assert listing["results_dir"] == str(b)
    produced = {p["key"]: p for p in listing["view"]["pipeline_reports"]}
    assert produced["multiqc"]["produced"] is True
    assert produced["multiqc"]["url"] == "/api/v1/reports/files/multiqc"
    assert produced["exec_timeline"]["produced"] is False
    assert produced["exec_timeline"]["url"] is None


def test_report_key_cannot_escape_the_folder(tmp_path, outside):
    res = _folder(tmp_path / "res", "R")
    info = res / "pipeline_info"
    # A newer execution report that is a symbolic link to a file outside.
    os.symlink(outside / "secret.html", info / "execution_report_2026-12-01.html")
    # The newest timeline is a directory, not a file.
    (info / "execution_timeline_2026-12-01.html").mkdir()
    # The newest trace is a FIFO: opening it for reading would wait for a writer.
    os.mkfifo(info / "execution_trace_2026-12-01.txt")
    client, _hub, _session = _build(res)
    real_open = os.open
    opened = []

    def spy(path, *args, **kwargs):
        opened.append(path)
        return real_open(path, *args, **kwargs)

    keys = ["nope", "%2e%2e", "..%2fmultiqc", "multiqc%2F..%2F..%2Foutside",
            "%2e%2e%2f%2e%2e%2foutside%2fsecret.html", "multiqc%00",
            "exec_report", "exec_timeline", "exec_trace", "operator_report"]
    with patch.object(reports_loader.os, "open", spy):
        for key in keys:
            r = client.get(f"/api/v1/reports/files/{key}")
            assert r.status_code == 404, key
            assert "OUTSIDE-SECRET" not in r.text, key
            assert r.json()["detail"].endswith("."), key
    assert opened == []
    assert client.get("/api/v1/reports/files/nope").json()["detail"] == (
        'No report named "nope".')
    assert client.get("/api/v1/reports/files/exec_report").json()["detail"] == (
        "The Nextflow Execution Report is not available in the current "
        "results folder.")

    # The whole multiqc directory is a link to a folder outside.
    (res / "multiqc" / "multiqc_report.html").unlink()
    (res / "multiqc").rmdir()
    os.symlink(outside, res / "multiqc")
    r = client.get("/api/v1/reports/files/multiqc")
    assert r.status_code == 404 and "OUTSIDE-SECRET" not in r.text


def test_a_component_swapped_after_the_check_is_refused(tmp_path, outside):
    """The path check and the open are not two looks at one path: the file
    is opened from the results folder's handle, one component at a time,
    refusing symbolic links. A directory replaced by a link to a folder
    outside between the check and the open is not followed."""
    res = _folder(Path(os.path.realpath(tmp_path)) / "res", "R")
    checked = res / "multiqc" / "multiqc_report.html"
    (res / "multiqc" / "multiqc_report.html").unlink()
    (res / "multiqc").rmdir()
    os.symlink(outside, res / "multiqc")
    with patch.object(reports_loader, "resolve_report_path",
                      return_value=checked):
        assert reports_loader.open_report_file(str(res), "multiqc") is None


def test_a_link_inside_the_folder_to_a_file_inside_is_served(tmp_path):
    res = _folder(tmp_path / "res", "R")
    (res / "elsewhere").mkdir()
    (res / "elsewhere" / "real.html").write_text("<html>INSIDE</html>")
    (res / "multiqc" / "multiqc_report.html").unlink()
    os.symlink(res / "elsewhere" / "real.html",
               res / "multiqc" / "multiqc_report.html")
    client, _hub, _session = _build(res)
    r = client.get("/api/v1/reports/files/multiqc")
    assert r.status_code == 200 and "INSIDE" in r.text


def test_report_response_headers(tmp_path):
    client, _hub, _session = _build(_folder(tmp_path / "res", "R"))
    for key, media in (("multiqc", "text/html; charset=utf-8"),
                       ("exec_report", "text/html; charset=utf-8"),
                       ("exec_trace", "text/plain; charset=utf-8")):
        r = client.get(f"/api/v1/reports/files/{key}")
        assert r.status_code == 200, key
        assert r.headers["content-security-policy"] == REPORT_CSP
        assert r.headers["x-content-type-options"] == "nosniff"
        assert r.headers["content-type"] == media, key
        assert r.headers["cache-control"] == "no-store"
    assert reports_loader.media_type_for("a.html") == "text/html"
    assert reports_loader.media_type_for("a.HTM") == "text/html"
    assert reports_loader.media_type_for("a.txt") == "text/plain"
    assert reports_loader.media_type_for("a.svg") == "application/octet-stream"
    assert reports_loader.media_type_for("a") == "application/octet-stream"


def _big_trace(res: Path, size: int) -> Path:
    trace = res / "pipeline_info" / "execution_trace_2026-11-29.txt"
    line = b"1\tKRAKEN2 (barcode01)\tCOMPLETED\t" + b"x" * 60 + b"\n"
    with open(trace, "wb") as fh:
        written = 0
        while written < size:
            fh.write(line)
            written += len(line)
    return trace


class _Recording:
    def __init__(self, handle):
        self._handle, self.reads = handle, []

    def read(self, n=-1):
        data = self._handle.read(n)
        self.reads.append((n, len(data)))
        return data

    def close(self):
        self._handle.close()


def test_large_trace_is_capped(tmp_path):
    res = _folder(tmp_path / "res", "R")
    cap = reports_loader.TRACE_CAP_BYTES
    trace = _big_trace(res, cap + 1024 * 1024)
    size = trace.stat().st_size

    opened = reports_loader.open_report_file(str(res), "exec_trace")
    rec = _Recording(opened.handle)
    opened.handle = rec
    body = b"".join(opened.chunks())
    assert rec.reads and max(n for n, _ in rec.reads) <= reports_loader.READ_CHUNK
    assert sum(got for _, got in rec.reads) <= cap
    shown = len(body) - len(body.rsplit(b"\n", 2)[-2]) - 1
    last = body.rstrip(b"\n").rsplit(b"\n", 1)[-1].decode()
    assert last == reports_loader.truncation_line(
        shown, size, "pipeline_info/execution_trace_2026-11-29.txt")
    assert last == (
        f"[Truncated: the first {shown:,} of {size:,} bytes are shown. The "
        "whole trace is pipeline_info/execution_trace_2026-11-29.txt in the "
        "results folder.]")
    assert shown <= cap and body[:shown].endswith(b"\n")

    client, _hub, _session = _build(res)
    r = client.get("/api/v1/reports/files/exec_trace")
    assert r.status_code == 200 and r.content == body
    assert "content-length" not in r.headers  # streamed

    small = _folder(tmp_path / "small", "S")
    client, _hub, _session = _build(small)
    r = client.get("/api/v1/reports/files/exec_trace")
    assert r.text == "task_id\tname\n1\tTRACE-S\n"


def test_an_html_report_is_not_capped(tmp_path):
    res = _folder(tmp_path / "res", "R")
    page = res / "multiqc" / "multiqc_report.html"
    page.write_bytes(b"<html>" + b"y" * (reports_loader.TRACE_CAP_BYTES + 10)
                     + b"</html>")
    client, _hub, _session = _build(res)
    r = client.get("/api/v1/reports/files/multiqc")
    assert r.status_code == 200 and r.content == page.read_bytes()


def test_a_file_growing_while_served_is_served_to_its_size_at_open(tmp_path):
    res = _folder(tmp_path / "res", "R")
    opened = reports_loader.open_report_file(str(res), "exec_trace")
    with open(res / "pipeline_info" / "execution_trace_2026-11-29.txt",
              "ab") as fh:
        fh.write(b"2\tLATER\n")
    assert b"".join(opened.chunks()) == b"task_id\tname\n1\tTRACE-R\n"


def test_no_results_folder_and_a_failing_view_are_not_500(tmp_path, caplog):
    client, _hub, _session = _build(None)
    assert client.get("/api/v1/reports/files/multiqc").status_code == 404
    r = client.get("/api/v1/reports")
    assert r.status_code == 200 and r.json()["error"] is None
    assert r.json()["view"]["pipeline_reports_note"]
    client, _hub, _session = _build(_folder(tmp_path / "res", "R"))
    with patch("nanometa_live.api.reports.gather_reports",
               side_effect=RuntimeError("boom")), \
            caplog.at_level("WARNING", logger="nanometa_live.api.reports"):
        for _ in range(3):
            r = client.get("/api/v1/reports")
            assert r.status_code == 200
            assert r.json()["view"] is None and r.json()["error"] == "boom"
    assert len([x for x in caplog.records if "boom" in x.getMessage()]) == 1
    with patch.object(reports_loader, "open_report_file",
                      side_effect=OSError("disk")):
        assert client.get("/api/v1/reports/files/multiqc").status_code == 404


def test_reports_view_follows_the_snapshot(tmp_path):
    """The listing and the files of one moment describe one folder: until
    the hub has ticked on the session's new folder both stay on the old."""
    a = _folder(tmp_path / "a", "A")
    b = _folder(tmp_path / "b", "B")
    client, _hub, session = _build(a)
    client.get("/api/v1/reports")
    session.set_config({"main_dir": str(b)})
    assert client.get("/api/v1/reports").json()["results_dir"] == str(a)
    assert "MQC-A" in client.get("/api/v1/reports/files/multiqc").text


def test_concurrent_requests_do_not_share_a_handle(tmp_path):
    res = _folder(tmp_path / "res", "R")
    client, _hub, _session = _build(res)
    out = []

    def fetch():
        out.append(client.get("/api/v1/reports/files/exec_report").text)

    threads = [threading.Thread(target=fetch) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert out == ["<html>ER-R</html>"] * 8


# --------------------------------------------------------------------------- #
# The Dash route /reports/<key>
# --------------------------------------------------------------------------- #

@pytest.fixture
def dash_server(monkeypatch):
    """A bare Flask server with the Dash report route, no active session."""
    from flask import Flask
    from nanometa_live.api import session as session_mod
    from nanometa_live.app.utils.report_route import register_report_route
    monkeypatch.setattr(session_mod, "_active_session", None)
    server = Flask("t")
    register_report_route(server)
    return server.test_client()


def _render_links(config):
    """The links the Dash Reports tab renders for ``config``."""
    from unittest.mock import MagicMock
    from dash_test_utils import get_callback_fn, make_callback_app
    from nanometa_live.app.tabs.reports_tab import register_reports_callbacks
    app = make_callback_app(
        lambda a: register_reports_callbacks(a, MagicMock()))
    fn = get_callback_fn(app, "reports-content.children")
    with patch("nanometa_live.app.tabs.reports_tab.ctx") as ctx:
        ctx.triggered_id = "tabs"
        tree = fn("reports-tab", None, 0, config)
    hrefs = {}

    def walk(node):
        props = getattr(node, "href", None) or getattr(node, "src", None)
        if isinstance(props, str) and "/reports/" in props:
            hrefs.setdefault(props.split("/reports/")[1].split("?")[0],
                             props)
        children = getattr(node, "children", None)
        for child in children if isinstance(children, list) else [children]:
            if child is not None and not isinstance(child, str):
                walk(child)
    walk(tree)
    return hrefs


def test_dash_route_has_no_process_global(tmp_path, dash_server, monkeypatch):
    """Two tabs on two folders: each tab's links serve its own folder,
    whichever rendered last; nothing in the loader holds a folder."""
    assert not hasattr(reports_loader, "set_reports_dir")
    assert not hasattr(reports_loader, "_current_dir")
    a = _folder(tmp_path / "a", "A")
    b = _folder(tmp_path / "b", "B")
    links_a = _render_links({"main_dir": str(a)})
    links_b = _render_links({"main_dir": str(b)})
    for key, text in (("multiqc", "MQC-"), ("exec_report", "ER-"),
                      ("exec_trace", "TRACE-")):
        ra = dash_server.get(links_a[key])
        rb = dash_server.get(links_b[key])
        assert ra.status_code == rb.status_code == 200, key
        assert (text + "A") in ra.get_data(as_text=True)
        assert (text + "B") in rb.get_data(as_text=True)
        for r in (ra, rb):
            assert r.headers["Content-Security-Policy"] == REPORT_CSP
            assert r.headers["X-Content-Type-Options"] == "nosniff"
    assert dash_server.get(links_a["multiqc"]).headers["Content-Type"] == (
        "text/html; charset=utf-8")
    assert dash_server.get(links_a["exec_trace"]).headers["Content-Type"] == (
        "text/plain; charset=utf-8")


def test_dash_route_refuses_a_folder_no_tab_resolved(tmp_path, dash_server,
                                                     outside):
    """Without a session a link names its folder under a signature of this
    process; a folder the client names itself, or an altered link, is 404."""
    import base64
    a = _folder(tmp_path / "a", "A")
    link = _render_links({"main_dir": str(a)})["multiqc"]
    forged = base64.urlsafe_b64encode(os.fsencode(str(outside))).decode()
    query = dict(p.split("=", 1) for p in link.split("?", 1)[1].split("&"))
    for url in ("/reports/multiqc",
                f"/reports/multiqc?dir={forged}&sig={query['sig']}",
                f"/reports/multiqc?dir={query['dir']}&sig={'0' * 64}",
                f"/reports/multiqc?dir={query['dir']}",
                "/reports/nope?" + link.split("?", 1)[1],
                f"/reports/multiqc?dir=%%%&sig={query['sig']}"):
        r = dash_server.get(url)
        assert r.status_code == 404, url
        assert "OUTSIDE-SECRET" not in r.get_data(as_text=True)
        assert r.get_data(as_text=True).endswith(".")


def test_dash_route_serves_the_sessions_folder(tmp_path, monkeypatch):
    """With the API running the route serves the session's folder, as the
    API's own file route does; a tab rendering another folder changes
    nothing."""
    from flask import Flask
    from nanometa_live.api import session as session_mod
    from nanometa_live.api.session import ActiveSession
    from nanometa_live.app.utils.report_route import register_report_route
    a = _folder(tmp_path / "a", "A")
    b = _folder(tmp_path / "b", "B")
    session = ActiveSession(Backend(), {"main_dir": str(a)})
    monkeypatch.setattr(session_mod, "_active_session", session)
    server = Flask("t")
    register_report_route(server)
    client = server.test_client()
    assert _render_links({"main_dir": str(b)})["multiqc"] == "/reports/multiqc"
    assert "MQC-A" in client.get("/reports/multiqc").get_data(as_text=True)
    session.set_config({"main_dir": str(b)})
    r = client.get("/reports/multiqc")
    assert "MQC-B" in r.get_data(as_text=True)
    assert r.headers["Content-Security-Policy"] == REPORT_CSP
    assert client.get("/reports/nope").status_code == 404
