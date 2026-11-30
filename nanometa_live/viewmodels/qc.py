"""The Quality Control page's view of one sample, or of all samples.

``gather_qc`` loads the measurements of a selection once
(``viewmodels/qc_inputs.load_qc_inputs``) and builds what the page states
about it: the stage strip, the guidance banner, the two quality cards
(``viewmodels/qc_cards.py``) and the ten technical statistic lines. The
Dash tab renders this view and the HTTP API serialises it, so the two
cannot state different numbers. The view has no memo: chopper's counts
and the batch snapshots sit outside the folders the loaders' freshness
epoch watches, and their own loaders keep a request cheap.

Each part keeps the fallback chain of the Dash callback it replaces
(``update_stage_strip``, ``update_qc_action_guidance`` and
``update_qc_stats`` in ``app/tabs/qc_tab.py``), with these corrections:

- C2: the count of reads before filtering is fastp's or chopper's; the
  batch snapshots' ``estimated_total_reads`` is never shown as one.
- C3: a count that was not measured shows ``NO_VALUE_TEXT``, never 0 or
  0%. The strip's quality-filtered slot follows the same rule.
- C4: files awaiting processing are the backend's inbox count (sample
  folders included) less the files processed, clamped at 0; not measured
  unless both counts are.
- C8: the strip carries ``data_changed_at``, the time the results last
  changed, and no render time.
- C10: ``qc_csv`` writes the view's own numbers.
- C11: ``after_filtering_heading`` names the source the cards were read
  from; Dash names SeqKit whatever fed them.
- C12: the strip's share removed is stated against the filter's own kept
  count (fastp's after-filtering total, chopper's kept count), never the
  Kraken2 total, which counts another set of reads.
- C14: the strip's first subtitle names the filter whose count it shows;
  without a filter count, the configured ``qc_tool``. Dash names Chopper
  whatever ran.
"""
import csv
import io
import logging
import os
from dataclasses import dataclass
from typing import Any, Iterator, Mapping, Optional, Tuple

from nanometa_live.app.tabs.qc_tab_helpers import (
    _is_amplicon_mode,
    qc_guidance_issues,
)
from nanometa_live.app.utils.outdir_resolution import resolve_outdir_for_fingerprint
from nanometa_live.core.utils.classification_loaders import sample_has_report_file
from nanometa_live.viewmodels.dashboard import NO_VALUE_TEXT
from nanometa_live.viewmodels.organisms import ALL_SAMPLES, NO_OUTPUT_MESSAGE
from nanometa_live.viewmodels.qc_cards import (
    LEVEL_FAIR,
    LEVEL_GOOD,
    LEVEL_NOT_MEASURED,
    LEVEL_POOR,
    SOURCE_FASTP,
    SOURCE_SEQKIT,
    Banded,
    BaseQualityView,
    ReadStatisticsView,
    base_quality_view,
    read_statistics_view,
)
from nanometa_live.viewmodels.qc_inputs import _UNSET, QcInputs, load_qc_inputs

logger = logging.getLogger(__name__)

NO_DATA_TITLE = "No Quality Data"
NO_RESULTS_MESSAGE = ("Select a sample or start an analysis to view quality "
                      "metrics")
NOT_MEASURED_MESSAGE = "No quality output could be read for this sample yet."
ERROR_TITLE = "Quality data could not be read"
#: ``QcView.state`` of a failed load (``error_qc_view``).
STATE_ERROR = "error"

#: The stage strip's words, as Dash showed them before plan 3c Task 10
#: (``app/tabs/qc_render.render_stage_strip`` renders them now).
RAW_READS = "RAW READS"
READS_PROCESSED = "READS PROCESSED"
QUALITY_FILTERED = "QUALITY-FILTERED"
CLASSIFIED = "CLASSIFIED"
PRE_FILTER_NOT_RECORDED = "Pre-filter count not recorded by this QC tool"
AWAITING_QC_OUTPUT = "Awaiting QC output"
FILTERED_SUBTITLE = "(entered classification)"
CLASSIFIED_SUBTITLE = "(Kraken2)"
NO_DELTA = "N/A"
TOOL_FASTP, TOOL_CHOPPER, TOOL_FILTLONG = "FASTP", "Chopper", "Filtlong"
#: The configured ``qc_tool`` as the strip names it (C14), and the tool
#: assumed when none is configured (``config_loader.default_config``).
QC_TOOL_LABELS = {"fastp": TOOL_FASTP, "chopper": TOOL_CHOPPER,
                  "filtlong": TOOL_FILTLONG}
