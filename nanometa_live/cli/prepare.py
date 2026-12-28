"""
CLI entry point for offline deployment preparation.

Provides six subcommands:
  doctor  - Config-free sanity check of a fresh install (Nextflow, conda, pipeline).
  deploy  - Run full MobileLabPreparer pipeline with console progress.
  check   - Run ReadinessChecker only, print pass/fail table.
  export  - Export an offline bundle from a prepared ~/.nanometa.
  verify  - Check a bundle without installing anything.
  import  - Import a portable bundle via BundleManager.
"""

import argparse
import contextlib
import os
import shutil
import subprocess
import sys
import textwrap

# Re-exported so callers (and tests) can keep patching prepare._verify; the
# implementation moved to verify_bundle_cmd for the file-size ratchet.
from nanometa_live.cli.verify_bundle_cmd import _verify  # noqa: E402,F401
from pathlib import Path

# Doctor lives in its own module (code-size gate); prepare re-exports what
# its tests and the dispatch table use.
from nanometa_live.cli.doctor import (  # noqa: E402,F401
    _BOLD, _CYAN, _DIM, _GREEN, _RED, _RESET, _YELLOW,
    _doctor, _doctor_check_nf_schema_plugin, _java_runtime_available,
    default_pipeline_checkout, nextflow_runtime_cached, nf_schema_pin,
    nf_schema_plugin_status,
)


def _print_export_outcome(export_result):
    """Report an export's outcome, surfacing its warnings.

    A bundle can be produced successfully while still being incomplete
    (skipped container pull, failed pre-warm); unconditional green here
    is what hid those from the operator (2026-08-27 audit).
    """
    path = export_result.path
    size_mb = path.stat().st_size / (1024 * 1024)
    if export_result.warnings:
        print(
            f"{_YELLOW}Bundle exported WITH WARNINGS: {path} "
            f"({size_mb:.1f} MB){_RESET}"
        )
        for w in export_result.warnings:
            print(f"{_YELLOW}  - {w}{_RESET}")
        print(
            f"{_YELLOW}The bundle may be incomplete -- review the warnings "
            f"before shipping it to the field.{_RESET}"
        )
    else:
        print(f"{_GREEN}Bundle exported: {path} ({size_mb:.1f} MB){_RESET}")


def _progress_bar(pct, width=30):
    filled = int(width * pct / 100)
    bar = "#" * filled + "-" * (width - filled)
    return f"[{bar}] {pct:5.1f}%"


def _ensure_data_dirs(args):
    """Create the per-installation directory layout.

    Previously only ``app.py`` called ``ensure_dirs()``, so on an install
    where the GUI had never been launched every CLI subcommand operated on
    directories that did not exist -- ``check`` in particular reported
    CRITICAL failures whose real cause was "the GUI was never started".
    Called for every subcommand; it is idempotent.
    """
    from nanometa_live.core.utils.paths import NanometaPaths

    home = getattr(args, "home", None)
    try:
        if home:
            paths = NanometaPaths.from_data_dir(home)
        else:
            from nanometa_live.core.utils.paths import get_data_dir_from_env
            paths = NanometaPaths.from_data_dir(get_data_dir_from_env())
        paths.ensure_dirs()
    except OSError as e:
        print(
            f"{_YELLOW}Could not create the Nanometa data directories: {e}"
            f"{_RESET}",
            file=sys.stderr,
        )


def _use_project(args, config):
    """Resolve the project as the app does for the same ``--config``
    (``--project`` > ``NANOMETA_PROJECT_DIR`` > the file's own folder when it
    names it, as an imported home does > ``~/nanometa-projects/<name>``),
    set it in the environment and in ``config``.

    The taxid mappings and the database index are project files: the
    preparer's writers and the readiness rows resolve them through the
    environment, the export through ``config``. Without this a CLI
    preparation wrote ``<data_dir>/mappings``, which neither the GUI nor the
    export reads.
    """
    from nanometa_live.core.utils.paths import (
        resolve_project_dir,
        set_project_dir_env,
    )

    # The file's path only, as the app passes it: with the loaded
    # configuration the analysis name (which create_default_config always
    # writes) would name another project than the GUI's for the same file.
    project = resolve_project_dir(
        getattr(args, "project", None), config_path=args.config)
    set_project_dir_env(project)
    config["project_dir"] = project
    return project


