"""Discovery + safe serving of pipeline report artifacts (MultiQC, Nextflow).

nanometanf produces rich HTML reports the GUI never surfaced: the MultiQC report
and the Nextflow execution report / timeline / trace under ``pipeline_info/``.
This module detects which exist under a results directory and resolves and
opens one for the serve routes (the API's /api/v1/reports/files/{key} and the
Dash server's /reports/<key>), so the Reports pages can link to them.

Security model: only the fixed REPORT_SPECS globs can ever be resolved (no
path is accepted from the client), and the caller names the results folder:
the HTTP API passes the folder of its hub snapshot (the session's), the Dash
route the folder the tab's signed link names (``app/utils/report_route.py``).
Nothing here holds a "current" folder, so two tabs on two folders cannot
overwrite each other's. ``open_report_file`` opens the resolved file from a
handle on the results folder, one component at a time without following a
symbolic link, so a folder swapped for a link between the check and the open
is not followed; every response that serves the file carries
``REPORT_FILE_HEADERS`` (a sandbox: the report runs in a unique origin and
can make no external request).
"""

from __future__ import annotations

import logging
import os
import stat
from dataclasses import dataclass
from pathlib import Path
from typing import Any, BinaryIO, Dict, Iterator, List, Optional, Sequence

logger = logging.getLogger(__name__)

# key -> (label, glob relative to results dir, mime kind). The glob picks the
# file(s); for timestamped Nextflow outputs the newest match wins.
REPORT_SPECS: List[Dict[str, str]] = [
    # First: the operator report the app itself writes (automatically on run
    # completion/stop, or via Export Results / nanometa-report). It is the
    # human-readable verdict summary, so it leads the list.
    {"key": "operator_report", "label": "Run Report",
     "glob": "report/report.html", "kind": "html",
     "desc": "Verdict, pathogen screening, validation and QC summary "
             "written when the run ends (self-contained HTML)."},
    {"key": "multiqc", "label": "MultiQC Report",
     "glob": "multiqc/multiqc_report.html", "kind": "html",
     "desc": "Aggregated QC + classification across all samples and tools."},
    {"key": "exec_report", "label": "Nextflow Execution Report",
     "glob": "pipeline_info/execution_report*.html", "kind": "html",
     "desc": "Per-task CPU / memory / runtime and success/failure summary."},
    {"key": "exec_timeline", "label": "Execution Timeline",
     "glob": "pipeline_info/execution_timeline*.html", "kind": "html",
     "desc": "Gantt-style task execution over time."},
    {"key": "exec_trace", "label": "Execution Trace",
     "glob": "pipeline_info/execution_trace*.txt", "kind": "text",
     "desc": "Tab-separated per-task metrics (status, duration, memory)."},
]

_SPEC_BY_KEY = {s["key"]: s for s in REPORT_SPECS}

def _latest_match(results_dir: Path, glob: str) -> Optional[Path]:
    """Newest file matching ``glob`` under ``results_dir``, or None."""
    matches = sorted(results_dir.glob(glob))
    return matches[-1] if matches else None


def content_stamp(path: Path) -> Optional[str]:
    """What identifies the content of ``path`` without reading it: its
    modification time in nanoseconds, its size and its inode, from one
    ``stat`` (links followed, as the file routes follow them); None when the
    file cannot be stat'ed. A rewrite in place moves the time (and usually
    the size), and a file renamed into place has a new inode."""
    try:
        st = path.stat()
    except (OSError, ValueError):
        return None
    return f"{st.st_mtime_ns}-{st.st_size}-{st.st_ino}"


def detect_reports(results_dir: Optional[str]) -> List[Dict[str, Any]]:
    """Return one entry per report spec with its presence.

    Each entry: ``{key, label, desc, kind, exists, stamp}``; ``exists`` is
    False when the file is absent (MultiQC skipped/failed, batch run with no
    pipeline_info, etc.); ``stamp`` is the matched file's ``content_stamp``
    (None when absent), one ``stat`` per report found. No link: a link must
    name its folder (``app/utils/report_route.report_link``, the API's file
    route).
    """
    base = Path(results_dir) if results_dir else None
    is_dir = bool(base and base.is_dir())
    out: List[Dict[str, Any]] = []
    for spec in REPORT_SPECS:
        match = _latest_match(base, spec["glob"]) if is_dir else None
        out.append({
            "key": spec["key"],
            "label": spec["label"],
            "desc": spec["desc"],
            "kind": spec["kind"],
            "exists": match is not None,
            "stamp": content_stamp(match) if match is not None else None,
        })
    return out