DEFAULT_QC_TOOL = "chopper"

#: The classification rate's bands on the strip, (poor below, fair below)
#: by amplicon mode: short reads classify at lower rates.
CLASSIFICATION_BANDS: Mapping[bool, Tuple[float, float]] = {
    False: (50.0, 80.0), True: (25.0, 50.0)}
CLASSIFICATION_LABELS = {LEVEL_GOOD: "Good", LEVEL_FAIR: "Fair",
                         LEVEL_POOR: "Poor", LEVEL_NOT_MEASURED: "Not measured"}

#: The guidance banner's words, as ``update_qc_action_guidance`` shows them.
TONE_NONE, TONE_GOOD, TONE_REVIEW, TONE_ACTION = (
    "none", "good", "review", "action")
GOOD_LEAD = "Data quality looks good. "
GOOD_BODY = "Proceed to the Organisms or Validation tabs to review findings."
ACTION_LEAD = "Action needed: "
REVIEW_LEAD = "Review recommended: "

#: The ten technical lines: (Dash output id, label), in Dash's order.
STAT_LINES: Tuple[Tuple[str, str], ...] = (
    ("qc-reads-pre-filtering", "Raw reads (before filtering)"),
    ("qc-reads-passed", "Reads that passed filtering"),
    ("qc-reads-removed", "Total reads removed"),
    ("qc-low-quality", "Too low quality"),
    ("qc-too-short", "Too short"),
    # fastp's too_many_N_reads; Dash labelled it "Too low complexity"
    # (correction, final review of plan 3c). The Dash id is kept.
    ("qc-low-complexity", "Too many N bases"),
    ("qc-classified-reads", "Classified reads"),
    ("qc-unclassified-reads", "Unclassified reads"),
    ("qc-processed-files", "Files processed"),
    ("qc-waiting-files", "Files awaiting processing"),
)
_LABELS = dict(STAT_LINES)
RAW_NOT_RECORDED = "not recorded (the read filter reports no input count)"
NOT_RECORDED = "not recorded"
REASON_NOT_RECORDED = "not recorded by the read filter"
#: Why a pass rate and a removal are not stated when the filter's kept
#: count exceeds its input count (QC-71, final review of plan 3c).
COUNTS_DISAGREE = "more reads passed than were counted before filtering"
PASS_RATE_NOT_RECORDED = f"pass rate not recorded: {COUNTS_DISAGREE}"
REMOVED_NOT_RECORDED = f"not recorded ({COUNTS_DISAGREE})"

#: What the "After filtering" heading names for each card source (C11).
AFTER_FILTERING_SOURCES = {SOURCE_FASTP: "fastp",
                           SOURCE_SEQKIT: "SeqKit · chopped.fastq.gz"}


@dataclass(frozen=True)
class StageSlot:
    """One slot of the stage strip. ``count`` is None when not measured,
    and ``count_text`` is then ``NO_VALUE_TEXT``."""
    heading: str
    count: Optional[int]
    count_text: str
    note: Optional[str]
    subtitle: str


@dataclass(frozen=True)
class StageStrip:
    """Raw reads, quality-filtered reads and classified reads.

    ``filter_delta_text`` is the share removed by the filter ("20.0%
    removed"), or "N/A". ``data_changed_at`` is when the results last
    changed (seconds since the epoch), None when the caller has no time.
    """
    raw: StageSlot
    filtered: StageSlot
    classified: StageSlot
    filter_delta_text: str
    classification_rate: Banded
    data_changed_at: Optional[float]


@dataclass(frozen=True)
class Guidance:
    """The guidance banner. ``tone`` is ``none`` (no banner), ``good``,
    ``review`` or ``action``; ``lead`` and ``body`` are Dash's texts and
    ``items`` the issues listed under the lead."""
    tone: str
    lead: Optional[str]
    items: Tuple[str, ...]
    body: Optional[str]


