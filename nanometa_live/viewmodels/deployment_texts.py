"""The Deployment page's words (plan 4f).

Every sentence about a bundle export, verify or import that depends on the
state of this installation is decided here, once, for Dash, the command
line and the ``/v2`` page. No sentence names a server path.

Plain functions and constants; no pydantic (the Dash app imports this
module).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Mapping, Optional, Tuple

from nanometa_live.core.workflow.preparation_records import (
    STAGE_LABELS, PrepStage)
from nanometa_live.viewmodels.preparation_texts import (
    activity_refusal, analysis_active)

# -- no import during an analysis (decision 14) --------------------------

IMPORT_REFUSED_TITLE = "Import refused"
IMPORT_DURING_RUN = (
    "A bundle cannot be imported while an analysis is running: the import "
    "replaces the reference genomes, BLAST databases, conda environments, "
    "pipeline source and container images the run reads. Stop the run or "
    "wait for it to finish.")
IMPORT_DURING_START = (
    "A bundle cannot be imported while an analysis is starting: the import "
    "replaces the reference genomes, BLAST databases, conda environments, "
    "pipeline source and container images the run reads. Wait for the start "
    "to finish and stop the run first.")
IMPORT_DURING_ON_DEMAND = (
    "A bundle cannot be imported while an on-demand validation is running: "
    "it reads the reference genomes, BLAST databases and pipeline source the "
    "import replaces. Wait for it to finish.")


def import_refusal(status: Optional[Mapping[str, Any]],
                   data_dir: Path) -> Optional[str]:
    """Why a bundle may not be imported now, or None (decision 14): an
    analysis is starting or running, or an on-demand validation runs."""
    return activity_refusal(status, data_dir, {
        "starting": IMPORT_DURING_START, "running": IMPORT_DURING_RUN,
        "on_demand": IMPORT_DURING_ON_DEMAND})


# -- the view (Task 6) -----------------------------------------------------

#: The view's error message; ``kind`` is the exception's type only.
READ_FAILED = "The deployment state could not be read ({kind})."

#: Stated before an export starts while an analysis runs (decision 14):
#: export is allowed, but its child processes compete with the run.
EXPORT_DURING_RUN = (
    "An analysis is running: a conda pre-warm or a container pull will "
    "compete with it for processor time and network.")

#: The export's default file name (Dash's ``bundle-export-filename``).
DEFAULT_BUNDLE_NAME = "mobile_lab_bundle.tar.gz"
#: The files the bundle browser lists (decision 7): ``import_bundle``
#: refuses a ``.zip`` or a ``.tar``.
BUNDLE_SUFFIXES = (".tar.gz", ".tgz")

#: The containerization engines, in Dash's order.
ENGINES = ("conda", "docker", "singularity")
#: The engines whose bundle carries pulled container images, for which the
#: image platform applies; pre-warm applies to conda only.
CONTAINER_ENGINES = ("docker", "singularity")

#: The image platforms of Dash's ``bundle-target-platform`` select (value,
#: label), the first the default.
TARGET_PLATFORMS = (
    ("linux/amd64", "linux/amd64 (Intel/AMD -- most field machines)"),
    ("linux/arm64", "linux/arm64 (Jetson, Ampere, Raspberry-class)"),
)

_ENGINE_LABELS = {
    "conda": ("Conda environments  (this OS+arch only; ~5 GB bundle)",
              "Conda environments  (this OS+arch only; ~5 GB bundle)"),
    "docker": ("Docker images  (cross-platform; ~2 GB bundle)",
               "Docker images  (Docker not detected on build host)"),
    "singularity": (
        "Apptainer/Singularity  (Linux field hosts only; ~1.5 GB bundle)",
        "Apptainer/Singularity  (apptainer not detected on build host)"),
}


def engine_label(engine: str, available: bool) -> str:
    """The engine's label in the engine choice, Dash's words."""
    found, missing = _ENGINE_LABELS[engine]
    return found if available else missing


def platform_note(engine: str, system: str, machine: str) -> Tuple[str, str]:
    """``(lead, rest)`` of the platform sentence for ``engine`` on a build
    machine of ``system`` and ``machine`` (``platform.system()`` and
    ``platform.machine()``); Dash shows the lead in bold."""
    if engine == "docker":
        return ("Docker mode: ",
                "Bundle ships pre-pulled linux/amd64 images. Field machine "
                "needs Docker (Desktop on macOS / Windows, Engine on Linux). "
                f"Build platform {system} {machine} pulls images compatible "
                "with all three host OSes.")
    if engine == "singularity":
        return ("Apptainer/Singularity mode: ",
                "Bundle ships .sif files. Field machine must be Linux "
                "(x86_64 or arm64) with Apptainer >=1.0 or Singularity "
                f">=3.5 installed. Build platform: {system} {machine}.")
    return (f"Conda mode -- build platform: {system} {machine}. ",
            "Pre-warmed conda environments only run on a field machine with "
            "the same OS and CPU architecture. For cross-platform "
            "deployment, switch to Docker mode above.")


def platform_sentence(engine: str, system: str, machine: str) -> str:
    """The platform sentence for ``engine`` (decision 11): what the bundle
    ships and which field machines can use it."""
    lead, rest = platform_note(engine, system, machine)
    return lead + rest


def export_during_run(status: Optional[Mapping[str, Any]]) -> Optional[str]:
    """``EXPORT_DURING_RUN`` while an analysis is starting or running, else
    None (decision 14)."""
    return EXPORT_DURING_RUN if analysis_active(status) else None


#: The size estimate of a bundle (decision 11): the data a bundle stages,
#: before gzip.
ESTIMATE_TEXT = "Estimated size before compression: about {size}."
ESTIMATE_FAILED = "The size could not be estimated ({kind})."


# -- the container prerequisites of an export (one definition for Dash and
#    the ``/v2`` route; plan 4f, ruling R2) -----------------------------------

#: Dash's bold lead before a prerequisite sentence.
CANNOT_EXPORT = "Cannot export"
CHECKOUT_REQUIRED = (
    "a local nanometanf checkout is required to {what}, but pipeline_source "
    "is '{source}' and no local checkout was found. Set pipeline_source to a "
    "local checkout path on the Configuration tab (or clone nanometanf once "
    "with network access), then retry.")
PULL_IMAGES = "pull the pipeline's container images"
PRE_WARM_ENVS = "pre-warm the conda environments"
DOCKER_DAEMON_DOWN = (
    "Docker is installed but its daemon is not responding, so no image can "
    "be pulled. Start Docker (Desktop/engine) and retry.")


def pipeline_checkout_hint(config: Optional[Mapping[str, Any]]) -> Optional[str]:
    """The local pipeline checkout the configuration names, or None.

    Strips the ``local:`` prefix; a ``remote:`` source names no local
    checkout to hand to the exporter."""
    source = (config or {}).get("pipeline_source")
    if not isinstance(source, str) or not source or source.startswith("remote:"):
        return None
    if source.startswith("local:"):
        source = source.split(":", 1)[1]
    return source


def container_prerequisite(engine: Optional[str],
                           config: Optional[Mapping[str, Any]],
                           pre_warm: bool = False) -> Optional[str]:
    """Why an export would produce an unusable bundle, or None.

    A docker or singularity export, or a conda pre-warm, needs a local
    pipeline checkout (its ``modules/`` tree names the images and the
    environments): without one the export skips the pull and writes a
    bundle with no images (2026-08-27 audit, GUI finding 1). A docker
    export also needs a responding daemon. Probes the disk and, for docker,
    the daemon; the sentence follows ``CANNOT_EXPORT``."""
    from nanometa_live.core.workflow import bundle_manager as bm

    engine = engine or "conda"
    if engine not in CONTAINER_ENGINES and not (engine == "conda" and pre_warm):
        return None
    config = dict(config or {})
    if bm.BundleManager._resolve_pipeline_checkout(
            config, override=pipeline_checkout_hint(config)) is None:
        what = PULL_IMAGES if engine in CONTAINER_ENGINES else PRE_WARM_ENVS
        return CHECKOUT_REQUIRED.format(
            what=what, source=config.get("pipeline_source", ""))
    if engine == "docker" and not bm._docker_daemon_ok():
        return DOCKER_DAEMON_DOWN
    return None


# -- the write routes' refusals (Task 7) ------------------------------------

#: The title of each refusal code of the Deployment write routes.
REFUSAL_TITLES = {
    "busy": "Preparation running",
    "running": IMPORT_REFUSED_TITLE,
    "invalid": "Request refused",
    "exists": "File exists",
    "space": "Not enough free space",
    "not_saved": "Not done",
}

BODY_NOT_UNDERSTOOD = ("The request could not be read: its body must be a "
                       "JSON object.")
EXPORT_NOT_UNDERSTOOD = (
    'The request could not be read: "folder" and "filename" must be texts, '
    '"engine" conda, docker or singularity, "target_platform" one of the '
    'image platforms or null, "pre_warm" and "replace" true or false, and '
    '"accept_warnings" a list of check names or null.')
VERIFY_NOT_UNDERSTOOD = ('The request could not be read: "bundle" must be a '
                         'path, and "kraken_db" a path or null.')
IMPORT_NOT_UNDERSTOOD = ('The request could not be read: "bundle" and '
                         '"kraken_db" must be paths, and "force" true or '
                         'false.')
FOLDER_NOT_ABSOLUTE = ("The export folder must be named by its full path, as "
                       "the folder browser gives it.")
FOLDER_NOT_FOUND = "The export folder was not found, or is not a folder."
FOLDER_NOT_WRITABLE = "The export folder cannot be written to."
NAME_NOT_ACCEPTED = ("The file name must be a plain name ending in .tar.gz, "
                     "with no folder in it and not starting with a dot.")
FILE_EXISTS = ("A file named {name} already exists in the export folder. "
               "Choose another name or replace it.")
NO_SPACE_IN_FOLDER = (
    "Not enough free space: the bundle needs about {need} but only {free} is "
    "free in the export folder. Free up space or choose another folder.")
NO_SPACE_IN_STAGING = (
    "Not enough free space in the staging area (the temporary folder): "
    "assembling the bundle needs about {need} but only {free} is free there. "
    "Set TMPDIR to a larger volume and relaunch, or free up space.")
BUNDLE_NOT_ACCEPTED = ("The bundle must be named by its full path and be a "
                       ".tar.gz or .tgz file.")
KRAKEN_DB_NOT_FOLDER = ("The Kraken2 database must be named by its full path "
                        "and be a folder.")
NO_SPACE_TO_IMPORT = (
    "Not enough free space to import: the bundle is {size} and unpacking "
    "needs roughly {need}, but only {free} is free in this installation's "
    "data folder. Free up space and try again.")
UNEXPECTED = "The request could not be completed ({kind})."
#: ``GET /deployment/jobs/{id}`` for a job the server does not hold.
UNKNOWN_DEPLOYMENT_JOB = (
    "This deployment task is not known to the server. A task's details are "
    "kept while its job is (10 minutes after it ends), and a restart of the "
    "server forgets them.")


def bundle_name_accepted(name: Any) -> bool:
    """A plain file name ending in ``.tar.gz``: no folder separator, no
    leading dot, not only the suffix."""
    return (isinstance(name, str) and name.endswith(".tar.gz")
            and len(name) > len(".tar.gz") and not name.startswith(".")
            and "/" not in name and "\\" not in name and "\x00" not in name)


# -- the jobs' progress and outcomes (no path; ``GET /jobs`` is readable
#    from another computer) ---------------------------------------------------

#: What holds the lock while a verify runs (it takes no lock, but one
#: deployment job runs at a time).
VERIFY_WHAT = "Verify bundle"
CHECKING_EXPORT = ("Checking the free space and the {engine} engine's "
                   "prerequisites...")
CHECKING_READINESS = "Checking readiness for the {engine} engine..."
VERIFYING = "Verifying the bundle..."
IMPORT_WAITING = "Starting the import..."


def _plural(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def export_written(size_mb: float, engine: str, warnings: int) -> str:
    """The outcome of a written bundle."""
    if warnings:
        return (f"Bundle written with {_plural(warnings, 'warning')}; it may "
                "be incomplete.")
    return f"Bundle written ({size_mb:.1f} MB, engine {engine})."


def export_not_started(critical: int, warnings: int) -> str:
    """The outcome of an export stopped by its readiness check: critical
    problems, else warnings not all confirmed."""
    if critical:
        return f"Export not started: {_plural(critical, 'critical problem')}."
    return (f"Export not started: {_plural(warnings, 'readiness warning')} "
            "to confirm.")


#: The outcomes of an export stopped in its first phase (plan 4f final
#: review, I2); the sentence that says why (``NO_SPACE_IN_FOLDER``,
#: ``NO_SPACE_IN_STAGING``, ``container_prerequisite``) is in the job's
#: details, because a prerequisite's sentence can name the pipeline source.
EXPORT_NO_SPACE = "Export not started: not enough free space."
EXPORT_PREREQUISITE_MISSING = ("Export not started: the selected engine's "
                               "prerequisites are not met.")
EXPORT_CANCELLED = "Export cancelled; no bundle was written."
#: Raised before the export or at its rename, after the archive was
#: written (the partial file is then removed).
EXPORT_FILE_APPEARED = ("Export not written: a file of that name appeared in "
                        "the export folder while it ran; nothing was "
                        "replaced.")
READINESS_CHECK_FAILED = "Export not started: the readiness check failed ({kind})."
VERIFY_CANCELLED = "Verify cancelled."


def verify_outcome(result: Mapping[str, Any]) -> str:
    """Safe to import, importable with warnings, or would not import."""
    blockers = list(result.get("blockers") or [])
    warnings = [w for w in result.get("warnings") or [] if w not in blockers]
    if blockers or not result.get("success"):
        problems = len(blockers) or len(warnings) or 1
        return f"Would not import: {_plural(problems, 'problem')}."
    if warnings:
        return f"Importable, with {_plural(len(warnings), 'warning')}."
    return "Safe to import."


IMPORT_CANCELLED = "Import cancelled before anything was written."
IMPORT_CANCEL_CAME_LATE = (" The cancel came after the copy had begun; the "
                           "import ran to its end.")
#: Added to the warnings of a forced import.
IMPORT_FORCED = ("Import was FORCED past non-fatal problems; review the "
                 "warnings above before trusting this installation.")


def import_outcome(success: bool, to_act_on: int) -> str:
    """Imported, imported with items to act on, or not imported."""
    if not success:
        return "Not imported."
    if to_act_on:
        return f"Imported with {_plural(to_act_on, 'item')} to act on."
    return "Imported."


#: How the mappings are rebuilt after a hash mismatch: Dash's button below
#: the result, and the ``/v2`` Preparation page's stage.
REGENERATE_IN_DASH = ("click 'Regenerate mappings for this database' below to "
                      "rebuild them here")
REGENERATE_IN_V2 = ("run the taxid mappings stage on the Preparation page to "
                    "rebuild them here")


def mapping_stage_links(result: Mapping[str, Any]) -> list:
    """The Preparation stages an import's hash-mismatch item points at
    (``{stage, label}``, in their order on that page): the bundled taxid
    mappings were built for another Kraken2 database, and building the
    index and generating the mappings rebuilds them here. Empty without a
    mismatch."""
    if not result.get("db_hash_mismatch"):
        return []
    return [{"stage": stage.value, "label": STAGE_LABELS[stage]}
            for stage in (PrepStage.BUILD_INDEX, PrepStage.GENERATE_MAPPINGS)]


def import_action_items(result: Mapping[str, Any],
                        regenerate: str = REGENERATE_IN_DASH) -> list:
    """The setup an import left incomplete, which the operator must act on
    before a run (Dash's "Action required" list); ``regenerate`` says how
    the mappings are rebuilt in the interface that states it."""
    items = []
    if result.get("kraken_db_unset"):
        items.append(
            "Set the Kraken2 database path before starting analysis "
            "(it is transferred separately from the bundle).")
    if result.get("input_folder_missing"):
        items.append(
            "Set the input folder before starting analysis: the folder the "
            "bundle names was on the build machine and does not exist here.")
    if result.get("plugins_empty"):
        items.append(
            "Bundled Nextflow plugins are missing; re-export from a machine "
            "with the plugins cached, or the offline run will fail when "
            "Nextflow probes the online plugin registry.")
    if result.get("db_hash_mismatch"):
        items.append(
            "The bundled taxid mappings were built for a different Kraken2 "
            "database; point the Kraken2 database path at the one the bundle "
            f"was built for, or {regenerate}. Otherwise the readiness check "
            "and the run will not find the mappings.")
    return items
