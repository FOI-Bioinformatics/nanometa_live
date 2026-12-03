"""The Watchlist page (plan 4d, Task 7; design goals 3 and 4, decisions 8,
10 and 12).

What Dash's Watchlist tab shows, decided once for both interfaces:

- ``gather_watchlist``: the stats bar, the watchlist files (built-in in
  quick-start order, then the custom ones, with the files that failed
  validation), one page of the Monitored Pathogens table (search, on/off
  filter, 25 rows per page, the Kraken2 mapping status and the genome and
  BLAST database presence of the visible page) and the page's notes (what
  boot found, a second instance on the project, the missing taxonomy index,
  validation targets fixed at Start);
- ``list_entries``: the entries of one watchlist file (the accordion);
- ``watchlist_yaml``: the active entries as a v2.0 watchlist file (Dash's
  Download as YAML; an edited entry is written as edited, D12).

Every word the page shows about the data is decided here. The view never
changes the watchlist and never dismisses the startup note (ruling G).
Queries are normalised, never refused: a page that is not a number is 1, a
page past the end is the last, an unknown filter is "all".

The view reads the manager through ``manager.get_all_entries()`` (a copy
taken under the manager's lock), so a change applied meanwhile is never
seen half made. A list carries its file name, not its path: the page is
readable from another computer.

Plain dataclasses and functions; no pydantic (the Dash app imports this
module).
"""

from __future__ import annotations

import logging
import math
import re
from dataclasses import dataclass
from datetime import datetime
from typing import Any, List, Optional, Sequence, Tuple
from urllib.parse import urlsplit

from nanometa_live.core.config.threat_levels import threat_level_info
from nanometa_live.core.taxonomy.pseudo_taxid import is_real_ncbi_taxid
from nanometa_live.core.watchlist.state_file import stable_entry_id
from nanometa_live.core.watchlist.watchlist_manager import (
    EDITABLE_FIELDS,
    WatchlistEntry,
    _get_watchlist_loader,
    entry_ref,
)

logger = logging.getLogger(__name__)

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
    "built: Scan Database, in the 'Verify Watchlist Against Database' card "
    "of the Watchlist tab in the Dash interface, (re)builds it. Enabled "
    "organisms are still screened by name in the meantime.")


# --------------------------------------------------------------------------- #
# The view
# --------------------------------------------------------------------------- #

@dataclass(frozen=True)
class WatchlistStats:
    """The stats bar: every entry, the active (switched-on) ones, the active
    ones whose name was looked up, and the active ones per threat level."""
    total: int
    active: int
    validated: int
    critical: int
    high: int
    moderate: int
    low: int


@dataclass(frozen=True)
class ListView:
    """One watchlist file. ``kind`` is ``builtin`` (shipped with the
    program) or ``custom`` (the project's or the operator's folder);
    ``deletable`` only for an operator's import (``source`` ``user``), the
    one kind ``delete_list`` removes. ``invalid_sentence`` when the file
    failed validation."""
    list_id: str
    name: str
    description: str
    kind: str
    source: str
    source_label: str
    enabled: bool
    entry_count: int
    deletable: bool
    file_name: str
    invalid_sentence: Optional[str]


@dataclass(frozen=True)
class InvalidFileView:
    """A watchlist file that failed validation and its first problem."""
    file_name: str
    problem: str


@dataclass(frozen=True)
class VerificationView:
    """What a name lookup found (Dash's API details dialog)."""
    date: Optional[str]
    scientific_name: Optional[str]
    common_name: Optional[str]
    rank: Optional[str]
    lineage: List[str]
    gtdb_taxonomy: Optional[str]
    ncbi_link: Optional[str]
    gtdb_link: Optional[str]