def export_report_links(results_dir: Optional[str]) -> List[Dict[str, str]]:
    """Return ``[{label, relpath}]`` for reports present under ``results_dir``.

    ``relpath`` is the matched file's path relative to the results dir (e.g.
    ``multiqc/multiqc_report.html``). Used by the standalone export to link the
    reports it copies under ``raw/`` -- all REPORT_SPECS live under ``multiqc/``
    or ``pipeline_info/``, which the export bundles.
    """
    base = Path(results_dir) if results_dir else None
    if not base or not base.is_dir():
        return []
    out: List[Dict[str, str]] = []
    for spec in REPORT_SPECS:
        match = _latest_match(base, spec["glob"])
        if match is not None:
            out.append({"label": spec["label"], "relpath": str(match.relative_to(base))})
    return out




# --------------------------------------------------------------------------- #
# Serving one report file
# --------------------------------------------------------------------------- #

#: Headers of every response that serves a pipeline report file. The report's
#: own inline scripts run, but in a unique origin (``sandbox`` without
#: ``allow-same-origin``), so it cannot call the API with the operator's
#: session, and ``default-src`` allows no external request. The API's URL
#: serves whichever folder the session holds, so no response is cached.
REPORT_FILE_CSP = ("sandbox allow-scripts; default-src 'self' 'unsafe-inline' "
                   "'unsafe-eval' data: blob:")
REPORT_FILE_HEADERS: Dict[str, str] = {
    "Content-Security-Policy": REPORT_FILE_CSP,
    "X-Content-Type-Options": "nosniff",
    "Cache-Control": "no-store",
}

#: A text report (the execution trace) is served up to this many bytes, cut
#: at the last line end within them, then ``truncation_line``. An HTML report
#: is never cut: a truncated page would not render.
TRACE_CAP_BYTES = 5 * 1024 * 1024
#: Bytes read from the file per chunk of the response.
READ_CHUNK = 64 * 1024

_MEDIA_TYPES = {".html": "text/html", ".htm": "text/html",
                ".txt": "text/plain", ".tsv": "text/plain",
                ".log": "text/plain"}
_OCTET_STREAM = "application/octet-stream"


def media_type_for(name: str) -> str:
    """The media type of a served file, by its extension, from a fixed map."""
    return _MEDIA_TYPES.get(os.path.splitext(name)[1].lower(), _OCTET_STREAM)


def truncation_line(shown: int, size: int, relpath: str) -> str:
    """The last line of a capped trace."""
    return (f"[Truncated: the first {shown:,} of {size:,} bytes are shown. "
            f"The whole trace is {relpath} in the results folder.]")


def report_label(key: str) -> Optional[str]:
    """The label of a key of REPORT_SPECS, None for any other text."""
    spec = _SPEC_BY_KEY.get(key)
    return spec["label"] if spec else None


def report_not_available(key: str) -> str:
    """The 404 sentence for ``key``: an unknown key is named as such; a known
    one is not available, whatever the reason (absent, outside the folder,
    not a regular file), so a refusal does not describe the folder."""
    spec = _SPEC_BY_KEY.get(key)
    if spec is None:
        return f'No report named "{key}".'
    return f"The {spec['label']} is not available in the current results folder."


def real_folder(results_dir: Optional[str]) -> Optional[Path]:
    """The real path of ``results_dir`` when it is a folder, else None."""
    if not results_dir:
        return None
    try:
        base = Path(os.path.realpath(results_dir))
        return base if base.is_dir() else None
    except (OSError, RuntimeError, ValueError):
        return None


def _resolve_beneath(base: Path, key: str) -> Optional[Path]:
    """The real path of report ``key`` under the real folder ``base``."""
    spec = _SPEC_BY_KEY.get(key)
    if spec is None:
        return None
    match = None
    try:
        match = _latest_match(base, spec["glob"])
        if match is None:
            return None
        resolved = Path(os.path.realpath(match))
        resolved.relative_to(base)
        if not resolved.is_file():
            return None
    except ValueError:
        logger.warning("Report path escaped results dir: %s not under %s",
                       match, base)
        return None
    except (OSError, RuntimeError):
        return None
    return resolved


def resolve_report_path(results_dir: Optional[str], key: str) -> Optional[Path]:
    """The real path of report ``key`` under ``results_dir``, or None.

    The key is mapped only through REPORT_SPECS; the newest match of its glob
    is resolved (symbolic links followed) and refused unless its real path
    lies inside the real results folder and is a regular file.
    """
    if key not in _SPEC_BY_KEY:
        return None
    base = real_folder(results_dir)
    return _resolve_beneath(base, key) if base is not None else None


_DIR_FLAGS = (os.O_RDONLY | getattr(os, "O_DIRECTORY", 0)
              | getattr(os, "O_CLOEXEC", 0))


