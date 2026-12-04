"""The Configuration form's field registry, its view and its number grammars
(plan 4b, Task 2).

``viewmodels/configuration_fields.py`` is the one list of the form's 45
fields with Dash's words; ``viewmodels/configuration.py`` states the form a
configuration gives (``gather_configuration``) and the path feedback
sentences (``path_feedback``). The view is compared with Dash's form as it
was recorded before the registry existed
(``tests/fixtures/configuration_oracle/``), except the corrections C1, C3, C7
and C11 of the plan, the empty genome storage of CFG-04 (the owner's
answer of 2026-12-03) and the database tooltip, which named the database
download removed on 2026-12-04.
"""

import json
import os
import re
import subprocess
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

ROOT = Path(__file__).resolve().parents[1]
ORACLE = json.loads(
    (ROOT / "tests" / "fixtures" / "configuration_oracle" / "oracle.json").read_text())
FAKE_ROOT = "/nonexistent-nanometa-root"

#: The widgets whose words or values plan 4b corrects, and the correction.
CORRECTED_TOOLTIPS = {"min-reads-for-validation-input": "C1",
                      "update-interval-input": "C7",
                      # The database download was removed (2026-12-04).
                      "kraken-db-input": "no download"}
CORRECTED_HELP = {"gui-port-input": "C11"}


def _oracle_config(name, root=FAKE_ROOT):
    text = json.dumps(ORACLE["loader"][name]["config"]).replace("<root>", root)
    return json.loads(text)


def _oracle_value(name, widget, root=FAKE_ROOT):
    value = ORACLE["loader"][name]["values"][widget]
    return json.loads(json.dumps(value).replace("<root>", root))


def _fields(view):
    return {fv.key: fv for _group, fields in view.groups for fv in fields}


def _expected_text(spec, value):
    """The text of a Dash widget value: switches as booleans, a multi-select
    as a tuple, no value as "", a whole number without a point, a decimal as
    Python writes the float."""
    if spec.kind == "switch":
        return bool(value)
    if spec.kind == "multi":
        return tuple(value or ())
    if value is None or value == "":
        return ""
    if spec.kind in ("integer", "integer_or_empty"):
        return str(int(value)) if float(value).is_integer() else repr(float(value))
    if spec.kind == "decimal":
        return repr(float(value))
    return str(value)


def _label(record):
    if record["label_texts"] is None:
        return record["props"]["label"]
    return "".join(record["label_texts"]).strip()


# --------------------------------------------------------------------------- #
# The registry
# --------------------------------------------------------------------------- #

def test_the_registry_is_the_dash_forms_fields():
    from nanometa_live.app.tabs.config_field_registry import CONFIG_FORM_FIELDS
    from nanometa_live.viewmodels.configuration_fields import FIELDS

    assert len(FIELDS) == 45
    assert sorted(f.widget for f in FIELDS) == sorted(ORACLE["widgets"])
    assert len({f.key for f in FIELDS}) == 45
    # Dash's widget list is the registry's, keyword for keyword.
    assert CONFIG_FORM_FIELDS == tuple((f.widget, f.form_keyword) for f in FIELDS)
    for spec in FIELDS:
        record = ORACLE["form"][spec.widget]
        assert spec.label == _label(record), spec.widget
        assert spec.group == record["group"], spec.widget
        assert spec.badge == (record["badges"][0] if record["badges"] else None), spec.widget
        assert spec.required == record["required"], spec.widget
        assert spec.placeholder == record["props"].get("placeholder"), spec.widget
        if spec.widget not in CORRECTED_TOOLTIPS:
            assert spec.tooltip == record["tooltip"], spec.widget
        if spec.widget not in CORRECTED_HELP:
            assert spec.help == record["help"], spec.widget
        props = record["props"]
        assert spec.minimum == props.get("min"), spec.widget
        assert spec.maximum == props.get("max"), spec.widget
        assert spec.step == (None if props.get("step") in (None, "any") else props["step"])
        if props.get("options") is not None:
            assert spec.choices == tuple(
                (o["value"], o["label"]) for o in props["options"]), spec.widget


def test_every_registry_default_is_the_configured_default():
    from nanometa_live.core.config.config_loader import default_config
    from nanometa_live.viewmodels.configuration_fields import FIELDS

    defaults = default_config()
    for spec in FIELDS:
        if spec.kind == "source":
            continue
        if spec.key == "kraken_memory_mapping":
            assert spec.default is True     # the resolver's default; not in the config
            continue
        assert spec.default == defaults[spec.key], spec.key