@dataclass(frozen=True)
class EntryView:
    """One watchlist entry as the table (or a list's accordion) shows it.

    ``entry_id`` is the stable id every write route takes. ``taxid`` is the
    NCBI taxid (null for a name-only entry). The values the edit dialog
    opens with are ``common_name`` to ``enabled`` (``entry_values``).
    ``on_watchlist`` is false only for an entry of a list that is switched
    off (its switch can do nothing). ``custom``: a custom species;
    ``removable``: a custom species no switched-on list also holds (Remove
    is offered). ``has_genome``/``has_blast_db`` are null when they were not
    read (another page than the visible one, a list's accordion, or a
    genome manager that could not be read).
    """
    entry_id: str
    name: str
    common_name: str
    taxid: Optional[int]
    db_taxid: Optional[int]
    threat_level: str
    threat_label: str
    threat_meaning: str
    bsl_level: Optional[int]
    bsl_label: str
    alert_threshold: int
    category: Optional[str]
    organism_type: Optional[str]
    annotation: str
    notes: str
    enabled: bool
    on_watchlist: bool
    custom: bool
    removable: bool
    list_ids: List[str]
    validated: bool
    validation_label: str
    verification: Optional[VerificationView]
    mapping_state: str
    mapping_label: str
    mapping_db_name: Optional[str]
    mapping_db_taxid: Optional[int]
    has_genome: Optional[bool]
    has_blast_db: Optional[bool]
    genome_label: Optional[str]
    blast_label: Optional[str]
    editable_fields: List[str]


@dataclass(frozen=True)
class WatchlistQuery:
    """The query the page was computed for, after normalisation."""
    q: str
    page: int
    show: str


@dataclass(frozen=True)
class WatchlistPageView:
    """The Watchlist page. ``state`` is ``ok`` or ``error`` (``message``
    then says why, naming an exception's type only)."""
    state: str
    message: Optional[str]
    stats: WatchlistStats
    lists: List[ListView]
    invalid_files: List[InvalidFileView]
    invalid_files_sentence: Optional[str]
    entries: List[EntryView]
    query: WatchlistQuery
    page: int
    pages: int
    page_size: int
    total_matches: int
    empty_sentence: Optional[str]
    version: str
    startup_note: Optional[str]
    shared_note: Optional[str]
    index_missing_sentence: Optional[str]
    genome_note: Optional[str]
    validation_note: str
    offline: bool
    #: Disable All's confirmation: how many switched-on organisms it stops
    #: screening (``stats.active``, every entry, not the search's rows).
    disable_all_sentence: str


class UnknownWatchlistList(LookupError):
    """``list_entries`` was asked for a list no watchlist folder holds."""

    def __init__(self, list_id: str):
        self.sentence = UNKNOWN_LIST.format(list_id=list_id)
        super().__init__(self.sentence)


# --------------------------------------------------------------------------- #
# Queries
# --------------------------------------------------------------------------- #

_PAGE_TEXT = re.compile(r"[0-9]+")


def normalise_watchlist_query(q: Any, page: Any, show: Any) -> Tuple[str, int, str]:
    """``(q, page, show)`` as applied; nothing is refused.

    ``q`` is stripped and cut at ``QUERY_MAX`` characters (anything but a
    text is empty). ``page`` is a whole number of ASCII digits (surrounding
    whitespace allowed) from 1 up; anything else is 1, and a number past the
    last page is clamped when the page is computed. ``show`` is ``all``,
    ``on`` or ``off`` (case and surrounding whitespace ignored); anything
    else is ``all``.
    """
    if isinstance(q, int) and not isinstance(q, bool):
        q = str(q)
    text = q.strip()[:QUERY_MAX] if isinstance(q, str) else ""
    number = 1
    if isinstance(page, int) and not isinstance(page, bool):
        number = page
    elif isinstance(page, str) and _PAGE_TEXT.fullmatch(page.strip()):
        digits = page.strip().lstrip("0")
        # A number too long to be a page is past the end.
        number = 10 ** 9 if len(digits) > 9 else int(digits or "0")
    number = number if number >= 1 else 1
    chosen = show.strip().lower() if isinstance(show, str) else ""
    return text, number, chosen if chosen in SHOW_CHOICES else "all"


def _matches(entry: WatchlistEntry, needle: str) -> bool:
    """Dash's search: name, common name, taxid and category (D12)."""
    return (needle in (entry.name or "").lower()
            or needle in (entry.common_name or "").lower()
            or needle in str(entry.taxid if entry.taxid is not None else "")
            or needle in (entry.category or "").lower())


def _sort_key(entry: WatchlistEntry) -> Tuple[int, str]:
    """Dash's order: threat level, then name."""
    return (_THREAT_ORDER.get(entry.threat_level.value, 4), entry.name or "")


# --------------------------------------------------------------------------- #
# Pieces
# --------------------------------------------------------------------------- #

