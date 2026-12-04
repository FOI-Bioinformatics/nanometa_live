"""
Callbacks for the Preparation tab.

Handles:
- Readiness checking
- Taxid mapping / DB rescan (moved from watchlist_tab)
- Genome downloads with progress tracking (moved from watchlist_tab)
- BLAST database building with progress tracking (moved from watchlist_tab)
- Preparation execution
- Bundle export/import
"""

import logging
import os
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import dash_bootstrap_components as dbc
from dash import html, Input, Output, State, callback, no_update, ctx, ALL, MATCH, set_props
from dash.exceptions import MissingCallbackContextException, PreventUpdate

from nanometa_live.app.app import background_callback_manager
from nanometa_live.app.utils.config_follow import (
    refusal_alert, remote_refusal, toast_message)
from nanometa_live.app.utils.remote_gate import register_request_gate
from nanometa_live.core.watchlist.service import ensure_manager_loaded
from nanometa_live.core.watchlist.snapshot import watchlist_entries_snapshot
from nanometa_live.core.workflow.preparation_records import PrepStage
from nanometa_live.core.workflow.preparation_state import PreparationBusy
from nanometa_live.app.tabs import preparation_stage_runs as stage_runs
from nanometa_live.app.tabs.preparation_stage_runs import (
    announce_finished, build_prep_result, busy_alert, stage_alert)
from nanometa_live.viewmodels import preparation_genomes as genome_counts
from nanometa_live.viewmodels.preparation import delete_all_view
from nanometa_live.viewmodels.preparation_texts import (
    DELETE_REFUSED_TITLE, delete_refusal)
from nanometa_live.app.tabs.preparation_helpers import (
    WIZARD_WHAT,
    WizardStepBusy,
    _run_export,
    _build_export_opts,
    _build_mapping_table,
    _alert_text,
    _execute_wizard_step,
    _regenerate_mappings,
    _render_import_result,
    _render_genome_import_result,
    _render_verify_result,
)

logger = logging.getLogger(__name__)


def _native_path_picker(initial, prompt, *, pick_file=False):
    """Open a native OS file/folder picker; return the chosen path or None.

    ``pick_file=True`` selects a file, otherwise a directory. Best-effort: any
    failure (no picker installed, user cancels) returns None and the caller
    raises PreventUpdate, leaving the text input editable by hand.
    """
    import platform
    import subprocess as _sp

    initial = initial if initial and Path(initial).exists() else str(Path.home())
    try:
        system = platform.system()
        if system == "Darwin":
            safe = initial.replace("\\", "\\\\").replace('"', '\\"')
            chooser = "choose file" if pick_file else "choose folder"
            script = (
                f'set theItem to POSIX path of ({chooser} with prompt "{prompt}" '
                f'default location POSIX file "{safe}")\nreturn theItem'
            )
            res = _sp.run(["osascript", "-e", script],
                          capture_output=True, text=True, timeout=120)
            if res.returncode == 0 and res.stdout.strip():
                out = res.stdout.strip()
                return out if pick_file else out.rstrip("/")
        elif system == "Linux":
            args = ["zenity", "--file-selection", f"--title={prompt}"]
            if not pick_file:
                args.append("--directory")
            args.append(f"--filename={initial}/")
            res = _sp.run(args, capture_output=True, text=True, timeout=120)
            if res.returncode == 0 and res.stdout.strip():
                return res.stdout.strip()
        else:
            ps_safe = initial.replace("'", "''")
            if pick_file:
                script = (
                    'Add-Type -AssemblyName System.Windows.Forms; '
                    '$d = New-Object System.Windows.Forms.OpenFileDialog; '
                    f"$d.InitialDirectory = '{ps_safe}'; "
                    'if ($d.ShowDialog() -eq "OK") { $d.FileName }'
                )
            else:
                script = (
                    'Add-Type -AssemblyName System.Windows.Forms; '
                    '$d = New-Object System.Windows.Forms.FolderBrowserDialog; '
                    f"$d.SelectedPath = '{ps_safe}'; "
                    'if ($d.ShowDialog() -eq "OK") { $d.SelectedPath }'
                )
            res = _sp.run(["powershell", "-Command", script],
                          capture_output=True, text=True, timeout=120)
            if res.returncode == 0 and res.stdout.strip():
                return res.stdout.strip()
    except Exception as e:
        logger.warning(f"Native picker unavailable: {e}")
    return None


def _export_preflight(directory, config, pre_warm, containerization=None):
    """Validate the export directory and check free space before a long export.

    Returns an Alert to display (and abort) on failure, or None when it is safe
    to proceed. Catches the "wrong/full directory" case immediately instead of
    after a multi-minute export. Also checks the STAGING tempdir: the whole
    bundle (pre-warm cache and container images included) is assembled under
    tempfile.gettempdir() before the tar is written, and on Linux /tmp is
    often a small tmpfs.
    """
    directory = (directory or "").strip()
    if not directory:
        return dbc.Alert("Choose an export directory first.", color="warning")
    if not Path(directory).is_dir():
        return dbc.Alert(f"Export directory does not exist: {directory}",
                         color="danger")
    if not os.access(directory, os.W_OK):
        return dbc.Alert(f"Export directory is not writable: {directory}",
                         color="danger")
    try:
        import shutil as _sh
        import tempfile as _tf
        from nanometa_live.core.utils.paths import NanometaPaths
        from nanometa_live.core.workflow.bundle_manager import (
            estimate_bundle_size, human_size,
        )
        home = str(NanometaPaths.from_config(config or {}).data_dir)
        est = estimate_bundle_size(
            home, pre_warm=bool(pre_warm), config=config,
            containerization=containerization,
        )
        free = _sh.disk_usage(directory).free
        if est and free < est:
            return dbc.Alert(
                f"Not enough free space: the bundle needs about {human_size(est)} "
                f"but only {human_size(free)} is free at {directory}. Free up "
                "space or choose another directory.",
                color="danger",
            )
        staging_free = _sh.disk_usage(_tf.gettempdir()).free
        if est and staging_free < est:
            return dbc.Alert(
                f"Not enough free space in the staging area "
                f"({_tf.gettempdir()}): assembling the bundle needs about "
                f"{human_size(est)} but only {human_size(staging_free)} is "
                "free there. Set TMPDIR to a larger volume and relaunch, or "
                "free up space.",
                color="danger",
            )
    except Exception as e:  # preflight is advisory -- never block on its own bug
        logger.debug(f"Export size preflight skipped: {e}")
    return None


def _readiness_issue_view(critical, warnings):
    """Render the pre-export readiness outcome.

    Returns ``(issues_component, force_area_style)``: critical failures
    block the export outright; warnings alone reveal the acknowledged
    force-export controls.
    """
    items = []
    for c in critical:
        items.append(html.Div([
            html.I(className="bi bi-x-octagon-fill text-danger me-2"),
            html.Strong(c.name), html.Span(f": {c.message}"),
        ], className="mb-1"))
    for w in warnings:
        items.append(html.Div([
            html.I(className="bi bi-exclamation-triangle-fill text-warning me-2"),
            html.Strong(w.name), html.Span(f": {w.message}"),
        ], className="mb-1"))

    if critical:
        issues = html.Div([
            dbc.Alert([
                html.I(className="bi bi-x-octagon me-2"),
                html.Strong("Cannot export. "),
                "Critical issues must be resolved first:",
            ], color="danger", className="mb-2"),
            html.Div(items, className="ms-2"),
        ])
        return issues, {"display": "none"}

    issues = html.Div([
        dbc.Alert([
            html.I(className="bi bi-exclamation-triangle me-2"),
            html.Strong("Setup is incomplete. "),
            "The following items are not fully prepared:",
        ], color="warning", className="mb-2"),
        html.Div(items, className="ms-2"),
    ])
    return issues, {"display": "block"}


def _progress_alert_cb(set_progress):
    """Wrap a background callback's ``set_progress`` into the plain
    ``str -> None`` sink ``BundleManager.export_bundle`` expects."""
    def _cb(message):
        set_progress((
            dbc.Alert(
                [dbc.Spinner(size="sm", spinner_class_name="me-2"), message],
                color="info", className="mt-2 py-2",
            ),
        ))
    return _cb


def _container_export_preflight(containerization, config, pre_warm=False):
    """Refuse an export that would silently produce an unusable bundle.

    A docker/singularity export with no resolvable local pipeline checkout
    skips the image pull entirely -- the CLI hard-fails this case, the GUI
    used to render green over a bundle with zero images (2026-08-27 audit,
    GUI finding 1). Same for conda pre-warm, which cannot run without the
    modules/ tree, and for a docker export with the daemon down.

    Returns an Alert to display (and abort), or None when safe.
    """
    from nanometa_live.core.workflow import bundle_manager as _bm

    engine = containerization or "conda"
    needs_checkout = engine in ("docker", "singularity") or (
        engine == "conda" and bool(pre_warm)
    )
    if not needs_checkout:
        return None

    from nanometa_live.app.tabs.preparation_helpers import (
        _pipeline_path_from_config,
    )

    resolved = _bm.BundleManager._resolve_pipeline_checkout(
        config or {}, override=_pipeline_path_from_config(config or {})
    )
    if resolved is None:
        what = (
            "pull the pipeline's container images"
            if engine in ("docker", "singularity")
            else "pre-warm the conda environments"
        )
        return dbc.Alert(
            [
                html.I(className="bi bi-x-octagon me-2"),
                html.Strong("Cannot export: "),
                f"a local nanometanf checkout is required to {what}, but "
                "pipeline_source is "
                f"'{(config or {}).get('pipeline_source', '')}' and no local "
                "checkout was found. Set pipeline_source to a local checkout "
                "path on the Configuration tab (or clone nanometanf once "
                "with network access), then retry.",
            ],
            color="danger",
        )
    if engine == "docker" and not _bm._docker_daemon_ok():
        return dbc.Alert(
            [
                html.I(className="bi bi-x-octagon me-2"),
                html.Strong("Cannot export: "),
                "Docker is installed but its daemon is not responding, so "
                "no image can be pulled. Start Docker (Desktop/engine) and "
                "retry.",
            ],
            color="danger",
        )
    return None


#: The Preparation tab's prerequisite alert when the Kraken2 database check
#: failed. The application downloads no database (2026-12-04): databases are
#: 8 to 70 GB and are prepared in advance, outside the application.
DATABASE_PREREQUISITE = (
    "Run Preparation verifies the Kraken2 database as its first step and "
    "stops if it is missing. Databases are large and are prepared in "
    "advance; set the folder of a prepared database on the Configuration "
    "tab.")

#: Scan Database without a database: the click used to do nothing visible.
SCAN_NEEDS_DATABASE = (
    "No Kraken2 database is set. Choose a prepared database on the "
    "Configuration tab, then scan again.")
#: Scan Database on a folder the index could not be built from.
SCAN_LOAD_FAILED = (
    "The Kraken2 database could not be loaded. Check that the folder holds "
    "a complete database (hash.k2d, opts.k2d, taxo.k2d) and that "
    "kraken2-inspect is installed, then scan again.")


def _adopt_bundle_mappings(result):
    """Copy the imported bundle's taxid mappings into this session's project.

    Main-process only. ``import_bundle`` restores the mappings and the
    database index in the imported configuration's project
    (``result["mappings_path"]``, ``<home>/.nanometa/mappings``); the session
    keeps its own project (``ConfigService.adopt_import``), whose mappings
    folder (``get_mappings_dir_from_env``) is the one this app reads. A file
    the session lacks is copied; a file it holds with other content is kept,
    because it may carry this machine's own verifications, and named. When
    the import restored into the session's own folder (after a relaunch with
    ``--config <home>/config.yaml``) the import's own lists
    (``mappings_copied``, ``mappings_kept``) are stated. After any copy the
    next polling tick loads the configured database's mappings again
    (``live_mappings.forget_loaded_mappings``). Never raises: a failure is stated.

    Returns ``(sentence, color)``, or None when nothing was copied, kept or
    refused.
    """
    import shutil

    from nanometa_live.core.taxonomy.live_mappings import forget_loaded_mappings
    from nanometa_live.core.utils.paths import get_mappings_dir_from_env
    from nanometa_live.core.workflow.bundle_manager import (
        _BUNDLE_COPY_SUFFIX,
        _file_md5,
    )

    source = result.get("mappings_path")
    if not source or not Path(source).is_dir():
        return None
    source = Path(source)
    target = Path(get_mappings_dir_from_env())
    copied, kept, failed = [], [], []
    try:
        same = source.resolve() == target.resolve()
    except OSError:
        same = False
    if same:
        copied = list(result.get("mappings_copied") or [])
        kept = list(result.get("mappings_kept") or [])
        kept_where = f"beside {'it' if len(kept) == 1 else 'them'} with the suffix {_BUNDLE_COPY_SUFFIX}"
    else:
        kept_where = f"in {source}"
        try:
            for src_file in sorted(source.rglob("*")):
                if src_file.is_symlink() or not src_file.is_file():
                    continue
                rel = src_file.relative_to(source).as_posix()
                dst_file = target / rel
                try:
                    if dst_file.exists():
                        if (dst_file.stat().st_size != src_file.stat().st_size
                                or _file_md5(dst_file) != _file_md5(src_file)):
                            kept.append(rel)
                        continue
                    dst_file.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(src_file, dst_file)
                    copied.append(rel)
                except OSError as exc:
                    failed.append(f"{rel} ({type(exc).__name__})")
        except OSError as exc:
            failed.append(f"{source} could not be read ({type(exc).__name__})")
    if copied:
        forget_loaded_mappings()
    parts = []
    if copied:
        noun = "file was" if len(copied) == 1 else "files were"
        parts.append(f"{len(copied)} taxid mapping {noun} copied from the "
                     f"bundle to this session's project ({target}).")
    if kept:
        parts.append(
            f"This session's own {', '.join(kept)} "
            f"{'was' if len(kept) == 1 else 'were'} kept; the bundle's "
            f"{'copy is' if len(kept) == 1 else 'copies are'} {kept_where}.")
    if failed:
        parts.append(f"Not copied to {target}: {', '.join(failed)}.")
    if not parts:
        return None
    return " ".join(parts), ("warning" if kept or failed else "info")


