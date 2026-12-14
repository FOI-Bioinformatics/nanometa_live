"""Record Dash's Apply (``build_config_from_form``) as the oracle of the parser.

Run once, before plan 4b Task 3 changed ``build_config_from_form``, from the
repository root::

    python tests/fixtures/configuration_oracle/record_apply_oracle.py

For each case of ``CASES`` it calls ``build_config_from_form`` with the form
Dash's loader shows for ``CURRENT`` (``form_values``), the case's widget
values replacing the loader's, and records what Dash's Apply states:

- ``errors``: the sentences of a refused Apply, in Dash's order;
- ``config``: the configuration an accepted Apply builds;
- ``raises``: the type of the exception when the builder raised instead of
  stating a sentence (Dash's browser check kept such values from the server;
  an API body would not).

``keys`` names the field each sentence is about, in the order of
``errors``, as the case was designed (one key per sentence). Folder paths
are written as ``<root>``. Do not run it again after Task 3: the builder then
delegates to the parser, and the record would compare the parser with itself.
"""
import json
import os
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2]))

from nanometa_live.app.tabs.config_field_registry import CONFIG_FORM_FIELDS  # noqa: E402
from tests.dash_test_utils import build_config_from_form  # noqa: E402
from nanometa_live.core.config.config_loader import default_config  # noqa: E402
from nanometa_live.viewmodels.configuration import form_values  # noqa: E402

ORACLE = HERE / "apply_oracle.json"
ROOT_TOKEN = "<root>"
R = ROOT_TOKEN
# The derived results folder lies under the home folder of whoever recorded
# the oracle; it is written as <home> so the oracle holds no personal path
# and passes on any machine (it failed on the first CI run, 2026-12-14).
HOME_TOKEN = "<home>"


def current_config(root):
    """The configuration every case starts from: the defaults on a data
    folder under ``root``, with a valid input folder and database."""
    config = default_config()
    config.pop("timestamp", None)
    config.update(
        data_dir=f"{R}/data", analysis_name="oracle run",
        nanopore_output_directory=f"{R}/input", kraken_db=f"{R}/db",
        genome_cache_dir=f"{R}/genomes", visualization_only=True,
        main_dir=f"{R}/viewed")
    return _rooted(config, root)


def _rooted(value, root):
    if isinstance(value, str):
        return value.replace(ROOT_TOKEN, root).replace(
            HOME_TOKEN, os.path.expanduser("~"))
    if isinstance(value, list):
        return [_rooted(v, root) for v in value]
    if isinstance(value, dict):
        return {k: _rooted(v, root) for k, v in value.items()}
    return value


def make_tree(root):
    """The folders the cases name."""
    for name in ("data", "genomes", "empty", "nanometanf", "baddb"):
        os.makedirs(os.path.join(root, name), exist_ok=True)
    os.makedirs(os.path.join(root, "input", "barcode01"), exist_ok=True)
    Path(root, "input", "barcode01", "r.fastq.gz").write_text("x")
    os.makedirs(os.path.join(root, "flat"), exist_ok=True)
    Path(root, "flat", "a.fastq").write_text("x")
    os.makedirs(os.path.join(root, "db"), exist_ok=True)
    for name in ("hash.k2d", "opts.k2d", "taxo.k2d"):
        Path(root, "db", name).write_text("x")
    Path(root, "file.txt").write_text("x")