def _stats(entries: Sequence[WatchlistEntry]) -> WatchlistStats:
    active = [e for e in entries if getattr(e, "enabled", True)]
    levels = {level: 0 for level in _THREAT_ORDER}
    for entry in active:
        level = entry.threat_level.value
        if level in levels:
            levels[level] += 1
    return WatchlistStats(
        total=len(entries), active=len(active),
        validated=sum(1 for e in active if e.validated),
        critical=levels["critical"], high=levels["high"],
        moderate=levels["moderate"], low=levels["low"])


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


def _invalid_files(loader) -> List[InvalidFileView]:
    try:
        return [InvalidFileView(file_name=str(name),
                                problem=safe_problem(problem, str(name)))
                for name, problem in loader.find_invalid_watchlist_files()]
    except Exception:
        logger.exception("The invalid watchlist files could not be listed")
        return []


def _invalid_sentence(invalid: Sequence[InvalidFileView]) -> Optional[str]:
    if not invalid:
        return None
    count = len(invalid)
    sentence = (f"{count} watchlist file{'s' if count != 1 else ''} failed "
                f"validation and may be skipped or load incompletely.")
    if count > INVALID_FILES_SHOWN:
        sentence += f" The first {INVALID_FILES_SHOWN} are listed."
    return sentence


def _lists(manager, invalid: Sequence[InvalidFileView]) -> List[ListView]:
    """The watchlist files: built-in in quick-start order (others after, in
    discovery order), then the project's and the operator's lists."""
    problems = {f.file_name: f.problem for f in invalid}
    order = {list_id: i for i, list_id in enumerate(BUILTIN_ORDER)}
    available = manager.get_available_watchlists()
    builtin = [wl for wl in available if wl.get("source") == "builtin"]
    custom = [wl for wl in available if wl.get("source") in ("user", "project")]
    builtin.sort(key=lambda wl: order.get(wl.get("id", ""), 999))
    views = []
    for wl in builtin + custom:
        source = str(wl.get("source") or "builtin")
        path = str(wl.get("file_path") or "")
        file_name = path.replace("\\", "/").rsplit("/", 1)[-1] if path else ""
        problem = problems.get(file_name)
        views.append(ListView(
            list_id=str(wl.get("id", "")),
            name=str(wl.get("name") or wl.get("id", "")),
            description=str(wl.get("description") or ""),
            kind="builtin" if source == "builtin" else "custom",
            source=source,
            source_label=_SOURCE_LABELS.get(source, source.title()),
            enabled=bool(wl.get("enabled")),
            entry_count=int(wl.get("pathogen_count") or 0),
            deletable=source == "user",
            file_name=file_name,
            invalid_sentence=(f"This file failed validation and may load "
                              f"incompletely: {problem}") if problem else None,
        ))
    return views


def _mapping_collection(mapping):
    if mapping is not None:
        return mapping
    try:
        from nanometa_live.core.taxonomy.taxid_mapping import get_mapping_collection
        return get_mapping_collection()
    except Exception:
        logger.debug("No taxid mapping collection", exc_info=True)
        return None


def _index_missing(collection) -> bool:
    """Dash's banner: no mapping is loaded at all."""
    return collection is None or not getattr(collection, "mappings", None)


def _mapping(entry: WatchlistEntry, collection) -> Tuple[str, Optional[str], Optional[int]]:
    """(state, database name, database taxid) of Dash's mapping badge.

    Looked up by the NCBI taxid in the loaded collection, as Dash does; an
    operator-declared database taxid with no mapping is "operator_set".
    """
    info = None
    taxid = entry.taxid
    if collection is not None and taxid:
        try:
            info = collection.get_mapping(taxid)
        except Exception:
            info = None
    if info is None:
        if entry.db_taxid:
            return "operator_set", None, int(entry.db_taxid)
        return "unknown", None, None
    method = getattr(info, "match_method", "") or ""
    db_taxid = getattr(info, "db_taxid", None)
    db_name = getattr(info, "db_name", None) or None
    if method == "operator_db_taxid":
        state = "operator_set"
    elif method == "operator_db_taxid_absent":
        state = "declared_absent"
    else:
        confidence = getattr(info, "confidence", None)
        state = getattr(confidence, "value", confidence) or "unknown"
        if state not in MAPPING_LABELS:
            state = "unknown"
    return state, db_name, int(db_taxid) if db_taxid else None


