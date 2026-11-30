"""Record Dash's Consensus sub-tab as the oracle of the consensus view.

Run once, before plan 3f changed any Dash consensus helper, from the
repository root::

    python tests/fixtures/validation_consensus_oracle/record_oracle.py

For every tree of ``tests/validation_trees.CONSENSUS_TREES`` (and the cases
listed in ``cases``) it calls the registered callbacks of the Consensus
sub-tab: the store (``load_consensus_data``), the empty state
(``update_consensus_empty_state``), the selector's options and default value
(``populate_consensus_selector`` with no current value) and, for every entry
of the selector, the statistics (``update_consensus_stats``, as the list of
their texts in document order) and the download (``download_consensus_fasta``:
the file name and the length of the content, or the toast's title and
message). The layout's empty-state texts are recorded once.

The watchlist is an empty loaded manager and no taxid mapping collection is
loaded, except in the gated case (the GTDB entries on a database whose taxids
are not NCBI's). Do not run it again after Task 8 of plan 3f, which makes the
callbacks render the consensus view: the record would then compare the view
with itself.
"""
import json
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2]))

from nanometa_live.app.layouts import validation_layout  # noqa: E402
from nanometa_live.app.tabs import validation_tab  # noqa: E402
from nanometa_live.core.utils.loader_utils import clear_all_loader_caches  # noqa: E402
from nanometa_live.core.watchlist import watchlist_manager as wm_module  # noqa: E402
from tests.dash_test_utils import get_callback_fn, make_callback_app  # noqa: E402
from tests.organism_trees import build_watchlist_manager  # noqa: E402
from tests.validation_trees import CONSENSUS_TREES, GTDB_ENTRIES, config_for  # noqa: E402

ALL = "All Samples"
NCBI = {"taxids_are_ncbi": True, "generates_gtdb_variants": False}
NOT_NCBI = {"taxids_are_ncbi": False, "generates_gtdb_variants": True}


def cases():
    """(case name, tree, sample, entries, database flags, config overrides).
    The tree None is a folder that does not exist."""
    out = []
    for name, (_writer, samples) in CONSENSUS_TREES.items():
        for sample in (ALL,) + tuple(samples):
            out.append((f"{name}|{sample}", name, sample, [], NCBI, {}))
    out += [
        ("consensus_cases|gated", "consensus_cases", ALL, GTDB_ENTRIES, NOT_NCBI, {}),
        ("consensus_cases|gated|ncbi", "consensus_cases", ALL, GTDB_ENTRIES, NCBI, {}),
        ("consensus_cases|disabled", "consensus_cases", ALL, [], NCBI,
         {"blast_validation": False}),
        ("consensus_cases|barcode99", "consensus_cases", "barcode99", [], NCBI, {}),
        ("missing_folder", None, ALL, [], NCBI, {}),
    ]
    return out


def texts(node):
    """The texts of a component tree in document order."""
    if node is None:
        return []
    if isinstance(node, (str, int, float)):
        return [str(node)] if str(node) != "" else []
    if isinstance(node, (list, tuple)):
        return [t for child in node for t in texts(child)]
    return texts(getattr(node, "children", None))


def _find(node, component_id):
    if getattr(node, "id", None) == component_id:
        return node
    children = getattr(node, "children", None)
    for child in children if isinstance(children, (list, tuple)) else [children]:
        if child is not None and not isinstance(child, (str, int, float)):
            found = _find(child, component_id)
            if found is not None:
                return found
    return None


def _callbacks():
    app = make_callback_app(validation_tab.register_validation_callbacks)
    return {
        "store": get_callback_fn(app, "consensus-data-store.data"),
        "empty": get_callback_fn(app, "consensus-empty-message"),
        "selector": get_callback_fn(app, "consensus-species-selector"),
        "stats": get_callback_fn(app, "consensus-stats-container"),
        "download": get_callback_fn(app, "download-consensus-fasta"),
    }


def _download(fns, value, store):
    data, toast = fns["download"](1, value, store)
    if isinstance(data, dict):
        return {"filename": data["filename"], "type": data["type"],
                "length": len(data["content"])}
    return {"toast": {"title": toast["title"], "message": toast["message"],
                      "color": toast["color"]}}


def record_case(fns, results, sample, config):
    clear_all_loader_caches()
    with patch.object(validation_tab, "ctx", MagicMock(triggered_id="results-fingerprint")):
        store, _stamp = fns["store"]({"fp": "x", "ts": 1.0}, sample, 1, None, config)
    hidden_style, controls_style = fns["empty"](store)
    options, value = fns["selector"](store, None)
    entries = {}
    for option in options:
        if option.get("disabled"):
            continue
        entries[option["value"]] = {
            "stats": texts(fns["stats"](option["value"], store)),
            "download": _download(fns, option["value"], store),
        }
    rec = {
        "results": store.get("results"),
        "empty": {"visible": hidden_style.get("display") != "none",
                  "controls_visible": controls_style.get("display") != "none"},
        "selector": {"options": options, "value": value},
        "entries": entries,
        "nothing_selected": _download(fns, None, store),
    }
    if results is not None:
        rec = json.loads(json.dumps(rec).replace(str(results), "<RESULTS>"))
    return rec


def main():
    fns = _callbacks()
    tab = validation_layout._create_consensus_tab()
    out = {"layout_empty_texts": texts(_find(tab, "consensus-empty-message"))}
    with tempfile.TemporaryDirectory() as tmp:
        folders = {}
        for name, (writer, _samples) in CONSENSUS_TREES.items():
            folders[name] = os.path.join(tmp, name, "results")
            writer(folders[name])
        for case, tree, sample, entries, flags, overrides in cases():
            results = folders[tree] if tree else "/no/such/nanometa/results"
            with patch.object(wm_module, "_watchlist_manager",
                              build_watchlist_manager(list(entries))), \
                    patch("nanometa_live.core.taxonomy.taxid_mapping.get_mapping_collection",
                          lambda: None), \
                    patch("nanometa_live.core.taxonomy.database_profile."
                          "loaded_database_flags", lambda: dict(flags)):
                out[case] = record_case(fns, folders.get(tree), sample,
                                        config_for(results, **overrides))
    (HERE / "oracle.json").write_text(json.dumps(out, indent=1, sort_keys=True) + "\n")
    print(f"Recorded {len(out) - 1} cases into {HERE / 'oracle.json'}")


if __name__ == "__main__":
    main()