# --------------------------------------------------------------------------- #
# The view against Dash's form
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("name", sorted(ORACLE["loader"]))
def test_the_view_states_what_dash_shows(name):
    from nanometa_live.viewmodels.configuration import gather_configuration
    from nanometa_live.viewmodels.configuration_fields import FIELDS, GROUPS

    config = _oracle_config(name)
    view = gather_configuration(config=config, status={}, samples=[], version="v1")
    assert [g for g, _ in view.groups] == list(GROUPS)
    fields = _fields(view)
    mode = config.get("processing_mode")
    sync = ORACLE["modes"][f"sync:{mode}:{_oracle_value(name, 'kraken2-incremental-input')}"]
    url_source = name in ("url_source", "ssh_source")
    for spec in FIELDS:
        fv = fields[spec.key]
        record = ORACLE["form"][spec.widget]
        if url_source and spec.key == "pipeline_local_path":
            # C3: Dash showed the URL as a local path; the view names it.
            assert (fv.label, fv.help) == ("Repository URL (from the configuration file)", None)
            continue
        assert fv.label == _label(record)
        assert (fv.minimum, fv.maximum) == (record["props"].get("min"),
                                            record["props"].get("max"))
        if spec.widget not in CORRECTED_TOOLTIPS:
            assert fv.tooltip == record["tooltip"], spec.widget
        expected = _expected_text(spec, _oracle_value(name, spec.widget))
        if spec.widget == "kraken2-incremental-input":
            # Dash shows the value the mode holds; the view sends the stored
            # value and the held one in by_mode (Task 7 review, I1).
            help_text, enabled = sync[2], not sync[1]
            assert (fv.help, fv.enabled) == (help_text, enabled)
            held = {s.mode: s.value for s in fv.by_mode}[mode or "batch"]
            assert (held if held is not None else fv.value_text) == sync[0]
        elif spec.widget == "batch-chunking-input":
            assert (fv.help, fv.enabled) == (sync[4], not sync[3])
        elif spec.widget not in CORRECTED_HELP:
            assert fv.help == record["help"], spec.widget
        if url_source and spec.key == "pipeline_source_type":
            expected = "url"            # C3: Dash read the URL as a local path
        if spec.key == "genome_cache_dir":
            # CFG-04 (the owner's answer of 2026-12-03): the configuration's
            # value, empty when it holds none; Dash filled in the data folder.
            expected = config.get("genome_cache_dir") or ""
        assert fv.value_text == expected, spec.widget
        if spec.kind == "choice" and spec.key != "validation_method":
            assert fv.options == spec.choices, spec.widget


@pytest.mark.parametrize("name", sorted(ORACLE["loader"]))
def test_dashs_form_loader_still_gives_the_recorded_values(name):
    """Dash's initialize_form_from_config now returns the view's form loader;
    every widget still shows what it showed when the oracle was recorded,
    except a repository-URL source, which shows as such (C3), and an empty
    genome storage, which stays empty (CFG-04, the owner's answer of
    2026-12-03)."""
    from dash import Dash
    from dash_test_utils import get_callback_fn
    from nanometa_live.app.tabs.config_tab import register_config_callbacks

    app = Dash(__name__, suppress_callback_exceptions=True)
    register_config_callbacks(app, MagicMock())
    load = get_callback_fn(app, "config-form-initialized.data",
                           input_contains="refresh-form-trigger")
    key = next(k for k, spec in app.callback_map.items()
               if "config-form-initialized.data" in k
               and any(i.get("id") == "refresh-form-trigger" for i in spec["inputs"]))
    order = re.findall(r"([a-z0-9-]+)\.(?:value|data)", key)
    got = dict(zip(order, load(1, _oracle_config(name), None)))
    expected = {w: _oracle_value(name, w) for w in ORACLE["loader"][name]["values"]}
    if name in ("url_source", "ssh_source"):
        expected["pipeline-source-type-input"] = "url"
    expected["genome-cache-dir-input"] = _oracle_config(name).get("genome_cache_dir") or ""
    assert got == expected


def test_the_view_shows_the_fields_dash_shows():
    from nanometa_live.viewmodels.configuration import gather_configuration

    for handling in ("single_sample", "per_file", "by_barcode"):
        view = gather_configuration(config=_oracle_config("default") | {
            "sample_handling": handling}, status={}, samples=[], version="v")
        shown = _fields(view)["sample_name"].shown
        assert shown == (ORACLE["modes"][f"sample_name:{handling}"]["display"] == "block")
    for name, kind in (("default", "remote"), ("local_source", "local")):
        fields = _fields(gather_configuration(
            config=_oracle_config(name), status={}, samples=[], version="v"))
        branch, local = ORACLE["modes"][f"source:{kind}"]
        assert fields["pipeline_branch"].shown == (branch["display"] == "block")
        assert fields["pipeline_local_path"].shown == (local["display"] == "block")


def test_the_view_states_the_derived_folder_the_mode_and_the_version():
    from nanometa_live.app.utils.outdir_resolution import resolve_run_outdir
    from nanometa_live.viewmodels.configuration import gather_configuration

    config = _oracle_config("default") | {"analysis_name": "Patient 7",
                                          "offline_mode": True}
    view = gather_configuration(config=config, status={}, samples=[], version="b-3")
    assert view.version == "b-3"
    assert view.derived_results_folder == resolve_run_outdir(config)
    assert view.offline is True
    assert (view.run_pinned, view.pinned_note) == (False, None)
    assert view.source_name == "Default Configuration"


