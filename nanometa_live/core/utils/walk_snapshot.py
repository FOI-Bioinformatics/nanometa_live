"""What the freshness walk saw, for the fingerprints of the same epoch.

``check_data_freshness`` (``loader_utils``) stats every file of the watched
folders. On a tick after a change, the per-sample mtime-cache entries then
fingerprinted their own folders again (``_get_path_fingerprint``), which at
96 samples of 60 batches was about 17,000 more ``stat`` calls and the larger
part of a 252 ms hub tick, for a change in one sample. The walk therefore
keeps, per folder, the newest mtime, the summed size, the file count, the
names of its files and its subfolders, and the stats of the files directly
in each watched folder. A fingerprint, a listing (``glob_dir``) and the
subfolders (``subfolders``) of a path the snapshot covers are answered from
it, with the values a fresh walk would give at the moment of the snapshot.
A file changed after the snapshot is seen by the next walk, which moves the
epoch: the snapshot belongs to one epoch and is used only while that epoch
holds, like the epoch's own shortcut (2026-12-16; ``tests/test_walk_snapshot.py``).

The walk (``scan``) is recursive so the freshness fingerprint advances when
files land in nested subdirectories such as the real-time Kraken2 layout
(``kraken2/<sample>/batch_reports/*``); a non-recursive scan of ``kraken2/``
finds no direct files there and the fingerprint would lock in a constant
value, leaving fingerprint-gated callbacks permanently stale. Files past the
stat cap are still COUNTED (no stat, so it stays cheap), mirroring
``_get_path_fingerprint``: an earlier hard return at the cap abandoned the
walk, so on a tree past the cap a new file could fail to bump the freshness
epoch and every per-key mtime-cache entry took the epoch fast-path for ever.
"""

from __future__ import annotations

import fnmatch
import glob
import os
import time
from typing import Dict, List, Optional, Set, Tuple


class WalkSnapshot:
    """One walk of the watched folders of one results folder."""

    __slots__ = ("epoch", "roots", "dirs", "files", "names", "children",
                 "_subtree", "asked", "settling", "newest")

    def __init__(self) -> None:
        self.epoch = -1
        # The folder check_data_freshness was asked about, and whether the
        # newest file of a watched folder was inside the stability window.
        self.asked: Optional[str] = None
        self.settling = False
        # Newest mtime of the files the walk looked at, a saturated folder's
        # included; 0.0 without any.
        self.newest = 0.0
        self.roots: Set[str] = set()
        # folder -> [newest mtime, summed size, file count] of its own files
        self.dirs: Dict[str, List[float]] = {}
        # file directly in a watched folder -> (mtime, size)
        self.files: Dict[str, Tuple[float, int]] = {}
        # folder -> names of the entries in it that are not folders
        self.names: Dict[str, List[str]] = {}
        # folder -> (name, is a link) of each subfolder
        self.children: Dict[str, List[Tuple[str, bool]]] = {}
        self._subtree: Optional[Dict[str, Tuple[float, int, int]]] = None

    def covers(self, path: str) -> bool:
        return any(path == r or path.startswith(r + os.sep) for r in self.roots)

    def drop_root(self, root: str) -> None:
        """Serve nothing under ``root`` (its walk was saturated)."""
        inside = lambda d: d == root or d.startswith(root + os.sep)  # noqa: E731
        self.roots.discard(root)
        self.dirs = {d: v for d, v in self.dirs.items() if not inside(d)}
        self.files = {f: v for f, v in self.files.items()
                      if os.path.dirname(f) != root}
        self.names = {d: v for d, v in self.names.items() if d in self.dirs}
        self.children = {d: v for d, v in self.children.items()
                         if d in self.dirs}

    def subtree(self, folder: str) -> Optional[Tuple[float, int, int]]:
        """(newest mtime, size, count) of every file under ``folder``."""
        if self._subtree is None:
            agg: Dict[str, List[float]] = {}
            for d, (mt, size, count) in self.dirs.items():
                cur = d
                while True:
                    a = agg.get(cur)
                    if a is None:
                        agg[cur] = [mt, size, count]
                    else:
                        if mt > a[0]:
                            a[0] = mt
                        a[1] += size
                        a[2] += count
                    if cur in self.roots:
                        break
                    parent = os.path.dirname(cur)
                    if parent == cur:
                        break
                    cur = parent
            self._subtree = {k: (v[0], int(v[1]), int(v[2])) for k, v in agg.items()}
        return self._subtree.get(folder)


