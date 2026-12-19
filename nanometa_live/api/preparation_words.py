"""The words of the Preparation write routes and jobs (plan 4e, Task 8), and
the rules their request texts are read by.

Every refusal and outcome is decided here, once; none names a server path:
a job's outcome is readable from another computer (D5). Plain constants and
functions; no web framework.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any, List, Optional, Sequence, Tuple, Union

#: The title of each refusal code.
TITLES = {
    # dash: app/tabs/preparation_tab.py (_busy_toast)
    "busy": "Preparation running",
    "offline": "Offline mode",
    # dash: viewmodels/preparation_texts.py (DELETE_REFUSED_TITLE)
    "running": "Delete refused",
    "count_changed": "Genome cache changed",
    "invalid": "Request refused",
    "unknown_genome": "Genome not found",
    "not_saved": "Not done",
}

# --- what holds the lock (the busy sentence names it) ----------------------

RUN_ALL_WHAT = "Run All"
DOWNLOAD_WHAT = "Download one genome"
IMPORT_WHAT = "Import genomes"
DELETE_WHAT = "Delete genome"
DELETE_ALL_WHAT = "Delete all genomes"

# --- refusals ----------------------------------------------------------------

BODY_NOT_UNDERSTOOD = ("The request could not be read: its body must be a "
                       "JSON object.")
RUN_NOT_UNDERSTOOD = ('The request could not be read: "stage" must be "all" '
                      'or a stage name, and "skip_existing" true or false.')
DOWNLOAD_NOT_UNDERSTOOD = ('The request could not be read: "genome_taxid" '
                           "must be a whole number from 1.")
IMPORT_NOT_UNDERSTOOD = ('The request could not be read: "kind" must be '
                         '"folder" or "archive", and "path" a path.')
MAPPED_NOT_UNDERSTOOD = ('The request could not be read: "files" must be a '
                         "list of file names, each once, with a taxid that is "
                         "a whole number from 1.")
OVERRIDE_NOT_UNDERSTOOD = ('The request could not be read: "taxids_are_ncbi" '
                           'must be true or false, and "nomenclature" "ncbi", '
                           '"gtdb" or "unknown".')
GENOME_TAXID_NOT_UNDERSTOOD = "The genome taxid must be a whole number from 1."
COUNT_NOT_UNDERSTOOD = ('The request could not be read: "count" must be the '
                        "number of genomes the confirmation showed.")
#: dash: core/utils/genome_manager.py (download_genome)
OFFLINE_DOWNLOAD = "Offline mode -- use Import to add genomes."
ALREADY_PRESENT = ("The genome of {name} is already present; delete it first "
                   "to fetch it again.")
UNKNOWN_DOWNLOAD = "No switched-on watchlist organism has the genome taxid {taxid}."
UNKNOWN_DELETE = "The genome cache holds no genome of taxid {taxid}."
DELETE_FAILED = "The genome could not be deleted (see the log)."
COUNT_CHANGED = ("The genome cache changed since the confirmation was shown, so "
                 "nothing was deleted. Now: {sentence} Confirm again to delete.")
NOT_ABSOLUTE = ("The path to import from must be absolute, as the folder "
                "browser gives it.")
FOLDER_NOT_FOUND = "The folder to import from was not found, or is not a folder."
ARCHIVE_NOT_ACCEPTED = ("The archive to import was not found, or is not a "
                        ".tar.gz, .tgz, .tar or .zip file.")
UNEXPECTED = "The request could not be completed ({kind})."

# --- answers without a job ---------------------------------------------------

DELETED_ONE = ("The genome of {name} (taxid {taxid}) was deleted with its BLAST "
               "database.")
CHECK_STARTED = ("The readiness check was started; the checklist shows its "
                 "result when it ends.")

# --- progress and outcomes ---------------------------------------------------

STARTING = "Starting..."
CANCELLED_BEFORE_STAGE = "Cancelled before a stage started; nothing was changed."
FETCHING = "Fetching the genome of {name}..."
BUILDING = "Building the BLAST database of {name}..."
CANCELLED_BEFORE_FETCH = "Cancelled before the fetch started; nothing was changed."
NOT_FETCHED = "The genome of {name} could not be fetched (see the log)."
FETCHED_CANCELLED = ("Cancelled after the genome of {name} was fetched; its "
                     "BLAST database was not built.")
FETCHED_AND_BUILT = ("The genome of {name} was fetched and its BLAST database "
                     "built.")
FETCHED_NOT_BUILT = ("The genome of {name} was fetched; its BLAST database "
                     "could not be built (see the log).")
EXTRACTING = "Extracting the archive..."
IMPORTING = "Importing genomes..."
IMPORTING_ONE = "Importing {index}/{total}: {name}"
FOLDER_GONE = "The folder to import from could not be read."
ARCHIVE_UNREADABLE = "The archive could not be read ({kind})."
#: Unrecognised file names an outcome names before "and N more".
NAMES_SHOWN = 5


def _genomes(n: int) -> str:
    return "1 genome was" if n == 1 else f"{n} genomes were"


def ran_count(ran: int, planned: int) -> str:
    if ran < planned:
        return f"{ran} of {planned} stages ran."
    return f"{ran} stages ran."


def unknown_genome(taxid: int, *, deleting: bool = False) -> str:
    return (UNKNOWN_DELETE if deleting else UNKNOWN_DOWNLOAD).format(taxid=taxid)


def deleted_all(deleted: int, wanted: int) -> str:
    if not wanted:
        return "The genome cache held no genome; nothing was deleted."
    if deleted == wanted:
        return f"{_genomes(deleted)} deleted."
    return (f"{deleted} of {wanted} genomes were deleted; the others could not "
            "be (see the log).")


def _named(names: Sequence[str]) -> str:
    text = ", ".join(names[:NAMES_SHOWN])
    if len(names) > NAMES_SHOWN:
        text += f", and {len(names) - NAMES_SHOWN} more"
    return text


def import_outcome(imported: int, unrecognised: Sequence[str], kind: str) -> str:
    """What a folder or archive import did; the files waiting for a taxid
    named by file name."""
    if not imported and not unrecognised:
        return (f"No genome was imported: the {kind} holds no FASTA file "
                "(.fasta, .fna or .fa, optionally gzipped).")
    head = (f"{_genomes(imported)} imported." if imported
            else "No genome was imported.")
    if not unrecognised:
        return head
    names = sorted(unrecognised)
    if len(names) == 1:
        return (f"{head} 1 file was not recognised: {names[0]}; give it a "
                "taxid and import it.")
    return (f"{head} {len(names)} files were not recognised: {_named(names)}; "
            "give each a taxid and import them.")


def mapped_outcome(imported: int, failed: int) -> str:
    head = f"{_genomes(imported)} imported." if imported else \
        "No genome was imported."
    if failed:
        return f"{head} {failed} could not be imported (see the log)."
    return head


def import_cancelled(imported: int) -> str:
    return f"Cancelled: {_genomes(imported)} imported before the cancel."


def not_waiting(name: str) -> str:
    return (f"'{name}' is not among the files of the last import that wait "
            "for a taxid.")


# --- reading request texts ---------------------------------------------------

#: The most digits a taxid or a count may have.
_MAX_DIGITS = 9


def positive_int(value: Any) -> Optional[int]:
    """``value`` when it is a whole number from 1 (not a boolean) of at most
    nine digits, else None."""
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value if 0 < value < 10 ** _MAX_DIGITS else None


def _digits(text: Any) -> Optional[int]:
    if not isinstance(text, str):
        return None
    text = text.strip()
    if not text or len(text) > _MAX_DIGITS or not text.isascii() \
            or not text.isdigit():
        return None
    return int(text)


def positive_int_text(text: Any) -> Optional[int]:
    """A text of one to nine ASCII digits naming a number from 1, else None."""
    number = _digits(text)
    return number if number else None


def count_int_text(text: Any) -> Optional[int]:
    """A text of one to nine ASCII digits, else None."""
    return _digits(text)


def mapped_files(value: Any) -> Optional[List[Tuple[str, int]]]:
    """``[(name, taxid)]`` of a mapped import's ``files``, else None."""
    if not isinstance(value, list) or not value:
        return None
    out, seen = [], set()
    for item in value:
        if not isinstance(item, dict):
            return None
        name, taxid = item.get("name"), positive_int(item.get("taxid"))
        if not isinstance(name, str) or not name or taxid is None \
                or name in seen:
            return None
        seen.add(name)
        out.append((name, taxid))
    return out


@dataclass(frozen=True)
class PathRefusal:
    sentence: str


def import_path(kind: str, text: Any) -> Union[str, PathRefusal]:
    """The path an import reads (R10), or why it is refused. A folder must
    exist and be a directory; an archive must be an existing regular file
    whose name ends with ``.tar.gz``, ``.tgz``, ``.tar`` or ``.zip``: what
    the folder browser lists. The sentence names no path."""
    from nanometa_live.core.utils.genome_manager import is_genome_archive_name
    if not isinstance(text, str) or not text.strip() or "\x00" in text:
        return PathRefusal(IMPORT_NOT_UNDERSTOOD)
    path = os.path.expanduser(text.strip())
    if not os.path.isabs(path):
        return PathRefusal(NOT_ABSOLUTE)
    try:
        if kind == "folder":
            return path if os.path.isdir(path) else PathRefusal(FOLDER_NOT_FOUND)
        if os.path.isfile(path) and is_genome_archive_name(os.path.basename(path)):
            return path
    except (OSError, ValueError):
        pass
    return PathRefusal(FOLDER_NOT_FOUND if kind == "folder"
                       else ARCHIVE_NOT_ACCEPTED)