def test_during_a_run_the_folders_are_pinned_and_said_so():
    from nanometa_live.viewmodels.configuration import RUN_PINNED_NOTE, gather_configuration

    config = _oracle_config("default") | {"results_output_directory": "/runs/a",
                                          "analysis_name": "Other"}
    view = gather_configuration(config=config, status={"running": True},
                                samples=[], version="v")
    assert view.run_pinned is True
    assert view.pinned_note == RUN_PINNED_NOTE
    assert view.derived_results_folder == "/runs/a"
    fields = _fields(view)
    for key in ("nanopore_output_directory", "results_dir_override"):
        assert fields[key].note, key
    assert fields["kraken_db"].note is None


# --------------------------------------------------------------------------- #
# The number grammars (Review Focus 4)
# --------------------------------------------------------------------------- #

def test_every_number_grammar_case():
    from nanometa_live.viewmodels.configuration_fields import (
        FIELD_BY_KEY, number_accepted, refusal_sentence, upper_bound)

    # The shared case file (written by scripts/dump_api_fixtures.py, which
    # tests/test_api_fixtures.py holds to what Python computes now).
    cases = json.loads((ROOT / "tests" / "fixtures" / "api"
                        / "rules.config_numbers.json").read_text())["cases"]
    assert {c["key"] for c in cases} == {
        f.key for f in FIELD_BY_KEY.values()
        if f.kind in ("integer", "integer_or_empty", "decimal")}
    for c in cases:
        ok, value, sentence = number_accepted(c["key"], c["text"])
        assert (ok, value, sentence) == (c["accepted"], c["value"], c["sentence"]), c
        spec = FIELD_BY_KEY[c["key"]]
        assert (c["kind"], c["minimum"], c["minimum_exclusive"], c["maximum"]) == (
            spec.kind, spec.minimum, spec.minimum_exclusive, upper_bound(spec))
        if not ok:
            assert sentence == refusal_sentence(spec)
            assert sentence.startswith(spec.label + " must be ")

    def case(key, text):
        return number_accepted(key, text)

    # The hand-typed texts of Review Focus 4, read as the grammar says.
    port = "gui_port"
    assert case(port, "1e3") == (False, None, case(port, "x")[2])
    assert case("update_interval_seconds", " 30 ") == (True, 30, None)
    assert case("update_interval_seconds", "30.0")[0] is False   # whole numbers only
    assert case("e_val_cutoff", "1e-2") == (True, 0.01, None)
    assert case("minimap2_min_mapq", "-0") == (True, 0, None)
    assert case("kraken2_confidence", "-0") == (True, 0.0, None)
    assert case("min_reads_for_validation", "9999999999")[0] is False
    assert case("min_reads_for_validation", "999999999") == (True, 999999999, None)
    assert case("chopper_quality", "abc")[0] is False
    assert case("chopper_quality", "")[0] is False
    assert case("max_cpus", "") == (True, None, None)
    assert case("max_cpus", " \t") == (True, None, None)
    assert case("chopper_quality", "１０")[0] is False    # full-width digits
    assert case("chopper_quality", " 10")[0] is False        # a space not stripped
    assert case("e_val_cutoff", "1e400")[0] is False              # not finite
    assert case("e_val_cutoff", None)[0] is False
    assert case("gui_port", "Dashboard Port")[2] == (
        "Dashboard Port must be a whole number from 1024 to 65535.")
    assert case("max_cpus", "0")[2] == (
        "CPU Cores must be empty or a whole number from 1 to 999999999.")
    # Task 3 fix round 1 (M1): the E-value's minimum is exclusive.
    assert case("e_val_cutoff", "2")[2] == (
        "Strictness Filter must be a number greater than 0 and at most 1.")


# --------------------------------------------------------------------------- #
# The corrections
# --------------------------------------------------------------------------- #

def test_c1_the_minimum_reads_default_is_the_configured_one():
    from dash_test_utils import get_callback_fn, make_callback_app
    from nanometa_live.app.components.config_form import create_config_form
    from nanometa_live.app.tabs import main_tab
    from nanometa_live.core.config.config_loader import default_config
    from nanometa_live.viewmodels.configuration_fields import FIELD_BY_KEY

    default = default_config()["min_reads_for_validation"]
    spec = FIELD_BY_KEY["min_reads_for_validation"]
    assert spec.default == default
    assert spec.tooltip.endswith(f"Default: {default}.")
    assert "50" not in spec.tooltip
    # Dash's widget starts from the default, not from 50.
    widget = _find(create_config_form(), "min-reads-for-validation-input")
    assert widget.value == default
    # The Organisms tab falls back to the same default.
    app = make_callback_app(main_tab.register_main_callbacks)
    fn = get_callback_fn(app, "main-results-rendered-fp")
    seen = {}

    def render(view, **kwargs):
        seen.update(kwargs)
        return (None,) * 9

    with patch.object(main_tab, "gather_organisms", return_value=MagicMock()), \
            patch.object(main_tab, "render_organisms", side_effect=render):
        fn({"n": 1}, "fp", 0, "All Samples", [], 20, 1, ["S"], {}, {}, {}, None)
    assert seen["min_reads_for_validation"] == default