def https_link(value: Any) -> Optional[str]:
    """``value`` when it is an https URL with a host, else None.

    A verification's links are shown as "NCBI Taxonomy" and "GTDB", and they
    can come from an imported watchlist file as well as from a lookup, so a
    link of any other scheme (``javascript:``, ``data:``, ``http:``) or a
    text that is not a plain URL is not sent (ruling M of plan 4d, Task 11).
    """
    if not isinstance(value, str) or not value or value != value.strip():
        return None
    if any(ch.isspace() or ord(ch) < 32 or ord(ch) == 127 for ch in value):
        return None
    try:
        parts = urlsplit(value)
    except ValueError:
        return None
    if parts.scheme.lower() != "https" or not parts.netloc:
        return None
    return value


def _verification(entry: WatchlistEntry) -> Optional[VerificationView]:
    if not entry.validated:
        return None
    return VerificationView(
        date=entry.validation_date, scientific_name=entry.api_sciname,
        common_name=entry.api_commonname, rank=entry.api_rank,
        lineage=[str(t) for t in (entry.lineage or [])],
        gtdb_taxonomy=entry.gtdb_taxonomy, ncbi_link=https_link(entry.ncbi_link),
        gtdb_link=https_link(entry.gtdb_link))


def _entry_lists(entry: WatchlistEntry) -> List[str]:
    return sorted({str(w) for w in (set(entry.watchlist_ids or ())
                                    | {entry.watchlist_id}) if w})


def _entry_view(entry: WatchlistEntry, *, entry_id: str, collection,
                custom: bool, removable: bool, on_watchlist: bool = True,
                genome: Optional[Tuple[bool, bool]] = None) -> EntryView:
    level = entry.threat_level.value
    info = threat_level_info(level)
    bsl = entry.bsl_level.value if entry.bsl_level else None
    state, db_name, db_taxid = _mapping(entry, collection)
    has_genome, has_blast = genome if genome is not None else (None, None)
    return EntryView(
        entry_id=entry_id,
        name=entry.name or "Unknown",
        common_name=entry.common_name or "",
        taxid=int(entry.taxid) if is_real_ncbi_taxid(entry.taxid) else None,
        db_taxid=int(entry.db_taxid) if entry.db_taxid else None,
        threat_level=level,
        threat_label=info["label"],
        threat_meaning=info["meaning"],
        bsl_level=bsl,
        bsl_label=f"BSL-{bsl}" if bsl else "N/A",
        alert_threshold=int(entry.alert_threshold),
        category=entry.category or None,
        organism_type=entry.organism_type,
        annotation=entry.annotation or "",
        notes=entry.notes or "",
        enabled=bool(entry.enabled) and on_watchlist,
        on_watchlist=on_watchlist,
        custom=custom,
        removable=removable,
        list_ids=_entry_lists(entry),
        validated=bool(entry.validated),
        validation_label=VALIDATED_LABEL if entry.validated else NOT_VALIDATED_LABEL,
        verification=_verification(entry),
        mapping_state=state,
        mapping_label=MAPPING_LABELS[state],
        mapping_db_name=db_name,
        mapping_db_taxid=db_taxid,
        has_genome=has_genome,
        has_blast_db=has_blast,
        genome_label=GENOME_LABELS[has_genome] if has_genome is not None else None,
        # Dash shows the BLAST database only beside a downloaded genome.
        blast_label=BLAST_LABELS[bool(has_blast)] if has_genome else None,
        editable_fields=list(EDITABLE),
    )


def _genome_status(genome_manager, taxid: Optional[int]
                   ) -> Optional[Tuple[bool, bool]]:
    """(has genome, has BLAST database) for an NCBI taxid; (False, False)
    for an entry without one; raises when the manager cannot be read."""
    if not taxid:
        return False, False
    has_genome = bool(genome_manager.has_genome(taxid))
    return has_genome, bool(has_genome and genome_manager.has_blast_db(taxid))


def _genome_manager(genome_manager):
    if genome_manager is not None:
        return genome_manager
    from nanometa_live.core.utils.genome_manager import get_genome_manager
    return get_genome_manager()


def _empty_stats() -> WatchlistStats:
    return WatchlistStats(total=0, active=0, validated=0, critical=0, high=0,
                          moderate=0, low=0)


