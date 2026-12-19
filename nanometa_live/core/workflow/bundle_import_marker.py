"""The marker an import leaves while it writes into an installation.

A bundle import copies genomes, BLAST databases, the conda cache, the
pipeline source, plugins and container images into the installation, which
takes minutes, and cannot be undone halfway. Before its first write it
writes ``<data_dir>/.bundle-import-in-progress.json`` (the bundle's file
name, the start time and the holder) and it removes the marker after the
copy finished and the post-copy checksum pass found nothing wrong (plan 4f,
decision 15). A marker found while no import holds the preparation lock
therefore means an import stopped partway (a server stopped, a crash, Dash's
Cancel, a full disk), and the readiness checklist states it.

An unreadable marker is still a marker: its presence is the fact, so it
reads as an import of "unknown". The marker names the bundle by its file
name only, never a path: the readiness rows can be read from another
computer.

Imported by Dash and the command line: imports no pydantic and no ``api/``
module.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

from nanometa_live.core.utils.atomic_write import atomic_write_json
from nanometa_live.core.workflow.preparation_state import current_holder

MARKER_NAME = ".bundle-import-in-progress.json"

#: What an import names itself in the preparation lock's record.
IMPORT_WHAT = "Import bundle"
#: What an export names itself in the preparation lock's record.
EXPORT_WHAT = "Export bundle"

UNKNOWN = "unknown"

INTERRUPTED_SENTENCE = (
    "An import of {bundle} started at {time} stopped partway; "
    "import the bundle again."
)


@dataclass(frozen=True)
class ImportMarker:
    bundle: str
    started_at: str
    holder: str


def write_marker(data_dir: Path, bundle_name: str, holder: str) -> None:
    """Write the marker atomically (a temporary file renamed over it)."""
    atomic_write_json(Path(data_dir) / MARKER_NAME, {
        "bundle": bundle_name,
        "started_at": datetime.now().astimezone().isoformat(
            timespec="seconds"),
        "holder": holder,
    })


def clear_marker(data_dir: Path) -> None:
    """Remove the marker; a marker already gone is not an error."""
    (Path(data_dir) / MARKER_NAME).unlink(missing_ok=True)


def _text(data: Any, key: str) -> str:
    value = data.get(key) if isinstance(data, dict) else None
    return value if isinstance(value, str) and value else UNKNOWN


def read_marker(data_dir: Path) -> Optional[ImportMarker]:
    """The marker, or None when there is none. A marker that cannot be read
    or parsed reads as ``ImportMarker("unknown", "unknown", "unknown")``."""
    path = Path(data_dir) / MARKER_NAME
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    except (OSError, UnicodeDecodeError):
        return ImportMarker(UNKNOWN, UNKNOWN, UNKNOWN)
    try:
        data = json.loads(text)
    except ValueError:
        data = None
    return ImportMarker(bundle=_text(data, "bundle"),
                        started_at=_text(data, "started_at"),
                        holder=_text(data, "holder"))


def import_running(data_dir: Path) -> bool:
    """Whether a bundle import holds the installation's preparation lock.
    Never blocks."""
    holding = current_holder(Path(data_dir))
    return holding is not None and holding[1] == IMPORT_WHAT


def interrupted_import(data_dir: Path) -> Optional[ImportMarker]:
    """The marker of an import that stopped partway: present while no import
    holds the installation's preparation lock. None otherwise."""
    marker = read_marker(data_dir)
    if marker is None or import_running(data_dir):
        return None
    return marker


def started_text(marker: ImportMarker) -> str:
    """The marker's start time in this machine's local time, to the second;
    the stored text when it is not a time."""
    try:
        started = datetime.fromisoformat(marker.started_at)
    except ValueError:
        return marker.started_at
    if started.tzinfo is not None:
        started = started.astimezone()
    return started.strftime("%Y-%m-%d %H:%M:%S")


def interrupted_sentence(marker: ImportMarker) -> str:
    """What the readiness checklist and the Deployment page say about it."""
    return INTERRUPTED_SENTENCE.format(bundle=marker.bundle,
                                       time=started_text(marker))