URLS = ("https://github.com/FOI-Bioinformatics/nanometanf",
        "http://git.example.org/nanometanf.git",
        "ssh://git@github.com/FOI-Bioinformatics/nanometanf.git",
        "git@github.com:FOI-Bioinformatics/nanometanf.git")


def test_c3_a_repository_url_is_not_offered():
    """Start refuses a repository URL (validate_pipeline_source), so the form
    offers a remote branch or a local path only (fix round 1, I1)."""
    from nanometa_live.app.components.config_form import create_config_form
    from nanometa_live.viewmodels.configuration import gather_configuration
    from nanometa_live.viewmodels.configuration_fields import FIELD_BY_KEY

    offered = [("remote", "Remote (GitHub)"), ("local", "Local Path")]
    assert list(FIELD_BY_KEY["pipeline_source_type"].choices) == offered
    select = _find(create_config_form(), "pipeline-source-type-input")
    assert [(o["value"], o["label"]) for o in select.options] == offered
    for name in ("default", "local_source"):
        fields = _fields(gather_configuration(
            config=_oracle_config(name), status={}, samples=[], version="v"))
        assert list(fields["pipeline_source_type"].options) == offered


def test_c3_a_repository_url_source_round_trips():
    from nanometa_live.app.tabs.config_tab_helpers import _pipeline_source_from_form
    from nanometa_live.viewmodels.configuration import (
        URL_SOURCE_LABEL, URL_SOURCE_SENTENCE, gather_configuration, path_check)
    from nanometa_live.viewmodels.configuration_fields import (
        compose_pipeline_source, pipeline_source_parts)

    for url in URLS:
        kind, branch, location = pipeline_source_parts(url)
        assert (kind, location) == ("url", url)
        assert compose_pipeline_source(kind, branch, location) == url
        fields = _fields(gather_configuration(
            config=_oracle_config("default") | {"pipeline_source": url},
            status={}, samples=[], version="v"))
        kind_field, where = fields["pipeline_source_type"], fields["pipeline_local_path"]
        assert kind_field.value_text == "url"
        # The configured kind is stated, beside the two kinds offered.
        assert kind_field.options[-1] == ("url", URL_SOURCE_LABEL)
        assert len(kind_field.options) == 3
        # Its own label, no folder browser, and Python's sentence.
        assert (where.value_text, where.label) == (url, URL_SOURCE_LABEL)
        assert where.browse is False
        assert (where.note, where.note_level) == (URL_SOURCE_SENTENCE, "warning")
        assert where.shown and not fields["pipeline_branch"].shown
        check = path_check("pipeline_local_path", url)
        assert (check.level, check.sentence) == ("warning", URL_SOURCE_SENTENCE)
        # Dash's form gives the same source back.
        assert _pipeline_source_from_form(kind, branch, location) == url
    assert URL_SOURCE_SENTENCE == (
        "This pipeline source is a repository URL, which Start does not accept. "
        "Choose a branch or a local folder.")
    fields = _fields(gather_configuration(
        config=_oracle_config("local_source"), status={}, samples=[], version="v"))
    assert fields["pipeline_local_path"].label == "Local Pipeline Path"
    assert fields["pipeline_local_path"].browse is True
    assert fields["pipeline_local_path"].note is None
    assert fields["nanopore_output_directory"].browse is True
    assert fields["analysis_name"].browse is False
    for source, parts in (("remote:dev", ("remote", "dev", "")),
                          ("remote:master", ("remote", "master", "")),
                          ("main", ("remote", "master", "")),
                          ("local:/opt/nanometanf", ("local", "dev", "/opt/nanometanf")),
                          ("/opt/nanometanf", ("local", "dev", "/opt/nanometanf"))):
        assert pipeline_source_parts(source) == parts