@dataclass(frozen=True)
class StatLine:
    """One technical line. ``key`` is the Dash output id; ``value`` the
    count the line states, None when it states none."""
    key: str
    text: str
    value: Optional[int]


@dataclass(frozen=True)
class QcView:
    """The QC page of one sample, or of all samples together.

    ``state`` is ``ok``, ``no_results`` (no results folder), ``no_output``
    (the sample produced nothing), ``not_measured`` (nothing could be read
    yet) or ``error`` (the load raised); outside ``ok``, ``title`` and
    ``message`` say why. ``stage`` is None without a results folder or after
    a failed load (Dash: "Waiting for data..."); a card is None in its empty
    state. ``after_filtering_heading`` is the source part of the "After
    filtering" heading, e.g. "(fastp)", None when no card has data.
    """
    sample: str
    state: str
    title: str
    message: str
    amplicon_mode: bool
    stage: Optional[StageStrip]
    guidance: Guidance
    base_quality: Optional[BaseQualityView]
    read_statistics: Optional[ReadStatisticsView]
    after_filtering_heading: Optional[str]
    technical: Tuple[StatLine, ...]


NO_GUIDANCE = Guidance(tone=TONE_NONE, lead=None, items=(), body=None)


def _int(value: Any) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def _sample_label(sample: Optional[str]) -> str:
    return ALL_SAMPLES if sample is None or sample == ALL_SAMPLES else str(sample)


def _kraken_total(inputs: QcInputs) -> Optional[int]:
    if inputs.classified is None or inputs.unclassified is None:
        return None
    return inputs.classified + inputs.unclassified


def _seqkit_reads(inputs: QcInputs) -> Optional[int]:
    """SeqKit's read count, None without SeqKit rows that carry one."""
    if inputs.seqkit is None or inputs.seqkit.get("total_reads") is None:
        return None
    return int(inputs.seqkit["total_reads"])


# --------------------------------------------------------------------------- #
# stage strip
# --------------------------------------------------------------------------- #

def _count_text(count: Optional[int]) -> str:
    return NO_VALUE_TEXT if count is None else f"{count:,}"


def qc_tool_label(qc_tool: Optional[str]) -> str:
    """The configured QC tool as the strip names it; the default tool when
    none is configured, the configured text for a tool without a label."""
    text = str(qc_tool or "").strip() or DEFAULT_QC_TOOL
    return QC_TOOL_LABELS.get(text.lower(), text)


def _filter_input(inputs: QcInputs, qc_tool: Optional[str]
                  ) -> Tuple[Optional[int], Optional[int], str]:
    """(reads before the filter, reads it kept, tool) for the strip.

    fastp's before-count first, else chopper's pair. The kept count is the
    filter's own (C12): fastp's after-filtering total, chopper's kept. The
    tool is the filter whose file gave the count, else the configured one
    (C14).
    """
    fastp = inputs.fastp_stats or {}
    before = _int(fastp.get("total_reads_before"))
    if before > 0:
        return before, _int(fastp.get("total_reads_after")), TOOL_FASTP
    if inputs.chopper is not None:
        return inputs.chopper[0], inputs.chopper[1], TOOL_CHOPPER
    return None, None, qc_tool_label(qc_tool)


def _raw_slot(raw: Optional[int], kept: Optional[int],
              filtered: Optional[int], tool: str) -> Tuple[StageSlot, str]:
    """The first slot and the share removed after it."""
    subtitle = f"({tool})"
    if raw is None:
        if filtered:
            slot = StageSlot(READS_PROCESSED, filtered, _count_text(filtered),
                             PRE_FILTER_NOT_RECORDED, subtitle)
        else:
            slot = StageSlot(READS_PROCESSED, None, NO_VALUE_TEXT,
                             AWAITING_QC_OUTPUT, subtitle)
        return slot, NO_DELTA
    slot = StageSlot(RAW_READS, raw, _count_text(raw), None, subtitle)
    # A kept count above the raw one means the two disagree; "0.0%
    # removed" would state an impossible measurement as a reassuring one
    # (audit 2026-08-17, Q1). A kept count of 0 is measured: every read
    # was removed (final review of plan 3c, item 4).
    if kept is not None and raw > 0 and raw >= kept:
        return slot, f"{(raw - kept) / raw * 100:.1f}% removed"
    return slot, NO_DELTA


