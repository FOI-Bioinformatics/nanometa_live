"""Record Dash's Genome Coverage sub-tab as the oracle of the coverage section.

Run once, before plan 3f changed any Dash coverage helper, from the
repository root::

    python tests/fixtures/validation_coverage_oracle/record_oracle.py

For every tree of ``tests/validation_trees.COVERAGE_TREES`` (and the cases
listed in ``cases``) it builds the store with ``build_validation_store`` and
calls the registered callbacks of the Genome Coverage sub-tab on it: the
summary (``update_coverage_summary``), the empty state
(``update_coverage_empty_state``), the cards in their order with every card
shown (``update_coverage_cards``), the selector's options and default value
(``populate_coverage_selector`` with no current value) and the export
(``export_coverage_report``, its CSV text). A component is recorded as the
list of its texts in document order.

The watchlist is an empty loaded manager and no taxid mapping collection is
loaded. Do not run it again after Task 8 of plan 3f, which makes the
callbacks render the coverage section: the record would then compare the
section with itself.
"""
import json
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2]))

from nanometa_live.app.tabs import validation_tab  # noqa: E402
from nanometa_live.app.tabs.validation_tab_helpers import build_validation_store  # noqa: E402
from nanometa_live.core.utils.loader_utils import clear_all_loader_caches  # noqa: E402
from nanometa_live.core.watchlist import watchlist_manager as wm_module  # noqa: E402
from tests.dash_test_utils import get_callback_fn, make_callback_app  # noqa: E402
from tests.organism_trees import build_watchlist_manager  # noqa: E402
from tests.validation_trees import COVERAGE_TREES, config_for  # noqa: E402

ALL = "All Samples"


def cases():
    """(case name, tree, sample, batch, config overrides). The tree None is a
    folder that does not exist."""
    out = []
    for name, (_writer, samples, method) in COVERAGE_TREES.items():
        out.append((f"{name}|{ALL}", name, ALL, None, {"validation_method": method}))
        for sample in samples:
            out.append((f"{name}|{sample}", name, sample, None,
                        {"validation_method": method}))
    out += [
        ("synthetic|batch1", "synthetic", ALL, "1", {"validation_method": "both"}),
        ("synthetic|disabled", "synthetic", ALL, None,
         {"validation_method": "both", "blast_validation": False}),
        ("synthetic|disabled|blast", "synthetic", ALL, None,
         {"validation_method": "blast", "blast_validation": False}),
        ("synthetic|barcode99", "synthetic", "barcode99", None,
         {"validation_method": "both"}),
        ("synthetic|barcode99|blast", "synthetic", "barcode99", None,
         {"validation_method": "blast"}),
        ("synthetic|method_blast", "synthetic", ALL, None, {"validation_method": "blast"}),
        ("gtdb|blast", "gtdb", ALL, None, {"validation_method": "blast"}),
        ("gtdb|minimap2", "gtdb", ALL, None, {"validation_method": "minimap2"}),
        ("missing_folder", None, ALL, None, {"validation_method": "both"}),
        ("missing_folder|blast", None, ALL, None, {"validation_method": "blast"}),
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


def _callbacks():
    app = make_callback_app(validation_tab.register_validation_callbacks)
    return {
        "summary": get_callback_fn(app, "coverage-summary-container"),
        "empty": get_callback_fn(app, "coverage-empty-message"),
        "cards": get_callback_fn(app, "coverage-results-container"),
        "selector": get_callback_fn(app, "coverage-species-selector",
                                    input_contains="validation-data-store"),
        "export": get_callback_fn(app, "download-coverage-report"),
    }


def _jsonable(value):
    return json.loads(json.dumps(value, default=list))


def _card_texts(cards):
    card_list = getattr(cards, "children", None)
    if isinstance(card_list, list):
        return [texts(c) for c in card_list]
    return texts(cards)


def record_case(fns, results, sample, batch, config):
    clear_all_loader_caches()
    store = _jsonable(build_validation_store(config, {"running": False}, sample, batch))
    style, empty_children, controls = fns["empty"](store, config)
    options, value = fns["selector"](store, None)
    download, _toast = fns["export"](1, store, config)
    rec = {
        "results": store.get("results"),
        "summary": texts(fns["summary"](store)),
        "empty": {"visible": style.get("display") != "none",
                  "texts": texts(empty_children),
                  "controls_visible": controls.get("display") != "none"},
        "cards": _card_texts(fns["cards"](store, True)),
        "selector": {"options": _jsonable(options), "value": value},
        "csv": download.get("content") if isinstance(download, dict) else None,
    }
    if results is not None:
        rec = json.loads(json.dumps(rec).replace(str(results), "<RESULTS>"))
    return rec


def main():
    fns = _callbacks()
    out = {}
    with tempfile.TemporaryDirectory() as tmp:
        folders = {}
        for name, (writer, _samples, _method) in COVERAGE_TREES.items():
            folders[name] = os.path.join(tmp, name, "results")
            writer(folders[name])
        manager = build_watchlist_manager([])
        with patch.object(wm_module, "_watchlist_manager", manager), \
                patch("nanometa_live.core.taxonomy.taxid_mapping.get_mapping_collection",
                      lambda: None):
            for case, tree, sample, batch, overrides in cases():
                results = folders[tree] if tree else "/no/such/nanometa/results"
                config = config_for(results, **overrides)
                out[case] = record_case(fns, folders.get(tree), sample, batch, config)
    clear_all_loader_caches()
    lines = [f"{json.dumps(k)}: {json.dumps(v, sort_keys=True)}" for k, v in out.items()]
    (HERE / "oracle.json").write_text("{\n" + ",\n".join(lines) + "\n}\n", encoding="utf-8")


if __name__ == "__main__":
    main()
