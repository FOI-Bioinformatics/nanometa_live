"""
Configuration tab callbacks for Nanometa Live.

This module defines the callbacks for the configuration tab, which allows
users to configure the application before starting the analysis.
"""

import logging
import os
import json
from datetime import datetime

import dash
from dash import Dash, Input, Output, State, ctx, no_update
from dash.exceptions import PreventUpdate
import dash_bootstrap_components as dbc
from dash import html

from nanometa_live.core.workflow.backend_manager import BackendManager
from nanometa_live.app.utils.github_branches import fetch_nanometanf_branches
from nanometa_live.app.app import background_callback_manager
from nanometa_live.app.utils.config_follow import (
    DRAFT_STALE_NOTE,
    config_service,
    dated_draft,
    draft_is_stale,
    form_version,
    held_for_tab,
    held_version,
    live_draft,
    notification,
    refused_marker,
    superseded_marker,
    remote_refusal,
    result_words,
    source_info,
)
from nanometa_live.app.tabs.config_tab_helpers import (
    optional_int,
    _build_config_list_items,
    form_config_values,
    config_form_dirty,
    _pipeline_source_from_form,
)
from nanometa_live.app.tabs.config_field_registry import CONFIG_FORM_FIELDS  # noqa: E402
from nanometa_live.app.components.config_form import (  # noqa: E402
    FORM_FIELDS_PENDING_STYLE,
    FORM_FIELDS_STYLE,
)
from nanometa_live.viewmodels.configuration import (  # noqa: E402
    AUTODETECT_NONE,
    HELD_CHOICE_KEYS,
    location_presentation,
    source_type_options,
    form_values,
    negative_control_options,
    path_check,
    results_folder_contents,
    results_folder_state,
    sample_handling_autodetect,
)
from nanometa_live.viewmodels.configuration_folders import (  # noqa: E402
    PERMISSION_DENIED)
from nanometa_live.viewmodels.configuration_fields import (  # noqa: E402
    FIELD_BY_KEY,
    MODE_STATES,
    choice_options,
)

# How each level of the configuration view's path feedback is drawn: the
# status icon beside a field, the class of its sentence, the results
# folder's icon and advisory icon, and the auto-detect line's icon.
_STATUS_ICONS = {
    "ok": "bi bi-check-circle text-success",
    "warning": "bi bi-exclamation-triangle text-warning",
    "danger": "bi bi-x-circle text-danger",
}
_TEXT_CLASS = {"ok": "text-success", "warning": "text-warning",
               "danger": "text-danger", "info": "text-muted"}
_RESULTS_ICONS = dict(_STATUS_ICONS, info="bi bi-plus-circle text-info")
_RESULTS_ADVISORY_ICONS = {"warning": "bi bi-info-circle me-1",
                           "danger": "bi bi-exclamation-triangle-fill me-1"}
_AUTODETECT_ICONS = {"ok": "bi bi-check-circle me-1",
                     "warning": "bi bi-exclamation-triangle-fill me-1",
                     "info": "bi bi-dash-circle me-1"}


def _feedback_icon_and_line(check):
    """(status icon, sentence) of a path check; blank for no check."""
    if check is None:
        return "", ""
    return (html.I(className=_STATUS_ICONS[check.level]),
            html.Small(check.sentence, className=_TEXT_CLASS[check.level]))

# The Configuration-form widget bindings are generated from the single registry
# (config_field_registry) so apply_config_changes' State list and its mapping to
# form_config_values keywords cannot drift from each other. Order does not
# matter -- the callback maps values to keywords by position in the SAME tuple,
# so a registry re-order stays correct. tests/test_config_field_registry.py
# asserts every Configuration consumer matches this registry.
_FORM_STATES = [State(cid, "value") for cid, _ in CONFIG_FORM_FIELDS]
# The choice selects whose options the form loader writes: those that can
# show a value the form does not list.
_CHOICE_FIELDS = [FIELD_BY_KEY[key] for key in HELD_CHOICE_KEYS]
_FORM_KWARGS = [kw for _, kw in CONFIG_FORM_FIELDS]


def _classification_form_fields(qc_tool, skip_nanoplot, kraken2_incremental,
                                batch_chunking, enable_krona, enable_nanopore_stats):
    """The QC-tool and classification switches of the dirty-check form dict.

    Keyed exactly as the parser writes them (the same rule as
    ``_assembly_form_fields`` below).
    """
    return {
        "qc_tool": qc_tool,
        "skip_nanoplot": skip_nanoplot,
        "kraken2_enable_incremental": kraken2_incremental,
        "batch_chunking": batch_chunking,
        "enable_krona_plots": enable_krona,
        "enable_nanopore_stats_mqc": enable_nanopore_stats,
    }


def _assembly_form_fields(enable_assembly, assembler, scope, min_depth,
                          batch_interval, allow_low_depth):
    """The assembly half of the dirty-check form dict.

    Keyed exactly as the parser writes them: a key missing
    here means edits to that field never flag the form modified, so the
    operator can forget to Apply and launch with stale config.
    """
    return {
        "enable_assembly": enable_assembly,
        "assembler": assembler if assembler in ("flye", "miniasm") else "flye",
        "assembly_scope": scope,
        "assembly_min_depth": min_depth,
        "assembly_batch_interval": batch_interval,
        "assembly_allow_low_depth": allow_low_depth,
    }