def scan(directory: str, cap: int,
         record: Optional[WalkSnapshot] = None) -> Tuple[float, int]:
    """(newest mtime, file count) under ``directory``, stating at most
    ``cap`` files and counting the rest; with ``record``, the folders'
    sums and listings go into it.

    ``os.scandir`` rather than ``os.walk``: the entries carry their path and
    type, so a file costs its one stat and no path join (the walk runs on
    every hub tick; at 96 samples of 60 batches ``os.walk``'s own work was
    about half of its 92 ms). Same visit as ``os.walk(directory)`` without
    followlinks: a folder's files, then its subfolders in listing order, a
    link to a folder not entered, an unreadable subfolder skipped. An
    unreadable ``directory`` raises ``OSError``; a missing one is empty.
    """
    latest = 0.0
    files_seen = 0
    stack = [directory]
    while stack:
        root = stack.pop()
        try:
            with os.scandir(root) as it:
                entries = list(it)
        except FileNotFoundError:
            continue
        except OSError:
            if root == directory:
                raise
            continue
        own = [0.0, 0, 0] if record is not None else None
        names: List[str] = []
        children: List[Tuple[str, bool]] = []
        subdirs = []
        for entry in entries:
            try:
                is_dir = entry.is_dir()
            except OSError:
                is_dir = False
            if is_dir:
                try:
                    link = entry.is_symlink()
                except OSError:
                    continue
                children.append((entry.name, link))
                if not link:
                    subdirs.append(entry.path)
                continue
            names.append(entry.name)
            files_seen += 1
            if files_seen > cap:
                continue
            if own is not None:
                own[2] += 1
            try:
                st = entry.stat()
            except OSError:
                continue
            mt = st.st_mtime
            if mt > latest:
                latest = mt
            if own is not None:
                if mt > own[0]:
                    own[0] = mt
                own[1] += st.st_size
                if root == directory:
                    record.files[entry.path] = (mt, st.st_size)
        if record is not None:
            record.dirs[root] = own
            record.names[root] = names
            record.children[root] = children
        stack.extend(reversed(subdirs))
    if record is not None:
        record.newest = max(record.newest, latest)
    return latest, files_seen


def fingerprint_from(snap: WalkSnapshot, paths: List[str],
                     cap: int) -> Optional[Tuple[float, int, int]]:
    """``_get_path_fingerprint`` of ``paths`` from the snapshot, or None when
    a path is outside it (the caller then stats).

    A folder is in the snapshot when the walk listed it; a file when it sits
    directly in a watched folder. A path directly in a watched folder that
    the walk did not list does not exist, as the walk saw it: it adds
    nothing, as a missing path adds nothing to a stat-based fingerprint.
    """
    mtime = 0.0
    size = 0
    count = 0
    for raw in paths:
        fp = os.path.normpath(raw)
        if not snap.covers(fp):
            return None
        agg = snap.subtree(fp) if fp in snap.dirs else None
        if agg is not None:
            if agg[2] > cap:
                return None
            if agg[0] > mtime:
                mtime = agg[0]
            size += agg[1]
            count += agg[2]
            continue
        hit = snap.files.get(fp)
        if hit is not None:
            count += 1
            if hit[0] > mtime:
                mtime = hit[0]
            size += hit[1]
            continue
        if os.path.dirname(fp) not in snap.roots:
            # A file deeper down: the snapshot keeps folder sums only.
            return None
    return (mtime, size, count)


#: The latest walk's snapshot; ``current()`` serves it only in its epoch.
_snapshot: Optional[WalkSnapshot] = None


def publish(snap: WalkSnapshot) -> None:
    global _snapshot
    _snapshot = snap


def clear() -> None:
    """Forget the snapshot (``loader_utils.clear_data_cache``)."""
    global _snapshot
    _snapshot = None


def settling(asked_dir: str) -> bool:
    """Whether the last walk of ``asked_dir`` found the newest file of a
    watched folder inside the loaders' stability window. False when the last
    walk was of another folder (another caller walked since)."""
    snap = _snapshot
    return bool(snap is not None and snap.asked == asked_dir and snap.settling)


def newest(asked_dir: str) -> Optional[float]:
    """When the newest result file of ``asked_dir`` was written, as the last
    walk saw it (never in the future); None without a file, or when the last
    walk was of another folder. What dates the data on screen: the time this
    process first saw a change made an old folder read as just updated."""
    snap = _snapshot
    if snap is None or snap.asked != asked_dir or not snap.newest:
        return None
    return min(snap.newest, time.time())


def current() -> Optional[WalkSnapshot]:
    """The snapshot of the current freshness epoch, or None."""
    from nanometa_live.core.utils import loader_utils
    snap = _snapshot
    epoch = loader_utils._freshness_epoch
    if snap is not None and epoch and snap.epoch == epoch:
        return snap
    return None


def glob_dir(folder: str, pattern: str) -> List[str]:
    """``glob.glob(os.path.join(folder, pattern))`` for a pattern without a
    folder part, answered from the current epoch's listing of ``folder``
    (no system call) when the snapshot holds one, else by ``glob``. As
    ``glob``: a name starting with a dot matches only a pattern starting
    with one; the answer is in listing order. From the snapshot a folder
    matching the pattern is not returned (the callers ask for report files);
    ``glob`` returns one."""
    snap = current()
    if snap is not None:
        listed = snap.names.get(os.path.normpath(folder))
        if listed is not None:
            hidden_ok = pattern.startswith(".")
            matched = fnmatch.filter(listed, pattern)
            return [os.path.join(folder, n) for n in matched
                    if hidden_ok or not n.startswith(".")]
    return glob.glob(os.path.join(folder, pattern))


def subfolders(folder: str) -> Optional[List[str]]:
    """The subfolders of ``folder`` (links to folders included, as
    ``os.path.isdir`` counts them) from the current epoch's snapshot, or
    None when the snapshot has no listing of it."""
    snap = current()
    if snap is None:
        return None
    listed = snap.children.get(os.path.normpath(folder))
    if listed is None:
        return None
    return [os.path.join(folder, n) for n, _link in listed]
