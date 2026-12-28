"""The Configuration form a configuration gives: one view for Dash and React.

``form_values`` is the form loader: the value each of the 45 widgets shows
for a configuration (``initialize_form_from_config`` in Dash returns it).
``gather_configuration`` states the whole form as ``ConfigurationView``:
the fields of ``configuration_fields.FIELDS`` by group, each with its words,
bounds, options, value text and the state the processing mode, the sample
handling and the pipeline source give it, plus the derived results folder
and, during a run, the note that the run keeps its folders.
``path_check`` and ``path_feedback`` give the sentence a typed path earns;
``sample_handling_autodetect`` the auto-detect line under Sample Handling.

Every word about the data is decided here; the browser only selects among
the states the view carries (``by_mode``, ``shown_when``).
"""

from __future__ import annotations

import glob
import logging
import os
import threading
from collections import OrderedDict
from dataclasses import dataclass
from typing import Any, Dict, Mapping, Optional, Tuple, Union

from nanometa_live.core.config.config_loader import default_config
from nanometa_live.viewmodels.configuration_fields import (
    FIELD_BY_KEY, FIELDS, FROM_CONFIGURATION_FILE, GROUPS, MODE_STATES, MODES,
    NUMBER_KINDS, FieldSpec, choice_options, is_valid_text, pipeline_source_parts,
    refusal_sentence)

logger = logging.getLogger(__name__)

#: The note of a configuration applied while a run is active (Dash's toast).
RUN_PINNED_NOTE = (
    "The display settings, the watchlist, the negative controls and the "
    "minimum reads take effect now. The running analysis keeps its input "
    "and results folders; pipeline settings apply to the next Start.")
#: The note of a folder field the running analysis keeps.
FOLDER_PINNED_NOTE = ("The running analysis keeps this folder; change it "
                      "after the run has ended.")
#: The keys the running analysis keeps (``RUNNING_RUN_PATH_KEYS`` minus the
#: computed folder, which no field edits).
_PINNED_FIELDS = ("nanopore_output_directory", "results_dir_override")
#: The fields the sample-handling auto-detect line describes.
_AUTODETECT_FOLLOWS = ("nanopore_output_directory", "sample_handling")
DEFAULT_SOURCE_NAME = "Default Configuration"

#: Dash's path feedback sentences.
DIRECTORY_FOUND = "Directory found."
DIRECTORY_MISSING = "Directory does not exist."
NOT_A_DIRECTORY = "Path is not a directory."
VALID_DATABASE = "Valid Kraken2 database found."
RESULTS_OF_NANOMETA = ("This folder already contains Nanometa Live results. "
                       "Start will prompt to archive or resume.")
RESULTS_OF_OTHERS = ("This folder contains data not created by Nanometa Live. "
                     "Start will require moving it to a subfolder first.")
#: Sentences for the states Dash drew as an icon only.
DIRECTORY_NOT_WRITABLE = "The directory is not writable."
DIRECTORY_CREATED = "Directory does not exist; it will be created."
PARENT_NOT_WRITABLE = ("Directory does not exist, and the folder above it is "
                       "not writable.")
NO_MAIN_NF = "The directory has no main.nf."
#: A repository URL written into a configuration file: kept as given, named
#: as such, and not accepted by Start (``validate_pipeline_source``).
URL_SOURCE_LABEL = f"Repository URL {FROM_CONFIGURATION_FILE}"
URL_SOURCE_SENTENCE = ("This pipeline source is a repository URL, which Start "
                       "does not accept. Choose a branch or a local folder.")
URL_SOURCE_REQUIRED = ("A pipeline source is required: choose a branch or a "
                       "local folder.")
#: A typed path that holds a NUL character.
PATH_NOT_VALID = "This is not a valid path."
AUTODETECT_ENTER = "Auto-detect: enter an existing folder to preview the layout."
AUTODETECT_NONE = "Auto-detect: no FASTQ files or sample subdirectories found."


@dataclass(frozen=True)
class PathFeedback:
    """A sentence about a typed path, with its level: ok, info, warning or
    danger."""
    level: str
    sentence: str


