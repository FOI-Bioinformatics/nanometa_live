"""Dash's genome cards (plan 4e, Task 7): F6 Remove All states what it
deletes, F14 the genome counts follow a scan and a database switch, D13
the deletes are refused during an analysis."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest
from dash import no_update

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


def test_delete_is_refused_during_a_run(app):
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
        with patch.object(texts, "_on_demand_running", return_value=True), \
                _ctx(prep, "genome-remove-all-confirm-btn"):
            out = remove_all(1, None, {}, {})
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
