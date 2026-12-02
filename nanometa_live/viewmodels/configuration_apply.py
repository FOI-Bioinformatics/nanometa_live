"""The one parser of a Configuration Apply, for Dash and the API.

``parse_config_values`` takes the values of an Apply keyed by configuration
key (the registry's ``FieldSpec.key``; the pipeline source as its three
parts), reads each with its field's grammar, checks the input folder, the
database and the pipeline source as Dash's Apply did, and returns the new
configuration or a refusal whose sentences name each field by its label.
The configuration service calls it for every Apply, Dash's and the API's;
Dash's widget values are keyed by configuration key with
``form_config_values`` (``app/tabs/config_tab_helpers.py``).

A value is text, a switch's bool or a list of texts; Dash's number inputs
send numbers, which are read by the same bounds (an integral float is a
whole number). A key absent from ``values`` is left as ``current`` holds it,
and so is a key whose value is None, except where None is the field's empty
value (a folder, an optional number). The input folder and the database are
checked as the Apply leaves them, whether or not the Apply edits them.

It imports neither pydantic nor fastapi; like the configuration view, it
reaches the Dash package transitively when it resolves the results folder
(``app/utils/outdir_resolution``).
"""

from __future__ import annotations

import glob
import math
import os
from dataclasses import dataclass
from typing import Any, Dict, List, Mapping, Optional, Tuple

from nanometa_live.viewmodels.configuration import URL_SOURCE_LABEL, URL_SOURCE_REQUIRED
from nanometa_live.viewmodels.configuration_fields import (
    FIELD_BY_KEY,
    FIELDS,
    FieldSpec,
    NUMBER_KINDS,
    number_accepted,
    pipeline_source_parts,
    refusal_sentence,
    within_bounds,
)

#: The title and level of a refused Apply (Dash's toast).
REFUSAL_TITLE = "Validation Error"
REFUSAL_LEVEL = "danger"

#: The sentences of an empty required folder.
REQUIRED_SENTENCES = {
    "nanopore_output_directory": "Nanopore Sequence Data Folder (input) is required",
    "kraken_db": "Species Identification Database is required",
}
LOCAL_SOURCE_REQUIRED = "Local pipeline path is required when 'Local Path' is selected"
URL_SOURCE_NOT_A_URL = (f"{URL_SOURCE_LABEL} must start with https://, http://, "
                        "ssh:// or git@.")

#: Whole-number fields Dash's Apply stored as a float.
_FLOAT_KEYS = frozenset({"validation_identity_threshold", "assembly_min_depth"})

#: The value of a field that leaves its key as ``current`` holds it.
_KEEP = object()


@dataclass(frozen=True)
class ConfigRefusal:
    """A refused Apply: Dash's toast (title, message, level) and the
    sentence of each refused field, by key, in the form's order."""

    title: str
    message: str
    level: str
    fields: Mapping[str, str]


def refusal_message(sentences: List[str]) -> str:
    """The message of a refused Apply: one "- " line per sentence."""
    return "\n".join(f"- {sentence}" for sentence in sentences)


#: Appended to a mid-run Apply's notice when the next Start would write to
#: another folder than the running analysis (a changed run name: Start
#: derives the folder from it).
NEXT_RUN_FOLDER = ("The next Start writes to {folder}; this run's folder will "
                   "not be continued.")
#: Added to the notice of a mid-run Apply that changed a folder the running
#: analysis keeps (the input folder or the results folder).
FOLDERS_NOT_APPLIED = ("Folder changes were not applied; change them after "
                       "the run has ended.")


def apply_notice(config: Mapping[str, Any], pinned: bool) -> Tuple[str, str, str]:
    """(title, message, level) of an accepted Apply, as Dash's toast: a run
    in progress keeps its folders (``pinned``) and says so."""
    name = (config or {}).get("analysis_name")
    if pinned:
        return ("Changes Applied (run in progress)",
                "Display and watchlist settings take effect now. The running "
                "analysis keeps its input and results folders; pipeline "
                f"settings apply to the next Start. Analysis name: {name}",
                "warning")
    return ("Changes Applied",
            f"Configuration changes have been applied. Analysis name: {name}",
            "success")


