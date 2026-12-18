"""CLI: generate the operator HTML report from a nanometanf results directory.

Runs the same self-contained report the dashboard exports -- classification,
pathogen screening + verdict, validation confirmation, QC, alerts, and links to
the bundled MultiQC / Nextflow reports -- WITHOUT launching the dashboard or any
server. Point it at a ``nextflow run`` output directory.

  nanometa-report --results results/Nanometa_Live_Analysis
  nanometa-report -r <outdir> -o ~/report --watchlist cdc_bioterrorism --offline

Pathogen screening needs a watchlist: pass ``--watchlist <id>`` (a built-in id
such as cdc_bioterrorism, clinical_pathogens, ...) so the threat section
populates. Without it the report still covers classification / validation / QC,
just with an empty pathogen screen. When the watchlist cannot be loaded the
report is still written, reads NOT SCREENED with the reason, and the command
exits with status 1.
"""

import argparse
import os
import sys


def _resolve_watchlist_ids(arg_value, results_dir):
    """Watchlist ids to enable: the --watchlist argument, or the run record.

    ``--watchlist none`` forces an unscreened report even when the run
    recorded watchlists. With no argument, the ids the run recorded in
    ``.nanometa.run.json`` are used (and announced), so the post-hoc report
    reproduces the run's own screen.
    """
    if arg_value is not None:
        if arg_value.strip().lower() == "none":
            return []
        return [w.strip() for w in arg_value.split(",") if w.strip()]

    from nanometa_live.core.workflow.backend_manager import BackendManager
    meta = BackendManager.read_run_metadata(results_dir) or {}
    recorded = [w for w in (meta.get("watchlists") or []) if w]
    if recorded:
        print(
            "Using the watchlists recorded by the run: "
            + ", ".join(recorded)
            + " (override with --watchlist, or --watchlist none)"
        )
    return recorded


def _parser() -> argparse.ArgumentParser:
    """The command's arguments."""
    parser = argparse.ArgumentParser(
        prog="nanometa-report",
        description="Generate the operator HTML report from a nanometanf results "
                    "directory (headless -- no dashboard).",
    )
    parser.add_argument("--results", "-r", required=True,
                        help="nanometanf results output directory (contains kraken2/, validation/, ...)")
    parser.add_argument("--output", "-o", default=None,
                        help="Directory to write the report bundle (default: <results>/report)")
    parser.add_argument("--config", "-c", default=None,
                        help="Optional config.yaml (analysis_name, offline_mode, ...)")
    parser.add_argument("--watchlist", "-w", default=None,
                        help="Comma-separated built-in watchlist id(s) to enable for "
                             "pathogen screening (e.g. cdc_bioterrorism). Default: the "
                             "watchlists recorded in the run's .nanometa.run.json, when "
                             "present. Pass 'none' to force an unscreened report.")
    parser.add_argument("--samples", default=None,
                        help="Comma-separated sample ids to include (default: all detected)")
    parser.add_argument("--offline", action="store_true",
                        help="Force a fully offline report (no plotly CDN fallback)")
    parser.add_argument("--no-raw", action="store_true",
                        help="Do not copy raw result files into the bundle")
    return parser


def _load_watchlist(config, watchlist_arg, results) -> None:
    """Load the project's watchlist into this process (read-only) and
    switch on the lists ``--watchlist`` names, or those the run recorded."""
    # The project's watchlist, read-only (plan 4d, decision 8b): the
    # project's state file is loaded and never written, so the lists this
    # command switches on below are for its own run only and cannot
    # overwrite the GUI's watchlist. The configuration's ``watchlist`` block
    # is read only for a project that has no state file yet. A load that
    # fails is stated by WatchlistInput below, which tries it again.
    from nanometa_live.core.watchlist.service import install_watchlist_service
    try:
        install_watchlist_service(config, read_only=True)
    except Exception as e:  # noqa: BLE001 -- stated with the report below
        print(f"Warning: the watchlist could not be loaded: {e}", file=sys.stderr)

    # Enable watchlist(s) so the pathogen-screening section populates -- the
    # report screens this process's WatchlistManager's active entries (handed
    # to the generator below). When no --watchlist is given, fall back to the
    # ids the run recorded in .nanometa.run.json, so a post-hoc report
    # reproduces the run's own screen instead of silently rendering NOT
    # SCREENED (2026-08-17 storage audit, finding R2).
    # The lists are switched on through the read-only service: in this
    # process's manager only, never in the state file.
    watchlist_ids = _resolve_watchlist_ids(watchlist_arg, results)
    if watchlist_ids:
        from nanometa_live.core.watchlist.service import get_watchlist_service
        service = get_watchlist_service()
        for wl in watchlist_ids:
            if service is None:
                print(f"Warning: could not enable watchlist '{wl}': the "
                      "watchlist was not loaded.", file=sys.stderr)
                continue
            outcome = service.set_list_enabled(wl, True)
            if not outcome.ok:
                print(f"Warning: could not enable watchlist '{wl}': "
                      f"{outcome.sentence}", file=sys.stderr)


def main():
    args = _parser().parse_args()

    results = os.path.abspath(os.path.expanduser(args.results))
    if not os.path.isdir(results):
        print(f"Results directory not found: {results}", file=sys.stderr)
        sys.exit(1)

    config = {}
    if args.config:
        if not os.path.exists(args.config):
            print(f"Config file not found: {args.config}", file=sys.stderr)
            sys.exit(1)
        import yaml
        with open(args.config) as f:
            config = yaml.safe_load(f) or {}
        # The project the app uses for the same file: its watchlist state and
        # taxid mappings are project files (as nanometa-prepare's
        # _use_project). Without it the screen read <data_dir>/mappings and
        # missed the mappings the Dashboard used (air-gapped rig, 2026-12-18).
        from nanometa_live.core.utils.paths import (
            resolve_project_dir, set_project_dir_env)
        config["project_dir"] = resolve_project_dir(
            None, config_path=args.config)
        set_project_dir_env(config["project_dir"])
    if args.offline:
        config["offline_mode"] = True
    config.setdefault("analysis_name",
                      os.path.basename(results.rstrip("/")) or "Nanometa Report")

    _load_watchlist(config, args.watchlist, results)

    output = (os.path.abspath(os.path.expanduser(args.output))
              if args.output else os.path.join(results, "report"))
    samples = [s.strip() for s in args.samples.split(",")] if args.samples else None

    from nanometa_live.core.export.report_generator import (
        ReportGenerator, WatchlistInput, not_screened_sentence)
    from nanometa_live.core.watchlist.watchlist_manager import get_watchlist_manager
    # This process's manager, loaded above from the project's state file. A
    # failed load is stated in the report and here, and the exit status is
    # 1; the report is still written.
    watchlist = WatchlistInput.from_manager(get_watchlist_manager(), config)
    generator = ReportGenerator(results, config)
    # In place: <output>/report.html, as before (the default <results>/report
    # is what the Reports page lists).
    report_path = generator.generate(
        output, watchlist=watchlist, samples=samples,
        include_raw=not args.no_raw, new_subfolder=False)
    print(f"Report written: {report_path}")
    if watchlist.load_error:
        print(not_screened_sentence(watchlist.load_error), file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
