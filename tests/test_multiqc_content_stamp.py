"""The embedded MultiQC report is identified by its own file, not the epoch.

Re-review of plan 3b, findings I1 and new issue 1. The React frame was keyed
on (results_dir, epoch). The epoch moves only when a watched subdirectory
changes (``loader_utils.RESULTS_WATCHED_SUBDIRS``), and ``multiqc/`` is not
one of them: nanometanf writes MultiQC last, so a rewritten report in the
same folder kept the previous document in the frame. And every other
results change remounted the frame, which downloaded the report again and
lost the reader's place. A produced report entry now carries
``content_stamp`` (the file's mtime in ns, size and inode), decided in
Python; the frame is keyed on the folder and that stamp.
"""

import os
from pathlib import Path

import pytest

from nanometa_live.core.utils import loader_utils
from nanometa_live.viewmodels.reports import gather_reports

pytestmark = pytest.mark.unit


def _results(root: Path) -> Path:
    (root / "multiqc").mkdir(parents=True)
    report = root / "multiqc" / "multiqc_report.html"
    report.write_text("<html>first</html>")
    os.utime(report, ns=(1_700_000_000_000_000_000,) * 2)
    (root / "kraken2").mkdir()
    return root


def _rewrite(root: Path, text: str, ns: int) -> None:
    report = root / "multiqc" / "multiqc_report.html"
    report.write_text(text)
    os.utime(report, ns=(ns, ns))


def _stamps(view):
    return {r.key: r.content_stamp for r in view.pipeline_reports}


def test_a_produced_report_has_a_stamp_and_an_absent_one_none(tmp_path):
    stamps = _stamps(gather_reports(config={}, main_dir=str(_results(tmp_path))))
    assert stamps["multiqc"]
    assert stamps["exec_report"] is None


def test_an_untouched_report_keeps_its_stamp(tmp_path):
    root = _results(tmp_path)
    first = _stamps(gather_reports(config={}, main_dir=str(root)))["multiqc"]
    second = _stamps(gather_reports(config={}, main_dir=str(root)))["multiqc"]
    assert first == second


def test_a_rewritten_report_has_a_new_stamp(tmp_path):
    root = _results(tmp_path)
    first = _stamps(gather_reports(config={}, main_dir=str(root)))["multiqc"]
    # Same size, a later mtime: what a re-run's MultiQC writes.
    _rewrite(root, "<html>other</html>", 1_700_000_100_000_000_000)
    assert _stamps(gather_reports(config={}, main_dir=str(root)))["multiqc"] != first


def test_a_report_replaced_by_another_file_of_the_same_mtime_and_size(tmp_path):
    """The inode tells a file moved into place from the one it replaced."""
    root = _results(tmp_path)
    report = root / "multiqc" / "multiqc_report.html"
    st = report.stat()
    first = _stamps(gather_reports(config={}, main_dir=str(root)))["multiqc"]
    keep = root / "multiqc" / "held.html"          # keeps the old inode taken
    os.rename(report, keep)
    fresh = root / "multiqc" / "new.html"
    fresh.write_text("<html>first</html>")
    os.utime(fresh, ns=(st.st_mtime_ns, st.st_mtime_ns))
    os.rename(fresh, report)
    assert report.stat().st_ino != st.st_ino
    assert _stamps(gather_reports(config={}, main_dir=str(root)))["multiqc"] != first


def _api(root: Path):
    from fastapi.testclient import TestClient
    from nanometa_live.api.app import create_api
    from nanometa_live.api.hub import StateHub
    from nanometa_live.api.config_service import ConfigService
    from tests.test_api_reports import Backend
    backend = Backend()
    session = ConfigService({"main_dir": str(root)}, backend=backend)
    hub = StateHub(backend, session)
    hub.tick()
    return TestClient(create_api(backend, session, hub)), hub


def _entry(client):
    body = client.get("/api/v1/reports").json()
    [mqc] = [r for r in body["view"]["pipeline_reports"] if r["key"] == "multiqc"]
    return body["epoch"], mqc["content_stamp"]


def test_across_epochs_an_untouched_report_keeps_its_stamp(tmp_path,
                                                           monkeypatch):
    monkeypatch.setattr(loader_utils, "_freshness_epoch", 0)
    root = _results(tmp_path / "results")
    client, hub = _api(root)
    epoch, stamp = _entry(client)
    assert stamp
    (root / "kraken2" / "barcode01.kraken2.report.txt").write_text("x\n")
    hub.tick()
    new_epoch, same = _entry(client)
    assert new_epoch != epoch
    assert same == stamp


def test_a_rewrite_with_no_other_change_moves_the_stamp_not_the_epoch(
        tmp_path, monkeypatch):
    monkeypatch.setattr(loader_utils, "_freshness_epoch", 0)
    root = _results(tmp_path / "results")
    client, hub = _api(root)
    epoch, stamp = _entry(client)
    _rewrite(root, "<html>the final report</html>", 1_700_000_200_000_000_000)
    hub.tick()
    new_epoch, new_stamp = _entry(client)
    assert new_epoch == epoch          # multiqc/ is not a watched folder
    assert new_stamp != stamp


# --------------------------------------------------------------------------- #
# The Dash Reports tab: the frame's src carries the stamp
# --------------------------------------------------------------------------- #

def _dash_frame(root: Path):
    """The MultiQC frame the Dash Reports tab renders for ``root``."""
    from unittest.mock import MagicMock, patch
    from tests.dash_test_utils import get_callback_fn, make_callback_app
    from nanometa_live.app.tabs.reports_tab import register_reports_callbacks
    app = make_callback_app(lambda a: register_reports_callbacks(a, MagicMock()))
    fn = get_callback_fn(app, "reports-content.children")
    with patch("nanometa_live.app.tabs.reports_tab.ctx") as ctx:
        ctx.triggered_id = "tabs"
        tree = fn("reports-tab", None, 0, {"main_dir": str(root)})[0]
    frames = []

    def walk(node):
        if node.__class__.__name__ == "Iframe":
            frames.append(node)
        children = getattr(node, "children", None)
        for child in children if isinstance(children, list) else [children]:
            if child is not None and not isinstance(child, (str, int, float)):
                walk(child)
    walk(tree)
    [frame] = frames
    return frame


def test_the_dash_frame_follows_a_rewrite_and_not_other_changes(tmp_path):
    """The Dash frame's src was the folder's link alone, the same before and
    after a rewrite, so the browser kept the previous document; it now
    carries the stamp, and a change elsewhere in the folder leaves it as
    it was (the browser loads a frame again only when its src changes)."""
    root = _results(tmp_path / "results")
    first = _dash_frame(root).src
    (root / "kraken2" / "barcode01.kraken2.report.txt").write_text("x\n")
    assert _dash_frame(root).src == first
    _rewrite(root, "<html>the final report</html>", 1_700_000_200_000_000_000)
    assert _dash_frame(root).src != first


def test_the_dash_frame_src_is_still_served(tmp_path, monkeypatch):
    """The stamp is a query parameter the Dash route does not read."""
    from tests.test_api_reports import _dash_client
    root = _results(tmp_path / "results")
    client = _dash_client(monkeypatch)
    response = client.get(_dash_frame(root).src)
    assert response.status_code == 200
    assert "first" in response.get_data(as_text=True)