def _classification_rate(rate: Optional[float], amplicon: bool) -> Banded:
    if rate is None:
        return Banded(value=None, text=NO_VALUE_TEXT, level=LEVEL_NOT_MEASURED,
                      label=CLASSIFICATION_LABELS[LEVEL_NOT_MEASURED])
    poor_below, fair_below = CLASSIFICATION_BANDS[bool(amplicon)]
    level = (LEVEL_POOR if rate < poor_below
             else LEVEL_FAIR if rate < fair_below else LEVEL_GOOD)
    return Banded(value=rate, text=f"{rate:.1f}%", level=level,
                  label=CLASSIFICATION_LABELS[level])


def build_stage_strip(inputs: QcInputs, *, amplicon: bool,
                      data_changed_at: Optional[float] = None,
                      qc_tool: Optional[str] = None) -> StageStrip:
    """The stage strip; the quality-filtered count is the Kraken2 total,
    else SeqKit's count while Kraken2 has counted nothing. ``qc_tool`` is
    the configured QC tool, named when no filter count was read."""
    raw, kept, tool = _filter_input(inputs, qc_tool)
    kraken = _kraken_total(inputs)
    filtered = kraken
    if not filtered and _seqkit_reads(inputs) is not None:
        filtered = _seqkit_reads(inputs)
    raw_slot, delta = _raw_slot(raw, kept, filtered, tool)
    classified = inputs.classified if kraken else None
    rate = inputs.classified / kraken * 100 if kraken else None
    return StageStrip(
        raw=raw_slot,
        filtered=StageSlot(QUALITY_FILTERED, filtered, _count_text(filtered),
                           None, FILTERED_SUBTITLE),
        classified=StageSlot(CLASSIFIED, classified, _count_text(classified),
                             None, CLASSIFIED_SUBTITLE),
        filter_delta_text=delta,
        classification_rate=_classification_rate(rate, amplicon),
        data_changed_at=data_changed_at)


# --------------------------------------------------------------------------- #
# guidance
# --------------------------------------------------------------------------- #

def build_guidance(inputs: QcInputs) -> Guidance:
    """The guidance banner; a pass rate is judged only when a pre-filter
    count was measured (``qc_guidance_issues``)."""
    fastp = inputs.fastp_stats or {}
    pre = passed = 0
    if (_int(fastp.get("total_reads_before")) > 0
            or _int(fastp.get("total_reads_after")) > 0):
        # A kept count of 0 is a pass rate of 0 (final review, item 4).
        pre = _int(fastp.get("total_reads_before"))
        passed = _int(fastp.get("total_reads_after"))
    if not pre and inputs.chopper is not None:
        # chopper's input and kept counts are one measured pair.
        pre, passed = inputs.chopper
    if passed == 0 and _seqkit_reads(inputs) is not None:
        passed = _seqkit_reads(inputs)
    total = _kraken_total(inputs) or 0
    if not (pre or passed or total):
        return NO_GUIDANCE
    issues, is_action = qc_guidance_issues(
        pre_filter=pre or None, passed=passed,
        classified=inputs.classified or 0, total_classified_input=total)
    if not issues:
        return Guidance(tone=TONE_GOOD, lead=GOOD_LEAD, items=(), body=GOOD_BODY)
    if is_action:
        return Guidance(tone=TONE_ACTION, lead=ACTION_LEAD,
                        items=tuple(issues), body=None)
    return Guidance(tone=TONE_REVIEW, lead=REVIEW_LEAD, items=tuple(issues),
                    body=None)


# --------------------------------------------------------------------------- #
# technical lines
# --------------------------------------------------------------------------- #

@dataclass(frozen=True)
class _FilterCounts:
    pre: Optional[int]
    passed: Optional[int]
    removed: Optional[int]
    reasons: Tuple[int, int, int]      # low quality, too short, too many N
    breakdown: bool
    #: The kept count exceeds the input count (QC-71): no share is stated.
    disagree: bool = False


