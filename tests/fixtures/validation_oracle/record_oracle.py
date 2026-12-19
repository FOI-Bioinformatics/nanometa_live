"""Record Dash's Validation tab (sequence matching) as the oracle of the view.

Run once, before plan 3e Task 2 changed any Dash helper, from the repository
root::

    python tests/fixtures/validation_oracle/record_oracle.py

For every tree of ``tests/validation_trees.TREES`` (and the cases listed in
``CASES``) it builds the store with ``build_validation_store`` and calls the
registered callbacks of the BLAST sub-tab on it: the summary
(``update_blast_summary``), the empty state (``update_blast_empty_state``),
the cards in their default order (``update_blast_cards`` with filter "all",
sort "percent_validated", all shown), the identity chart
(``update_blast_identity_plot``) and the table (``update_blast_table``). A
component is recorded as the list of its texts in document order. The store's
run-wide ``summary`` lists its samples in set order and is recorded sorted.

The watchlist is an empty loaded manager and no taxid mapping collection is
loaded, so a diagnosis without results reads "No watchlist organisms are
enabled". Do not run it again after Task 8, which makes the callbacks render
the view: the record would then compare the view with itself.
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
from tests.validation_trees import TREES, config_for  # noqa: E402

ALL = "All Samples"


def cases():
    """(case name, tree, sample, batch, config overrides). The tree None is a
    folder that does not exist."""
    out = []
    for name, (_writer, samples, method) in TREES.items():
        out.append((f"{name}|{ALL}", name, ALL, None, {"validation_method": method}))
        for sample in samples:
            out.append((f"{name}|{sample}", name, sample, None,
                        {"validation_method": method}))
    out.append(("synthetic|batch1", "synthetic", ALL, "1", {"validation_method": "both"}))
    out.append(("synthetic|disabled", "synthetic", ALL, None,
                {"validation_method": "both", "blast_validation": False}))
    out.append(("missing_folder", None, ALL, None, {"validation_method": "both"}))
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


def figure_record(fig):
    fig = fig.to_plotly_json() if hasattr(fig, "to_plotly_json") else fig
    data = fig.get("data") or []
    layout = fig.get("layout") or {}
    record = {"annotations": [a.get("text") for a in layout.get("annotations") or []],
              "shapes_y": [s.get("y0") for s in layout.get("shapes") or []]}
    if data:
        bar = data[0]
        err = bar.get("error_y") or {}
        record.update({
            "x": list(bar.get("x") or []), "y": list(bar.get("y") or []),
            "text": list(bar.get("text") or []),
            "colors": list(bar.get("marker", {}).get("color") or []),
            "err_plus": list(err.get("array") or []),
            "err_minus": list(err.get("arrayminus") or []),
            "err_visible": err.get("visible"),
            "customdata": [list(c) for c in bar.get("customdata") or []],
            "hovertemplate": bar.get("hovertemplate"),
            "yaxis_range": list((layout.get("yaxis") or {}).get("range") or []),
        })
    return record


def _callbacks():
    app = make_callback_app(validation_tab.register_validation_callbacks)
    return {
        "summary": get_callback_fn(app, "blast-summary-container"),
        "empty": get_callback_fn(app, "blast-empty-message"),
        "cards": get_callback_fn(app, "blast-results-container"),
        "chart": get_callback_fn(app, "blast-identity-plot"),
        "table": get_callback_fn(app, "blast-stats-table"),
    }


def _jsonable(value):
    return json.loads(json.dumps(value, default=list))


def record_case(fns, results, sample, batch, config):
    clear_all_loader_caches()
    store = build_validation_store(config, {"running": False}, sample, batch)
    store = _jsonable(store)
    if isinstance(store.get("summary"), dict) and "samples" in store["summary"]:
        store["summary"]["samples"] = sorted(store["summary"]["samples"])
    style, empty_children, section = fns["empty"](store, config)
    cards = fns["cards"](store, "all", "percent_validated", True)
    card_list = getattr(cards, "children", None)
    if isinstance(card_list, list):
        card_texts = [texts(c) for c in card_list]
    else:
        card_texts = texts(cards)
    rec = {
        "store": store,
        "summary": texts(fns["summary"](store)),
        "empty": {"visible": style.get("display") != "none",
                  "texts": texts(empty_children),
                  "results_visible": section.get("display") != "none"},
        "cards": card_texts,
        "chart": figure_record(fns["chart"](store)),
        "table": _jsonable(fns["table"](store)),
    }
    if results is not None:
        rec = json.loads(json.dumps(rec).replace(str(results), "<RESULTS>"))
    return rec


def main():
    fns = _callbacks()
    out = {}
    with tempfile.TemporaryDirectory() as tmp:
        folders = {}
        for name, (writer, _samples, _method) in TREES.items():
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
