"""The Validation page: the shared view and the sequence-matching (BLAST) part.

Plain functions and dataclasses with no web-framework imports, because the
Dash app imports this module. ``gather_validation`` reads one selection's
validation results through the shared parser
(``get_validation_parser(main_dir).get_validation_results``; in the batch
view with ``batch_id``) and states what the sequence-matching sub-tab shows:
the rows with their status words, the two method summaries, the empty and
diagnostic states, the scope and criteria lines and the batch choice. It
opens no validation file itself.

Corrections of plan 3e, which Dash takes too: V1 (checks and species), V2
(status-word filters with Failed), V5 (a sample without results), V6 (no
run-wide summary), V7 (NCBI-taxid names only where taxids are NCBI's), V9
(batch memo reset). A value not measured is None and "--", never 0.
"""
from __future__ import annotations

import io
import logging
import os
import re
import threading
from collections import OrderedDict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, Mapping, Optional, Sequence, Tuple

from nanometa_live.app.tabs.validation_status_helpers import (
    build_validation_status_payload,
    empty_state_view,
)
from nanometa_live.app.utils.outdir_resolution import resolve_outdir_for_fingerprint
from nanometa_live.core.parsers.blast_validation_parser import (
    ValidationParser,
    get_validation_parser,
)
from nanometa_live.core.taxonomy import taxid_mapping
from nanometa_live.core.taxonomy.database_profile import (
    loaded_database_flags,
    mapping_collection_signature,
    profile_flags,
)
from nanometa_live.core.utils import loader_utils
from nanometa_live.core.watchlist.watchlist_manager import get_watchlist_manager
from nanometa_live.viewmodels.validation_texts import (
    NOT_MEASURED,
    ReadGroup,
    detail_text as _detail_text,
    read_groups,
    sample_without_results_text,
)

logger = logging.getLogger(__name__)

ALL_SAMPLES = "All Samples"
STATE_OK = "ok"
STATE_DIAGNOSTIC = "diagnostic"
STATE_ERROR = "error"
VIEW_MODES: Tuple[str, ...] = ("cumulative", "batch")
ERROR_PREFIX = "The validation results could not be read: "

#: The identity floor of the status rule (Confirmed needs a mean identity of
#: at least this); the match-quality chart draws it as its reference line.
REFERENCE_IDENTITY = float(ValidationParser.MIN_IDENTITY_THRESHOLD)
#: The label of the match-quality chart's reference line, in Dash's words
#: (dash: app/tabs/validation_tab.py, ``annotation_text``).
REFERENCE_LABEL = f"{REFERENCE_IDENTITY:.0f}% minimum for confidence"

#: Card words by status (dash: app/layouts/validation_layout.py
#: create_validation_result_card): (badge, explanation).
STATUS_WORDS: Mapping[str, Tuple[str, str]] = {
    "confirmed": ("Confirmed", "Strong match to reference genome"),
    "partial": ("Partial", "Some evidence, may need more data"),
    "low": ("Low Confidence", "Weak match - treat with caution"),
    "no_data": ("No Data", "Confirmation not yet available"),
    "failed": ("Failed", "Check did not complete"),
}

#: V2: the card status filter, labelled with the status words, with Failed.
STATUS_FILTERS: Tuple[Tuple[str, str], ...] = (
    ("All", "all"), ("Confirmed", "confirmed"), ("Partial", "partial"),
    ("Low Confidence", "low"), ("No Data", "no_data"), ("Failed", "failed"))

#: The card sort choices (dash: app/layouts/validation_layout.py).
SORT_OPTIONS: Tuple[Tuple[str, str], ...] = (
    ("Validation %", "percent_validated"), ("Read Count", "validated_reads"),
    ("Identity %", "percent_identity_mean"), ("Species Name", "species"))

BLAST_NOT_RUN_TITLE = "BLAST Not Run"
BLAST_NOT_RUN_MESSAGE = (
    "BLAST validation was not run for this analysis — the validation method is "
    "set to 'minimap2'. The Genome Coverage tab shows the minimap2 results. To add "
    "BLAST read-level confirmation, set the validation method to 'both' (or "
    "'blast') in the Configuration tab and re-run.")
NO_BLAST_TITLE = "No BLAST Results"
NO_BLAST_MESSAGE = "No BLAST read validation results found for the current sample."
SAMPLE_WITHOUT_RESULTS_TITLE = "No Validation Results"
NO_IDENTITY_TEXT = "No identity data available"
EXAMINED_NO_IDENTITY_TEXT = (
    "Reads were examined but no BLAST match reached a positive identity — see "
    "the result cards below for per-species status.")