def _switch_on_watchlists(config, names):
    """Switch the named watchlists on in the project's watchlist, through
    the watchlist service (which writes the project's state file), so the
    preparation and the bundle cover them and the GUI shows them on. A name
    the project's folders do not hold stops the command before any work."""
    from nanometa_live.core.watchlist.service import install_watchlist_service

    service = install_watchlist_service(config)
    for name in [n.strip() for n in names.split(",") if n.strip()]:
        outcome = service.set_list_enabled(name, True)
        if not outcome.ok:
            print(f"{_RED}{outcome.sentence}{_RESET}", file=sys.stderr)
            sys.exit(1)
        print(f"{_DIM}Watchlist switched on: {name}{_RESET}")


def _deploy(args):
    """Run full preparation pipeline."""
    import yaml
    from nanometa_live.core.utils.paths import NanometaPaths
    from nanometa_live.core.workflow.mobile_lab_preparer import MobileLabPreparer
    from nanometa_live.core.workflow.preparation_records import run_succeeded
    from nanometa_live.core.workflow.preparation_runs import record_writer
    from nanometa_live.core.workflow.preparation_state import (
        PreparationBusy, preparation_lock)

    config_path = args.config
    if not os.path.exists(config_path):
        print(f"{_RED}Config file not found: {config_path}{_RESET}", file=sys.stderr)
        sys.exit(1)

    with open(config_path) as f:
        config = yaml.safe_load(f) or {}

    # Override kraken_db if provided
    if args.db:
        config["kraken_db"] = args.db

    project = _use_project(args, config)
    _refuse_existing_output(args.output, getattr(args, "replace", False))
    if args.watchlists:
        _switch_on_watchlists(config, args.watchlists)

    print(f"{_BOLD}Nanometa Live - Offline Deployment Preparation{_RESET}")
    print(f"{_DIM}Config: {config_path}{_RESET}")
    print(f"{_DIM}Project: {project}{_RESET}")
    if args.db:
        print(f"{_DIM}Kraken2 DB: {args.db}{_RESET}")
    print()

    def progress_callback(progress):
        stage_bar = _progress_bar(progress.stage_progress, 20)
        detail = progress.stage_detail or ""
        # Clear line and print in-place
        sys.stdout.write(
            f"\r{_CYAN}[{progress.stage_index + 1}/{progress.total_stages}]{_RESET} "
            f"{progress.stage_label}  {stage_bar}  "
            f"{_DIM}{detail[:40]:<40}{_RESET}"
        )
        sys.stdout.flush()

    nanometa_home = args.home or None
    preparer = MobileLabPreparer(
        config=config,
        nanometa_home=nanometa_home,
        progress_callback=progress_callback,
    )

    # One preparation at a time per installation (D3): the lock is taken as
    # "cli" and each stage's record is written as it is produced (a failed
    # write is logged, as in Dash and /v2), so the GUI shows this run too.
    paths = NanometaPaths.from_config(config)
    data_dir = Path(nanometa_home) if nanometa_home else paths.data_dir
    try:
        with preparation_lock(data_dir, "cli", "nanometa-prepare deploy"):
            ran = preparer.run_all(
                skip_existing=not args.no_skip,
                on_record=record_writer(config))
    except PreparationBusy as busy:
        print(f"{_RED}{busy.sentence}{_RESET}", file=sys.stderr)
        sys.exit(1)
    print()  # newline after progress
    print()

    success = run_succeeded(ran)
    _print_records(ran, success)

    if args.output and success:
        _deploy_export(args, config, nanometa_home)
    sys.exit(0 if success else 1)


