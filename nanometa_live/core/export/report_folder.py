"""The folder one export of the report is written into.

Each export writes a new subfolder of the chosen folder,
``nanometa_report_<YYYY-MM-DD_HH-MM-SS>``, so a second export never
overwrites the first (plan 4c, decision 1). Two exports started within the
same second (two tabs, or Dash and ``/v2``) take ``_2``, ``_3``, ... in the
order their ``mkdir`` succeeds: the folder is claimed by an atomic
``os.mkdir``, never by a check followed by a create.
"""

from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path

#: Prefix of every export subfolder.
REPORT_FOLDER_PREFIX = "nanometa_report_"

#: Timestamp format of the subfolder name (local time, as the GUI and
#: nanometanf stamp their own files).
REPORT_FOLDER_STAMP = "%Y-%m-%d_%H-%M-%S"

#: Suffixes tried in one second before giving up; reaching it means
#: something other than exports is creating these names.
_MAX_SUFFIX = 1000


def new_report_folder(base: Path, now: datetime) -> Path:
    """Create and return a new export subfolder of ``base``.

    ``base`` is created when absent (with its parents). The subfolder is
    ``base/nanometa_report_<stamp>``, or the first of ``<stamp>_2``,
    ``<stamp>_3``, ... that does not exist yet. An existing folder is never
    reused, so nothing in it can be overwritten.

    Raises ``OSError`` when ``base`` cannot be created or written, and
    ``FileExistsError`` when no free name is found.
    """
    base = Path(base)
    base.mkdir(parents=True, exist_ok=True)
    stem = REPORT_FOLDER_PREFIX + now.strftime(REPORT_FOLDER_STAMP)
    for n in range(1, _MAX_SUFFIX + 1):
        candidate = base / (stem if n == 1 else f"{stem}_{n}")
        try:
            os.mkdir(candidate)
        except FileExistsError:
            continue
        return candidate
    raise FileExistsError(
        f"No free report folder name for {stem} in {base}")
