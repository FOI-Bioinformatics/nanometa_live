"""The Deployment page's words (plan 4f).

Every sentence about a bundle export, verify or import that depends on the
state of this installation is decided here, once, for Dash, the command
line and the ``/v2`` page. No sentence names a server path.

Plain functions and constants; no pydantic (the Dash app imports this
module).
"""

from __future__ import annotations

from typing import Any, Mapping, Optional, Tuple

from nanometa_live.viewmodels.preparation_texts import activity_refusal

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


def import_refusal(status: Optional[Mapping[str, Any]]) -> Optional[str]:
    """Why a bundle may not be imported now, or None (decision 14): an
    analysis is starting or running, or an on-demand validation runs."""
    return activity_refusal(status, {"starting": IMPORT_DURING_START,
                                     "running": IMPORT_DURING_RUN,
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
    st = status or {}
    if st.get("starting") or st.get("pipeline_status") == "starting" \
            or st.get("running"):
        return EXPORT_DURING_RUN
    return None


#: The size estimate of a bundle (decision 11): the data a bundle stages,
#: before gzip.
ESTIMATE_TEXT = "Estimated size before compression: about {size}."
ESTIMATE_FAILED = "The size could not be estimated ({kind})."
