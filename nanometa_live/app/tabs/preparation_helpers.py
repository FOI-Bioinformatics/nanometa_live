"""
Helper functions for the Preparation tab.

Extracted from preparation_tab.py so the registration function stays
focused on Dash callback declarations. These helpers are pure logic
(bundle export, taxid-mapping table builder, wizard-step dispatcher)
that do not capture the Dash ``app`` instance.
"""

import logging
from pathlib import Path

import dash_bootstrap_components as dbc
from dash import html

# An imported configuration is the session's until the app stops; boot reads
# only the file named with --config. One definition, shared with the CLI.
from nanometa_live.core.workflow.bundle_manager import IMPORT_RESTART_NOTE
from nanometa_live.core.workflow.preparation_records import PrepStage
from nanometa_live.core.workflow.bundle_import_marker import (
    EXPORT_WHAT, IMPORT_WHAT)
from nanometa_live.app.tabs import preparation_stage_runs as stage_runs
from nanometa_live.app.tabs.preparation_stage_runs import (
    busy_alert, locked, run_stages, stage_alert)

logger = logging.getLogger(__name__)


def _build_export_opts(directory, filename, pre_warm, containerization):
    """Bundle the Export-card selections into the dict step 7 forwards to
    ``_run_export``. Shared by the single-step and run-all wizard callbacks so
    the two entry points stay in lock-step.
    """
    return {
        "directory": directory,
        "filename": filename,
        "pre_warm": pre_warm,
        "containerization": containerization,
    }


def _run_export(config, filename=None, directory=None, pre_warm=True,
                containerization="conda", target_platform=None,
                progress_cb=None, replace=False):
    """Perform the actual bundle export. Returns an Alert component.

    ``progress_cb`` (a ``str -> None`` callable, usually wrapping a
    background callback's ``set_progress``) receives stage messages during
    the multi-minute export; ``target_platform`` is the container platform
    for docker/singularity pulls (default linux/amd64 in the manager).
    The export holds the installation's preparation lock as ``dash``
    (plan 4f, decision 3); a busy lock is stated and nothing is exported.
    An existing file is refused unless ``replace`` (decision 6).
    """
    from nanometa_live.core.workflow.bundle_manager import BundleExists

    try:
        export_dir = Path(directory) if directory else Path.home() / "Downloads"
        if not export_dir.exists():
            return dbc.Alert(
                f"Directory does not exist: {export_dir}",
                color="danger",
            )
        output_path = export_dir / (filename or "mobile_lab_bundle.tar.gz")
        return locked(config, EXPORT_WHAT, lambda: _export_alert(
            config, output_path, pre_warm, containerization, target_platform,
            progress_cb, replace), busy_alert)
    except BundleExists as exists:
        # Refused before any work: nothing was staged or written.
        return dbc.Alert(exists.sentence, color="danger")
    except Exception as e:
        logger.error(f"Export failed: {e}", exc_info=True)
        return dbc.Alert(f"Export failed: {e}", color="danger")


def _export_alert(config, output_path, pre_warm, containerization,
                  target_platform, progress_cb, replace):
    """Export the bundle to ``output_path``; its outcome as an Alert."""
    from nanometa_live.core.workflow.bundle_manager import BundleManager

    manager = BundleManager()
    result = manager.export_bundle(
        str(output_path),
        config,
        pipeline_path=_pipeline_path_from_config(config),
        pre_warm_conda_envs=bool(pre_warm),
        containerization=containerization or "conda",
        target_platform=target_platform,
        progress_cb=progress_cb,
        replace=bool(replace),
    )
    path = result.path
    size_mb = path.stat().st_size / (1024 * 1024)
    summary = (
        f"Bundle exported: {path} ({size_mb:.1f} MB) "
        f"-- engine: {containerization or 'conda'}"
    )

    # A produced bundle can still be incomplete (skipped container
    # pull, failed pre-warm). Green only when the export recorded no
    # warnings; otherwise amber with the warnings listed, so the
    # operator learns on the BUILD machine, not offline in the field.
    if result.warnings:
        return dbc.Alert(
            [
                html.I(className="bi bi-exclamation-triangle me-2"),
                html.Strong(summary),
                html.Div(
                    "The bundle may be incomplete -- review before "
                    "shipping:",
                    className="mt-2",
                ),
                html.Ul(
                    [html.Li(w, className="small") for w in result.warnings]
                ),
            ],
            color="warning",
        )

    return dbc.Alert([
        html.I(className="bi bi-check-circle me-2"),
        summary,
    ], color="success")


