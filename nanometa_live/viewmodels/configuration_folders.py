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

With file suffixes (``list_folders(path, suffixes=...)``) the listing also
holds the regular files whose names end with one of them (case ignored),
hidden ones left out, sorted and bounded as the folders are; a link to such
a file is listed by its own name and marked ``link``. ``FILE_MODES`` names
the two modes of ``/config/folders``: ``archive`` (``.tar.gz``, ``.tgz``,
``.tar``, ``.zip``: the Preparation page's genome import, plan 4e) and
``bundle`` (``.tar.gz``, ``.tgz``: the Deployment page's bundle, plan 4f).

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
from nanometa_live.viewmodels.deployment_texts import BUNDLE_SUFFIXES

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
    #: The files listed for the suffixes asked for; empty otherwise.
    files: Tuple[FolderEntry, ...] = ()


#: The archive names the genome import takes (``genome_manager``).
ARCHIVE_SUFFIXES = (".tar.gz", ".tgz", ".tar", ".zip")
#: The file suffixes each file-listing mode of ``/config/folders`` lists;
#: any other mode lists folders only.
FILE_MODES = {"archive": ARCHIVE_SUFFIXES, "bundle": BUNDLE_SUFFIXES}


def more_sentence(count: int, unnamed: int = 0,
                  files: int = 0) -> Optional[str]:
    """The sentence for ``count`` folders past the limit, ``unnamed``
    folders whose names are not valid text and ``files`` archive files past
    the limit, or None."""
    parts = []
    if count == 1:
        parts.append("1 more folder is not listed; type a path to open one.")
    elif count > 1:
        parts.append(f"{count} more folders are not listed; type a path to "
                     "open one.")
    if files == 1:
        parts.append("1 more archive is not listed.")
    elif files > 1:
        parts.append(f"{files} more archives are not listed.")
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


def _is_listed_file(entry: os.DirEntry, suffixes: Tuple[str, ...]) -> bool:
    if not suffixes or not entry.name.lower().endswith(suffixes):
        return False
    try:
        return entry.is_file()
    except OSError:
        return False


def _scan(folder: str, suffixes: Tuple[str, ...]):
    """(folders, files, unnamed): (name, is_link) of the directories and of
    the files ending with one of ``suffixes``; the count of names that are
    not valid text."""
    found, files = [], []
    unnamed = 0
    with os.scandir(folder) as entries:
        for entry in entries:
            if entry.name.startswith("."):
                continue
            try:
                is_dir = entry.is_dir()
            except OSError:
                continue
            if not is_dir and not _is_listed_file(entry, suffixes):
                continue
            if not is_valid_text(entry.name):
                unnamed += is_dir
                continue
            (found if is_dir else files).append((entry.name, entry.is_symlink()))
    return found, files, unnamed


def _entries(folder: str, named) -> Tuple[FolderEntry, ...]:
    named = sorted(named, key=lambda item: (item[0].casefold(), item[0]))
    return tuple(FolderEntry(name=name, path=os.path.join(folder, name),
                             link=link)
                 for name, link in named[:FOLDER_LIMIT])


def list_folders(path: str, suffixes: Tuple[str, ...] = ()) -> FolderListing:
    """The folders inside ``path``, and its files ending with one of
    ``suffixes`` (see the module docstring)."""
    if "\x00" in path or not path.strip():
        return _refused(path, None, DIRECTORY_MISSING)
    folder = _absolute(path)
    parent = os.path.dirname(folder)
    parent = parent if parent and parent != folder else None
    try:
        if not os.path.exists(folder):
            return _refused(folder, parent, DIRECTORY_MISSING)
        if not os.path.isdir(folder):
            return _refused(folder, parent, NOT_A_DIRECTORY)
        found, files, unnamed = _scan(folder, tuple(suffixes))
    except PermissionError:
        return _refused(folder, parent, PERMISSION_DENIED)
    except OSError as exc:
        return _refused(folder, parent,
                        FOLDER_UNREADABLE.format(kind=type(exc).__name__))
    return FolderListing(path=folder, parent=parent,
                         folders=_entries(folder, found),
                         more=more_sentence(len(found) - FOLDER_LIMIT, unnamed,
                                            len(files) - FOLDER_LIMIT),
                         error=None, files=_entries(folder, files))