def _filter_counts(inputs: QcInputs) -> _FilterCounts:
    """The read filter's counts, by ``update_qc_stats``' chain: fastp, else
    SeqKit's count with chopper's own pair over it. No batch estimate (C2)."""
    fastp = inputs.fastp_stats or {}
    pre = passed = removed = None
    reasons, breakdown, fastp_found = (0, 0, 0), True, False
    after = _int(fastp.get("total_reads_after"))
    before = _int(fastp.get("total_reads_before"))
    # fastp's pair is read when either count is: a kept count of 0 with an
    # input count is a filter that removed every read (final review, item 4).
    if after > 0 or before > 0:
        reasons = (_int(fastp.get("low_quality")), _int(fastp.get("too_short")),
                   _int(fastp.get("too_many_N")))
        pre, passed, removed = before or None, after, sum(reasons)
        fastp_found = before > 0
    if not fastp_found:
        if _seqkit_reads(inputs) is not None:
            pre, passed = None, _seqkit_reads(inputs)
        if inputs.chopper is not None:
            # chopper reports how many reads it kept, not why it dropped
            # the rest.
            pre, passed = inputs.chopper[0] or None, inputs.chopper[1]
            removed, breakdown = inputs.chopper[0] - inputs.chopper[1], False
    if pre is not None and passed is not None and passed > pre:
        # The two counts disagree: both are stated as read and no share or
        # removal is (QC-71, a correction of the final review of plan 3c;
        # the raw count used to be raised to the kept count).
        return _FilterCounts(pre, passed, None, reasons, False, True)
    return _FilterCounts(pre, passed, removed, reasons, breakdown)


def _line(key: str, text: str, value: Optional[int] = None) -> StatLine:
    return StatLine(key=key, text=f"{_LABELS[key]}: {text}", value=value)


def _share(part: int, whole: int) -> float:
    return round(part * 100 / whole, 1) if whole > 0 else 0


def _disagreeing_filter_lines(f: _FilterCounts) -> Tuple[StatLine, ...]:
    """The six filter lines when the kept count exceeds the input count."""
    return (
        _line("qc-reads-pre-filtering", f"{f.pre:,}", f.pre),
        _line("qc-reads-passed", f"{f.passed:,} ({PASS_RATE_NOT_RECORDED})",
              f.passed),
        _line("qc-reads-removed", REMOVED_NOT_RECORDED),
        _line("qc-low-quality", NOT_RECORDED),
        _line("qc-too-short", NOT_RECORDED),
        _line("qc-low-complexity", NOT_RECORDED),
    )


def _measured_filter_lines(f: _FilterCounts) -> Tuple[StatLine, ...]:
    passed_pct = min(_share(f.passed, f.pre), 100.0)
    removed_pct = max(_share(f.removed, f.pre), 0.0)
    lines = [
        _line("qc-reads-pre-filtering", f"{f.pre:,}", f.pre),
        _line("qc-reads-passed", f"{f.passed:,} ({passed_pct}%)", f.passed),
        _line("qc-reads-removed", f"{f.removed:,} ({removed_pct}%)", f.removed),
    ]
    keys = ("qc-low-quality", "qc-too-short", "qc-low-complexity")
    for key, count in zip(keys, f.reasons):
        if f.breakdown:
            lines.append(_line(key, f"{count:,} ({_share(count, f.removed)}%)",
                               count))
        else:
            lines.append(_line(key, REASON_NOT_RECORDED))
    return tuple(lines)


def _filter_lines(f: _FilterCounts) -> Tuple[StatLine, ...]:
    """The six filter lines; a pass rate and a removal breakdown are stated
    only when a pre-filter count was measured."""
    if f.pre and f.disagree:
        return _disagreeing_filter_lines(f)
    if f.pre:
        return _measured_filter_lines(f)
    passed = NO_VALUE_TEXT if f.passed is None else f"{f.passed:,}"
    return (
        _line("qc-reads-pre-filtering", RAW_NOT_RECORDED),
        _line("qc-reads-passed", passed, f.passed),
        _line("qc-reads-removed", NOT_RECORDED),
        _line("qc-low-quality", NOT_RECORDED),
        _line("qc-too-short", NOT_RECORDED),
        _line("qc-low-complexity", NOT_RECORDED),
    )


