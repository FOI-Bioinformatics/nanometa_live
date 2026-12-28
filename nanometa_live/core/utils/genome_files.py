"""Genome FASTA files and BLAST database sets that are complete or absent.

A reference genome is read as present when ``<genomes>/<taxid>.fasta``
exists, and a BLAST database when ``<blast>/<taxid>.fasta.nhr`` exists
(``GenomeDownloadManager.has_genome`` / ``has_blast_db``). A file written in
place under those names is therefore read as present while it is still being
written, and stays present after a full disk, a timeout or a killed process
cut it short (plan 4e, decision D4).

So every writer goes through a temporary name in the destination folder and
renames only when the content is complete:

- a FASTA is written to ``.<name>.<random>.partial`` beside its final name,
  flushed, synced, optionally validated, then ``os.replace``d onto it;
- a BLAST database is built by makeblastdb into a hidden folder
  ``.build-<taxid>-<random>`` inside the BLAST folder, and its files are
  renamed into place one by one, the header file (``.nhr``, or the ``.nal``
  alias of a multi-volume database) last, since that file is what marks the
  database as present.

Neither temporary name matches the patterns the cache scans for (a FASTA
suffix, a ``.nhr`` beside a taxid), so a leftover is never read as a genome.
Leftovers of a killed process are removed by ``sweep_leftovers`` once they
are older than ``LEFTOVER_AGE_S``.
"""

from __future__ import annotations

import contextlib
import logging
import os
import secrets
import shutil
import tempfile
import time
import zipfile
from pathlib import Path
from typing import BinaryIO, Callable, Optional

logger = logging.getLogger(__name__)

#: Suffix of a FASTA still being written.
PARTIAL_SUFFIX = ".partial"
#: Prefix of the folder a BLAST database is built in.
BUILD_PREFIX = ".build-"
#: A leftover older than this cannot belong to a write in progress: the
#: genome download and makeblastdb time out after 600 and 300 s.
LEFTOVER_AGE_S = 3600
#: Suffixes whose presence marks a BLAST database as present; moved last.
BLAST_MARKERS = (".nhr", ".nal")
_CHUNK = 1024 * 1024


def _temporary_name(output: Path) -> Path:
    return output.with_name(
        f".{output.name}.{secrets.token_hex(6)}{PARTIAL_SUFFIX}")


def place_file(
    output: Path,
    write: Callable[[BinaryIO], None],
    validate: Optional[Callable[[Path], bool]] = None,
) -> bool:
    """Write ``output`` through a temporary file in its own folder.

    ``write`` receives the open temporary file. When it raises, the temporary
    file is removed and the exception propagates; ``output`` is untouched.
    When ``validate`` rejects the written file it is removed and False is
    returned. Otherwise the file is synced and renamed onto ``output``.
    """
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    temp = _temporary_name(output)
    # 0o644 before the umask, as a plain open() would create it.
    fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
    try:
        with os.fdopen(fd, "wb") as fh:
            write(fh)
            fh.flush()
            os.fsync(fh.fileno())
        if validate is not None and not validate(temp):
            temp.unlink(missing_ok=True)
            return False
        os.replace(temp, output)
        return True
    except BaseException:
        with contextlib.suppress(OSError):
            temp.unlink()
        raise


def place_copy(source: Path, output: Path,
               validate: Optional[Callable[[Path], bool]] = None) -> bool:
    """Copy ``source`` to ``output`` through a temporary file."""
    def write(dst: BinaryIO) -> None:
        with open(source, "rb") as src:
            shutil.copyfileobj(src, dst, _CHUNK)
    return place_file(output, write, validate)


def place_zip_member(archive: zipfile.ZipFile, member: str, output: Path,
                     validate: Optional[Callable[[Path], bool]] = None) -> bool:
    """Extract one archive member to ``output`` through a temporary file."""
    def write(dst: BinaryIO) -> None:
        with archive.open(member) as src:
            shutil.copyfileobj(src, dst, _CHUNK)
    return place_file(output, write, validate)


@contextlib.contextmanager
def blast_build_folder(blast_dir: Path, taxid: int):
    """A hidden folder in ``blast_dir`` to build one database in; removed on exit."""
    folder = Path(tempfile.mkdtemp(prefix=f"{BUILD_PREFIX}{taxid}-",
                                   dir=str(blast_dir)))
    try:
        yield folder
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def install_blast_set(build_folder: Path, db_name: str, blast_dir: Path) -> bool:
    """Rename a database built in ``build_folder`` into ``blast_dir``.

    Returns False, moving nothing, when the build wrote no header file. The
    header file is moved last, so the database reads as present only once
    every other file is in place.
    """
    files = sorted(p for p in build_folder.iterdir()
                   if p.is_file() and p.name.startswith(f"{db_name}."))
    markers = [p for p in files if p.suffix in BLAST_MARKERS]
    if not markers:
        return False
    rest = [p for p in files if p.suffix not in BLAST_MARKERS]
    for path in rest + markers:
        os.replace(path, blast_dir / path.name)
    return True


def sweep_leftovers(genomes_dir: Path, blast_dir: Path,
                    max_age_s: float = LEFTOVER_AGE_S) -> int:
    """Remove temporary files and build folders older than ``max_age_s``.

    They are left behind only by a process that was killed while writing.
    Returns the number removed; a failure to remove one is logged.
    """
    cutoff = time.time() - max_age_s
    found = []
    with contextlib.suppress(OSError):
        found += [p for p in Path(genomes_dir).iterdir()
                  if p.name.startswith(".") and p.name.endswith(PARTIAL_SUFFIX)]
    with contextlib.suppress(OSError):
        found += [p for p in Path(blast_dir).iterdir()
                  if p.name.startswith(BUILD_PREFIX)]
    removed = 0
    for path in found:
        try:
            if path.lstat().st_mtime >= cutoff:
                continue
            if path.is_dir() and not path.is_symlink():
                shutil.rmtree(path)
            else:
                path.unlink()
            removed += 1
        except OSError as exc:
            logger.warning("Could not remove the leftover %s: %s", path.name, exc)
    if removed:
        logger.info("Removed %d leftover partial genome or BLAST file(s)", removed)
    return removed