def _import_space_refusal(bundle_path, home):
    """The early error of an import whose bundle needs more free space than
    ``home`` has (three times the bundle's size), or None. A free-space
    reading that fails lets the import go ahead."""
    import shutil

    from nanometa_live.core.workflow.bundle_manager import human_size
    try:
        bundle_size = Path(bundle_path).stat().st_size
        free = shutil.disk_usage(home).free
    except OSError as e:
        logger.debug(f"Import space preflight skipped: {e}")
        return None
    if free >= bundle_size * 3:
        return None
    return {
        "success": False,
        "color": "danger",
        "early_error": (
            f"Not enough free space to import: the bundle is "
            f"{human_size(bundle_size)} and unpacking needs roughly "
            f"{human_size(bundle_size * 3)}, but only "
            f"{human_size(free)} is free at {home}. Free up space "
            "and try again."
        ),
    }


def _run_import(bundle_path, kraken_db_path, force, config, on_start=None):
    """Import a bundle in Dash's worker; the result dict the finalize reads.

    The data home is resolved the way the export resolves it (from the app
    configuration, not the environment default: a configuration loaded after
    launch with another ``data_dir`` made export read one tree and import
    write another; 2026-08-27 audit, GUI finding 13). The import holds the
    installation's preparation lock as ``dash`` (plan 4f, decision 3); a busy
    lock is an early error with the holder's sentence. ``on_start()`` is
    called once the checks passed, before the import starts.
    """
    if not bundle_path:
        return {"success": False, "color": "warning",
                "early_error": "Please provide a bundle path."}
    if not kraken_db_path:
        return {"success": False, "color": "warning",
                "early_error": "Please provide the Kraken2 database path."}
    if not Path(bundle_path).exists():
        return {"success": False, "color": "danger",
                "early_error": f"Bundle not found: {bundle_path}"}
    from nanometa_live.core.utils.paths import NanometaPaths
    home = str(NanometaPaths.from_config(config or {}).data_dir)
    # A gzip bundle expands well beyond its file size once extracted and
    # copied: stop early rather than fail mid-extract.
    refused = _import_space_refusal(bundle_path, home)
    if refused is not None:
        return refused

    def _import():
        from nanometa_live.core.workflow.bundle_manager import BundleManager
        if on_start is not None:
            on_start()
        result = BundleManager().import_bundle(
            bundle_path, kraken_db_path, nanometa_home=home,
            force=bool(force), holder=stage_runs.HOLDER)
        if force:
            result.setdefault("warnings", []).append(
                "Import was FORCED past non-fatal problems; review the "
                "warnings above before trusting this installation.")
        return result

    def _busy(sentence):
        return {"success": False, "color": "warning", "early_error": sentence}

    try:
        return locked(config, IMPORT_WHAT, _import, _busy)
    except Exception as e:
        logger.error(f"Import failed: {e}", exc_info=True)
        return {"success": False, "exception": str(e)}


def _pipeline_path_from_config(config):
    """The local pipeline checkout hinted by the config, or None.

    Strips the ``local:`` prefix; ``remote:`` sources carry no local
    checkout to hand to the exporter.
    """
    source = config.get("pipeline_source")
    if not isinstance(source, str) or not source:
        return None
    if source.startswith("remote:"):
        return None
    if source.startswith("local:"):
        source = source.split(":", 1)[1]
    return source

def _render_import_result(result):
    """Render the import outcome from the worker's result dict into an Alert.

    Pure (no I/O, no singleton mutation) so the background-import split can call
    it from the main-process finalize callback and so it is unit-testable. The
    dict is one of:
      - ``{"early_error": msg, "color": ...}``  -- a pre-import validation stop
      - ``{"exception": msg}``                  -- the import raised
      - ``{"success": True, ...manager result}``
      - ``{"success": False, "warnings": [...]}`` -- the manager refused

    Offline-mode activation is NOT done here -- that is a main-process side
    effect handled by the finalize callback, since a background worker cannot
    re-init the live singletons.
    """
    if result.get("early_error"):
        return dbc.Alert(
            result["early_error"], color=result.get("color", "warning")
        )
    if result.get("exception"):
        return dbc.Alert(f"Import failed: {result['exception']}", color="danger")

    if not result.get("success"):
        # The manager's own diagnostics (platform mismatch, checksum failure,
        # unsupported version, ...).
        detail = "; ".join(result.get("warnings", [])) or "see logs"
        return dbc.Alert(f"Import failed: {detail}", color="danger")

    return dbc.Alert(_import_success_children(result), color="success")




