"""What Nextflow's launcher prints when it has no runtime, worded once.

The get.nextflow.io launcher keeps its runtime jar under
``$NXF_HOME/framework/<version>/`` (``~/.nextflow`` by default) and
downloads it when that folder has none. On a machine without network access
the download fails, so an account other than the one that installed
Nextflow cannot start it at all. On the air-gapped rig of 2026-12-21, run as
an ordinary user with Nextflow installed by root, ``nextflow -version``
printed "Downloading nextflow dependencies" and no version; the import, the
doctor and readiness each said only that the version was unknown. A
bioconda Nextflow ships its jar and is not affected.

The version check (``bundle_manager._get_nextflow_version``), the doctor and
the readiness row "Nextflow Version" read this module
(``tests/test_nextflow_without_runtime.py``).
"""

from __future__ import annotations

import re

#: The launcher's first line when it has no runtime jar to start from.
NO_RUNTIME_RE = re.compile(r"Downloading nextflow dependencies", re.IGNORECASE)

#: What ``_get_nextflow_version`` answers in that state.
NO_RUNTIME = "no runtime jar"

NO_RUNTIME_SENTENCE = (
    "Nextflow cannot start for this account: its launcher has no runtime "
    "jar and tries to download one"
)

NO_RUNTIME_REMEDY = (
    "The get.nextflow.io launcher keeps its runtime jar under "
    "NXF_HOME/framework/<version>/ (~/.nextflow by default) and cannot "
    "download it without network access. Copy that framework folder from "
    "the account that installed Nextflow into this account's ~/.nextflow, "
    "or use the conda environment's Nextflow, which ships its jar."
)


def runtime_missing(output: str) -> bool:
    """Whether launcher output says it has no runtime jar to start from."""
    return bool(NO_RUNTIME_RE.search(output or ""))