def _deploy_export(args, config, nanometa_home):
    """Export the bundle ``deploy --output`` asked for."""
    from nanometa_live.core.workflow.bundle_manager import BundleManager

    print(f"\n{_CYAN}Exporting bundle to {args.output}...{_RESET}")
    export_result = _export_or_exit(
        BundleManager(), args.output, config, nanometa_home=nanometa_home,
        replace=getattr(args, "replace", False))
    _print_export_outcome(export_result)


_LEVEL_COLOURS = {"done": _GREEN, "skipped": _DIM, "warnings": _YELLOW,
                  "cancelled": _YELLOW, "failed": _RED}


def _print_records(ran, success):
    """The run's outcome and each stage's record: its name, level, sentence
    and details (a failed readiness row with its reason when the reason names
    no path; the full reason is in the log)."""
    from nanometa_live.core.workflow.preparation_records import (
        STAGE_LABELS, PrepStage)

    if success:
        print(f"{_GREEN}{_BOLD}Preparation completed.{_RESET}")
    else:
        print(f"{_RED}{_BOLD}Preparation failed.{_RESET}")
    for record in ran:
        colour = _LEVEL_COLOURS.get(record.level, "")
        label = STAGE_LABELS[PrepStage(record.stage)]
        print(f"  {colour}[{record.level}]{_RESET} {label}: {record.sentence}")
        for detail in record.details:
            print(f"      - {detail}")


def _check(args):
    """Run readiness check only."""
    import yaml
    from nanometa_live.core.workflow.readiness_checker import (
        ReadinessChecker,
        Severity,
    )

    config_path = args.config
    if not os.path.exists(config_path):
        print(f"{_RED}Config file not found: {config_path}{_RESET}", file=sys.stderr)
        sys.exit(1)

    with open(config_path) as f:
        config = yaml.safe_load(f) or {}

    if args.db:
        config["kraken_db"] = args.db
    _use_project(args, config)

    print(f"{_BOLD}Nanometa Live - Readiness Check{_RESET}")
    print()

    checker = ReadinessChecker()
    nanometa_home = args.home or None
    report = checker.check_readiness(config, nanometa_home)

    # Print table
    severity_icons = {
        Severity.CRITICAL: f"{_RED}CRIT{_RESET}",
        Severity.WARNING: f"{_YELLOW}WARN{_RESET}",
        Severity.INFO: f"{_DIM}INFO{_RESET}",
    }

    for check in report.checks:
        icon = severity_icons.get(check.severity, "    ")
        if check.passed:
            status = f"{_GREEN}PASS{_RESET}"
        else:
            status = f"{_RED}FAIL{_RESET}"
        print(f"  {icon}  {status}  {check.name:<25} {check.message}")
        if check.details and not check.passed:
            print(f"              {_DIM}{check.details}{_RESET}")

    summary = report.summary()
    print()
    print(
        f"  {summary['passed']}/{summary['total']} checks passed, "
        f"{summary['critical_failures']} critical failures, "
        f"{summary['warnings']} warnings"
    )

    if report.ready:
        print(f"\n{_GREEN}{_BOLD}System is ready for offline operation.{_RESET}")
    else:
        print(f"\n{_RED}{_BOLD}System is NOT ready. Resolve critical failures above.{_RESET}")

    sys.exit(0 if report.ready else 1)


#: An existing bundle file, in the command line's words: it offers the
#: replace the command line can do (plan 4f, decision 6).
CLI_BUNDLE_EXISTS = (
    "A file named {name} already exists in {folder}. "
    "Choose another name or use --replace to replace it."
)


def _exists_sentence(path) -> str:
    path = Path(path)
    return CLI_BUNDLE_EXISTS.format(name=path.name, folder=path.parent)


def _refuse_existing_output(output, replace):
    """End the command with exit code 1 when ``output`` exists and
    ``--replace`` was not given; ``deploy`` asks before it prepares."""
    if output and os.path.exists(output) and not replace:
        print(f"{_RED}{_exists_sentence(os.path.abspath(output))}{_RESET}",
              file=sys.stderr)
        sys.exit(1)