@dataclass(frozen=True)
class ModeState:
    """A field's state in one processing mode: whether it can be edited,
    its help, and the value it is held at (None: its own value)."""
    mode: str
    enabled: bool
    help: Optional[str]
    value: Optional[bool]


ValueText = Union[str, bool, Tuple[str, ...]]


@dataclass(frozen=True)
class FieldView:
    """One field as the page shows it.

    ``value_text`` is the value in the form a page sends it back: a text,
    a boolean for a switch, a tuple of texts for a multiple choice.
    ``shown`` is whether the field is shown for the configuration's own
    values, ``shown_when`` the rule it follows for a draft ((key, values):
    shown while that field holds one of the values). ``by_mode`` holds the
    field's state in each processing mode where it depends on the mode.
    ``refusal`` is the sentence a refused number reads. ``note`` is a
    sentence beside the field (the auto-detect line, the run's pin, a
    repository-URL source) at ``note_level``. ``browse`` says whether the
    field offers a folder browser. ``minimum_exclusive`` says that the
    minimum itself is refused (the E-value's 0). ``note_follows`` names the
    fields whose applied values the note describes: a page whose draft
    edits one of them does not show it.
    """
    key: str
    label: str
    help: Optional[str]
    tooltip: Optional[str]
    kind: str
    value_text: ValueText
    options: Tuple[Tuple[str, str], ...]
    minimum: Optional[float]
    maximum: Optional[float]
    step: Optional[float]
    enabled: bool
    note: Optional[str]
    note_level: Optional[str] = None
    placeholder: Optional[str] = None
    badge: Optional[str] = None
    required: bool = False
    shown: bool = True
    shown_when: Optional[Tuple[str, Tuple[str, ...]]] = None
    by_mode: Tuple[ModeState, ...] = ()
    refusal: Optional[str] = None
    browse: bool = False
    minimum_exclusive: bool = False
    note_follows: Tuple[str, ...] = ()


@dataclass(frozen=True)
class ConfigurationView:
    """The Configuration form of one configuration version. ``edit_version``
    is the version a page's draft is based on and sends with Apply: the
    version of the last change other than the offline switch (final fix
    wave, F-I1)."""
    version: str
    groups: Tuple[Tuple[str, Tuple[FieldView, ...]], ...]
    derived_results_folder: str
    run_pinned: bool
    pinned_note: Optional[str]
    offline: bool
    source_name: str
    edit_version: str = ""


# --------------------------------------------------------------------------- #
# The form loader
# --------------------------------------------------------------------------- #

def _truthy(value: Any, *true_texts: str) -> bool:
    if isinstance(value, str):
        return value in true_texts or value.lower() in ("true", "yes", "y", "1")
    return bool(value)


def _blank_if_none(value: Any) -> Any:
    return "" if value is None else value


def _shown_choices(config: Mapping[str, Any], defaults: Mapping[str, Any],
                   warn: bool) -> Tuple[Any, str, Any]:
    """(quality filter, minimap2 preset, assembly scope) as the form can
    show them: fastp shows chopper, a preset nanometanf refuses map-ont, an
    unknown scope the default. With ``warn``, fastp and miniasm are logged."""
    from nanometa_live.core.config.parameter_mapping import (
        _VALID_MINIMAP2_PRESETS, _coerce_minimap2_preset)
    qc_tool = config.get("qc_tool", defaults.get("qc_tool"))
    if qc_tool == "fastp":
        if warn:
            logger.warning(
                "qc_tool 'fastp' is no longer offered in the Configuration tab; "
                "the form shows chopper, and Apply Settings will save chopper. "
                "Keep fastp by editing the config file instead.")
        qc_tool = "chopper"
    if config.get("assembler", defaults.get("assembler")) == "miniasm" and warn:
        logger.warning(
            "assembler 'miniasm' is no longer offered in the Configuration "
            "tab: it writes no assembly statistics and has no build for "
            "this platform. The form shows flye, and Apply Settings will "
            "save flye. Keep miniasm by editing the config file instead.")
    preset = str(config.get("minimap2_preset", "map-ont") or "map-ont")
    if preset not in _VALID_MINIMAP2_PRESETS:
        preset = _coerce_minimap2_preset(preset) if warn else "map-ont"
    scope = config.get("assembly_scope", defaults.get("assembly_scope"))
    if scope not in ("metagenome", "targeted", "both"):
        scope = defaults["assembly_scope"]
    return qc_tool, preset, scope