def test_c3_dashs_form_shows_a_url_source_as_a_url():
    from dash import Dash
    from dash_test_utils import get_callback_fn
    from nanometa_live.app.tabs.config_tab import register_config_callbacks
    from nanometa_live.viewmodels.configuration import URL_SOURCE_LABEL

    app = Dash(__name__, suppress_callback_exceptions=True)
    register_config_callbacks(app, MagicMock())
    load = get_callback_fn(app, "config-form-initialized.data",
                           input_contains="refresh-form-trigger")
    key = next(k for k, spec in app.callback_map.items()
               if "config-form-initialized.data" in k
               and any(i.get("id") == "refresh-form-trigger" for i in spec["inputs"]))
    order = re.findall(r"([a-z0-9-]+)\.(?:value|data)", key)
    url = "https://github.com/FOI-Bioinformatics/nanometanf"
    values = dict(zip(order, load(1, _oracle_config("url_source"), None)))
    assert values["pipeline-source-type-input"] == "url"
    assert values["pipeline-local-path-input"] == url
    # The select names the configured kind while it is chosen, and offers
    # only a branch and a local path otherwise.
    options = get_callback_fn(app, "pipeline-source-type-input.options")
    assert options("url")[-1] == {"label": URL_SOURCE_LABEL, "value": "url"}
    assert [o["value"] for o in options("remote")] == ["remote", "local"]
    assert [o["value"] for o in options("local")] == ["remote", "local"]
    # Its status names the source as a repository URL, not a missing folder.
    status = get_callback_fn(app, "pipeline-path-status.children")
    assert "text-warning" in status(url).className


def test_c3_dashs_apply_keeps_a_url_source(tmp_path):
    form = _apply_form(tmp_path, "url", "git@github.com:FOI-Bioinformatics/nanometanf.git ")
    config, errors = form()
    assert errors == []
    assert config["pipeline_source"] == "git@github.com:FOI-Bioinformatics/nanometanf.git"
    # Choosing a branch or a local folder replaces it.
    assert _apply_form(tmp_path, "remote", "x")()[0]["pipeline_source"] == "remote:dev"
    local = tmp_path / "nanometanf"
    local.mkdir()
    assert _apply_form(tmp_path, "local", str(local))()[0]["pipeline_source"] == str(local)


def test_a_blank_repository_url_is_refused_like_a_blank_local_path(tmp_path):
    from nanometa_live.viewmodels.configuration import URL_SOURCE_REQUIRED
    for kind in ("url", "local"):
        config, errors = _apply_form(tmp_path, kind, "  ")()
        assert config is None
    config, errors = _apply_form(tmp_path, "url", "  ")()
    assert errors == [URL_SOURCE_REQUIRED]


def _apply_form(tmp_path, kind, location):
    from nanometa_live.app.tabs.config_field_registry import FORM_FIELD_KWARGS
    from tests.dash_test_utils import build_config_from_form

    inbox, db = tmp_path / "inbox", tmp_path / "db"
    inbox.mkdir(exist_ok=True)
    db.mkdir(exist_ok=True)
    for name in ("hash.k2d", "opts.k2d", "taxo.k2d"):
        (db / name).write_text("x")
    form = {kw: None for kw in FORM_FIELD_KWARGS} | {
        "nanopore_dir": str(inbox), "kraken_db": str(db),
        "processing_mode": "realtime", "pipeline_source_type": kind,
        "pipeline_branch": "dev", "pipeline_local_path": location}
    current = {"pipeline_source": "https://example.org/nanometanf",
               "data_dir": str(tmp_path / "data")}
    return lambda: build_config_from_form(current, **form)


def test_the_processing_mode_states_are_mode_states_only():
    """The registry carries no per-field list of modes that nothing reads
    (fix round 1, minor 4): what changes with the processing mode is
    MODE_STATES, which the view's by_mode and Dash's switch callback read."""
    from nanometa_live.viewmodels.configuration_fields import FieldSpec, MODE_STATES
    assert "modes" not in FieldSpec.__dataclass_fields__
    assert set(MODE_STATES) == {("kraken2_enable_incremental", "realtime"),
                                ("batch_chunking", "realtime")}


def test_c7_the_update_interval_tooltip_names_no_removed_field():
    from nanometa_live.app.components.config_form import create_config_form
    from nanometa_live.viewmodels.configuration_fields import FIELD_BY_KEY

    tooltip = FIELD_BY_KEY["update_interval_seconds"].tooltip
    assert "Check Interval" not in tooltip
    assert "Check Interval" not in json.dumps(_tooltips(create_config_form()))


def test_c11_the_port_help_says_when_it_applies():
    from nanometa_live.viewmodels.configuration_fields import FIELD_BY_KEY

    text = FIELD_BY_KEY["gui_port"].help
    assert "--config" in text and "--port" in text
    assert "next application launch" not in text


# --------------------------------------------------------------------------- #
# Options, modes, feedback
# --------------------------------------------------------------------------- #

def test_the_negative_control_options_union_samples_and_saved_values(tmp_path):
    from fixtures.configuration_oracle.record_oracle import _scenarios
    from nanometa_live.viewmodels.configuration import (
        gather_configuration, negative_control_options)

    root = os.path.realpath(tmp_path)
    paths = _scenarios(root)
    for name, case in ORACLE["negative_controls"].items():
        folder = case["input"] and case["input"].replace("<root>", root)
        expected = tuple(o["value"] for o in case["options"])
        assert negative_control_options(
            case["available"], case["selected"], folder) == expected, name
    view = gather_configuration(
        config=_oracle_config("default", root) | {
            "negative_control_samples": ["barcode16", "barcode02"],
            "nanopore_output_directory": paths["barcoded"]},
        status={}, samples=["All Samples", "barcode02"], version="v")
    field = _fields(view)["negative_control_samples"]
    assert field.options == (("barcode01", "barcode01"), ("barcode02", "barcode02"),
                             ("barcode16", "barcode16"))
    assert field.value_text == ("barcode16", "barcode02")


