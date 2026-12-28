"""The Watchlist page's fixed words and text rules (plan 4d).

The constants of the page (page size, the built-in lists' order, the
editable fields), the labels and sentences the view sends, and the two
rules a text from a file passes before it is sent: ``safe_problem`` (a
watchlist file's problem with no path in it) and ``https_link`` (a link
only when it is an https URL). ``nanometa_live.viewmodels.watchlist``
imports every public name from here; import them from there.

Plain constants and functions; no pydantic (the Dash app imports this
module).
"""

from __future__ import annotations

import re
from typing import Any, Optional
from urllib.parse import urlsplit

from nanometa_live.core.watchlist.watchlist_manager import EDITABLE_FIELDS
from nanometa_live.core.workflow.preparation_records import (
    STAGE_LABELS, PrepStage)

#: Rows per page of the entry table (Dash's ``WATCHLIST_TABLE_PAGE_SIZE``).
PAGE_SIZE = 25
#: The longest search text applied; a longer one is cut.
QUERY_MAX = 200
#: The invalid watchlist files listed by name (Dash lists five).
INVALID_FILES_SHOWN = 5

#: The built-in lists in the order of Dash's quick-start buttons.
BUILTIN_ORDER = (
    "clinical_pathogens",
    "foodborne",
    "who_drinking_water",
    "respiratory",
    "cdc_bioterrorism",
    "who_priority",
    "nosocomial_eskape",
    "wastewater_surveillance",
    "zoonotic_one_health",
)

#: The fields the edit dialog can change, in the dialog's order.
EDITABLE = tuple(EDITABLE_FIELDS) + ("enabled",)

SHOW_CHOICES = ("all", "on", "off")
_THREAT_ORDER = {"critical": 0, "high": 1, "moderate": 2, "low": 3}
_SOURCE_LABELS = {"builtin": "Builtin", "user": "User", "project": "Project"}

#: Kraken2 mapping states and the words Dash's badge shows for each.
MAPPING_LABELS = {
    "exact": "Exact",
    "fuzzy": "Fuzzy",
    "manual": "Manual",
    "partial": "Partial",
    "unmapped": "Not Found",
    "unknown": "Not Scanned",
    "operator_set": "Operator-set",
    "declared_absent": "Declared, absent",
}

VALIDATED_LABEL = "Name looked up in public taxonomy (naming only)"
NOT_VALIDATED_LABEL = "Name not looked up"
GENOME_LABELS = {True: "Genome: Downloaded", False: "Genome: Not downloaded"}
BLAST_LABELS = {True: "BLAST DB: Ready", False: "BLAST DB: Not built"}
GENOME_NOTE = ("The genome and BLAST database status could not be read; the "
               "genome column is left empty.")

NO_SERVICE_SENTENCE = ("The watchlist service is not running in this process; "
                       "the watchlist cannot be shown.")
READ_FAILED = "The watchlist could not be read ({kind})."
EMPTY_WATCHLIST = "No pathogens in watchlist."
NO_MATCH = "No watchlist entry matches this search."
UNKNOWN_LIST = "No watchlist named {list_id} was found."

#: The page's statement that validation targets are taken at Start (D8).
VALIDATION_NOTE = (
    "Watchlist changes apply to screening at once. The organisms checked by "
    "confirmatory validation are taken from the watchlist when a run starts, "
    "so a change applies to them from the next Start.")
#: Stated once another instance on the project has changed the state file.
SHARED_NOTE = (
    "Another Nanometa Live instance on this project has changed this "
    "watchlist. Each instance takes the other's changes when it next reads or "
    "changes the watchlist.")
#: Disable All's confirmation (ruling K of plan 4d, Task 10): Disable All
#: acts on every entry, so the page states how many switched-on organisms
#: stop being screened, whatever its search shows.
DISABLE_ALL_NONE = ("No organism on the watchlist is switched on; Disable All "
                    "changes nothing.")
DISABLE_ALL_ONE = ("Disable All switches off the 1 organism on the watchlist "
                   "that is switched on, whatever the search shows. It is no "
                   "longer screened until it is switched on again.")
DISABLE_ALL_MANY = ("Disable All switches off all {n} organisms on the "
                    "watchlist that are switched on, whatever the search "
                    "shows. They are no longer screened until they are "
                    "switched on again.")


def disable_all_sentence(active: int) -> str:
    """Disable All's confirmation for ``active`` switched-on entries."""
    if active <= 0:
        return DISABLE_ALL_NONE
    if active == 1:
        return DISABLE_ALL_ONE
    return DISABLE_ALL_MANY.format(n=active)