def _import_success_children(result):
    """Build the body of the success Alert: header, action-required items, the
    DB-hash regenerate button, warnings, and the next-steps line.
    """
    children = [
        html.I(className="bi bi-check-circle me-2"),
        html.Strong("Bundle imported. Offline mode activated."),
    ]
    # Setup that is not yet complete (action required) -- surface prominently so
    # the operator does not read "activated" as "ready to run".
    action_needed = []
    if result.get("kraken_db_unset"):
        action_needed.append(
            "Set the Kraken2 database path before starting analysis "
            "(it is transferred separately from the bundle)."
        )
    if result.get("plugins_empty"):
        action_needed.append(
            "Bundled Nextflow plugins are missing; re-export from a machine "
            "with the plugins cached, or the offline run will fail when "
            "Nextflow probes the online plugin registry."
        )
    if result.get("db_hash_mismatch"):
        action_needed.append(
            "The bundled taxid mappings were built for a different Kraken2 "
            "database; point the Kraken2 database path at the one the bundle "
            "was built for, or click 'Regenerate mappings for this database' "
            "below to rebuild them here. Otherwise the readiness check and the "
            "run will not find the mappings."
        )
    if action_needed:
        children.append(
            dbc.Alert(
                [html.Strong("Action required: ")]
                + [html.Div(a, className="small") for a in action_needed],
                color="warning",
                className="mt-2 mb-2",
            )
        )
    # One-click recovery for a DB-hash mismatch (background callback
    # `regenerate_mappings`, result rendered in `regenerate-mappings-result`).
    if result.get("db_hash_mismatch"):
        children.append(
            dbc.Button(
                [html.I(className="bi bi-arrow-repeat me-2"),
                 "Regenerate mappings for this database"],
                id="regenerate-mappings-btn",
                color="warning",
                size="sm",
                className="mt-1 mb-2",
            )
        )
    if result.get("config_path"):
        # Boot reads the file given with --config, never last-session.yaml
        # (plan 4b, Task 10).
        children.append(html.Div(
            IMPORT_RESTART_NOTE.format(path=result["config_path"]),
            className="small mt-1",
        ))
    if result.get("warnings"):
        children.append(html.Br())
        children.append(html.Strong("Warnings: "))
        children.extend([html.Span(w + "; ") for w in result["warnings"]])
    children.append(html.Hr(className="my-2"))
    children.append(html.Div([
        html.Strong("Next steps: "),
        "open the Watchlist & Preparation tab, run the Readiness checklist to "
        "confirm everything is green, then click Start Analysis.",
    ], className="small"))
    return children


def _render_verify_result(result):
    """Render a ``BundleManager.verify_bundle`` report into an Alert.

    Pure (no I/O) so the background verify callback and tests share it.
    Blockers are what would stop an unforced import; warnings ride along
    either way. A clean report is the green light to run the real import.
    """
    result = result or {}
    blockers = [
        b.get("message", str(b)) if isinstance(b, dict) else str(b)
        for b in result.get("blockers", [])
    ]
    warnings = list(result.get("warnings", []))
    if result.get("exception"):
        return dbc.Alert(
            f"Verify failed: {result['exception']}", color="danger"
        )
    if blockers or not result.get("success", False):
        detail = blockers or warnings or ["see logs"]
        return dbc.Alert(
            [
                html.I(className="bi bi-x-octagon me-2"),
                html.Strong("This bundle would NOT import cleanly:"),
                html.Ul([html.Li(m, className="small") for m in detail]),
                html.Div(
                    "Fix the issues (usually: re-transfer or re-export the "
                    "bundle) before importing.",
                    className="small",
                ),
            ],
            color="danger",
        )
    if warnings:
        return dbc.Alert(
            [
                html.I(className="bi bi-exclamation-triangle me-2"),
                html.Strong("Bundle is importable, with warnings:"),
                html.Ul([html.Li(w, className="small") for w in warnings]),
            ],
            color="warning",
        )
    return dbc.Alert(
        [
            html.I(className="bi bi-check-circle me-2"),
            "Bundle verified: safe to import.",
        ],
        color="success",
    )