def error_watchlist_view(message: str, *, version: str = "",
                         offline: bool = False,
                         query: Optional[WatchlistQuery] = None) -> WatchlistPageView:
    """The page when the watchlist cannot be read: ``message`` says why."""
    return WatchlistPageView(
        state="error", message=message, stats=_empty_stats(), lists=[],
        invalid_files=[], invalid_files_sentence=None, entries=[],
        query=query or WatchlistQuery(q="", page=1, show="all"),
        page=1, pages=1, page_size=PAGE_SIZE, total_matches=0,
        empty_sentence=None, version=version, startup_note=None,
        shared_note=None, index_missing_sentence=None, genome_note=None,
        validation_note=VALIDATION_NOTE, offline=bool(offline),
        disable_all_sentence=disable_all_sentence(0))


_LOGGED_MAX = 64
_logged: set = set()


def log_failure_once(what: str, exc: BaseException,
                     level: int = logging.ERROR) -> None:
    """Log ``what`` once per distinct exception type and message (a page
    polled every few seconds would repeat it); the traceback goes to
    DEBUG."""
    key = (what, type(exc).__name__, str(exc))
    if key not in _logged:
        if len(_logged) >= _LOGGED_MAX:
            _logged.clear()
        _logged.add(key)
        logger.log(level, "%s: %s: %s", what, type(exc).__name__, exc)
    logger.debug("%s", what, exc_info=exc)


def _service_flags(service) -> Tuple[set, set]:
    """(custom keys, removable keys) of the service; empty when it cannot
    say."""
    try:
        return set(service.custom_keys()), set(service.removable_keys())
    except Exception:
        logger.exception("The custom watchlist entries could not be read")
        return set(), set()


# --------------------------------------------------------------------------- #
# The page
# --------------------------------------------------------------------------- #

def gather_watchlist(service, *, q: Any = "", page: Any = 1, show: Any = "all",
                     mapping=None, genome_manager=None,
                     offline: bool = False) -> WatchlistPageView:
    """The Watchlist page of ``service``'s watchlist (never raises).

    ``mapping``: the taxid mapping collection (default: the process's);
    ``genome_manager``: what answers ``has_genome``/``has_blast_db`` (default:
    the process's ``get_genome_manager()``), asked for the visible page only;
    ``offline``: the configuration's offline mode. The caller refreshes the
    service from its state file first (``refresh_if_changed``).
    """
    text, wanted_page, chosen = normalise_watchlist_query(q, page, show)
    if service is None:
        return error_watchlist_view(NO_SERVICE_SENTENCE, offline=offline,
                                    query=WatchlistQuery(text, 1, chosen))
    try:
        return _gather(service, text, wanted_page, chosen, mapping,
                       genome_manager, offline)
    except Exception as exc:
        log_failure_once("The watchlist page could not be built", exc)
        return error_watchlist_view(
            READ_FAILED.format(kind=type(exc).__name__),
            version=getattr(service, "version", ""), offline=offline,
            query=WatchlistQuery(text, 1, chosen))


def _gather(service, text: str, wanted_page: int, chosen: str, mapping,
            genome_manager, offline: bool) -> WatchlistPageView:
    version = service.version
    manager = service.manager
    held = manager.get_all_entries()
    entries = list(held.items())
    stats = _stats([entry for _key, entry in entries])

    loader = _get_watchlist_loader()
    invalid = _invalid_files(loader)
    lists = _lists(manager, invalid)

    entries.sort(key=lambda pair: _sort_key(pair[1]))
    if chosen == "on":
        entries = [(k, e) for k, e in entries if e.enabled]
    elif chosen == "off":
        entries = [(k, e) for k, e in entries if not e.enabled]
    if text:
        needle = text.lower()
        entries = [(k, e) for k, e in entries if _matches(e, needle)]

    total = len(entries)
    pages = max(1, math.ceil(total / PAGE_SIZE))
    page = min(wanted_page, pages)
    start = (page - 1) * PAGE_SIZE
    visible = entries[start:start + PAGE_SIZE]

    custom_keys, removable_keys = _service_flags(service)
    collection = _mapping_collection(mapping)

    genome_note = None
    genomes = None
    try:
        genomes = _genome_manager(genome_manager)
        statuses = [_genome_status(genomes, e.taxid if is_real_ncbi_taxid(e.taxid)
                                   else None) for _k, e in visible]
    except Exception as exc:
        log_failure_once("The genome status of the watchlist page could not "
                         "be read", exc, level=logging.WARNING)
        genome_note = GENOME_NOTE
        statuses = [None] * len(visible)

    views = [
        _entry_view(entry, entry_id=entry_ref(entry).id, collection=collection,
                    custom=key in custom_keys, removable=key in removable_keys,
                    genome=status)
        for (key, entry), status in zip(visible, statuses)
    ]

    note = getattr(service, "startup_note", None)
    empty = None
    if total == 0:
        empty = NO_MATCH if held and (text or chosen != "all") else EMPTY_WATCHLIST
    return WatchlistPageView(
        state="ok", message=None, stats=stats, lists=lists,
        invalid_files=list(invalid[:INVALID_FILES_SHOWN]),
        invalid_files_sentence=_invalid_sentence(invalid),
        entries=views, query=WatchlistQuery(text, page, chosen),
        page=page, pages=pages, page_size=PAGE_SIZE, total_matches=total,
        empty_sentence=empty, version=version,
        startup_note=(note.sentence or None) if note is not None else None,
        shared_note=SHARED_NOTE if getattr(
            service, "shared_with_another_instance", False) else None,
        index_missing_sentence=(INDEX_MISSING_SENTENCE
                                if _index_missing(collection) else None),
        genome_note=genome_note,
        validation_note=VALIDATION_NOTE,
        offline=bool(offline),
        disable_all_sentence=disable_all_sentence(stats.active),
    )


