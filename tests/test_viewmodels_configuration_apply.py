"""The one parser of an Apply (plan 4b Task 3).

``parse_config_values`` reads the values of a Configuration Apply, keyed by
configuration keys, with each field's grammar, and decides every refusal
sentence; Dash's Apply calls it through ``build_config_from_form``, which
only maps widget values onto configuration keys. The oracle is Dash's Apply
as it stood before the parser (``tests/fixtures/configuration_oracle/
apply_oracle.json``); the differences are the corrections C8 (every field
bounded and parsed, each sentence naming its field by its label) and the
statement of every refused field at once, listed below.
"""

from __future__ import annotations

import importlib.util
import json
import math
import os
from pathlib import Path
from unittest.mock import patch

import pytest

from nanometa_live.viewmodels.configuration_apply import (
    ConfigRefusal,
    apply_notice,
    parse_config_values,
)
from nanometa_live.viewmodels.configuration_fields import (
    FIELD_BY_KEY,
    FIELDS,
    NUMBER_KINDS,
    refusal_sentence,
)

pytestmark = pytest.mark.unit

ORACLE_DIR = Path(__file__).parent / "fixtures" / "configuration_oracle"
ORACLE = json.loads((ORACLE_DIR / "apply_oracle.json").read_text(encoding="utf-8"))


