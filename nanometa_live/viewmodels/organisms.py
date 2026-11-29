"""Organisms page view model.

What the Organisms page states about one sample, or about all samples
together: the organism rows the filters choose from, the watched organisms
with their detection and validation, the banner over them, the depth caveat
and the page's state. The Dash tab renders from an ``OrganismsView`` and the
HTTP API serialises the same object, so the two cannot state different
things about one sample. Every word, count and badge text is decided here.

The rules are the ones ``update_main_results`` (``app/tabs/main_tab.py``)
applied: per-taxon reads are ``cumul_reads``; sequences analysed are root
plus unclassified (``get_classification_stats``); a watched organism is
matched by the helpers in ``main_tab_helpers``, which count subspecies as
species. Two corrections are made: the watched badge counts the detected
rows it stands beside (``watched_detected``), and ties in the ranking are
broken by report order, where the callback's sort left them undefined.

The view filters nothing itself. ``rows`` holds, per offered rank, the 100
rows with the most reads (more only in a report whose ``%`` does not fall
with the reads, see ``_kept_positions``). ``normalise_organism_filters``
turns raw filter inputs into values, with today's fallbacks;
``select_organism_rows`` applies them, and its answer equals the
callback's chain over the whole report for every input today's controls
can send.
"""
import logging
import math
import numbers
import os
import re
from dataclasses import dataclass, replace
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

import pandas as pd

from nanometa_live.app.tabs.dashboard_helpers import DEFAULT_LOW_READ_FLOOR
from nanometa_live.app.tabs.main_tab_helpers import (
    _entries_from_snapshot,
    filter_detected_species,
    get_all_watchlist_with_detection,
    not_detected_caveat,
)
from nanometa_live.app.tabs.verdict_states import unreadable_reports_clause
from nanometa_live.app.utils.callback_helpers import get_classification_stats
from nanometa_live.app.utils.outdir_resolution import resolve_outdir_for_fingerprint
from nanometa_live.core.config.threat_levels import threat_level_info
from nanometa_live.core.taxonomy.ranks import count_organisms_found, rank_plain_label
from nanometa_live.core.utils.attribution import is_negative_control
from nanometa_live.core.utils.classification_loaders import (
    load_kraken_data, sample_has_report_file, unreadable_reports_of,
)
from nanometa_live.core.utils.loader_utils import _in_worker_process
from nanometa_live.core.utils.read_support import (
    READ_SUPPORT_LABELS, READ_SUPPORT_TOOLTIP, read_support_level,
)
from nanometa_live.core.utils.validation_levels import BLAST_LEVEL_LABELS
from nanometa_live.core.utils.validation_loaders import load_blast_validation_data
from nanometa_live.core.watchlist.watchlist_manager import get_watchlist_manager

logger = logging.getLogger(__name__)

#: Ranks the page's rank filter offers, and those it selects by default.
ORGANISM_RANKS_OFFERED = ("S", "S1", "G", "F")
DEFAULT_RANKS = ("S", "G")
DEFAULT_MIN_ABUNDANCE = 0.1
DEFAULT_TOP = 10
TOP_MIN, TOP_MAX = 5, 100

#: Cards shown before the "Show N more" overflow takes over. One cap for
#: every card list on the page: the browser cost is per mounted card,
#: watched or not (audit 2026-08-21: 129 watched cards froze Chrome).
MAX_VISIBLE_CARDS = 20

#: Rows kept per offered rank (at least). ``select_organism_rows`` can
#: therefore answer any ``top`` up to ``TOP_MAX`` exactly.
ROWS_PER_RANK = TOP_MAX

ALL_SAMPLES = "All Samples"

NO_DATA_TITLE = "No Organism Data"
NO_RESULTS_MESSAGE = ("Select a sample or start an analysis to view organism "
                      "results")
NO_OUTPUT_MESSAGE = "This sample has produced no output."
NOT_MEASURED_MESSAGE = "No report could be read for this sample yet."
NO_MATCHES_TITLE = "No Matches"
NO_MATCHES_MESSAGE = (
    "No additional organisms found matching the current filters. "
    "Try adjusting the minimum abundance or taxonomic rank filters.")
NO_ROWS_TO_EXPORT = ("No organisms match the current filters, so there is "
                     "nothing to export.")