def _classification_lines(inputs: QcInputs) -> Tuple[StatLine, StatLine]:
    total = _kraken_total(inputs)
    pairs = (("qc-classified-reads", inputs.classified),
             ("qc-unclassified-reads", inputs.unclassified))
    if total is None:
        return tuple(_line(key, NO_VALUE_TEXT) for key, _ in pairs)
    # A share of no reads is not measured (C3): the count stands alone.
    return tuple(
        _line(key, f"{count:,} ({_share(count, total)}%)" if total else
              f"{count:,}", count)
        for key, count in pairs)


def _file_lines(inputs: QcInputs) -> Tuple[StatLine, StatLine]:
    processed, inbox = inputs.processed_files, inputs.inbox_files
    waiting = (None if processed is None or inbox is None
               else max(inbox - processed, 0))
    return (_line("qc-processed-files", _count_text(processed), processed),
            _line("qc-waiting-files", _count_text(waiting), waiting))


def build_technical_lines(inputs: QcInputs) -> Tuple[StatLine, ...]:
    """The ten technical lines, in Dash's order."""
    return (_filter_lines(_filter_counts(inputs))
            + _classification_lines(inputs) + _file_lines(inputs))


def _unmeasured_lines(first: Optional[str] = None) -> Tuple[StatLine, ...]:
    """Every line not measured; ``first`` replaces the first line's value."""
    lines = [_line(key, NO_VALUE_TEXT) for key, _ in STAT_LINES]
    if first is not None:
        lines[0] = _line(STAT_LINES[0][0], first)
    return tuple(lines)


# --------------------------------------------------------------------------- #
# the view
# --------------------------------------------------------------------------- #

def _after_filtering_heading(*cards) -> Optional[str]:
    sources = []
    for card in cards:
        if card is not None and card.source not in sources:
            sources.append(card.source)
    if not sources:
        return None
    return "(" + " and ".join(AFTER_FILTERING_SOURCES[s] for s in sources) + ")"


def _measured_anything(inputs: QcInputs) -> bool:
    fastp = inputs.fastp_stats or {}
    return bool(inputs.fastp_payloads
                or _int(fastp.get("total_reads_after")) > 0
                or _int(fastp.get("total_reads_before")) > 0
                or inputs.seqkit is not None or inputs.chopper is not None
                or inputs.classified is not None)


def _state(inputs: QcInputs, main_dir: str, sample: str,
           has_output: bool) -> Tuple[str, str, str]:
    """(state, title, message). The measurements decide; ``has_output``
    only words a selection with none, as on the Organisms page."""
    if _measured_anything(inputs):
        return "ok", "", ""
    if not has_output and not sample_has_report_file(main_dir, sample):
        return "no_output", NO_DATA_TITLE, NO_OUTPUT_MESSAGE
    return "not_measured", NO_DATA_TITLE, NOT_MEASURED_MESSAGE


def build_qc_view(inputs: QcInputs, *, sample: str, state: str, title: str,
                  message: str, amplicon: bool,
                  data_changed_at: Optional[float] = None,
                  qc_tool: Optional[str] = None) -> QcView:
    """The view of ``inputs``, the measurements of ``sample``;
    ``qc_tool`` is the configured QC tool (``config["qc_tool"]``)."""
    base = base_quality_view(inputs, amplicon=amplicon)
    read = read_statistics_view(inputs, amplicon=amplicon)
    return QcView(
        sample=sample, state=state, title=title, message=message,
        amplicon_mode=bool(amplicon),
        stage=build_stage_strip(inputs, amplicon=amplicon,
                                data_changed_at=data_changed_at,
                                qc_tool=qc_tool),
        guidance=build_guidance(inputs),
        base_quality=base, read_statistics=read,
        after_filtering_heading=_after_filtering_heading(base, read),
        technical=build_technical_lines(inputs))


def _empty_view(sample: str, state: str, title: str, message: str,
                technical: Tuple[StatLine, ...], amplicon: bool = False
                ) -> QcView:
    return QcView(
        sample=sample, state=state, title=title, message=message,
        amplicon_mode=bool(amplicon), stage=None, guidance=NO_GUIDANCE,
        base_quality=None, read_statistics=None, after_filtering_heading=None,
        technical=technical)