NO_CONFIG_DIAGNOSIS = ("no_config", "secondary", "No Configuration",
                       "No configuration loaded.", "")


#: The chart's empty sentence when every BLAST check failed (none examined).
ALL_FAILED_TEXT = "Every BLAST check failed; see the result cards below."
#: V10: the explanation of a check whose validated reads have no recorded
#: total (the parser's UNCERTAIN, shown as Low Confidence).
UNRECORDED_TOTAL_EXPLANATION = (
    "The number of reads examined was not recorded, so the share validated is unknown.")


# --------------------------------------------------------------------------- #
# The dataclasses
# --------------------------------------------------------------------------- #

@dataclass(frozen=True)
class ValidationRow:
    """One result of the parser, as the page states it.

    ``key`` is ``"{sample_id}|{taxid}|{method_class}"``, unique in the view.
    ``method_class`` is the parser's: ``minimap2`` for a minimap2 result,
    ``blast`` for a BLAST or a "both" result (the BLAST sub-tab shows the
    ``blast`` class). A value not measured is None with the text "--".
    ``identity_below_reference`` is whether the mean identity is below
    ``REFERENCE_IDENTITY`` (None when the identity was not measured): the
    match-quality chart draws such a bar as a caution (ruling T7-a).
    ``store`` is the result as Dash's Store held it (``_slim_result_dict``),
    read by the coverage and consensus callbacks; not sent by the API.
    """
    key: str
    sample_id: str
    taxid: int
    species: str
    method: str
    method_class: str
    status: str
    status_rank: int
    badge: str
    explanation: str
    total_reads: Optional[int]
    validated_reads: int
    reads_text: str
    percent_validated: Optional[float]
    percent_validated_text: str
    identity_mean: Optional[float]
    identity_min: Optional[float]
    identity_max: Optional[float]
    identity_text: str
    identity_range_text: str
    identity_below_reference: Optional[bool]
    alignment_length_mean: Optional[float]
    read_alignment: Optional[float]
    read_alignment_text: str
    avg_mapq: Optional[float]
    reference_accession: str
    reference_length: Optional[int]
    genome_breadth: Optional[float]
    coverage_concentrated: bool
    detail_text: str
    errors: Tuple[str, ...]
    store: Mapping[str, Any] = field(compare=False, repr=False)


@dataclass(frozen=True)
class MethodSummary:
    """The summary of one method class, from the view's rows (V1, V6).

    ``checks`` counts (sample, organism) pairs, ``species`` the organisms
    (distinct taxids) among them; the status counts are per row."""
    confirmed: int
    partial: int
    low: int
    no_data: int
    failed: int
    checks: int
    species: int
    reads_validated: int
    reads_total: int
    checks_without_total: int
    reads_text: str
    failed_text: Optional[str]
    checks_text: str


@dataclass(frozen=True)
class Diagnosis:
    """Why there are no results (``compute_validation_status`` and
    ``empty_state_view``, verbatim)."""
    code: str
    severity: str
    title: str
    headline: str
    detail: str


@dataclass(frozen=True)
class BatchState:
    """The cumulative or single-batch choice. ``options`` are (label, id),
    at most ``BATCH_DROPDOWN_CAP``, newest first; ``mode`` and ``batch``
    are what was applied."""
    available: bool
    mode: str
    batch: Optional[str]
    options: Tuple[Tuple[str, str], ...]
    overflow_text: Optional[str]


NO_BATCHES = BatchState(available=False, mode="cumulative", batch=None, options=(),
                        overflow_text=None)


@dataclass(frozen=True)
class ValidationView:
    """The Validation page of one selection.

    ``state``: ok | diagnostic | error, with ``message`` (empty when ok).
    ``blast_state``: results | not_run | none | sample_without_results, with
    ``blast_title`` and ``blast_message`` when there are no BLAST rows.
    ``rows`` are in the parser's order (the chart's order); ``sort_rows``
    gives the cards' and the table's. ``identity_chart_empty_text`` says why
    the match-quality chart has no bar, None when it has one;
    ``reference_label`` names the chart's line at ``reference_identity``,
    ``identity_below_reference_text`` how many results are below it (None
    when none is); ``read_groups`` are the per-read selector's sections.
    ``chart_keys`` are the keys of the BLAST results the chart draws, in
    the chart's order, and ``chart_remainder_text`` says how many it leaves
    to the table (None when it draws every measured result; ruling T9-b)."""
    state: str
    message: str
    sample: str
    scope_text: str
    criteria_text: str
    batch: BatchState
    diagnosis: Optional[Diagnosis]
    blast_state: str
    blast_message: Optional[str]
    blast_title: Optional[str]
    rows: Tuple[ValidationRow, ...]
    blast: MethodSummary
    minimap2: MethodSummary
    status_filters: Tuple[Tuple[str, str], ...]
    sort_options: Tuple[Tuple[str, str], ...]
    reference_identity: float
    identity_chart_empty_text: Optional[str] = None
    read_groups: Tuple[ReadGroup, ...] = ()
    reference_label: str = REFERENCE_LABEL
    identity_below_reference_text: Optional[str] = None
    chart_keys: Tuple[str, ...] = ()
    chart_remainder_text: Optional[str] = None