#: The note that says the watchlist could not be loaded; ": {reason}" follows.
#: A watchlist that did not load is not an empty watchlist.
WATCHLIST_LOAD_FAILED = "The watchlist could not be loaded"
ERROR_TITLE = "Organism data could not be read"
NEGATIVE_CONTROL_NOTE = "This sample is declared a negative control."

#: The watched banner's footnote: it counts any reads at species rank, where
#: the Dashboard banner counts only entries above their alert threshold.
WATCHED_BANNER_FOOTNOTE = (
    "Lists every watchlist hit at species rank. The Dashboard banner counts "
    "only pathogens above their alert threshold.")
WATCHED_BANNER_NAMES = 5

#: The read-support words of this page. An entry without reads reads "Not
#: Detected" on its card, as ``OrganismCard`` writes it.
_READ_SUPPORT_WORDS = {**READ_SUPPORT_LABELS, "none": "Not Detected"}
_RANK_LABEL_CODES = ORGANISM_RANKS_OFFERED + ("S2", "S3")

# Validation badge words, as BlastValidationBadge and ValidationBadge
# (app/components/organism_components.py) render them.
_BADGE_LEVELS = ("validated", "partial", "failed", "no_data")
_BLAST_LABELS = BLAST_LEVEL_LABELS
_MINIMAP2_STATUS = {"confirmed": "validated", "uncertain": "partial",
                    "rejected": "failed"}


@dataclass(frozen=True)
class OrganismRow:
    """One report row. ``reads`` is ``cumul_reads``; ``abundance`` is
    Kraken2's ``%`` (the clade's share of all reads, unclassified included).
    ``watched`` is set when the taxid is a watched entry's display taxid."""
    taxid: int
    name: str
    rank: str
    reads: int
    abundance: float
    abundance_text: str
    read_support: str
    watched: bool


@dataclass(frozen=True)
class ValidationBadge:
    """One method's validation badge: its level and today's texts.

    For a BLAST-only result ``label`` is the badge word ("BLAST Verified");
    beside a minimap2 result each method shows its rate as ``label`` ("64%"
    or "N/A") and ``method`` names it.
    """
    method: str
    level: str
    label: str
    detail: str


@dataclass(frozen=True)
class WatchedRow:
    """One watchlist entry. ``counted_taxid`` is the report taxid of the row
    the card counts (None when not detected), decided once in
    ``get_all_watchlist_with_detection``; ``taxid`` is the taxid the card is
    shown and opened by: that row, else the entry's database taxid, else
    its NCBI taxid on an NCBI database, else None (no report taxid is
    known). ``ncbi_taxid`` is the entry's own. ``rank_label`` is what the
    card puts after "Identified at" (always "Species", as the card has
    always said for a watched entry)."""
    taxid: Optional[int]
    ncbi_taxid: int
    name: str
    detected: bool
    status_label: str
    reads: int
    abundance: float
    abundance_text: str
    read_support: str
    rank_label: str
    threat_level: str
    threat_label: str
    threat_meaning: str
    annotation: str
    validation: Tuple[ValidationBadge, ...]
    counted_taxid: Optional[int] = None
    #: The key the watchlist manager stores the entry under (its identity
    #: key; fork entries sharing an NCBI taxid differ here). The card's
    #: controls and the "watched" report opening use it. None for an entry
    #: the manager does not hold (a legacy watchlist item).
    entry_key: Optional[int] = None


@dataclass(frozen=True)
class WatchedBanner:
    """The banner over the watched organisms: watchlist hits at species rank."""
    headline: str
    names: Tuple[str, ...]
    more: Optional[str]
    footnote: str


@dataclass(frozen=True)
class OrganismsView:
    """The Organisms page of one sample, or of all samples together.

    ``state`` is ``ok``, ``no_results`` (no results folder), ``no_output``
    (the sample produced nothing), ``not_measured`` (it has output and no
    report could be read yet) or ``error`` (the load raised). In every state
    but ``ok`` the rows are empty, ``title`` and ``message`` say why, and
    ``watched_total`` still counts the active watchlist entries.
    """
    sample: str
    state: str
    title: str
    message: str
    total_reads: Optional[int]
    classification_rate: Optional[float]
    classification_rate_text: str
    organisms_found: int
    rows: Tuple[OrganismRow, ...]
    watched: Tuple[WatchedRow, ...]
    watched_detected: int
    watched_total: int
    watched_banner: Optional[WatchedBanner]
    not_detected_caveat: Optional[str]
    notes: Tuple[str, ...]
    rank_labels: Dict[str, str]
    read_support_labels: Dict[str, str]
    read_support_tooltip: str
    validation_enabled: bool
    #: True when loading the watchlist raised; ``notes`` then says why and
    #: ``watched`` (empty) is not a statement about the watchlist.
    watchlist_failed: bool = False


