"""Record Dash's Configuration form as the oracle of the configuration view.

Run once, before plan 4b's field registry changed any Dash Configuration
code (Task 2), from the repository root::

    python tests/fixtures/configuration_oracle/record_oracle.py

It records, from the Dash code as it stands:

- ``form``: for each of the 45 form widgets of ``CONFIG_FORM_FIELDS``, what
  ``create_config_form`` draws: the widget's component type and properties
  (type, min, max, step, value, placeholder, options, multi), the label's
  texts and badges, whether it is marked required, the help text, the
  tooltip and the group (card or Advanced section) it sits in;
- ``loader``: the value ``initialize_form_from_config`` gives each widget
  for the configurations of ``CONFIGS`` (default, populated, legacy values
  the loader coerces, a local and a repository-URL pipeline source);
- ``modes``: what ``sync_incremental_switch_to_mode``,
  ``toggle_sample_name_field`` and ``toggle_pipeline_source_fields`` return
  for each processing mode, sample handling and source type;
- ``feedback``: the icon class, sentence and sentence class of the path
  feedback callbacks (input folder, database, results folder, local
  pipeline path) and the sample-handling auto-detect line, for the path
  scenarios of ``_scenarios``;
- ``negative_controls``: the options ``populate_negative_control_options``
  offers for the cases of ``NEGATIVE_CONTROL_CASES``.

Folder paths are written as ``<root>``. Do not run it again after Task 2:
the Dash form then reads its words from the registry, and the record would
compare the registry with itself.
"""
import json
import os
import re
import sys
import tempfile
from pathlib import Path
from unittest.mock import MagicMock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2]))
sys.path.insert(0, str(HERE.parents[1]))

import dash_bootstrap_components as dbc  # noqa: E402
from dash import Dash, dcc, html, no_update  # noqa: E402

from nanometa_live.app.components.config_form import create_config_form  # noqa: E402
from nanometa_live.app.tabs.config_field_registry import CONFIG_FORM_FIELDS  # noqa: E402
from nanometa_live.app.tabs.config_tab import register_config_callbacks  # noqa: E402
from nanometa_live.core.workflow.backend_manager import BackendManager  # noqa: E402
from tests.dash_test_utils import get_callback_fn  # noqa: E402

ORACLE = HERE / "oracle.json"
ROOT_TOKEN = "<root>"
WIDGETS = [cid for cid, _ in CONFIG_FORM_FIELDS]


def texts(node):
    """The texts of a component tree in document order."""
    if node is None:
        return []
    if isinstance(node, (str, int, float)):
        return [str(node)] if str(node) != "" else []
    if isinstance(node, (list, tuple)):
        return [t for child in node for t in texts(child)]
    return texts(getattr(node, "children", None))


def _children(node):
    kids = getattr(node, "children", None)
    if kids is None:
        return []
    return list(kids) if isinstance(kids, (list, tuple)) else [kids]


def _walk(node, ancestors=()):
    """(node, ancestors) for every component under ``node``."""
    if node is None or isinstance(node, (str, int, float)):
        return
    yield node, ancestors
    for child in _children(node):
        yield from _walk(child, ancestors + (node,))


def _group_of(ancestors):
    for node in reversed(ancestors):
        if isinstance(node, dbc.AccordionItem):
            return node.title
        if isinstance(node, dbc.Card):
            for inner, _ in _walk(node):
                if isinstance(inner, html.H5):
                    return " ".join(texts(inner))
    return None


def _label_of(col, widget_id):
    for node, _ in _walk(col):
        if isinstance(node, dbc.Label) and getattr(node, "html_for", None) == widget_id:
            kids = _children(node)
            info = [k.id for k in kids if isinstance(k, html.I) and getattr(k, "id", None)]
            return {
                "texts": [k for k in kids if isinstance(k, str)],
                "badges": [" ".join(texts(k)) for k in kids if isinstance(k, dbc.Badge)],
                "required": any(isinstance(k, html.Span) and texts(k) == ["*"] for k in kids),
                "info": info[0] if info else None,
                "status_span": next((k.id for k in kids if isinstance(k, html.Span)
                                     and getattr(k, "id", None)), None),
            }
    return None