#: The choice fields whose value ``form_values`` passes through unchanged, so
#: a value the form does not list can reach the select (its options then
#: offer it, ``choice_options``). The other choices are replaced by a listed
#: one (``_shown_choices``; the assembler is always flye). The quality
#: filter is replaced only when it is fastp.
HELD_CHOICE_KEYS = ("processing_mode", "sample_handling", "pipeline_profile",
                    "validation_method", "qc_tool")


def form_values(config: Optional[Mapping[str, Any]], *, warn: bool = False
                ) -> Dict[str, Any]:
    """The value each Dash widget shows for ``config``, by widget id.

    A key the configuration lacks shows its default (``default_config``).
    No value of an optional number shows as "" (``chopper_maxlength`` as
    None, Dash's form loader's choice); the choices the form cannot show
    are replaced as ``_shown_choices`` states, the assembler is always flye
    (miniasm is not offered); a pipeline source is split into its kind,
    branch and location (``pipeline_source_parts``). With ``warn``, a fastp
    or miniasm choice is logged (Dash's form loader does; the view does
    not, on every request). The genome storage shows the configuration's
    value, empty when it holds none (CFG-04).
    """
    config = dict(config or {})
    defaults = default_config()

    def get(key: str) -> Any:
        return config.get(key, defaults.get(key))

    qc_tool, preset, scope = _shown_choices(config, defaults, warn)
    negatives = config.get("negative_control_samples") or []
    kind, branch, location = pipeline_source_parts(get("pipeline_source"))
    values = {
        "analysis_name": get("analysis_name"),
        "nanopore_output_directory": config.get("nanopore_output_directory", ""),
        "kraken_db": config.get("kraken_db", ""),
        # The field shows the operator's override, never the computed folder.
        "results_dir_override": config.get("results_dir_override", ""),
        "update_interval_seconds": get("update_interval_seconds"),
        "realtime_timeout_minutes": _blank_if_none(get("realtime_timeout_minutes")),
        "default_reads_per_level": get("default_reads_per_level"),
        "kraken_memory_mapping": _truthy(
            config.get("kraken_memory_mapping", True), "--memory-mapping"),
        "blast_validation": _truthy(config.get("blast_validation", True)),
        "validation_method": get("validation_method"),
        "minimap2_preset": preset,
        "minimap2_min_mapq": get("minimap2_min_mapq"),
        "e_val_cutoff": get("e_val_cutoff"),
        # The configuration's value; none shows empty, and the field's
        # placeholder names the default its users apply (CFG-04, the
        # owner's answer of 2026-12-03). Filling in the data folder made a
        # fresh visualization-mode page differ from its configuration.
        "genome_cache_dir": config.get("genome_cache_dir") or "",
        "max_cpus": _blank_if_none(config.get("max_cpus")),
        "gui_port": get("gui_port"),
        "pipeline_profile": config.get("pipeline_profile", "conda"),
        "pipeline_source_type": kind,
        "pipeline_branch": branch,
        "pipeline_local_path": location,
        "processing_mode": get("processing_mode"),
        "sample_handling": get("sample_handling"),
        "sample_name": config.get("sample_name", "sample"),
        "negative_control_samples": [negatives] if isinstance(negatives, str) else negatives,
        "qc_tool": qc_tool,
        "skip_nanoplot": bool(config.get("skip_nanoplot", False)),
        "kraken2_enable_incremental": bool(config.get("kraken2_enable_incremental", True)),
        "batch_chunking": bool(get("batch_chunking")),
        "enable_krona_plots": bool(config.get("enable_krona_plots", False)),
        "enable_nanopore_stats_mqc": bool(config.get("enable_nanopore_stats_mqc", False)),
        "chopper_minlength": get("chopper_minlength"),
        "chopper_quality": get("chopper_quality"),
        "chopper_maxlength": config.get("chopper_maxlength") or None,
        "filtlong_min_length": get("filtlong_min_length"),
        "validation_identity_threshold": get("validation_identity_threshold"),
        "kraken2_confidence": get("kraken2_confidence"),
        "kraken2_minimum_hit_groups": get("kraken2_minimum_hit_groups"),
        "max_file_age_minutes": _blank_if_none(config.get("max_file_age_minutes")),
        "min_reads_for_validation": get("min_reads_for_validation"),
        "enable_assembly": bool(config.get("enable_assembly", False)),
        "assembler": "flye",
        "assembly_scope": scope,
        "assembly_min_depth": get("assembly_min_depth"),
        "assembly_batch_interval": get("assembly_batch_interval"),
        "assembly_allow_low_depth": bool(config.get("assembly_allow_low_depth", False)),
    }
    return {spec.widget: values[spec.key] for spec in FIELDS}