def test_mode_aware_fields_follow_the_processing_mode():
    from nanometa_live.viewmodels.configuration import gather_configuration

    for mode in ("batch", "realtime"):
        for current in (True, False):
            config = _oracle_config("default") | {
                "processing_mode": mode, "kraken2_enable_incremental": current}
            fields = _fields(gather_configuration(
                config=config, status={}, samples=[], version="v"))
            value, disabled, help_text, chunk_disabled, chunk_help = \
                ORACLE["modes"][f"sync:{mode}:{current}"]
            inc, chunk = fields["kraken2_enable_incremental"], fields["batch_chunking"]
            assert (inc.enabled, inc.help) == (not disabled, help_text)
            # value_text is the stored value; Dash's shown value is the
            # mode's held one where the mode holds it (I1).
            assert inc.value_text is current
            held = {s.mode: s.value for s in inc.by_mode}[mode]
            assert (held if held is not None else inc.value_text) == value
            assert (chunk.enabled, chunk.help) == (not chunk_disabled, chunk_help)
            # The state of every mode travels with the field, so a page can
            # follow a mode chosen but not yet applied.
            states = {s.mode: s for s in inc.by_mode}
            assert set(states) == {"batch", "realtime"}
            assert (states["realtime"].enabled, states["realtime"].value) == (False, True)
            assert states["batch"].enabled is True
    fields = _fields(gather_configuration(
        config=_oracle_config("default"), status={}, samples=[], version="v"))
    assert fields["sample_name"].shown_when == ("sample_handling", ("single_sample",))
    assert fields["pipeline_branch"].shown_when == ("pipeline_source_type", ("remote",))
    assert fields["kraken_db"].by_mode == ()


def test_a_mode_held_value_travels_in_by_mode_and_value_text_is_the_stored_one():
    """value_text is what the configuration stores; the value a processing
    mode holds a field at travels only in by_mode, so a page that switches
    the mode shows the stored value again (Task 7 review, I1)."""
    from nanometa_live.viewmodels.configuration import gather_configuration

    config = _oracle_config("default") | {"processing_mode": "realtime",
                                          "kraken2_enable_incremental": False}
    inc = _fields(gather_configuration(config=config, status={}, samples=[],
                                       version="v"))["kraken2_enable_incremental"]
    assert inc.value_text is False
    assert inc.enabled is False
    states = {s.mode: s for s in inc.by_mode}
    assert states["realtime"].value is True
    assert states["batch"].value is None and states["batch"].enabled is True


def test_path_feedback_sentences_are_dashs(tmp_path):
    from fixtures.configuration_oracle.record_oracle import _scenarios
    from nanometa_live.viewmodels.configuration import (
        path_check, path_feedback, sample_handling_autodetect)

    root = os.path.realpath(tmp_path)
    paths = _scenarios(root)
    config = {}
    levels = {"text-success": "ok", "text-warning": "warning",
              "text-danger": "danger", "text-muted": "info", "text-info": "info"}

    def icon_level(icon):
        return next(lv for cls, lv in levels.items() if icon and cls in icon)

    for name, path in paths.items():
        for prefix, key in (("nanopore", "nanopore_output_directory"),
                            ("kraken", "kraken_db")):
            status, feedback = ORACLE["feedback"][f"{prefix}:{name}"]
            assert path_feedback(key, path, config) == (feedback and feedback["text"]), name
            if feedback:
                assert path_check(key, path, config).level == levels[feedback["class"]]
        status, feedback = ORACLE["feedback"][f"results:{name}"]
        check = path_check("results_dir_override", path, config)
        if feedback:
            # Dash's sentence about the folder's contents is the sentence.
            assert check.sentence == feedback["text"], name
            assert check.level == levels[feedback["class"]]
        elif name in ("empty", "blank"):
            assert check is None
        else:
            # Dash drew only an icon; the sentence states what it meant.
            assert check.level == icon_level(status["icon"]), name
        status, _ = ORACLE["feedback"][f"pipeline:{name}"]
        check = path_check("pipeline_local_path", path, config)
        assert (check and check.level) == (status and icon_level(status["icon"])), name
        for mode in ("by_barcode", "single_sample"):
            _, line = ORACLE["feedback"][f"autodetect:{name}:{mode}"]
            got = sample_handling_autodetect(path, mode)
            assert (got and got.sentence) == (line and line["text"]), (name, mode)
            if line:
                assert got.level == levels[line["class"]]
    assert path_feedback("analysis_name", "x", config) is None


