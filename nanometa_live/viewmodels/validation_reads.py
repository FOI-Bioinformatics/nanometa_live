"""The per-read BLAST view of one Validation result.

Plain functions and dataclasses with no web-framework imports, because the
Dash app imports this module. ``gather_reads`` states what the per-read
detail of a BLAST-class result shows: three histograms over every read,
binned here (30 bins, as Dash's ``nbinsx=30``; plan 3e ruling 2), the
confidence call, the reference subjects and one page of 50 reads in Dash's
order, best hit per read by bitscore (ruling 3). ``reads_tsv`` is the export:
every read's best hit, not only the rows of the table (correction V4).

The file is the TSV ``blast_tsv_path`` names, the one Dash's detail panel
reads; it is the only validation file a view opens itself. Its parse is kept
per file version in ``_parse_memo`` (see ``gather_reads``).

Correction V3: the confidence call weighs the result's reference coverage
(the PAF-derived ``genome_breadth`` and ``coverage_concentrated``) when it
was measured, and leaves the component out with a stated reason when it was
not. It never uses per-read query coverage, and the amplicon exemption comes
from the measured coverage, not from the QC read-length heuristic.
"""
from __future__ import annotations

import csv
import io
import logging
import math
import os
import sys
import threading
from collections import OrderedDict
from dataclasses import dataclass
from typing import Any, Dict, Mapping, Optional, Sequence, Tuple

import numpy as np

from nanometa_live.core.parsers.blast_confidence import classification_confidence
from nanometa_live.core.parsers.blast_validation_parser import (
    blast_tsv_path,
    parse_blast_per_read,
)
from nanometa_live.viewmodels.validation import ValidationRow

logger = logging.getLogger(__name__)

STATE_OK = "ok"
STATE_NO_READS = "no_reads"
STATE_ERROR = "error"
PAGE_SIZE = 50
#: The rows Dash's table holds (``parse_blast_per_read``'s default cut).
TABLE_MAX_ROWS = 5000
HISTOGRAM_BINS = 30
#: dash: app/tabs/validation_tab.py update_blast_detail
NO_READS_MESSAGE = "No per-read BLAST data on disk for this organism."
ERROR_PREFIX = "The per-read BLAST file could not be read: "
UNPARSED_REASON = "it holds no BLAST rows that could be parsed."
#: The columns of the table and the export, in Dash's order.
COLUMNS: Tuple[str, ...] = ("qseqid", "sseqid", "pident", "length", "bitscore",
                            "evalue", "qcovs")
#: (distribution, title, x-axis label); dash: app/components/blast_detail_plots.py
HISTOGRAMS: Tuple[Tuple[str, str, str], ...] = (
    ("pident", "Per-read identity", "Identity (%)"),
    ("length", "Per-read alignment length", "Alignment length (bp)"),
    ("bitscore", "Per-read bitscore", "Bitscore"),
)


def sampled_note(returned_rows: int, total_reads: int) -> str:
    """Dash's note under a table that holds only the top reads."""
    return (f"Showing the top {returned_rows:,} reads by bitscore "
            f"of {total_reads:,} total (plots use all reads).")


# --------------------------------------------------------------------------- #
# The dataclasses
# --------------------------------------------------------------------------- #

@dataclass(frozen=True)
class Histogram:
    """Reads per bin over every read: ``len(edges) == len(counts) + 1``.
    30 equal-width bins over the values' range; one bin of width 1 around a
    single distinct value; empty without reads."""
    title: str
    x_label: str
    edges: Tuple[float, ...]
    counts: Tuple[int, ...]


@dataclass(frozen=True)
class ReadsPage:
    """``rows[offset:offset + limit]`` of the table. ``total`` is the number
    of rows available for paging (at most ``TABLE_MAX_ROWS``)."""
    offset: int
    limit: int
    total: int
    rows: Tuple[Mapping[str, Any], ...]


