"""The one check of an Export Results destination, for ``POST /exports`` and
Dash's export (plan 4c; final fix wave S-M2, S-M4, S-M6).

``check_destination`` decides, before any file is written, whether an
export may write into the folder the operator typed:

- an empty text names no folder (``folder_missing``);
- ``~`` is expanded, and a relative path is refused (``folder_relative``):
  it would be read from the server's working directory;
- a file where a folder is needed (``folder_not_folder``), or a folder that
  is not writable (``folder_not_writable``). A folder that does not exist is
  accepted when the nearest folder above it that exists is a writable
  folder; the export creates the rest;
- a folder inside one of the result folders the export copies into its
  ``raw/`` (``folder_in_copied``): the copy would copy its own output into
  itself until the path is too long, and leave copied reports in the live
  results tree.

Standard library only: Dash calls it, and must start where fastapi and
pydantic are absent.
"""

from __future__ import annotations

import os
from typing import Optional, Tuple

from nanometa_live.core.export.raw_copy import RAW_SUBDIRS

#: Dash's sentence for an empty folder field.
FOLDER_MISSING = "Please specify an output directory."
FOLDER_RELATIVE = ("The folder must be named by its full path, for example "
                   "/Volumes/USB/exports or ~/exports; \"{text}\" would be "
                   "read from the server's working directory.")
FOLDER_NOT_FOLDER = "{path} is not a folder."
FOLDER_CANNOT_BE_MADE = "{path} cannot be made: {above} is not a folder."
FOLDER_NOT_WRITABLE = "{path} is not writable."
FOLDER_ABOVE_NOT_WRITABLE = "{path} cannot be made: {above} is not writable."
FOLDER_IN_COPIED = ("{path} lies inside {source}, a result folder the export "
                    "copies; choose a folder outside it.")

Refusal = Tuple[str, str]


def _inside(path: str, base: str) -> bool:
    return path == base or path.startswith(base + os.sep)


def copied_source_holding(folder: str,
                          results_dir: Optional[str]) -> Optional[str]:
    """The result folder of ``results_dir`` that the export copies and that
    holds ``folder`` (links resolved), else None."""
    if not results_dir:
        return None
    from nanometa_live.core.utils.sample_detector import (
        resolve_analysis_directory)
    target = os.path.realpath(folder)
    bases = {results_dir, resolve_analysis_directory(results_dir)}
    for base in sorted(bases):
        for sub in RAW_SUBDIRS:
            source = os.path.join(base, sub)
            if _inside(target, os.path.realpath(source)):
                return source
    return None


def check_destination(text: Optional[str], results_dir: Optional[str] = None
                      ) -> Tuple[str, Optional[Refusal]]:
    """``(folder, None)`` when an export can write into ``text``, else
    ``(folder, (code, sentence))``."""
    text = (text or "").strip()
    if not text:
        return "", ("folder_missing", FOLDER_MISSING)
    folder = os.path.normpath(os.path.expanduser(text))
    if not os.path.isabs(folder):
        return folder, ("folder_relative", FOLDER_RELATIVE.format(text=text))
    source = copied_source_holding(folder, results_dir)
    if source is not None:
        return folder, ("folder_in_copied",
                        FOLDER_IN_COPIED.format(path=folder, source=source))
    probe = folder
    while not os.path.exists(probe):
        above = os.path.dirname(probe)
        if above == probe:
            break
        probe = above
    if not os.path.isdir(probe):
        sentence = (FOLDER_NOT_FOLDER.format(path=folder) if probe == folder
                    else FOLDER_CANNOT_BE_MADE.format(path=folder, above=probe))
        return folder, ("folder_not_folder", sentence)
    if not os.access(probe, os.W_OK | os.X_OK):
        sentence = (FOLDER_NOT_WRITABLE.format(path=folder) if probe == folder
                    else FOLDER_ABOVE_NOT_WRITABLE.format(path=folder, above=probe))
        return folder, ("folder_not_writable", sentence)
    return folder, None