@contextlib.contextmanager
def _cli_lock(data_dir, what):
    """Hold the installation's preparation lock as ``cli`` (plan 4f,
    decision 3); a busy lock is stated on stderr and ends the command with
    exit code 1."""
    from nanometa_live.core.workflow.preparation_state import (
        PreparationBusy, preparation_lock)

    try:
        with preparation_lock(Path(data_dir), "cli", what):
            yield
    except PreparationBusy as busy:
        print(f"{_RED}{busy.sentence}{_RESET}", file=sys.stderr)
        sys.exit(1)


def _export_or_exit(bm, output, config, *, nanometa_home=None, replace=False,
                    **kwargs):
    """``bm.export_bundle`` under the installation's preparation lock; an
    existing file at ``output`` (without ``replace``) and a busy lock are
    stated on stderr and end the command with exit code 1 (the export
    refuses the file before any work)."""
    from nanometa_live.core.utils.paths import NanometaPaths
    from nanometa_live.core.workflow.bundle_import_marker import EXPORT_WHAT
    from nanometa_live.core.workflow.bundle_manager import BundleExists

    data_dir = (Path(nanometa_home) if nanometa_home
                else NanometaPaths.from_config(config).data_dir)
    try:
        with _cli_lock(data_dir, EXPORT_WHAT):
            return bm.export_bundle(output, config, nanometa_home=nanometa_home,
                                    replace=replace, **kwargs)
    except BundleExists as exists:
        print(f"{_RED}{_exists_sentence(exists.path)}{_RESET}", file=sys.stderr)
        sys.exit(1)


def _export(args):
    """Export an offline bundle from an already-prepared ~/.nanometa.

    Mirrors the GUI Preparation tab's Export Bundle action without running
    the preparer first. Use this when ~/.nanometa already contains downloaded
    genomes, BLAST DBs, mappings, and watchlists from a prior deploy.
    """
    import platform
    import yaml
    from nanometa_live.core.workflow.bundle_manager import BundleManager

    if not os.path.exists(args.config):
        print(f"{_RED}Config file not found: {args.config}{_RESET}", file=sys.stderr)
        sys.exit(1)

    with open(args.config) as f:
        config = yaml.safe_load(f) or {}

    if args.db:
        config["kraken_db"] = args.db
    project = _use_project(args, config)

    pre_warm = bool(args.pre_warm) and not bool(args.no_pre_warm)
    containerization = args.containerization or "conda"

    pipeline_path = args.pipeline
    if pipeline_path is None:
        # Fall back to a local pipeline_source from the config, but only
        # if it resolves to a directory that contains main.nf.
        pipeline_source = config.get("pipeline_source", "")
        if (
            isinstance(pipeline_source, str)
            and not pipeline_source.startswith(("remote:", "https://", "git@"))
            and os.path.isdir(pipeline_source)
        ):
            pipeline_path = pipeline_source

    needs_pipeline = (
        (containerization == "conda" and pre_warm)
        or containerization in ("docker", "singularity")
    )
    if needs_pipeline and not pipeline_path:
        print(
            f"{_RED}--containerization {containerization} requires "
            f"--pipeline pointing to a local nanometanf checkout "
            f"(config.pipeline_source did not resolve to a local "
            f"directory).{_RESET}",
            file=sys.stderr,
        )
        sys.exit(1)

    from nanometa_live.core.workflow.bundle_manager import (
        _DEFAULT_TARGET_PLATFORM,
    )
    target_platform = (
        getattr(args, "target_platform", None) or _DEFAULT_TARGET_PLATFORM
    )

    print(f"{_BOLD}Nanometa Live - Export Offline Bundle{_RESET}")
    print(f"  Output: {args.output}")
    print(f"  Project: {project}")
    print(f"  Containerization: {containerization}")
    if containerization == "conda":
        print(f"  Pre-warm conda envs: {'YES' if pre_warm else 'no'}")
        if pre_warm:
            print(
                f"  {_YELLOW}Build platform: {platform.system()} "
                f"{platform.machine()}. Field machine must match.{_RESET}"
            )
    elif containerization == "docker":
        print(
            f"  {_CYAN}Docker mode: pulls + saves {target_platform} images. "
            f"Field machine needs Docker installed.{_RESET}"
        )
    elif containerization == "singularity":
        print(
            f"  {_CYAN}Singularity mode: pulls {target_platform} .sif files. "
            f"Field machine must be Linux with Apptainer/Singularity.{_RESET}"
        )
    if pipeline_path:
        print(f"  Pipeline source: {pipeline_path}")
    print()

    bm = BundleManager()
    nanometa_home = args.home or None
    export_result = _export_or_exit(
        bm,
        args.output,
        config,
        nanometa_home=nanometa_home,
        pre_warm_conda_envs=pre_warm,
        pipeline_path=pipeline_path,
        containerization=containerization,
        target_platform=target_platform,
        replace=getattr(args, "replace", False),
    )
    _print_export_outcome(export_result)
    sys.exit(0)