# --------------------------------------------------------------------------- #
# Path feedback
# --------------------------------------------------------------------------- #

def _directory_check(path: str) -> PathFeedback:
    if not os.path.exists(path):
        return PathFeedback("danger", DIRECTORY_MISSING)
    if not os.path.isdir(path):
        return PathFeedback("danger", NOT_A_DIRECTORY)
    return PathFeedback("ok", DIRECTORY_FOUND)


def _database_check(path: str) -> PathFeedback:
    from nanometa_live.core.utils.kraken_utils import check_kraken_db
    found = _directory_check(path)
    if found.level != "ok":
        return found
    _valid, missing = check_kraken_db(path)
    if missing:
        return PathFeedback("warning", f"Missing database files: {', '.join(missing)}")
    return PathFeedback("ok", VALID_DATABASE)


def results_folder_contents(path: str) -> Optional[PathFeedback]:
    """Dash's advisory about a results folder that already holds results:
    those of an earlier Nanometa Live run (Start offers to archive or
    resume), or data of another program (Start asks to move it first)."""
    from nanometa_live.core.workflow.backend_manager import BackendManager
    try:
        found = BackendManager.detect_existing_results(path)
    except OSError as exc:
        logger.debug("detect_existing_results(%s) failed: %s", path, exc)
        return None
    if not found:
        return None
    if BackendManager.read_run_metadata(path) is not None:
        return PathFeedback("warning", RESULTS_OF_NANOMETA)
    return PathFeedback("danger", RESULTS_OF_OTHERS)


def results_folder_state(path: str) -> PathFeedback:
    """What Dash's results-folder icon states: found (and writable), not
    writable, not a directory, to be created, or not creatable."""
    if os.path.exists(path):
        if not os.path.isdir(path):
            return PathFeedback("danger", NOT_A_DIRECTORY)
        if os.access(path, os.W_OK):
            return PathFeedback("ok", DIRECTORY_FOUND)
        return PathFeedback("warning", DIRECTORY_NOT_WRITABLE)
    parent = os.path.dirname(path)
    if parent and os.path.exists(parent) and os.access(parent, os.W_OK):
        return PathFeedback("info", DIRECTORY_CREATED)
    return PathFeedback("warning", PARENT_NOT_WRITABLE)


def _pipeline_check(path: str) -> PathFeedback:
    found = _directory_check(path)
    if found.level != "ok":
        return found
    if not os.path.exists(os.path.join(path, "main.nf")):
        return PathFeedback("warning", NO_MAIN_NF)
    return found


def path_check(key: str, text: Any, config: Optional[Mapping[str, Any]] = None
               ) -> Optional[PathFeedback]:
    """The feedback the path ``text`` typed into the field ``key`` earns, or
    None for an empty text and for a field that has none.

    The input folder and the database read Dash's sentences; the results
    folder reads Dash's advisory about its contents where there is one, else
    the state Dash drew as an icon; the local pipeline path the icon's state
    (a directory with a main.nf is found), and a repository URL there the
    sentence that Start does not accept it. ``config`` is accepted for the
    fields whose check will depend on it; none does today.
    """
    if not isinstance(text, str) or not text.strip():
        return None
    if "\x00" in text:
        return PathFeedback("danger", PATH_NOT_VALID)
    if key == "nanopore_output_directory":
        return _directory_check(text)
    if key == "kraken_db":
        return _database_check(text)
    if key == "results_dir_override":
        path = os.path.expanduser(text)
        return results_folder_contents(path) or results_folder_state(path)
    if key == "pipeline_local_path":
        if pipeline_source_parts(text.strip())[0] == "url":
            return PathFeedback("warning", URL_SOURCE_SENTENCE)
        return _pipeline_check(os.path.expanduser(text))
    return None