def _regenerate_mappings(config, watchlist_entries=None):
    """Rebuild the taxonomy index + taxid mappings for the configured Kraken2
    database.

    Recovers from a bundle imported against a different database (db_hash
    mismatch): the bundled mappings are keyed by the *bundle's* DB hash, so
    readiness and the run cannot find them. Rebuilding here writes them under
    ``{local_db_hash}_*`` in ``<home>/mappings`` where those consumers look.

    ``watchlist_entries`` is the ``watchlist-entries-snapshot`` payload; it is
    forwarded to MobileLabPreparer so this works in a background worker where
    the WatchlistManager singleton is empty. The stages run under the
    installation's preparation lock and write their records. Returns a
    dbc.Alert coloured by the records' levels.
    """
    import shutil

    db_path = (config or {}).get("kraken_db", "")
    if not db_path:
        return dbc.Alert(
            "No Kraken2 database configured; set the database path before "
            "regenerating mappings.",
            color="danger",
        )

    # Building the taxonomy index needs the database's inspect.txt; when it is
    # absent it is generated with kraken2-inspect. On an air-gapped field
    # machine with neither present, regeneration cannot proceed -- fail with
    # clear guidance rather than leaving stale, mis-keyed mappings in place.
    if not (Path(db_path) / "inspect.txt").exists() and not shutil.which(
        "kraken2-inspect"
    ):
        return dbc.Alert(
            [
                html.Strong("Cannot regenerate mappings: "),
                "the database has no inspect.txt and kraken2-inspect is not "
                "installed, so the taxonomy index cannot be built. Install "
                "kraken2 (which provides kraken2-inspect) on this machine, or "
                "ship an inspect.txt alongside the database, then retry.",
            ],
            color="danger",
        )

    try:
        # Run alone, each stage redoes its work for the local database hash;
        # verify_db also generates inspect.txt when it is missing.
        run = run_stages(
            config,
            (PrepStage.VERIFY_DB, PrepStage.BUILD_INDEX,
             PrepStage.GENERATE_MAPPINGS),
            what="Regenerate mappings", watchlist_entries=watchlist_entries,
        )
    except Exception as e:
        logger.error(f"Mapping regeneration failed: {e}", exc_info=True)
        return dbc.Alert(f"Regeneration failed: {type(e).__name__} (see the "
                         "log).", color="danger")
    return stage_alert(
        run,
        ok_tail="Re-run the Readiness checklist to confirm the 'Database "
                "index' and 'Taxid mappings' checks now pass.")


def _render_genome_import_result(result):
    """Render the four genome-import outputs from a worker result dict.

    Returns ``(result_alert, unrecognized_data, mapping_area_style,
    mapping_table_children)``. Pure (no I/O, no singleton mutation) so the
    background genome-import workers and the main-process finalize share it and
    it stays unit-testable. Shapes handled: ``early`` (a pre-import validation
    stop), ``error`` (the import raised), a ``mapped`` import, and a
    directory/archive import that may leave files needing manual taxid mapping.
    """
    early = result.get("early")
    if early:
        return (
            dbc.Alert(early["message"], color=early.get("color", "warning")),
            [], {"display": "none"}, [],
        )
    if result.get("error"):
        return (
            dbc.Alert(f"Import failed: {result['error']}", color="danger"),
            [], {"display": "none"}, [],
        )

    imported = result.get("imported", 0)
    if result.get("source") == "mapped":
        skipped = result.get("skipped", 0)
        return (
            dbc.Alert(
                f"Imported {imported} mapped genome(s). {skipped} skipped.",
                color="success" if imported > 0 else "warning",
            ),
            [], {"display": "none"}, [],
        )

    unrecognized = result.get("unrecognized") or []
    alert = dbc.Alert(
        f"Imported {imported} genome(s). "
        + (
            f"{len(unrecognized)} file(s) need manual taxid mapping."
            if unrecognized else "All files recognized."
        ),
        color="success" if not unrecognized else "info",
    )
    if unrecognized:
        return (
            alert, unrecognized, {"display": "block"},
            _build_mapping_table(unrecognized),
        )
    return alert, [], {"display": "none"}, []


def _build_mapping_table(unrecognized):
    """Build a table of unrecognized files for manual taxid mapping."""
    rows = []
    for i, entry in enumerate(unrecognized):
        rows.append(
            dbc.Row([
                dbc.Col(
                    html.Small(entry["filename"], className="text-truncate"),
                    md=7,
                    className="d-flex align-items-center",
                ),
                dbc.Col(
                    dbc.Input(
                        id={"type": "genome-taxid-input", "index": i},
                        type="number",
                        placeholder="Database ID",
                        size="sm",
                    ),
                    md=5,
                ),
            ], className="mb-1 g-2")
        )
    return rows

