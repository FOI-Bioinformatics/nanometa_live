"""The Validation page's Genome Coverage section: summary, cards, selector.

Plain functions and dataclasses with no web-framework imports, because the
Dash app imports this module. ``gather_coverage_section`` reads one
selection's Validation view (``validation.gather_validation``, memoised;
no second parser read) and states what the Genome Coverage sub-tab shows
above its plots: the summary of the coverage-class results, one card per
check, the per-sample selector and why there is nothing to show.
``coverage_section`` does the same for a view already in hand (the Dash
Store's view, an API route's).

Corrections of plan 3f, which Dash takes too: V13 (a "both" check counted
once, by its minimap2 record; ``validation_texts.coverage_rows``), V14 (a
coverage card shows Mapping Confidence and the measured genome breadth),
V15 (cards ordered by status, then the measured genome breadth, then the
per-read query coverage), V18 (the CSV written from the rows). A value not
measured is None and "--", never 0.
"""
from __future__ import annotations

import logging
from collections import OrderedDict
from dataclasses import dataclass
from typing import Any, List, Mapping, Optional, Sequence, Tuple

from nanometa_live.app.tabs.validation_status_helpers import empty_state_view
from nanometa_live.viewmodels.validation import (
    ERROR_PREFIX,
    STATE_ERROR,
    STATE_OK,
    Diagnosis,
    MethodSummary,
    ValidationRow,
    ValidationView,
    _log_once,
    gather_validation,
    method_summary,
)
from nanometa_live.viewmodels.validation_export import (
    coverage_csv_values,
    rows_csv,
    state_csv,
)
from nanometa_live.viewmodels.validation_coverage_statements import GENOME_COVERED
from nanometa_live.viewmodels.validation_texts import NOT_MEASURED, ReadGroup, coverage_rows

logger = logging.getLogger(__name__)

#: The section's states besides the Validation view's diagnosis
#: (dash: app/tabs/validation_tab.py update_coverage_empty_state).
COVERAGE_NOT_RUN_TITLE = "Coverage Not Run"
#: With the method set to blast and no result in the selection.
COVERAGE_NOT_RUN_MESSAGE = (
    "minimap2 coverage validation was not run for this analysis — the validation "
    "method is set to 'blast'. The BLAST tab shows the read-level results. To add "
    "genome coverage, set the validation method to 'both' (or 'minimap2') in the "
    "Configuration tab and re-run.")
#: With the method set to blast beside other results.
COVERAGE_NOT_RUN_BESIDE_RESULTS = (
    "minimap2 coverage validation was not run — the validation method is set to "
    "'blast'. Set it to 'both' (or 'minimap2') to add genome coverage.")
NONE_CONFIRMED_TITLE = "No Coverage Confirmed"
NONE_CONFIRMED_MESSAGE = (
    "minimap2 ran but confirmed no coverage for the detected organisms. Other "
    "validation results are shown on the BLAST tab.")
#: The coverage tab's title where the diagnosis speaks for BLAST.
NO_COVERAGE_DATA_TITLE = "No Coverage Data"
_BLAST_TITLE = "No Validation Results"

#: V14: the coverage metric of a card (dash: app/tabs/validation_coverage_render.py
#: coverage_card, which draws it through validation_layout.result_card_frame).
MAPPING_CONFIDENCE_LABEL = "Mapping Confidence"
MAPPING_CONFIDENCE_HINT = "30+ reliable"


@dataclass(frozen=True)
class CoverageCard:
    """One check of the coverage tab (one per (sample, taxid), V13).

    ``key`` is the Validation row's key (``"{sample}|{taxid}|{class}"``).
    ``metric_*`` is Mapping Confidence (V14); ``genome_breadth_label`` names
    the measured genome breadth in the coverage statistics' words; ``genome_breadth`` is the
    share of the reference covered (0 to 1, None when not measured, with
    two decimals in its text for concentrated coverage as Dash's statistics
    write it). ``percent_validated`` is the share of the reads validated,
    which the card shows beside ``reads_text``."""
    key: str
    sample_id: str
    taxid: int
    species: str
    method: str
    status: str
    status_rank: int
    badge: str
    explanation: str
    reads_text: str
    percent_validated: Optional[float]
    percent_validated_text: str
    identity_text: str
    metric_label: str
    metric_text: str
    metric_hint: str
    genome_breadth_label: str
    genome_breadth: Optional[float]
    genome_breadth_text: str
    detail_text: str