def path_feedback(key: str, text: Any, config: Optional[Mapping[str, Any]] = None
                  ) -> Optional[str]:
    """The sentence of ``path_check``, or None."""
    check = path_check(key, text, config)
    return check.sentence if check else None


@dataclass(frozen=True)
class _InputScan:
    """What the auto-detect line and the negative-control options read
    from the input folder: the suggested handling, the sample folders
    (their names when valid text, their number, whether one is
    barcode-named) and the number of FASTQ files at the top."""
    detected: str
    sample_names: Tuple[str, ...]
    sample_count: int
    barcoded: bool
    flat_count: int


#: The input folder's scan by (real path, the folder's mtime, each direct
#: subfolder's name and mtime): a file added at the top moves the first, a
#: sample folder's first FASTQ the second. At most ``_INPUT_SCAN_MAX``.
_input_scan_memo: "OrderedDict[Tuple[Any, ...], _InputScan]" = OrderedDict()
_INPUT_SCAN_MAX = 8
_input_scan_lock = threading.Lock()


def clear_configuration_memo() -> None:
    """Empty the input-folder scan memo (both reset paths call this)."""
    with _input_scan_lock:
        _input_scan_memo.clear()


def _scan_key(path: str) -> Tuple[Any, ...]:
    real = os.path.realpath(path)
    subdirs = []
    with os.scandir(real) as entries:
        for entry in entries:
            try:
                if entry.is_dir():
                    subdirs.append((entry.name, entry.stat().st_mtime_ns))
            except OSError:
                continue
    return real, os.stat(real).st_mtime_ns, tuple(sorted(subdirs))


def _input_scan(path: str) -> Optional[_InputScan]:
    """The scan of the input folder ``path`` (memoised), or None when it
    is not a readable folder."""
    from nanometa_live.core.utils import auto_detect
    if "\x00" in path or not os.path.isdir(path):
        return None
    try:
        key = _scan_key(path)
        with _input_scan_lock:
            held = _input_scan_memo.get(key)
            if held is not None:
                _input_scan_memo.move_to_end(key)
                return held
        detected, _reason = auto_detect.detect_sample_handling(path)
        sample_dirs = auto_detect.find_sample_subdirs(path)
        flat = (glob.glob(os.path.join(path, "*.fastq*"))
                + glob.glob(os.path.join(path, "*.fq*")))
    except (OSError, ValueError) as exc:
        logger.debug("Auto-detect preview failed for %s: %s", path, exc)
        return None
    scan = _InputScan(
        detected=detected,
        sample_names=tuple(d.name for d in sample_dirs if is_valid_text(d.name)),
        sample_count=len(sample_dirs),
        barcoded=any(auto_detect.is_barcode_named(d.name) for d in sample_dirs),
        flat_count=len(flat))
    with _input_scan_lock:
        _input_scan_memo[key] = scan
        while len(_input_scan_memo) > _INPUT_SCAN_MAX:
            _input_scan_memo.popitem(last=False)
    return scan