@dataclass(frozen=True)
class ReadsView:
    """The per-read detail of one result. ``state`` is ``ok``, ``no_reads``
    (no file, or an empty one) or ``error`` (``message`` says why).
    ``total_reads`` is the number of reads (best hit per read), which the
    histograms and the confidence cover; ``page.total`` is what the table
    holds. The confidence fields are empty unless ``ok``. Treat as read-only:
    the rows are shared with the memo."""
    state: str
    message: str
    key: str
    species: str
    total_reads: int
    confidence_level: str
    confidence_score: float
    confidence_reasons: Tuple[str, ...]
    histograms: Tuple[Histogram, Histogram, Histogram]
    top_subjects: Tuple[Mapping[str, Any], ...]
    page: ReadsPage
    sampled_note: Optional[str]


@dataclass(frozen=True)
class _Parsed:
    """What the view keeps of one parse: the table's rows, not the
    per-read distributions (they are binned at parse time)."""
    total_reads: int
    records: Tuple[Mapping[str, Any], ...]
    top_subjects: Tuple[Mapping[str, Any], ...]
    subject_agreement: float
    mean_identity: Optional[float]
    histograms: Tuple[Histogram, Histogram, Histogram]


# --------------------------------------------------------------------------- #
# Parsing
# --------------------------------------------------------------------------- #

def _finite(value: Any) -> Optional[float]:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _histogram(values: Sequence[Any], title: str, x_label: str) -> Histogram:
    finite = [v for v in (_finite(x) for x in values) if v is not None]
    if not finite:
        return Histogram(title, x_label, (), ())
    low, high = min(finite), max(finite)
    if low == high:
        return Histogram(title, x_label, (low - 0.5, high + 0.5), (len(finite),))
    counts, edges = np.histogram(finite, bins=HISTOGRAM_BINS)
    return Histogram(title, x_label, tuple(float(e) for e in edges),
                     tuple(int(c) for c in counts))


def _record(rec: Mapping[str, Any]) -> Dict[str, Any]:
    """One table row with JSON-plain values (a value not read is None)."""
    length = _finite(rec.get("length"))
    return {"qseqid": str(rec.get("qseqid")), "sseqid": str(rec.get("sseqid")),
            "pident": _finite(rec.get("pident")),
            "length": None if length is None else int(length),
            "bitscore": _finite(rec.get("bitscore")),
            "evalue": _finite(rec.get("evalue")),
            "qcovs": _finite(rec.get("qcovs"))}


def _compact(parsed: Mapping[str, Any]) -> _Parsed:
    dist = parsed["distributions"]
    identities = [v for v in (_finite(x) for x in dist["pident"]) if v is not None]
    return _Parsed(
        total_reads=int(parsed["total_reads"]),
        records=tuple(_record(r) for r in parsed["records"]),
        top_subjects=tuple(dict(s) for s in parsed["top_subjects"]),
        subject_agreement=float(parsed.get("subject_agreement") or 0.0),
        mean_identity=sum(identities) / len(identities) if identities else None,
        histograms=tuple(_histogram(dist[name], title, x_label)
                         for name, title, x_label in HISTOGRAMS),
    )


class _State(Exception):
    """A file that gives no reads: ``no_reads`` or ``error``, with its message."""

    def __init__(self, state: str, message: str):
        super().__init__(message)
        self.state, self.message = state, message


def _unreadable(exc: OSError) -> _State:
    # strerror, not str(exc): the message must not carry the server's path.
    return _State(STATE_ERROR, ERROR_PREFIX + (exc.strerror or type(exc).__name__) + ".")


def _file_key(path) -> tuple:
    """(realpath, mtime_ns, size, inode); raises ``_State`` for a file that
    is absent or empty."""
    try:
        st = os.stat(path)
    except FileNotFoundError:
        raise _State(STATE_NO_READS, NO_READS_MESSAGE) from None
    except OSError as exc:
        raise _unreadable(exc) from None
    if st.st_size == 0:
        raise _State(STATE_NO_READS, NO_READS_MESSAGE)
    return (os.path.realpath(path), st.st_mtime_ns, st.st_size, st.st_ino)