@dataclass(frozen=True)
class CoverageSection:
    """The Genome Coverage section of one selection.

    ``state``: ok | diagnostic | error, the Validation view's (``diagnosis``
    is its diagnosis); ``message`` is the sentence of a selection without
    any result (the diagnosis, the error, or V5's sentence for a sample
    without results), else "". ``coverage_state``: results | not_run |
    none_confirmed | sample_without_results, or none for a diagnostic or an
    error view outside the not_run case; ``coverage_title`` and
    ``coverage_message`` say why there is no card (None with cards).
    ``summary`` counts each check once (V13). ``cards`` are in V15's order.
    ``selector`` are the selector's sample sections and ``entries`` its
    entries, (card key, sample, label), each sample's in status order; the
    labels are the names of the Validation view (V7)."""
    state: str
    message: str
    diagnosis: Optional[Diagnosis]
    coverage_state: str
    coverage_title: Optional[str]
    coverage_message: Optional[str]
    summary: MethodSummary
    cards: Tuple[CoverageCard, ...]
    selector: Tuple[ReadGroup, ...]
    entries: Tuple[Tuple[str, str, str], ...]


_EMPTY_SUMMARY = method_summary(())


def _breadth_text(row: ValidationRow) -> str:
    if row.genome_breadth is None:
        return NOT_MEASURED
    digits = 2 if row.coverage_concentrated else 1
    return f"{row.genome_breadth * 100:.{digits}f}%"


def _card(row: ValidationRow) -> CoverageCard:
    mapq = row.avg_mapq
    return CoverageCard(
        key=row.key, sample_id=row.sample_id, taxid=row.taxid, species=row.species,
        method=row.method, status=row.status, status_rank=row.status_rank,
        badge=row.badge, explanation=row.explanation, reads_text=row.reads_text,
        percent_validated=row.percent_validated,
        percent_validated_text=row.percent_validated_text, identity_text=row.identity_text,
        metric_label=MAPPING_CONFIDENCE_LABEL,
        metric_text=NOT_MEASURED if mapq is None else f"{mapq:.0f} / 60",
        metric_hint=MAPPING_CONFIDENCE_HINT, genome_breadth_label=GENOME_COVERED,
        genome_breadth=row.genome_breadth,
        genome_breadth_text=_breadth_text(row), detail_text=row.detail_text)


def _order(row: ValidationRow):
    """V15: status, then the measured genome breadth (descending, not
    measured last), then the per-read query coverage (likewise)."""
    breadth, query = row.genome_breadth, row.read_alignment
    return (row.status_rank, breadth is None, -(breadth or 0.0), query is None,
            -(query or 0.0))


def coverage_cards(rows: Sequence[ValidationRow]) -> Tuple[CoverageCard, ...]:
    """The cards of ``rows``' coverage-class results, one per check (V13),
    in V15's order (a stable sort)."""
    return tuple(_card(r) for r in sorted(coverage_rows(rows), key=_order))


def _entry_label(row: ValidationRow) -> str:
    """"{species} (taxid N)", or "taxid N" for a result the view could not
    name (dash: app/tabs/validation_coverage_render.py selector)."""
    if row.species == f"taxid {row.taxid}":
        return row.species
    return f"{row.species} (taxid {row.taxid})"


def coverage_selector(rows: Sequence[ValidationRow]):
    """(sample sections, entries) of the selector over ``rows``' checks:
    samples in the order their checks appear, each sample's entries in
    status order (a stable sort)."""
    per_sample: "OrderedDict[str, List[ValidationRow]]" = OrderedDict()
    for r in coverage_rows(rows):
        per_sample.setdefault(r.sample_id, []).append(r)
    groups, entries = [], []
    for sample, checks in per_sample.items():
        label = f"{sample} ({len(checks)} species)"
        groups.append(ReadGroup(sample, len(checks), f"-- {label} --", label))
        entries += [(r.key, sample, _entry_label(r))
                    for r in sorted(checks, key=lambda r: r.status_rank)]
    return tuple(groups), tuple(entries)


