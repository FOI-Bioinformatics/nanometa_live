"""
Pure helpers for the Configuration tab.

Extracted from config_tab.py so the registration function there stays focused on
Dash callback declarations. config_tab.py re-exports these names.
"""

import logging
from datetime import datetime

from dash import html
import dash_bootstrap_components as dbc


def optional_int(value):
    """An optional numeric form field: empty means None, else int."""
    return int(value) if value not in (None, "") else None


def form_config_values(
    *,
    analysis_name,
    nanopore_dir,
    kraken_db,
    results_dir,
    update_interval,
    realtime_timeout_minutes,
    min_reads_per_level,
    memory_mapping,
    blast_validation,
    validation_method,
    e_value_cutoff,
    genome_cache_dir,
    cores,
    gui_port,
    pipeline_profile,
    pipeline_source_type,
    pipeline_branch,
    minimap2_preset,
    minimap2_min_mapq,
    pipeline_local_path,
    processing_mode,
    sample_handling,
    sample_name,
    negative_controls,
    qc_tool,
    skip_nanoplot,
    kraken2_incremental,
    batch_chunking,
    enable_krona,
    enable_nanopore_stats,
    chopper_minlength,
    chopper_quality,
    filtlong_minlength,
    validation_identity,
    kraken2_confidence,
    kraken2_hitgroups,
    chopper_maxlength=None,
    max_file_age_minutes,
    min_reads_for_validation,
    enable_assembly,
    assembler,
    assembly_scope,
    assembly_min_depth,
    assembly_batch_interval,
    assembly_allow_low_depth,
):
    """The Configuration form's widget values keyed by configuration key.

    Each keyword is a widget's value (``FieldSpec.form_keyword``); it is
    passed under the field's key, as ``ConfigService.apply`` takes the
    values of an Apply, and decided there by the one parser
    (``parse_config_values``), so Dash and the API refuse the same values
    with the same sentences. Dash sends every field, so every folder is
    checked on each Dash Apply.
    """
    from nanometa_live.viewmodels.configuration_fields import FIELDS

    form = dict(locals())
    return {spec.key: form[spec.form_keyword] for spec in FIELDS}


def _pipeline_source_from_form(source_type, branch, local_path):
    """Reconstruct the stored ``pipeline_source`` string from the three form
    fields, as the parser builds it: remote:<branch>, a normalised
    local path, or a repository URL as given (``compose_pipeline_source``)."""
    from nanometa_live.viewmodels.configuration_fields import compose_pipeline_source
    if source_type == "local" and local_path:
        from nanometa_live.core.utils.path_utils import normalise_path
        return normalise_path(local_path)
    return compose_pipeline_source(source_type, branch, local_path)


PASSED_OVER = "passed over"


def reload_mark_after(mark, form, dirty):
    """What a form-change check does with the form's mark
    (``config-form-initialized``): None to skip the check and keep the mark,
    ``PASSED_OVER`` to skip it and end the mark, False to compare and end
    it, and ``no_update`` to compare without a mark.

    The follow's mark (``{"reloading_from": <copy>}``,
    ``follow_config_service``): the follow moved the baseline and will
    reload the form; a form that still shows the copy before the follow is
    not an edit. The loader's mark (``{"loaded": <configuration>}``,
    ``initialize_form_from_config``): the values it set off this check are
    not an edit. Anything else (the reloaded form, an edit typed before the
    check came) is compared. A bare True, which both wrote at first, ended
    with whichever check came next, also an edit's."""
    from dash import no_update
    if not isinstance(mark, dict):
        return no_update
    if "loaded" in mark:
        return (False if config_form_dirty(mark["loaded"], form=form)
                else PASSED_OVER)
    if dirty and not config_form_dirty(mark.get("reloading_from"), form=form):
        return None
    return False