# --------------------------------------------------------------------------- #
# One list
# --------------------------------------------------------------------------- #

def list_name(service, list_id: str) -> str:
    """The display name of the watchlist file ``list_id``; raises
    ``UnknownWatchlistList`` for a list no watchlist folder holds."""
    for wl in service.manager.get_available_watchlists():
        if wl.get("id") == list_id:
            return str(wl.get("name") or list_id)
    raise UnknownWatchlistList(list_id)


def list_entries(service, list_id: str, *, mapping=None) -> List[EntryView]:
    """The entries of the watchlist file ``list_id`` in the file's order.

    An entry the manager holds (its list is on, or another source loaded
    it) is shown as the watchlist holds it, edits included; an entry of a
    list that is switched off is shown from the file, switched off and with
    ``on_watchlist`` false. Raises ``UnknownWatchlistList`` for a list no
    watchlist folder holds; the genome status is not read.
    """
    manager = service.manager
    available = {wl.get("id") for wl in manager.get_available_watchlists()}
    if list_id not in available:
        raise UnknownWatchlistList(list_id)
    pathogens = _get_watchlist_loader().load_watchlist(list_id)
    held = manager.get_all_entries()
    custom_keys, removable_keys = _service_flags(service)
    collection = _mapping_collection(mapping)
    views = []
    for p in pathogens:
        db_taxid = getattr(p, "db_taxid", None) or None
        key = manager.resolve_entry_key(taxid=p.taxid_ncbi, db_taxid=db_taxid,
                                        name=p.name)
        entry = held.get(key) if key is not None else None
        if entry is not None:
            views.append(_entry_view(
                entry, entry_id=entry_ref(entry).id, collection=collection,
                custom=key in custom_keys, removable=key in removable_keys))
            continue
        file_entry = WatchlistEntry.from_dict({
            "name": p.name, "names_alt": p.names_alt, "taxid": p.taxid_ncbi,
            "db_taxid": db_taxid, "common_name": p.common_name,
            "threat_level": p.threat_level, "bsl_level": p.bsl_level,
            "category": p.category, "alert_threshold": p.alert_threshold,
            "notes": p.notes, "organism_type": getattr(p, "organism_type", None),
            "annotation": getattr(p, "annotation", ""), "enabled": False,
        }, watchlist_id=list_id)
        views.append(_entry_view(
            file_entry,
            entry_id=stable_entry_id(p.taxid_ncbi or None, db_taxid, p.name),
            collection=collection, custom=False, removable=False,
            on_watchlist=False))
    return views


# --------------------------------------------------------------------------- #
# Download as YAML
# --------------------------------------------------------------------------- #

def _now() -> datetime:
    return datetime.now()


def download_filename(now: Optional[datetime] = None) -> str:
    """``watchlist-<YYYY-MM-DD_HH-MM-SS>.yaml``."""
    return f"watchlist-{(now or _now()):%Y-%m-%d_%H-%M-%S}.yaml"


