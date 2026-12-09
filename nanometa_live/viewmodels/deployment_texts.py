"""The Deployment page's words (plan 4f).

Every sentence about a bundle export, verify or import that depends on the
state of this installation is decided here, once, for Dash, the command
line and the ``/v2`` page. No sentence names a server path.

Plain functions and constants; no pydantic (the Dash app imports this
module).
"""

from __future__ import annotations

from typing import Any, Mapping, Optional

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