def _open_beneath(base: str, parts: Sequence[str]) -> Optional[int]:
    """A descriptor of ``base/parts...`` opened from a handle on ``base``.

    ``base`` is a real path (no link in it); it is opened with
    ``O_NOFOLLOW`` too, so a folder replaced by a link since it was resolved
    is not followed. Each component is opened relative to its parent's
    descriptor with ``O_NOFOLLOW``, so no symbolic link is followed below
    ``base`` whatever the folder holds by now; the file is opened
    non-blocking (a FIFO would otherwise wait for a writer) and refused
    unless it is a regular file.
    """
    nofollow = getattr(os, "O_NOFOLLOW", 0)
    parent = os.open(base, _DIR_FLAGS | nofollow)
    try:
        for part in parts[:-1]:
            child = os.open(part, _DIR_FLAGS | nofollow, dir_fd=parent)
            os.close(parent)
            parent = child
        fd = os.open(parts[-1], os.O_RDONLY | nofollow | os.O_NONBLOCK
                     | getattr(os, "O_CLOEXEC", 0), dir_fd=parent)
    finally:
        os.close(parent)
    if not stat.S_ISREG(os.fstat(fd).st_mode):
        os.close(fd)
        return None
    return fd


@dataclass
class OpenedReport:
    """An open report file and how to serve it. ``size`` is the file's size
    when it was opened; ``chunks`` serves at most that much (a trace that
    grows meanwhile is served as it was) and closes the handle when it ends
    or is closed early; ``close`` may be called any number of times."""
    key: str
    relpath: str
    size: int
    media_type: str
    capped: bool
    handle: BinaryIO

    def close(self) -> None:
        try:
            self.handle.close()
        except OSError:
            pass

    def chunks(self) -> Iterator[bytes]:
        try:
            limit = min(self.size, TRACE_CAP_BYTES) if self.capped else self.size
            sent = 0
            while sent < limit:
                data = self.handle.read(min(READ_CHUNK, limit - sent))
                if not data:
                    return
                sent += len(data)
                if self.capped and limit < self.size and sent >= limit:
                    yield from self._last_chunk(data, sent)
                    return
                yield data
        except (OSError, ValueError) as exc:  # ValueError: closed meanwhile
            logger.warning("Reading report %s failed: %s", self.relpath, exc)
        finally:
            self.close()

    def _last_chunk(self, data: bytes, sent: int) -> Iterator[bytes]:
        """The capped trace's last chunk, cut after its last line end, and
        the stated last line."""
        cut = data.rfind(b"\n") + 1 or len(data)
        shown = sent - len(data) + cut
        yield data[:cut] if data[:cut].endswith(b"\n") else data[:cut] + b"\n"
        yield (truncation_line(shown, self.size, self.relpath) + "\n").encode()


def open_file_beneath(base: Path, parts: Sequence[str], *, key: str,
                      media_type: str, capped: bool = False) -> Optional[OpenedReport]:
    """The regular file ``base/parts...`` opened for serving, or None.

    ``base`` is a real folder (``real_folder``). The file is opened from a
    handle on ``base``, one component at a time, without following any
    symbolic link (``_open_beneath``), and refused unless it is a regular
    file. The one walk of the Reports page's files and of the Validation
    page's consensus FASTA (``viewmodels/validation_consensus.fasta_for``).
    """
    try:
        fd = _open_beneath(str(base), parts)
    except (OSError, ValueError):
        return None
    if fd is None:
        return None
    try:
        handle = os.fdopen(fd, "rb", buffering=0)
    except OSError:
        os.close(fd)
        return None
    return OpenedReport(
        key=key, relpath="/".join(parts), size=os.fstat(handle.fileno()).st_size,
        media_type=media_type, capped=capped, handle=handle)


def open_report_file(results_dir: Optional[str], key: str) -> Optional[OpenedReport]:
    """Report ``key`` of ``results_dir`` opened for serving, or None.

    The folder's real path is resolved once; ``_resolve_beneath`` decides
    the file under it, and the open then starts again from that real path
    (``open_file_beneath``, no link followed, the folder included), so what
    is served is the file the check named or nothing, never a file a link
    swapped in between reaches.
    """
    if key not in _SPEC_BY_KEY:
        return None
    base = real_folder(results_dir)
    if base is None:
        return None
    resolved = _resolve_beneath(base, key)
    if resolved is None:
        return None
    try:
        rel = resolved.relative_to(base)
    except ValueError:
        return None
    return open_file_beneath(base, rel.parts, key=key,
                             media_type=media_type_for(resolved.name),
                             capped=_SPEC_BY_KEY[key]["kind"] == "text")