#: The only characters stripped from the ends of a filter text: space, tab,
#: line feed, carriage return, form feed, vertical tab. Bare ``str.strip()``
#: also strips U+001C to U+001F, U+0085, U+00A0 and other Unicode spaces.
FILTER_STRIP_CHARS = " \t\n\r\f\v"

#: A filter text that is a number, after stripping (ASCII digits only).
_NUMBER_TEXT = re.compile(
    r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?")


def _normalise_ranks(ranks: Any) -> Tuple[str, ...]:
    if ranks is None:
        items: Tuple[Any, ...] = ()
    elif isinstance(ranks, str):
        items = (ranks,)
    else:
        try:
            items = tuple(ranks)
        except TypeError:
            items = ()
    chosen = {code.strip(FILTER_STRIP_CHARS) for code in items
              if isinstance(code, str)}
    return tuple(c for c in ORGANISM_RANKS_OFFERED if c in chosen) \
        or DEFAULT_RANKS


def _read_number(value: Any) -> Optional[float]:
    """The number a filter value reads as, or None when it is unreadable.

    A text is read only when it matches ``_NUMBER_TEXT`` after stripping
    ``FILTER_STRIP_CHARS``; a number only when it is real, not a bool and
    finite. A result that is not finite ("1e400") is unreadable.
    """
    if isinstance(value, str):
        text = value.strip(FILTER_STRIP_CHARS)
        if not _NUMBER_TEXT.fullmatch(text):
            return None
        number = float(text)
    elif isinstance(value, numbers.Real) and not isinstance(value, bool):
        number = float(value)
    else:
        return None
    return number if math.isfinite(number) else None


def _normalise_min_abundance(value: Any) -> float:
    number = _read_number(value)
    if number is None:
        return DEFAULT_MIN_ABUNDANCE
    # A negative value is 0 (and -0 is 0: ``+ 0.0`` drops the sign).
    return min(max(number, 0.0), 100.0) + 0.0


def _read_integer(value: Any) -> Optional[int]:
    """A whole number, or None when ``value`` is unreadable or has a
    fraction. An integer is taken as it is (no float rounding)."""
    if isinstance(value, numbers.Integral) and not isinstance(value, bool):
        return int(value)
    number = _read_number(value)
    if number is None or not number.is_integer():
        return None
    return int(number)


def _normalise_top(value: Any) -> int:
    number = _read_integer(value)
    if not number:
        return DEFAULT_TOP
    return min(max(number, TOP_MIN), TOP_MAX)


def normalise_organism_filters(ranks: Any, min_abundance: Any, top: Any
                               ) -> Tuple[Tuple[str, ...], float, int]:
    """The one rule that turns raw filter inputs (a form, a URL) into the
    values ``select_organism_rows`` takes. The browser implements the same
    rule (``frontend/src/organisms/filter.ts``); this text defines it.

    Stripping: only six ASCII characters are stripped from both ends of a
    text: space (U+0020), tab (U+0009), line feed (U+000A), carriage return
    (U+000D), form feed (U+000C) and vertical tab (U+000B). Nothing else
    (not U+001C to U+001F, U+0085, U+00A0, a byte-order mark or any other
    Unicode space). The same set is used for numbers and for rank codes.

    Reading a number. A text is a number only if, after stripping, it is
    exactly: an optional "+" or "-"; then either one or more ASCII digits
    0-9, optionally followed by "." and zero or more ASCII digits, or "."
    followed by one or more ASCII digits; then optionally "e" or "E", an
    optional "+" or "-" and one or more ASCII digits. It is read as the
    nearest double; a result that is not finite ("1e400") is unreadable.
    There are no underscores, no digits of other scripts, no "inf", "nan"
    or "Infinity", no hexadecimal or binary forms and no thousands
    separators. A value that is already a number is readable when it is a
    real number, not a bool, and finite. Everything else is unreadable:
    None, "", any other text, a bool, a list, a dict.

    ``ranks``: None gives ``DEFAULT_RANKS``. A text is one code and is not
    split ("S,G" is no code); a sequence gives its text elements (others
    are dropped). Each code is stripped as above and matched
    case-sensitively, as Kraken2 writes them, against
    ``ORGANISM_RANKS_OFFERED`` (" S1 " is S1; "s1" is no code); unknown
    codes and duplicates are dropped; none left gives ``DEFAULT_RANKS``.
    The result is in the order of ``ORGANISM_RANKS_OFFERED``.

    ``min_abundance``: unreadable gives ``DEFAULT_MIN_ABUNDANCE`` (0.1); a
    negative number gives 0 (-0 gives 0, never -0); above 100 gives 100;
    0 stays 0.

    ``top``: unreadable, not a whole number (10.5, "10.5") or 0 gives
    ``DEFAULT_TOP`` (10); a whole number ("10.0" and "1e3" are whole) is
    brought to the nearer of ``TOP_MIN`` and ``TOP_MAX`` when outside them.
    """
    return (_normalise_ranks(ranks), _normalise_min_abundance(min_abundance),
            _normalise_top(top))


def select_organism_rows(rows: Sequence[OrganismRow], ranks: Sequence[str],
                         min_abundance: float, top: int) -> List[OrganismRow]:
    """The rows the page shows: rank in ``ranks``, ``abundance`` at least
    ``min_abundance``, most reads first (ties in the given order), the first
    ``top``. The table and its count use all of them; the organism cards
    those that are not watched.

    Strict: it takes values ``normalise_organism_filters`` has produced and
    applies no fallback of its own (no ranks select nothing).
    """
    wanted = set(ranks)
    chosen = [r for r in rows
              if r.rank in wanted and r.abundance >= min_abundance]
    chosen.sort(key=lambda r: -r.reads)
    return chosen[:top]


def _sample_label(sample: Optional[str]) -> str:
    return ALL_SAMPLES if sample is None or sample == ALL_SAMPLES else str(sample)


def _abundance_text(value: float) -> str:
    return f"{value:.1f}%"


def _reads_column(frame: pd.DataFrame) -> str:
    return "cumul_reads" if "cumul_reads" in frame.columns else "reads"


def _kept_positions(pcts: List[float]) -> List[int]:
    """Which rows of one rank, given in reads order, a filter can show.

    A row can be among the first ``ROWS_PER_RANK`` rows of some selection
    only when fewer than ``ROWS_PER_RANK`` rows before it have at least its
    ``%``: those rows pass every minimum abundance it passes and precede it.
    Every other row is never shown. Where ``%`` falls with the reads, as in
    every report the loaders give, these are the first ``ROWS_PER_RANK``;
    otherwise more rows are kept, counted with a Fenwick tree.
    """
    if all(a >= b for a, b in zip(pcts, pcts[1:])):
        return list(range(min(len(pcts), ROWS_PER_RANK)))
    order = {v: i + 1 for i, v in enumerate(sorted(set(pcts), reverse=True))}
    tree = [0] * (len(order) + 1)
    kept = []
    for pos, pct in enumerate(pcts):
        k = i = order[pct]
        at_least = 0
        while i > 0:
            at_least += tree[i]
            i -= i & -i
        if at_least < ROWS_PER_RANK:
            kept.append(pos)
        while k < len(tree):
            tree[k] += 1
            k += k & -k
    return kept


def _organism_rows(frame: pd.DataFrame,
                   watched_taxids: frozenset) -> Tuple[OrganismRow, ...]:
    """The rows any filter can show, in one list by reads descending; ties
    keep report order (stable sort). Per offered rank these are the
    ``ROWS_PER_RANK`` rows with the most reads (``_kept_positions``)."""
    col = _reads_column(frame)
    taxid = pd.to_numeric(frame["taxid"], errors="coerce").fillna(0)
    cand = frame[(taxid > 1) & frame["rank"].isin(ORGANISM_RANKS_OFFERED)]
    if cand.empty:
        return ()
    cand = cand.sort_values(col, ascending=False, kind="stable")
    ranks = cand["rank"].astype(str).tolist()
    pcts = cand["%"].fillna(0.0).astype(float).tolist()
    by_rank: Dict[str, List[int]] = {}
    for pos, rank in enumerate(ranks):
        by_rank.setdefault(rank, []).append(pos)
    keep = sorted(positions[i] for positions in by_rank.values()
                  for i in _kept_positions([pcts[p] for p in positions]))
    cand = cand.iloc[keep]
    out = []
    for tid, name, rank, reads, pct in zip(
            cand["taxid"].astype(int).tolist(),
            cand["name"].astype(str).tolist(),
            cand["rank"].astype(str).tolist(),
            cand[col].fillna(0).astype(int).tolist(),
            cand["%"].fillna(0.0).astype(float).tolist()):
        out.append(OrganismRow(
            taxid=tid, name=name.strip(), rank=rank, reads=reads,
            abundance=pct, abundance_text=_abundance_text(pct),
            read_support=read_support_level(reads),
            watched=tid in watched_taxids))
    return tuple(out)


def _number(value: Any) -> float:
    """A badge figure as a number; a missing figure is 0, as the badge's
    ``.get(..., 0)`` default makes it."""
    try:
        return float(value) if value is not None else 0.0
    except (TypeError, ValueError):
        return 0.0


def _blast_only_badge(data: Mapping[str, Any]) -> ValidationBadge:
    status = data.get("status", "no_data")
    level = status if status in _BADGE_LEVELS else "no_data"
    if status == "no_data":
        detail = "BLAST validation not available"
    else:
        detail = (f"{_number(data.get('validation_rate', 0)):.0f}% verified "
                  f"({int(_number(data.get('validated_reads', 0))):,} of "
                  f"{int(_number(data.get('total_reads', 0))):,} reads)")
    return ValidationBadge(method="BLAST", level=level,
                           label=_BLAST_LABELS[level], detail=detail)


def _method_badge(method: str, status: Any, rate: Any, validated: Any,
                  total: Any, avg_mapq: Any = 0) -> ValidationBadge:
    """One method's badge beside another's (``ValidationBadge`` today)."""
    level = status if status in _BADGE_LEVELS else "no_data"
    if status == "no_data":
        return ValidationBadge(method=method, level=level, label="N/A",
                               detail=f"{method} validation not available")
    rate = _number(rate)
    detail = (f"{rate:.0f}% ({int(_number(validated)):,}/"
              f"{int(_number(total)):,})")
    if method == "minimap2" and _number(avg_mapq) > 0:
        detail += f" MapQ:{_number(avg_mapq):.0f}"
    return ValidationBadge(method=method, level=level, label=f"{rate:.0f}%",
                           detail=detail)


def _validation_badges(data: Optional[Mapping[str, Any]]
                      ) -> Tuple[ValidationBadge, ...]:
    """The badges of one watched organism's validation result.

    None or an empty result gives no badge. A result with minimap2 figures
    gives a BLAST and a minimap2 badge; otherwise one BLAST badge. The
    texts are those of ``_render_validation_badges`` in
    ``organism_components``.
    """
    if not data:
        return ()
    if data.get("minimap2_validated_reads") is None:
        return (_blast_only_badge(data),)
    mm2_status = data.get("minimap2_status", "no_data")
    mm2_status = _MINIMAP2_STATUS.get(mm2_status, mm2_status)
    return (
        _method_badge("BLAST", data.get("status", "no_data"),
                      data.get("validation_rate", 0),
                      data.get("validated_reads", 0),
                      data.get("total_reads", 0)),
        _method_badge("minimap2", mm2_status,
                      data.get("minimap2_validation_rate", 0),
                      data.get("minimap2_validated_reads", 0),
                      data.get("total_reads", 0),
                      data.get("minimap2_avg_mapq", 0)),
    )


def _watched_row(entry: Mapping[str, Any],
                 validation: Optional[Mapping[int, Any]]) -> WatchedRow:
    detected = bool(entry.get("detected"))
    reads = int(entry.get("reads") or 0)
    abundance = float(entry.get("abundance") or 0.0)
    taxid = entry.get("taxid")
    taxid = int(taxid) if taxid is not None else None
    counted = entry.get("counted_taxid")
    level = str(entry.get("threat_level") or "unknown")
    info = threat_level_info(level)
    badges = _validation_badges((validation or {}).get(taxid))
    return WatchedRow(
        taxid=taxid, ncbi_taxid=int(entry.get("ncbi_taxid") or taxid or 0),
        counted_taxid=int(counted) if counted is not None else None,
        entry_key=(int(entry["entry_key"])
                   if entry.get("entry_key") is not None else None),
        name=str(entry.get("name") or ""), detected=detected,
        status_label="DETECTED" if detected else "NOT DETECTED",
        reads=reads, abundance=abundance,
        abundance_text=_abundance_text(abundance),
        read_support=read_support_level(reads) if detected else "none",
        rank_label=rank_plain_label("S"), threat_level=level,
        threat_label=info["label"], threat_meaning=info["meaning"],
        annotation=str(entry.get("annotation") or ""), validation=badges)


def _watched_banner(detected: Sequence[Mapping[str, Any]]
                    ) -> Optional[WatchedBanner]:
    """``create_species_alert_banner``'s words, as data."""
    if not detected:
        return None
    count = len(detected)
    head = ("1 watched species with reads" if count == 1
            else f"{count} watched species with reads")
    names = tuple(str(s["name"]).strip()
                  for s in detected[:WATCHED_BANNER_NAMES])
    more = (f"(+{count - WATCHED_BANNER_NAMES} more)"
            if count > WATCHED_BANNER_NAMES else None)
    return WatchedBanner(headline=f"{head}: ", names=names, more=more,
                         footnote=WATCHED_BANNER_FOOTNOTE)


def _notes(frame: Optional[pd.DataFrame], sample: str,
           config: Mapping[str, Any]) -> Tuple[str, ...]:
    notes = []
    unreadable = unreadable_reports_of(frame)
    if unreadable:
        notes.append(unreadable_reports_clause(len(unreadable)))
    if sample != ALL_SAMPLES and is_negative_control(sample, dict(config)):
        notes.append(NEGATIVE_CONTROL_NOTE)
    return tuple(notes)


def _low_read_floor(config: Mapping[str, Any]) -> int:
    """The verdict's floor: ``min_reads_for_validation``, else its default."""
    return int(config.get("min_reads_for_validation") or DEFAULT_LOW_READ_FLOOR)


def _watched_count(watchlist, entries_snapshot, profile=None) -> int:
    """How many watchlist entries the page lists, without a report."""
    try:
        return len(get_all_watchlist_with_detection(
            None, list(watchlist or ()), entries_snapshot=entries_snapshot,
            profile=profile))
    except Exception as exc:  # the count must not hide the state's words
        logger.warning("Organisms: could not count the watchlist: %s", exc)
        return 0


def _base_view(sample: str, state: str, title: str, message: str, *,
               config: Mapping[str, Any], frame: Optional[pd.DataFrame],
               watched_total: int) -> OrganismsView:
    """A view without rows, with the page's words; ``ok`` fills it in."""
    return OrganismsView(
        sample=sample, state=state, title=title, message=message,
        total_reads=None, classification_rate=None,
        classification_rate_text="", organisms_found=0, rows=(), watched=(),
        watched_detected=0, watched_total=watched_total,
        watched_banner=None, not_detected_caveat=None,
        notes=_notes(frame, sample, config),
        rank_labels={c: rank_plain_label(c) for c in _RANK_LABEL_CODES},
        read_support_labels=dict(_READ_SUPPORT_WORDS),
        read_support_tooltip=READ_SUPPORT_TOOLTIP,
        validation_enabled=bool(config.get("blast_validation", False)))


def _state_view(sample: str, state: str, title: str, message: str, *,
                config: Mapping[str, Any], watchlist, entries_snapshot,
                frame: Optional[pd.DataFrame] = None,
                profile=None) -> OrganismsView:
    """A view without rows: every state but ``ok``."""
    return _base_view(
        sample, state, title, message, config=config, frame=frame,
        watched_total=_watched_count(watchlist, entries_snapshot, profile))


def _total_reads(frame: pd.DataFrame, sample: str,
                 aggregate_total_reads: Optional[int]) -> Tuple[int, float]:
    """Sequences analysed and the classification rate.

    The aggregate takes the caller's total when it has one (Dash passes the
    Dashboard's status cache, the API the held verdict's total, so the page
    and the Dashboard show one number).
    """
    classified, unclassified, rate = get_classification_stats(frame)
    total = classified + unclassified
    if sample == ALL_SAMPLES and aggregate_total_reads is not None:
        total = int(aggregate_total_reads)
    return int(total), float(rate)


def build_organisms_view(frame: Optional[pd.DataFrame], *, sample: str,
                         config: Mapping[str, Any],
                         watchlist: Sequence[Mapping[str, Any]],
                         entries_snapshot=None, profile=None,
                         validation=None,
                         has_output: bool = True,
                         aggregate_total_reads: Optional[int] = None,
                         ) -> OrganismsView:
    """The view of ``frame``, the report the load answered with.

    ``frame`` None means there is no results folder. An empty frame is
    ``no_output`` when ``has_output`` is false, else ``not_measured``; a
    frame with rows is ``ok`` whatever ``has_output`` says. ``validation`` is
    ``load_blast_validation_data``'s answer (None when it was not loaded).
    ``watchlist`` is Dash's legacy store list (empty for the API); the
    entries come from the loaded watchlist manager, or from
    ``entries_snapshot`` in a background worker. ``profile`` is the
    database's flags (``loaded_database_flags``), None for this process's
    loaded profile; a background worker is handed the main process's.
    """
    config = config or {}
    label = _sample_label(sample)
    common = dict(config=config, watchlist=watchlist,
                  entries_snapshot=entries_snapshot, profile=profile)
    if frame is None:
        return _state_view(label, "no_results", NO_DATA_TITLE,
                           NO_RESULTS_MESSAGE, **common)
    # The frame decides; has_output only words an empty one. has_output
    # trusts the manifest's failed_samples, which predicts output and after
    # a Continue describes the previous run, so a sample with rows is shown
    # whatever it says (marked rather than hidden).
    if frame.empty:
        if not has_output:
            return _state_view(label, "no_output", NO_DATA_TITLE,
                               NO_OUTPUT_MESSAGE, frame=frame, **common)
        return _state_view(label, "not_measured", NO_DATA_TITLE,
                           NOT_MEASURED_MESSAGE, frame=frame, **common)
    return _ok_view(frame, label, validation=validation,
                    aggregate_total_reads=aggregate_total_reads, **common)


def _ok_view(frame: pd.DataFrame, sample: str, *, config: Mapping[str, Any],
             watchlist, entries_snapshot, validation, profile,
             aggregate_total_reads: Optional[int]) -> OrganismsView:
    legacy = list(watchlist or ())
    entries = get_all_watchlist_with_detection(
        frame, legacy, entries_snapshot=entries_snapshot, profile=profile)
    validation_enabled = bool(config.get("blast_validation", False))
    watched = tuple(_watched_row(e, validation if validation_enabled else None)
                    for e in entries)
    detected = sum(1 for w in watched if w.detected)
    total, rate = _total_reads(frame, sample, aggregate_total_reads)
    caveat = None
    if len(watched) > detected:
        caveat = not_detected_caveat(total, len(watched) - detected,
                                     _low_read_floor(config))
    base = _base_view(sample, "ok", "", "", config=config, frame=frame,
                      watched_total=len(watched))
    return replace(
        base, total_reads=total, classification_rate=rate,
        classification_rate_text=f"{rate:.1f}%",
        organisms_found=int(count_organisms_found(frame)),
        # The rows the watched cards count are watched, and no other.
        rows=_organism_rows(frame, frozenset(
            w.counted_taxid for w in watched if w.counted_taxid is not None)),
        watched=watched, watched_detected=detected,
        watched_banner=_watched_banner(filter_detected_species(
            frame, legacy, entries_snapshot=entries_snapshot,
            profile=profile)),
        not_detected_caveat=caveat)


def _validation_watchlist(watchlist: Sequence[Mapping[str, Any]] = (),
                         entries_snapshot=None) -> List[Dict[str, Any]]:
    """The entries the validation lookup matches by, with ``db_taxid``.

    The active entries of the loaded watchlist manager, or of
    ``entries_snapshot`` when the manager is empty (a background worker),
    then any entry of Dash's legacy store list not among them; each as
    ``{taxid, name, db_taxid}``, the shape ``main_tab`` passed.
    """
    active = get_watchlist_manager().get_active_entries()
    if not active and entries_snapshot:
        active = _entries_from_snapshot(entries_snapshot)
    out = [{"taxid": e.taxid, "name": e.name,
            "db_taxid": getattr(e, "db_taxid", None)}
           for e in active.values() if e.taxid is not None and e.name]
    seen = {e["taxid"] for e in out}
    for e in watchlist or ():
        if e.get("taxid") is not None and e.get("name") \
                and e.get("taxid") not in seen:
            seen.add(e.get("taxid"))
            out.append({"taxid": e.get("taxid"), "name": e.get("name"),
                        "db_taxid": e.get("db_taxid")})
    return out


def _ensure_watchlist_loaded(config: Mapping[str, Any],
                             entries_snapshot) -> Optional[str]:
    """Load the manager from ``config`` when it was never loaded, as the
    verdict and Dash's ``sync_watchlist`` do in the app process.

    Never in a background worker: there the entries are the snapshot's, and
    the snapshot Store is None until the app process has hydrated it, when
    the callback used only Dash's legacy list (it never loaded the manager
    in a worker, and a load there would read the watchlist files in every
    spawned process).

    Returns None, or the reason the load raised (the exception's text, else
    its type name)."""
    if entries_snapshot is not None or not config or _in_worker_process():
        return None
    try:
        manager = get_watchlist_manager()
        if not manager._loaded:
            manager.load_config(dict(config))
    except Exception as exc:
        logger.warning("Organisms: the watchlist could not be loaded: %s", exc)
        return str(exc) or type(exc).__name__
    return None


def _with_watchlist_failure(view: OrganismsView,
                            reason: Optional[str]) -> OrganismsView:
    """``view`` with the failed load stated in its notes, or unchanged."""
    if reason is None:
        return view
    return replace(view, watchlist_failed=True,
                   notes=view.notes + (f"{WATCHLIST_LOAD_FAILED}: {reason}",))


def error_organisms_view(sample: Optional[str], message: str, *,
                         config: Optional[Mapping[str, Any]] = None,
                         watched_total: int = 0) -> OrganismsView:
    """The ``error`` state without a frame: for a caller that caught a
    failure of its own (the API route) and still owes the page its words."""
    return _base_view(_sample_label(sample), "error", ERROR_TITLE, message,
                      config=config or {}, frame=None,
                      watched_total=watched_total)


def gather_organisms(*, config: Mapping[str, Any], sample: Optional[str],
                     main_dir: Optional[str] = None,
                     watchlist: Sequence[Mapping[str, Any]] = (),
                     entries_snapshot=None, profile=None,
                     has_output: bool = True,
                     aggregate_total_reads: Optional[int] = None,
                     ) -> OrganismsView:
    """Load the report of ``sample`` (None or "All Samples": the aggregate)
    and its validation results, and build the view. Never raises: a failed
    load is the ``error`` state with the exception's text.

    ``main_dir``, when given, is the results folder (empty: there is none);
    otherwise it is resolved from ``config``. The API passes its snapshot's
    folder so that one response names and reads one folder.
    ``has_output`` and ``aggregate_total_reads`` come from the caller (the
    hub's sample list and verdict; Dash's sample Stores and status cache).
    ``profile`` is the database's flags; Dash's background worker passes
    the main process's (``main-results-due``), None reads this process's.
    Runs in the caller's thread
    and adds no cache of its own: the loaders' caches serve a repeat.
    """
    config = config or {}
    label = _sample_label(sample)
    common = dict(sample=label, config=config, watchlist=watchlist,
                  entries_snapshot=entries_snapshot, profile=profile)
    failure = _ensure_watchlist_loaded(config, entries_snapshot)
    return _with_watchlist_failure(
        _gather_loaded(config, main_dir, label, watchlist, entries_snapshot,
                       has_output, aggregate_total_reads, common), failure)


def _gather_loaded(config, main_dir, label, watchlist, entries_snapshot,
                   has_output, aggregate_total_reads, common) -> OrganismsView:
    """The part of ``gather_organisms`` that follows the watchlist load."""
    if main_dir is None:
        main_dir = resolve_outdir_for_fingerprint(config)
    if not main_dir or not os.path.isdir(main_dir):
        return build_organisms_view(None, **common)
    try:
        frame = load_kraken_data(main_dir, label)
        validation = None
        entries = _validation_watchlist(watchlist, entries_snapshot)
        if config.get("blast_validation", False) and entries and not frame.empty:
            validation = load_blast_validation_data(main_dir, entries, label)
        if frame.empty and not has_output:
            # The caller's lists may predate a report that is on disk but
            # was left unread this load: that is not "no output".
            has_output = sample_has_report_file(main_dir, label)
        return build_organisms_view(
            frame, validation=validation, has_output=has_output,
            aggregate_total_reads=aggregate_total_reads, **common)
    except Exception as exc:
        logger.error("Organisms: loading %s failed: %s", label, exc,
                     exc_info=True)
        return _state_view(label, "error", ERROR_TITLE,
                           str(exc) or type(exc).__name__,
                           config=config, watchlist=watchlist,
                           entries_snapshot=entries_snapshot,
                           profile=common.get("profile"))