def _alert_text(component) -> str:
    """Flatten an alert's visible text, for summarising a step's outcome."""
    if isinstance(component, str):
        return component
    if isinstance(component, (list, tuple)):
        return " ".join(_alert_text(c) for c in component).strip()
    children = getattr(component, "children", None)
    return _alert_text(children).strip() if children is not None else ""


#: What the wizard's lock record names (``PreparationBusy``'s sentence).
WIZARD_WHAT = "Deploy Offline wizard"


class WizardStepBusy(Exception):
    """A wizard step refused because another preparation holds the lock;
    the message is the refusal's sentence."""

    @property
    def sentence(self) -> str:
        return str(self)


#: Wizard step -> (its stages, skip what is already done), the skip as the
#: steps had it before they ran on the stage entry points.
_WIZARD_STAGES = {
    1: ((PrepStage.VERIFY_DB,), False),
    2: ((PrepStage.BUILD_INDEX, PrepStage.GENERATE_MAPPINGS), True),
    3: ((PrepStage.DOWNLOAD_GENOMES,), True),
    4: ((PrepStage.BUILD_BLAST_DBS,), True),
    5: ((PrepStage.CACHE_TAXONOMY,), False),
    6: ((PrepStage.READINESS_CHECK,), False),
}


def _execute_wizard_step(step_idx, config, export_opts=None,
                         watchlist_entries=None):
    """Execute a wizard step and return result component.

    ``export_opts`` (used only by step 7) carries the operator's Export-card
    selections -- ``directory``, ``filename``, ``pre_warm``,
    ``containerization`` -- so the guided wizard exports with the same engine
    and pre-warm choice as the manual Export button instead of silently
    defaulting to conda + ~/Downloads.

    ``watchlist_entries`` is the ``watchlist-entries-snapshot`` payload;
    background workers pass it because their WatchlistManager singleton is
    empty (step 0 would otherwise report "no watchlist enabled" for a fully
    configured deployment).
    """
    # Step 0: Watchlist selection (informational)
    if step_idx == 0:
        try:
            if watchlist_entries is not None:
                count = len([
                    e for e in watchlist_entries if e.get("enabled", True)
                ])
            else:
                from nanometa_live.core.watchlist.watchlist_manager import (
                    get_watchlist_manager,
                )
                wm = get_watchlist_manager()
                active = wm.get_active_entries()
                count = len(active) if active else 0
            if count == 0:
                return dbc.Alert(
                    [html.I(className="bi bi-exclamation-triangle me-2"),
                     "No watchlist entries enabled. Enable pathogens in the Watchlist & Preparation tab first."],
                    color="warning", className="mt-2 py-2",
                )
            return dbc.Alert(
                [html.I(className="bi bi-check-circle me-2"),
                 f"{count} watchlist entries active and ready for deployment."],
                color="success", className="mt-2 py-2",
            )
        except Exception as e:
            return dbc.Alert(
                [html.I(className="bi bi-info-circle me-2"),
                 f"Could not load watchlist manager: {e}"],
                color="info", className="mt-2 py-2",
            )

    # Steps 1 to 6 are preparation stages: they run through the stage entry
    # points under the installation's lock, write their records and are
    # shown by the records' levels and sentences (F7).
    if step_idx in _WIZARD_STAGES:
        stages, skip_existing = _WIZARD_STAGES[step_idx]
        run = run_stages(config, stages, what=WIZARD_WHAT,
                         watchlist_entries=watchlist_entries,
                         skip_existing=skip_existing)
        if run.busy:
            # The step did not run: its state must not change.
            raise WizardStepBusy(run.busy)
        return stage_alert(run)

    # Step 7: Export bundle, honoring the Export-card selections when the
    # caller wired them (falls back to conda + ~/Downloads + pre-warm off).
    if step_idx == 7:
        opts = export_opts or {}
        return _run_export(
            config,
            filename=opts.get("filename"),
            directory=opts.get("directory"),
            pre_warm=bool(opts.get("pre_warm", False)),
            containerization=opts.get("containerization") or "conda",
        )

    raise ValueError(f"Unknown wizard step: {step_idx}")