def _record_widget(form, widget_id):
    for node, ancestors in _walk(form):
        if getattr(node, "id", None) != widget_id:
            continue
        col = next(a for a in reversed(ancestors) if isinstance(a, dbc.Col))
        label = _label_of(col, widget_id)
        info_ids = [n.id for n, _ in _walk(col)
                    if isinstance(n, html.I) and getattr(n, "id", None)]
        tooltips = {n.target: " ".join(texts(n)) for n, _ in _walk(col)
                    if isinstance(n, dbc.Tooltip)}
        tooltip = next((tooltips[i] for i in info_ids if i in tooltips), None)
        helps = [n for n, _ in _walk(col) if isinstance(n, dbc.FormText)]
        badges = (label or {}).get("badges") or [
            " ".join(texts(n)) for n, _ in _walk(col) if isinstance(n, dbc.Badge)]
        props = {}
        for prop in ("type", "min", "max", "step", "value", "placeholder",
                     "options", "multi", "debounce", "persistence",
                     "persistence_type", "clearable", "label"):
            value = getattr(node, prop, None)
            if value is not None:
                props[prop] = value
        return {
            "component": type(node).__name__,
            "props": props,
            "label_texts": (label or {}).get("texts"),
            "badges": badges,
            "required": bool((label or {}).get("required")),
            "help": "".join(texts(helps[0])) if helps else None,
            "help_id": getattr(helps[0], "id", None) if helps else None,
            "tooltip": tooltip,
            "group": _group_of(ancestors),
            "col_id": getattr(col, "id", None),
        }
    raise AssertionError(f"widget {widget_id} not found")


def _value(value):
    return None if value is no_update else value


def _component(value):
    """A returned component as {icon, text, class}: the icon's class, the
    text and the text element's class."""
    if value in (None, "", no_update):
        return None
    if isinstance(value, html.I):
        return {"icon": value.className, "text": None, "class": None}
    icons = [n.className for n, _ in _walk(value) if isinstance(n, html.I)]
    return {"icon": icons[0] if icons else None,
            "text": "".join(texts(value)),
            "class": getattr(value, "className", None)}


def _config(data_dir, **values):
    from nanometa_live.core.config.config_loader import default_config
    config = default_config()
    config.pop("timestamp", None)
    config["data_dir"] = data_dir
    config["genome_cache_dir"] = ""
    config.update(values)
    return config


def configs(root):
    data = os.path.join(root, "data")
    return {
        "default": _config(data),
        "populated": _config(
            data,
            analysis_name="Patient 0042 blood",
            nanopore_output_directory=os.path.join(root, "input"),
            kraken_db=os.path.join(root, "db"),
            results_dir_override=os.path.join(root, "results"),
            update_interval_seconds=20, realtime_timeout_minutes=None,
            default_reads_per_level=5, kraken_memory_mapping=False,
            blast_validation=False, validation_method="both",
            minimap2_preset="map-hifi", minimap2_min_mapq=20,
            e_val_cutoff=0.001, genome_cache_dir=os.path.join(root, "genomes"),
            max_cpus=4, gui_port=8061, pipeline_profile="docker",
            pipeline_source="remote:master", processing_mode="realtime",
            sample_handling="single_sample", sample_name="s1",
            negative_control_samples=["barcode16", "barcode17"],
            qc_tool="filtlong", skip_nanoplot=True,
            kraken2_enable_incremental=False, batch_chunking=False,
            enable_krona_plots=True, enable_nanopore_stats_mqc=True,
            chopper_minlength=100, chopper_quality=7, chopper_maxlength=5000,
            filtlong_min_length=250, validation_identity_threshold=80.0,
            kraken2_confidence=0.1, kraken2_minimum_hit_groups=2,
            max_file_age_minutes=1440, min_reads_for_validation=25,
            enable_assembly=True, assembler="flye", assembly_scope="targeted",
            assembly_min_depth=20.0, assembly_batch_interval=5,
            assembly_allow_low_depth=True),
        "legacy": _config(
            data, qc_tool="fastp", assembler="miniasm", minimap2_preset="sr",
            kraken_memory_mapping="--memory-mapping", blast_validation="no",
            assembly_scope="everything", negative_control_samples="barcode03",
            pipeline_source="main", chopper_maxlength=0),
        "local_source": _config(data, pipeline_source=os.path.join(root, "nanometanf")),
        "url_source": _config(
            data, pipeline_source="https://github.com/FOI-Bioinformatics/nanometanf"),
        "ssh_source": _config(
            data, pipeline_source="git@github.com:FOI-Bioinformatics/nanometanf.git"),
    }


def _scenarios(root):
    """Named paths for the feedback callbacks, created under ``root``."""
    p = {name: os.path.join(root, "paths", name) for name in (
        "dir", "file", "missing", "db_partial", "db_valid", "results_meta",
        "results_foreign", "results_empty", "pipeline_ok", "pipeline_no_main",
        "flat", "barcoded", "custom", "empty_input")}
    for name in ("dir", "db_partial", "db_valid", "results_empty", "pipeline_ok",
                 "pipeline_no_main", "flat", "barcoded", "custom", "empty_input"):
        os.makedirs(p[name], exist_ok=True)
    Path(p["file"]).write_text("x")
    Path(p["db_partial"], "hash.k2d").write_text("x")
    for name in ("hash.k2d", "opts.k2d", "taxo.k2d"):
        Path(p["db_valid"], name).write_text("x")
    for name in ("results_meta", "results_foreign"):
        os.makedirs(os.path.join(p[name], "kraken2"), exist_ok=True)
        Path(p[name], "kraken2", "a.kraken2.report.txt").write_text("x")
    Path(p["results_meta"], BackendManager.RUN_METADATA_FILENAME).write_text("{}")
    Path(p["pipeline_ok"], "main.nf").write_text("x")
    for name in ("a.fastq.gz", "b.fastq"):
        Path(p["flat"], name).write_text("x")
    for bc in ("barcode01", "barcode02"):
        os.makedirs(os.path.join(p["barcoded"], bc), exist_ok=True)
        Path(p["barcoded"], bc, "r.fastq.gz").write_text("x")
    os.makedirs(os.path.join(p["custom"], "Zymo"), exist_ok=True)
    Path(p["custom"], "Zymo", "r.fastq").write_text("x")
    p["empty"] = ""
    p["blank"] = "   "
    return p