# --------------------------------------------------------------------------- #
# Batches (moved from app/tabs/validation_tab_helpers.py; V9)
# --------------------------------------------------------------------------- #

#: Most recent batch ids offered in the drill-down choice. A cap on a
#: navigation list, stated with a "latest N of M" notice, never hidden state.
BATCH_DROPDOWN_CAP = 100
_BATCH_MEMO_MAX = 16
_BATCH_FILE = re.compile(
    r"_taxid\d+_(?P<batch>.+?)\.(?:paf|blast\.tsv|minimap2_stats\.json|blast_stats\.json)$")

#: Batch ids per results folder on the mtimes of the two batch folders:
#: per-batch files are write-once, so the set only changes when a file is
#: added, which moves its folder's mtime. Cleared by both reset paths.
_batch_ids_memo: "OrderedDict[str, tuple]" = OrderedDict()
_batch_lock = threading.Lock()


def _dir_mtime(path: Path) -> int:
    try:
        return path.stat().st_mtime_ns
    except OSError:
        return -1


def enumerate_batch_ids(main_dir: Optional[str]) -> Tuple[str, ...]:
    """Batch ids with preserved per-batch validation outputs, newest first.

    Scans ``validation/minimap2/batch`` and ``validation/blast/batch`` for
    ``<sample>_taxid<tid>_<batch_id>.<ext>`` and returns the distinct ids:
    numeric ids in descending numeric order, others in descending lexical
    order. Empty without per-batch data (a batch-mode run).
    """
    if not main_dir:
        return ()
    dirs = [Path(main_dir) / "validation" / tool / "batch" for tool in ("minimap2", "blast")]
    state = tuple(_dir_mtime(p) for p in dirs)
    key = str(main_dir)
    with _batch_lock:
        hit = _batch_ids_memo.get(key)
        if hit is not None and hit[0] == state:
            _batch_ids_memo.move_to_end(key)
            return hit[1]
    ids = set()
    for folder in dirs:
        if not folder.is_dir():
            continue
        for f in folder.iterdir():
            m = _BATCH_FILE.search(f.name)
            if m:
                ids.add(m.group("batch"))
    # nanometanf numbers a sample's batches 0, 1, 2, ... as they arrive.
    if ids and all(b.isdigit() for b in ids):
        ordered = tuple(sorted(ids, key=int, reverse=True))
    else:
        ordered = tuple(sorted(ids, reverse=True))
    with _batch_lock:
        _batch_ids_memo[key] = (state, ordered)
        _batch_ids_memo.move_to_end(key)
        while len(_batch_ids_memo) > _BATCH_MEMO_MAX:
            _batch_ids_memo.popitem(last=False)
    return ordered


def batch_label(batch_id: str) -> str:
    """"Batch N" for a numeric id, the id itself otherwise (dash:
    app/tabs/validation_tab_helpers.py _batch_selector_state)."""
    return f"Batch {batch_id}" if batch_id.isdigit() else batch_id


def batch_state(batch_ids: Sequence[str], view_mode: str,
                batch: Optional[str]) -> BatchState:
    """The applied choice: the single-batch view only when per-batch files
    exist, its batch the one asked for when listed, else the newest."""
    if not batch_ids:
        return NO_BATCHES
    shown = tuple(batch_ids[:BATCH_DROPDOWN_CAP])
    overflow = (f"...showing latest {len(shown)} of {len(batch_ids)} batches"
                if len(batch_ids) > len(shown) else None)
    options = tuple((batch_label(b), b) for b in shown)
    if view_mode != "batch":
        return BatchState(True, "cumulative", None, options, overflow)
    return BatchState(True, "batch", batch if batch in shown else shown[0], options, overflow)