# --------------------------------------------------------------------------- #
# Reading one value
# --------------------------------------------------------------------------- #

def _finite(value: Any) -> Optional[float]:
    """``value`` when it is an int (not a bool) or a finite float, else None.
    An int is never passed to ``math.isfinite`` (10**400 overflows it)."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if isinstance(value, int) or math.isfinite(value):
        return value
    return None


def _read_number(spec: FieldSpec, value: Any) -> Tuple[Any, Optional[str]]:
    if value is None:
        return (None if spec.kind == "integer_or_empty" else _KEEP), None
    if isinstance(value, str):
        accepted, number, sentence = number_accepted(spec.key, value)
        if not accepted:
            return _KEEP, sentence
    elif _finite(value) is None:
        return _KEEP, refusal_sentence(spec)
    elif isinstance(value, int):
        # Compared as an int (exactly, against the float bounds): an int
        # beyond float range is out of bounds, never an OverflowError.
        number = value
    elif spec.kind == "decimal":
        number = float(value) + 0.0
    elif not value.is_integer():
        return _KEEP, refusal_sentence(spec)
    else:
        number = int(value)
    if number is not None and not within_bounds(spec, number):
        return _KEEP, refusal_sentence(spec)
    if number is not None and spec.kind == "decimal":
        number = float(number) + 0.0
    if number is not None and spec.key in _FLOAT_KEYS:
        number = float(number)
    return number, None


def _read_path(spec: FieldSpec, value: Any) -> Tuple[Any, Optional[str]]:
    from nanometa_live.core.utils.path_utils import normalise_path

    if value is None:
        value = ""
    if not isinstance(value, str) or "\x00" in value:
        return _KEEP, f"{spec.label} must be a folder path."
    if spec.key == "genome_cache_dir" and not value.strip():
        return _KEEP, None  # Dash kept the storage folder it had
    return normalise_path(value), None


def _read_other(spec: FieldSpec, value: Any, held: Any) -> Tuple[Any, Optional[str]]:
    if value is None:
        return _KEEP, None
    if spec.kind == "switch":
        if isinstance(value, bool):
            return value, None
        return _KEEP, f"{spec.label} must be on or off."
    if spec.kind == "choice":
        allowed = [choice for choice, _label in spec.choices]
        # A value the configuration already holds is kept, not offered: a
        # profile the launcher accepts (apptainer, conda,server) is not in
        # the form's list, and Dash's form sends it back unchanged.
        if isinstance(value, str) and (value in allowed or value == held):
            return value, None
        return _KEEP, f"{spec.label} must be one of: {', '.join(allowed)}."
    if spec.kind == "multi":
        names = [value] if isinstance(value, str) else value
        if not isinstance(names, (list, tuple)) or not all(
                isinstance(name, (str, int)) and not isinstance(name, bool)
                for name in names):
            return _KEEP, f"{spec.label} must be a list of sample names."
        # A number from a hand-written file names its barcode (Dash applied
        # str()); trimmed, blanks dropped: negative controls match exactly.
        names = [str(name).strip() for name in names]
        return [name for name in names if name], None
    if not isinstance(value, str):
        return _KEEP, f"{spec.label} must be text."
    if spec.key == "sample_name" and not value.strip():
        return "sample", None
    return value, None


def _read_value(spec: FieldSpec, value: Any, held: Any = None
                ) -> Tuple[Any, Optional[str]]:
    """(value to write or ``_KEEP``, refusal sentence or None); ``held`` is
    the value the configuration holds for the key."""
    if spec.kind in NUMBER_KINDS:
        return _read_number(spec, value)
    if spec.kind == "path":
        return _read_path(spec, value)
    return _read_other(spec, value, held)


# --------------------------------------------------------------------------- #
# The folders
# --------------------------------------------------------------------------- #

def input_folder_errors(nanopore_dir: str, sample_handling: Any,
                        processing_mode: Any) -> List[str]:
    """Existence and sample-handling-layout checks for the input folder.

    Returns the sentences (empty when valid or unset). "by_barcode" means a
    subfolder per sample (conventional barcode<NN> and custom-named folders);
    the detector in ``core.utils.auto_detect`` decides, so the rules cannot
    drift. A real-time run's watched folder may be empty at Apply (files
    arrive during the run); one that already holds files is checked like
    batch input (audit round 5, C13).
    """
    if not (nanopore_dir and nanopore_dir.strip()):
        return []
    if not os.path.exists(nanopore_dir):
        return [f"Nanopore directory does not exist: {nanopore_dir}"]
    if not os.path.isdir(nanopore_dir):
        return [f"Nanopore path is not a directory: {nanopore_dir}"]
    from nanometa_live.core.utils.auto_detect import (
        detect_sample_handling,
        find_sample_subdirs,
    )
    if processing_mode != "batch":
        try:
            has_content = any(not entry.startswith(".") for entry in os.listdir(nanopore_dir))
        except OSError:
            has_content = False
        if not has_content:
            return []
    try:
        detected_mode, detected_reason = detect_sample_handling(nanopore_dir)
        sample_dirs = find_sample_subdirs(nanopore_dir)
        fastq_files = glob.glob(os.path.join(nanopore_dir, "*.fastq*"))
    except OSError:
        return [f"Nanopore directory cannot be read: {nanopore_dir}"]
    if sample_handling == "by_barcode" and not sample_dirs:
        suggestion = ""
        if detected_mode and detected_mode != "by_barcode":
            suggestion = (f" Auto-detection suggests '{detected_mode}' "
                          f"for this directory ({detected_reason}).")
        return ["By-barcode mode selected but no per-sample subdirectories with "
                f"FASTQ files found in {nanopore_dir}. by_barcode accepts "
                "conventional 'barcode01', 'barcode02', ... and any custom-named "
                "folder containing FASTQ files (e.g. 'Turex/', 'Zymo/'). For flat "
                "file directories, switch to 'Single sample' or 'Per file' mode."
                + suggestion]
    if sample_handling in ("single_sample", "per_file") and not fastq_files and sample_dirs:
        suggestion = ""
        if detected_mode == "by_barcode":
            suggestion = f" Auto-detection confirms 'by_barcode' ({detected_reason})."
        return [f"No FASTQ files found directly in {nanopore_dir}, but per-sample "
                f"subdirectories exist ({', '.join(d.name for d in sample_dirs[:3])}"
                + (", ..." if len(sample_dirs) > 3 else "")
                + "). For per-sample directories, use 'By barcode' handling mode."
                + suggestion]
    return []


def database_folder_errors(kraken_db: str) -> List[str]:
    """Existence and Kraken2-format checks for the database folder, through
    ``check_kraken_db`` (the one definition the launch gate also uses)."""
    if not (kraken_db and kraken_db.strip()):
        return []
    if not os.path.exists(kraken_db):
        return [f"Kraken2 database does not exist: {kraken_db}"]
    if not os.path.isdir(kraken_db):
        return [f"Kraken2 database path is not a directory: {kraken_db}"]
    from nanometa_live.core.utils.kraken_utils import check_kraken_db
    valid, missing_files = check_kraken_db(kraken_db)
    if not valid:
        return ["Invalid Kraken2 database format. "
                f"Missing required files: {', '.join(missing_files)}"]
    return []


def parse_database_folder(value: Any) -> Tuple[Optional[str], Optional[ConfigRefusal]]:
    """(the database folder, None) or (None, the refusal) for a database
    path given outside the form (a downloaded database): the field's path
    grammar, the required sentence and the checks an Apply that edits the
    database makes (``database_folder_errors``)."""
    spec = FIELD_BY_KEY["kraken_db"]
    path, sentence = _read_path(spec, value)
    if sentence is None and not path:
        sentence = REQUIRED_SENTENCES["kraken_db"]
    if sentence is None:
        errors = database_folder_errors(path)
        sentence = " ".join(errors) if errors else None
    if sentence is not None:
        return None, _refusal({"kraken_db": sentence})
    return path, None


# --------------------------------------------------------------------------- #
# The Apply
# --------------------------------------------------------------------------- #

def _effective(key: str, read: Mapping[str, Any], current: Mapping[str, Any]) -> Any:
    """The value ``key`` has after the Apply: the read value, else the
    current configuration's, else the field's default."""
    if key in read:
        return read[key]
    return current.get(key, FIELD_BY_KEY[key].default)


def _layout_value(key: str, values, read, current) -> Any:
    """The sample handling or processing mode the input folder is checked
    against: the effective value, or None when the Apply gives the key as
    None (Dash's form without a value; the layout rule of that key is then
    not applied, as Dash's Apply did)."""
    if key not in read and key in values and values[key] is None:
        return None
    return _effective(key, read, current)


#: The keys whose presence in an Apply has a folder checked on disk: the
#: input folder is checked against its sample handling and processing mode.
_FOLDER_CHECKED_BY = {
    "nanopore_output_directory": ("nanopore_output_directory", "sample_handling",
                                  "processing_mode"),
    "kraken_db": ("kraken_db",),
}


def _check_folders(values, read, current, refusals, check_unedited: bool) -> None:
    """A required folder must be named; it is checked on disk when
    ``check_unedited`` or when the Apply gives one of the keys it is checked
    by (``_FOLDER_CHECKED_BY``)."""
    from nanometa_live.core.utils.path_utils import normalise_path

    handling = _layout_value("sample_handling", values, read, current)
    mode = _layout_value("processing_mode", values, read, current)
    for key, check in (("nanopore_output_directory",
                        lambda p: input_folder_errors(p, handling, mode)),
                       ("kraken_db", database_folder_errors)):
        if key in refusals:
            continue
        path = read[key] if key in read else normalise_path(current.get(key) or "")
        if not path:
            errors = [REQUIRED_SENTENCES[key]]
        elif check_unedited or any(k in values for k in _FOLDER_CHECKED_BY[key]):
            errors = check(path)
        else:
            errors = []
        if errors:
            refusals[key] = " ".join(errors)


def _check_read_lengths(read, current, refusals) -> None:
    """The longest read kept is empty (no limit) or at least the shortest."""
    if "chopper_maxlength" in refusals:
        return
    maximum = _finite(read["chopper_maxlength"] if "chopper_maxlength" in read
                      else current.get("chopper_maxlength") or None)
    if maximum is None:
        return
    minimum = _finite(_effective("chopper_minlength", read, current))
    floor = max(1, minimum if minimum is not None else 1)
    if maximum < floor:
        refusals["chopper_maxlength"] = (
            f"{FIELD_BY_KEY['chopper_maxlength'].label} must be empty for no limit, "
            f"or at least the minimum read length of {int(floor)} bp.")


def _read_source(values, current, refusals) -> Any:
    """The new ``pipeline_source``, or ``_KEEP``: the three parts given in
    ``values`` over the parts of the current source. A kind given as None
    leaves the source as it is (Dash's form without a source kind)."""
    parts = ("pipeline_source_type", "pipeline_branch", "pipeline_local_path")
    if not any(key in values for key in parts) or (
            "pipeline_source_type" in values and values["pipeline_source_type"] is None):
        return _KEEP
    given = dict(zip(parts, pipeline_source_parts(current.get("pipeline_source"))))
    for key in parts:
        if key not in values:
            continue
        value = "" if values[key] is None else values[key]
        if not isinstance(value, str):
            refusals[key] = f"{FIELD_BY_KEY[key].label} must be text."
        given[key] = value
    kind, branch, location = (given[key] for key in parts)
    if refusals.keys() & set(parts):
        return _KEEP
    if kind == "remote":
        return f"remote:{branch.strip() or 'master'}"
    if kind == "url":
        if not location.strip():
            refusals["pipeline_local_path"] = URL_SOURCE_REQUIRED
            return _KEEP
        if pipeline_source_parts(location.strip())[0] != "url":
            refusals["pipeline_local_path"] = URL_SOURCE_NOT_A_URL
            return _KEEP
        return location.strip()
    if kind != "local":
        allowed = ", ".join(c for c, _label in FIELD_BY_KEY["pipeline_source_type"].choices)
        refusals["pipeline_source_type"] = (
            f"{FIELD_BY_KEY['pipeline_source_type'].label} must be one of: {allowed}.")
        return _KEEP
    from nanometa_live.core.utils.path_utils import normalise_path
    path = normalise_path(location) if "\x00" not in location else location
    if not path:
        refusals["pipeline_local_path"] = LOCAL_SOURCE_REQUIRED
    elif not os.path.isdir(path):
        refusals["pipeline_local_path"] = f"Local pipeline path does not exist: {path}"
    else:
        return path
    return _KEEP


def _check_held_results_folder(values, current, refusals) -> None:
    """The results folder the configuration holds, when the Apply does not
    give one: the results folder is derived from it, so a value that cannot
    name a folder (a number, a list) refuses the Apply with the field's
    sentence instead of failing the derivation."""
    key = "results_dir_override"
    if key not in values and current.get(key) is not None:
        _value, sentence = _read_path(FIELD_BY_KEY[key], current[key])
        if sentence is not None:
            refusals[key] = sentence


def _refusal(refusals: Mapping[str, str]) -> ConfigRefusal:
    order = [spec.key for spec in FIELDS]
    fields = {key: refusals[key] for key in sorted(refusals, key=order.index)}
    return ConfigRefusal(title=REFUSAL_TITLE, message=refusal_message(list(fields.values())),
                         level=REFUSAL_LEVEL, fields=fields)


def _built(current, read, source) -> Dict[str, Any]:
    from nanometa_live.app.utils.outdir_resolution import resolve_run_outdir
    from nanometa_live.core.utils.path_utils import normalise_config_paths

    config = dict(current)
    config.update(read)
    if source is not _KEEP:
        config["pipeline_source"] = source
    # The results folder is derived from the run name, or is the override
    # (never configured directly; CLAUDE.md "Run output directory").
    config["results_output_directory"] = resolve_run_outdir(config)
    # An Apply that names an input folder and a database takes the session
    # out of visualization-only mode, so Start comes back.
    if (config.get("nanopore_output_directory") and config.get("kraken_db")
            and config.get("visualization_only")):
        config["visualization_only"] = False
    normalise_config_paths(config)
    return config


def parse_config_values(values: Mapping[str, Any], current: Mapping[str, Any],
                        *, check_unedited_folders: bool = True
                        ) -> Tuple[Optional[dict], Optional[ConfigRefusal]]:
    """(the configuration after the Apply, None), or (None, the refusal).

    ``values`` holds the Apply's values by configuration key (see the module
    docstring); keys that name no field are ignored. Never raises for any
    value: every refused value is a sentence naming its field by its label.

    The input folder and the database must always be named. They are
    checked on disk on every Apply (Dash's, which sends every field), or,
    with ``check_unedited_folders`` False (the configuration service, whose
    page sends only the keys it edits), only when the Apply gives the folder
    or a key it is checked against: a database on an unmounted drive does
    not refuse an Update Interval change, and readiness still reports it and
    gates Start.
    """
    current = dict(current or {})
    values = values or {}
    read: Dict[str, Any] = {}
    refusals: Dict[str, str] = {}
    for spec in FIELDS:
        if spec.kind == "source" or spec.key not in values:
            continue
        value, sentence = _read_value(spec, values[spec.key], current.get(spec.key))
        if sentence is not None:
            refusals[spec.key] = sentence
        elif value is not _KEEP:
            read[spec.key] = value
    source = _read_source(values, current, refusals)
    _check_held_results_folder(values, current, refusals)
    _check_folders(values, read, current, refusals, check_unedited_folders)
    _check_read_lengths(read, current, refusals)
    if refusals:
        return None, _refusal(refusals)
    return _built(current, read, source), None