def sample_handling_autodetect(folder: Any, mode: Any) -> Optional[PathFeedback]:
    """The auto-detect line under Sample Handling for the input folder
    ``folder`` and the chosen handling ``mode``: the layout found, the
    number of sample folders or FASTQ files, the suggested handling and,
    when the choice differs, the advice to switch. None for an empty folder
    text or an unreadable folder. The folder's scan is memoised
    (``_input_scan``)."""
    if not folder or not str(folder).strip():
        return None
    path = os.path.expanduser(str(folder).strip())
    if "\x00" in path or not os.path.isdir(path):
        return PathFeedback("info", AUTODETECT_ENTER)
    scan = _input_scan(path)
    if scan is None:
        return None
    if scan.sample_count:
        layout = "barcoded" if scan.barcoded else "subdirectory-per-sample"
        count = f"{scan.sample_count} sample folder" + (
            "s" if scan.sample_count != 1 else "")
    elif scan.flat_count:
        layout = "flat"
        count = f"{scan.flat_count} FASTQ file" + ("s" if scan.flat_count != 1 else "")
    else:
        return PathFeedback("warning", AUTODETECT_NONE)
    detected = scan.detected
    mismatch = bool(mode) and mode != detected
    tail = (f" Current selection ({mode}) does not match; "
            f"consider switching to {detected}." if mismatch else "")
    return PathFeedback(
        "warning" if mismatch else "ok",
        f"Detected layout: {layout} with {count} -> suggested mode: {detected}.{tail}")


def negative_control_options(samples: Any, selected: Any, input_folder: Any
                             ) -> Tuple[str, ...]:
    """The names the Negative Controls field offers: the detected samples,
    the input folder's sample folders and the names already saved, without
    "All Samples", sorted. A saved name is offered even when no sample of
    this run carries it, so a declaration made before the run is kept. A
    name that is not valid text (an undecodable folder name) is left out."""
    folders: Tuple[str, ...] = ()
    if input_folder and str(input_folder).strip():
        from nanometa_live.core.utils.path_utils import normalise_path
        scan = _input_scan(normalise_path(str(input_folder)))
        folders = scan.sample_names if scan else ()
    names = []
    for source in (samples or [], folders, selected or []):
        for name in ([source] if isinstance(source, str) else source):
            if (name and name != "All Samples" and str(name) not in names
                    and is_valid_text(str(name))):
                names.append(str(name))
    return tuple(sorted(names))


# --------------------------------------------------------------------------- #
# The view
# --------------------------------------------------------------------------- #

def _number_text(spec: FieldSpec, value: Any) -> str:
    if value is None or value == "":
        return ""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return str(value)
    if spec.kind != "decimal" and float(value).is_integer():
        return str(int(value))
    return repr(float(value))


def _value_text(spec: FieldSpec, value: Any) -> ValueText:
    if spec.kind == "switch":
        return bool(value)
    if spec.kind == "multi":
        return tuple(str(v) for v in (value or ()))
    if spec.kind in NUMBER_KINDS:
        return _number_text(spec, value)
    return "" if value is None else str(value)


def _by_mode(spec: FieldSpec) -> Tuple[ModeState, ...]:
    if not any((spec.key, mode) in MODE_STATES for mode in MODES):
        return ()
    states = []
    for mode in MODES:
        enabled, value, help_text = MODE_STATES.get((spec.key, mode),
                                                    (True, None, spec.help))
        states.append(ModeState(mode, enabled, help_text, value))
    return tuple(states)


def source_type_options(kind: Any) -> Tuple[Tuple[str, str], ...]:
    """The kinds the source select offers: a remote branch and a local path,
    and, while the configured source is a repository URL, that kind under
    its own label, so the form shows it and an unchanged Apply keeps it."""
    choices = FIELD_BY_KEY["pipeline_source_type"].choices
    return choices + (("url", URL_SOURCE_LABEL),) if kind == "url" else choices


def location_presentation(kind: Any) -> Tuple[str, bool, Optional[str],
                                               Optional[str], Optional[str]]:
    """(label, folder browser, help, note, note level) of the pipeline
    location field for the source kind ``kind``: a repository URL from a
    configuration file takes its own label, has no folder browser and states
    that Start does not accept it (C3); otherwise the field's own words."""
    if kind == "url":
        return URL_SOURCE_LABEL, False, None, URL_SOURCE_SENTENCE, "warning"
    spec = FIELD_BY_KEY["pipeline_local_path"]
    return spec.label, spec.browse, spec.help, None, None