def _import_bundle(args):
    """Import a portable bundle."""
    from nanometa_live.core.workflow.bundle_manager import BundleManager

    bundle_path = args.bundle
    if not os.path.exists(bundle_path):
        print(f"{_RED}Bundle not found: {bundle_path}{_RESET}", file=sys.stderr)
        sys.exit(1)

    if not args.db:
        print(f"{_RED}--db is required for import (local Kraken2 DB path){_RESET}", file=sys.stderr)
        sys.exit(1)

    if getattr(args, "config", None):
        _refuse_visible_run(args)

    print(f"{_BOLD}Nanometa Live - Import Bundle{_RESET}")
    print(f"  Bundle: {bundle_path}")
    print(f"  Kraken2 DB: {args.db}")
    print()

    from nanometa_live.core.utils.paths import get_data_dir_from_env
    from nanometa_live.core.workflow.bundle_import_marker import IMPORT_WHAT

    bm = BundleManager()
    home = args.home or get_data_dir_from_env()
    with _cli_lock(home, IMPORT_WHAT):
        _refuse_during_validation(home)
        result = bm.import_bundle(
            bundle_path, args.db, args.home,
            force=getattr(args, "force", False),
            holder="cli",
        )
        _record_import(result)

    if result["success"]:
        print(f"{_GREEN}Bundle imported.{_RESET}")
        if result.get("config_path"):
            from nanometa_live.core.workflow.bundle_manager import IMPORT_RESTART_NOTE
            print(IMPORT_RESTART_NOTE.format(path=result["config_path"]))
    else:
        print(f"{_RED}Import failed.{_RESET}")

    if result.get("warnings"):
        print(f"\n{_YELLOW}Warnings:{_RESET}")
        for w in result["warnings"]:
            print(f"  - {w}")

    manifest = result.get("manifest", {})
    if manifest:
        print(f"\n{_DIM}Bundle created: {manifest.get('created', 'unknown')}{_RESET}")
        checksums = manifest.get("checksums", {})
        print(f"{_DIM}Files in bundle: {len(checksums)}{_RESET}")

    sys.exit(0 if result["success"] else 1)


def _refuse_during_validation(home):
    """End the command with exit code 1 while an on-demand validation runs in
    the installation ``home`` (its lock names one of any process)."""
    from nanometa_live.core.workflow.validation_lock import running_validation
    from nanometa_live.viewmodels.deployment_texts import IMPORT_DURING_ON_DEMAND

    if running_validation(Path(home)) is not None:
        print(f"{_RED}{IMPORT_DURING_ON_DEMAND}{_RESET}", file=sys.stderr)
        sys.exit(1)


def _refuse_visible_run(args):
    """End the command with exit code 1 when a pipeline runs in the results
    folder of ``args.config`` (plan 4f, decision 14, as the command line
    can see it: the lock record of a live run, ``read_orphan_run``)."""
    import yaml
    from nanometa_live.app.utils.outdir_resolution import resolve_run_outdir
    from nanometa_live.core.utils.paths import resolve_project_dir
    from nanometa_live.core.workflow.backend_manager import BackendManager
    from nanometa_live.viewmodels.deployment_texts import IMPORT_DURING_RUN

    if not os.path.exists(args.config):
        print(f"{_RED}Config file not found: {args.config}{_RESET}", file=sys.stderr)
        sys.exit(1)
    with open(args.config) as f:
        config = yaml.safe_load(f) or {}
    config["project_dir"] = resolve_project_dir(
        getattr(args, "project", None), config_path=args.config)
    if BackendManager.read_orphan_run(resolve_run_outdir(config)):
        print(f"{_RED}{IMPORT_DURING_RUN}{_RESET}", file=sys.stderr)
        sys.exit(1)


