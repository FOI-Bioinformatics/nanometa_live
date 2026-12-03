"""Copying the run's result folders into an export's ``raw/`` folder.

Split out of ``ReportGenerator`` (code-size gate). The copy goes folder by
folder and calls the export's progress callback before each folder and, while
files are copied, at most every ``COPY_PROGRESS_INTERVAL_S``; a callback that
raises ``ExportCancelled`` stops the copy there (plan 4c, decision 3).
``ExportCancelled`` is not an ``OSError``, so ``shutil.copytree`` lets it
through instead of collecting it as a failed copy.

A source folder that cannot be copied is skipped and stated (the report
names it). A destination that is full, read-only or over its quota is not a
partial copy: every later write would fail too, so the copy stops with
``ExportDestinationError`` and the export fails, leaving nothing (plan 4c,
review focus 1).
"""

from __future__ import annotations

import errno
import logging
import os
import shutil
import time
from typing import Any, Callable, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

# Result subdirectories copied into the export's raw/ folder. Covers both QC
# tools (fastp / seqkit are mutually exclusive), both validation paths, the
# taxpasta aggregates, and the Nextflow provenance under pipeline_info.
RAW_SUBDIRS = (
    "kraken2",
    "fastp",
    "seqkit",
    "taxpasta",
    "validation",
    "on_demand_validation",
    "pipeline_info",
    # MultiQC report so the export's Pipeline Reports links resolve offline.
    "multiqc",
)

# Default ceiling on the raw payload. macOS bind-mounts and full result trees
# can be large; rather than silently copy gigabytes inside a blocking callback,
# the copy is skipped above this size with a clear log line. Override via the
# config key ``export_max_raw_bytes`` (0 disables the cap).
DEFAULT_MAX_RAW_BYTES = 5 * 1024 ** 3  # 5 GiB

# macOS AppleDouble sidecars (and .DS_Store) written onto non-HFS+ volumes;
# excluded from the copy so they do not pollute the export or trip Nextflow if
# the raw tree is ever re-used. See the macOS bind-mount note in CLAUDE.md.
IGNORE_SIDECARS = shutil.ignore_patterns("._*", ".DS_Store")

#: Seconds between two progress calls made while files are copied, so a
#: cancel requested during a long raw copy is seen within about this time
#: without calling the callback once per file.
COPY_PROGRESS_INTERVAL_S = 0.5

Report = Callable[[int, str], None]

#: Errors that only the destination can cause while files are copied.
DESTINATION_ERRNOS = frozenset(
    code for code in (getattr(errno, "ENOSPC", None),
                      getattr(errno, "EROFS", None),
                      getattr(errno, "EDQUOT", None))
    if code is not None)


class ExportDestinationError(Exception):
    """The destination of the raw copy filled, turned read-only or ran over
    its quota. ``error`` is the ``OSError``.

    Not an ``OSError``: ``shutil.copytree`` collects an ``OSError`` raised by
    its copy function as one failed file and goes on, which would leave a
    partial export reported as complete.
    """

    def __init__(self, error: OSError) -> None:
        super().__init__(str(error))
        self.error = error


def _destination_failure(exc: BaseException) -> bool:
    return isinstance(exc, OSError) and exc.errno in DESTINATION_ERRNOS


def dir_size(path: str) -> int:
    """Total size in bytes of files under ``path`` (sidecars excluded)."""
    total = 0
    for root, _dirs, files in os.walk(path):
        for f in files:
            if f.startswith("._") or f == ".DS_Store":
                continue
            try:
                total += os.path.getsize(os.path.join(root, f))
            except OSError:
                pass
    return total


def raw_copy_plan(
    results_dir: str, config: Dict[str, Any],
) -> Tuple[List[str], Optional[str]]:
    """``RAW_SUBDIRS`` present on disk, and a reason when the whole copy
    must be skipped for exceeding the size cap.

    Kept apart from the copy so ``generate()`` can learn about a
    cap-triggered skip (for the HTML note and metadata.json) without
    duplicating the size-cap arithmetic.
    """
    present = [
        s for s in RAW_SUBDIRS
        if os.path.isdir(os.path.join(results_dir, s))
    ]

    cap = config.get("export_max_raw_bytes", DEFAULT_MAX_RAW_BYTES)
    if cap and present:
        total = sum(dir_size(os.path.join(results_dir, s)) for s in present)
        if total > cap:
            reason = (
                f"Raw files omitted: the payload ({total / 1024 ** 3:.1f} GiB) "
                f"exceeds the {cap / 1024 ** 3:.1f} GiB export cap "
                "(set export_max_raw_bytes to override). The HTML report "
                "and metadata below are otherwise complete; only the raw/ "
                "directory and its Pipeline Reports links are affected."
            )
            logger.warning(reason)
            return [], reason
    return present, None


def _throttled_copy(report: Report, percent: int, label: str):
    """``shutil.copy2`` that calls ``report`` at most every
    ``COPY_PROGRESS_INTERVAL_S``, so a cancel requested during a large folder
    is seen at the next file copied after that interval."""
    last = [time.monotonic()]

    def copy(src, dst, *, follow_symlinks=True):
        now = time.monotonic()
        if now - last[0] >= COPY_PROGRESS_INTERVAL_S:
            last[0] = now
            report(percent, label)
        try:
            return shutil.copy2(src, dst, follow_symlinks=follow_symlinks)
        except OSError as exc:
            if _destination_failure(exc):
                raise ExportDestinationError(exc) from exc
            raise

    return copy


def copy_raw_files(
    results_dir: str, config: Dict[str, Any], output_dir: str,
    report: Report,
) -> Tuple[List[str], Optional[str]]:
    """Copy raw result subdirs into ``output_dir/raw/``.

    Returns ``(copied, skip_reason)``. ``skip_reason`` is set when the
    whole copy was skipped by the size cap, or when one or more (but not
    all) subdirs failed to copy -- the caller surfaces this in the HTML
    and metadata.json instead of leaving a dangling ``raw/`` link with no
    explanation for the 404. AppleDouble/.DS_Store sidecars are excluded.
    """
    present, skip_reason = raw_copy_plan(results_dir, config)
    if skip_reason:
        return [], skip_reason

    raw_dir = os.path.join(output_dir, "raw")
    copied: List[str] = []
    failed: List[str] = []
    for index, subdir in enumerate(present):
        # One progress call per subfolder, spread over 10-59 %, so a cancel
        # is seen before each subfolder starts.
        percent = 10 + (50 * index) // max(1, len(present))
        label = (f"Copying raw result files: {subdir} "
                 f"({index + 1} of {len(present)})...")
        report(percent, label)
        src = os.path.join(results_dir, subdir)
        dst = os.path.join(raw_dir, subdir)
        try:
            shutil.copytree(
                src, dst, dirs_exist_ok=True, ignore=IGNORE_SIDECARS,
                copy_function=_throttled_copy(report, percent, label))
            copied.append(subdir)
            logger.info("Copied %s to %s", src, dst)
        except (FileNotFoundError, PermissionError, OSError, shutil.Error) as e:
            if _destination_failure(e):
                raise ExportDestinationError(e) from e
            logger.exception("Could not copy %s: %s", src, e)
            failed.append(subdir)

    partial_reason = None
    if failed:
        partial_reason = (
            "Raw files partially omitted: " + ", ".join(failed) +
            " could not be copied (see application log for details). "
            "Other raw subdirs and their Pipeline Reports links are "
            "unaffected."
        )
        logger.warning(partial_reason)
    return copied, partial_reason