def _recorder():
    spec = importlib.util.spec_from_file_location(
        "record_apply_oracle", ORACLE_DIR / "record_apply_oracle.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


RECORDER = _recorder()


def _number(key):
    return refusal_sentence(FIELD_BY_KEY[key])


#: C8: each sentence Dash's Apply stated (or did not state, or raised
#: instead of stating) that the parser states differently, by case and key.
#: Every number field is read by its grammar and bounded, and its sentence
#: names it by its label (Task 2's ``refusal_sentence``); the database's
#: required sentence names the field "Species Identification Database".
REQUIRED_DATABASE = "Species Identification Database is required"
MAXLENGTH_BELOW_MIN = ("Maximum read length (bp) must be empty for no limit, "
                       "or at least the minimum read length of 1000 bp.")
C8_CHANGED = {
    "kraken_blank": {"kraken_db": REQUIRED_DATABASE},
    "both_blank": {"kraken_db": REQUIRED_DATABASE},
    "update_interval_low": {"update_interval_seconds": _number("update_interval_seconds")},
    "update_interval_high": {"update_interval_seconds": _number("update_interval_seconds")},
    # Dash stored 30.5 in a whole-number field; its browser step kept it out.
    "update_interval_fraction": {"update_interval_seconds": _number("update_interval_seconds")},
    # Dash raised TypeError.
    "update_interval_text": {"update_interval_seconds": _number("update_interval_seconds")},
    "timeout_low": {"realtime_timeout_minutes": _number("realtime_timeout_minutes")},
    "timeout_high": {"realtime_timeout_minutes": _number("realtime_timeout_minutes")},
    "timeout_text": {"realtime_timeout_minutes": _number("realtime_timeout_minutes")},
    "reads_per_level_low": {"default_reads_per_level": _number("default_reads_per_level")},
    "reads_per_level_text": {"default_reads_per_level": _number("default_reads_per_level")},
    "evalue_low": {"e_val_cutoff": _number("e_val_cutoff")},
    "evalue_high": {"e_val_cutoff": _number("e_val_cutoff")},
    "cores_low": {"max_cpus": _number("max_cpus")},
    "cores_text": {"max_cpus": _number("max_cpus")},
    "port_low": {"gui_port": _number("gui_port")},
    "port_high": {"gui_port": _number("gui_port")},
    # Dash raised ValueError.
    "port_text": {"gui_port": _number("gui_port")},
    "mapq_low": {"minimap2_min_mapq": _number("minimap2_min_mapq")},
    "mapq_high": {"minimap2_min_mapq": _number("minimap2_min_mapq")},
    "identity_low": {"validation_identity_threshold": _number("validation_identity_threshold")},
    "identity_high": {"validation_identity_threshold": _number("validation_identity_threshold")},
    "confidence_low": {"kraken2_confidence": _number("kraken2_confidence")},
    "confidence_high": {"kraken2_confidence": _number("kraken2_confidence")},
    "hitgroups_low": {"kraken2_minimum_hit_groups": _number("kraken2_minimum_hit_groups")},
    # Dash accepted 11 (no maximum on the server).
    "hitgroups_high": {"kraken2_minimum_hit_groups": _number("kraken2_minimum_hit_groups")},
    "hitgroups_text": {"kraken2_minimum_hit_groups": _number("kraken2_minimum_hit_groups")},
    "minlength_low": {"chopper_minlength": _number("chopper_minlength")},
    # Dash accepted 50001.
    "minlength_high": {"chopper_minlength": _number("chopper_minlength")},
    "quality_low": {"chopper_quality": _number("chopper_quality")},
    "quality_high": {"chopper_quality": _number("chopper_quality")},
    "filtlong_low": {"filtlong_min_length": _number("filtlong_min_length")},
    "filtlong_high": {"filtlong_min_length": _number("filtlong_min_length")},
    "maxlength_below_min": {"chopper_maxlength": MAXLENGTH_BELOW_MIN},
    "file_age_low": {"max_file_age_minutes": _number("max_file_age_minutes")},
    "file_age_text": {"max_file_age_minutes": _number("max_file_age_minutes")},
    "validation_reads_low": {"min_reads_for_validation": _number("min_reads_for_validation")},
    # Dash accepted -1 and 1001 and raised ValueError on text.
    "depth_low": {"assembly_min_depth": _number("assembly_min_depth")},
    "depth_high": {"assembly_min_depth": _number("assembly_min_depth")},
    "depth_text": {"assembly_min_depth": _number("assembly_min_depth")},
    "interval_low": {"assembly_batch_interval": _number("assembly_batch_interval")},
    "interval_high": {"assembly_batch_interval": _number("assembly_batch_interval")},
    "interval_text": {"assembly_batch_interval": _number("assembly_batch_interval")},
    "several": {"gui_port": _number("gui_port"),
                "kraken2_minimum_hit_groups": _number("kraken2_minimum_hit_groups")},
    # Every refused field is stated at once: Dash stated the source's
    # sentence only after the other checks had passed.
    "number_and_source": {"gui_port": _number("gui_port"),
                          "pipeline_local_path":
                              "Local pipeline path does not exist: <root>/missing"},
}


@pytest.fixture
def tree(tmp_path):
    root = os.path.realpath(tmp_path)
    RECORDER.make_tree(root)
    return root


def _rooted(value, root):
    return RECORDER._rooted(value, root)


def _values_of_form(form):
    """Dash's widget values, by build_config_from_form keyword, keyed by
    configuration key (the mapping Dash's Apply makes)."""
    return {spec.key: form[spec.form_keyword] for spec in FIELDS}


def _case_form(case, root):
    return dict(_rooted(ORACLE["base"], root), **_rooted(case["overrides"], root))


def _expected_fields(case):
    fields = dict(zip(case["keys"], case.get("errors") or []))
    fields.update(C8_CHANGED.get(case["name"], {}))
    return fields


def _as_text(value):
    """A number as the text a page would send."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return value
    if isinstance(value, float):
        return str(int(value)) if value.is_integer() else repr(value)
    return str(value)


@pytest.mark.parametrize("case", ORACLE["cases"], ids=lambda c: c["name"])
def test_parse_states_what_dashs_apply_states(case, tree):
    current = _rooted(ORACLE["current"], tree)
    values = _values_of_form(_case_form(case, tree))
    config, refusal = parse_config_values(values, dict(current))

    expected = {k: _rooted(v, tree) for k, v in _expected_fields(case).items()}
    if expected:
        assert config is None
        assert isinstance(refusal, ConfigRefusal)
        assert dict(refusal.fields) == expected
        assert refusal.title == "Validation Error"
        assert refusal.level == "danger"
        order = [spec.key for spec in FIELDS]
        lines = [expected[k] for k in sorted(expected, key=order.index)]
        assert refusal.message == "\n".join(f"- {line}" for line in lines)
    else:
        assert refusal is None, refusal
        assert config == _rooted(case["config"], tree)

    # A page sends text: the same numbers as text give the same answer.
    texts = {k: _as_text(v) for k, v in values.items()}
    assert parse_config_values(texts, dict(current)) == (config, refusal)


def test_apply_notice_is_dashs_toast():
    config = {"analysis_name": "Run A"}
    assert apply_notice(config, pinned=False) == (
        "Changes Applied",
        "Configuration changes have been applied. Analysis name: Run A",
        "success")
    assert apply_notice(config, pinned=True) == (
        "Changes Applied (run in progress)",
        "The display settings, the watchlist, the negative controls and the "
        "minimum reads take effect now. The running analysis keeps its input "
        "and results folders; pipeline settings apply to the next Start. "
        "Analysis name: Run A",
        "warning")


_GARBAGE = (None, "", "  ", "abc", "１０", "1e3", "30.0", "-0", "9999999999",
            1.5, -1, 10 ** 12, math.nan, math.inf, -math.inf, True, False, [], {},
            ["a", 3], {"a": 1}, object(), b"10", "a\x00b")

#: Fields whose refusals are Dash's filesystem sentences, which name the
#: folder rather than the field.
_FILESYSTEM_KEYS = {"nanopore_output_directory", "kraken_db", "pipeline_local_path"}


@pytest.mark.parametrize("spec", FIELDS, ids=lambda s: s.key)
def test_c8_every_field_is_bounded_and_nothing_raises(spec, tree):
    current = _rooted(ORACLE["current"], tree)
    for value in _GARBAGE:
        config, refusal = parse_config_values({spec.key: value}, dict(current))
        assert (config is None) != (refusal is None), (spec.key, value)
        if refusal is None:
            continue
        assert set(refusal.fields) <= {f.key for f in FIELDS}, refusal.fields
        if spec.key in refusal.fields and spec.key not in _FILESYSTEM_KEYS:
            assert spec.label in refusal.fields[spec.key], (value, refusal.fields)
    if spec.kind in NUMBER_KINDS:
        for value in ("abc", "１０", math.nan, True, [], "1e3"):
            _config, refusal = parse_config_values({spec.key: value}, dict(current))
            assert refusal.fields == {spec.key: refusal_sentence(spec)}, value


@pytest.mark.parametrize("key, highest", [
    ("kraken2_minimum_hit_groups", 10), ("chopper_minlength", 50000),
    ("filtlong_min_length", 50000), ("assembly_min_depth", 1000),
    ("assembly_batch_interval", 1000), ("gui_port", 65535)])
def test_c8_the_maxima(key, highest, tree):
    current = _rooted(ORACLE["current"], tree)
    for value in (highest, str(highest)):
        config, refusal = parse_config_values({key: value}, dict(current))
        assert refusal is None, refusal
        assert config[key] == highest
    for value in (highest + 1, str(highest + 1)):
        config, refusal = parse_config_values({key: value}, dict(current))
        assert config is None
        assert refusal.fields == {key: refusal_sentence(FIELD_BY_KEY[key])}
    # A non-numeric port or assembly value is a sentence, never an exception.
    _config, refusal = parse_config_values({key: "abc"}, dict(current))
    assert refusal.fields == {key: refusal_sentence(FIELD_BY_KEY[key])}


def test_c2_assembly_zero(tree):
    """C2, ruled from nanometanf's parameter schema (nextflow_schema.json,
    ``assembly_batch_interval``: integer, minimum 0, "Real-time: input files
    between periodic re-assemblies (0 disables them)", a final attempt always
    running at the end of the session; ``assembly_min_depth``: number,
    minimum 0). 0 has that meaning in the pipeline, so the launch passes it
    through, and the form keeps its lower bound of 0 and its help "0
    assembles once, at the end". The launch used to replace 0 by 30 and 10
    (``config.get(...) or 30``); an absent value still takes the default."""
    from nanometa_live.core.config.parameter_mapping import create_nextflow_params

    def params(**over):
        cfg = {"nanopore_output_directory": os.path.join(tree, "input"),
               "results_output_directory": os.path.join(tree, "out"),
               "kraken_db": os.path.join(tree, "db"),
               "processing_mode": "realtime", "sample_handling": "by_barcode",
               "analysis_name": "t", "blast_validation": False,
               "enable_assembly": True}
        cfg.update(over)
        return create_nextflow_params(cfg)

    zero = params(assembly_min_depth=0, assembly_batch_interval=0)
    assert zero["assembly_min_depth"] == 0
    assert zero["assembly_batch_interval"] == 0
    absent = params()
    assert absent["assembly_min_depth"] == 30
    assert absent["assembly_batch_interval"] == 10

    current = _rooted(ORACLE["current"], tree)
    config, refusal = parse_config_values(
        {"assembly_min_depth": "0", "assembly_batch_interval": "0"}, dict(current))
    assert refusal is None
    assert config["assembly_min_depth"] == 0 and config["assembly_batch_interval"] == 0
    assert FIELD_BY_KEY["assembly_min_depth"].minimum == 0
    assert FIELD_BY_KEY["assembly_batch_interval"].minimum == 0
    assert "0 assembles once, at the end" in FIELD_BY_KEY["assembly_batch_interval"].help


def test_c4_the_branch_fallback_is_master_and_dev():
    from unittest.mock import MagicMock

    from nanometa_live.app.tabs.config_tab import register_config_callbacks
    from nanometa_live.app.utils.github_branches import (
        FALLBACK_BRANCHES,
        fetch_nanometanf_branches,
        reset_cache,
    )
    from tests.dash_test_utils import get_callback_fn, make_callback_app

    assert FALLBACK_BRANCHES == ["master", "dev"]
    reset_cache()
    assert fetch_nanometanf_branches(offline_mode=True) == ["master", "dev"]
    with patch("nanometa_live.app.utils.github_branches.urllib.request.urlopen",
               side_effect=OSError("down")):
        assert fetch_nanometanf_branches(use_cache=False) == ["master", "dev"]
    reset_cache()

    # The options carry the registry's labels, the ones the form starts with.
    app = make_callback_app(lambda a: register_config_callbacks(a, MagicMock()))
    options = get_callback_fn(app, "pipeline-branch-input.options")(
        "remote", {"offline_mode": True})
    assert options == [{"label": label, "value": value}
                       for value, label in FIELD_BY_KEY["pipeline_branch"].choices]


def test_the_results_folder_is_derived_and_paths_normalised(tree, monkeypatch):
    from nanometa_live.app.utils.outdir_resolution import (
        resolve_run_outdir,
        slugify_run_name,
    )

    monkeypatch.setenv("HOME", tree)
    monkeypatch.chdir(tree)
    current = _rooted(ORACLE["current"], tree)
    config, refusal = parse_config_values({
        "nanopore_output_directory": " ~/input ",
        "kraken_db": "db/",
        "genome_cache_dir": "~/genomes",
        "results_dir_override": "",
        "analysis_name": "Patient 42 blood",
    }, dict(current))
    assert refusal is None, refusal
    assert config["nanopore_output_directory"] == os.path.join(tree, "input")
    assert config["kraken_db"] == os.path.join(tree, "db")
    assert config["genome_cache_dir"] == os.path.join(tree, "genomes")
    assert config["results_dir_override"] == ""
    assert config["results_output_directory"] == resolve_run_outdir(config)
    assert os.path.basename(config["results_output_directory"]) == slugify_run_name(
        "Patient 42 blood")

    config, refusal = parse_config_values(
        {"results_dir_override": "~/elsewhere"}, dict(current))
    assert refusal is None
    assert config["results_dir_override"] == os.path.join(tree, "elsewhere")
    assert config["results_output_directory"] == os.path.join(tree, "elsewhere")


#: Keys no field edits (fact digest section 1.2): an Apply carries them over.
_UNEDITED = {
    "data_dir": "<root>/data", "project_dir": "<root>/project",
    "nanometa_home": "<root>/home", "main_dir": "<root>/viewed",
    "offline_mode": True, "watchlist": {"enabled": ["a"]},
    "idle_update_interval_seconds": 61, "realtime_processing_grace_period": 7,
    "start_without_readiness": False, "nxf_conda_cachedir": "<root>/conda",
    "nxf_singularity_cachedir": "<root>/sif", "batch_first_chunk_files": 3,
    "batch_chunk_growth": 2.5, "kraken2_task_memory_gb": 4, "max_memory": "16.GB",
    "generate_consensus": True, "consensus_min_depth": 7,
    "save_reads_assignment": True, "save_output_fastqs": True, "auto_report": False,
    "external_kraken2_db": "<root>/ext", "timestamp": "2026-12-02T10:00:00",
    "species_of_interest": ["x"], "validation_hit_rate_threshold": 0.3,
    "batch_size": 1, "min_batch_size": 1, "taxonomic_hierarchy_letters": ["G", "S"],
    "default_hierarchy_letters": ["S"], "conda_frontend": "mamba",
    "local_package_management": True,
}


def test_unedited_keys_round_trip(tree):
    current = dict(_rooted(ORACLE["current"], tree), **_rooted(_UNEDITED, tree))
    assert not set(_UNEDITED) & {spec.config_key for spec in FIELDS}

    # Dash's whole form: every unedited key is carried over unchanged.
    form = _rooted(ORACLE["base"], tree)
    config, refusal = parse_config_values(_values_of_form(form), dict(current))
    assert refusal is None, refusal
    for key, value in _rooted(_UNEDITED, tree).items():
        assert config[key] == value, key

    # A page's single edit: the edited key changes, the results folder is
    # derived again, the visualization-only flag clears (an input folder and
    # a database are set), and nothing else moves.
    config, refusal = parse_config_values({"update_interval_seconds": "20"}, dict(current))
    assert refusal is None, refusal
    expected = dict(current, update_interval_seconds=20, visualization_only=False)
    expected["results_output_directory"] = config["results_output_directory"]
    assert config == expected


def test_dash_apply_uses_the_parser(tree):
    """Dash's Apply calls ``parse_config_values`` (through the configuration
    service, plan 4b), with the form's values keyed by configuration keys,
    and toasts ``apply_notice``."""
    from unittest.mock import MagicMock

    import nanometa_live.api.config_service as service_module
    from nanometa_live.app.tabs.config_field_registry import CONFIG_FORM_FIELDS
    from nanometa_live.app.tabs.config_tab import register_config_callbacks
    from tests.dash_test_utils import get_callback_fn, hold_config, make_callback_app

    app = make_callback_app(lambda a: register_config_callbacks(a, MagicMock()))
    apply = get_callback_fn(app, "apply-config-button.children",
                            input_contains="apply-config-request")
    current = _rooted(ORACLE["current"], tree)
    base = _rooted(ORACLE["base"], tree)
    form = [base[kw] for _, kw in CONFIG_FORM_FIELDS]
    service = hold_config(dict(current))

    calls = []
    real = service_module.parse_config_values

    def recording(values, current_config, **kwargs):
        calls.append((dict(values), dict(current_config)))
        return real(values, current_config, **kwargs)

    with patch.object(service_module, "parse_config_values", recording), \
            patch.object(service_module, "autosave_session_config"):
        out = apply({"n": 1}, *form, {"version": service.version}, None, False)
    assert len(calls) == 1
    values, passed = calls[0]
    assert set(values) == {spec.key for spec in FIELDS}
    assert passed == current
    config = out[0]
    title, message, level = apply_notice(config, pinned=False)
    assert out[2] == {"title": title, "message": message, "color": level}

    # A refusal is the parser's, as Dash's toast.
    form[[kw for _, kw in CONFIG_FORM_FIELDS].index("gui_port")] = "abc"
    with patch.object(service_module, "parse_config_values", recording):
        out = apply({"n": 1}, *form, {"version": service.version}, None, False)
    _config, refusal = real(calls[-1][0], calls[-1][1])
    assert out[2] == {"title": refusal.title, "message": refusal.message,
                      "color": refusal.level}
    assert out[2]["message"] == f"- {_number('gui_port')}"


# --------------------------------------------------------------------------- #
# Fix round 1
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("key, kept", [
    ("pipeline_profile", "apptainer"), ("pipeline_profile", "conda,server"),
    ("validation_method", "legacy"), ("sample_handling", "per_barcode"),
    ("processing_mode", "stream")])
def test_a_choice_the_configuration_holds_is_kept_not_offered(key, kept, tree):
    """I1: a choice the configuration already holds (a profile the launcher
    accepts, such as apptainer or conda,server) is kept by an Apply, from
    Dash's whole form and from a page that sends it back unchanged; an
    unknown value the operator changes TO is refused."""
    from tests.dash_test_utils import build_config_from_form

    current = dict(_rooted(ORACLE["current"], tree), **{key: kept})
    if key in ("sample_handling", "processing_mode"):
        # The layout check needs a known mode; keep this case about the choice.
        current["nanopore_output_directory"] = os.path.join(tree, "empty")
    form = dict(_rooted(ORACLE["base"], tree), **{FIELD_BY_KEY[key].form_keyword: kept})
    form["nanopore_dir"] = current["nanopore_output_directory"]
    config, errors = build_config_from_form(dict(current), **form)
    assert errors == [] and config[key] == kept

    config, refusal = parse_config_values({key: kept}, dict(current))
    assert refusal is None and config[key] == kept

    allowed = ", ".join(c for c, _ in FIELD_BY_KEY[key].choices)
    _config, refusal = parse_config_values({key: "unheard-of"}, dict(current))
    assert refusal.fields == {
        key: f"{FIELD_BY_KEY[key].label} must be one of: {allowed}."}


_ODD = (10 ** 400, -10 ** 400, math.nan, math.inf, -math.inf, True, None, 3, -7,
        2.5, "", "abc", "a\x00b", [], ["x", 1], {"a": 1}, b"x", object(), ("t",))


@pytest.mark.parametrize("spec", FIELDS, ids=lambda s: s.key)
def test_nothing_raises_from_values_or_current(spec, tree):
    """Never raises: every field with odd types and values, given in
    ``values`` and held in ``current`` (also for a key the Apply does not
    edit, which the results folder's derivation reads)."""
    base = _rooted(ORACLE["current"], tree)
    for odd in _ODD:
        given = parse_config_values({spec.key: odd}, dict(base))
        assert (given[0] is None) != (given[1] is None), (spec.key, odd)
        held = dict(base, **{spec.config_key: odd})
        for values in ({}, {"update_interval_seconds": "20"}, {spec.key: odd}):
            result = parse_config_values(values, dict(held))
            assert (result[0] is None) != (result[1] is None), (spec.key, odd, values)


def test_a_malformed_results_override_in_the_configuration_is_refused(tree):
    """A results folder the configuration holds as a number or a list cannot
    name a folder: an Apply that does not edit it is refused with the
    field's sentence, and an Apply that sets it is accepted."""
    current = dict(_rooted(ORACLE["current"], tree), results_dir_override=12)
    config, refusal = parse_config_values({"update_interval_seconds": "20"}, current)
    assert config is None
    assert refusal.fields == {"results_dir_override": "Results folder must be a folder path."}
    config, refusal = parse_config_values({"results_dir_override": ""}, dict(current))
    assert refusal is None and config["results_dir_override"] == ""


def test_m1_a_zero_evalue_is_refused():
    """M1: the launch replaces an E-value of 0 by 1e-10
    (``_coerce_blast_evalue``), so the Strictness Filter's lower bound is
    exclusive: 0 is refused with the field's sentence, a small positive
    value is taken."""
    from nanometa_live.viewmodels.configuration_fields import number_accepted

    sentence = "Strictness Filter must be a number greater than 0 and at most 1."
    assert refusal_sentence(FIELD_BY_KEY["e_val_cutoff"]) == sentence
    for text in ("0", "0.0", "-0", "0e5"):
        assert number_accepted("e_val_cutoff", text) == (False, None, sentence)
    assert number_accepted("e_val_cutoff", "1e-10") == (True, 1e-10, None)
    assert number_accepted("e_val_cutoff", "1") == (True, 1.0, None)
    for value in (0, 0.0, "0"):
        _config, refusal = parse_config_values({"e_val_cutoff": value}, {})
        assert refusal.fields["e_val_cutoff"] == sentence


def test_m3_a_number_in_the_negative_controls_is_read_as_its_name(tree):
    """M3: a hand-written YAML may list a barcode as a number ([16]); Dash
    applied str() and so does the parser. A bool is not a name."""
    current = dict(_rooted(ORACLE["current"], tree), negative_control_samples=[16])
    form = _values_of_form(_rooted(ORACLE["base"], tree))
    form["negative_control_samples"] = [16, " barcode17 "]
    config, refusal = parse_config_values(form, dict(current))
    assert refusal is None and config["negative_control_samples"] == ["16", "barcode17"]
    _config, refusal = parse_config_values({"negative_control_samples": [True]}, dict(current))
    assert "negative_control_samples" in refusal.fields


def test_m4b_a_url_source_must_be_a_url(tree):
    """M4b: the url kind keeps a repository URL; a location without a URL
    prefix under it is refused."""
    from nanometa_live.viewmodels.configuration_apply import URL_SOURCE_NOT_A_URL

    current = _rooted(ORACLE["current"], tree)
    config, refusal = parse_config_values(
        {"pipeline_source_type": "url", "pipeline_local_path": "git@host:x/y.git"},
        dict(current))
    assert refusal is None and config["pipeline_source"] == "git@host:x/y.git"
    _config, refusal = parse_config_values(
        {"pipeline_source_type": "url", "pipeline_local_path": "/srv/nanometanf"},
        dict(current))
    assert refusal.fields == {"pipeline_local_path": URL_SOURCE_NOT_A_URL}