def _check_readable(path) -> None:
    """Open the file before the parser does: the parser turns a refused open
    into an empty result, which would read as a file without reads."""
    try:
        with open(path, "rb") as fh:
            fh.read(1)
    except FileNotFoundError:
        raise _State(STATE_NO_READS, NO_READS_MESSAGE) from None
    except OSError as exc:
        raise _unreadable(exc) from None


def _parse(path, row: ValidationRow, max_rows: int) -> Mapping[str, Any]:
    _check_readable(path)
    parsed = parse_blast_per_read(path, row.sample_id, row.taxid, max_rows=max_rows)
    if not parsed.get("records"):
        if not os.path.exists(path):
            raise _State(STATE_NO_READS, NO_READS_MESSAGE)
        raise _State(STATE_ERROR, ERROR_PREFIX + UNPARSED_REASON)
    return parsed


# --------------------------------------------------------------------------- #
# The memo
# --------------------------------------------------------------------------- #

_PARSE_MEMO_MAX = 8
#: Parses kept, by (realpath, mtime_ns, size, inode); least recently used first out.
_parse_memo: "OrderedDict[tuple, _Parsed]" = OrderedDict()
#: Locks of the parses in flight, by key; an entry lives as long as its parse.
_parse_computing: Dict[tuple, threading.Lock] = {}
_parse_lock = threading.Lock()
#: Messages already logged: each is logged once at WARNING.
_logged_messages: "OrderedDict[str, None]" = OrderedDict()
_LOGGED_MAX = 64


def _log_once(message: str, exc: Optional[BaseException] = None) -> None:
    """WARNING once per distinct message; the traceback at DEBUG."""
    logger.debug("Per-read BLAST: %s", message, exc_info=exc)
    with _parse_lock:
        if message in _logged_messages:
            return
        _logged_messages[message] = None
        while len(_logged_messages) > _LOGGED_MAX:
            _logged_messages.popitem(last=False)
    logger.warning("Per-read BLAST: %s", message)


def _parsed(path, row: ValidationRow) -> _Parsed:
    key = _file_key(path)
    with _parse_lock:
        cached = _parse_memo.get(key)
        if cached is not None:
            _parse_memo.move_to_end(key)
            return cached
        key_lock = _parse_computing.setdefault(key, threading.Lock())
    with key_lock:
        try:
            with _parse_lock:
                cached = _parse_memo.get(key)
            if cached is not None:
                return cached
            compact = _compact(_parse(path, row, TABLE_MAX_ROWS))
            try:
                unchanged = _file_key(path) == key
            except _State:
                unchanged = False
            if unchanged:  # a file rewritten during the parse is not kept
                with _parse_lock:
                    # An earlier version of this file is never asked for again.
                    for old in [k for k in _parse_memo if k[0] == key[0]]:
                        del _parse_memo[old]
                    _parse_memo[key] = compact
                    while len(_parse_memo) > _PARSE_MEMO_MAX:
                        _parse_memo.popitem(last=False)
            return compact
        finally:
            with _parse_lock:
                if _parse_computing.get(key) is key_lock:
                    del _parse_computing[key]


def clear_reads_memo() -> None:
    """Forget every kept parse (run boundaries, perf cold cells)."""
    with _parse_lock:
        _parse_memo.clear()
        _logged_messages.clear()


# --------------------------------------------------------------------------- #
# The view
# --------------------------------------------------------------------------- #

def _offset(value: Any) -> int:
    try:
        return max(0, int(value))
    except (TypeError, ValueError, OverflowError):
        return 0


def _confidence(row: ValidationRow, parsed: _Parsed) -> Dict[str, Any]:
    """V3: the row's identity (else the reads' mean, as Dash), the read
    count, the subject agreement and the measured reference coverage."""
    identity = row.identity_mean or parsed.mean_identity or 0.0
    breadth = _finite(row.genome_breadth)
    return classification_confidence(
        mean_identity=float(identity),
        coverage_breadth=breadth or 0.0,
        subject_agreement=parsed.subject_agreement,
        n_reads=parsed.total_reads,
        is_concentrated=breadth is not None and bool(row.coverage_concentrated),
        breadth_measured=breadth is not None,
    )


