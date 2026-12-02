"""The folder browser of the Configuration page: the folders inside one
folder (plan 4b, ruling 6).

``list_folders`` lists the directories inside one directory: hidden ones
(a name starting with ".") are left out, the rest sorted by name ignoring
case, at most ``FOLDER_LIMIT`` with a sentence for the rest. A path that is
not a readable directory is answered with a sentence and no folders.
``start_folder`` is where the browser opens: the field's current value
when it names a directory, else the home directory.

Links: the listed folder's path is normalised (``~`` expanded, made
absolute) but never resolved, so a link the operator chose stays named as
chosen and its parent is the folder that holds the link. Inside a folder, a
symbolic link to a directory is listed by its own name and path, marked
``link``; a link to anything else, or one whose target is missing, is left
out. A folder whose name is not valid UTF-8 (a lone surrogate in Python) is
left out and counted in ``more``: a JSON answer cannot carry the name. The only thing read about a link's target is whether it is a
directory: nothing outside the listed folder is listed until the operator
opens the link.

No web framework is imported.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any, Mapping, Optional, Tuple

from nanometa_live.viewmodels.configuration import (
    DIRECTORY_MISSING, NOT_A_DIRECTORY)
from nanometa_live.viewmodels.configuration_fields import (
    FIELD_BY_KEY, is_valid_text, pipeline_source_parts)

#: At most this many folders are listed.
FOLDER_LIMIT = 500
#: Dash's folder browser's sentence for a folder it may not read.
PERMISSION_DENIED = "Permission denied. Cannot access this directory."
FOLDER_UNREADABLE = "The folder could not be read: {kind}."


@dataclass(frozen=True)
class FolderEntry:
    name: str
    path: str
    link: bool


@dataclass(frozen=True)
class FolderListing:
    """The folders inside ``path``; ``more`` says how many more there are,
    ``error`` why none could be listed."""
    path: str
    parent: Optional[str]
    folders: Tuple[FolderEntry, ...]
    more: Optional[str]
    error: Optional[str]


def more_sentence(count: int, unnamed: int = 0) -> Optional[str]:
    """The sentence for ``count`` folders past the limit and ``unnamed``
    folders whose names are not valid text, or None."""
    parts = []
    if count == 1:
        parts.append("1 more folder is not listed; type a path to open one.")
    elif count > 1:
        parts.append(f"{count} more folders are not listed; type a path to "
                     "open one.")
    if unnamed == 1:
        parts.append("1 folder whose name is not valid text is not listed.")
    elif unnamed > 1:
        parts.append(f"{unnamed} folders whose names are not valid text are "
                     "not listed.")
    return " ".join(parts) or None


def _absolute(text: str) -> str:
    return os.path.abspath(os.path.expanduser(text.strip()))


def _field_folder(key: Any, config: Mapping[str, Any]) -> str:
    """The folder a path field holds, or ""."""
    if not isinstance(key, str):
        return ""
    if key == "pipeline_local_path":
        kind, _branch, location = pipeline_source_parts(config.get("pipeline_source"))
        return location if kind == "local" else ""
    spec = FIELD_BY_KEY.get(key)
    if spec is None or not spec.browse:
        return ""
    value = config.get(key)
    return value if isinstance(value, str) else ""


def start_folder(key: Any, config: Optional[Mapping[str, Any]]) -> str:
    """The folder the browser opens at for the field ``key``: its current
    value when that names a directory, else the home directory."""
    text = _field_folder(key, config or {})
    if text.strip() and "\x00" not in text:
        folder = _absolute(text)
        if os.path.isdir(folder):
            return folder
    return os.path.expanduser("~")


def _refused(folder: str, parent: Optional[str], sentence: str) -> FolderListing:
    return FolderListing(path=folder, parent=parent, folders=(), more=None,
                         error=sentence)


def list_folders(path: str) -> FolderListing:
    """The folders inside ``path`` (see the module docstring)."""
    if "\x00" in path or not path.strip():
        return _refused(path, None, DIRECTORY_MISSING)
    folder = _absolute(path)
    parent = os.path.dirname(folder)
    parent = parent if parent and parent != folder else None
    found = []
    unnamed = 0
    try:
        if not os.path.exists(folder):
            return _refused(folder, parent, DIRECTORY_MISSING)
        if not os.path.isdir(folder):
            return _refused(folder, parent, NOT_A_DIRECTORY)
        with os.scandir(folder) as entries:
            for entry in entries:
                if entry.name.startswith("."):
                    continue
                try:
                    if not entry.is_dir():
                        continue
                except OSError:
                    continue
                if is_valid_text(entry.name):
                    found.append((entry.name, entry.is_symlink()))
                else:
                    unnamed += 1
    except PermissionError:
        return _refused(folder, parent, PERMISSION_DENIED)
    except OSError as exc:
        return _refused(folder, parent,
                        FOLDER_UNREADABLE.format(kind=type(exc).__name__))
    found.sort(key=lambda item: (item[0].casefold(), item[0]))
    shown = tuple(FolderEntry(name=name, path=os.path.join(folder, name), link=link)
                  for name, link in found[:FOLDER_LIMIT])
    return FolderListing(path=folder, parent=parent, folders=shown,
                         more=more_sentence(len(found) - FOLDER_LIMIT, unnamed),
                         error=None)