def normalise_validation_query(raw: Any) -> Tuple[str, Optional[str]]:
    """(view mode, batch id text) from query parameters; never raises.

    An unknown or repeated ``view`` is "cumulative"; a ``batch`` that is not
    one text is None. Whether the batch is listed is decided by
    ``gather_validation`` (an unlisted one is the newest)."""
    if not isinstance(raw, Mapping):
        return "cumulative", None
    view = raw.get("view")
    view = view if isinstance(view, str) and view in VIEW_MODES else "cumulative"
    batch = raw.get("batch")
    batch = batch.strip() if isinstance(batch, str) and batch.strip() else None
    return view, batch


# --------------------------------------------------------------------------- #
# Rows and summaries
# --------------------------------------------------------------------------- #

def _measured(value: Any) -> Optional[float]:
    """A positive number, else None (the parser writes 0.0 for "absent")."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number > 0 else None


def _name_map(trust_raw: bool) -> Dict[int, str]:
    """{taxid: entry name} of the watchlist: each entry's database taxid,
    and its NCBI taxid only where the database's taxids are NCBI's (V7)."""
    by_db, by_ncbi = {}, {}
    for entry in get_watchlist_manager().get_all_entries().values():
        name = getattr(entry, "name", None)
        if not name:
            continue
        db = getattr(entry, "db_taxid", None)
        if db not in (None, "", 0):
            by_db.setdefault(int(db), name)
        if trust_raw and getattr(entry, "taxid", None) not in (None, "", 0):
            by_ncbi.setdefault(int(entry.taxid), name)
    return {**by_ncbi, **by_db}


def _row(d: Mapping[str, Any], names: Mapping[int, str], key: str) -> ValidationRow:
    from nanometa_live.app.tabs.validation_tab_helpers import status_rank
    method = str(d.get("validation_method", "blast") or "blast")
    taxid = int(d.get("taxid", 0) or 0)
    status = d.get("status", "no_data")
    status = status if status in STATUS_WORDS else "no_data"
    badge, explanation = STATUS_WORDS[status]
    mean = _measured(d.get("percent_identity_mean"))
    hi = _measured(d.get("percent_identity_max"))
    lo = float(d.get("percent_identity_min", 0.0) or 0.0) if hi is not None else None
    breadth = _measured(d.get("coverage_breadth"))
    validated = int(d.get("validated_reads", 0) or 0)
    total: Optional[int] = int(d.get("total_reads", 0) or 0)
    pct: Optional[float] = float(d.get("percent_validated", 0.0) or 0.0)
    if total == 0 and validated > 0:
        # V10: reads were validated against a total that was not recorded
        # (a TSV without its statistics file): not measured, never "of 0".
        total, pct = None, None
        if status == "low":
            explanation = UNRECORDED_TOTAL_EXPLANATION
    length = int(d.get("reference_length", 0) or 0)
    return ValidationRow(
        key=key, sample_id=str(d.get("sample_id", "")), taxid=taxid,
        species=d.get("species") or names.get(taxid) or f"taxid {taxid}",
        method=method, method_class="minimap2" if method == "minimap2" else "blast",
        status=status, status_rank=status_rank(status), badge=badge,
        explanation=explanation, total_reads=total, validated_reads=validated,
        reads_text=f"{validated:,} of {NOT_MEASURED if total is None else f'{total:,}'}",
        percent_validated=pct,
        percent_validated_text=NOT_MEASURED if pct is None else f"{pct:.1f}%",
        identity_mean=mean, identity_min=lo, identity_max=hi,
        identity_text=NOT_MEASURED if mean is None else f"{mean:.1f}%",
        identity_range_text="" if hi is None else f"{lo:.1f}-{hi:.1f}",
        identity_below_reference=None if mean is None else mean < REFERENCE_IDENTITY,
        alignment_length_mean=_measured(d.get("alignment_length_mean")),
        read_alignment=breadth,
        read_alignment_text=NOT_MEASURED if breadth is None else f"{breadth * 100:.1f}%",
        avg_mapq=(float(d.get("avg_mapq", 0.0) or 0.0)
                  if method in ("minimap2", "both") else None),
        reference_accession=str(d.get("reference_accession", "") or ""),
        reference_length=length if length > 0 else None,
        genome_breadth=d.get("genome_breadth"),
        coverage_concentrated=bool(d.get("coverage_concentrated", False)),
        detail_text=_detail_text(d), errors=tuple(d.get("errors") or ()),
        store=d,
    )


def _rows(dicts: Sequence[Mapping[str, Any]], names: Mapping[int, str]):
    rows, seen = [], {}
    for d in dicts:
        method = d.get("validation_method", "blast")
        base = (f"{d.get('sample_id', '')}|{d.get('taxid', 0)}|"
                f"{'minimap2' if method == 'minimap2' else 'blast'}")
        n = seen.get(base, 0) + 1
        seen[base] = n
        rows.append(_row(d, names, base if n == 1 else f"{base}#{n}"))
    return tuple(rows)


def _reads_text(rows: Sequence[ValidationRow]) -> str:
    """The summary's reads line. V10: checks whose total was not recorded
    are stated apart, never summed as a total of 0."""
    recorded = [r for r in rows if r.total_reads is not None]
    validated = sum(r.validated_reads for r in recorded)
    total = sum(r.total_reads for r in recorded)
    unrecorded = len(rows) - len(recorded)
    shown = (f"{validated:,} of {total:,} reads validated "
             f"({validated / total * 100:.1f}%)" if total > 0 else None)
    if not unrecorded:
        return shown or "Reads validated: -- (no validation data)"
    more = sum(r.validated_reads for r in rows if r.total_reads is None)
    checks = f"{unrecorded} check{'s' if unrecorded != 1 else ''}"
    if shown is None:
        return (f"{validated + more:,} reads validated; the total examined was not "
                f"recorded for {checks}.")
    return (f"{shown}; {more:,} more reads validated in {checks} whose total "
            "examined was not recorded.")


def method_summary(rows: Sequence[ValidationRow]) -> MethodSummary:
    """The counts and words of a summary card over ``rows`` (V1, V10)."""
    counts = {s: 0 for s in STATUS_WORDS}
    for r in rows:
        counts[r.status] += 1
    validated = sum(r.validated_reads for r in rows)
    total = sum(r.total_reads for r in rows if r.total_reads is not None)
    failed = counts["failed"]
    checks = len({(r.sample_id, r.taxid) for r in rows})
    species = len({r.taxid for r in rows})
    return MethodSummary(
        confirmed=counts["confirmed"], partial=counts["partial"], low=counts["low"],
        no_data=counts["no_data"], failed=failed, checks=checks, species=species,
        reads_validated=validated, reads_total=total,
        checks_without_total=sum(1 for r in rows if r.total_reads is None),
        reads_text=_reads_text(rows),
        failed_text=(f"{failed} validation{'s' if failed != 1 else ''} failed "
                     "(the check itself did not complete); see the run log."
                     if failed else None),
        checks_text=f"Checks: {checks} (sample and organism pairs); species: {species}",
    )


def sort_rows(rows: Sequence[ValidationRow], sort_key: str = "percent_validated"):
    """The cards' order (dash: sort_results_validated_first): status first
    (Confirmed to Failed), then the species name ascending or the chosen
    number descending (a number not measured counts as 0)."""
    if sort_key == "species":
        return sorted(rows, key=lambda r: (r.status_rank, r.species))
    attr = {"percent_validated": "percent_validated", "validated_reads": "validated_reads",
            "percent_identity_mean": "identity_mean"}.get(sort_key, "percent_validated")
    return sorted(rows, key=lambda r: (r.status_rank, -(getattr(r, attr) or 0.0)))


def identity_below_reference_text(rows: Sequence[ValidationRow]) -> Optional[str]:
    """How many of ``rows`` have a mean identity below the chart's line, in
    words, so that the caution colour of their bars is not the only signal;
    None when none is."""
    n = sum(1 for r in rows if r.identity_below_reference)
    if n == 0:
        return None
    if n == 1:
        return f"1 result has a mean identity below the {REFERENCE_LABEL}."
    return f"{n} results have a mean identity below the {REFERENCE_LABEL}."


#: The most bars the match-quality chart draws (ruling T9-b of plan 3e): a
#: bar per result made the chart 27,488 elements at 129 organisms by 24
#: samples; the table lists every result.
CHART_CAP = 100


def chart_selection(rows: Sequence[ValidationRow]) -> Tuple[Tuple[str, ...], Optional[str]]:
    """(keys of the results the chart draws, the sentence on the rest).

    Every result whose mean identity was measured, in the results' order,
    up to ``CHART_CAP``; past it the ``CHART_CAP`` with the lowest mean
    identity (the ones that call for caution), ties by status rank and then
    key, still in the results' order, with a sentence that says how many of
    how many are drawn. None when every measured result is drawn."""
    measured = [r for r in rows if r.identity_mean is not None]
    if len(measured) <= CHART_CAP:
        return tuple(r.key for r in measured), None
    lowest = sorted(measured, key=lambda r: (r.identity_mean, r.status_rank, r.key))[:CHART_CAP]
    chosen = {r.key for r in lowest}
    return (tuple(r.key for r in measured if r.key in chosen),
            f"Showing the {CHART_CAP} results with the lowest mean identity of "
            f"{len(measured):,}; the table lists all.")


def _chart_empty_text(blast: Sequence[ValidationRow]) -> Optional[str]:
    """Why the match-quality chart has no bar, None when it has one. A
    failed check examined nothing, so when every check failed the chart
    does not say that reads were examined."""
    if any(r.identity_mean is not None for r in blast):
        return None
    if all(r.status == "failed" for r in blast):
        return ALL_FAILED_TEXT
    return EXAMINED_NO_IDENTITY_TEXT


def _blast_part(rows, all_count: int, label: str, config, in_batch: bool = False):
    """(blast_state, title, message, chart empty text)."""
    blast = [r for r in rows if r.method_class == "blast"]
    if not rows:
        return ("sample_without_results", SAMPLE_WITHOUT_RESULTS_TITLE,
                sample_without_results_text(label, all_count, in_batch), NO_IDENTITY_TEXT)
    if blast:
        return "results", None, None, _chart_empty_text(blast)
    if str(config.get("validation_method", "") or "").lower() == "minimap2":
        return "not_run", BLAST_NOT_RUN_TITLE, BLAST_NOT_RUN_MESSAGE, NO_IDENTITY_TEXT
    return "none", NO_BLAST_TITLE, NO_BLAST_MESSAGE, NO_IDENTITY_TEXT


# --------------------------------------------------------------------------- #
# The view
# --------------------------------------------------------------------------- #

_EMPTY_SUMMARY = method_summary(())


def _texts(label: str, config: Mapping[str, Any]) -> Tuple[str, str]:
    from nanometa_live.app.tabs.validation_tab_helpers import (
        _format_criteria_text, _format_scope_text)
    return _format_scope_text(label), _format_criteria_text(config)


def _base(label, config, batch: BatchState, texts=None) -> Dict[str, Any]:
    scope, criteria = texts or _texts(label, config)
    return dict(sample=label, scope_text=scope, criteria_text=criteria, batch=batch,
                blast=_EMPTY_SUMMARY, minimap2=_EMPTY_SUMMARY,
                status_filters=STATUS_FILTERS, sort_options=SORT_OPTIONS,
                reference_identity=REFERENCE_IDENTITY)


def _error(message: str, base) -> ValidationView:
    return ValidationView(STATE_ERROR, message, diagnosis=None, blast_state="none",
                          blast_message=None, blast_title=None, rows=(), **base)


def _diagnostic(code, severity, title, headline, detail, base) -> ValidationView:
    diagnosis = Diagnosis(code, severity, title, headline, detail)
    return ValidationView(STATE_DIAGNOSTIC, f"{headline} {detail}".strip(),
                          diagnosis=diagnosis, blast_state="none", blast_message=None,
                          blast_title=None, rows=(), **base)


def _diagnosis_view(config, results_dir_ok, backend_status, base) -> ValidationView:
    status = build_validation_status_payload(config, results_dir_ok, backend_status,
                                             has_results=False, results_count=0)
    title, _icon = empty_state_view(status, status["message"])
    return _diagnostic(status["code"], status["severity"], title, status["headline"],
                       status["detail"], base)


def _build_view(main_dir: str, label: str, config: Mapping[str, Any], backend_status,
                batch: BatchState, trust_raw: bool) -> Tuple[ValidationView, bool]:
    """(the view of ``label``, uncached; whether the memo may keep it).

    Kept only in the ok state: a diagnosis reads the genome manager's BLAST
    databases and the watchlist, neither of which moves the epoch, and an
    error is retried."""
    from nanometa_live.app.tabs.validation_tab_helpers import _slim_result_dict
    base = _base(label, config, batch)
    try:
        batch_id = batch.batch if batch.mode == "batch" else None
        results = get_validation_parser(main_dir).get_validation_results(batch_id=batch_id)
        if not results:
            return _diagnosis_view(config, True, backend_status, base), False
        dicts = [_slim_result_dict(r.to_dict()) for r in results]
        chosen = dicts if label == ALL_SAMPLES else [
            d for d in dicts if d.get("sample_id") == label]
        rows = _rows(chosen, _name_map(trust_raw))
        blast_state, title, message, chart_text = _blast_part(
            rows, len(dicts) - len(chosen), label, config, batch_id is not None)
        base.update(blast=method_summary([r for r in rows if r.method_class == "blast"]),
                    minimap2=method_summary([r for r in rows
                                             if r.method in ("minimap2", "both")]))
        blast_rows = [r for r in rows if r.method_class == "blast"]
        chart_keys, chart_remainder = chart_selection(blast_rows)
        return ValidationView(STATE_OK, "", diagnosis=None, blast_state=blast_state,
                              blast_message=message, blast_title=title, rows=rows,
                              identity_chart_empty_text=chart_text,
                              read_groups=read_groups(rows),
                              identity_below_reference_text=identity_below_reference_text(
                                  blast_rows),
                              chart_keys=chart_keys, chart_remainder_text=chart_remainder,
                              **base), True
    except Exception as exc:  # the error state, never an exception
        message = ERROR_PREFIX + (str(exc) or type(exc).__name__)
        _log_once(message, exc)
        return _error(message, base), False


#: Messages already logged: each is logged once at WARNING.
_logged_messages: "OrderedDict[str, None]" = OrderedDict()
_LOGGED_MAX = 64
_VIEW_MEMO_MAX = 16
_view_memo: "OrderedDict[tuple, ValidationView]" = OrderedDict()
#: Locks of the builds in flight, by key; an entry lives as long as its build.
_view_computing: Dict[tuple, threading.Lock] = {}
#: A memoised view's serialised form, by (memo key, caller's tag), held with
#: the view object it was built from, as long as ``_view_memo`` holds it.
_payload_memo: "OrderedDict[tuple, Tuple[ValidationView, bytes]]" = OrderedDict()
_view_lock = threading.Lock()


def _log_once(message: str, exc: Optional[BaseException] = None) -> None:
    """WARNING once per distinct message; the traceback at DEBUG."""
    logger.debug("Validation: %s", message, exc_info=exc)
    with _view_lock:
        if message in _logged_messages:
            return
        _logged_messages[message] = None
        while len(_logged_messages) > _LOGGED_MAX:
            _logged_messages.popitem(last=False)
    logger.warning("Validation: %s", message)


def _memoised(key: tuple, args: tuple) -> ValidationView:
    with _view_lock:
        cached = _view_memo.get(key)
        if cached is not None:
            _view_memo.move_to_end(key)
            return cached
        key_lock = _view_computing.setdefault(key, threading.Lock())
    with key_lock:
        try:
            with _view_lock:
                cached = _view_memo.get(key)
            if cached is not None:
                return cached
            view, keep = _build_view(*args)
            if keep:
                with _view_lock:
                    # An earlier epoch of this folder is never asked for again.
                    folder, epoch = key[0], key[1]
                    for old in [k for k in _view_memo if k[0] == folder and k[1] < epoch]:
                        del _view_memo[old]
                    _view_memo[key] = view
                    while len(_view_memo) > _VIEW_MEMO_MAX:
                        _view_memo.popitem(last=False)
            return view
        finally:
            with _view_lock:
                if _view_computing.get(key) is key_lock:
                    del _view_computing[key]


#: The configuration keys the view reads (the memo's key).
_CONFIG_KEYS = ("blast_validation", "validation_method", "minimap2_min_mapq",
                "processing_mode", "visualization_only")


def _sample_label(sample: Optional[str]) -> str:
    return ALL_SAMPLES if sample in (None, "", ALL_SAMPLES) else str(sample)


def _blast_enabled(config: Mapping[str, Any]) -> bool:
    from nanometa_live.core.config.config_loader import default_config
    return bool(config.get("blast_validation", default_config()["blast_validation"]))


def gather_validation(*, config: Optional[Mapping[str, Any]], backend_status,
                      sample: Optional[str], main_dir: Optional[str],
                      view_mode: str = "cumulative", batch: Optional[str] = None,
                      profile=None) -> ValidationView:
    """The Validation view of ``sample`` (None or "All Samples": every sample).

    ``main_dir`` None resolves the results folder from ``config``; the API
    passes its snapshot's folder. ``view_mode`` and ``batch`` are applied as
    ``batch_state`` decides. ``profile`` is the database flags
    (``loaded_database_flags``); None reads this process's. Runs in the
    caller's thread and never raises.

    Built once per (results folder realpath, loader freshness epoch, sample,
    applied batch choice, the configuration keys the view reads, the
    backend's ``running``, the watchlist's signature, the taxid mappings'
    signature, the database flags) in ``_view_memo``: at most 16 views,
    least recently used evicted first; a new epoch's view drops the views
    of earlier epochs of the same folder; epoch 0 bypasses it. Only an ok
    view is kept. Each key has its own lock. Treat the view as read-only.
    """
    config = dict(config or {})
    label = _sample_label(sample)
    batch_choice = NO_BATCHES
    try:
        if main_dir is None:
            main_dir = resolve_outdir_for_fingerprint(config) if config else None
        results_dir_ok = bool(main_dir and os.path.isdir(main_dir))
        if results_dir_ok:
            mode = view_mode if view_mode in VIEW_MODES else "cumulative"
            batch_choice = batch_state(enumerate_batch_ids(main_dir), mode, batch)
        base = _base(label, config, batch_choice)
        if not config:
            return _diagnostic(*NO_CONFIG_DIAGNOSIS, base)
        # V11: in visualization-only mode the folder decides, not the
        # setting, which describes the next run.
        enabled = bool(config.get("visualization_only")) or _blast_enabled(config)
        if not enabled or not results_dir_ok:
            return _diagnosis_view(config, results_dir_ok, backend_status, base)
        flags = dict(profile) if profile is not None else loaded_database_flags()
        trust_raw = profile_flags(flags)[0]
        args = (main_dir, label, config, backend_status, batch_choice, trust_raw)
        epoch = loader_utils._freshness_epoch
        if epoch == 0:
            return _build_view(*args)[0]
        manager = get_watchlist_manager()
        key = (os.path.realpath(main_dir), epoch, label, batch_choice,
               tuple(repr(config.get(k)) for k in _CONFIG_KEYS),
               bool((backend_status or {}).get("running")),
               manager.watchlist_signature(manager.get_all_entries()),
               mapping_collection_signature(taxid_mapping.get_mapping_collection()),
               tuple(sorted(flags.items())))
        return _memoised(key, args)
    except Exception as exc:  # the error state, never an exception
        message = ERROR_PREFIX + (str(exc) or type(exc).__name__)
        _log_once(message, exc)
        texts = ("", "")
        try:
            texts = _texts(label, config)
        except Exception:  # noqa: BLE001 - the error view must still be built
            pass
        return _error(message, _base(label, config, batch_choice, texts))


def memoised_payload(view: ValidationView, tag: Any,
                     build: Callable[[], bytes]) -> bytes:
    """``build()``, kept beside ``view`` while the memo holds it.

    The caller's serialised form (the API's response bytes, ``tag`` naming
    what else they hold) is built once per memoised view; a view the memo
    does not hold is built each time. Kept bytes are served only for the
    view object they were built from; entries of dropped views go on the
    next insert."""
    with _view_lock:
        key = next((k for k, v in _view_memo.items() if v is view), None)
        if key is not None:
            hit = _payload_memo.get((key, tag))
            if hit is not None and hit[0] is view:
                _payload_memo.move_to_end((key, tag))
                return hit[1]
    data = build()
    if key is None:
        return data
    with _view_lock:
        if _view_memo.get(key) is view:
            for old in [k for k, (held, _data) in _payload_memo.items()
                        if _view_memo.get(k[0]) is not held]:
                del _payload_memo[old]
            _payload_memo[(key, tag)] = (view, data)
            while len(_payload_memo) > _VIEW_MEMO_MAX:
                _payload_memo.popitem(last=False)
    return data


def validation_csv(view: ValidationView) -> str:
    """The BLAST-class rows as Dash's Export Report wrote them: the Store's
    fields as columns in first-appearance order, Read Alignment
    (``coverage_breadth``) as a percentage. A view without BLAST rows states
    its state and message instead."""
    import csv
    import pandas as pd
    blast = [dict(r.store) for r in view.rows if r.method_class == "blast"]
    if view.state != STATE_OK or not blast:
        message = view.message or view.blast_message or ""
        if view.diagnosis is not None:
            message = f"{view.diagnosis.title}: {view.message}"
        buffer = io.StringIO()
        writer = csv.writer(buffer, lineterminator="\n")
        writer.writerow(("state", "message"))
        writer.writerow((view.state if view.state != STATE_OK else view.blast_state, message))
        return buffer.getvalue()
    df = pd.DataFrame(blast)
    if "coverage_breadth" in df.columns:
        df["coverage_breadth"] = (df["coverage_breadth"] * 100).round(1)
    return df.to_csv(index=False)


def clear_validation_memo() -> None:
    """Forget every built view and the batch-id lists (run boundaries,
    perf cold cells)."""
    with _view_lock:
        _view_memo.clear()
        _payload_memo.clear()
        _logged_messages.clear()
    with _batch_lock:
        _batch_ids_memo.clear()