def _options(spec: FieldSpec, value: Any, samples: Any, config: Mapping[str, Any]
             ) -> Tuple[Tuple[str, str], ...]:
    if spec.kind == "multi":
        names = negative_control_options(
            samples, value, config.get("nanopore_output_directory"))
        return tuple((n, n) for n in names)
    if spec.key == "pipeline_source_type":
        return source_type_options(value)
    if spec.kind == "choice":
        return choice_options(spec, value)
    if spec.key == "pipeline_branch" and value and value not in dict(spec.choices):
        # The configured branch is offered even when the list lacks it.
        return spec.choices + ((value, value),)
    return spec.choices


def _field_view(spec: FieldSpec, values: Mapping[str, Any], config: Mapping[str, Any],
                samples: Any, run_pinned: bool) -> FieldView:
    value = values[spec.widget]
    mode = values["processing-mode-input"]
    by_mode = _by_mode(spec)
    enabled, help_text = True, spec.help
    for state in by_mode:
        if state.mode == mode:
            # The value the mode holds the field at travels in by_mode only:
            # value_text stays what the configuration stores, so a page that
            # changes the mode shows the stored value again (Task 7, I1).
            enabled, help_text = state.enabled, state.help
    shown = True
    if spec.shown_when:
        other, allowed = spec.shown_when
        other_spec = next(f for f in FIELDS if f.key == other)
        shown = values[other_spec.widget] in allowed
    note = note_level = None
    note_follows: Tuple[str, ...] = ()
    label, browse = spec.label, spec.browse
    if spec.key == "pipeline_local_path" and values["pipeline-source-type-input"] == "url":
        label, browse, help_text, note, note_level = location_presentation("url")
    elif run_pinned and spec.key in _PINNED_FIELDS:
        note, note_level = FOLDER_PINNED_NOTE, "info"
    elif spec.key == "sample_handling":
        line = sample_handling_autodetect(values["nanopore-dir-input"], value)
        if line:
            note, note_level = line.sentence, line.level
            note_follows = _AUTODETECT_FOLLOWS
    number = spec.kind in NUMBER_KINDS
    return FieldView(
        key=spec.key, label=label, help=help_text, tooltip=spec.tooltip,
        kind=spec.kind, value_text=_value_text(spec, value),
        options=_options(spec, value, samples, config),
        minimum=spec.minimum, maximum=spec.maximum, step=spec.step,
        enabled=enabled, note=note, note_level=note_level,
        placeholder=spec.placeholder, badge=spec.badge, required=spec.required,
        shown=shown, shown_when=spec.shown_when, by_mode=by_mode,
        refusal=refusal_sentence(spec) if number else None, browse=browse,
        minimum_exclusive=spec.minimum_exclusive, note_follows=note_follows)


def gather_configuration(*, config: Optional[Mapping[str, Any]],
                         status: Optional[Mapping[str, Any]], samples: Any,
                         version: str, source_name: Optional[str] = None,
                         edit_version: Optional[str] = None
                         ) -> ConfigurationView:
    """The Configuration form of ``config`` (version ``version``).

    ``status`` is the backend status: while it says the run is active the
    folders are pinned to the running analysis's and the derived results
    folder is the run's. ``samples`` are the detected sample names, offered
    as negative controls. ``source_name`` names where the configuration came
    from (a preset's name); without it, "Default Configuration".
    ``edit_version`` is the version a draft is based on (None: ``version``).
    """
    from nanometa_live.app.utils.outdir_resolution import resolve_run_outdir

    config = dict(config or {})
    run_pinned = bool((status or {}).get("running"))
    values = form_values(config)
    groups = tuple(
        (group, tuple(_field_view(spec, values, config, samples, run_pinned)
                      for spec in FIELDS if spec.group == group))
        for group in GROUPS)
    derived = (config.get("results_output_directory") if run_pinned else None) \
        or resolve_run_outdir(config)
    return ConfigurationView(
        version=version, groups=groups, derived_results_folder=derived or "",
        run_pinned=run_pinned, pinned_note=RUN_PINNED_NOTE if run_pinned else None,
        offline=bool(config.get("offline_mode")),
        source_name=source_name or DEFAULT_SOURCE_NAME,
        edit_version=edit_version or version)