#: The taxonomy index has not been built (Dash's banner, for a page that
#: is not on Dash's Watchlist tab).
#: The import's replace offer (``POST /watchlist/imports`` answering
#: ``exists``): the file as the server would write it, never its folder
#: (ruling L of plan 4d, Task 11).
IMPORT_EXISTS = ("A watchlist file named '{name}' is already among your "
                 "watchlists. Replace it, or rename the file and import it "
                 "again.")
#: The same, when a file of the other extension holds that watchlist.
IMPORT_EXISTS_OTHER = (
    "Another file of your watchlists already holds the watchlist "
    "'{watchlist}', and a watchlist is identified by its file name without "
    "the extension, so importing '{name}' would hide it. Replace it, or "
    "rename the file and import it again.")


def import_exists_sentence(name: str, kind: str) -> str:
    """The replace offer for an import named ``name`` (the reduced name)
    whose collision is ``kind`` (``exists`` or ``stem``, as
    ``classify_upload_collision`` says)."""
    if kind == "stem":
        from pathlib import Path
        return IMPORT_EXISTS_OTHER.format(name=name, watchlist=Path(name).stem)
    return IMPORT_EXISTS.format(name=name)


INDEX_MISSING_SENTENCE = (
    "Taxonomy index is empty or stale. The 'In Database' column cannot be "
    "checked against the Kraken2 database until the taxonomy index has been "
    f"built: run '{STAGE_LABELS[PrepStage.BUILD_INDEX]}' and "
    f"'{STAGE_LABELS[PrepStage.GENERATE_MAPPINGS]}' on the Preparation page. "
    "Enabled organisms are still screened by name in the meantime.")


_YAML_PREFIX = "Invalid YAML syntax: "
#: A PyYAML mark line: ``  in "<stream name>", line L, column C``.
_YAML_MARK = re.compile(r'^\s*in "[^"]*", line (\d+), column (\d+)\s*$')
_ERRNO = re.compile(r"^\[Errno (\d+)\] ")
_QUOTED_PATH = re.compile(r"(['\"])((?:[A-Za-z]:)?[/\\][^'\"]*)\1")
_BARE_PATH = re.compile(r"(?<![\w.:/\\])(?:[A-Za-z]:)?[/\\][^\s'\"]+")


def _last_part(path: str) -> str:
    return path.replace("\\", "/").rstrip("/").rsplit("/", 1)[-1]


def safe_problem(problem: str, file_name: str) -> str:
    """A watchlist file's problem with no path in it (the page is readable
    from another computer).

    The loader's texts can name the file by its full path: a YAML syntax
    error carries PyYAML's marks (``in "<path>", line L, column C``), an
    unreadable file ``str(OSError)`` (``[Errno 13] Permission denied:
    '<path>'``) and a missing one ``File not found: <path>``. A YAML error
    becomes its problem and the problem's line and column; an ``OSError``
    its type only; any other absolute path is reduced to its last part.
    """
    text = str(problem or "")
    errno = _ERRNO.match(text)
    if errno:
        kind = type(OSError(int(errno.group(1)), "")).__name__
        return f"The file could not be read ({kind})."
    if text.startswith(_YAML_PREFIX):
        lines = text[len(_YAML_PREFIX):].split("\n")
        marks = [i for i, line in enumerate(lines) if _YAML_MARK.match(line)]
        if marks:
            last = marks[-1]
            line_no, column = _YAML_MARK.match(lines[last]).groups()
            before = [line.strip() for line in lines[:last]
                      if line.strip() and not _YAML_MARK.match(line)]
            what = before[-1] if before else "the file could not be parsed"
            text = f"{_YAML_PREFIX}{what} (line {line_no}, column {column})"
    text = _QUOTED_PATH.sub(lambda m: m.group(1) + _last_part(m.group(2))
                            + m.group(1), text)
    return _BARE_PATH.sub(lambda m: _last_part(m.group(0)), text)


def https_link(value: Any) -> Optional[str]:
    """``value`` when it is an https URL with a host, else None.

    A verification's links are shown as "NCBI Taxonomy" and "GTDB", and they
    can come from an imported watchlist file as well as from a lookup, so a
    link of any other scheme (``javascript:``, ``data:``, ``http:``) or a
    text that is not a plain URL is not sent (ruling M of plan 4d, Task 11),
    nor one without a host name or with credentials before the host (final
    review of plan 4d).
    """
    if not isinstance(value, str) or not value or value != value.strip():
        return None
    if any(ch.isspace() or ord(ch) < 32 or ord(ch) == 127 for ch in value):
        return None
    try:
        parts = urlsplit(value)
        parts.port  # a malformed port raises ValueError
    except ValueError:
        return None
    if parts.scheme.lower() != "https" or not parts.netloc:
        return None
    # A host is required, and no user or password: the text before an "@"
    # reads as the host to an operator ("https://www.ncbi.nlm.nih.gov@
    # other.example/" opens other.example).
    if "@" in parts.netloc or not parts.hostname:
        return None
    return value