def _section(view: ValidationView, coverage_state: str, title: Optional[str],
             message: Optional[str], rows: Sequence[ValidationRow] = (),
             summary: MethodSummary = _EMPTY_SUMMARY) -> CoverageSection:
    if view.state != STATE_OK:
        sentence = view.message
    else:
        sentence = "" if view.rows else (view.blast_message or "")
    cards = coverage_cards(rows) if rows else ()
    selector, entries = coverage_selector(rows) if rows else ((), ())
    return CoverageSection(
        state=view.state, message=sentence, diagnosis=view.diagnosis,
        coverage_state=coverage_state, coverage_title=title, coverage_message=message,
        summary=summary, cards=cards, selector=selector, entries=entries)


def _diagnosis_title(view: ValidationView) -> str:
    """The diagnosis's title in coverage terms (dash: "No Coverage Data"
    where the BLAST tab says "No Validation Results")."""
    if view.diagnosis is not None:
        title = view.diagnosis.title
    else:
        title = empty_state_view({}, view.message)[0]
    return NO_COVERAGE_DATA_TITLE if title == _BLAST_TITLE else title


def coverage_section(view: ValidationView,
                     config: Optional[Mapping[str, Any]]) -> CoverageSection:
    """The coverage section of ``view`` under ``config`` (its
    ``validation_method`` decides "Coverage Not Run"). Raises on a malformed
    view; ``gather_coverage_section`` turns that into the error state."""
    method = str((config or {}).get("validation_method", "") or "").lower()
    if view.state != STATE_OK or not view.rows:
        if method == "blast":
            return _section(view, "not_run", COVERAGE_NOT_RUN_TITLE,
                            COVERAGE_NOT_RUN_MESSAGE)
        if view.state != STATE_OK:
            return _section(view, "none", _diagnosis_title(view), view.message)
        return _section(view, "sample_without_results", NO_COVERAGE_DATA_TITLE,
                        view.blast_message)
    rows = coverage_rows(view.rows)
    if not rows:
        if method == "blast":
            return _section(view, "not_run", COVERAGE_NOT_RUN_TITLE,
                            COVERAGE_NOT_RUN_BESIDE_RESULTS)
        return _section(view, "none_confirmed", NONE_CONFIRMED_TITLE, NONE_CONFIRMED_MESSAGE)
    return _section(view, "results", None, None, rows, view.minimap2)


def error_section(message: str) -> CoverageSection:
    """The error state with ``message`` (a failed build, or a section the
    response model refused)."""
    return CoverageSection(
        state=STATE_ERROR, message=message, diagnosis=None, coverage_state="none",
        coverage_title=NO_COVERAGE_DATA_TITLE, coverage_message=message,
        summary=_EMPTY_SUMMARY, cards=(), selector=(), entries=())


def gather_coverage_section(*, config: Optional[Mapping[str, Any]], backend_status,
                            sample: Optional[str], main_dir: Optional[str],
                            view_mode: str = "cumulative", batch: Optional[str] = None,
                            profile=None) -> CoverageSection:
    """The coverage section of ``sample`` (None or "All Samples": every
    sample), over ``gather_validation`` with the same arguments (its memo
    and its error handling). Runs in the caller's thread and never raises."""
    try:
        view = gather_validation(config=config, backend_status=backend_status,
                                 sample=sample, main_dir=main_dir, view_mode=view_mode,
                                 batch=batch, profile=profile)
        return coverage_section(view, config)
    except Exception as exc:  # the error state, never an exception
        message = ERROR_PREFIX + type(exc).__name__ + "."
        _log_once(message, exc)
        return error_section(message)


def coverage_csv(section: CoverageSection, view: ValidationView) -> str:
    """V18: the rows of ``section``'s cards in ``view``'s order, written as
    the sequence-matching export is (``validation_export.rows_csv``): a value
    not measured is an empty cell, never 0 (a MAPQ the result did not carry
    included), the read alignment a percentage, the species the screen's
    name. A section without cards states its state
    and message instead."""
    keys = {c.key for c in section.cards}
    rows = [r for r in view.rows if r.key in keys]
    if section.state != STATE_OK or not rows:
        if section.state != STATE_OK:
            title = (section.diagnosis.title if section.diagnosis is not None
                     else section.coverage_title)
            return state_csv(section.state, f"{title}: {section.message}")
        return state_csv(section.coverage_state,
                         f"{section.coverage_title}: {section.coverage_message}")
    return rows_csv(rows, coverage_csv_values)