def _adopt_bundle_watchlist(result):
    """Make the imported bundle's watchlist the LIVE one.

    Main-process only. ``import_bundle`` restores the bundle's watchlist
    state file in the imported configuration's project (the import folder,
    ``result["watchlist_state_path"]``); the running session's watchlist
    service adopts it as one change (``adopt_state_file``): it is written to
    the session's own state file (its project), so a restart on that project
    keeps it, and loaded into the manager the verdict, readiness and Start
    read (2026-08-27 audit, GUI finding 5: without this the running app kept
    the pre-import watchlist until a restart).

    The bundle's own watchlist files are restored in the import folder's
    project only. When the session's operator watchlist folder is another
    one, they are not copied into it; the sentence says where they are and
    that a launch with ``--config <import folder>/config.yaml`` screens them
    (Ruling H of plan 4d).

    Returns ``(sentence, color)`` for the import's result, or None when the
    bundle carries no watchlist state (an older bundle: the live watchlist is
    left as it is).
    """
    from nanometa_live.core.utils.paths import get_watchlists_dir_from_env
    from nanometa_live.core.watchlist.service import (
        NO_SERVICE_SENTENCE,
        OK,
        get_watchlist_service,
    )

    path = result.get("watchlist_state_path")
    if not path:
        return None
    service = get_watchlist_service()
    if service is None:
        return NO_SERVICE_SENTENCE, "warning"
    outcome = service.adopt_state_file(Path(path))
    sentence = outcome.sentence
    color = "info" if outcome.ok and outcome.code == OK else "warning"
    names = result.get("operator_watchlists") or []
    folder = result.get("operator_watchlists_dir")
    if outcome.ok and names and folder:
        try:
            same = (Path(folder).resolve()
                    == Path(get_watchlists_dir_from_env()).resolve())
        except OSError:
            same = False
        if not same:
            plural = len(names) > 1
            config_path = result.get("config_path")
            launch = (f"--config {config_path}" if config_path
                      else f"--project {Path(folder).parent.parent}")
            sentence = (
                f"{sentence} The bundle's own watchlist file"
                f"{'s' if plural else ''} {', '.join(names)} "
                f"{'are' if plural else 'is'} in {folder}, not in this "
                f"session's project; {'they are' if plural else 'it is'} "
                f"screened after launching with {launch}.")
            color = "warning"
    return sentence, color


def _refresh_live_profile(kraken_db: str, db_hash: str, mappings_dir: Path):
    """Recompute the effective profile after an override save/clear and push
    it to every live consumer.

    Rebuilds from the DETECTED profile on disk (never from the singleton,
    whose profile may already be a previous override) and updates: the
    matching index singleton (strategy gating / GTDB variants), the mapping
    collection singleton (what ``check_organisms`` reads for the taxid
    shortcut), and the on-disk ``{db_hash}_mappings.json`` copy so background
    workers that load it standalone see the same profile.
    ``load_profile_for_db`` consumers (Verify Taxonomy IDs, genome kingdom
    hint) read the override file from disk on every call and need no push.
    """
    from nanometa_live.core.taxonomy.database_profile import (
        apply_override, load_detected_profile,
    )
    from nanometa_live.core.taxonomy.taxid_mapping import (
        get_mapping_cache_path, get_mapping_collection, get_taxid_mapper,
        set_database_index, set_mapping_collection,
    )

    new_profile = apply_override(
        load_detected_profile(kraken_db), db_hash, mappings_dir)

    mapper = get_taxid_mapper()
    if mapper._index is not None:
        mapper._index.profile = new_profile
        set_database_index(mapper._index)

    collection = get_mapping_collection()
    if collection is not None:
        collection.profile = new_profile
        set_mapping_collection(collection)
        try:
            collection.save(str(get_mapping_cache_path(kraken_db)))
        except OSError as exc:
            logger.warning(
                "Could not persist profile onto the mappings cache: %s", exc)

    return new_profile


# Missing-genome items rendered before the "and N more" summary row takes
# over. 500 mounted items served no operator decision the first 20 plus a
# count cannot (round-2 audit, 2026-08-22). Display-only: every hidden
# entry is still counted in the row and in the stats tiles.
MISSING_GENOME_LIST_CAP = 20


def _missing_genome_items(missing_entries):
    """Capped missing-genome list with the hidden count stated."""
    from nanometa_live.app.layouts.watchlist_layout import (
        create_missing_genome_item,
    )
    items = [
        create_missing_genome_item(entry)
        for entry in missing_entries[:MISSING_GENOME_LIST_CAP]
    ]
    hidden = len(missing_entries) - MISSING_GENOME_LIST_CAP
    if hidden > 0:
        items.append(html.P(
            f"...and {hidden} more missing. Batch download covers all of "
            f"them.",
            className="text-muted fst-italic mt-1",
        ))
    return items


#: The Cancel buttons of the preparation actions and the Stores their
#: main-process gates write; each Store is the ``cancel=`` input of its
#: workers (F11). The refusal is stated where the action reports.
CANCEL_GATES = (
    ("cancel-prep-btn", "prep-cancel-request",
     Output("prep-result-area", "children", allow_duplicate=True), "alert"),
    ("taxmap-rescan-cancel-btn", "taxmap-rescan-cancel-request",
     Output("taxmap-rescan-status", "children", allow_duplicate=True), "text"),
    ("genome-download-cancel-btn", "genome-download-cancel-request",
     Output("toast-message", "data", allow_duplicate=True), "toast"),
    ("blast-build-cancel-btn", "blast-build-cancel-request",
     Output("toast-message", "data", allow_duplicate=True), "toast"),
    ("wizard-cancel-btn", "wizard-cancel-request",
     Output("wizard-run-all-result", "children", allow_duplicate=True), "alert"),
)


def _refusal_value(kind, refused):
    if kind == "toast":
        return toast_message(*refused)
    if kind == "text":
        return f"{refused[0]}: {refused[1]}"
    return refusal_alert(refused)


def register_cancel_gates(app):
    """One main-process gate per Cancel: it writes the cancel Store only for
    a page on this machine. The buttons are shown and hidden by their
    workers' ``running=`` clauses, so the gate does not disable them."""
    for button, store, output, kind in CANCEL_GATES:
        register_request_gate(
            app, button=button, request=store, refusal_outputs=[output],
            refuse_with=lambda refused, kind=kind: (
                _refusal_value(kind, refused),),
            disable=False,
        )


class _Busy:
    """Another preparation holds the lock: the refusal's sentence."""

    def __init__(self, sentence):
        self.sentence = sentence

    def early(self):
        return {"message": self.sentence, "color": "warning"}


def _busy_toast(sentence):
    return toast_message("Preparation running", sentence, "warning")


def _set_busy_toast(sentence):
    """The refusal as a toast, from a worker whose only output is a Store."""
    try:
        set_props("toast-message", {"data": _busy_toast(sentence)})
    except (LookupError, MissingCallbackContextException):
        pass


def _import_mapped(mgr, unrecognized, taxid_values):
    """Import the unrecognised files with the taxids typed for them;
    (imported, skipped)."""
    imported = 0
    skipped = 0
    for i, entry in enumerate(unrecognized):
        if i >= len(taxid_values):
            break
        val = taxid_values[i]
        if not val:
            skipped += 1
            continue
        try:
            taxid = int(val)
        except (ValueError, TypeError):
            skipped += 1
            continue
        if mgr.import_genome_with_taxid(entry["path"], taxid):
            imported += 1
        else:
            skipped += 1
    return imported, skipped


_WIZARD_STEP_NAMES = [
    "Watchlist check", "Verify Kraken2 DB", "Taxonomy index + mappings",
    "Download genomes", "Build BLAST DBs", "Cache taxonomy",
    "Readiness check", "Export bundle",
]


def _wizard_status(outcome):
    """A wizard step's state from its alert's colour: red is a failed step
    (a failed stage record), amber or blue a step that needs attention."""
    colour = getattr(outcome, "color", "success")
    if colour == "danger":
        return "failed"
    return "warning" if colour in ("warning", "info") else "done"


def _wizard_running_alert(step_idx: int):
    name = _WIZARD_STEP_NAMES[step_idx]
    return dbc.Alert(
        [dbc.Spinner(size="sm", spinner_class_name="me-2"),
         f"Running step {step_idx + 1}/8: {name}\u2026"],
        color="info", className="mt-2 py-2",
    )


def _run_wizard_steps(set_progress, wizard_state, config, export_opts):
    """Run the eight wizard steps in order; return (summary lines, all ok).

    A step that returns without raising has RUN; that is not the same as
    having succeeded. Its outcome is its alert's colour (a stage step's
    colour follows its records), and a failed step 2 or 3 (the database
    check, the index and mappings) stops the run: nothing after them can
    work."""
    results = []
    all_ok = True
    for step_idx in range(8):
        name = _WIZARD_STEP_NAMES[step_idx]
        wizard_state["steps"][str(step_idx)] = "running"
        # Live stepper + result-area update before the (possibly slow) step.
        set_progress((_wizard_running_alert(step_idx),))
        try:
            outcome = _execute_wizard_step(
                step_idx, config, export_opts=export_opts
            )
        except Exception as e:
            outcome, status = None, "failed"
            results.append(f"Step {step_idx + 1} ({name}) failed: {e}")
        else:
            status = _wizard_status(outcome)
            if status != "done":
                results.append(
                    f"Step {step_idx + 1} ({name}): {_alert_text(outcome)}")
        wizard_state["steps"][str(step_idx)] = status
        if status != "done":
            all_ok = False
        if status == "failed" and step_idx in (1, 2):
            results.append("Aborting: critical step failed.")
            break
    return results, all_ok


