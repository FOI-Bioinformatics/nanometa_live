"""The one rule for a Dash export that writes into a folder: the folder must
lie inside the run's results folder (links resolved), and there must be a
results folder to compare with."""

import os
from typing import Optional

OUTSIDE_RESULTS = "Export directory must be within the results directory."
NO_RESULTS_FOLDER = ("No results folder is set, so there is nowhere inside "
                     "it to write the export.")


def export_dir_refusal(main_dir: Optional[str], export_path: str) -> Optional[str]:
    """The sentence that refuses ``export_path``, or None when it may be
    written."""
    if not main_dir:
        return NO_RESULTS_FOLDER
    base = os.path.realpath(main_dir)
    target = os.path.realpath(export_path)
    if target != base and not target.startswith(base + os.sep):
        return OUTSIDE_RESULTS
    return None
