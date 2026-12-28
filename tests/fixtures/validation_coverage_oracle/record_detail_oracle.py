"""Record Dash's coverage plots and statistics as the oracle of the coverage detail.

Run once, before plan 3f changed any Dash coverage helper (Task 3 records
it before ``_load_real_coverage`` calls ``paf_path_for``), from the
repository root::

    python tests/fixtures/validation_coverage_oracle/record_detail_oracle.py

It writes ``tests/validation_trees.write_coverage_pafs`` (the synthetic tree,
whose whole-genome PAF is barcode01/1773 with two batch PAFs and whose
amplicon PAF is barcode05/263, plus a draft assembly, a small reference, a
two-copy amplicon, a PAF below the MAPQ filter and an on-demand PAF) and
calls the registered callback ``update_coverage_plots`` for every case in
``CASES``. A figure is recorded as its series, titles, axis titles, x-range
and annotation texts; the depth plot's below-threshold trace as the x-ranges
of its runs of points; the statistics as (label, value, tooltip) with the
interpretation's colour and text and the caveat. Floats are rounded to 6
decimals; an evenly spaced x as {start, step, count}. A case whose name
holds "|depth" differs from its base case by the threshold only, so its
depth series (x and y) is not recorded again.

Do not run it again after Task 8 of plan 3f, which makes the callback
render the coverage detail: the record would then compare the detail with
itself.
"""
import json
import math
import os
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2]))

from nanometa_live.app.tabs import validation_tab  # noqa: E402
from nanometa_live.core.utils.loader_utils import clear_all_loader_caches  # noqa: E402
from tests.dash_test_utils import get_callback_fn, make_callback_app  # noqa: E402
from tests.validation_trees import config_for, write_coverage_pafs  # noqa: E402

#: (case name, selector key, min_mapq, depth threshold, batch id)
CASES = [
    ("wgs", "barcode01_1773", 0, 10, None),
    ("wgs|depth5", "barcode01_1773", 0, 5, None),
    ("wgs|depth50", "barcode01_1773", 0, 50, None),
    ("wgs|mapq30", "barcode01_1773", 30, 10, None),
    ("wgs|batch1", "barcode01_1773", 0, 10, "1"),
    ("wgs|batch2", "barcode01_1773", 0, 10, "2"),
    ("amplicon", "barcode05_263", 0, 10, None),
    ("amplicon|depth400", "barcode05_263", 0, 400, None),
    ("amplicon|mapq50", "barcode05_263", 50, 10, None),
    ("multicontig", "barcode03_1280", 0, 10, None),
    ("multicontig|mapq40", "barcode03_1280", 40, 10, None),
    ("small", "barcode04_562", 0, 10, None),
    ("small|depth3", "barcode04_562", 0, 3, None),
    ("multicopy", "barcode02_1639", 0, 10, None),
    ("on_demand", "barcode04_1280", 0, 10, None),
    ("filtered", "barcode05_562", 10, 10, None),
    ("no_paf", "barcode09_562", 0, 10, None),
    ("no_batch_paf", "barcode05_263", 0, 10, "1"),
]


def _num(v):
    v = float(v)
    return None if math.isnan(v) else round(v, 6)


def _runs(xs, ys):
    """x-ranges of the runs of points whose y is not NaN."""
    runs, start, last = [], None, None
    for x, y in zip(xs, ys):
        if y is None or (isinstance(y, float) and math.isnan(y)):
            if start is not None:
                runs.append([start, last])
                start = None
            continue
        if start is None:
            start = float(x)
        last = float(x)
    if start is not None:
        runs.append([start, last])
    return runs


def _xs(values):
    xs = [_num(v) for v in values]
    if len(xs) > 2:
        step = xs[1] - xs[0]
        if all(xs[i + 1] - xs[i] == step for i in range(len(xs) - 1)):
            return {"start": xs[0], "step": step, "count": len(xs)}
    return xs


def _title(fig, axis=None):
    obj = fig.layout if axis is None else getattr(fig.layout, axis)
    return obj.title.text if obj.title is not None else None


def _figure(fig, below=False, series=True):
    rec = {
        "title": _title(fig), "x_title": _title(fig, "xaxis"),
        "y_title": _title(fig, "yaxis"),
        "x_range": list(fig.layout.xaxis.range) if fig.layout.xaxis.range else None,
        "annotations": [a.text for a in fig.layout.annotations],
        "shapes": [{"x0": _num(s.x0) if s.x0 is not None else None,
                    "y0": _num(s.y0) if s.y0 is not None else None}
                   for s in fig.layout.shapes],
    }
    if fig.data:
        trace = fig.data[0]
        if series:
            rec["x"] = _xs(trace.x)
            rec["y"] = [_num(v) for v in trace.y]
        if below and len(fig.data) > 1:
            rec["below_name"] = fig.data[1].name
            rec["below"] = _runs(fig.data[1].x, list(fig.data[1].y))
    return rec


def _stats(div):
    children = getattr(div, "children", None)
    if not isinstance(children, list):  # the no-data alert
        return {"alert": getattr(div, "children", None),
                "alert_color": getattr(div, "color", None)}
    row, interp, *rest = children
    items = []
    for col in row.children:
        inner = col.children
        small, strong = inner.children
        items.append([small.children, strong.children, inner.title])
    caveat = rest[0].children[1].children if rest else None
    return {"items": items, "interpretation_color": interp.color,
            "interpretation_text": interp.children[1].children, "caveat": caveat}


def record(fn, case, key, mapq, depth, batch, config):
    clear_all_loader_caches()
    view_mode = "batch" if batch else "cumulative"
    depth_fig, cum_fig, hist_fig, stats, _style = fn(key, mapq, depth, view_mode, batch,
                                                     config)
    return {
        "depth": _figure(depth_fig, below=True, series="|depth" not in case),
        "cumulative": _figure(cum_fig),
        "histogram": _figure(hist_fig),
        "stats": _stats(stats),
    }


def main():
    app = make_callback_app(validation_tab.register_validation_callbacks)
    fn = get_callback_fn(app, "coverage-depth-plot")
    out = {}
    with tempfile.TemporaryDirectory() as tmp:
        results = os.path.join(tmp, "results")
        write_coverage_pafs(results)
        config = config_for(results)
        for case, key, mapq, depth, batch in CASES:
            out[case] = record(fn, case, key, mapq, depth, batch, config)
    clear_all_loader_caches()
    lines = [f"{json.dumps(k)}: {json.dumps(v, sort_keys=True)}" for k, v in out.items()]
    (HERE / "detail_oracle.json").write_text("{\n" + ",\n".join(lines) + "\n}\n",
                                             encoding="utf-8")


if __name__ == "__main__":
    main()