def register_preparation_callbacks(app, backend_manager=None):
    """Register all preparation tab callbacks.

    ``backend_manager``, when given, is asked for the run's status before a
    genome is deleted (D13); without it the tab's ``backend-status`` copy
    is read."""

    def _delete_refused(tab_status):
        """The delete refusal as a toast, or None (D13)."""
        status = tab_status
        if backend_manager is not None:
            try:
                status = backend_manager.get_status()
            except Exception as exc:  # noqa: BLE001 -- the tab's copy instead
                logger.debug("Backend status not read: %s", exc)
        sentence = delete_refusal(status or {})
        if sentence is None:
            return None
        return toast_message(DELETE_REFUSED_TITLE, sentence, "warning")

    # --- Readiness checklist (pure renderer of the shared readiness-state Store) ---
    # The check itself runs in callbacks/readiness.py:update_readiness_state, which
    # also feeds the header pill. Rendering both from the same Store is what keeps
    # the checklist and the header indicator in sync. Clicking "Check Everything"
    # (check-readiness-btn) triggers that recompute; this callback re-renders when
    # the Store updates.
    _SECTION_LINKS = {
        "DB Taxonomy Index": "taxid-mapping-card",
        "Taxid Mappings": "taxid-mapping-card",
        "Watchlist Genomes": "genome-downloads-card",
        "BLAST Databases": "genome-downloads-card",
    }
    _SEVERITY_ICON = {
        "critical": "bi bi-x-circle-fill text-danger me-2",
        "warning": "bi bi-exclamation-triangle-fill text-warning me-2",
        "info": "bi bi-info-circle-fill text-info me-2",
    }
    _SEVERITY_BADGE = {"critical": "danger", "warning": "warning", "info": "info"}

    @app.callback(
        Output("readiness-results", "children"),
        Output("readiness-collapse", "is_open"),
        Input("readiness-state", "data"),
        prevent_initial_call=False,
    )
    def render_readiness_checklist(state):
        state = state or {}
        checks = state.get("checks") or []
        if not checks:
            msg = state.get("error") or "Run a readiness check to see results."
            return dbc.Alert(msg, color="secondary", className="mb-0"), False

        rows = []
        for check in checks:
            passed = check.get("passed")
            severity = check.get("severity")
            name = check.get("name", "")
            if passed:
                icon = html.I(className="bi bi-check-circle-fill text-success me-2")
                # A passed check must not wear its failure severity: a green
                # tick beside a red CRITICAL chip ("Container Runtime --
                # docker running") reads as a failure at a glance
                # (2026-08-17 audit, finding R1). The severity only matters
                # when the check failed.
                badge_label, badge_color = "PASS", "success"
            else:
                icon = html.I(className=_SEVERITY_ICON.get(severity, "bi bi-dash-circle text-muted me-2"))
                badge_label = (severity or "").upper()
                badge_color = _SEVERITY_BADGE.get(severity, "secondary")

            row_children = [
                icon,
                dbc.Badge(badge_label, color=badge_color,
                          className="me-2", style={"width": "70px"}),
                html.Span(name, className="fw-semibold me-2"),
                html.Span(check.get("message", ""), className="text-muted"),
            ]

            # "Fix" scroll-link for failed checks that map to a section card.
            section_id = _SECTION_LINKS.get(name)
            if not passed and section_id:
                row_children.append(
                    html.A(
                        html.Small("Fix"),
                        href=f"#{section_id}",
                        className="ms-2 text-decoration-none",
                        title=f"Scroll to {name} section",
                    )
                )

            rows.append(html.Div(row_children, className="mb-2 d-flex align-items-center"))

        summary = state.get("summary", {})
        ready = state.get("ready", False)
        # Say what the non-passing checks are: "11/25 passed" read as
        # fourteen failures when most were warnings that do not block a run.
        n_warn = summary.get("warnings", 0)
        n_crit = summary.get("critical_failures", 0)
        breakdown = []
        if n_crit:
            breakdown.append(f"{n_crit} critical")
        if n_warn:
            breakdown.append(f"{n_warn} warning{'s' if n_warn != 1 else ''}")
        header = dbc.Alert(
            [
                html.Strong("Ready" if ready else "Not Ready"),
                f" - {summary.get('passed', 0)} of {summary.get('total', 0)} checks passed"
                + (f" ({', '.join(breakdown)})" if breakdown else ""),
            ],
            color="success" if ready else "danger",
            className="mb-3",
        )
        # Expand when there are issues to review; collapse once everything passes.
        return html.Div([header] + rows), (not ready)

    # --- Toggle readiness checklist collapse ---
    app.clientside_callback(
        """
        function(n_clicks, is_open) {
            if (!n_clicks) { return [window.dash_clientside.no_update, window.dash_clientside.no_update]; }
            var new_state = !is_open;
            var icon_class = new_state ? "bi bi-chevron-down ms-2" : "bi bi-chevron-right ms-2";
            return [new_state, icon_class];
        }
        """,
        Output("readiness-collapse", "is_open", allow_duplicate=True),
        Output("readiness-collapse-icon", "className"),
        Input("readiness-header-toggle", "n_clicks"),
        State("readiness-collapse", "is_open"),
        prevent_initial_call=True,
    )

    # --- Database prerequisite hint on the Run Preparation card ---
    # The first prepare() stage (verify DB) is critical and aborts the whole
    # run if the species database is missing. Surface that one prerequisite on
    # the primary path -- driven by the same readiness-state Store as the
    # checklist -- so a first-time operator does not click Start Preparation
    # only to have it fail at stage 1 with the DB download buried in Advanced.
    @app.callback(
        Output("prep-db-prerequisite", "children"),
        Input("readiness-state", "data"),
        prevent_initial_call=False,
    )
    def render_db_prerequisite(state):
        checks = (state or {}).get("checks") or []
        db_ok = next(
            (c.get("passed") for c in checks if c.get("name") == "Kraken2 Database"),
            None,
        )
        # Only nag when the DB check has actually run and failed. None (no
        # config / pre-first-check) shows nothing to avoid a false alarm.
        if db_ok is not False:
            return None
        return dbc.Alert([
            html.I(className="bi bi-exclamation-triangle-fill me-2"),
            html.Strong("Species database required first. "),
            DATABASE_PREREQUISITE,
            html.Div(
                dbc.Button(
                    [html.I(className="bi bi-gear me-2"), "Open Configuration"],
                    id="prep-open-configuration-btn",
                    color="warning",
                    size="sm",
                    n_clicks=0,
                ),
                className="mt-2",
            ),
        ], color="warning", className="mt-2 mb-3")

    # The database is chosen on the Configuration tab.
    app.clientside_callback(
        """
        function(n_clicks) {
            if (!n_clicks) return window.dash_clientside.no_update;
            return "config-tab";
        }
        """,
        Output("tabs", "active_tab", allow_duplicate=True),
        Input("prep-open-configuration-btn", "n_clicks"),
        prevent_initial_call=True,
    )

    # --- Pre-warm checkbox only applies to the conda engine ---
    @app.callback(
        Output("prewarm-wrapper", "style"),
        Input("bundle-containerization-radio", "value"),
        prevent_initial_call=False,
    )
    def toggle_prewarm_visibility(engine):
        # Pre-warming bakes conda environments into the bundle; it is
        # meaningless for docker/singularity, so hide it there.
        return {} if (engine or "conda") == "conda" else {"display": "none"}

    @app.callback(
        Output("target-platform-wrapper", "style"),
        Input("bundle-containerization-radio", "value"),
    )
    def toggle_target_platform_visibility(engine):
        # The image-platform choice only applies to pulled container
        # images; conda bundles are locked to the build host's platform.
        return (
            {} if (engine or "conda") in ("docker", "singularity")
            else {"display": "none"}
        )

    # --- Offline notice on the Run Preparation card ---
    @app.callback(
        Output("prep-offline-notice", "children"),
        Input("app-config", "data"),
        prevent_initial_call=False,
    )
    def render_offline_notice(config):
        if not (config or {}).get("offline_mode"):
            return None
        return dbc.Alert([
            html.I(className="bi bi-wifi-off me-2"),
            html.Strong("Offline mode is on. "),
            "Run Preparation will use the genomes bundled with this system and "
            "will not download anything from NCBI. Any watchlist organism whose "
            "genome was not included in the bundle is reported as a warning.",
        ], color="info", className="mt-2 mb-3 py-2")

    # --- Start Preparation ---
    # The changing jobs of this tab start from request Stores that these
    # main-process gates write only for a page on this machine (C14 as
    # extended on 2026-12-03; app/utils/remote_gate.py).
    register_request_gate(
        app, button="start-prep-btn", request="prep-request",
        refusal_outputs=[Output("prep-result-area", "children", allow_duplicate=True)],
        refuse_with=lambda refused: (refusal_alert(refused),),
    )

    @app.callback(
        Output("genome-download-complete", "data", allow_duplicate=True),
        Input("preparation-finished", "data"),
        # A single wizard step relays its state and nothing else: Dash's
        # diskcache manager keeps only a job's last set_props.
        Input("wizard-step-state-relay", "data"),
        State("app-config", "data"),
        prevent_initial_call=True,
    )
    def follow_finished_preparation(finished, relayed_step, tab_config):
        """After a preparation action's worker ended, make this process follow
        what it wrote (``after_preparation``: the taxid mappings and the
        genome list), then repaint the genome statistics. The process-wide
        state follows the configuration service's configuration, as the
        polling tick's mapping load does. A relayed wizard step of a step that
        is not a stage makes it reload too, which changes nothing."""
        if not (finished or relayed_step):
            raise PreventUpdate
        from nanometa_live.api.config_service import get_config_service
        from nanometa_live.core.taxonomy.live_mappings import after_preparation

        service = get_config_service()
        after_preparation((service.config() if service is not None
                           else tab_config) or {})
        return datetime.now().isoformat()

    # Every Cancel of a preparation action reaches the worker manager through
    # a Store that a main-process gate writes only for a page on this machine
    # (F11, C14): a Dash ``cancel=`` input is not otherwise refused.
    register_cancel_gates(app)

    @app.callback(
        Output("prep-progress-area", "children"),
        Output("prep-result-area", "children"),
        Output("start-prep-btn", "disabled"),
        Input("prep-request", "data"),
        State("app-config", "data"),
        State("prep-options", "value"),
        # Watchlist entries hydrated by the main process; the worker's
        # WatchlistManager singleton is empty, so taxid mapping + genome
        # download must read the snapshot (same bridge as run_rescan).
        State("watchlist-entries-snapshot", "data"),
        prevent_initial_call=True,
        background=True,
        manager=background_callback_manager,
        # The cancel ends the worker process; the running= block shows the
        # Cancel button while the run is in progress.
        cancel=[Input("prep-cancel-request", "data")],
        running=[
            (Output("start-prep-btn", "disabled"), True, False),
            (Output("cancel-prep-btn", "style"), {"display": "inline-block"}, {"display": "none"}),
        ],
        progress=[
            Output("prep-progress-area", "children"),
        ],
    )
    def run_preparation(set_progress, n_clicks, config, options, watchlist_snapshot):
        """Run every stage (``run_all``) under the installation's lock and
        show the stage records (F7)."""
        if not n_clicks:
            raise PreventUpdate
        try:
            run = stage_runs.run_all_stages(
                config, what="Run Preparation",
                skip_existing="skip_existing" in (options or []),
                watchlist_entries=watchlist_snapshot,
                progress_callback=lambda p: set_progress(
                    stage_runs.prep_progress_view(p)),
            )
        except Exception as e:  # noqa: BLE001 -- stated on the card
            logger.error(f"Preparation failed: {e}", exc_info=True)
            return html.Div(), dbc.Alert([
                html.I(className="bi bi-x-circle me-2"),
                html.Strong("Preparation error: "), type(e).__name__,
                " (see the log).", html.Hr(),
                dbc.Button([html.I(className="bi bi-arrow-clockwise me-2"),
                            "Retry Preparation"],
                           id="retry-preparation-btn", color="warning",
                           size="sm"),
            ], color="danger"), False
        if run.busy:
            return html.Div(), busy_alert(run.busy, "mb-0"), False
        announce_finished("Run Preparation")
        return html.Div(), build_prep_result(run.records), False

    # --- Export Bundle ---

    # The native picker puts a dialog on this machine's screen and sends the
    # chosen path to the page: refused for a page from another computer
    # (round-3 review, M1).
    register_request_gate(
        app, button="bundle-export-browse-btn", request="bundle-export-browse-request",
        refusal_outputs=[Output("toast-message", "data", allow_duplicate=True)],
        refuse_with=lambda refused: (toast_message(*refused),),
    )

    @app.callback(
        Output("bundle-export-directory", "value"),
        Input("bundle-export-browse-request", "data"),
        State("bundle-export-directory", "value"),
        # The OS dialog blocks until dismissed (up to 120 s); a background
        # worker keeps request threads free and running= stops double
        # dialogs (round-2 audit, 2026-08-22).
        background=True,
        manager=background_callback_manager,
        running=[(Output("bundle-export-browse-btn", "disabled"), True, False)],
        prevent_initial_call=True,
    )
    def browse_export_directory(n_clicks, current_dir):
        """Open a native folder picker for the export directory."""
        if not n_clicks:
            raise PreventUpdate
        path = _native_path_picker(current_dir, "Select export directory")
        if path is None:
            raise PreventUpdate
        return path

    # The native picker puts a dialog on this machine's screen and sends the
    # chosen path to the page: refused for a page from another computer
    # (round-3 review, M1).
    register_request_gate(
        app, button="import-bundle-browse-btn", request="import-bundle-browse-request",
        refusal_outputs=[Output("toast-message", "data", allow_duplicate=True)],
        refuse_with=lambda refused: (toast_message(*refused),),
    )

    @app.callback(
        Output("import-bundle-path", "value"),
        Input("import-bundle-browse-request", "data"),
        State("import-bundle-path", "value"),
        background=True,
        manager=background_callback_manager,
        running=[(Output("import-bundle-browse-btn", "disabled"), True, False)],
        prevent_initial_call=True,
    )
    def browse_import_bundle(n_clicks, current):
        """Open a native file picker for the bundle .tar.gz."""
        if not n_clicks:
            raise PreventUpdate
        path = _native_path_picker(current, "Select the bundle .tar.gz",
                                   pick_file=True)
        if path is None:
            raise PreventUpdate
        return path

    # The native picker puts a dialog on this machine's screen and sends the
    # chosen path to the page: refused for a page from another computer
    # (round-3 review, M1).
    register_request_gate(
        app, button="import-kraken-db-browse-btn", request="import-kraken-db-browse-request",
        refusal_outputs=[Output("toast-message", "data", allow_duplicate=True)],
        refuse_with=lambda refused: (toast_message(*refused),),
    )

    @app.callback(
        Output("import-kraken-db-path", "value"),
        Input("import-kraken-db-browse-request", "data"),
        State("import-kraken-db-path", "value"),
        background=True,
        manager=background_callback_manager,
        running=[(Output("import-kraken-db-browse-btn", "disabled"), True, False)],
        prevent_initial_call=True,
    )
    def browse_import_kraken_db(n_clicks, current):
        """Open a native folder picker for the Kraken2 database directory."""
        if not n_clicks:
            raise PreventUpdate
        path = _native_path_picker(current, "Select the Kraken2 database folder")
        if path is None:
            raise PreventUpdate
        return path

    register_request_gate(
        app, button="export-bundle-btn", request="export-bundle-request",
        refusal_outputs=[Output("export-result", "children", allow_duplicate=True)],
        refuse_with=lambda refused: (refusal_alert(refused),),
    )

    @app.callback(
        Output("export-readiness-issues", "children"),
        Output("export-force-area", "style"),
        Output("export-result", "children"),
        Output("export-force-check", "value"),
        Input("export-bundle-request", "data"),
        State("bundle-export-directory", "value"),
        State("bundle-export-filename", "value"),
        State("bundle-export-prewarm", "value"),
        State("bundle-containerization-radio", "value"),
        State("bundle-target-platform", "value"),
        State("app-config", "data"),
        # Watchlist entries hydrated by the main process. This is a
        # background=True callback, so the worker's WatchlistManager singleton
        # is empty; the readiness check below MUST read the snapshot or its
        # watchlist-active check reports "not enabled" and the export gate
        # (pass / warn+force / critical-block) mis-evaluates. Same bridge as
        # run_preparation / run_rescan.
        State("watchlist-entries-snapshot", "data"),
        prevent_initial_call=True,
        background=True,
        manager=background_callback_manager,
        progress=[Output("bundle-export-progress", "children")],
        running=[
            (Output("export-bundle-btn", "disabled"), True, False),
        ],
        cancel=[Input("export-bundle-cancel-btn", "n_clicks")],
    )
    def export_bundle(set_progress, n_clicks, directory, filename, pre_warm,
                      containerization, target_platform, config,
                      watchlist_snapshot):
        """Check readiness, then export or show issues.

        Runs in a DiskcacheManager worker because pre-warming conda
        environments can take tens of minutes; doing it inline would hold a
        Werkzeug request thread for the whole export. The bundle is written
        to disk, so no in-process state has to survive the worker. Stage
        messages stream to export-progress via set_progress."""
        if not n_clicks:
            raise PreventUpdate

        # Validate the destination and free space up front so a wrong/full
        # directory fails immediately, not after a multi-minute export.
        pre_err = _export_preflight(
            directory, config, pre_warm, containerization
        )
        if pre_err is not None:
            return pre_err, {"display": "none"}, html.Div(), False

        # Container/pre-warm prerequisites: a missing pipeline checkout or a
        # dead docker daemon silently produces a bundle with no images/envs.
        pre_err = _container_export_preflight(
            containerization, config, pre_warm
        )
        if pre_err is not None:
            return pre_err, {"display": "none"}, html.Div(), False

        # Run readiness check FOR THE SELECTED ENGINE: the container-runtime
        # check branches on pipeline_profile, so gating a docker export on
        # the config's (usually conda) profile checks the wrong runtime.
        try:
            from nanometa_live.core.workflow.readiness_checker import (
                ReadinessChecker, Severity,
            )
            cfg_for_check = dict(config or {})
            if containerization:
                cfg_for_check["pipeline_profile"] = containerization
            checker = ReadinessChecker()
            report = checker.check_readiness(cfg_for_check, watchlist_entries=watchlist_snapshot)
        except Exception as e:
            logger.error(f"Readiness check failed: {e}", exc_info=True)
            return (
                dbc.Alert(f"Readiness check error: {e}", color="danger"),
                {"display": "none"},
                html.Div(),
                False,
            )

        critical = report.critical_failures
        warnings = report.warnings

        # All checks pass — export immediately
        if not critical and not warnings:
            result = _run_export(
                config, filename, directory,
                pre_warm=pre_warm,
                containerization=containerization,
                target_platform=target_platform,
                progress_cb=_progress_alert_cb(set_progress),
            )
            set_progress(("",))  # clear the stage line under the result
            return html.Div(), {"display": "none"}, result, False

        issues, force_style = _readiness_issue_view(critical, warnings)
        return issues, force_style, html.Div(), False

    @app.callback(
        Output("export-force-btn", "disabled"),
        Input("export-force-check", "value"),
        prevent_initial_call=True,
    )
    def toggle_force_export_btn(checked):
        """Enable force-export button only when checkbox is ticked."""
        return not checked

    @app.callback(
        Output("platform-banner-body", "children"),
        Input("bundle-containerization-radio", "value"),
    )
    def adapt_platform_banner(engine):
        """Rewrite the banner text to match the selected engine.

        Conda mode warns about OS+arch lock. Docker mode tells
        operators which hosts can consume the bundle. Singularity
        mode flags Linux-only.
        """
        import platform as _plat
        system = _plat.system()
        machine = _plat.machine()

        if engine == "docker":
            return [
                html.Strong("Docker mode: "),
                "Bundle ships pre-pulled linux/amd64 images. Field "
                "machine needs Docker (Desktop on macOS / Windows, "
                "Engine on Linux). Build platform "
                f"{system} {machine} pulls images compatible with all "
                "three host OSes.",
            ]
        if engine == "singularity":
            return [
                html.Strong("Apptainer/Singularity mode: "),
                "Bundle ships .sif files. Field machine must be Linux "
                "(x86_64 or arm64) with Apptainer >=1.0 or Singularity "
                ">=3.5 installed. Build platform: "
                f"{system} {machine}.",
            ]
        # Default: conda
        return [
            html.Strong(f"Conda mode -- build platform: {system} {machine}. "),
            "Pre-warmed conda environments only run on a field machine "
            "with the same OS and CPU architecture. For cross-platform "
            "deployment, switch to Docker mode above.",
        ]

    register_request_gate(
        app, button="export-force-btn", request="export-force-request",
        refusal_outputs=[Output("export-result", "children", allow_duplicate=True)],
        refuse_with=lambda refused: (refusal_alert(refused),),
    )

    @app.callback(
        Output("export-result", "children", allow_duplicate=True),
        Input("export-force-request", "data"),
        State("bundle-export-directory", "value"),
        State("bundle-export-filename", "value"),
        State("bundle-export-prewarm", "value"),
        State("bundle-containerization-radio", "value"),
        State("bundle-target-platform", "value"),
        State("app-config", "data"),
        prevent_initial_call=True,
        background=True,
        manager=background_callback_manager,
        progress=[Output("bundle-export-progress", "children", allow_duplicate=True)],
        running=[
            # disabled is also driven by toggle_force_export_btn, so the
            # running output must be marked as a duplicate.
            (Output("export-force-btn", "disabled", allow_duplicate=True), True, False),
        ],
        # Same cancel affordance as the normal export path: a force export
        # runs just as long and used to be uncancellable.
        cancel=[Input("export-bundle-cancel-btn", "n_clicks")],
    )
    def force_export_bundle(set_progress, n_clicks, directory, filename,
                            pre_warm, containerization, target_platform,
                            config):
        """Export bundle after user acknowledged warnings.

        Background for the same reason as export_bundle: conda pre-warming
        can run for tens of minutes."""
        if not n_clicks:
            raise PreventUpdate
        pre_err = _export_preflight(
            directory, config, pre_warm, containerization
        )
        if pre_err is not None:
            return pre_err
        pre_err = _container_export_preflight(
            containerization, config, pre_warm
        )
        if pre_err is not None:
            return pre_err
        result = _run_export(
            config, filename, directory,
            pre_warm=pre_warm,
            containerization=containerization,
            target_platform=target_platform,
            progress_cb=_progress_alert_cb(set_progress),
        )
        set_progress(("",))
        return result
    # --- Import Bundle (split: background worker does the I/O, a main-process
    # callback renders + activates offline mode) ---
    #
    # The offline-mode singleton re-init (_init_offline_mode) MUST run in the
    # main process, so it cannot live in the background worker (which runs in a
    # separate OS process with its own, ignored, singletons). The worker writes
    # its outcome to `import-bundle-result-store`; `finalize_import` reads it,
    # activates offline mode on success, and renders. The result dict is wrapped
    # with the click count so re-importing produces a distinct Store value and
    # the finalize callback re-fires.
    # Main-process gate in front of the import worker (C14 as extended on
    # 2026-12-03).
    register_request_gate(
        app, button="import-bundle-btn", request="import-bundle-request",
        refusal_outputs=[Output("import-result", "children", allow_duplicate=True)],
        refuse_with=lambda refused: (refusal_alert(refused),),
    )

    @app.callback(
        Output("import-bundle-result-store", "data"),
        Input("import-bundle-request", "data"),
        State("import-bundle-path", "value"),
        State("import-kraken-db-path", "value"),
        State("import-force-check", "value"),
        State("app-config", "data"),
        background=True,
        manager=background_callback_manager,
        progress=[Output("import-result", "children")],
        running=[(Output("import-bundle-btn", "disabled"), True, False)],
        prevent_initial_call=True,
        cancel=[Input("import-bundle-cancel-btn", "n_clicks")],
    )
    def import_bundle_worker(set_progress, n_clicks, bundle_path,
                             kraken_db_path, force, config):
        if not n_clicks:
            raise PreventUpdate

        def _wrap(result):
            return {"_click": n_clicks, "result": result}

        if not bundle_path:
            return _wrap({"success": False,
                          "early_error": "Please provide a bundle path.",
                          "color": "warning"})
        if not kraken_db_path:
            return _wrap({"success": False,
                          "early_error": "Please provide the Kraken2 database path.",
                          "color": "warning"})
        if not Path(bundle_path).exists():
            return _wrap({"success": False,
                          "early_error": f"Bundle not found: {bundle_path}",
                          "color": "danger"})

        # Resolve the data home the way EXPORT does (from the app config),
        # not from the env default -- a config loaded after launch with a
        # different data_dir made export read one tree and import write
        # another (2026-08-27 audit, GUI finding 13).
        from nanometa_live.core.utils.paths import NanometaPaths
        home = str(NanometaPaths.from_config(config or {}).data_dir)

        # Free-space preflight: a gzip bundle expands well beyond its file size
        # once extracted and copied. Stop early rather than fail mid-extract.
        try:
            import shutil as _sh
            from nanometa_live.core.workflow.bundle_manager import human_size
            bundle_size = Path(bundle_path).stat().st_size
            free = _sh.disk_usage(home).free
            if free < bundle_size * 3:
                return _wrap({
                    "success": False,
                    "color": "danger",
                    "early_error": (
                        f"Not enough free space to import: the bundle is "
                        f"{human_size(bundle_size)} and unpacking needs roughly "
                        f"{human_size(bundle_size * 3)}, but only "
                        f"{human_size(free)} is free at {home}. Free up space "
                        "and try again."
                    ),
                })
        except Exception as e:
            logger.debug(f"Import space preflight skipped: {e}")

        set_progress((
            dbc.Alert(
                [dbc.Spinner(size="sm", spinner_class_name="me-2"),
                 "Importing bundle... (extracting and verifying; this can "
                 "take a few minutes for a large bundle)"],
                color="info", className="mt-2 py-2",
            ),
        ))
        try:
            from nanometa_live.core.workflow.bundle_manager import BundleManager
            manager = BundleManager()
            result = manager.import_bundle(
                bundle_path, kraken_db_path,
                nanometa_home=home,
                force=bool(force),
            )
            if force:
                result.setdefault("warnings", []).append(
                    "Import was FORCED past non-fatal problems; review the "
                    "warnings above before trusting this installation."
                )
            return _wrap(result)
        except Exception as e:
            logger.error(f"Import failed: {e}", exc_info=True)
            return _wrap({"success": False, "exception": str(e)})

    @app.callback(
        Output("import-result", "children", allow_duplicate=True),
        Output("app-config", "data", allow_duplicate=True),
        Output("config-version", "data", allow_duplicate=True),
        Input("import-bundle-result-store", "data"),
        prevent_initial_call=True,
    )
    def finalize_import(payload):
        """Main-process finalizer for the background import.

        On a successful import: activates offline mode (re-inits the live
        singletons -- only possible here, not in the worker), makes the
        imported configuration the configuration service's
        (``ConfigService.adopt_import``; every tab follows it), and makes
        the bundle's watchlist the live one (``_adopt_bundle_watchlist``,
        stated below the result). Without the change the running app keeps
        the PRE-import config: the OFFLINE badge stays hidden, the readiness
        checklist evaluates stale paths, the next Start launches the old
        settings, and the bundle's watchlists are invisible until a restart
        (2026-08-27 audit, GUI finding 5). A change the service refuses is
        stated below the import's result.
        """
        from dash import no_update

        if not payload:
            raise PreventUpdate
        refused = remote_refusal()
        if refused:
            return refusal_alert(refused), no_update, no_update
        result = payload.get("result") or {}
        rendered = _render_import_result(result)
        if not result.get("success"):
            return rendered, no_update, no_update
        from nanometa_live.app.app import _init_offline_mode
        _init_offline_mode(True)
        imported_cfg = result.get("imported_config")
        if not imported_cfg:
            return rendered, no_update, no_update
        for adopted in (_adopt_bundle_watchlist(result),
                        _adopt_bundle_mappings(result)):
            if adopted is not None:
                sentence, color = adopted
                rendered = html.Div([rendered, dbc.Alert(
                    sentence, className="mt-2", color=color)])
        from nanometa_live.app.utils.config_follow import config_service, held_for_tab
        service = config_service()
        source = os.path.basename(str(result.get("config_path") or "")) or None
        changed = service.adopt_import(imported_cfg, source)
        if not changed.ok:
            refusal = changed.refusal
            return html.Div([rendered, dbc.Alert(refusal.message, color=refusal.level)]), \
                no_update, no_update
        app_config, held = held_for_tab(service, imported_cfg)
        return rendered, app_config, held

    @app.callback(
        Output("verify-bundle-result", "children"),
        Input("verify-bundle-btn", "n_clicks"),
        State("import-bundle-path", "value"),
        State("import-kraken-db-path", "value"),
        background=True,
        manager=background_callback_manager,
        progress=[Output("verify-bundle-result", "children", allow_duplicate=True)],
        running=[(Output("verify-bundle-btn", "disabled"), True, False)],
        prevent_initial_call=True,
    )
    def verify_bundle_worker(set_progress, n_clicks, bundle_path, kraken_db_path):
        """Dry-run bundle check (no install, no side effects).

        Plain background callback -- verify_bundle mutates nothing
        in-process, so no worker/Store/finalize split is needed. Extracting
        and checksumming a multi-GB bundle takes minutes, hence background.
        """
        if not n_clicks:
            raise PreventUpdate
        if not bundle_path:
            return dbc.Alert("Provide a bundle path first.", color="warning")
        if not Path(bundle_path).exists():
            return dbc.Alert(f"Bundle not found: {bundle_path}",
                             color="danger")
        set_progress((
            dbc.Alert(
                [dbc.Spinner(size="sm", spinner_class_name="me-2"),
                 "Verifying bundle... (extracting and checksumming; a large "
                 "bundle takes a few minutes)"],
                color="info", className="mt-2 py-2",
            ),
        ))
        try:
            from nanometa_live.core.workflow.bundle_manager import BundleManager
            report = BundleManager().verify_bundle(
                bundle_path, kraken_db_path=kraken_db_path or None
            )
            return _render_verify_result(report)
        except Exception as e:
            logger.error(f"Bundle verify failed: {e}", exc_info=True)
            return _render_verify_result({"exception": str(e)})

    register_request_gate(
        app, button="regenerate-mappings-btn", request="regenerate-mappings-request",
        refusal_outputs=[Output("regenerate-mappings-result", "children", allow_duplicate=True)],
        refuse_with=lambda refused: (refusal_alert(refused),),
    )

    @app.callback(
        Output("regenerate-mappings-result", "children"),
        Input("regenerate-mappings-request", "data"),
        State("app-config", "data"),
        State("import-kraken-db-path", "value"),
        State("watchlist-entries-snapshot", "data"),
        background=True,
        manager=background_callback_manager,
        progress=[Output("regenerate-mappings-result", "children")],
        running=[(Output("regenerate-mappings-btn", "disabled"), True, False)],
        prevent_initial_call=True,
    )
    def regenerate_mappings(set_progress, n_clicks, config, import_db, snapshot):
        """Rebuild the taxonomy index + taxid mappings for the local Kraken2
        database after a bundle was imported against a different one.

        Background because kraken2-inspect + mapping generation are
        multi-minute. The imported DB path lives in the import form
        (``import-kraken-db-path``); app-config is not refreshed by import, so
        prefer the form value. The watchlist snapshot is forwarded so mapping
        generation works in this worker where the singleton is empty.
        """
        if not n_clicks:
            raise PreventUpdate
        config = dict(config or {})
        if import_db:
            config["kraken_db"] = import_db
        set_progress((
            dbc.Alert(
                [dbc.Spinner(size="sm", spinner_class_name="me-2"),
                 "Regenerating taxonomy index and mappings for this "
                 "database... (this can take several minutes)"],
                color="info", className="mt-2 py-2",
            ),
        ))
        result = _regenerate_mappings(config, watchlist_entries=snapshot)
        announce_finished("Regenerate mappings")
        return result

    # =========================================================================
    # Import Genomes (manual directory / archive)
    # =========================================================================

    # Genome imports (directory / archive / mapped) all mutate the
    # get_genome_manager singleton's in-memory metadata and copy files, so they
    # run in a background worker that writes a plain-data result to
    # genome-import-result-store; the main-process finalize_genome_import then
    # reloads the singleton (a worker's in-memory additions do not cross the
    # process boundary) and renders the shared four outputs.
    def _genome_import_payload(n_clicks, result):
        return {"_click": n_clicks, "result": result}

    def _genome_import_spinner(label):
        return (dbc.Alert(
            [dbc.Spinner(size="sm", spinner_class_name="me-2"), label],
            color="info", className="mt-3",
        ),)

    register_request_gate(
        app, button="genome-import-dir-btn", request="genome-import-dir-request",
        refusal_outputs=[Output("genome-import-result", "children", allow_duplicate=True)],
        refuse_with=lambda refused: (refusal_alert(refused),),
    )

    @app.callback(
        Output("genome-import-result-store", "data", allow_duplicate=True),
        Input("genome-import-dir-request", "data"),
        State("genome-import-dir-path", "value"),
        State("app-config", "data"),
        background=True,
        manager=background_callback_manager,
        progress=[Output("genome-import-result", "children")],
        running=[(Output("genome-import-dir-btn", "disabled"), True, False)],
        prevent_initial_call=True,
    )
    def import_genomes_from_dir_worker(set_progress, n_clicks, dir_path, config):
        """Scan a directory and import its FASTA files (background)."""
        if not n_clicks:
            raise PreventUpdate
        if not dir_path:
            return _genome_import_payload(n_clicks, {
                "source": "dir",
                "early": {"message": "Please provide a directory path.", "color": "warning"}})
        if not Path(dir_path).is_dir():
            return _genome_import_payload(n_clicks, {
                "source": "dir",
                "early": {"message": f"Directory not found: {dir_path}", "color": "danger"}})
        set_progress(_genome_import_spinner("Importing genomes from directory..."))
        try:
            from nanometa_live.core.utils.genome_manager import get_genome_manager
            cache_dir = config.get("genome_cache_dir") if config else None
            outcome = stage_runs.locked(
                config, "Import genomes",
                lambda: get_genome_manager(
                    cache_dir=cache_dir).import_genomes_from_directory(dir_path),
                _Busy)
            if isinstance(outcome, _Busy):
                return _genome_import_payload(n_clicks, {
                    "source": "dir", "early": outcome.early()})
            imported, unrecognized = outcome
            return _genome_import_payload(n_clicks, {
                "source": "dir", "imported": imported, "unrecognized": unrecognized})
        except Exception as e:
            logger.error(f"Genome import failed: {e}", exc_info=True)
            return _genome_import_payload(n_clicks, {"source": "dir", "error": str(e)})

    register_request_gate(
        app, button="genome-import-archive-btn", request="genome-import-archive-request",
        refusal_outputs=[Output("genome-import-result", "children", allow_duplicate=True)],
        refuse_with=lambda refused: (refusal_alert(refused),),
    )

    @app.callback(
        Output("genome-import-result-store", "data", allow_duplicate=True),
        Input("genome-import-archive-request", "data"),
        State("genome-import-archive-path", "value"),
        State("app-config", "data"),
        background=True,
        manager=background_callback_manager,
        progress=[Output("genome-import-result", "children")],
        running=[(Output("genome-import-archive-btn", "disabled"), True, False)],
        prevent_initial_call=True,
    )
    def import_genomes_from_archive_worker(set_progress, n_clicks, archive_path, config):
        """Extract an archive and import its FASTA files (background)."""
        if not n_clicks:
            raise PreventUpdate
        if not archive_path:
            return _genome_import_payload(n_clicks, {
                "source": "archive",
                "early": {"message": "Please provide an archive path.", "color": "warning"}})
        if not Path(archive_path).exists():
            return _genome_import_payload(n_clicks, {
                "source": "archive",
                "early": {"message": f"Archive not found: {archive_path}", "color": "danger"}})
        set_progress(_genome_import_spinner("Extracting and importing genomes from archive..."))
        try:
            from nanometa_live.core.utils.genome_manager import get_genome_manager
            cache_dir = config.get("genome_cache_dir") if config else None
            outcome = stage_runs.locked(
                config, "Import genomes",
                lambda: get_genome_manager(
                    cache_dir=cache_dir).import_genomes_from_archive(archive_path),
                _Busy)
            if isinstance(outcome, _Busy):
                return _genome_import_payload(n_clicks, {
                    "source": "archive", "early": outcome.early()})
            imported, unrecognized = outcome
            return _genome_import_payload(n_clicks, {
                "source": "archive", "imported": imported, "unrecognized": unrecognized})
        except Exception as e:
            logger.error(f"Genome archive import failed: {e}", exc_info=True)
            return _genome_import_payload(n_clicks, {"source": "archive", "error": str(e)})

    register_request_gate(
        app, button="genome-import-mapped-btn", request="genome-import-mapped-request",
        refusal_outputs=[Output("genome-import-result", "children", allow_duplicate=True)],
        refuse_with=lambda refused: (refusal_alert(refused),),
    )

    @app.callback(
        Output("genome-import-result-store", "data", allow_duplicate=True),
        Input("genome-import-mapped-request", "data"),
        State("genome-import-unrecognized", "data"),
        State({"type": "genome-taxid-input", "index": ALL}, "value"),
        State({"type": "genome-taxid-input", "index": ALL}, "id"),
        State("app-config", "data"),
        background=True,
        manager=background_callback_manager,
        progress=[Output("genome-import-result", "children")],
        running=[(Output("genome-import-mapped-btn", "disabled"), True, False)],
        prevent_initial_call=True,
    )
    def import_mapped_genomes_worker(set_progress, n_clicks, unrecognized,
                                     taxid_values, taxid_ids, config):
        """Import unrecognized files with operator-supplied taxids (background)."""
        if not n_clicks or not unrecognized:
            raise PreventUpdate
        set_progress(_genome_import_spinner("Importing mapped genomes..."))
        try:
            from nanometa_live.core.utils.genome_manager import get_genome_manager
            cache_dir = config.get("genome_cache_dir") if config else None
            mgr = get_genome_manager(cache_dir=cache_dir)
            outcome = stage_runs.locked(
                config, "Import genomes",
                lambda: _import_mapped(mgr, unrecognized, taxid_values), _Busy)
            if isinstance(outcome, _Busy):
                return _genome_import_payload(n_clicks, {
                    "source": "mapped", "early": outcome.early()})
            imported, skipped = outcome
            return _genome_import_payload(n_clicks, {
                "source": "mapped", "imported": imported, "skipped": skipped})
        except Exception as e:
            logger.error(f"Mapped genome import failed: {e}", exc_info=True)
            return _genome_import_payload(n_clicks, {"source": "mapped", "error": str(e)})

    @app.callback(
        Output("genome-import-result", "children", allow_duplicate=True),
        Output("genome-import-unrecognized", "data", allow_duplicate=True),
        Output("genome-import-mapping-area", "style", allow_duplicate=True),
        Output("genome-import-mapping-table", "children", allow_duplicate=True),
        Output("genome-download-complete", "data", allow_duplicate=True),
        Input("genome-import-result-store", "data"),
        State("app-config", "data"),
        prevent_initial_call=True,
    )
    def finalize_genome_import(payload, config):
        """Main-process finalizer for the background genome imports.

        Reloads the genome-manager singleton so the running app sees the newly
        imported genomes -- the worker's in-memory additions live in a separate
        process and never reach here otherwise -- then renders the shared four
        outputs from the worker's result.

        Reloading fixes the singleton's in-memory data, but the genome list and
        stat tiles are painted by a SEPARATE callback (update_genome_stats) that
        only fires on Refresh / genome-download-complete / tab-switch -- none of
        which an import triggers. So after a successful import we also bump
        genome-download-complete (AFTER the reload, so no race) to force that
        re-render; on early-error / nothing-imported / reload-failure it stays
        no_update so a stale list is never re-rendered.
        """
        if not payload:
            raise PreventUpdate
        result = payload.get("result") or {}
        refresh = no_update
        if result.get("imported"):
            try:
                from nanometa_live.core.utils.genome_manager import get_genome_manager
                cache_dir = config.get("genome_cache_dir") if config else None
                get_genome_manager(cache_dir=cache_dir).reload_metadata()
                refresh = payload.get("_click")
            except Exception as e:
                logger.debug(f"genome-manager reload after import skipped: {e}")
        return (*_render_genome_import_result(result), refresh)
    # =========================================================================
    # Rescan DB / Taxid Mapping (moved from watchlist_tab.py)
    # =========================================================================

    @app.callback(
        Output("watchlist-entries-snapshot", "data"),
        Input("watchlist-table-refresh", "data"),
        Input("watchlist-tab-state", "data"),
        State("app-config", "data"),
        prevent_initial_call=False,
    )
    def hydrate_watchlist_entries_snapshot(_refresh, _tab_state, config):
        """Mirror the current watchlist entries into a Store.

        Runs in the main process so the WatchlistManager singleton is
        populated. The rescan callback reads this snapshot via State,
        which lets it run in a background worker process where the
        manager singleton is empty.

        Listens to BOTH change signals on purpose. ``watchlist-tab-state`` is
        what the mutating callbacks bump -- upload, add-custom-species, and
        the edit modal all write it and none of them write
        ``watchlist-table-refresh``. Hydrating only on the latter meant an
        uploaded watchlist never reached the background workers, so the
        readiness checker, rescan and bundle export all saw the pre-upload
        set.

        Listening here rather than adding a fourth Output to each mutator is
        deliberate: an every-mutator-must-remember contract is exactly what
        failed, and it would fail again the next time someone adds a way to
        change the watchlist.
        """
        from nanometa_live.core.watchlist.snapshot import (
            watchlist_entries_snapshot,
        )

        return watchlist_entries_snapshot(config)

    register_request_gate(
        app, button="taxmap-rescan-btn", request="taxmap-rescan-request",
        refusal_outputs=[Output("taxmap-rescan-status", "children", allow_duplicate=True)],
        refuse_with=lambda refused: (f"{refused[0]}: {refused[1]}",),
    )

    @app.callback(
        Output("taxmap-collection", "data", allow_duplicate=True),
        Output("taxmap-database-info", "data", allow_duplicate=True),
        Output("taxmap-rescan-complete", "data", allow_duplicate=True),
        Output("watchlist-table-refresh", "data", allow_duplicate=True),
        Output("taxmap-rescan-status", "children"),
        Output("taxmap-rescan-progress-container", "style"),
        Output("taxmap-rescan-progress", "value"),
        Output("taxmap-rescan-progress-label", "children"),
        Input("taxmap-rescan-request", "data"),
        State("app-config", "data"),
        State("watchlist-table-refresh", "data"),
        State("watchlist-entries-snapshot", "data"),
        prevent_initial_call=True,
        background=True,
        manager=background_callback_manager,
        # Stage-level set_progress: the running= clause revealed a progress
        # bar that sat at 0% for the whole 5-30 s scan (round-2 audit).
        progress=[
            Output("taxmap-rescan-progress", "value", allow_duplicate=True),
            Output("taxmap-rescan-progress-label", "children",
                   allow_duplicate=True),
        ],
        running=[
            (Output("taxmap-rescan-btn", "disabled"), True, False),
            (Output("taxmap-rescan-progress-container", "style", allow_duplicate=True),
             {"display": "block"}, {"display": "none"}),
        ],
        cancel=[Input("taxmap-rescan-cancel-request", "data")],
    )
    def run_rescan(set_progress, n_clicks, config, current_refresh, watchlist_entries_snapshot):
        """Scan Database: the stages "Build taxonomy index" and "Generate
        taxid mappings" run again (D1), under the installation's lock, in a
        background worker so the rest of the UI stays usable (5-30 s).

        Mapping generation keeps operator-verified and operator-declared
        mappings of the same database (the mapper's preserve_manual default;
        2026-08-17 reaudit, G8). The Stores, the database information and the
        coverage statement are then built from the files the stages wrote.
        """
        hide_progress = {"display": "none"}
        if not n_clicks:
            raise PreventUpdate
        kraken_db = config.get("kraken_db", "") if config else ""
        if not kraken_db:
            return (no_update, no_update, no_update, no_update,
                    SCAN_NEEDS_DATABASE, hide_progress, 0, "")

        def progress(p):
            # Two stages: the index is the first half, the mappings the second.
            half = 0 if p.stage == PrepStage.BUILD_INDEX else 50
            set_progress((int(half + p.stage_progress / 2),
                          f"{p.stage_label}: {p.stage_detail}"))

        set_progress((5, "Loading the Kraken2 database index..."))
        run = stage_runs.run_stages(
            config, (PrepStage.BUILD_INDEX, PrepStage.GENERATE_MAPPINGS),
            what="Scan Database",
            watchlist_entries=list(watchlist_entries_snapshot or []),
            progress_callback=progress)

        def unchanged(status):
            return (no_update, no_update, no_update, no_update, status,
                    hide_progress, 0, "")

        if run.busy or any(r.level in ("failed", "cancelled")
                           for r in run.records):
            return unchanged(stage_alert(run, className="mt-2 py-2 mb-0"))
        announce_finished("Scan Database")
        set_progress((90, "Saving mappings..."))
        try:
            outputs = stage_runs.scan_outputs(kraken_db, current_refresh)
        except Exception as e:  # noqa: BLE001 -- stated on the card
            logger.error("Rescan failed: %s", e, exc_info=True)
            return unchanged(f"Error: {type(e).__name__} (see the log)")
        if outputs is None:
            return unchanged(SCAN_LOAD_FAILED)
        if run.colour != "success":
            # A warning record (no watchlist entries) is stated with the
            # scan's own summary.
            status = html.Div([stage_alert(run, className="mt-2 py-2 mb-0"),
                               outputs[4]])
            outputs = outputs[:4] + (status,) + outputs[5:]
        return outputs

    # --- Taxid mapping status info display ---
    @app.callback(
        Output("taxmap-current-db-type", "children"),
        Output("taxmap-current-mapping-count", "children"),
        Output("taxmap-last-scan-time", "children"),
        Output("taxmap-coverage-warnings", "children"),
        Input("taxmap-rescan-complete", "data"),
        Input("taxmap-database-info", "data"),
        State("taxmap-collection", "data"),
    )
    def update_taxmap_status_info(rescan_time, db_info, collection):
        """Update the inline status display after rescan or on page load."""
        # Detected taxonomy profile, with its evidence.
        if db_info and db_info.get("type"):
            db_type_text = f"Database taxonomy: {db_info['type']}"
            if db_info.get("overridden"):
                db_type_text += " (operator override)"
            elif db_info.get("detected_by"):
                db_type_text += f" -- {db_info['detected_by']}"
        else:
            db_type_text = "No database scanned"

        # Mapping count (with unmapped info)
        if collection and isinstance(collection.get("mappings"), dict):
            mappings = collection["mappings"]
            total = len(mappings)
            unmapped = sum(
                1 for m in mappings.values()
                if isinstance(m, dict) and m.get("confidence") == "unmapped"
            )
            mapped = total - unmapped
            if unmapped > 0:
                count_text = f"{mapped}/{total} mapped ({unmapped} not in database)"
            else:
                count_text = f"{mapped} species mapped"
        else:
            count_text = "0 species mapped"

        # Last scan time
        if rescan_time:
            try:
                dt = datetime.fromisoformat(rescan_time)
                scan_text = f"Last scan: {dt.strftime('%Y-%m-%d %H:%M:%S')}"
            except (ValueError, TypeError):
                scan_text = f"Last scan: {rescan_time}"
        else:
            scan_text = "Last scan: Never"

        # Coverage warnings: name what the database CANNOT express so an
        # ALL CLEAR is read correctly (an absent entry yields no result,
        # not a negative one).
        coverage = (db_info or {}).get("coverage") or {}
        warn_lines = []
        for label, key, css in (
            ("Not in this database", "absent", "text-danger"),
            ("Genus-level only", "genus_only", "text-warning"),
        ):
            names = coverage.get(key) or []
            if names:
                shown = ", ".join(str(n) for n in names[:6])
                if len(names) > 6:
                    shown += f", and {len(names) - 6} more"
                warn_lines.append(html.Div(
                    [html.I(className="bi bi-exclamation-triangle me-2"),
                     html.Span(f"{label}: {shown}", className="small")],
                    className=css,
                ))
        ambiguous = coverage.get("ambiguous") or {}
        if ambiguous:
            pairs = [
                f"{node}: {', '.join(str(x) for x in entries)}"
                for node, entries in list(ambiguous.items())[:3]
            ]
            warn_lines.append(html.Div(
                [html.I(className="bi bi-shuffle me-2"),
                 html.Span(
                     "Shared database nodes (reported as 'X or Y'): "
                     + "; ".join(pairs),
                     className="small")],
                className="text-warning",
            ))
        coverage_div = html.Div(warn_lines) if warn_lines else ""

        return db_type_text, count_text, scan_text, coverage_div

    # --- Taxonomy profile override editor (G6) ---

    @app.callback(
        Output("taxmap-override-taxids", "value"),
        Output("taxmap-override-nomenclature", "value"),
        Input("taxmap-database-info", "data"),
        prevent_initial_call=True,
    )
    def seed_override_controls(db_info):
        """Seed the override selects from the live profile so the editor
        opens on the current values instead of stale defaults."""
        if not db_info:
            raise PreventUpdate
        return (
            "true" if db_info.get("taxids_are_ncbi") else "false",
            db_info.get("nomenclature") or "unknown",
        )

    @app.callback(
        Output("taxmap-override-status", "children"),
        Output("taxmap-database-info", "data", allow_duplicate=True),
        Input("taxmap-override-save", "n_clicks"),
        Input("taxmap-override-clear", "n_clicks"),
        State("taxmap-override-taxids", "value"),
        State("taxmap-override-nomenclature", "value"),
        State("app-config", "data"),
        State("taxmap-database-info", "data"),
        prevent_initial_call=True,
    )
    def handle_profile_override(save_clicks, clear_clicks, taxids_value,
                                nomenclature_value, config, db_info):
        """Write or remove the operator profile override, then refresh every
        live consumer so detection sees the new profile without a restart.

        A REGULAR callback on purpose: the singleton updates must land in
        the main app process (a background worker's singletons die with the
        worker -- see CLAUDE.md on DiskcacheManager isolation).
        """
        from nanometa_live.core.taxonomy.database_profile import (
            DatabaseProfile, Nomenclature, apply_override, clear_override,
            save_override,
        )
        from nanometa_live.core.taxonomy.taxid_mapping import get_database_hash
        from nanometa_live.core.utils.paths import get_mappings_dir_from_env

        if not ctx.triggered_id:
            raise PreventUpdate

        refused = remote_refusal()
        if refused:
            return f"{refused[0]}: {refused[1]}", no_update

        kraken_db = (config or {}).get("kraken_db", "")
        # Guard the empty path explicitly: Path("") is ".", which exists, so
        # get_database_hash("") silently hashes the working directory.
        db_hash = get_database_hash(kraken_db) if kraken_db else ""
        if not db_hash:
            return ("Set a Kraken2 database path in Configuration first.",
                    no_update)
        mappings_dir = Path(get_mappings_dir_from_env())

        if ctx.triggered_id == "taxmap-override-save":
            try:
                nomenclature = Nomenclature(nomenclature_value or "unknown")
            except ValueError:
                nomenclature = Nomenclature.UNKNOWN
            save_override(db_hash, mappings_dir, DatabaseProfile(
                taxids_are_ncbi=(taxids_value == "true"),
                nomenclature=nomenclature,
            ))
        else:
            clear_override(db_hash, mappings_dir)

        new_profile = _refresh_live_profile(kraken_db, db_hash, mappings_dir)

        if ctx.triggered_id == "taxmap-override-save":
            status = f"Override applied: {new_profile.display_label}."
        else:
            status = (f"Override cleared -- detection says: "
                      f"{new_profile.display_label}.")

        # Preserve stats/coverage from the previous store value; this writer
        # cannot recompute them and blanking them would erase the G10 panel.
        from nanometa_live.core.taxonomy.db_info import build_db_info
        prior = db_info or {}
        new_db_info = build_db_info(
            new_profile,
            db_hash=db_hash,
            path=kraken_db,
            stats=prior.get("stats"),
            coverage=prior.get("coverage"),
        )
        return status, new_db_info

    # =========================================================================
    # Genome Downloads (moved from watchlist_tab.py)
    # =========================================================================

    @app.callback(
        [
            Output("genome-stat-downloaded", "children"),
            Output("genome-stat-missing", "children"),
            Output("genome-stat-blast", "children"),
            Output("genome-stat-size", "children"),
            Output("genome-missing-list", "children"),
            Output("genome-downloaded-list", "children"),
            Output("genome-status-data", "data"),
        ],
        [
            Input("genome-refresh-btn", "n_clicks"),
            Input("genome-download-complete", "data"),
            Input("tabs", "active_tab"),
            # A scan, a mapping reload and a database switch write these
            # two (the scan's worker and the polling tick's mapping load),
            # so the counts follow them (F14); neither moves on an idle
            # tick.
            Input("taxmap-rescan-complete", "data"),
            Input("taxmap-database-info", "data"),
        ],
        State("app-config", "data"),
        prevent_initial_call=False,
    )
    def update_genome_stats(
        refresh_clicks: int,
        download_complete: Any,
        active_tab: str,
        rescan_complete: Any,
        database_info: Any,
        config: Dict,
    ) -> Tuple:
        """Update genome download statistics and list: the switched-on
        watchlist's genomes, each named by its genome taxid (F4, F5),
        counted as the Preparation view counts them."""
        # The tabs Input exists so the stats populate when the operator
        # first opens this tab -- but it fires on EVERY tab switch, and the
        # loop below stats every enabled entry (~500 syscalls at 129
        # entries) and renders one item per missing genome. Skip when the
        # switch went somewhere else; the refresh button and download
        # completion still recompute unconditionally.
        if ctx.triggered_id == "tabs" and active_tab != "watchlist-tab":
            raise PreventUpdate

        from nanometa_live.core.utils.genome_manager import get_genome_manager
        from nanometa_live.core.watchlist.watchlist_manager import get_watchlist_manager
        from nanometa_live.app.layouts.watchlist_layout import (
            create_missing_genome_item,
            create_genome_item,
        )

        manager = get_watchlist_manager()

        cache_dir = None
        if config:
            cache_dir = config.get("genome_cache_dir")
        genome_mgr = get_genome_manager(cache_dir=cache_dir)

        ensure_manager_loaded(config)

        entries = manager.get_entries_with_toggle_state()

        count = genome_counts.count_genomes(entries, genome_mgr)
        downloaded = len(count.present)
        missing = len(count.missing)
        with_blast = count.with_blast
        missing_entries = [entry for _taxid, entry in count.missing]
        downloaded_taxids = count.present_taxids

        if missing_entries:
            missing_list = _missing_genome_items(missing_entries)
        else:
            missing_list = [
                html.P("All genomes downloaded.", className="text-muted fst-italic")
            ]

        # Show only genomes for enabled entries
        all_genomes = [
            g for g in genome_mgr.get_all_genomes()
            if g.taxid in downloaded_taxids
        ]
        if all_genomes:
            genome_list = [
                create_genome_item(g.to_dict())
                for g in all_genomes
            ]
        else:
            genome_list = [
                html.P("No genomes downloaded yet.", className="text-muted fst-italic")
            ]

        # Store missing entries for background download callback
        # Carry BOTH identifiers through to the download worker: it fetches
        # by the NCBI taxid (the only kind NCBI can answer) and caches under
        # the database taxid (the only one consumers look up). Passing the
        # entry taxid alone made Bioshield genome downloads impossible --
        # unresolvable id, and a success would have landed under a filename
        # nothing reads (2026-08-19).
        missing_data = [
            {
                "taxid": e.get("taxid", 0),
                "db_taxid": e.get("db_taxid"),
                "taxid_ncbi": e.get("taxid_ncbi"),
                "name": e.get("name", ""),
            }
            for e in missing_entries
        ]

        return (
            str(downloaded),
            str(missing),
            str(with_blast),
            genome_counts.size_text(count.size_bytes),
            missing_list,
            genome_list,
            missing_data,
        )

    register_request_gate(
        app, button="genome-download-all-btn", request="genome-download-all-request",
        refusal_outputs=[Output("toast-message", "data", allow_duplicate=True)],
        refuse_with=lambda refused: (toast_message(*refused),),
    )

    @app.callback(
        output=[
            Output("genome-download-complete", "data", allow_duplicate=True),
        ],
        inputs=[
            Input("genome-download-all-request", "data"),
        ],
        state=[
            State("app-config", "data"),
            # The stage reads the watchlist from this snapshot; the worker's
            # WatchlistManager singleton is empty.
            State("watchlist-entries-snapshot", "data"),
        ],
        background=True,
        manager=background_callback_manager,
        running=[
            (Output("genome-download-modal", "is_open"), True, True),
            (Output("genome-download-all-btn", "disabled"), True, False),
            (Output("genome-download-cancel-btn", "style"), {"display": "inline-block"}, {"display": "none"}),
            (Output("genome-download-close-btn", "style"), {"display": "none"}, {"display": "inline-block"}),
        ],
        cancel=[Input("genome-download-cancel-request", "data")],
        progress=[
            Output("genome-download-progress-bar", "value"),
            Output("genome-download-progress-text", "children"),
            Output("genome-download-progress-detail", "children"),
            Output("genome-download-log", "children"),
            Output("genome-download-status-badge", "children"),
        ],
        prevent_initial_call=True,
    )
    def download_missing_genomes(
        set_progress,
        download_clicks: int,
        config: Dict,
        watchlist_snapshot: Optional[List[Dict]],
    ) -> Tuple:
        """Download Missing: the stage "Download reference genomes" (D1),
        then "Build BLAST databases" for what it fetched (as the card always
        did), under the installation's lock.

        The stage fetches only the genomes of the switched-on watchlist that
        are absent, three at a time, and never a present one; in offline mode
        it fetches nothing and states what the bundle lacks. The dialog
        shows the records: a fetch or build that failed is never Complete.
        """
        if not download_clicks:
            raise PreventUpdate
        offline = bool((config or {}).get("offline_mode"))
        set_progress((0, "Scanning for missing genomes...",
                      "Checking watchlist entries", [], []))
        stages = ((PrepStage.DOWNLOAD_GENOMES,) if offline else
                  (PrepStage.DOWNLOAD_GENOMES, PrepStage.BUILD_BLAST_DBS))
        run = stage_runs.run_stages(
            config, stages, what="Download Missing",
            watchlist_entries=watchlist_snapshot,
            progress_callback=lambda p: set_progress(
                stage_runs.dialog_progress(p)))
        set_progress(stage_runs.dialog_outcome(run, offline=offline))
        if not run.busy:
            announce_finished("Download Missing")
        return [datetime.now().isoformat()]

    @app.callback(
        Output("genome-download-modal", "is_open", allow_duplicate=True),
        Input("genome-download-close-btn", "n_clicks"),
        prevent_initial_call=True,
    )
    def close_genome_download_modal(n_clicks):
        if n_clicks:
            return False
        raise PreventUpdate

    @app.callback(
        Output("genome-download-complete", "data", allow_duplicate=True),
        Output("toast-message", "data", allow_duplicate=True),
        Input({"type": "genome-delete-btn", "index": ALL}, "n_clicks"),
        State({"type": "genome-delete-btn", "index": ALL}, "id"),
        State("app-config", "data"),
        State("backend-status", "data"),
        prevent_initial_call=True,
    )
    def delete_genome(
        delete_clicks: List[int],
        delete_ids: List[Dict],
        config: Optional[Dict] = None,
        backend_status: Optional[Dict] = None,
    ) -> Any:
        """Handle genome deletion; refused during an analysis (D13)."""

        if not ctx.triggered_id:
            raise PreventUpdate

        # Check that a button was actually clicked
        trigger_value = ctx.triggered[0].get("value")
        if not trigger_value or not isinstance(trigger_value, int) or trigger_value < 1:
            raise PreventUpdate

        # ctx.triggered_id is the dict ID for pattern-matching callbacks
        taxid = ctx.triggered_id.get("index") if isinstance(ctx.triggered_id, dict) else None
        if not taxid:
            raise PreventUpdate

        refused = remote_refusal()
        if refused:
            return no_update, toast_message(*refused)
        during_run = _delete_refused(backend_status)
        if during_run:
            return no_update, during_run

        def delete():
            from nanometa_live.core.utils.genome_manager import get_genome_manager
            get_genome_manager().delete_genome(taxid)
            logger.info(f"Deleted genome for taxid {taxid}")
            return datetime.now().isoformat(), no_update

        # Deletes take the installation's preparation lock (D3).
        return stage_runs.locked(
            config, "Delete genome", delete,
            lambda sentence: (no_update, _busy_toast(sentence)))

    # -----------------------------------------------------------------
    # Remove All Genomes (confirmation modal + action)
    # -----------------------------------------------------------------

    @app.callback(
        [
            Output("genome-remove-all-modal", "is_open"),
            Output("genome-remove-all-count", "children"),
        ],
        Input("genome-remove-all-btn", "n_clicks"),
        State("app-config", "data"),
        prevent_initial_call=True,
    )
    def open_remove_all_modal(n_clicks, config=None):
        """The confirmation states what Remove All deletes (F6): every genome
        in the cache, with those of no switched-on organism named. It counts
        the manager the delete uses, without a scan."""
        if not n_clicks:
            raise PreventUpdate
        from nanometa_live.core.utils.genome_manager import get_genome_manager
        genome_mgr = get_genome_manager()
        view = delete_all_view(watchlist_entries_snapshot(config),
                               genome_counts.cached_metadata(genome_mgr))
        return True, view.sentence

    @app.callback(
        [
            Output("genome-remove-all-modal", "is_open", allow_duplicate=True),
            Output("genome-download-complete", "data", allow_duplicate=True),
            Output("toast-message", "data", allow_duplicate=True),
        ],
        [
            Input("genome-remove-all-confirm-btn", "n_clicks"),
            Input("genome-remove-all-cancel-btn", "n_clicks"),
        ],
        State("app-config", "data"),
        State("backend-status", "data"),
        prevent_initial_call=True,
    )
    def handle_remove_all(confirm_clicks, cancel_clicks, config=None,
                          backend_status=None):
        if not ctx.triggered_id:
            raise PreventUpdate
        if ctx.triggered_id == "genome-remove-all-cancel-btn":
            return False, no_update, no_update
        refused = remote_refusal()
        if refused:
            return False, no_update, toast_message(*refused)
        during_run = _delete_refused(backend_status)
        if during_run:
            return False, no_update, during_run

        def delete_all():
            from nanometa_live.core.utils.genome_manager import get_genome_manager
            deleted = get_genome_manager().delete_all_genomes()
            logger.info(f"Removed all genomes ({deleted} deleted)")
            return False, datetime.now().isoformat(), no_update

        # Deletes take the installation's preparation lock (D3).
        return stage_runs.locked(
            config, "Remove All genomes", delete_all,
            lambda sentence: (False, no_update, _busy_toast(sentence)))

    def _single_download_request(_n_clicks):
        """The request of a real click on a row's Download button: its
        taxid; None for a row added to the list (Dash fires an ALL input
        for added components with their current clicks)."""
        trigger_value = ctx.triggered[0].get("value") if ctx.triggered else None
        if not trigger_value or not isinstance(trigger_value, int) or trigger_value < 1:
            return None
        taxid = (ctx.triggered_id.get("index")
                 if isinstance(ctx.triggered_id, dict) else None)
        if not taxid:
            return None
        return {"taxid": taxid, "n": trigger_value}

    # The per-row buttons cannot be disabled (an ALL running output crashes
    # the renderer), so the gate ignores a click while the note says a
    # download runs.
    register_request_gate(
        app, button={"type": "genome-download-single-btn", "index": ALL},
        request="genome-download-single-request",
        refusal_outputs=[Output("toast-message", "data", allow_duplicate=True)],
        refuse_with=lambda refused: (toast_message(*refused),),
        disable=False, busy=State("genome-single-download-note", "children"),
        accept=_single_download_request,
    )

    @app.callback(
        Output("genome-download-complete", "data", allow_duplicate=True),
        Input("genome-download-single-request", "data"),
        [
            State("watchlist-entries-snapshot", "data"),
            State("app-config", "data"),
        ],
        prevent_initial_call=True,
        background=True,
        manager=background_callback_manager,
        # A pattern-matching (ALL) running output is not reliably supported
        # and crashes the dash-renderer, so the per-row button cannot be
        # disabled -- the static note above the list is the feedback.
        running=[(
            Output("genome-single-download-note", "children"),
            dbc.Alert([
                dbc.Spinner(size="sm", spinner_class_name="me-2"),
                "Downloading the selected genome...",
            ], color="info", className="py-2 mb-2"),
            [],
        )],
    )
    def download_single_genome(
        request: Optional[Dict],
        watchlist_entries_snapshot: Optional[List[Dict]],
        config: Dict,
    ) -> Any:
        """Handle individual genome download from missing list.

        Runs in a DiskcacheManager worker so the NCBI Datasets download and
        makeblastdb build (which can take minutes for large bacterial
        genomes) do not freeze the UI. The species name is read from the
        ``watchlist-entries-snapshot`` store hydrated by the main process --
        the WatchlistManager singleton is empty in this worker. The genome
        and BLAST DB are written to the on-disk cache, so the main process
        picks them up via the genome-download-complete refresh. It starts
        from the request the main-process gate writes for a real click
        (``{"taxid", "n"}``)."""

        taxid = (request or {}).get("taxid") if isinstance(request, dict) else None
        if not taxid:
            raise PreventUpdate

        if taxid:
            from nanometa_live.core.utils.genome_manager import get_genome_manager

            # Resolve the species name from the snapshot rather than the
            # singleton (empty in this background worker).
            species_name = "Unknown"
            for entry in (watchlist_entries_snapshot or []):
                if str(entry.get("taxid")) == str(taxid):
                    species_name = entry.get("name", "Unknown")
                    break

            cache_dir = None
            if config:
                cache_dir = config.get("genome_cache_dir")
            genome_mgr = get_genome_manager(cache_dir=cache_dir)
            logger.info(f"Downloading genome for {species_name} (taxid: {taxid})")

            def fetch():
                path = genome_mgr.download_genome(taxid, species_name)
                if path:
                    genome_mgr.build_blast_db(taxid)
                    logger.info(f"Downloaded genome for taxid {taxid} to {path}")
                else:
                    logger.warning(f"Failed to download genome for taxid {taxid}")
                return datetime.now().isoformat()

            def refused(sentence):
                _set_busy_toast(sentence)
                raise PreventUpdate

            # Not a stage: it takes the lock and writes no record.
            return stage_runs.locked(config, "Download one genome", fetch,
                                     refused)

        raise PreventUpdate

    # =========================================================================
    # BLAST Database Building (moved from watchlist_tab.py)
    # =========================================================================

    register_request_gate(
        app, button="genome-build-blast-btn", request="blast-build-request",
        refusal_outputs=[Output("toast-message", "data", allow_duplicate=True)],
        refuse_with=lambda refused: (toast_message(*refused),),
    )

    @app.callback(
        output=[
            Output("blast-build-complete", "data", allow_duplicate=True),
        ],
        inputs=[
            Input("blast-build-request", "data"),
        ],
        state=[
            State("app-config", "data"),
            State("watchlist-entries-snapshot", "data"),
        ],
        background=True,
        manager=background_callback_manager,
        running=[
            (Output("blast-build-modal", "is_open"), True, True),
            (Output("genome-build-blast-btn", "disabled"), True, False),
            (Output("blast-build-cancel-btn", "style"), {"display": "inline-block"}, {"display": "none"}),
            (Output("blast-build-close-btn", "style"), {"display": "none"}, {"display": "inline-block"}),
        ],
        cancel=[Input("blast-build-cancel-request", "data")],
        progress=[
            Output("blast-build-progress-bar", "value"),
            Output("blast-build-progress-text", "children"),
            Output("blast-build-progress-detail", "children"),
            Output("blast-build-log", "children"),
            Output("blast-build-status-badge", "children"),
        ],
        prevent_initial_call=True,
    )
    def build_missing_blast_dbs(
        set_progress,
        n_clicks: int,
        config: Dict,
        watchlist_snapshot: Optional[List[Dict]] = None,
    ) -> Any:
        """Build Search Index: the stage "Build BLAST databases" (D1) under
        the installation's lock. It builds only the missing databases of the
        switched-on watchlist's genomes and retries failed ones; a complete
        one is never rebuilt."""
        if not n_clicks:
            raise PreventUpdate
        import shutil

        if not shutil.which("makeblastdb"):
            set_progress((
                100, "Error: makeblastdb not found",
                "Install BLAST+ toolkit to build databases",
                stage_runs.log_lines(
                    ["makeblastdb not found in PATH. Install BLAST+ toolkit."],
                    "error"),
                dbc.Badge("Error", color="danger", className="me-2"),
            ))
            return [datetime.now().isoformat()]

        set_progress((0, "Scanning for missing BLAST databases...",
                      "Checking downloaded genomes", [], []))
        run = stage_runs.run_stages(
            config, (PrepStage.BUILD_BLAST_DBS,), what="Build Search Index",
            watchlist_entries=watchlist_snapshot,
            progress_callback=lambda p: set_progress(
                stage_runs.dialog_progress(p)))
        set_progress(stage_runs.blast_dialog_outcome(run))
        if not run.busy:
            announce_finished("Build Search Index")
        return [datetime.now().isoformat()]

    @app.callback(
        Output("blast-build-modal", "is_open", allow_duplicate=True),
        Input("blast-build-close-btn", "n_clicks"),
        prevent_initial_call=True,
    )
    def close_blast_build_modal(n_clicks):
        if n_clicks:
            return False
        raise PreventUpdate

    @app.callback(
        Output("genome-download-complete", "data", allow_duplicate=True),
        Input("blast-build-complete", "data"),
        prevent_initial_call=True,
    )
    def trigger_refresh_on_blast_complete(blast_complete):
        if blast_complete:
            return datetime.now().isoformat()
        raise PreventUpdate

    @app.callback(
        Output("genome-dependency-status", "children"),
        Input("tabs", "active_tab"),
        prevent_initial_call=False,
    )
    def check_genome_dependencies(active_tab):
        """Check if NCBI datasets CLI and BLAST+ toolkit are installed."""
        import shutil

        has_datasets = shutil.which("datasets") is not None
        has_makeblastdb = shutil.which("makeblastdb") is not None

        status_items = []

        if has_datasets:
            datasets_path = shutil.which("datasets")
            status_items.append(
                html.Div([
                    html.I(className="bi bi-check-circle-fill text-success me-2"),
                    html.Span("NCBI datasets CLI: "),
                    html.Code("datasets", className="text-success"),
                    html.Small(f" ({datasets_path})", className="text-muted ms-1"),
                ])
            )
        else:
            status_items.append(
                html.Div([
                    html.I(className="bi bi-x-circle-fill text-danger me-2"),
                    html.Span("NCBI datasets CLI: "),
                    html.Strong("NOT FOUND", className="text-danger"),
                    html.Small(
                        " - Install from https://www.ncbi.nlm.nih.gov/datasets/docs/v2/download-and-install/",
                        className="text-muted ms-1",
                    ),
                ])
            )

        if has_makeblastdb:
            makeblastdb_path = shutil.which("makeblastdb")
            status_items.append(
                html.Div([
                    html.I(className="bi bi-check-circle-fill text-success me-2"),
                    html.Span("BLAST+ toolkit: "),
                    html.Code("makeblastdb", className="text-success"),
                    html.Small(f" ({makeblastdb_path})", className="text-muted ms-1"),
                ])
            )
        else:
            status_items.append(
                html.Div([
                    html.I(className="bi bi-exclamation-triangle-fill text-warning me-2"),
                    html.Span("BLAST+ toolkit: "),
                    html.Strong("Not found", className="text-warning"),
                    html.Small(
                        " (optional - pipeline uses containerized version)",
                        className="text-muted ms-1",
                    ),
                ])
            )

        return html.Div(status_items)

    register_request_gate(
        app, button="test-genome-download-btn", request="test-genome-download-request",
        refusal_outputs=[Output("genome-test-result", "children", allow_duplicate=True)],
        refuse_with=lambda refused: (refusal_alert(refused),),
    )

    @app.callback(
        Output("genome-test-result", "children"),
        Input("test-genome-download-request", "data"),
        State("app-config", "data"),
        background=True,
        manager=background_callback_manager,
        # NCBI `datasets` download (network + subprocess) -- runs in a worker so
        # it does not block the request thread. The genome lands on disk and the
        # callback only reports a path, so there is no in-process side effect to
        # bring back to the main process; a plain background callback suffices.
        progress=[Output("genome-test-result", "children")],
        running=[(Output("test-genome-download-btn", "disabled"), True, False)],
        prevent_initial_call=True,
    )
    def test_genome_download(set_progress, n_clicks, config):
        """Test genome download with E. coli (taxid 562), in the background."""
        if not n_clicks:
            raise PreventUpdate

        import shutil
        from nanometa_live.core.utils.genome_manager import get_genome_manager

        if not shutil.which("datasets"):
            return dbc.Alert(
                [
                    html.I(className="bi bi-x-circle me-2"),
                    "Cannot test download: NCBI datasets CLI not found. ",
                    "Please install it first.",
                ],
                color="danger",
                className="py-2 mb-0",
            )

        cache_dir = None
        if config:
            from nanometa_live.core.utils.paths import NanometaPaths
            cache_dir = config.get("genome_cache_dir") or str(
                NanometaPaths.from_config(config).data_dir
            )

        try:
            genome_mgr = get_genome_manager(cache_dir=cache_dir)
            logger.info(f"Testing genome download with cache_dir: {genome_mgr.cache_dir}")

            set_progress((
                dbc.Alert(
                    [dbc.Spinner(size="sm", spinner_class_name="me-2"),
                     "Downloading E. coli test genome..."],
                    color="info", className="py-2 mb-0",
                ),
            ))
            result = stage_runs.locked(
                config, "Test Download",
                lambda: genome_mgr.download_genome(
                    taxid=562, species_name="Escherichia coli", force=False),
                lambda sentence: _Busy(sentence))
            if isinstance(result, _Busy):
                return busy_alert(result.sentence, "py-2 mb-0")

            if result:
                return dbc.Alert(
                    [
                        html.I(className="bi bi-check-circle me-2"),
                        html.Strong("Success! "),
                        f"E. coli genome downloaded to: ",
                        html.Code(str(result), style={"fontSize": "0.8em"}),
                    ],
                    color="success",
                    className="py-2 mb-0",
                )
            else:
                return dbc.Alert(
                    [
                        html.I(className="bi bi-x-circle me-2"),
                        "Download failed. Check the logs for details.",
                    ],
                    color="danger",
                    className="py-2 mb-0",
                )

        except Exception as e:
            logger.error(f"Test genome download failed: {e}")
            return dbc.Alert(
                [
                    html.I(className="bi bi-x-circle me-2"),
                    html.Strong("Error: "),
                    str(e),
                ],
                color="danger",
                className="py-2 mb-0",
            )

    # Retry button wires to clicking the start button
    app.clientside_callback(
        """
        function(n_clicks) {
            if (n_clicks) {
                var btn = document.getElementById('start-prep-btn');
                if (btn) { btn.click(); }
            }
            return window.dash_clientside.no_update;
        }
        """,
        Output("start-prep-btn", "className", allow_duplicate=True),
        Input("retry-preparation-btn", "n_clicks"),
        prevent_initial_call=True,
    )

    # =========================================================================
    # Deploy Offline Wizard Callbacks
    # =========================================================================

    @app.callback(
        Output({"type": "wizard-step-status", "index": ALL}, "children"),
        Output("wizard-overall-progress", "value"),
        Output("wizard-overall-label", "children"),
        Input("wizard-step-state", "data"),
    )
    def update_wizard_display(state):
        """Update wizard step badges and overall progress based on state."""
        if not state:
            from dash import no_update
            return no_update, no_update, no_update

        steps = state.get("steps", {})
        statuses = []
        completed = 0
        total = 8

        for i in range(total):
            step_status = steps.get(str(i), "pending")
            if step_status == "done":
                completed += 1
                statuses.append(dbc.Badge(
                    [html.I(className="bi bi-check-circle me-1"), "Done"],
                    color="success",
                    className="ms-1",
                ))
            elif step_status == "running":
                statuses.append(dbc.Spinner(
                    size="sm",
                    spinner_class_name="ms-1",
                ))
            elif step_status == "failed":
                statuses.append(dbc.Badge(
                    [html.I(className="bi bi-x-circle me-1"), "Failed"],
                    color="danger",
                    className="ms-1",
                ))
            elif step_status == "warning":
                # Ran, but with a warning outcome -- must be visually
                # distinct from a step never run.
                statuses.append(dbc.Badge(
                    [html.I(className="bi bi-exclamation-triangle me-1"),
                     "Warning"],
                    color="warning",
                    className="ms-1",
                ))
            else:
                statuses.append(html.Span())

        pct = (completed / total) * 100
        label = f"{completed}/{total} steps"
        return statuses, pct, label

    @app.callback(
        Output({"type": "wizard-step-progress", "index": MATCH}, "children",
               allow_duplicate=True),
        Output({"type": "wizard-step-request", "index": MATCH}, "data"),
        Output({"type": "wizard-step-run", "index": MATCH}, "disabled",
               allow_duplicate=True),
        Input({"type": "wizard-step-run", "index": MATCH}, "n_clicks"),
        State({"type": "wizard-step-run", "index": MATCH}, "disabled"),
        prevent_initial_call=True,
    )
    def request_wizard_step(n_clicks, disabled):
        """Main-process gate of one wizard step. Every step refuses a page
        from another computer (C14 as extended on 2026-12-03): the steps
        that change something, and the checks as well, because the step
        worker is not a read-only job and its start would be refused for
        such a page anyway (round-4 review, N1). Like
        ``register_request_gate``, the gate disables the button with the
        request, and the worker's running clause enables it again."""
        if not n_clicks or disabled:
            raise PreventUpdate
        step_idx = (ctx.triggered_id or {}).get("index") \
            if isinstance(ctx.triggered_id, dict) else None
        if step_idx is None:
            raise PreventUpdate
        refused = remote_refusal()
        if refused:
            return refusal_alert(refused), no_update, no_update
        return no_update, n_clicks, True

    @app.callback(
        Output({"type": "wizard-step-progress", "index": MATCH}, "children"),
        Input({"type": "wizard-step-request", "index": MATCH}, "data"),
        State("wizard-step-state", "data"),
        State("app-config", "data"),
        State("bundle-export-directory", "value"),
        State("bundle-export-filename", "value"),
        State("bundle-export-prewarm", "value"),
        State("bundle-containerization-radio", "value"),
        # Worker singletons are empty; the watchlist-dependent steps read
        # this snapshot (same bridge as run_all_wizard_steps' preload).
        State("watchlist-entries-snapshot", "data"),
        background=True,
        manager=background_callback_manager,
        running=[(
            Output({"type": "wizard-step-run", "index": MATCH}, "disabled"),
            True, False,
        )],
        cancel=[Input("wizard-cancel-request", "data")],
        prevent_initial_call=True,
    )
    def run_wizard_step(n_clicks, wizard_state, config, export_dir,
                        export_filename, export_prewarm, export_engine,
                        watchlist_snapshot):
        """Run a single wizard step in a background worker.

        Background because several steps are multi-minute (genome download,
        BLAST build) and step 7 is a full bundle export -- previously it ran
        on the request thread, freezing the whole UI for up to ~30 minutes
        with no cancel (2026-08-27 audit, GUI finding 4).
        """
        if not n_clicks:
            raise PreventUpdate

        triggered = ctx.triggered_id
        if not triggered:
            raise PreventUpdate

        step_idx = triggered["index"]
        wizard_state = wizard_state or {
            "current_step": 0,
            "steps": {str(i): "pending" for i in range(8)},
        }
        config = config or {}
        export_opts = _build_export_opts(
            export_dir, export_filename, export_prewarm, export_engine
        )

        # The WatchlistManager singleton is empty in this worker; steps
        # 0/3/4 read it. Load it from the project's state file, as
        # run_all_wizard_steps does.
        try:
            ensure_manager_loaded(config)
        except Exception:
            logger.debug(
                "Could not preload watchlist manager in wizard worker",
                exc_info=True,
            )

        # Mark running
        wizard_state["steps"][str(step_idx)] = "running"

        try:
            result_children = _execute_wizard_step(
                step_idx, config, export_opts=export_opts,
                watchlist_entries=watchlist_snapshot,
            )
            wizard_state["steps"][str(step_idx)] = _wizard_status(
                result_children)
            # One set_props per job: Dash's diskcache manager keeps only a
            # job's last call. The relay also makes the main process follow
            # the step (follow_finished_preparation).
            set_props("wizard-step-state-relay", {"data": wizard_state})
            return result_children
        except WizardStepBusy as busy:
            # Another preparation holds the lock: the step never ran, so its
            # state stays as it was and only the sentence is shown.
            return busy_alert(busy.sentence)
        except Exception as e:
            wizard_state["steps"][str(step_idx)] = "failed"
            set_props("wizard-step-state-relay", {"data": wizard_state})
            return dbc.Alert(
                [html.I(className="bi bi-x-circle me-2"), str(e)],
                color="danger",
                className="mt-2 py-2",
            )

    @app.callback(
        Output("wizard-step-state", "data", allow_duplicate=True),
        Input("wizard-step-state-relay", "data"),
        prevent_initial_call=True,
    )
    def relay_wizard_step_state(relayed_state):
        """Forward wizard state from the relay store to the main store.

        This is needed because Dash does not allow mixing pattern-matching
        (MATCH) outputs with plain-ID outputs in the same callback.
        """
        if relayed_state is None:
            raise PreventUpdate
        return relayed_state
    # Run All Steps
    register_request_gate(
        app, button="wizard-run-all-btn", request="wizard-run-all-request",
        refusal_outputs=[Output("wizard-run-all-result", "children", allow_duplicate=True)],
        refuse_with=lambda refused: (refusal_alert(refused),),
    )

    @app.callback(
        Output("wizard-step-state", "data", allow_duplicate=True),
        Input("wizard-run-all-request", "data"),
        State("wizard-step-state", "data"),
        State("app-config", "data"),
        State("bundle-export-directory", "value"),
        State("bundle-export-filename", "value"),
        State("bundle-export-prewarm", "value"),
        State("bundle-containerization-radio", "value"),
        background=True,
        manager=background_callback_manager,
        progress=[Output("wizard-run-all-result", "children")],
        running=[(Output("wizard-run-all-btn", "disabled"), True, False)],
        cancel=[Input("wizard-cancel-request", "data")],
        prevent_initial_call=True,
    )
    def run_all_wizard_steps(set_progress, n_clicks, wizard_state, config,
                             export_dir, export_filename, export_prewarm,
                             export_engine):
        """Run all 8 offline-prep wizard steps sequentially in a worker.

        Background so the multi-minute steps (genome download, BLAST build,
        bundle export) do not freeze the UI. The wizard-step-state stepper is
        updated live via set_progress as each step transitions; the final
        summary is written to the result area. The Cancel button is wired via
        cancel=, so the operator can actually stop the run (the previous
        cancel_wizard callback only re-enabled the button without stopping
        anything).
        """
        if not n_clicks:
            raise PreventUpdate

        config = config or {}
        wizard_state = wizard_state or {
            "current_step": 0,
            "steps": {str(i): "pending" for i in range(8)},
        }
        export_opts = _build_export_opts(
            export_dir, export_filename, export_prewarm, export_engine
        )

        # The WatchlistManager singleton is empty in this worker process, and
        # steps 0/3/4 read it (get_active_entries / _get_watchlist_entries).
        # Load it once from the project's state file so every step sees the
        # operator's watchlist.
        try:
            ensure_manager_loaded(config)
        except Exception:
            logger.debug("Could not preload watchlist manager in wizard worker",
                         exc_info=True)

        # One lock for the whole run: each stage step asks for it again
        # (re-entrant), and another preparation cannot start between steps.
        try:
            with stage_runs.dash_preparation(config, WIZARD_WHAT):
                results, all_ok = _run_wizard_steps(
                    set_progress, wizard_state, config, export_opts)
        except PreparationBusy as busy:
            set_progress((busy_alert(busy.sentence),))
            return wizard_state
        announce_finished(WIZARD_WHAT)

        if all_ok:
            alert = dbc.Alert(
                [html.I(className="bi bi-check-circle me-2"),
                 "All 8 steps completed. System is ready for offline deployment."],
                color="success",
            )
        else:
            alert = dbc.Alert([
                html.I(className="bi bi-exclamation-triangle me-2"),
                html.Strong("Not ready for offline deployment:"),
                html.Ul([html.Li(r) for r in results]),
            ], color="warning")

        # Final summary into the result area (progress outputs retain their
        # last value after the callback completes).
        set_progress((alert,))
        return wizard_state

    # The wizard Cancel ends run_all_wizard_steps and run_wizard_step through
    # wizard-cancel-request, which its main-process gate writes only for a
    # page on this machine (F11); the running= clause re-enables Run All.

    logger.info("Preparation tab callbacks registered")