def test_the_module_imports_no_web_framework():
    code = (
        "import sys\n"
        "import nanometa_live.viewmodels.configuration_fields\n"
        "bad = sorted({m.split('.')[0] for m in sys.modules} & "
        "{'dash', 'flask', 'dash_bootstrap_components', 'pydantic', 'fastapi', "
        "'starlette', 'uvicorn'})\n"
        "print(','.join(bad))\n"
        "import nanometa_live.viewmodels.configuration\n"
        "bad = sorted({m.split('.')[0] for m in sys.modules} & "
        "{'pydantic', 'fastapi', 'starlette', 'uvicorn'})\n"
        "print(','.join(bad))\n")
    out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, check=True,
                         capture_output=True, text=True).stdout.splitlines()
    assert out == ["", ""]


# --------------------------------------------------------------------------- #
# Helpers over the Dash form
# --------------------------------------------------------------------------- #

def _walk(node):
    if node is None or isinstance(node, (str, int, float)):
        return
    yield node
    kids = getattr(node, "children", None)
    for child in (kids if isinstance(kids, (list, tuple)) else [kids]):
        yield from _walk(child)


def _find(form, widget_id):
    return next(n for n in _walk(form) if getattr(n, "id", None) == widget_id)


def _tooltips(form):
    import dash_bootstrap_components as dbc
    return [n.children for n in _walk(form) if isinstance(n, dbc.Tooltip)]


# --------------------------------------------------------------------------- #
# Task 3 fix round 2: a held value the form does not list
# --------------------------------------------------------------------------- #

_HELD = [("pipeline_profile", "apptainer"), ("pipeline_profile", "conda,server"),
         ("validation_method", "legacy"), ("sample_handling", "per_barcode"),
         ("processing_mode", "stream"), ("qc_tool", "nanoq")]


def _view_field(config, key):
    from nanometa_live.viewmodels.configuration import gather_configuration
    view = gather_configuration(config=config, status=None, samples=[], version="v")
    return next(f for _g, fields in view.groups for f in fields if f.key == key)


def _loaded_options(config):
    """What Dash's form loader writes: each widget's value and options."""
    from dash_test_utils import make_callback_app
    from nanometa_live.app.tabs.config_tab import register_config_callbacks

    app = make_callback_app(lambda a: register_config_callbacks(a, MagicMock()))
    key = next(k for k, spec in app.callback_map.items()
               if "config-form-initialized.data" in k
               and any(i.get("id") == "refresh-form-trigger" for i in spec["inputs"]))
    fn = app.callback_map[key]["callback"]
    outputs = getattr(fn, "__wrapped__", fn)(1, config, None)
    names = re.findall(r"([a-z0-9-]+\.(?:value|data|options))", key)
    return dict(zip(names, outputs))


@pytest.mark.parametrize("key, held", _HELD)
def test_a_held_value_the_form_does_not_list_is_shown_as_itself(key, held):
    """A choice the configuration holds that the form does not list (a
    profile the launcher accepts, such as apptainer) is offered as itself,
    labelled as coming from the configuration file, and is the selected
    value, in the view and in Dash's loaded form. A select whose value is not
    among its options draws the first option, so the screen named the wrong
    engine, and choosing that option fired no change."""
    from nanometa_live.viewmodels.configuration_fields import (
        FIELD_BY_KEY, FROM_CONFIGURATION_FILE)

    spec = FIELD_BY_KEY[key]
    label = f"{held} {FROM_CONFIGURATION_FILE}"
    assert label == f"{held} (from the configuration file)"
    config = {"data_dir": "/tmp/nm-held", key: held}

    field = _view_field(config, key)
    assert field.value_text == held
    assert field.options == spec.choices + ((held, label),)

    loaded = _loaded_options(config)
    assert loaded[f"{spec.widget}.value"] == held
    assert loaded[f"{spec.widget}.options"] == [
        {"label": text, "value": value} for value, text in spec.choices + ((held, label),)]


@pytest.mark.parametrize("key", sorted({k for k, _ in _HELD}))
def test_a_listed_value_adds_no_option(key):
    from nanometa_live.viewmodels.configuration_fields import FIELD_BY_KEY

    spec = FIELD_BY_KEY[key]
    listed = spec.choices[-1][0]
    config = {"data_dir": "/tmp/nm-held", key: listed}
    assert _view_field(config, key).options == spec.choices
    loaded = _loaded_options(config)
    assert loaded[f"{spec.widget}.options"] == [
        {"label": text, "value": value} for value, text in spec.choices]


def test_the_url_source_label_shares_the_phrase():
    from nanometa_live.viewmodels.configuration import URL_SOURCE_LABEL
    from nanometa_live.viewmodels.configuration_apply import URL_SOURCE_NOT_A_URL
    from nanometa_live.viewmodels.configuration_fields import FROM_CONFIGURATION_FILE

    assert URL_SOURCE_LABEL == f"Repository URL {FROM_CONFIGURATION_FILE}"
    assert URL_SOURCE_NOT_A_URL.startswith(URL_SOURCE_LABEL + " must start with")