def error_qc_view(sample: Optional[str], message: str) -> QcView:
    """The ``error`` state: for a load that raised, and for a caller that
    caught a failure of its own (the API route). The first line names the
    cause, as Dash's does."""
    return _empty_view(_sample_label(sample), STATE_ERROR, ERROR_TITLE,
                       message,
                       _unmeasured_lines(first=f"error ({message})"))


def gather_qc(*, config: Optional[Mapping[str, Any]], main_dir: Optional[str],
              sample: Optional[str], has_output: bool = True,
              data_changed_at: Optional[float] = None,
              inbox_files: Optional[int] = None, chopper: Any = _UNSET
              ) -> QcView:
    """Load the measurements of ``sample`` (None or "All Samples": all) and
    build the view. Never raises: a failed load is the ``error`` state.

    ``main_dir`` None resolves the results folder from ``config``; the API
    passes its snapshot's folder. ``has_output`` comes from the caller's
    sample list, ``data_changed_at`` from the hub's snapshot or Dash's
    fingerprint Store, ``inbox_files`` from ``inbox_files_from_status``.
    ``chopper`` as in ``load_qc_inputs``. Runs in the caller's thread and
    holds no cache of its own.
    """
    config = config or {}
    label = _sample_label(sample)
    amplicon = _is_amplicon_mode(config)
    if main_dir is None:
        main_dir = resolve_outdir_for_fingerprint(config)
    if not main_dir or not os.path.isdir(main_dir):
        return _empty_view(label, "no_results", NO_DATA_TITLE,
                           NO_RESULTS_MESSAGE, _unmeasured_lines(), amplicon)
    try:
        inputs = load_qc_inputs(config=config, main_dir=main_dir, sample=label,
                                chopper=chopper, inbox_files=inbox_files)
        state, title, message = _state(inputs, main_dir, label, has_output)
        return build_qc_view(inputs, sample=label, state=state, title=title,
                             message=message, amplicon=amplicon,
                             data_changed_at=data_changed_at,
                             qc_tool=config.get("qc_tool"))
    except Exception as exc:
        # The failure is the view's error state; a caller that reports it
        # (Task 6's routes, once per message) logs it. Here at DEBUG only.
        logger.debug("QC: loading %s failed: %s", label, exc, exc_info=True)
        return error_qc_view(label, str(exc) or type(exc).__name__)


# --------------------------------------------------------------------------- #
# CSV (C10)
# --------------------------------------------------------------------------- #

def _csv_number(value: Any) -> str:
    if isinstance(value, float):
        return str(round(value, 3))
    return str(value)


def _card_rows(view: QcView) -> Iterator[Tuple[str, Any, str]]:
    base, read = view.base_quality, view.read_statistics
    banded = []
    if base is not None:
        banded += [("Q20 rate (%)", base.q20), ("Q30 rate (%)", base.q30)]
    if read is not None:
        banded += [("Read length N50 (bp)", read.n50),
                   ("GC content (%)", read.gc)]
    if base is not None:
        yield "Bases processed", base.total_bases, base.total_bases_text
    if read is not None:
        yield "Mean read length (bp)", read.mean_length, read.mean_length_text
    for metric, band in banded:
        if band.value is not None:
            yield metric, band.value, band.text


#: The metric of the row that states a view's state when it is not ok.
CSV_STATE_METRIC = "State"


def qc_csv(view: QcView) -> str:
    """The page's numbers as CSV: one row per measured technical line and
    card value, with the text the page shows beside the number (C10).

    A view that is not ``ok`` first states its state, with its title and
    message as the text, so the file says why it holds no numbers."""
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(("sample", "metric", "value", "text"))
    if view.state != "ok":
        text = f"{view.title}: {view.message}" if view.title else view.message
        writer.writerow((view.sample, CSV_STATE_METRIC, view.state, text))
    for line in view.technical:
        if line.value is None:
            continue
        label = _LABELS[line.key]
        writer.writerow((view.sample, label, _csv_number(line.value),
                         line.text[len(label) + 2:]))
    for metric, value, text in _card_rows(view):
        writer.writerow((view.sample, metric, _csv_number(value), text))
    return buffer.getvalue()