def _empty_view(row: ValidationRow, state: str, message: str, offset: int) -> ReadsView:
    return ReadsView(
        state=state, message=message, key=row.key, species=row.species, total_reads=0,
        confidence_level="", confidence_score=0.0, confidence_reasons=(),
        histograms=tuple(Histogram(title, x_label, (), ()) for _n, title, x_label in HISTOGRAMS),
        top_subjects=(), page=ReadsPage(offset, PAGE_SIZE, 0, ()), sampled_note=None)


def gather_reads(*, row: ValidationRow, main_dir: str, offset: int = 0) -> ReadsView:
    """The per-read detail of ``row`` (a BLAST-class result) under ``main_dir``,
    with the page of 50 rows from ``offset`` (a negative or unreadable offset
    is 0; one past the table gives an empty page). Never raises.

    The parse (``parse_blast_per_read``, the table cut at 5,000 rows by
    bitscore, Dash's) is kept in ``_parse_memo`` per file version: (realpath,
    mtime_ns, size, inode), at most 8 files, least recently used out first,
    one lock per key, a newer version of a file dropping the older. A file
    rewritten during its parse, an absent or empty file (``no_reads``) and
    one that cannot be opened or parsed (``error``) are not kept. The
    confidence call is made per request (it depends on the row)."""
    offset = _offset(offset)
    try:
        if not main_dir:
            return _empty_view(row, STATE_NO_READS, NO_READS_MESSAGE, offset)
        parsed = _parsed(blast_tsv_path(main_dir, row.sample_id, row.taxid), row)
    except _State as state:
        if state.state == STATE_ERROR:
            _log_once(state.message)
        return _empty_view(row, state.state, state.message, offset)
    except Exception as exc:  # the error state, never an exception
        message = ERROR_PREFIX + (str(exc) or type(exc).__name__)
        _log_once(message, exc)
        return _empty_view(row, STATE_ERROR, message, offset)
    confidence = _confidence(row, parsed)
    returned = len(parsed.records)
    return ReadsView(
        state=STATE_OK, message="", key=row.key, species=row.species,
        total_reads=parsed.total_reads,
        confidence_level=str(confidence["level"]),
        confidence_score=float(confidence["score"]),
        confidence_reasons=tuple(confidence["reasons"]),
        histograms=parsed.histograms, top_subjects=parsed.top_subjects,
        page=ReadsPage(offset, PAGE_SIZE, returned,
                       parsed.records[offset:offset + PAGE_SIZE]),
        sampled_note=(sampled_note(returned, parsed.total_reads)
                      if parsed.total_reads > returned else None),
    )


def _state_tsv(state: str, message: str) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer, delimiter="\t", lineterminator="\n")
    writer.writerow(("state", "message"))
    writer.writerow((state, message))
    return buffer.getvalue()


def reads_tsv(*, row: ValidationRow, main_dir: str) -> str:
    """Every read's best hit, by bitscore, as tab-separated text with a header
    (``COLUMNS``; identity, bitscore and query coverage to one decimal, as
    Dash's export) (V4: Dash's export held only the 5,000 rows of the table).
    A file without reads gives a ``state``/``message`` table saying why.
    Parsed on each call, not kept. Never raises."""
    import pandas as pd
    try:
        if not main_dir:
            return _state_tsv(STATE_NO_READS, NO_READS_MESSAGE)
        path = blast_tsv_path(main_dir, row.sample_id, row.taxid)
        _file_key(path)
        parsed = _parse(path, row, sys.maxsize)
        frame = pd.DataFrame(parsed["records"], columns=list(COLUMNS))
        return frame.to_csv(sep="\t", index=False, lineterminator="\n")
    except _State as state:
        if state.state == STATE_ERROR:
            _log_once(state.message)
        return _state_tsv(state.state, state.message)
    except Exception as exc:
        message = ERROR_PREFIX + (str(exc) or type(exc).__name__)
        _log_once(message, exc)
        return _state_tsv(STATE_ERROR, message)