#: (name, widget values by build_config_from_form keyword, keys refused).
CASES = [
    ("base", {}, []),
    # Required fields and folders.
    ("nanopore_blank", {"nanopore_dir": ""}, ["nanopore_output_directory"]),
    ("kraken_blank", {"kraken_db": ""}, ["kraken_db"]),
    ("both_blank", {"nanopore_dir": "", "kraken_db": ""},
     ["nanopore_output_directory", "kraken_db"]),
    ("nanopore_missing", {"nanopore_dir": f"{R}/missing"}, ["nanopore_output_directory"]),
    ("nanopore_file", {"nanopore_dir": f"{R}/file.txt"}, ["nanopore_output_directory"]),
    ("by_barcode_flat", {"nanopore_dir": f"{R}/flat", "processing_mode": "batch",
                         "sample_handling": "by_barcode"}, ["nanopore_output_directory"]),
    ("single_sample_barcoded", {"processing_mode": "batch",
                                "sample_handling": "single_sample"},
     ["nanopore_output_directory"]),
    ("realtime_empty_passes", {"nanopore_dir": f"{R}/empty", "processing_mode": "realtime",
                               "sample_handling": "by_barcode"}, []),
    ("kraken_missing", {"kraken_db": f"{R}/missing"}, ["kraken_db"]),
    ("kraken_file", {"kraken_db": f"{R}/file.txt"}, ["kraken_db"]),
    ("kraken_incomplete", {"kraken_db": f"{R}/baddb"}, ["kraken_db"]),
    # Numbers: below and above the bounds, and text that is not a number.
    ("update_interval_low", {"update_interval": 4}, ["update_interval_seconds"]),
    ("update_interval_high", {"update_interval": 301}, ["update_interval_seconds"]),
    ("update_interval_fraction", {"update_interval": 30.5}, ["update_interval_seconds"]),
    ("update_interval_text", {"update_interval": "abc"}, ["update_interval_seconds"]),
    ("timeout_low", {"realtime_timeout_minutes": 0}, ["realtime_timeout_minutes"]),
    ("timeout_high", {"realtime_timeout_minutes": 10081}, ["realtime_timeout_minutes"]),
    ("timeout_text", {"realtime_timeout_minutes": "abc"}, ["realtime_timeout_minutes"]),
    ("timeout_empty", {"realtime_timeout_minutes": ""}, []),
    ("reads_per_level_low", {"min_reads_per_level": 0}, ["default_reads_per_level"]),
    ("reads_per_level_text", {"min_reads_per_level": "abc"}, ["default_reads_per_level"]),
    ("evalue_low", {"e_value_cutoff": -0.1}, ["e_val_cutoff"]),
    ("evalue_high", {"e_value_cutoff": 1.5}, ["e_val_cutoff"]),
    ("cores_low", {"cores": 0}, ["max_cpus"]),
    ("cores_text", {"cores": "four"}, ["max_cpus"]),
    ("cores_empty", {"cores": ""}, []),
    ("port_low", {"gui_port": 80}, ["gui_port"]),
    ("port_high", {"gui_port": 70000}, ["gui_port"]),
    ("port_text", {"gui_port": "abc"}, ["gui_port"]),
    ("mapq_low", {"minimap2_min_mapq": -1}, ["minimap2_min_mapq"]),
    ("mapq_high", {"minimap2_min_mapq": 61}, ["minimap2_min_mapq"]),
    ("identity_low", {"validation_identity": -1}, ["validation_identity_threshold"]),
    ("identity_high", {"validation_identity": 101}, ["validation_identity_threshold"]),
    ("confidence_low", {"kraken2_confidence": -0.1}, ["kraken2_confidence"]),
    ("confidence_high", {"kraken2_confidence": 1.1}, ["kraken2_confidence"]),
    ("hitgroups_low", {"kraken2_hitgroups": -1}, ["kraken2_minimum_hit_groups"]),
    ("hitgroups_high", {"kraken2_hitgroups": 11}, ["kraken2_minimum_hit_groups"]),
    ("hitgroups_text", {"kraken2_hitgroups": "abc"}, ["kraken2_minimum_hit_groups"]),
    ("minlength_low", {"chopper_minlength": 0}, ["chopper_minlength"]),
    ("minlength_high", {"chopper_minlength": 50001}, ["chopper_minlength"]),
    ("quality_low", {"chopper_quality": -1}, ["chopper_quality"]),
    ("quality_high", {"chopper_quality": 51}, ["chopper_quality"]),
    ("filtlong_low", {"filtlong_minlength": 0}, ["filtlong_min_length"]),
    ("filtlong_high", {"filtlong_minlength": 50001}, ["filtlong_min_length"]),
    ("maxlength_below_min", {"chopper_minlength": 1000, "chopper_maxlength": 500},
     ["chopper_maxlength"]),
    ("maxlength_empty", {"chopper_maxlength": ""}, []),
    ("file_age_low", {"max_file_age_minutes": -1}, ["max_file_age_minutes"]),
    ("file_age_text", {"max_file_age_minutes": "abc"}, ["max_file_age_minutes"]),
    ("file_age_empty", {"max_file_age_minutes": ""}, []),
    ("validation_reads_low", {"min_reads_for_validation": 0}, ["min_reads_for_validation"]),
    ("depth_low", {"assembly_min_depth": -1}, ["assembly_min_depth"]),
    ("depth_high", {"assembly_min_depth": 1001}, ["assembly_min_depth"]),
    ("depth_text", {"assembly_min_depth": "abc"}, ["assembly_min_depth"]),
    ("depth_zero", {"assembly_min_depth": 0}, []),
    ("interval_low", {"assembly_batch_interval": -1}, ["assembly_batch_interval"]),
    ("interval_high", {"assembly_batch_interval": 1001}, ["assembly_batch_interval"]),
    ("interval_text", {"assembly_batch_interval": "abc"}, ["assembly_batch_interval"]),
    ("interval_zero", {"assembly_batch_interval": 0}, []),
    # The pipeline source.
    ("source_local_missing", {"pipeline_source_type": "local",
                              "pipeline_local_path": f"{R}/missing"}, ["pipeline_local_path"]),
    ("source_local_blank", {"pipeline_source_type": "local",
                            "pipeline_local_path": ""}, ["pipeline_local_path"]),
    ("source_local_ok", {"pipeline_source_type": "local",
                         "pipeline_local_path": f"{R}/nanometanf"}, []),
    ("source_remote_no_branch", {"pipeline_source_type": "remote",
                                 "pipeline_branch": ""}, []),
    ("source_url_blank", {"pipeline_source_type": "url",
                          "pipeline_local_path": "  "}, ["pipeline_local_path"]),
    ("source_url_kept", {"pipeline_source_type": "url",
                         "pipeline_local_path": "https://example.org/nanometanf"}, []),
    # Several refusals at once.
    ("several", {"nanopore_dir": "", "gui_port": 80, "kraken2_hitgroups": -1},
     ["nanopore_output_directory", "gui_port", "kraken2_minimum_hit_groups"]),
    ("number_and_source", {"gui_port": 80, "pipeline_source_type": "local",
                           "pipeline_local_path": f"{R}/missing"},
     ["gui_port", "pipeline_local_path"]),
    # Accepted values written in their stored shape.
    ("negative_controls_trimmed", {"negative_controls": [" barcode16 ", "", "  "]}, []),
    ("sample_name_blank", {"sample_name": "  "}, []),
    ("results_override", {"results_dir": f"{R}/elsewhere"}, []),
    ("name_moves_results", {"analysis_name": "Second run"}, []),
]


def main():
    kwargs_of = dict(CONFIG_FORM_FIELDS)
    cases = []
    with tempfile.TemporaryDirectory() as tmp:
        root = os.path.realpath(tmp)
        make_tree(root)
        current = current_config(root)
        shown = form_values(current)
        base = {kwargs_of[widget]: value for widget, value in shown.items()}
        for name, overrides, keys in CASES:
            form = dict(base, **_rooted(overrides, root))
            entry = {"name": name, "overrides": overrides, "keys": keys}
            try:
                config, errors = build_config_from_form(dict(current), **form)
            except Exception as exc:  # recorded, not raised: what Dash did
                entry["raises"] = type(exc).__name__
            else:
                entry["errors"] = errors
                entry["config"] = config
            cases.append(entry)
        text = json.dumps({"current": current, "base": base, "cases": cases})
        text = text.replace(root, ROOT_TOKEN).replace(
            os.path.expanduser("~"), HOME_TOKEN)
    ORACLE.write_text(json.dumps(json.loads(text), indent=1, ensure_ascii=False) + "\n",
                      encoding="utf-8")
    print(f"wrote {ORACLE}: {len(cases)} cases")


if __name__ == "__main__":
    main()
