"""Record the Dash Taxonomy tab's figures as the oracle of the Taxonomy view.

Run once, before plan 3d Task 4 changed the chart builders, from the
repository root::

    python tests/fixtures/taxonomy_oracle/record_oracle.py

For every tree of ``tests/taxonomy_trees.TREES`` it calls Dash's
``update_classification_plot`` (as registered by
``register_classification_callbacks``) over both views, the presets
``standard``, ``full`` and ``subspecies_focus``, the caps 10 and 0 and the
colours ``lineage`` and ``tableau``, at a minimum of 10 reads, all four
domains and the automatic height, and writes the figure as plotly's JSON
(``plotly.io.to_json(fig, engine="json")`` parsed back) to
``<tree>.json``. Do not run it again after Task 7, which makes the callback
render the view: the record would then compare the view with itself.
"""
import json
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch

import plotly.io as pio

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2]))

from nanometa_live.app.tabs import classification_tab  # noqa: E402
from nanometa_live.core.utils.loader_utils import clear_all_loader_caches  # noqa: E402
from nanometa_live.core.watchlist import watchlist_manager as wm_module  # noqa: E402
from nanometa_live.viewmodels.taxonomy import TAXONOMY_PRESETS  # noqa: E402
from tests.dash_test_utils import get_callback_fn, make_callback_app  # noqa: E402
from tests.organism_trees import build_watchlist_manager  # noqa: E402
from tests.taxonomy_trees import TREES, config_for  # noqa: E402

VIEWS = ("sankey", "sunburst")
PRESETS = ("standard", "full", "subspecies_focus")
CAPS = ("10", "0")
COLOURS = ("lineage", "tableau")
MIN_READS = 10
DOMAINS = ["Bacteria", "Archaea", "Eukaryota", "Viruses"]


def case_name(view, preset, cap, colour):
    return f"{view}|{preset}|{cap}|{colour}"


def _callback():
    app = make_callback_app(classification_tab.register_classification_callbacks)
    return get_callback_fn(app, "classification-plot.figure")


def record_tree(name, writer, sample, fn):
    out = {}
    with tempfile.TemporaryDirectory() as tmp:
        results = os.path.join(tmp, "results")
        entries = writer(results)
        clear_all_loader_caches()
        manager = build_watchlist_manager(entries)
        ctx = MagicMock(triggered_prop_ids={"results-fingerprint.data": "results-fingerprint"},
                        triggered_id="results-fingerprint")
        with patch.object(wm_module, "_watchlist_manager", manager), \
                patch("nanometa_live.core.taxonomy.taxid_mapping.get_mapping_collection",
                      lambda: None), \
                patch.object(classification_tab, "ctx", ctx):
            for i, (view, preset, cap, colour) in enumerate(
                    (v, p, c, k) for v in VIEWS for p in PRESETS
                    for c in CAPS for k in COLOURS):
                figure, _info, _style = fn(
                    f"{name}-{i}", None, view, sample, list(TAXONOMY_PRESETS[preset]),
                    preset, colour, cap, "auto", list(DOMAINS), None, None,
                    "classification-tab", MIN_READS, config_for(results), {})
                out[case_name(view, preset, cap, colour)] = json.loads(
                    pio.to_json(figure, engine="json"))
    clear_all_loader_caches()
    return out


def write(path, cases):
    lines = [f"{json.dumps(k)}: {json.dumps(v, sort_keys=True)}" for k, v in cases.items()]
    path.write_text("{\n" + ",\n".join(lines) + "\n}\n", encoding="utf-8")


def main():
    fn = _callback()
    for name, (writer, sample) in TREES.items():
        write(HERE / f"{name}.json", record_tree(name, writer, sample, fn))


if __name__ == "__main__":
    main()
