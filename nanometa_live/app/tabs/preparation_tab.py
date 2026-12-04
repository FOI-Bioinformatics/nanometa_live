"""
Callbacks for the Preparation tab.

Handles:
- Readiness checking
- Kraken2 database download options (moved from config_tab)
- Taxid mapping / DB rescan (moved from watchlist_tab)
- Genome downloads with progress tracking (moved from watchlist_tab)
- BLAST database building with progress tracking (moved from watchlist_tab)
- Preparation execution
- Bundle export/import
"""

import logging
import os
import time
import traceback
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import dash_bootstrap_components as dbc
from dash import html, Input, Output, State, callback, no_update, ctx, ALL, MATCH, set_props
from dash.exceptions import PreventUpdate

from nanometa_live.app.app import background_callback_manager
from nanometa_live.app.utils.config_follow import (
    refusal_alert, remote_refusal, toast_message)
from nanometa_live.app.utils.remote_gate import register_request_gate
from nanometa_live.core.watchlist.service import ensure_manager_loaded
from nanometa_live.app.tabs.preparation_helpers import (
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


def _build_prep_result(result):
    """Render the Run Preparation outcome banner.

    Three states: failed (a critical stage aborted), completed-with-warnings
    (a non-critical stage recorded a warning or did not finish), and clean
    success. Distinguishing the middle state stops a green "complete" banner
    from masking missing genomes / BLAST DBs (only verify-db and build-index
    are critical; every later stage continues on failure with a warning).
    """
    from nanometa_live.core.workflow.mobile_lab_preparer import STAGE_LABELS, PrepStage
    label_by_value = {s.value: STAGE_LABELS[s] for s in PrepStage}

    retry_btn = dbc.Button(
        [html.I(className="bi bi-arrow-clockwise me-2"), "Retry Preparation"],
        id="retry-preparation-btn", color="warning", size="sm",
    )
    # Report total BLAST DBs READY, not just the ones this stage built. The
    # genome manager also auto-builds missing DBs on every scan
    # (_build_missing_blast_dbs), so during a fresh prep many DBs are already
    # present by the time the prep's own batch runs -- showing only
    # blast_dbs_built (the stage's own count) badly understates how many are
    # actually ready (e.g. "11 built" when all 35 exist). built + present is the
    # real ready count.
    blast_built = getattr(result, "blast_dbs_built", 0)
    blast_present = getattr(result, "blast_dbs_present", 0)
    blast_ready = blast_built + blast_present
    counts = (f"{result.genomes_downloaded} genomes downloaded, "
              f"{blast_ready} BLAST DBs ready")
    if blast_present:
        counts += f" ({blast_built} built now, {blast_present} already present)"
    n_blast_failed = len(getattr(result, "blast_dbs_failed", []) or [])
    if n_blast_failed:
        counts += f"; {n_blast_failed} could not be built"
    counts += "."

    if not result.success:
        body = [
            html.I(className="bi bi-x-circle me-2"),
            html.Strong("Preparation failed. "),
            html.Ul([html.Li(e) for e in result.errors]),
        ]
        if result.warnings:
            body += [html.Strong("Warnings:"),
                     html.Ul([html.Li(w) for w in result.warnings])]
        body += [html.Hr(), retry_btn]
        return dbc.Alert(body, color="danger")

    if not (result.warnings or result.stages_failed):
        return dbc.Alert([
            html.I(className="bi bi-check-circle me-2"),
            html.Strong("Preparation complete. "),
            f"{len(result.stages_completed)} stages completed. {counts}",
        ], color="success")

    # Succeeded overall, but a non-critical stage warned or did not finish.
    items = [
        html.Li([html.Strong("Did not finish: "), label_by_value.get(sv, sv)])
        for sv in result.stages_failed
    ]
    items += [html.Li(w) for w in result.warnings]
    return dbc.Alert([
        html.I(className="bi bi-exclamation-triangle me-2"),
        html.Strong("Preparation completed with warnings. "),
        f"{len(result.stages_completed)} stages completed; {counts} ",
        "Some confirmation data may be incomplete -- review the items below "
        "and re-run the relevant Advanced stage if needed.",
        html.Ul(items, className="mb-2 mt-2"),
        retry_btn,
    ], color="warning")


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
    (``startup.forget_loaded_mappings``). Never raises: a failure is stated.

    Returns ``(sentence, color)``, or None when nothing was copied, kept or
    refused.
    """
    import shutil

    from nanometa_live.app.callbacks.startup import forget_loaded_mappings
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


def _genome_taxid_for_entry(entry) -> int:
    """Taxid a watchlist entry's reference genome is cached under.

    The database taxid when the entry carries one (every bacterial Bioshield
    agent: its own ``taxid`` is a synthetic pseudo-taxid), else the entry
    taxid. Mirrors the resolution order in
    ``get_validation_species_from_watchlist`` -- looking genomes up by the
    entry taxid alone made 8 prepared references invisible and reported
    "0 downloaded / 129 missing" on a Bioshield deployment (2026-08-19).
    """
    try:
        db_taxid = int(entry.get("db_taxid") or 0)
    except (TypeError, ValueError):
        db_taxid = 0
    if db_taxid:
        return db_taxid
    try:
        return int(entry.get("taxid") or 0)
    except (TypeError, ValueError):
        return 0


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


def register_preparation_callbacks(app):
    """Register all preparation tab callbacks."""

    # --- Readiness checklist (pure renderer of the shared readiness-state Store) ---
    # The check itself runs in callbacks/readiness.py:update_readiness_state, which
    # also feeds the header pill. Rendering both from the same Store is what keeps
    # the checklist and the header indicator in sync. Clicking "Check Everything"
    # (check-readiness-btn) triggers that recompute; this callback re-renders when
    # the Store updates.
    _SECTION_LINKS = {
        "Kraken2 Database": "kraken2-db-card",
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
            "Run Preparation verifies the Kraken2 database as its first step and "
            "stops if it is missing. Download it before starting.",
            html.Div(
                dbc.Button(
                    [html.I(className="bi bi-download me-2"),
                     "Open database download"],
                    id="prep-open-db-download-btn",
                    color="warning",
                    size="sm",
                    n_clicks=0,
                ),
                className="mt-2",
            ),
        ], color="warning", className="mt-2 mb-3")

    # Open the Advanced accordion and scroll to the DB card from the hint.
    app.clientside_callback(
        """
        function(n_clicks) {
            if (!n_clicks) return window.dash_clientside.no_update;
            setTimeout(function() {
                var el = document.getElementById("kraken2-db-card");
                if (el) { el.scrollIntoView({behavior: "smooth", block: "center"}); }
            }, 300);
            return "advanced-stages";
        }
        """,
        Output("advanced-stages-accordion", "active_item"),
        Input("prep-open-db-download-btn", "n_clicks"),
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
        # `cancel=` lets the operator abort the multi-stage preparation
        # (genome download + BLAST DB build) mid-flight via the
        # cancel-prep-btn that the running= block reveals while the
        # callback is in progress. Dash's DiskcacheManager terminates
        # the worker process when the cancel input fires; on cleanup
        # the running= block hides the cancel button and re-enables
        # the start button. Same pattern as
        # genome-download-cancel-btn (line 986) and
        # blast-build-cancel-btn (line 1288). Audit followup F3.
        cancel=[Input("cancel-prep-btn", "n_clicks")],
        running=[
            (Output("start-prep-btn", "disabled"), True, False),
            (Output("cancel-prep-btn", "style"), {"display": "inline-block"}, {"display": "none"}),
        ],
        progress=[
            Output("prep-progress-area", "children"),
        ],
    )
    def run_preparation(set_progress, n_clicks, config, options, watchlist_snapshot):
        if not n_clicks:
            raise PreventUpdate

        skip_existing = "skip_existing" in (options or [])

        def progress_callback(progress):
            set_progress(
                html.Div([
                    html.Div([
                        html.Strong(progress.stage_label),
                        html.Span(
                            f" ({progress.stage_index + 1}/{progress.total_stages})",
                            className="text-muted ms-1"
                        ),
                    ]),
                    html.Div(progress.stage_detail, className="text-muted small"),
                    dbc.Progress(
                        value=progress.stage_progress,
                        className="mb-1",
                        striped=True, animated=True,
                        style={"height": "8px"},
                    ),
                    html.Div("Overall", className="small text-muted mt-2"),
                    dbc.Progress(
                        value=progress.overall_progress,
                        className="mb-1",
                        striped=True, animated=True,
                    ),
                ])
            )

        try:
            from nanometa_live.core.workflow.mobile_lab_preparer import MobileLabPreparer
            preparer = MobileLabPreparer(
                config=config,
                progress_callback=progress_callback,
                watchlist_entries=watchlist_snapshot,
            )
            result = preparer.prepare(skip_existing=skip_existing)
            return (
                html.Div(),
                _build_prep_result(result),
                False,
            )

        except Exception as e:
            logger.error(f"Preparation failed: {e}", exc_info=True)
            return (
                html.Div(),
                dbc.Alert([
                    html.I(className="bi bi-x-circle me-2"),
                    html.Strong("Preparation error: "),
                    str(e),
                    html.Hr(),
                    dbc.Button(
                        [html.I(className="bi bi-arrow-clockwise me-2"), "Retry Preparation"],
                        id="retry-preparation-btn",
                        color="warning",
                        size="sm"
                    )
                ], color="danger"),
                False,
            )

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
        return _regenerate_mappings(config, watchlist_entries=snapshot)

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
            imported, unrecognized = get_genome_manager(
                cache_dir=cache_dir).import_genomes_from_directory(dir_path)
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
            imported, unrecognized = get_genome_manager(
                cache_dir=cache_dir).import_genomes_from_archive(archive_path)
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
    # Kraken2 Database Download (moved from config_tab.py)
    # =========================================================================

    @app.callback(
        Output("external-kraken-input", "options"),
        Input("kraken-databases", "data")
    )
    def populate_kraken_database_options(databases):
        options = [{"label": "None (use local)", "value": ""}]
        if databases:
            for db_id, db_info in databases.items():
                label = f"{db_id} ({db_info.get('description', '')})"
                options.append({"label": label, "value": db_id})
        return options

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
        cancel=[Input("taxmap-rescan-cancel-btn", "n_clicks")],
    )
    def run_rescan(set_progress, n_clicks, config, current_refresh, watchlist_entries_snapshot):
        """Callback for Kraken2 database rescan.

        Runs in a DiskcacheManager-backed background process so the
        operator can keep interacting with the rest of the UI while the
        Kraken2 inspect.txt index loads and fuzzy mapping runs (5-30 s
        depending on watchlist size).
        """
        logger.info(f"[RESCAN] run_rescan called: n_clicks={n_clicks}")
        hide_progress = {"display": "none"}

        if not n_clicks:
            raise PreventUpdate

        kraken_db = config.get("kraken_db", "") if config else ""
        logger.info(f"[RESCAN] Kraken DB path: {kraken_db}")
        if not kraken_db:
            logger.warning("No Kraken2 database configured")
            raise PreventUpdate

        try:
            from nanometa_live.core.taxonomy.taxid_mapping import get_taxid_mapper

            set_progress((10, "Loading the Kraken2 database index..."))
            mapper = get_taxid_mapper()
            success = mapper.load_database(kraken_db)

            if not success:
                logger.error("Failed to load database")
                raise PreventUpdate

            # Read entries from the snapshot store hydrated by the main
            # process; the WatchlistManager singleton in this background
            # worker is empty (load_config only ran in the main process).
            watchlist_entries = list(watchlist_entries_snapshot or [])
            logger.info(
                f"[RESCAN] Snapshot entries received: {len(watchlist_entries)}"
            )

            if not watchlist_entries:
                logger.info("No watchlist entries to map")
                return (None, None, datetime.now().isoformat(), (current_refresh or 0) + 1, "No entries to map",
                        hide_progress, 0, "")

            total = len(watchlist_entries)
            logger.info(f"Processing {total} watchlist entries")
            set_progress((55, f"Mapping {total} organisms against the "
                              f"database..."))

            # preserve_manual keeps operator-verified and operator-declared
            # mappings across rescans of the SAME database (the mapper
            # rebuilds automatically when the db_hash changes). With False
            # every Scan Database silently destroyed operator verification
            # (2026-08-17 reaudit, G8).
            collection = mapper.generate_mappings(
                watchlist_entries,
                preserve_manual=True,
            )

            set_progress((90, "Saving mappings..."))
            if collection:
                from nanometa_live.core.taxonomy.taxid_mapping import (
                    slim_mapping_store_payload,
                )
                # Slim store form; consumers read 5 fields per mapping.
                collection_data = slim_mapping_store_payload(
                    collection.to_dict())
                logger.info(
                    f"Rescan complete: "
                    f"{len(collection_data['mappings'])} mappings prepared")
            else:
                collection_data = None
                logger.warning("Rescan produced no collection data")

            profile = mapper._index.profile if mapper._index else None
            # Shared builder (app/utils/db_info.py): the store's key set must
            # match the startup and override-editor writers (G7).
            from nanometa_live.app.utils.db_info import build_db_info
            db_info = build_db_info(
                profile,
                db_hash=collection.database_hash if collection else "",
                path=kraken_db,
                stats=mapper.get_statistics(),
            )

            now = datetime.now().isoformat()
            new_refresh = (current_refresh or 0) + 1

            stats = mapper.get_statistics()
            mapped_count = (stats.get("mapped_exact", 0) + stats.get("mapped_fuzzy", 0)
                            + stats.get("mapped_manual", 0) + stats.get("mapped_partial", 0))
            unmapped_count = stats.get("unmapped", 0)
            total_count = stats.get("total_entries", 0)
            # What the watchlist can actually be screened for against THIS
            # database. On a minimized field database some organisms are
            # pruned to fit the RAM budget, and an ALL CLEAR for one of those
            # is not a negative result -- it is no result. Say so plainly.
            from nanometa_live.core.taxonomy.coverage import analyse_coverage
            try:
                coverage = analyse_coverage(collection, mapper._index)
                status = coverage.summary()
                for warning in coverage.warnings():
                    logger.warning("Watchlist coverage: %s", warning)
                db_info["coverage"] = {
                    "summary": coverage.summary(),
                    "warnings": coverage.warnings(),
                    # Structured lists so the status panel can render them
                    # (G10): entry names only, JSON-serialisable.
                    "absent": list(coverage.absent),
                    "genus_only": [
                        f"{entry} (genus {genus})"
                        for entry, genus in coverage.genus_only
                    ],
                    "ambiguous": {
                        str(node): [str(x) for x in entries]
                        for node, entries in coverage.ambiguous.items()
                    },
                }
            except Exception as exc:
                logger.warning("Coverage analysis failed: %s", exc)
                if unmapped_count > 0:
                    status = (f"Mapped {mapped_count}/{total_count} entries "
                              f"({unmapped_count} not in database)")
                else:
                    status = f"Mapped {mapped_count} entries"
            progress_label = (
                f"Completed: {mapped_count} mapped, {unmapped_count} not in database"
                if unmapped_count else f"Completed: {mapped_count} mappings"
            )
            logger.info(f"Rescan returning: mapped={mapped_count}, unmapped={unmapped_count}, refresh={new_refresh}")
            return (collection_data, db_info, now, new_refresh, status,
                    hide_progress, 100, progress_label)

        except Exception as e:
            logger.error(f"Rescan failed: {e}")
            traceback.print_exc()
            return (no_update, no_update, no_update, no_update, f"Error: {str(e)}",
                    hide_progress, 0, "")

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
        from nanometa_live.app.utils.db_info import build_db_info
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
        ],
        State("app-config", "data"),
        prevent_initial_call=False,
    )
    def update_genome_stats(
        refresh_clicks: int,
        download_complete: Any,
        active_tab: str,
        config: Dict,
    ) -> Tuple:
        """Update genome download statistics and list."""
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

        # Collect enabled taxids and count stats scoped to enabled entries
        downloaded = 0
        missing = 0
        with_blast = 0
        total_size = 0
        missing_entries = []
        downloaded_taxids = []
        for entry in entries:
            if not entry.get("enabled"):
                continue
            taxid = _genome_taxid_for_entry(entry)
            if not taxid:
                continue
            if genome_mgr.has_genome(taxid):
                downloaded += 1
                downloaded_taxids.append(taxid)
                if genome_mgr.has_blast_db(taxid):
                    with_blast += 1
                meta = genome_mgr._metadata.get(taxid)
                if meta:
                    total_size += meta.file_size
            else:
                missing += 1
                missing_entries.append(entry)

        total_size_mb = round(total_size / (1024 * 1024), 2) if total_size else 0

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
            f"{total_size_mb} MB",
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
            State("genome-status-data", "data"),
        ],
        background=True,
        manager=background_callback_manager,
        running=[
            (Output("genome-download-modal", "is_open"), True, True),
            (Output("genome-download-all-btn", "disabled"), True, False),
            (Output("genome-download-cancel-btn", "style"), {"display": "inline-block"}, {"display": "none"}),
            (Output("genome-download-close-btn", "style"), {"display": "none"}, {"display": "inline-block"}),
        ],
        cancel=[Input("genome-download-cancel-btn", "n_clicks")],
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
        missing_store: List,
    ) -> Tuple:
        """Handle genome download requests with real-time progress tracking.

        Uses missing_store (from genome-status-data) populated by
        update_genome_stats in the main process, since this background
        callback runs in a separate process and cannot access the
        in-memory WatchlistManager state.
        """
        if not download_clicks:
            raise PreventUpdate

        from nanometa_live.core.utils.genome_manager import get_genome_manager

        # Offline / imported system: never reach out to NCBI. The bundled
        # genomes are the source of truth here.
        if (config or {}).get("offline_mode"):
            set_progress((
                100,
                "Offline mode -- genome download disabled",
                "Using genomes bundled with this system",
                [html.Div("Offline mode is on; skipping NCBI download. "
                          "Missing genomes must be added to the bundle on the "
                          "source machine.", className="text-warning")],
                dbc.Badge("Offline", color="secondary", className="me-2"),
            ))
            return [datetime.now().isoformat()]

        log_entries = []

        def add_log(message: str, level: str = "info"):
            timestamp = datetime.now().strftime("%H:%M:%S")
            color_class = {
                "info": "text-info",
                "success": "text-success",
                "warning": "text-warning",
                "error": "text-danger",
            }.get(level, "")
            log_entries.append(
                html.Div([
                    html.Span(f"[{timestamp}] ", className="text-muted"),
                    html.Span(message, className=color_class),
                ])
            )
            return log_entries[-20:]

        cache_dir = None
        if config:
            cache_dir = config.get("genome_cache_dir")
        genome_mgr = get_genome_manager(cache_dir=cache_dir)

        set_progress((0, "Scanning for missing genomes...", "Checking watchlist entries", add_log("Starting genome download process"), []))

        # Use pre-computed missing list from the main process store.
        #
        # An unpopulated store is not an empty one. `update_genome_stats`
        # writes a list here; until it has run the store holds None. The
        # earlier `missing_store if missing_store else []` mapped both to the
        # empty list, so clicking Download before the stats callback had run
        # -- or after it raised -- reported "All genomes already downloaded"
        # with a green Complete badge, having checked nothing. The operator
        # then exported a bundle whose genomes were never fetched, and the
        # first evidence of it was validation finding no reference to align
        # against, in the field.
        if not isinstance(missing_store, list):
            set_progress((
                0,
                "Genome status not available yet",
                "Cannot tell which genomes are missing",
                add_log(
                    "The genome inventory has not been computed yet, so this "
                    "is not a report that nothing is missing. Open the "
                    "Preparation tab and let the genome statistics load, "
                    "then try again.",
                    "warning",
                ),
                dbc.Badge("Unknown", color="warning", className="me-2"),
            ))
            return [datetime.now().isoformat()]

        missing = missing_store

        if not missing:
            set_progress((
                100,
                "All genomes already downloaded",
                "Nothing to download",
                add_log("All genomes are already present", "success"),
                dbc.Badge("Complete", color="success", className="me-2"),
            ))
            return [datetime.now().isoformat()]

        total = len(missing)
        downloaded = 0
        failed = 0
        blast_failed = 0
        failed_names = []

        add_log(f"Found {total} missing genome(s) to download", "info")
        set_progress((5, f"Downloading {total} genome(s)...", "Preparing batch downloads", log_entries[-20:], []))

        # Use batch download for concurrent fetching
        def progress_cb(completed, total_count, name):
            nonlocal downloaded, failed
            pct = 5 + int((completed / max(total_count, 1)) * 80)
            set_progress((
                pct,
                f"Downloading {completed} of {total_count}",
                f"Fetched {name}",
                log_entries[-20:],
                dbc.Badge(f"{completed}/{total_count}", color="primary", className="me-2"),
            ))

        from nanometa_live.core.taxonomy.database_profile import (
            kingdom_hint_for_database,
        )
        kingdom_hint = kingdom_hint_for_database(config)
        try:
            results = genome_mgr.download_genomes_batch(
                missing, max_workers=3, progress_callback=progress_cb,
                kingdom_hint=kingdom_hint,
            )

            # Log results and count successes/failures
            successful_taxids = []
            for entry in missing:
                taxid = entry.get("taxid", 0)
                name = entry.get("name", "Unknown")
                path = results.get(taxid)
                if path:
                    downloaded += 1
                    successful_taxids.append(taxid)
                    add_log(f"Downloaded: {name}", "success")
                else:
                    failed += 1
                    failed_names.append(name)
                    reason = genome_mgr.get_last_error(taxid) or "Unknown error"
                    add_log(f"Download failed: {name} -- {reason}", "error")

            # Batch build BLAST databases for all downloaded genomes
            if successful_taxids:
                set_progress((
                    90,
                    f"Building {len(successful_taxids)} BLAST database(s)...",
                    "Building BLAST databases",
                    add_log(f"Building BLAST databases for {len(successful_taxids)} genome(s)"),
                    dbc.Badge("BLAST", color="info", className="me-2"),
                ))
                def _blast_progress(done, total_dbs, _taxid):
                    pct = 90 + int(9 * done / max(total_dbs, 1))
                    set_progress((
                        pct,
                        f"Building BLAST databases ({done}/{total_dbs})...",
                        "Building BLAST databases",
                        add_log(f"BLAST database {done}/{total_dbs} built"),
                        dbc.Badge("BLAST", color="info", className="me-2"),
                    ))

                built = genome_mgr.build_blast_dbs_batch(
                    successful_taxids, max_workers=2,
                    on_progress=_blast_progress)
                add_log(f"Built {built} BLAST database(s)", "success" if built > 0 else "warning")
                # A genome without a BLAST database cannot be validated
                # against, so a build failure is not cosmetic. `failed`
                # counted downloads only, which meant every download
                # succeeding while every build failed still reported
                # "Complete" in green.
                blast_failed = len(successful_taxids) - built

        except Exception as e:
            failed = total
            add_log(f"Batch download error: {str(e)}", "error")
            logger.error(f"Batch download error: {e}")

        if failed == 0 and blast_failed == 0:
            result_text = f"Successfully downloaded {downloaded} genome(s)"
            status_badge = dbc.Badge("Complete", color="success", className="me-2")
            add_log(result_text, "success")
        elif failed == 0:
            # Downloads all landed but some BLAST databases did not build.
            # Those genomes cannot be validated against, so this is not
            # Complete even though nothing failed to download.
            result_text = (
                f"Downloaded {downloaded} genome(s), but {blast_failed} BLAST "
                f"database(s) failed to build"
            )
            status_badge = dbc.Badge(
                f"{blast_failed} BLAST failed", color="warning", className="me-2"
            )
            add_log(result_text, "warning")
        else:
            result_text = f"Downloaded {downloaded} of {total} ({failed} failed)"
            status_badge = dbc.Badge(f"{failed} failed", color="warning", className="me-2")
            add_log(result_text, "warning")
            if failed_names:
                add_log(f"Failed: {', '.join(failed_names[:5])}" + ("..." if len(failed_names) > 5 else ""), "error")

        set_progress((100, result_text, "Download complete", log_entries[-20:], status_badge))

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
        prevent_initial_call=True,
    )
    def delete_genome(
        delete_clicks: List[int],
        delete_ids: List[Dict],
    ) -> Any:
        """Handle genome deletion."""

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

        if taxid:
            from nanometa_live.core.utils.genome_manager import get_genome_manager
            genome_mgr = get_genome_manager()
            genome_mgr.delete_genome(taxid)
            logger.info(f"Deleted genome for taxid {taxid}")
            return datetime.now().isoformat(), no_update

        raise PreventUpdate

    # -----------------------------------------------------------------
    # Remove All Genomes (confirmation modal + action)
    # -----------------------------------------------------------------

    @app.callback(
        [
            Output("genome-remove-all-modal", "is_open"),
            Output("genome-remove-all-count", "children"),
        ],
        Input("genome-remove-all-btn", "n_clicks"),
        prevent_initial_call=True,
    )
    def open_remove_all_modal(n_clicks):
        if not n_clicks:
            raise PreventUpdate
        from nanometa_live.core.utils.genome_manager import get_genome_manager
        genome_mgr = get_genome_manager()
        count = len(genome_mgr.get_all_genomes())
        return True, f"{count} genome(s) and associated BLAST databases will be deleted."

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
        prevent_initial_call=True,
    )
    def handle_remove_all(confirm_clicks, cancel_clicks):
        if not ctx.triggered_id:
            raise PreventUpdate
        if ctx.triggered_id == "genome-remove-all-cancel-btn":
            return False, no_update, no_update
        refused = remote_refusal()
        if refused:
            return False, no_update, toast_message(*refused)
        # Confirmed — delete all
        from nanometa_live.core.utils.genome_manager import get_genome_manager
        genome_mgr = get_genome_manager()
        deleted = genome_mgr.delete_all_genomes()
        logger.info(f"Removed all genomes ({deleted} deleted)")
        return False, datetime.now().isoformat(), no_update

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

            path = genome_mgr.download_genome(taxid, species_name)
            if path:
                genome_mgr.build_blast_db(taxid)
                logger.info(f"Downloaded genome for taxid {taxid} to {path}")
            else:
                logger.warning(f"Failed to download genome for taxid {taxid}")

            return datetime.now().isoformat()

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
        ],
        background=True,
        manager=background_callback_manager,
        running=[
            (Output("blast-build-modal", "is_open"), True, True),
            (Output("genome-build-blast-btn", "disabled"), True, False),
            (Output("blast-build-cancel-btn", "style"), {"display": "inline-block"}, {"display": "none"}),
            (Output("blast-build-close-btn", "style"), {"display": "none"}, {"display": "inline-block"}),
        ],
        cancel=[Input("blast-build-cancel-btn", "n_clicks")],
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
    ) -> Any:
        """Build BLAST databases for all genomes that don't have them."""
        if not n_clicks:
            raise PreventUpdate

        from nanometa_live.core.utils.genome_manager import get_genome_manager
        import shutil

        log_entries = []

        def add_log(message: str, level: str = "info"):
            timestamp = datetime.now().strftime("%H:%M:%S")
            color_class = {
                "info": "text-info",
                "success": "text-success",
                "warning": "text-warning",
                "error": "text-danger",
            }.get(level, "")
            log_entries.append(
                html.Div([
                    html.Span(f"[{timestamp}] ", className="text-muted"),
                    html.Span(message, className=color_class),
                ])
            )
            return log_entries[-20:]

        if not shutil.which("makeblastdb"):
            set_progress((
                100,
                "Error: makeblastdb not found",
                "Install BLAST+ toolkit to build databases",
                add_log("makeblastdb not found in PATH. Install BLAST+ toolkit.", "error"),
                dbc.Badge("Error", color="danger", className="me-2"),
            ))
            return [datetime.now().isoformat()]

        cache_dir = None
        if config:
            cache_dir = config.get("genome_cache_dir")
        genome_mgr = get_genome_manager(cache_dir=cache_dir)

        set_progress((0, "Scanning for missing BLAST databases...", "Checking downloaded genomes", add_log("Starting BLAST database build process"), []))

        all_genomes = genome_mgr.get_all_genomes()
        missing_blast = []
        for meta in all_genomes:
            if not genome_mgr.has_blast_db(meta.taxid):
                missing_blast.append(meta)

        # "Every genome has a BLAST database" is vacuously true when there are
        # no genomes, and it renders identically to a prepared system. An
        # operator who has not downloaded genomes yet clicks Build, sees a
        # green Complete, and exports a bundle that cannot validate anything.
        if not all_genomes:
            set_progress((
                100,
                "No genomes to build databases from",
                "Download reference genomes first",
                add_log(
                    "No reference genomes are present, so there is nothing to "
                    "build BLAST databases from. This is not a prepared "
                    "system: download genomes first.",
                    "warning",
                ),
                dbc.Badge("No genomes", color="warning", className="me-2"),
            ))
            return [datetime.now().isoformat()]

        if not missing_blast:
            set_progress((
                100,
                "All BLAST databases already built",
                "Nothing to build",
                add_log(
                    f"All {len(all_genomes)} genome(s) already have BLAST "
                    f"databases",
                    "success",
                ),
                dbc.Badge("Complete", color="success", className="me-2"),
            ))
            return [datetime.now().isoformat()]

        total = len(missing_blast)
        built = 0
        failed = 0

        add_log(f"Found {total} genome(s) without BLAST databases", "info")
        set_progress((5, f"Building {total} BLAST database(s)...", "Preparing builds", log_entries[-20:], []))

        for i, meta in enumerate(missing_blast):
            taxid = meta.taxid
            name = meta.species_name or f"taxid:{taxid}"
            progress_pct = 5 + int((i / total) * 90)

            set_progress((
                progress_pct,
                f"Building {i+1} of {total}",
                f"Running makeblastdb for {name}...",
                add_log(f"Building BLAST DB: {name} (taxid: {taxid})"),
                dbc.Badge(f"{i+1}/{total}", color="primary", className="me-2"),
            ))

            try:
                if genome_mgr.build_blast_db(taxid):
                    built += 1
                    add_log(f"Built BLAST DB: {name}", "success")
                else:
                    failed += 1
                    add_log(f"Build failed: {name}", "error")
            except Exception as e:
                failed += 1
                add_log(f"Error building {name}: {str(e)}", "error")
                logger.error(f"BLAST build error for {name}: {e}")

            time.sleep(0.1)

        if failed == 0:
            result_text = f"Successfully built {built} BLAST database(s)"
            status_badge = dbc.Badge("Complete", color="success", className="me-2")
            add_log(result_text, "success")
        else:
            result_text = f"Built {built} of {total} ({failed} failed)"
            status_badge = dbc.Badge(f"{failed} failed", color="warning", className="me-2")
            add_log(result_text, "warning")

        set_progress((100, result_text, "Build complete", log_entries[-20:], status_badge))
        logger.info(f"Built {built} BLAST databases ({failed} failed)")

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
            result = genome_mgr.download_genome(
                taxid=562,
                species_name="Escherichia coli",
                force=False
            )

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

    from nanometa_live.core.workflow.mobile_lab_preparer import (
        MobileLabPreparer, PrepStage,
    )

    _WIZARD_STAGE_MAP = {
        0: [PrepStage.VERIFY_DB],           # Select watchlists (no engine stage, handled locally)
        1: [PrepStage.VERIFY_DB],           # Verify Kraken2 DB
        2: [PrepStage.BUILD_INDEX, PrepStage.GENERATE_MAPPINGS],  # Build index + mappings
        3: [PrepStage.DOWNLOAD_GENOMES],    # Download genomes
        4: [PrepStage.BUILD_BLAST_DBS],     # Build BLAST DBs
        5: [PrepStage.CACHE_TAXONOMY],      # Cache taxonomy
        6: [PrepStage.READINESS_CHECK, PrepStage.CHECK_TOOLS],  # Readiness check
        7: [],                              # Export bundle (handled separately)
    }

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
        cancel=[Input("wizard-cancel-btn", "n_clicks")],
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
            colour = getattr(result_children, "color", "success")
            wizard_state["steps"][str(step_idx)] = (
                "warning" if colour in ("warning", "danger", "info") else "done"
            )
            set_props("wizard-step-state-relay", {"data": wizard_state})
            return result_children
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
    _WIZARD_STEP_NAMES = [
        "Watchlist check", "Verify Kraken2 DB", "Taxonomy index + mappings",
        "Download genomes", "Build BLAST DBs", "Cache taxonomy",
        "Readiness check", "Export bundle",
    ]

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
        cancel=[Input("wizard-cancel-btn", "n_clicks")],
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

        def _running_alert(step_idx: int):
            name = _WIZARD_STEP_NAMES[step_idx]
            return dbc.Alert(
                [dbc.Spinner(size="sm", spinner_class_name="me-2"),
                 f"Running step {step_idx + 1}/8: {name}…"],
                color="info", className="mt-2 py-2",
            )

        results = []
        all_ok = True

        for step_idx in range(8):
            wizard_state["steps"][str(step_idx)] = "running"
            # Live stepper + result-area update before the (possibly slow) step.
            set_progress((_running_alert(step_idx),))
            try:
                outcome = _execute_wizard_step(
                    step_idx, config, export_opts=export_opts
                )
                # A step that returns without raising has RUN; that is not the
                # same as having succeeded. Step 0 returns a warning alert when
                # no watchlist is enabled, step 3 when no genome downloaded,
                # and so on -- none of them raise. Marking those "done" made
                # the wizard announce "System is ready for offline deployment"
                # for a deployment with nothing to screen for.
                #
                # The outcome is already encoded in the returned alert's colour;
                # the loop simply discarded it.
                colour = getattr(outcome, "color", "success")
                if colour in ("warning", "danger", "info"):
                    wizard_state["steps"][str(step_idx)] = "warning"
                    results.append(
                        f"Step {step_idx + 1} ({_WIZARD_STEP_NAMES[step_idx]}): "
                        f"{_alert_text(outcome)}"
                    )
                    all_ok = False
                else:
                    wizard_state["steps"][str(step_idx)] = "done"
            except Exception as e:
                wizard_state["steps"][str(step_idx)] = "failed"
                results.append(
                    f"Step {step_idx + 1} ({_WIZARD_STEP_NAMES[step_idx]}) failed: {e}"
                )
                all_ok = False
                # Steps 1-2 are critical, abort on failure
                if step_idx in (1, 2):
                    results.append("Aborting: critical step failed.")
                    break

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

    # =========================================================================
    # Kraken2 Database Download button
    # =========================================================================

    @app.callback(
        Output("download-kraken-db-btn", "disabled"),
        Input("external-kraken-input", "value"),
        prevent_initial_call=False,
    )
    def toggle_kraken_download_btn(selected):
        """Enable the download button only when a database is selected."""
        return not bool(selected)

    # The worker serves no request, so a page from another computer is
    # refused by this main-process gate (C14 as extended on 2026-12-03).
    register_request_gate(
        app, button="download-kraken-db-btn", request="kraken-download-request",
        refusal_outputs=[Output("kraken-download-status", "children", allow_duplicate=True)],
        refuse_with=lambda refused: (refusal_alert(refused),),
    )

    @app.callback(
        Output("kraken-download-status", "children"),
        Output("kraken-download-result", "data"),
        Input("kraken-download-request", "data"),
        State("external-kraken-input", "value"),
        State("kraken-databases", "data"),
        State("app-config", "data"),
        prevent_initial_call=True,
        background=True,
        manager=background_callback_manager,
        running=[
            (Output("download-kraken-db-btn", "disabled"), True, False),
        ],
    )
    def download_kraken_database(set_progress, n_clicks, selected_db, databases, config):
        """Download the selected Kraken2 database (background worker).

        The worker runs in its own OS process, where the configuration
        service is not the app's, so it only downloads: the extracted path
        goes to ``kraken-download-result`` and the main-process
        ``finalize_kraken_download`` points the configuration at it, so the
        operator does not have to re-type a path they just downloaded
        (DB-6 of the database-path audit).
        """
        if not n_clicks or not selected_db:
            raise PreventUpdate

        if (config or {}).get("offline_mode"):
            return dbc.Alert(
                [
                    html.I(className="bi bi-cloud-slash me-2"),
                    "Offline mode is enabled. Transfer the species database "
                    "as part of the offline bundle instead of downloading.",
                ],
                color="warning",
            ), no_update

        db_info = (databases or {}).get(selected_db)
        if not db_info:
            return dbc.Alert(
                f"Database '{selected_db}' not found.", color="danger"
            ), no_update

        # The destination is a *parent* directory under which the
        # download function creates a per-database subdirectory.
        # Falling back to config["kraken_db"] (the existing DB path)
        # would extract on top of an already-installed database, so
        # we anchor at the GLOBAL <data_dir>/kraken2_databases/ (shared
        # across analyses, honouring --data-dir) regardless of what
        # kraken_db currently points to.
        from nanometa_live.core.utils.paths import NanometaPaths
        dest_dir = str(NanometaPaths.from_config(config or {}).kraken2_databases)

        try:
            from nanometa_live.core.utils.kraken_utils import download_kraken_database as _download
            # Belt and braces; the guard belongs on the capability too.
            offline = bool((config or {}).get("offline_mode"))
            success, message, extract_path = _download(db_info, dest_dir, offline)
            if success and extract_path:
                return no_update, {"path": extract_path, "message": message,
                                   "n": n_clicks}
            return dbc.Alert(
                [html.I(className="bi bi-x-circle me-2"), message],
                color="danger",
            ), no_update
        except Exception as e:
            logger.error(f"Kraken2 database download failed: {e}", exc_info=True)
            return dbc.Alert(f"Download failed: {e}", color="danger"), no_update

    @app.callback(
        Output("kraken-download-status", "children", allow_duplicate=True),
        Output("app-config", "data", allow_duplicate=True),
        Output("config-version", "data", allow_duplicate=True),
        Input("kraken-download-result", "data"),
        State("app-config", "data"),
        prevent_initial_call=True,
    )
    def finalize_kraken_download(result, tab_config):
        """Main-process finalizer of a download: the configuration service
        points ``kraken_db`` at the downloaded folder
        (``ConfigService.use_database``: checked as an Apply that edits the
        database, persisted to last-session.yaml), and this tab's copy
        follows; the next Start launches it. A refused folder is stated and
        nothing changes."""
        if not result or not result.get("path"):
            raise PreventUpdate
        refused = remote_refusal()
        if refused:
            return refusal_alert(refused), no_update, no_update
        from nanometa_live.app.utils.config_follow import config_service, held_for_tab
        service = config_service()
        changed = service.use_database(result["path"])
        if not changed.ok:
            refusal = changed.refusal
            return dbc.Alert(
                [html.I(className="bi bi-x-circle me-2"), result.get("message") or "",
                 html.Div(refusal.message, className="small mt-1")],
                color=refusal.level,
            ), no_update, no_update
        _title, sentence, level = changed.notice
        app_config, held = held_for_tab(service, tab_config)
        return dbc.Alert(
            [
                html.I(className="bi bi-check-circle me-2"),
                result.get("message") or "",
                html.Div(sentence, className="small text-muted mt-1"),
            ],
            color=level,
        ), app_config, held

    # The wizard Cancel button is now wired directly into run_all_wizard_steps
    # via cancel=[Input("wizard-cancel-btn", "n_clicks")]: clicking it actually
    # terminates the background run, and the running= clause re-enables the
    # Run-All button. The previous standalone cancel_wizard callback (which
    # only re-enabled the button without stopping the work) has been removed.

    logger.info("Preparation tab callbacks registered")
