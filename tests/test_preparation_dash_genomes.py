"""Dash's genome cards (plan 4e, Task 7): F6 Remove All states what it
deletes, F14 the genome counts follow a scan and a database switch, D13
the deletes are refused during an analysis."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest
from dash import no_update

from nanometa_live.core.workflow.validation_lock import validation_lock
from nanometa_live.viewmodels import preparation_texts as texts
from tests.dash_test_utils import get_callback_fn, make_callback_app

pytestmark = pytest.mark.unit


@pytest.fixture
def app():
    from nanometa_live.app.tabs.preparation_tab import (
        register_preparation_callbacks)
    return make_callback_app(register_preparation_callbacks)


class _ctx:
    def __init__(self, module, triggered_id, value=1):
        self.module, self.triggered_id, self.value = module, triggered_id, value

    def __enter__(self):
        import dash
        fake = MagicMock(triggered_id=self.triggered_id,
                         triggered=[{"prop_id": "x.n_clicks", "value": self.value}])
        self._patches = [patch.object(dash, "ctx", fake),
                         patch.object(self.module, "ctx", fake)]
        for p in self._patches:
            p.start()
        return fake

    def __exit__(self, *exc):
        for p in self._patches:
            p.stop()


def _spec(app, output, input_contains):
    for key, spec in app.callback_map.items():
        if output in key and any(input_contains in str(i.get("id"))
                                 for i in spec["inputs"]):
            return spec
    raise AssertionError(f"no callback for {output} from {input_contains}")


def test_genome_counts_follow_a_scan_and_a_database_switch(app):
    """F14: a scan and a database switch write ``taxmap-rescan-complete``
    and ``taxmap-database-info`` (the scan's worker and the polling tick's
    mapping load); the genome statistics take both as Inputs. No per-tick
    Input and no background job."""
    spec = _spec(app, "genome-stat-downloaded", "genome-refresh-btn")
    inputs = [f'{i["id"]}.{i["property"]}' for i in spec["inputs"]]
    assert "taxmap-rescan-complete.data" in inputs
    assert "taxmap-database-info.data" in inputs
    assert "genome-download-complete.data" in inputs
    assert not any("update-interval" in i for i in inputs)
    assert not spec.get("background")


def test_a_scan_recomputes_the_counts_while_the_tab_is_hidden(app, tmp_path):
    from nanometa_live.app.tabs import preparation_tab as prep

    fn = get_callback_fn(app, "genome-stat-downloaded",
                         input_contains="genome-refresh-btn")
    genomes = MagicMock(_metadata={})
    genomes.has_genome.side_effect = lambda t: t == 4_005_020
    genomes.has_blast_db.return_value = False
    genomes.get_all_genomes.return_value = []
    entries = [{"name": "Bacillus anthracis", "taxid": 2_057_967_092,
                "db_taxid": 4_005_020, "enabled": True}]
    with _ctx(prep, "taxmap-rescan-complete"), \
            patch("nanometa_live.core.utils.genome_manager.get_genome_manager",
                  return_value=genomes), \
            patch("nanometa_live.core.watchlist.watchlist_manager."
                  "get_watchlist_manager") as manager:
        manager.return_value.get_entries_with_toggle_state.return_value = entries
        out = fn(None, None, "qc-tab", "2026-12-04T10:00:00", {"path": "/db"},
                 {"genome_cache_dir": str(tmp_path)})
    assert out[0] == "1" and out[1] == "0"


def test_remove_all_states_what_it_deletes(app):
    """F6: the dialog states every genome in the cache, with those of no
    switched-on organism named."""
    from nanometa_live.app.tabs import preparation_tab as prep
    from nanometa_live.core.utils.genome_manager import GenomeMetadata

    def meta(taxid):
        return GenomeMetadata(taxid=taxid, species_name="x", accession="a",
                              source="ncbi", kingdom="Bacteria",
                              fasta_path="/x")
    genomes = MagicMock(_metadata={t: meta(t) for t in (1, 2, 3, 4, 5)})
    entries = [{"name": n, "taxid": t, "db_taxid": None, "enabled": on}
               for n, t, on in (("a", 1, True), ("b", 2, True),
                                ("c", 3, True), ("d", 4, False))]
    fn = get_callback_fn(app, "genome-remove-all-count.children",
                         input_contains="genome-remove-all-btn")
    with patch("nanometa_live.core.utils.genome_manager.get_genome_manager",
               return_value=genomes), \
            patch.object(prep, "watchlist_entries_snapshot",
                         return_value=entries):
        is_open, sentence = fn(1, {})
    assert is_open is True
    assert sentence == texts.delete_all_sentence(5, 2) == (
        "5 genomes in the cache will be deleted with their BLAST databases; "
        "2 of them belong to no switched-on watchlist organism.")
    genomes.get_all_genomes.assert_not_called()


def test_delete_is_refused_during_a_run(app, tmp_path):
    """D13: the per-row delete and Remove All return the refusal and
    delete nothing while an analysis runs or starts."""
    from nanometa_live.app.tabs import preparation_tab as prep

    delete = get_callback_fn(app, "genome-download-complete.data",
                             input_contains="genome-delete-btn")
    remove_all = get_callback_fn(app, "genome-remove-all-modal.is_open",
                                 input_contains="genome-remove-all-confirm-btn")
    manager = MagicMock()
    with patch("nanometa_live.core.utils.genome_manager.get_genome_manager",
               return_value=manager), \
            patch.object(prep.stage_runs, "locked") as locked:
        for status, sentence in (({"running": True}, texts.DELETE_DURING_RUN),
                                 ({"running": True, "starting": True},
                                  texts.DELETE_DURING_START)):
            with _ctx(prep, {"type": "genome-delete-btn", "index": 562}):
                out = delete([1], [{"index": 562}], {}, status)
            assert out[0] is no_update
            assert out[1]["message"] == sentence
            assert out[1]["title"] == texts.DELETE_REFUSED_TITLE
            with _ctx(prep, "genome-remove-all-confirm-btn"):
                out = remove_all(1, None, {}, status)
            assert out[0] is False and out[1] is no_update
            assert out[2]["message"] == sentence
        with validation_lock(tmp_path, holder="v2", organism="X"), \
                _ctx(prep, "genome-remove-all-confirm-btn"):
            out = remove_all(1, None, {"data_dir": str(tmp_path)}, {})
        assert out[2]["message"] == texts.DELETE_DURING_ON_DEMAND
    assert not manager.delete_genome.called
    assert not manager.delete_all_genomes.called
    assert not locked.called


def test_the_backend_status_is_read_live_when_the_backend_is_known():
    """With the backend manager, the delete reads its status, not the tab's
    copy (which follows the polling tick)."""
    from nanometa_live.app.tabs import preparation_tab as prep
    from nanometa_live.app.tabs.preparation_tab import (
        register_preparation_callbacks)

    backend = MagicMock()
    backend.get_status.return_value = {"running": True}
    app = make_callback_app(
        lambda a: register_preparation_callbacks(a, backend_manager=backend))
    delete = get_callback_fn(app, "genome-download-complete.data",
                             input_contains="genome-delete-btn")
    with patch.object(prep.stage_runs, "locked") as locked, \
            _ctx(prep, {"type": "genome-delete-btn", "index": 562}):
        out = delete([1], [{"index": 562}], {}, {})
    assert out[1]["message"] == texts.DELETE_DURING_RUN
    assert not locked.called


# --------------------------------------------------------------------------- #
# F4 in Dash's one-row download (final review of plan 4e, A-I2)
# --------------------------------------------------------------------------- #

_GRAFTED = {"name": "Bacillus anthracis", "taxid": 2_000_000_007,
            "db_taxid": 4_005_020, "taxid_ncbi": 1392, "enabled": True}


def test_a_missing_row_is_named_by_its_genome_taxid():
    """The row's Download button carries the genome taxid (the database
    taxid first), the taxid the counts look the genome up by."""
    from nanometa_live.app.layouts.watchlist_layout import (
        create_missing_genome_item)

    row = create_missing_genome_item(dict(_GRAFTED))
    ids = []

    def walk(node):
        if isinstance(getattr(node, "id", None), dict):
            ids.append(node.id)
        children = getattr(node, "children", None)
        for child in children if isinstance(children, list) else [children]:
            if child is not None and not isinstance(child, str):
                walk(child)

    walk(row)
    assert ids == [{"type": "genome-download-single-btn", "index": 4_005_020}]


def test_the_one_row_download_fetches_and_builds_under_the_genome_taxid(app):
    """The worker finds the entry by its genome taxid and fetches as the
    /v2 download does (both taxids, the name), so the genome lands under
    the name the counts read."""
    from nanometa_live.app.tabs import preparation_tab as prep

    spec = next(s for s in app.callback_map.values()
                if [f'{i["id"]}.{i["property"]}' for i in s["inputs"]]
                == ["genome-download-single-request.data"] and s.get("background"))
    worker = spec["callback"].__wrapped__
    manager = MagicMock()
    manager.download_genomes_batch.return_value = {4_005_020: "/g/4005020.fasta"}
    manager.build_blast_db.return_value = True
    with patch("nanometa_live.core.utils.genome_manager.get_genome_manager",
               return_value=manager), \
            patch.object(prep.stage_runs, "locked",
                         side_effect=lambda _c, _w, work, _r: work()):
        worker({"taxid": 4_005_020, "n": 1}, [dict(_GRAFTED)],
               {"kraken_db": "/db"})
    (batch,), kwargs = manager.download_genomes_batch.call_args
    assert [(e["taxid"], e["db_taxid"], e["taxid_ncbi"], e["name"])
            for e in batch] == [(2_000_000_007, 4_005_020, 1392,
                                 "Bacillus anthracis")]
    assert kwargs["max_workers"] == 1
    manager.build_blast_db.assert_called_once_with(4_005_020)
    assert not manager.download_genome.called


def _worker(app, name):
    for spec in app.callback_map.values():
        fn = getattr(spec.get("callback"), "__wrapped__", None)
        if getattr(fn, "__name__", None) == name:
            return fn
    raise AssertionError(f"no callback {name}")


@pytest.mark.parametrize("name,call", [
    ("download_single_genome",
     lambda fn: fn({"taxid": 562, "n": 1}, [{"taxid": 562, "name": "E. coli"}], {})),
    ("import_mapped_genomes_worker",
     lambda fn: fn(lambda _v: None, 1, [{"name": "x.fasta", "path": "/x"}],
                   ["562"], [{"index": 0}], {})),
    ("test_genome_download", lambda fn: fn(lambda _v: None, 1, {})),
])
def test_a_worker_builds_no_genome_manager_outside_the_lock(app, name, call):
    """A fresh worker's genome manager scans the cache and builds missing
    BLAST databases; it is built inside the installation's lock (A-m5), so
    a refused start builds none."""
    from nanometa_live.app.tabs import preparation_tab as prep

    def refuse(_config, _what, _work, refused):
        return refused("A preparation is running.")

    with patch("nanometa_live.core.utils.genome_manager.get_genome_manager") as get, \
            patch.object(prep.stage_runs, "locked", side_effect=refuse), \
            patch.object(prep, "_set_busy_toast", create=True), \
            patch("shutil.which", return_value="/usr/bin/datasets"):
        try:
            call(_worker(app, name))
        except Exception as exc:  # PreventUpdate from the one-row refusal
            assert type(exc).__name__ == "PreventUpdate"
    assert not get.called