def config_form_dirty(snapshot, *, form):
    """Return True when the form state differs from the saved snapshot.

    ``form`` is the dict of current widget values keyed by config name. This
    mirrors what the parser would write, so the "Modified" badge
    reflects every operator-editable field -- the prior inline detector watched
    only a subset, leaving ~14 fields (processing mode, sample handling,
    pipeline source, the QC/feature toggles, ...) able to change silently.
    """
    if not snapshot:
        return False

    # A key the saved config does not carry is shown in the form at its
    # default_config() fallback (the form loader's rule), so that is what it
    # must be compared with. Comparing with None flagged a freshly loaded,
    # unedited form as Modified whenever the config was sparse -- every
    # visualization-mode session.
    from nanometa_live.core.config.config_loader import default_config
    defaults = default_config()

    bool_keys = {
        "kraken_memory_mapping", "blast_validation",
        "skip_nanoplot", "kraken2_enable_incremental", "batch_chunking",
        "enable_krona_plots",
        "enable_nanopore_stats_mqc", "enable_assembly",
        "assembly_allow_low_depth",
    }
    for key, current_val in form.items():
        snapshot_val = snapshot[key] if key in snapshot else defaults.get(key)
        if key == "genome_cache_dir":
            # Shown as held, empty when absent (CFG-04): compared the same way,
            # not with default_config()'s folder.
            snapshot_val = snapshot.get(key) or ""
            current_val = current_val or ""
        if key == "kraken_memory_mapping" and key not in snapshot:
            # Deliberately absent from create_default_config (the resolver's
            # "explicit override wins" rule); the resolver treats absent as
            # True, so the switch's default must compare equal to it.
            snapshot_val = True
        if key in bool_keys:
            current_val = bool(current_val)
            if isinstance(snapshot_val, str):
                snapshot_val = snapshot_val.lower() in (
                    "true", "yes", "y", "1", "--memory-mapping"
                )
            else:
                snapshot_val = bool(snapshot_val)
        if current_val is None and snapshot_val is None:
            continue
        if current_val != snapshot_val:
            return True
    return False


def autosave_session_config(config, configs_dir=None):
    """Persist the applied config to last-session.yaml.

    The file carries no ``watchlist`` key: the configuration holds no
    watchlist, which the watchlist service keeps in the project's state file
    (plan 4d, decision 7). A key the configuration still carried is dropped.

    ``configs_dir`` is the configurations folder; by default the one
    ``NanometaPaths`` resolves from ``config``. Best-effort: any failure is
    logged and swallowed so a save problem never blocks the operator's Apply
    Settings action.
    """
    try:
        from nanometa_live.core.config.config_loader import ConfigLoader
        save_config = {k: v for k, v in dict(config).items() if k != "watchlist"}
        from nanometa_live.core.utils.paths import NanometaPaths
        folder = (configs_dir if configs_dir is not None
                  else NanometaPaths.from_config(save_config).configs)
        loader = ConfigLoader(str(folder))
        loader.save_config(save_config, "last-session.yaml")
        logging.debug("Auto-saved configuration to last-session.yaml")
    except Exception as e:
        logging.warning(f"Failed to auto-save configuration: {e}")


def _build_config_list_items(configs):
    """Build ListGroupItem components for a list of config metadata dicts."""
    items = []
    for i, config in enumerate(configs):
        timestamp = config.get("timestamp", "Unknown")
        try:
            dt = datetime.fromisoformat(timestamp)
            timestamp = dt.strftime("%Y-%m-%d %H:%M:%S")
        except (ValueError, TypeError):
            pass

        filename = config.get("filename", "Unknown")
        is_autosave = filename == "last-session.yaml"

        buttons = [
            dbc.Button(
                "Load",
                id={"type": "load-config-item", "index": i},
                color="primary",
                size="sm",
                className="me-1",
            ),
        ]
        if not is_autosave:
            buttons.append(
                dbc.Button(
                    html.I(className="bi bi-trash"),
                    id={"type": "delete-config-item", "index": i},
                    color="danger",
                    outline=True,
                    size="sm",
                    title="Delete this preset",
                )
            )

        display_name = config.get("name", "Unnamed Configuration")
        if is_autosave:
            display_name = "Last Session (auto-saved)"

        items.append(dbc.ListGroupItem(
            [
                html.Div([
                    html.H5(display_name, className="mb-1"),
                    html.Small(f"Created: {timestamp}", className="text-muted"),
                ]),
                html.Div(buttons, className="d-flex align-items-center"),
            ],
            className="d-flex justify-content-between align-items-center",
        ))
    return items


# Keys that name where the RUNNING pipeline reads and writes. Apply must not
# move them under a live run: the viewer would follow the new
# results_output_directory to an empty folder while the pipeline kept writing
# to the old one, and the header would count a different inbox.
# results_dir_override rides along with the computed directory: pinning only
# the latter left a mid-run Apply free to move where the NEXT run writes, so
# the operator who changed the folder mid-run got no collision modal and no
# Continue on the folder they were watching (round-5 drills, RT4).
RUNNING_RUN_PATH_KEYS = (
    "results_output_directory",
    "results_dir_override",
    "nanopore_output_directory",
)


#: Keys that describe the session rather than the analysis: where it keeps
#: its state, whether it may use the network, how it was launched. Reset
#: restores analysis settings and keeps these.
SESSION_IDENTITY_KEYS = (
    "data_dir", "project_dir", "nanometa_home", "genome_cache_dir",
    "offline_mode", "gui_port", "visualization_only", "main_dir",
)


def reset_preserving_session(defaults, current):
    """``defaults`` with the session-identity keys carried over from ``current``."""
    out = dict(defaults or {})
    for key in SESSION_IDENTITY_KEYS:
        if current and key in current:
            out[key] = current[key]
    return out