def _record_import(result):
    """Write the import records (``build_index``, ``generate_mappings``) in
    the imported configuration's project when the bundle carried the
    configured database's mappings (plan 4f, decision 16). A failed write is
    a warning; the import stands."""
    from nanometa_live.core.utils.paths import NanometaPaths
    from nanometa_live.core.workflow.bundle_adoption import (
        import_records_due, record_imported_index)

    imported = result.get("imported_config")
    mappings = result.get("mappings_path")
    if not (result.get("success") and imported and mappings):
        return
    try:
        if import_records_due(result, imported, Path(mappings),
                              result.get("mappings_kept") or ()):
            record_imported_index(
                NanometaPaths.from_config(imported).project_state,
                result.get("manifest") or {})
    except OSError as exc:
        print(f"{_YELLOW}The import records were not written "
              f"({type(exc).__name__}).{_RESET}", file=sys.stderr)


def main():
    parser = argparse.ArgumentParser(
        prog="nanometa-prepare",
        description="Prepare Nanometa Live for offline/mobile lab deployment.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=textwrap.dedent("""\
            examples:
              nanometa-prepare doctor
              nanometa-prepare doctor --pipeline /path/to/nanometanf
              nanometa-prepare deploy --config config.yaml --db /data/kraken2_db
              nanometa-prepare deploy --config config.yaml --output bundle.tar.gz
              nanometa-prepare check --config config.yaml --db /data/kraken2_db
              nanometa-prepare export --config config.yaml --output bundle.tar.gz \\
                  --pre-warm --pipeline /path/to/nanometanf
              nanometa-prepare verify --bundle bundle.tar.gz
              nanometa-prepare import --bundle bundle.tar.gz --db /data/kraken2_db
        """),
    )

    parser.add_argument(
        "--home", default=None,
        help="Nanometa home directory (default: ~/.nanometa)",
    )
    parser.add_argument(
        "--project", default=None,
        help=("Project folder for deploy, check and export (default: as the "
              "app resolves it for the same --config: NANOMETA_PROJECT_DIR, "
              "the folder of an imported config.yaml, else "
              "~/nanometa-projects/<config name>). The taxid mappings and "
              "database index are kept in <project>/.nanometa/mappings."),
    )
    # The version_check CI workflow invokes `nanometa-prepare --version`;
    # without this flag argparse exits 2 on an unrecognised argument.
    from nanometa_live import __version__
    parser.add_argument(
        "--version", action="version",
        version=f"nanometa-prepare {__version__}",
    )

    subparsers = parser.add_subparsers(dest="command", required=True)

    # doctor
    doctor_p = subparsers.add_parser(
        "doctor",
        help="Config-free sanity check of a fresh install",
    )
    doctor_p.add_argument(
        "--pipeline", default=None,
        help="Optional path to a local nanometanf checkout to verify",
    )
    doctor_p.set_defaults(func=_doctor)

    # deploy
    deploy_p = subparsers.add_parser(
        "deploy",
        help="Run full preparation pipeline",
    )
    deploy_p.add_argument(
        "--config", "-c", required=True,
        help="Path to Nanometa Live config.yaml",
    )
    deploy_p.add_argument(
        "--db", default=None,
        help="Override Kraken2 database path from config",
    )
    deploy_p.add_argument(
        "--watchlists", "-w", default=None,
        help="Comma-separated watchlist ids to switch on in the project's "
             "watchlist (kept in its state file) before the preparation",
    )
    deploy_p.add_argument(
        "--output", "-o", default=None,
        help="Export bundle to this path after preparation",
    )
    deploy_p.add_argument(
        "--no-skip", action="store_true",
        help="Re-run all steps even if already completed",
    )
    deploy_p.add_argument(
        "--replace", action="store_true",
        help="Replace an existing file at --output (without it an existing "
             "file is refused before the preparation starts)",
    )
    deploy_p.set_defaults(func=_deploy)

    # check
    check_p = subparsers.add_parser(
        "check",
        help="Run readiness check only",
    )
    check_p.add_argument(
        "--config", "-c", required=True,
        help="Path to Nanometa Live config.yaml",
    )
    check_p.add_argument(
        "--db", default=None,
        help="Override Kraken2 database path from config",
    )
    check_p.set_defaults(func=_check)

    # export
    export_p = subparsers.add_parser(
        "export",
        help="Export offline bundle from a prepared ~/.nanometa",
    )
    export_p.add_argument(
        "--config", "-c", required=True,
        help="Path to Nanometa Live config.yaml",
    )
    export_p.add_argument(
        "--output", "-o", required=True,
        help="Output bundle path (e.g. bundle.tar.gz)",
    )
    export_p.add_argument(
        "--db", default=None,
        help="Override Kraken2 database path from config",
    )
    export_p.add_argument(
        "--pipeline", default=None,
        help="Path to local nanometanf checkout (required for --pre-warm)",
    )
    export_p.add_argument(
        "--pre-warm", action="store_true", default=True,
        help="Pre-warm conda environments (conda mode only; default: on; "
             "build/field machines must match OS+CPU)",
    )
    export_p.add_argument(
        "--no-pre-warm", action="store_true", default=False,
        help="Disable pre-warming for cross-platform conda deployment",
    )
    export_p.add_argument(
        "--containerization", choices=["conda", "docker", "singularity"],
        default="conda",
        help="Offline-deployment engine. ``conda`` ships pre-warmed envs "
             "(this OS+arch only). ``docker`` ships pre-pulled images "
             "(cross-platform). ``singularity`` ships .sif files "
             "(Linux-only, rootless). Default: conda.",
    )
    export_p.add_argument(
        "--target-platform", default=None,
        help="OCI platform to pull container images for, e.g. linux/amd64 "
             "(default) or linux/arm64. This describes the FIELD machine, not "
             "this one: docker and apptainer otherwise pull for the build "
             "host, so an Apple Silicon laptop silently produces arm64 images "
             "that cannot run on an x86_64 field machine. Ignored in conda "
             "mode.",
    )
    export_p.add_argument(
        "--replace", action="store_true",
        help="Replace an existing file at --output (without it an existing "
             "file is refused)",
    )
    export_p.set_defaults(func=_export)

    # verify
    verify_p = subparsers.add_parser(
        "verify",
        help="Verify a bundle without installing anything",
    )
    verify_p.add_argument(
        "--bundle", "-b", required=True,
        help="Path to the bundle tar.gz file",
    )
    verify_p.add_argument(
        "--db", default=None,
        help="Optional local Kraken2 database, to check the bundle's DB hash",
    )
    verify_p.set_defaults(func=_verify)

    # import
    import_p = subparsers.add_parser(
        "import",
        help="Import a portable bundle",
    )
    import_p.add_argument(
        "--bundle", "-b", required=True,
        help="Path to the bundle tar.gz file",
    )
    import_p.add_argument(
        "--db", required=True,
        help="Path to local Kraken2 database",
    )
    import_p.add_argument(
        "--force", action="store_true",
        help=(
            "Proceed past non-fatal verification blockers (checksum "
            "mismatches, unsupported manifest version). The escape hatch "
            "that `verify` refers to; without it a failed verification "
            "aborts the import."
        ),
    )
    import_p.add_argument(
        "--config", "-c", default=None,
        help=("Configuration of this installation. With it the import is "
              "refused while a pipeline runs in that configuration's "
              "results folder. Without --config no run is checked."),
    )
    import_p.set_defaults(func=_import_bundle)

    args = parser.parse_args()
    # `verify` is the one subcommand that must not touch this machine.
    if args.command != "verify":
        _ensure_data_dirs(args)
    args.func(args)


if __name__ == "__main__":
    main()