def active_watchlist_yaml(manager, now: Optional[datetime] = None) -> str:
    """The active entries of ``manager`` as a v2.0 watchlist file; an edited
    entry is written with its edited values (D12)."""
    import yaml

    from nanometa_live.core.watchlist.watchlist_loader import build_watchlist_yaml

    entries = [e.to_dict() for e in manager.get_active_entries().values()]
    doc = build_watchlist_yaml(
        entries,
        name="Nanometa Live watchlist export",
        description=(f"{len(entries)} active organisms, exported "
                     f"{(now or _now()):%Y-%m-%d %H:%M}."),
    )
    return yaml.safe_dump(doc, sort_keys=False, allow_unicode=True)


def watchlist_yaml(service, now: Optional[datetime] = None) -> str:
    """Dash's Download as YAML for ``service``'s watchlist."""
    return active_watchlist_yaml(service.manager, now)


# --------------------------------------------------------------------------- #
# One entry (the write routes' current values)
# --------------------------------------------------------------------------- #

def entry_view(service, entry_id: str, *, mapping=None) -> Optional[EntryView]:
    """The entry whose stable id is ``entry_id`` as the table shows it, or
    None when the watchlist holds no such entry. A refused edit
    (``changed_since_opened``) answers with it, so the dialog can show the
    current values; the genome status is not read."""
    key = service.key_of(entry_id)
    if key is None:
        return None
    entry = service.manager.get_all_entries().get(key)
    if entry is None:
        return None
    custom_keys, removable_keys = _service_flags(service)
    return _entry_view(entry, entry_id=entry_ref(entry).id,
                       collection=_mapping_collection(mapping),
                       custom=key in custom_keys, removable=key in removable_keys)


# --------------------------------------------------------------------------- #
# Add custom species: the lookup's fields
# --------------------------------------------------------------------------- #

LOOKUP_NOT_UNDERSTOOD = (
    'The request could not be read: "lookup" must hold the result of a name '
    "lookup.")

_NCBI_TEXT = (("ncbi_link", "ncbi_link"), ("api_sciname", "sciname"),
              ("api_commonname", "commonname"), ("api_rank", "rank"))
_GTDB_TEXT = (("gtdb_link", "gtdb_link"), ("gtdb_taxonomy", "gtdb_taxonomy"))


class LookupNotUnderstood(ValueError):
    """A lookup result that is not shaped as the lookup returns it."""

    def __init__(self) -> None:
        super().__init__(LOOKUP_NOT_UNDERSTOOD)
        self.sentence = LOOKUP_NOT_UNDERSTOOD


def _text_or_none(value: Any) -> Optional[str]:
    if value is None or isinstance(value, str):
        return value
    raise LookupNotUnderstood()


def lookup_fields(lookup: Any, *, has_taxid: bool,
                  now: Optional[datetime] = None) -> dict:
    """The verification fields Add custom species records from a name
    lookup's result (``{"ncbi": {...} | None, "gtdb": {...} | None}``, as
    Dash's lookup stores it): links, names, rank and lineage, ``validated``
    and the date, and the NCBI taxid when the form gave none. Dash and the
    API add a species with the same fields. Raises ``LookupNotUnderstood``
    for a result of any other shape."""
    if lookup is None:
        return {}
    if not isinstance(lookup, dict):
        raise LookupNotUnderstood()
    ncbi, gtdb = lookup.get("ncbi"), lookup.get("gtdb")
    if not isinstance(ncbi, (dict, type(None))) or not isinstance(
            gtdb, (dict, type(None))):
        raise LookupNotUnderstood()
    fields: dict = {}
    if ncbi:
        for target, source in _NCBI_TEXT:
            fields[target] = _text_or_none(ncbi.get(source))
        lineage = ncbi.get("lineage")
        if lineage is not None and not (
                isinstance(lineage, list)
                and all(isinstance(t, str) for t in lineage)):
            raise LookupNotUnderstood()
        fields["lineage"] = lineage
        taxid = ncbi.get("taxid")
        if taxid is not None and (isinstance(taxid, bool)
                                  or not isinstance(taxid, (int, str))):
            raise LookupNotUnderstood()
        if not has_taxid and taxid:
            fields["taxid"] = taxid
        fields["validated"] = True
    if gtdb:
        for target, source in _GTDB_TEXT:
            fields[target] = _text_or_none(gtdb.get(source))
        fields["validated"] = True
    if fields.get("validated"):
        from datetime import timezone
        stamp = now or datetime.now(timezone.utc)
        fields["validation_date"] = stamp.replace(tzinfo=None).isoformat() + "Z"
    return fields