NEGATIVE_CONTROL_CASES = {
    "nothing": ([], [], ""),
    "samples_only": (["All Samples", "barcode02", "barcode01"], [], ""),
    "saved_only": ([], ["barcode16"], ""),
    "scalar_saved": ([], "barcode16", ""),
    "union": (["All Samples", "barcode02"], ["barcode16", "barcode02"], "barcoded"),
    "input_only": (None, None, "custom"),
}


def main():
    form = create_config_form()
    out = {"widgets": WIDGETS,
           "form": {w: _record_widget(form, w) for w in WIDGETS},
           "loader": {}, "modes": {}, "feedback": {}, "negative_controls": {}}
    backend = MagicMock()
    backend.detect_existing_results.side_effect = BackendManager.detect_existing_results
    backend.read_run_metadata.side_effect = BackendManager.read_run_metadata
    app = Dash(__name__, suppress_callback_exceptions=True)
    register_config_callbacks(app, backend)
    load = get_callback_fn(app, "config-form-initialized.data",
                           input_contains="refresh-form-trigger")
    load_key = next(k for k, spec in app.callback_map.items()
                    if "analysis-name-input.value" in k
                    and "config-form-initialized.data" in k
                    and any(i.get("id") == "refresh-form-trigger" for i in spec["inputs"]))
    loader_order = re.findall(r"([a-z0-9-]+)\.(?:value|data)", load_key)
    sync = get_callback_fn(app, "kraken2-incremental-help.children")
    sample_name = get_callback_fn(app, "sample-name-col.style")
    source = get_callback_fn(app, "pipeline-local-path-col.style")
    nano = get_callback_fn(app, "nanopore-dir-feedback.children")
    kraken = get_callback_fn(app, "kraken-db-feedback.children")
    results = get_callback_fn(app, "results-dir-feedback.children")
    pipeline = get_callback_fn(app, "pipeline-path-status.children")
    autodetect = get_callback_fn(app, "sample-handling-autodetect.children")
    negatives = get_callback_fn(app, "negative-controls-input.options")

    with tempfile.TemporaryDirectory() as tmp:
        root = os.path.realpath(tmp)
        for name, config in configs(root).items():
            values = load(1, config, None)
            out["loader"][name] = {"config": config,
                                   "values": dict(zip(loader_order, values))}
        for mode in ("batch", "realtime", None):
            for current in (True, False, None):
                out["modes"][f"sync:{mode}:{current}"] = list(sync(mode, current))
        for handling in ("single_sample", "per_file", "by_barcode", None):
            out["modes"][f"sample_name:{handling}"] = sample_name(handling)
        for kind in ("remote", "local", None):
            out["modes"][f"source:{kind}"] = list(source(kind))

        paths = _scenarios(root)
        for name, path in paths.items():
            status, feedback = nano(path)
            out["feedback"][f"nanopore:{name}"] = [_component(status), _component(feedback)]
            status, feedback = kraken(path)
            out["feedback"][f"kraken:{name}"] = [_component(status), _component(feedback)]
            status, feedback = results(path)
            out["feedback"][f"results:{name}"] = [_component(status), _component(feedback)]
            out["feedback"][f"pipeline:{name}"] = [_component(pipeline(path)), None]
            for mode in ("by_barcode", "single_sample"):
                out["feedback"][f"autodetect:{name}:{mode}"] = [
                    None, _component(autodetect(path, mode))]
        for name, (samples, selected, folder) in NEGATIVE_CONTROL_CASES.items():
            out["negative_controls"][name] = {
                "available": samples, "selected": selected,
                "input": folder and paths[folder],
                "options": negatives(samples, selected, folder and paths[folder]),
            }
        text = json.dumps(out).replace(root, ROOT_TOKEN)
    ORACLE.write_text(json.dumps(json.loads(text), indent=1, ensure_ascii=False) + "\n",
                      encoding="utf-8")
    print(f"wrote {ORACLE}: {len(out['form'])} widgets, {len(out['loader'])} "
          f"configurations, {len(out['feedback'])} feedback cases")


if __name__ == "__main__":
    main()