def test_only_the_held_choice_keys_pass_an_unlisted_value_through():
    """The other choice fields are replaced by a listed value in the form
    loader, so only HELD_CHOICE_KEYS need options that offer a held value."""
    from nanometa_live.viewmodels.configuration import HELD_CHOICE_KEYS, form_values
    from nanometa_live.viewmodels.configuration_fields import FIELDS

    for spec in FIELDS:
        if spec.kind != "choice":
            continue
        shown = form_values({"data_dir": "/tmp/nm-held", spec.key: "unheard-of"})[spec.widget]
        assert (shown == "unheard-of") == (spec.key in HELD_CHOICE_KEYS), spec.key


def test_the_input_folder_scan_is_memoised(tmp_path):
    """M2 (Task 5 review): a view build scans the input folder once, a
    second build of the same folder none, and a change of the folder or of
    one of its sample folders scans again. Both reset paths empty the memo."""
    import time

    from nanometa_live.core.config.config_loader import default_config
    from nanometa_live.core.utils import auto_detect
    from nanometa_live.core.utils.loader_utils import clear_all_loader_caches
    from nanometa_live.viewmodels import configuration as cv
    reads = tmp_path / "reads"
    for name in ("barcode01", "barcode02"):
        (reads / name).mkdir(parents=True)
        (reads / name / "a.fastq").write_text("@r\nA\n+\nI\n")
    config = dict(default_config(), nanopore_output_directory=str(reads),
                  sample_handling="by_barcode", genome_cache_dir=str(tmp_path))
    cv.clear_configuration_memo()

    def build():
        return cv.gather_configuration(config=config, status={}, samples=[],
                                       version="x-1")

    def note_and_options(view):
        fields = {f.key: f for _g, fs in view.groups for f in fs}
        return (fields["sample_handling"].note,
                fields["negative_control_samples"].options)

    with patch.object(auto_detect, "detect_sample_handling",
                      wraps=auto_detect.detect_sample_handling) as detect, \
         patch.object(auto_detect, "find_sample_subdirs",
                      wraps=auto_detect.find_sample_subdirs) as subdirs:
        first = note_and_options(build())
        calls = (detect.call_count, subdirs.call_count)
        assert note_and_options(build()) == first
        assert (detect.call_count, subdirs.call_count) == calls
        (reads / "custom").mkdir()
        time.sleep(0.01)
        (reads / "custom" / "b.fastq").write_text("@r\nA\n+\nI\n")
        changed = note_and_options(build())
        assert ("custom", "custom") in changed[1]
        assert detect.call_count == calls[0] + 1
    assert first[0].startswith("Detected layout: barcoded with 2 sample folders")
    assert dict(first[1]) == {"barcode01": "barcode01", "barcode02": "barcode02"}
    assert calls[0] == 1, calls
    assert cv._input_scan_memo
    clear_all_loader_caches()
    assert not cv._input_scan_memo
    build()
    from scripts.perf.instrument import reset_caches
    reset_caches()
    assert not cv._input_scan_memo


def test_the_results_and_pipeline_folder_states_are_stated(tmp_path):
    """CFG-103 and CFG-104: the states Dash drew only as an icon are stated
    as sentences, for the results folder and the local pipeline path."""
    from nanometa_live.viewmodels.configuration import path_check

    def said(key, path):
        check = path_check(key, str(path))
        return check.level, check.sentence

    writable = tmp_path / "results"
    writable.mkdir()
    a_file = tmp_path / "file.txt"
    a_file.write_text("x")
    locked = tmp_path / "locked"
    locked.mkdir()
    locked.chmod(0o500)
    try:
        assert said("results_dir_override", writable) == ("ok", "Directory found.")
        assert said("results_dir_override", locked) == (
            "warning", "The directory is not writable.")
        assert said("results_dir_override", a_file) == (
            "danger", "Path is not a directory.")
        assert said("results_dir_override", writable / "new") == (
            "info", "Directory does not exist; it will be created.")
        assert said("results_dir_override", locked / "new") == (
            "warning",
            "Directory does not exist, and the folder above it is not writable.")
    finally:
        locked.chmod(0o700)

    pipeline = tmp_path / "pipeline"
    pipeline.mkdir()
    assert said("pipeline_local_path", tmp_path / "missing") == (
        "danger", "Directory does not exist.")
    assert said("pipeline_local_path", a_file)[1] == "Path is not a directory."
    assert said("pipeline_local_path", pipeline) == (
        "warning", "The directory has no main.nf.")
    (pipeline / "main.nf").write_text("workflow {}\n")
    assert said("pipeline_local_path", pipeline) == ("ok", "Directory found.")