def register_config_callbacks(app: Dash, backend_manager: BackendManager):
    """
    Register callbacks for the configuration tab.

    Args:
        app: Dash application
        backend_manager: Backend manager instance
    """

    @app.callback(
        Output("negative-controls-input", "options"),
        Input("available-samples", "data"),
        Input("negative-controls-input", "value"),
        Input("nanopore-dir-input", "value"),
        prevent_initial_call=False,
    )
    def populate_negative_control_options(available_samples, selected, nanopore_dir):
        """Offer the detected samples, the input directory's sample folders,
        plus whatever is already selected.

        Selected values are unioned in on purpose. A control is usually known
        before the run produces anything, so an operator declaring one at
        setup time has no sample list to pick from yet; and a name saved from
        an earlier run must not silently vanish from the control just because
        this run has not produced that barcode. A dcc.Dropdown drops any value
        with no matching option, so omitting them would erase the declaration
        without saying so. The input directory's per-sample folders are
        offered too, so a control can be declared before the first Start
        (audit round 5, A13); under by_barcode input the control's name is
        its folder.
        """
        names = negative_control_options(available_samples, selected, nanopore_dir)
        return [{"label": n, "value": n} for n in names]

    # Dismiss any lingering dbc tooltip/popover portals when the operator
    # switches tabs. dbc renders these into a detached portal node; when the
    # hover/focus target is hidden by a tab change the node can stay visible.
    # Removing the stray nodes is safe -- dbc re-creates them on the next hover.
    app.clientside_callback(
        """
        function(active_tab) {
            try {
                document.querySelectorAll('.tooltip, .popover').forEach(function(el) {
                    if (el && el.parentNode) { el.parentNode.removeChild(el); }
                });
            } catch (e) {}
            return active_tab;
        }
        """,
        Output("tooltip-dismiss-trigger", "data"),
        Input("tabs", "active_tab"),
        prevent_initial_call=True,
    )

    # Trigger form initialization on app startup
    # This fires once when the config-tab first renders
    @app.callback(
        Output("refresh-form-trigger", "data"),
        Input("tabs", "active_tab"),
        State("refresh-form-trigger", "data"),
        prevent_initial_call=False,
    )
    def trigger_initial_form_load(active_tab, current_trigger):
        """Trigger form initialization when config tab is first shown or on initial load."""
        # Fire on initial load (current_trigger will be False initially)
        if current_trigger is False:
            return True
        # Also refresh when switching to config tab
        if active_tab == "config-tab":
            return not current_trigger  # Toggle to trigger callback
        return no_update

    # Callback: Detect form changes and update modified state. Registered
    # before the Load, Reset and Apply callbacks, which also write the draft
    # and the Modified flag, so a lookup by those Outputs finds this one.
    @app.callback(
        [
            Output("config-modified", "data", allow_duplicate=True),
            Output("config-form-initialized", "data", allow_duplicate=True),
            Output("config-form-draft", "data", allow_duplicate=True),
        ],
        [
            Input("analysis-name-input", "value"),
            Input("nanopore-dir-input", "value"),
            Input("kraken-db-input", "value"),
            Input("results-dir-input", "value"),
            Input("update-interval-input", "value"),
            Input("realtime-timeout-minutes-input", "value"),
            Input("min-reads-per-level-input", "value"),
            Input("memory-mapping-input", "value"),
            Input("blast-validation-input", "value"),
            Input("validation-method-input", "value"),
            Input("e-value-cutoff-input", "value"),
            Input("minimap2-preset-input", "value"),
            Input("minimap2-min-mapq-input", "value"),
            Input("genome-cache-dir-input", "value"),
            Input("cores-input", "value"),
            Input("gui-port-input", "value"),
            Input("qc-tool-input", "value"),
            Input("skip-nanoplot-input", "value"),
            Input("kraken2-incremental-input", "value"),
            Input("batch-chunking-input", "value"),
            Input("enable-krona-input", "value"),
            Input("enable-nanopore-stats-input", "value"),
            # Read filtering and validation overrides
            Input("chopper-minlength-input", "value"),
            Input("chopper-quality-input", "value"),
            Input("chopper-maxlength-input", "value"),
            Input("filtlong-minlength-input", "value"),
            Input("validation-identity-input", "value"),
            Input("kraken2-confidence-input", "value"),
            Input("kraken2-hitgroups-input", "value"),
            # Fields previously missing from the dirty check -- editing any of
            # these used to leave the form showing "Saved".
            Input("pipeline-profile-input", "value"),
            Input("pipeline-source-type-input", "value"),
            Input("pipeline-branch-input", "value"),
            Input("pipeline-local-path-input", "value"),
            Input("processing-mode-input", "value"),
            Input("sample-handling-input", "value"),
            Input("sample-name-input", "value"),
            Input("negative-controls-input", "value"),
            Input("max-file-age-input", "value"),
            Input("min-reads-for-validation-input", "value"),
            Input("enable-assembly-input", "value"),
            Input("assembler-input", "value"),
            Input("assembly-scope-input", "value"),
            Input("assembly-min-depth-input", "value"),
            Input("assembly-batch-interval-input", "value"),
            Input("assembly-allow-low-depth-input", "value"),
        ],
        [
            State("saved-config-snapshot", "data"),
            State("config-modified", "data"),
            State("config-form-initialized", "data"),
            State("config-version", "data"),
            State("config-form-draft", "data"),
            State("config-draft-refused", "data"),
        ],
        prevent_initial_call=True,
    )
    def detect_form_changes(
        analysis_name, nanopore_dir, kraken_db, results_dir, update_interval,
        realtime_timeout_minutes,
        min_reads_per_level, memory_mapping, blast_validation, validation_method,
        e_value_cutoff, minimap2_preset, minimap2_min_mapq,
        genome_cache_dir, cores, gui_port,
        qc_tool, skip_nanoplot, kraken2_incremental, batch_chunking,
        enable_krona, enable_nanopore_stats,
        chopper_minlength, chopper_quality, chopper_maxlength, filtlong_minlength,
        validation_identity, kraken2_confidence, kraken2_hitgroups,
        pipeline_profile, pipeline_source_type, pipeline_branch, pipeline_local_path,
        processing_mode, sample_handling, sample_name, negative_controls,
        max_file_age_minutes, min_reads_for_validation,
        enable_assembly, assembler,
        assembly_scope, assembly_min_depth, assembly_batch_interval,
        assembly_allow_low_depth,
        saved_snapshot, currently_modified, form_initialized, held=None, draft=None, refused=None
    ):
        """Flag the form as modified when any saved field differs from the
        snapshot. Comparison mirrors what the parser writes via the
        config_form_dirty helper, so all operator-editable fields are covered.
        The draft records the version its edits were made on (``dated_draft``),
        never that of a draft refused as stale (``live_draft``)."""
        # Form (re)initialization cascades value changes into this callback;
        # consume the initialized flag and skip the check. Leave the draft
        # untouched (no_update) so a tab-switch re-init does not wipe it.
        reloading_from = (form_initialized.get("reloading_from")
                          if isinstance(form_initialized, dict) else None)
        if form_initialized and reloading_from is None:
            return no_update, False, no_update
        if not saved_snapshot:
            return no_update, no_update, no_update

        form = {
            "analysis_name": analysis_name or "",
            "nanopore_output_directory": nanopore_dir or "",
            "kraken_db": kraken_db or "",
            "results_dir_override": (results_dir or "").strip(),
            "update_interval_seconds": update_interval,
            "realtime_timeout_minutes": (
                int(realtime_timeout_minutes)
                if realtime_timeout_minutes not in (None, "") else None
            ),
            "default_reads_per_level": min_reads_per_level,
            "kraken_memory_mapping": memory_mapping,
            "blast_validation": blast_validation,
            "validation_method": validation_method or "minimap2",
            "minimap2_preset": minimap2_preset or "map-ont",
            "minimap2_min_mapq": minimap2_min_mapq,
            "e_val_cutoff": e_value_cutoff,
            "genome_cache_dir": genome_cache_dir,
            "max_cpus": optional_int(cores),
            "gui_port": gui_port,
            "pipeline_profile": pipeline_profile,
            "pipeline_source": _pipeline_source_from_form(
                pipeline_source_type, pipeline_branch, pipeline_local_path
            ),
            "processing_mode": processing_mode,
            "sample_handling": sample_handling,
            "sample_name": sample_name if (sample_name or "").strip() else "sample",
            "negative_control_samples": list(negative_controls or []),
            **_classification_form_fields(
                qc_tool, skip_nanoplot, kraken2_incremental, batch_chunking,
                enable_krona, enable_nanopore_stats),
            "chopper_minlength": chopper_minlength,
            "chopper_quality": chopper_quality,
            "chopper_maxlength": optional_int(chopper_maxlength),
            "filtlong_min_length": filtlong_minlength,
            "validation_identity_threshold": validation_identity,
            "kraken2_confidence": kraken2_confidence,
            "kraken2_minimum_hit_groups": kraken2_hitgroups,
            "max_file_age_minutes": optional_int(max_file_age_minutes),
            "min_reads_for_validation": min_reads_for_validation,
            **_assembly_form_fields(
                enable_assembly, assembler, assembly_scope, assembly_min_depth,
                assembly_batch_interval, assembly_allow_low_depth),
        }
        dirty = config_form_dirty(saved_snapshot, form=form)
        if reloading_from is not None:
            # The follow moved the baseline and will reload the form. A form
            # that still shows the configuration before the follow is not an
            # edit: skip it, and keep the mark for the next check. Anything
            # else (the reloaded form, an edit) is compared, and ends the mark.
            if dirty and not config_form_dirty(reloading_from, form=form):
                return no_update, no_update, no_update
            mark = False
        else:
            mark = no_update
        # The session draft holds the edits while the form differs from the
        # saved snapshot and is cleared once it matches it again.
        return dirty, mark, (dated_draft(form, held, live_draft(draft, refused))
                             if dirty else None)

    @app.callback(
        Output("load-config-modal", "is_open"),
        [
            Input("load-config-button", "n_clicks"),
            Input("close-load-config-modal", "n_clicks"),
        ],
        State("load-config-modal", "is_open"),
        prevent_initial_call=True,
    )
    def toggle_load_config_modal(load_clicks, close_clicks, is_open):
        """Toggle the load configuration modal."""
        if load_clicks or close_clicks:
            return not is_open
        return is_open

    def preset_list(service):
        """(the Load dialog's list, the available-configs JSON): the saved
        configurations by name, newest first, as the service lists them
        (no file is opened). The JSON holds the names the load and delete
        handlers address them by."""
        presets = service.presets()
        if not presets:
            return [html.P("No saved configurations found.")], json.dumps([])
        items = _build_config_list_items([
            {"name": name, "timestamp": date, "filename": f"{name}.yaml"}
            for name, date in presets])
        return [dbc.ListGroup(items)], json.dumps([name for name, _date in presets])

    def picked_preset(available_configs_json):
        """The name of the preset whose button was pressed, or None."""
        triggered_id = ctx.triggered_id
        if not isinstance(triggered_id, dict) or "index" not in triggered_id:
            return None
        try:
            names = json.loads(available_configs_json or "[]")
            return names[triggered_id["index"]]
        except (ValueError, TypeError, IndexError, KeyError):
            return None

    @app.callback(
        Output("load-config-list", "children"),
        Output("available-configs", "children", allow_duplicate=True),
        Input("load-config-modal", "is_open"),
        prevent_initial_call=True,
    )
    def populate_load_config_list(is_open):
        """List the saved configurations when the Load dialog opens.

        Read on open from the configuration service's folder, and written
        into ``available-configs`` for the load and delete handlers. The list
        used to come from a per-tick callback gated on a PROCESS-wide
        directory mtime, so a reloaded page (empty Store) saw "nothing
        changed" and Load showed no saved configurations, not even the last
        session (live test 2026-11-24).
        """
        if not is_open:
            return no_update, no_update
        return preset_list(config_service())

    @app.callback(
        [
            Output("app-config", "data"),
            Output("load-config-modal", "is_open", allow_duplicate=True),
            Output("notification-trigger", "data", allow_duplicate=True),
            Output("refresh-form-trigger", "data", allow_duplicate=True),
            Output("config-form-draft", "data", allow_duplicate=True),
            Output("config-source", "data", allow_duplicate=True),
            Output("saved-config-snapshot", "data", allow_duplicate=True),
            Output("config-modified", "data", allow_duplicate=True),
            Output("config-version", "data", allow_duplicate=True),
        ],
        Input({"type": "load-config-item", "index": dash.ALL}, "n_clicks"),
        State("available-configs", "children"),
        State("config-version", "data"),
        State("app-config", "data"),
        prevent_initial_call=True,
    )
    def load_selected_config(n_clicks, available_configs_json, held, tab_config):
        """Load the selected configuration through the configuration service
        (``load_preset``, by name, from this tab's version): this session's
        identity keys stay (C5), the form is reloaded, the unsaved draft is
        cleared, the dirty baseline and the source banner follow."""
        nothing = (no_update,) * 9
        if not n_clicks or not any(n_clicks) or not ctx.triggered_id:
            return nothing
        name = picked_preset(available_configs_json)
        if name is None:
            return nothing
        refused = remote_refusal()
        if refused:
            return (no_update, no_update, notification(*refused)) + (no_update,) * 6
        service = config_service()
        result = service.load_preset(name, held_version(held))
        if not result.ok:
            return (no_update, no_update,
                    notification(*result_words(result))) + (no_update,) * 6
        app_config, new_held = held_for_tab(service, tab_config)
        return (app_config, False, notification(*result.notice), True, None,
                source_info(service), app_config, False, new_held)

    @app.callback(
        [
            Output("load-config-list", "children", allow_duplicate=True),
            Output("notification-trigger", "data", allow_duplicate=True),
            Output("available-configs", "children", allow_duplicate=True),
        ],
        Input({"type": "delete-config-item", "index": dash.ALL}, "n_clicks"),
        State("available-configs", "children"),
        prevent_initial_call=True,
    )
    def delete_selected_config(n_clicks, available_configs_json):
        """Delete the selected configuration preset (``delete_preset``, by
        name); Last Session cannot be deleted."""
        if not n_clicks or not any(n_clicks) or not ctx.triggered_id:
            return no_update, no_update, no_update
        name = picked_preset(available_configs_json)
        if name is None:
            return no_update, no_update, no_update
        refused = remote_refusal()
        if refused:
            return no_update, notification(*refused), no_update
        service = config_service()
        result = service.delete_preset(name)
        toast = notification(*result_words(result))
        if not result.ok:
            return no_update, toast, no_update
        list_children, names = preset_list(service)
        return list_children, toast, names

    @app.callback(
        Output("pipeline-branch-input", "options"),
        Input("pipeline-source-type-input", "value"),
        State("app-config", "data"),
        background=True,
        manager=background_callback_manager,
    )
    def populate_pipeline_branch_options(source_type, config):
        """Populate the pipeline-branch dropdown with the live nanometanf
        branch list from GitHub.

        Fires once on initial load (when ``pipeline-source-type-input``
        first emits its default value) and again whenever the operator
        flips between Remote and Local. The fetcher is cached for 10
        minutes so flipping the dropdown back and forth does not spam
        GitHub. Offline-mode runs short-circuit to the fallback list.
        """
        offline = bool(config and config.get("offline_mode"))
        # When using a Local pipeline path the branch dropdown is
        # hidden by the layout, but we still populate it so the value
        # round-trips through saved configs without losing options.
        branches = fetch_nanometanf_branches(offline_mode=offline)
        # The labels the form starts with (the registry's), so a fetched
        # list names master and dev as the static one does.
        labels = dict(FIELD_BY_KEY["pipeline_branch"].choices)
        return [{"label": labels.get(b, b), "value": b} for b in branches]

    @app.callback(
        Output("save-config-modal", "is_open"),
        [
            Input("save-config-button", "n_clicks"),
            Input("confirm-save-config", "n_clicks"),
            Input("cancel-save-config", "n_clicks"),
        ],
        State("save-config-modal", "is_open"),
        prevent_initial_call=True,
    )
    def toggle_save_config_modal(save_clicks, confirm_clicks, cancel_clicks, is_open):
        """Toggle the save configuration modal."""
        if save_clicks or confirm_clicks or cancel_clicks:
            return not is_open
        return is_open

    @app.callback(
        Output("save-config-name", "value"),
        Input("save-config-modal", "is_open"),
        State("app-config", "data"),
    )
    def set_default_config_name(is_open, config):
        """Set the default configuration name based on current analysis name."""
        if not is_open:
            return no_update

        # If modal is opening, populate with current analysis name
        if config and "analysis_name" in config and config["analysis_name"]:
            return config["analysis_name"]
        else:
            return f"Config_{datetime.now().strftime('%Y%m%d_%H%M%S')}"

    @app.callback(
        Output("notification-trigger", "data", allow_duplicate=True),
        Input("confirm-save-config", "n_clicks"),
        State("save-config-name", "value"),
        prevent_initial_call=True,
    )
    def save_config(n_clicks, config_name):
        """Save the applied configuration as a named preset
        (``save_preset``): the name is sanitised, "last-session" is refused,
        the file is written where Load lists it, and the live configuration,
        its run name, its folder and its source are not changed (C6)."""
        if not n_clicks:
            return no_update
        refused = remote_refusal()
        if refused:
            return notification(*refused)
        return notification(*result_words(config_service().save_preset(config_name or "")))

    @app.callback(
        Output("reset-config-modal", "is_open"),
        [
            Input("reset-config-button", "n_clicks"),
            Input("reset-config-cancel", "n_clicks"),
            Input("reset-config-confirm", "n_clicks"),
        ],
        State("reset-config-modal", "is_open"),
        prevent_initial_call=True,
    )
    def toggle_reset_modal(open_clicks, cancel_clicks, confirm_clicks, is_open):
        """Open/close the reset confirmation modal."""
        trigger = ctx.triggered_id
        if trigger == "reset-config-button":
            return True
        return False

    @app.callback(
        [
            Output("app-config", "data", allow_duplicate=True),
            Output("notification-trigger", "data", allow_duplicate=True),
            Output("refresh-form-trigger", "data", allow_duplicate=True),
            Output("config-form-draft", "data", allow_duplicate=True),
            # Reset is authoritative like Apply: the dirty-check baseline
            # follows it, or the next edit is compared against the pre-reset
            # config (audit round 5, A7).
            Output("saved-config-snapshot", "data", allow_duplicate=True),
            Output("config-source", "data", allow_duplicate=True),
            Output("config-modified", "data", allow_duplicate=True),
            Output("config-version", "data", allow_duplicate=True),
        ],
        Input("reset-config-confirm", "n_clicks"),
        State("config-version", "data"),
        State("app-config", "data"),
        prevent_initial_call=True,
    )
    def reset_config(n_clicks, held, tab_config):
        """Reset the analysis settings to defaults after user confirms
        (``ConfigService.reset``, from this tab's version).

        The session's identity survives: its data and project folders,
        offline mode, port and visualization mode. Replacing app-config with
        bare defaults switched Offline off on an air-gapped machine and sent
        every later session write to ~/.nanometa instead of the project
        (live test 2026-11-24). The derived results folder is recomputed, or
        kept while Open Results shows it, and pinned during a run (C9).
        """
        if not n_clicks:
            return (no_update,) * 8
        refused = remote_refusal()
        if refused:
            return (no_update, notification(*refused)) + (no_update,) * 6
        service = config_service()
        result = service.reset(held_version(held))
        if not result.ok:
            return (no_update, notification(*result_words(result))) + (no_update,) * 6
        app_config, new_held = held_for_tab(service, tab_config)
        return (app_config, notification(*result.notice), True, None, app_config,
                source_info(service), False, new_held)

    # Apply Config Changes Callback - the Configuration form's one write,
    # through the configuration service (plan 4b).
    @app.callback(
        [
            Output("app-config", "data", allow_duplicate=True),
            Output("apply-config-button", "children"),
            Output("notification-trigger", "data", allow_duplicate=True),
            Output("config-feedback-alert", "is_open"),
            # The dirty-check baseline and the Modified badge are written by
            # THIS callback so they follow the validation outcome. A separate
            # click-driven callback rebased the snapshot from the pre-Apply
            # Store and cleared the badge even when Apply was rejected
            # (audit round 5, A3).
            Output("saved-config-snapshot", "data", allow_duplicate=True),
            Output("config-modified", "data", allow_duplicate=True),
            Output("config-version", "data", allow_duplicate=True),
            Output("config-form-draft", "data", allow_duplicate=True),
            Output("refresh-form-trigger", "data", allow_duplicate=True),
            Output("config-draft-refused", "data", allow_duplicate=True),
        ],
        # Fired by the browser-side check below, not by the click itself. A
        # number input holding a value outside its min/max/step never sends
        # that value to the server (Dash drops it), so a server fired on the
        # click validated the OLD value, reported "Changes Applied" and kept
        # the old one while the widget showed the typed one (audit round 5,
        # A2b/A14). The request carries the invalid fields by name.
        Input("apply-config-request", "data"),
        # Form-field States generated from the single CONFIG_FORM_FIELDS
        # registry, then the version this tab's copy holds, the unsaved
        # draft (which records the version its edits were made on) and the
        # form-refresh trigger.
        [*_FORM_STATES, State("config-version", "data"),
         State("config-form-draft", "data"), State("refresh-form-trigger", "data"),
         State("config-draft-refused", "data")],
        # While the answer is pending the form takes no input and Apply no
        # second click (Task 9 finding A): an edit typed then was overwritten
        # by the answer or by the follow of the service it brings, without a
        # word. The follow also waits while the fieldset is disabled.
        running=[
            (Output("config-form-fields", "disabled"), True, False),
            (Output("config-form-fields", "style"),
             FORM_FIELDS_PENDING_STYLE, FORM_FIELDS_STYLE),
            (Output("apply-config-button", "disabled"), True, False),
        ],
        prevent_initial_call=True,
    )
    def apply_config_changes(request, *form_values_and_state):
        """Apply the form through the configuration service.

        Thin wiring: ``ConfigService.apply`` parses the values with the one
        parser (``parse_config_values``), pins a running run's folders from
        the launched configuration, persists last-session.yaml and moves the
        version; this callback gathers the widget values, says what the
        service decided and writes the service's configuration into this
        tab's copy.

        The Apply is based on the version the form's values came from: the
        draft's when the form holds unsaved edits, else this tab's. When the
        configuration changed elsewhere since then, the service refuses it
        as stale and changes nothing; the form is then reloaded from the
        current values and its draft dropped; the refused draft's version is
        recorded (``config-draft-refused``), so a form-change check that
        answers after the refusal cannot bring those edits back.
        """
        nothing = (no_update,) * 10
        if not request or not request.get("n"):
            return nothing

        invalid_fields = list(request.get("invalid") or [])
        if invalid_fields:
            return (no_update, "Apply Settings", notification(
                "Validation Error",
                "Nothing was applied. These values are outside "
                "the field's allowed range:\n"
                + "\n".join(f"- {f}" for f in invalid_fields),
                "danger"), False) + (no_update,) * 6

        form_values = form_values_and_state[:len(_FORM_STATES)]
        held, draft, refresh, *rest = form_values_and_state[len(_FORM_STATES):]
        draft = live_draft(draft, rest[0] if rest else None)
        remote = remote_refusal()
        if remote:
            return (no_update, "Apply Settings", notification(*remote),
                    False) + (no_update,) * 6

        service = config_service()
        values = form_config_values(**dict(zip(_FORM_KWARGS, form_values)))
        result = service.apply(values, form_version(held, draft))
        if result.stale:
            app_config, new_held = held_for_tab(service, None)
            return (app_config, "Apply Settings", notification(*result_words(result)),
                    False, app_config, False, new_held, None, not refresh,
                    refused_marker(draft, held))
        if not result.ok:
            # Rejected: no success alert, the badge and the draft stay (A2).
            return (no_update, no_update, notification(*result_words(result)),
                    False) + (no_update,) * 6
        app_config, new_held = held_for_tab(service, None)
        # Feedback alert, baseline rebased, badge cleared; the draft is
        # applied, so it goes, and the version it was based on is recorded
        # so a late form-change check cannot write it back (S-m2).
        superseded = superseded_marker(draft, held, new_held)
        return (app_config, "Apply Settings", notification(*result.notice), True,
                app_config, False, new_held, None, no_update,
                superseded if superseded is not None else no_update)

    # Browser-side check of every number input in the Configuration form on
    # the Apply click. The browser knows which fields hold a refused value
    # (min, max or step); the server never sees such a value at all.
    app.clientside_callback(
        r"""
        function(n_clicks) {
            if (!n_clicks) { return window.dash_clientside.no_update; }
            var bad = [];
            var root = document.getElementById("config-form-root") || document;
            root.querySelectorAll('input[type="number"]').forEach(function(el) {
                if (el.checkValidity()) { return; }
                var label = document.querySelector('label[for="' + el.id + '"]');
                var name = label ? label.textContent.replace(/\s+/g, ' ').trim() : el.id;
                var lo = el.min !== '' ? el.min : 'any';
                var hi = el.max !== '' ? el.max : 'any';
                bad.push(name + ': "' + el.value + '" (allowed ' + lo + ' to ' + hi + ')');
            });
            return {n: n_clicks, invalid: bad};
        }
        """,
        Output("apply-config-request", "data"),
        Input("apply-config-button", "n_clicks"),
        prevent_initial_call=True,
    )

    # Reset the Apply button text after a short delay
    app.clientside_callback(
        """
        function(n_clicks) {
            if (n_clicks) {
                setTimeout(function() {
                    dash_clientside.set_props("apply-config-button", {children: "Apply Settings"});
                }, 2000);
            }
            return window.dash_clientside.no_update;
        }
        """,
        Output("apply-config-button", "children", allow_duplicate=True),
        Input("apply-config-button", "n_clicks"),
        prevent_initial_call=True,
    )

    # Hide the feedback alert after a short delay
    app.clientside_callback(
        """
        function(is_open) {
            if (is_open) {
                setTimeout(function() {
                    dash_clientside.set_props("config-feedback-alert", {is_open: false});
                }, 3000);
            }
            return window.dash_clientside.no_update;
        }
        """,
        Output("config-form-initialized", "data", allow_duplicate=True),
        Input("config-feedback-alert", "is_open"),
        prevent_initial_call=True,
    )

    # REMOVED: Auto-update callback that was causing duplicate updates
    # Now users must explicitly click "Apply Settings" to commit form changes to config
    # This provides better UX with explicit user control over when changes are applied

    # Toggle pipeline source fields based on source type selection
    @app.callback(
        [
            Output("pipeline-branch-col", "style"),
            Output("pipeline-local-path-col", "style"),
            Output("pipeline-local-path-label", "children"),
            Output("browse-pipeline-path", "style"),
            Output("pipeline-local-path-help", "children"),
        ],
        Input("pipeline-source-type-input", "value"),
    )
    def toggle_pipeline_source_fields(source_type):
        """Show the branch selector for a remote source, the location field
        otherwise, with the location's words for the kind
        (``location_presentation``): a repository URL from a configuration
        file takes its own label and no folder browser, and its help states
        that Start does not accept it (CFG-65)."""
        label, browse, help_text, note, _level = location_presentation(source_type)
        shown = {"display": "block"}, {"display": "none"}
        if source_type != "remote":
            shown = shown[::-1]
        help_children = ([html.I(className="bi bi-exclamation-triangle-fill "
                                           "text-warning me-1"), note]
                         if note else help_text)
        return (*shown, label, {} if browse else {"display": "none"}, help_children)

    # A repository URL from a configuration file is named while it is the
    # chosen kind; the select offers a branch and a local path otherwise
    # (Start refuses a URL source).
    @app.callback(
        Output("pipeline-source-type-input", "options"),
        Input("pipeline-source-type-input", "value"),
    )
    def offer_pipeline_source_kinds(source_type):
        """The source kinds of the configuration view (source_type_options)."""
        return [{"label": label, "value": value}
                for value, label in source_type_options(source_type)]

    # Toggle sample name field visibility based on sample handling mode
    @app.callback(
        Output("sample-name-col", "style"),
        Input("sample-handling-input", "value"),
    )
    def toggle_sample_name_field(sample_handling):
        """Show sample name input only for single_sample mode."""
        if sample_handling == "single_sample":
            return {"display": "block"}
        else:
            return {"display": "none"}

    # The batching switch decides nothing in real-time mode: nanometanf
    # branches on ``kraken2_enable_incremental || realtime_mode``, so live
    # runs always classify incrementally and say so in their log
    # ("Automatically enabled by realtime mode for cumulative reporting").
    # Leaving the control live there let an operator switch it off and change
    # nothing (round-5 drills, C3). Disable it and show it on, so the form and
    # the saved config match what the run will do.
    @app.callback(
        [
            Output("kraken2-incremental-input", "value", allow_duplicate=True),
            Output("kraken2-incremental-input", "disabled"),
            Output("kraken2-incremental-help", "children"),
            Output("batch-chunking-input", "disabled"),
            Output("batch-chunking-help", "children"),
        ],
        Input("processing-mode-input", "value"),
        State("kraken2-incremental-input", "value"),
        prevent_initial_call="initial_duplicate",
    )
    def sync_incremental_switch_to_mode(processing_mode, current):
        """Force the batching switch on, and disabled, in real-time mode.

        Chunked batch classification is disabled there too, for the opposite
        reason: ``create_nextflow_params`` does not send ``batch_chunking``
        outside batch mode, so the switch would decide nothing. A real-time
        run already spreads the first look across every barcode, one arriving
        file per batch.
        """
        if processing_mode == "realtime":
            _on, held, incremental_help = MODE_STATES[
                ("kraken2_enable_incremental", "realtime")]
            chunking_help = MODE_STATES[("batch_chunking", "realtime")][2]
            return held, True, incremental_help, True, chunking_help
        return (
            (current if current is not None else True), False,
            FIELD_BY_KEY["kraken2_enable_incremental"].help,
            False, FIELD_BY_KEY["batch_chunking"].help,
        )

    # Initialize form from config - ONLY on explicit refresh trigger
    # Changed: app-config is now a State, not an Input, to prevent form resets
    # when other callbacks update the config store
    @app.callback(
        [Output(cid, "value") for cid, _ in CONFIG_FORM_FIELDS]
        + [Output("config-form-initialized", "data")]
        + [Output(spec.widget, "options") for spec in _CHOICE_FIELDS],
        Input("refresh-form-trigger", "data"),
        State("app-config", "data"),
        State("config-form-draft", "data"),
        State("config-draft-refused", "data"),
    )
    def initialize_form_from_config(refresh_trigger, config, draft, refused=None):
        """Initialize form fields from the current configuration.

        Unsaved edits are restored from ``config-form-draft`` (a session Store
        written by detect_form_changes) so switching tabs and returning does not
        discard in-progress edits. The draft is overlaid on top of the saved
        config; it is cleared on Load/Reset so those authoritative actions win.
        """
        # Overlay any unsaved draft edits on top of the saved config so the
        # operator's in-progress changes survive a tab switch. Edits whose
        # Apply was refused as stale are not shown again.
        draft = live_draft(draft, refused)
        config = {**(config or {}), **(draft or {})}
        if not config:
            # One value per declared Output: every registry widget plus
            # config-form-initialized. A literal count here raised in Dash
            # when app-config and the draft were both empty (audit round 5,
            # A1), and went stale again as fields were added.
            return [no_update] * (len(CONFIG_FORM_FIELDS) + 1 + len(_CHOICE_FIELDS))

        # The values come from the configuration view's form loader, whose
        # fallbacks are the defaults the app uses (A5), so this form and the
        # React page show one configuration the same way.
        values = form_values(config, warn=True)
        # Mark the form as initialised so the value cascade does not flag
        # it Modified -- unless a draft was overlaid, in which case the
        # cascade must run the real comparison: a reload restored unsaved
        # edits with a clean badge (audit round 5, A6).
        # A choice the configuration holds that the form does not list is
        # offered as itself (choice_options), so the select shows it.
        options = [[{"label": label, "value": value}
                    for value, label in choice_options(spec, values[spec.widget])]
                   for spec in _CHOICE_FIELDS]
        return [values[cid] for cid, _ in CONFIG_FORM_FIELDS] + [not bool(draft)] + options

    # Species watchlist management is now handled in the Watchlist & Preparation tab
    # via WatchlistManager - all legacy species callbacks have been removed

    # NOTE: populate_kraken_database_options moved to preparation_tab.py

    # Folder browser callbacks
    @app.callback(
        [
            Output("folder-browser-modal", "is_open"),
            Output("browse-target-field", "data"),
            Output("current-browse-path", "data"),
        ],
        [
            Input("browse-nanopore-dir", "n_clicks"),
            Input("browse-kraken-db", "n_clicks"),
            Input("browse-results-dir", "n_clicks"),
            Input("browse-pipeline-path", "n_clicks"),
            Input("confirm-directory-select", "n_clicks"),
            Input("cancel-directory-select", "n_clicks"),
        ],
        [
            State("folder-browser-modal", "is_open"),
            State("current-browse-path", "data"),
        ],
        prevent_initial_call=True,
    )
    def toggle_folder_browser(
        nanopore_clicks, kraken_clicks, results_clicks, pipeline_clicks, confirm_clicks, cancel_clicks, is_open, current_path
    ):
        """Toggle folder browser modal and track which field is being edited."""
        triggered_id = ctx.triggered_id if ctx.triggered else None

        # Open modal for nanopore directory
        if triggered_id == "browse-nanopore-dir":
            return True, "nanopore-dir-input", os.path.expanduser("~")

        # Open modal for kraken database
        if triggered_id == "browse-kraken-db":
            return True, "kraken-db-input", os.path.expanduser("~")

        # Open modal for results output directory
        if triggered_id == "browse-results-dir":
            return True, "results-dir-input", os.path.expanduser("~")

        # Open modal for local pipeline path
        if triggered_id == "browse-pipeline-path":
            return True, "pipeline-local-path-input", os.path.expanduser("~")

        # Close modal (confirm or cancel)
        if triggered_id in ["confirm-directory-select", "cancel-directory-select"]:
            return False, None, current_path

        return is_open, no_update, no_update

    @app.callback(
        [
            Output("directory-tree", "children"),
            Output("current-path-display", "value"),
            # Bug fix 2026-05-07: clicking a folder in the tree previously
            # only updated the path-display textbox; the canonical
            # ``current-browse-path`` store kept its old value, so when the
            # operator hit "Select" the original (e.g. ``~``) was written
            # to the input field instead of the navigated-to directory.
            # Routing the navigated path back into the store keeps every
            # downstream consumer (confirm callback, regression tests) in
            # sync. allow_duplicate is required because
            # ``toggle_folder_browser`` and ``navigate_directories`` also
            # write this store.
            Output("current-browse-path", "data", allow_duplicate=True),
        ],
        [
            Input("current-browse-path", "data"),
            Input({"type": "browse-dir", "path": dash.ALL}, "n_clicks"),
        ],
        State({"type": "browse-dir", "path": dash.ALL}, "id"),
        prevent_initial_call=True,
    )
    def update_directory_tree(current_path, dir_clicks, dir_ids):
        """Update the directory tree display with parent directory option."""
        triggered_id = ctx.triggered_id if ctx.triggered else None
        navigated_via_tree = (
            isinstance(triggered_id, dict)
            and triggered_id.get("type") == "browse-dir"
        )

        # If a directory was clicked, navigate to it
        if navigated_via_tree:
            current_path = triggered_id.get("path")

        if not current_path or not os.path.exists(current_path):
            current_path = os.path.expanduser("~")

        # Get directories in current path
        try:
            entries = []

            # Add parent directory option if not at root
            parent_path = os.path.dirname(current_path)
            if parent_path and parent_path != current_path:
                entries.append(
                    dbc.ListGroupItem(
                        [
                            html.I(className="fas fa-level-up-alt text-primary me-2"),
                            html.Span(".. (Parent Directory)", className="fw-bold"),
                        ],
                        id={"type": "browse-dir", "path": parent_path},
                        action=True,
                        className="d-flex align-items-center",
                        color="light",
                    )
                )

            # Add subdirectories
            for entry in sorted(os.listdir(current_path)):
                entry_path = os.path.join(current_path, entry)
                if os.path.isdir(entry_path):
                    # Don't show hidden directories (starting with .)
                    if not entry.startswith('.'):
                        entries.append(
                            dbc.ListGroupItem(
                                [
                                    html.I(className="fas fa-folder text-warning me-2"),
                                    html.Span(entry),
                                ],
                                id={"type": "browse-dir", "path": entry_path},
                                action=True,
                                className="d-flex align-items-center",
                            )
                        )

            if len(entries) == 0 or (len(entries) == 1 and parent_path):
                entries.append(
                    dbc.ListGroupItem(
                        [
                            html.I(className="fas fa-info-circle text-muted me-2"),
                            html.Span("No subdirectories", className="text-muted"),
                        ],
                        disabled=True,
                    )
                )

            directory_list = dbc.ListGroup(entries)

        except PermissionError:
            directory_list = dbc.Alert(PERMISSION_DENIED, color="warning")
        except Exception as e:
            directory_list = dbc.Alert(
                f"Error reading directory: {str(e)}",
                color="danger",
            )

        # Only push back to ``current-browse-path`` when the user navigated
        # via a tree click; otherwise we would re-emit on every store-driven
        # render and cause an unnecessary callback loop.
        store_update = current_path if navigated_via_tree else no_update
        return directory_list, current_path, store_update

    @app.callback(
        Output("current-browse-path", "data", allow_duplicate=True),
        [
            Input("browse-parent-dir", "n_clicks"),
            Input("quick-home", "n_clicks"),
            Input("quick-desktop", "n_clicks"),
            Input("quick-documents", "n_clicks"),
            Input("quick-root", "n_clicks"),
            Input("current-path-display", "n_submit"),
        ],
        [
            State("current-browse-path", "data"),
            State("current-path-display", "value"),
        ],
        prevent_initial_call=True,
    )
    def navigate_directories(parent_clicks, home_clicks, desktop_clicks, docs_clicks, root_clicks, path_submit, current_path, typed_path):
        """Handle all directory navigation actions."""
        triggered_id = ctx.triggered_id if ctx.triggered else None

        # Navigate to parent directory
        if triggered_id == "browse-parent-dir":
            parent_path = os.path.dirname(current_path)
            if parent_path and parent_path != current_path:
                return parent_path

        # Quick access: Home
        elif triggered_id == "quick-home":
            return os.path.expanduser("~")

        # Quick access: Desktop
        elif triggered_id == "quick-desktop":
            desktop_path = os.path.join(os.path.expanduser("~"), "Desktop")
            if os.path.exists(desktop_path):
                return desktop_path
            return os.path.expanduser("~")

        # Quick access: Documents
        elif triggered_id == "quick-documents":
            docs_path = os.path.join(os.path.expanduser("~"), "Documents")
            if os.path.exists(docs_path):
                return docs_path
            return os.path.expanduser("~")

        # Quick access: Root
        elif triggered_id == "quick-root":
            return "/"

        # Manual path entry
        elif triggered_id == "current-path-display" and typed_path:
            expanded_path = os.path.expanduser(typed_path)
            if os.path.exists(expanded_path) and os.path.isdir(expanded_path):
                return expanded_path

        return no_update

    @app.callback(
        [
            Output("nanopore-dir-input", "value", allow_duplicate=True),
            Output("kraken-db-input", "value", allow_duplicate=True),
            Output("results-dir-input", "value", allow_duplicate=True),
            Output("pipeline-local-path-input", "value", allow_duplicate=True),
            Output("folder-browser-modal", "is_open", allow_duplicate=True),
        ],
        [
            Input("confirm-directory-select", "n_clicks"),
            Input("use-current-dir", "n_clicks"),
        ],
        [
            State("current-browse-path", "data"),
            State("browse-target-field", "data"),
            State("folder-browser-modal", "is_open"),
        ],
        prevent_initial_call=True,
    )
    def confirm_directory_selection(confirm_clicks, use_clicks, selected_path, target_field, is_open):
        """Update the appropriate input field with selected directory."""
        triggered_id = ctx.triggered_id if ctx.triggered else None

        if not selected_path or not target_field:
            return no_update, no_update, no_update, no_update, no_update

        # Close modal on confirm button
        should_close = triggered_id == "confirm-directory-select"

        if target_field == "nanopore-dir-input":
            return selected_path, no_update, no_update, no_update, not is_open if should_close else no_update
        elif target_field == "kraken-db-input":
            return no_update, selected_path, no_update, no_update, not is_open if should_close else no_update
        elif target_field == "results-dir-input":
            return no_update, no_update, selected_path, no_update, not is_open if should_close else no_update
        elif target_field == "pipeline-local-path-input":
            return no_update, no_update, no_update, selected_path, not is_open if should_close else no_update

        return no_update, no_update, no_update, no_update, no_update

    # Real-time validation feedback
    @app.callback(
        [
            Output("nanopore-dir-status", "children"),
            Output("nanopore-dir-feedback", "children")
        ],
        Input("nanopore-dir-input", "value"),
        prevent_initial_call=True,
    )
    def validate_nanopore_directory(path):
        """Provide real-time validation feedback for nanopore directory."""
        return _feedback_icon_and_line(path_check("nanopore_output_directory", path))

    @app.callback(
        Output("sample-handling-autodetect", "children"),
        [
            Input("nanopore-dir-input", "value"),
            Input("sample-handling-input", "value"),
        ],
        prevent_initial_call=False,
    )
    def update_sample_handling_autodetect(nanopore_dir, current_mode):
        """Render a one-line preview of the detected directory layout.

        Helps the operator pick a sample-handling mode that matches the
        actual input folder. The line is the configuration view's
        (``sample_handling_autodetect``), which delegates the detection to
        ``core.utils.auto_detect.detect_sample_handling`` so the rule cannot
        drift from the validation path used at Apply Settings.
        """
        line = sample_handling_autodetect(nanopore_dir, current_mode)
        if line is None:
            return ""
        icon = ("bi bi-exclamation-circle me-1" if line.sentence == AUTODETECT_NONE
                else _AUTODETECT_ICONS[line.level])
        return html.Small([html.I(className=icon), line.sentence],
                          className=_TEXT_CLASS[line.level])

    @app.callback(
        [
            Output("kraken-db-status", "children"),
            Output("kraken-db-feedback", "children")
        ],
        Input("kraken-db-input", "value"),
        prevent_initial_call=True,
    )
    def validate_kraken_database(path):
        """Provide real-time validation feedback for Kraken2 database.

        The check delegates to ``check_kraken_db``, the single source of truth
        the launch-time gate and the Apply callback also use."""
        return _feedback_icon_and_line(path_check("kraken_db", path))

    @app.callback(
        Output("results-dir-status", "children"),
        Output("results-dir-feedback", "children"),
        Input("results-dir-input", "value"),
        prevent_initial_call=True,
    )
    def validate_results_directory(path):
        """Provide real-time validation feedback for results output directory.

        Beyond the writability icon, warn (advisory only) when the folder
        already contains result data so the operator knows that Start will
        prompt to archive or resume rather than silently overwrite."""
        if not path or not path.strip():
            # Empty is OK: the folder is derived from the run name.
            return html.I(className="bi bi-info-circle text-muted"), ""
        expanded_path = os.path.expanduser(path)
        state = results_folder_state(expanded_path)
        contents = results_folder_contents(expanded_path)
        feedback = ""
        if contents is not None:
            feedback = html.Small(
                [html.I(className=_RESULTS_ADVISORY_ICONS[contents.level]),
                 contents.sentence],
                className=_TEXT_CLASS[contents.level],
            )
        return html.I(className=_RESULTS_ICONS[state.level]), feedback

    @app.callback(
        Output("pipeline-path-status", "children"),
        Input("pipeline-local-path-input", "value"),
        prevent_initial_call=True,
    )
    def validate_pipeline_path(path):
        """Provide real-time validation feedback for local pipeline path:
        a directory holding main.nf is found."""
        check = path_check("pipeline_local_path", path)
        if check is None:
            return ""
        # The sentence is the icon's text: a warning icon alone did not say
        # what it warned about (CFG-65, CFG-104).
        return html.I(className=_STATUS_ICONS[check.level], title=check.sentence,
                      **{"aria-label": check.sentence})

    # =========================================================================
    # Configuration State Management Callbacks (v2.0)
    # =========================================================================

    # The draft's stale mark: unsaved edits made on a configuration that has
    # since changed elsewhere (follow_config_service moved this tab on).
    @app.callback(
        Output("config-stale-note", "children"),
        Input("config-form-draft", "data"),
        Input("config-version", "data"),
        Input("config-draft-refused", "data"),
    )
    def mark_stale_draft(draft, held, refused=None):
        """State that the form's unsaved edits are based on an older
        configuration, whose Apply the service refuses as stale."""
        if not draft_is_stale(held, live_draft(draft, refused)):
            return ""
        return dbc.Alert([html.I(className="bi bi-exclamation-triangle-fill me-2"),
                          DRAFT_STALE_NOTE],
                         color="warning", className="mb-0 mt-2 py-2")

    # Callback: Update status banner display
    @app.callback(
        [
            Output("config-source-display", "children"),
            Output("config-path-display", "children"),
            Output("config-modified-badge", "style"),
            Output("config-saved-badge", "style"),
            Output("config-saved-badge", "children"),
            Output("config-saved-badge", "color"),
            Output("config-status-banner", "className"),
        ],
        [
            Input("config-source", "data"),
            Input("config-modified", "data"),
            Input("config-form-draft", "data"),
            Input("config-draft-refused", "data"),
        ],
    )
    def update_config_status_display(source_info, is_modified, draft=None, refused=None):
        """Update the config status banner display. The form is Modified
        while it holds unsaved edits, not the edits of an Apply refused as
        stale, which a late form-change check may have written back."""
        if is_modified and draft and live_draft(draft, refused) is None:
            is_modified = False
        if not source_info:
            source_info = {
                "type": "default",
                "path": None,
                "name": "Default Configuration"
            }

        # Determine source display text
        source_name = source_info.get("name", "Unknown")
        source_path = source_info.get("path", "")
        source_type = source_info.get("type", "default")

        # Show the full absolute path. Operators routinely work
        # against multiple data roots (different sequencing runs,
        # backup volumes, shared NAS mounts) and the previous
        # ".../<parent>/<filename>" truncation hid which file was
        # loaded -- two different runs both displayed as
        # ".../configs/last-session.yaml". Pair with the lifted
        # max-width in config_layout.py so the path is fully visible.
        display_path = source_path or ""

        # Badge visibility
        modified_style = {"display": "inline"} if is_modified else {"display": "none"}
        saved_style = {"display": "none"} if is_modified else {"display": "inline"}

        # Badge text and color depend on config source type
        if source_type == "file":
            saved_badge_text = "Saved"
            saved_badge_color = "success"
        else:
            saved_badge_text = "Default"
            saved_badge_color = "secondary"

        # Banner CSS class
        base_class = "config-status-banner mb-3"
        if is_modified:
            banner_class = f"{base_class} modified"
        elif source_type == "file":
            banner_class = f"{base_class} saved"
        else:
            banner_class = base_class

        return source_name, display_path, modified_style, saved_style, saved_badge_text, saved_badge_color, banner_class
