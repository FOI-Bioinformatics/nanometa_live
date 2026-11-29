"""Reports view model.

What the Reports page states about a run: the live performance figures of a
real-time run, the standardized abundance table (taxpasta), the assembly
card, the list of pipeline reports and which of them is embedded. The HTTP
API serialises these objects and the Dash Reports tab is to render from
them, so the two cannot state different things. The words, constants and
decisions here were moved from ``app/tabs/reports_helpers.py`` and
``app/tabs/reports_tab.py``, which import them from this module.

Four distinctions are the point of the page and are kept here:

- The reads figures of the performance card are the pipeline's estimate
  from file size, not counts (``ESTIMATE_NOTE``; ``Kpi.estimated``).
- An assembly below ``LOW_COVERAGE_ASSEMBLY`` median depth is a set of
  fragments, not a genome, and says so; one made with the low-depth
  override says so whatever its depth (CLAUDE.md "Assembly, Stage 2").
- Assembly off, failed, declined, awaiting and produced are different
  states with different words; none is an empty card.
- A pipeline report is named by a key from the fixed table
  ``reports_loader.REPORT_SPECS`` (``PIPELINE_REPORT_KEYS``), never by a
  path; the file route maps a key to a file under the session's folder.

Corrections of what the Dash tab states: the view carries the low-depth
override of a produced assembly (Dash's block does not read the decision
records), keeps the declined targets beside a failed assembly (Dash's failed
card drops them), counts and states the performance alerts it does not list
(Dash drops them without saying so), states a decision record outside the
closed vocabulary as not recognised (Dash shows a raw reason word or
nothing), and numbers the chart's batches from the session's count (the
pipeline keeps the last 100; Dash numbers them from 1).
No cache of its own: every load is the loaders' own.
"""
from __future__ import annotations

import logging
import math
from dataclasses import dataclass
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from nanometa_live.core.utils.assembly_loader import (
    load_assembly_decisions, load_assembly_stats,
)
from nanometa_live.core.utils.realtime_stats_loader import load_realtime_stats
from nanometa_live.core.utils.reports_loader import REPORT_SPECS, detect_reports
from nanometa_live.core.utils.taxpasta_loader import load_taxpasta_long

logger = logging.getLogger(__name__)

# nanometanf estimates a batch's reads from its file size; the panel must not
# present that figure as a count (Barcelona exercise feedback, 2026-11-24).
ESTIMATE_NOTE = (
    "Estimated by the pipeline from file size, not counted. "
    "Counted reads are on the Quality Control tab."
)

# A usable draft assembly of a bacterial genome needs roughly this depth;
# below LOW_COVERAGE_ASSEMBLY the contigs are fragments and the panel says so.
# Measured on the demo corpus: nothing in it reaches 2x (assembly audit,
# 2026-09-03), so this threshold is what makes the output honest rather than
# a tuning knob.
USABLE_ASSEMBLY_DEPTH = 30.0
LOW_COVERAGE_ASSEMBLY = 10.0

#: The caps of what the page lists. Batch reads beyond the cap are not
#: drawn and the number left out is stated (``batch_reads_note``).
PERF_ALERT_CAP = 25
BATCH_READS_CAP = 2000
CONTIG_CAP = 10
TAXPASTA_TOP_N = 25
FAILED_TASKS_NAMED = 3

#: The decision record's closed vocabulary (nanometanf
#: ``bin/assembly_depth_gate.py``, ``REASONS``): which reasons go with which
#: decision. A record outside it is stated as not recognised.
DECLINE_REASONS = ("insufficient_depth", "insufficient_bases", "no_reads",
                   "no_reference")
ATTEMPT_REASONS = ("attempt", "low_depth_override")

#: The axes of the reads-per-batch chart.
BATCH_AXIS_LABEL = "Batch"
READS_AXIS_LABEL = "Reads (estimated)"

#: The keys of the pipeline reports, in the order the page lists them: the
#: one table is ``reports_loader.REPORT_SPECS``.
PIPELINE_REPORT_KEYS: Tuple[str, ...] = tuple(s["key"] for s in REPORT_SPECS)

NO_VALUE_TEXT = "--"
NOT_PRODUCED = "Not produced"
ASSEMBLY_OFF_TITLE = "Assembly not enabled"
ASSEMBLY_AWAITING_MESSAGE = "Assembly is enabled; no results yet."
ASSEMBLY_FAILED_TITLE = "Assembly failed"
ASSEMBLY_DECLINED_TITLE = "Not enough sequence to assemble"
ASSEMBLY_DECLINED_MESSAGE = (
    "The pipeline measured the reads available for each target and declined "
    "rather than publishing contigs that would read as a genome.")
NO_CONTIG_DETAIL = "No contig detail."
NO_PIPELINE_REPORTS = (
    "No pipeline reports found in this results directory. MultiQC and the "
    "Nextflow execution report appear here after a run completes.")
#: Used when an override record carries no text that says "fragments".
OVERRIDE_NOTE = ("Assembled with low-depth assembly allowed: the contigs are "
                 "fragments, not a genome.")


@dataclass(frozen=True)
class Kpi:
    """One tile: ``value`` the number (None: not stated), ``text`` what the
    tile shows ("--" without a value). ``estimated`` marks a figure the
    pipeline estimated from file size."""
    key: str
    label: str
    value: Optional[float]
    text: str
    estimated: bool = False


@dataclass(frozen=True)
class PerfAlert:
    """One alert of the real-time statistics; ``level`` as the pipeline
    wrote it (``error``, ``warning``, ``info`` or another word)."""
    level: str
    level_label: str
    message: str


@dataclass(frozen=True)
class PerformanceView:
    """The Live Performance card of a real-time run.

    ``batch_reads`` are the pipeline's estimated reads of consecutive
    batches ending with the session's last; an entry the statistics do not
    hold as a number is None, so every value keeps its batch. The pipeline
    keeps the last 100 of them (``update_cumulative_stats``,
    ``max_trend_points``) and at most ``BATCH_READS_CAP`` are drawn.
    ``first_batch`` is the session's number of the first one shown,
    counted back from the session's total batches (the Batches tile) when
    that is a number at least the trend's length, else from the trend
    itself (0 without reads); ``batch_reads_dropped`` is how many earlier batches are not
    shown, ``batch_reads_window`` the batches covered ("Batches 151 to 250
    of 250"; "" without reads) and ``batch_reads_note`` why earlier ones
    are missing ("" when none is).

    At most ``PERF_ALERT_CAP`` alerts are listed; ``alerts_hidden`` counts
    the rest, ``alerts_unreadable`` the entries of the alert file that are
    not alerts, and ``alerts_hidden_note`` states both ("" when neither).
    """
    kpis: Tuple[Kpi, ...]
    estimate_note: str
    batch_reads: Tuple[Optional[int], ...]
    batch_reads_dropped: int
    first_batch: int
    batch_reads_window: str
    batch_reads_note: str
    batch_axis_label: str
    reads_axis_label: str
    alerts: Tuple[PerfAlert, ...]
    alerts_hidden: int
    alerts_unreadable: int
    alerts_hidden_note: str


@dataclass(frozen=True)
class TaxpastaRow:
    """One taxon: its counts in the order of ``TaxpastaView.samples``."""
    taxid: int
    name: str
    total: int
    counts: Tuple[int, ...]


@dataclass(frozen=True)
class TaxpastaView:
    """The top ``TAXPASTA_TOP_N`` taxa by total count across the samples."""
    samples: Tuple[str, ...]
    taxa: Tuple[TaxpastaRow, ...]
    summary: str


@dataclass(frozen=True)
class ContigRow:
    """One contig; ``depth`` None when the record states none."""
    name: str
    length: int
    depth: Optional[float]
    depth_text: str
    circular: bool


@dataclass(frozen=True)
class AssemblyBlock:
    """One produced assembly (a sample's metagenome, or one taxid in it).

    ``depth_note`` is "" unless the median depth is below
    ``LOW_COVERAGE_ASSEMBLY``; ``override_note`` is "" unless the pipeline's
    decision record says the low-depth override made it. At most
    ``CONTIG_CAP`` contigs, the longest first.
    """
    target: str
    sample: str
    taxid: Optional[int]
    kpis: Tuple[Kpi, ...]
    median_depth: Optional[float]
    depth_note: str
    low_depth_override: bool
    override_note: str
    contigs: Tuple[ContigRow, ...]
    contigs_note: str


@dataclass(frozen=True)
class DeclinedTarget:
    """A target the pipeline measured and declined to assemble.

    ``reason`` is the decision record's closed vocabulary, ``detail`` the
    pipeline's own text (with the shortfall when that text does not state
    it). ``depth_percent`` is the depth reached as a share of the depth
    needed (0 to 100), None when the record states neither.
    """
    target: str
    sample: str
    taxid: Optional[int]
    reason: str
    reason_label: str
    detail: str
    depth: Optional[float]
    required_depth: Optional[float]
    depth_percent: Optional[float]
    shortfall_bases: Optional[int]


@dataclass(frozen=True)
class UnrecognisedRecord:
    """A decision record outside the closed vocabulary, stated as such:
    ``text`` names the target and the record's words, then the pipeline's
    own text when it has one."""
    target: str
    sample: str
    taxid: Optional[int]
    text: str


@dataclass(frozen=True)
class AssemblyView:
    """The assembly card. Never without words.

    ``state``: ``off`` (not enabled), ``failed`` (a task failed and nothing
    was produced), ``declined`` (the pipeline declined every target),
    ``produced``, ``awaiting`` (enabled, no result yet) or ``unknown`` (the
    configuration does not say whether assembly was enabled, and nothing was
    produced). A recorded failure outranks "not enabled". Beside produced
    assemblies, ``declined_title``, ``failed_title`` and ``failed_message``
    state the declined targets and failed tasks ("" when there are none);
    in the failed state the declined targets are kept, introduced by
    ``declined_title`` and ``declined_message`` (a decline is a result; the
    Dash tab dropped them, a correction). ``unrecognised`` lists, in every
    state, the decision records outside the closed vocabulary, under
    ``unrecognised_title`` ("" when there are none).
    """
    state: str
    title: str
    message: str
    assemblies: Tuple[AssemblyBlock, ...]
    declined: Tuple[DeclinedTarget, ...]
    declined_title: str
    declined_message: str
    failed_tasks: Tuple[str, ...]
    failed_title: str
    failed_message: str
    unrecognised: Tuple[UnrecognisedRecord, ...]
    unrecognised_title: str


@dataclass(frozen=True)
class PipelineReport:
    """One report of the fixed table; ``key`` names it for the file route."""
    key: str
    label: str
    description: str
    produced: bool
    label_not_produced: str


@dataclass(frozen=True)
class ReportsView:
    """The Reports page. ``performance`` is None in a batch run (no
    real-time statistics), ``taxpasta`` None without profiles;
    ``pipeline_reports_note`` is "" when any report exists; ``multiqc_key``
    names the MultiQC report when it exists, for the embed."""
    performance: Optional[PerformanceView]
    taxpasta: Optional[TaxpastaView]
    assembly: AssemblyView
    pipeline_reports: Tuple[PipelineReport, ...]
    pipeline_reports_note: str
    multiqc_key: Optional[str]


# --------------------------------------------------------------------------- #
# Numbers and their texts
# --------------------------------------------------------------------------- #

def quantity_value(value: Any) -> Optional[float]:
    """``value`` as a finite float, or None."""
    if isinstance(value, bool):
        return None
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def format_quantity(value: Any, suffix: str = "", nd: int = 1) -> str:
    """The text of a tile: thousands separated without decimals from 1,000,
    else ``nd`` decimals; "--" without a finite number."""
    v = quantity_value(value)
    if v is None:
        return NO_VALUE_TEXT
    if v >= 1000:
        return f"{v:,.0f}{suffix}"
    return f"{v:.{nd}f}{suffix}"


def _kpi(key: str, label: str, value: Any, suffix: str = "", nd: int = 1,
         estimated: bool = False) -> Kpi:
    return Kpi(key=key, label=label, value=quantity_value(value),
               text=format_quantity(value, suffix, nd), estimated=estimated)


def _int_or_none(value: Any) -> Optional[int]:
    v = quantity_value(value)
    return int(round(v)) if v is not None else None


def _mapping(value: Any) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


# --------------------------------------------------------------------------- #
# Live performance
# --------------------------------------------------------------------------- #

def _session_total(total: Any, points: int) -> int:
    """The session's batch count when it is a whole number at least the
    trend's length; else the trend's length (the trend is all there is)."""
    v = quantity_value(total)
    if v is None or v != int(v) or v < points:
        return points
    return int(v)


def _batch_reads(counts: Any, total_batches: Any) -> Dict[str, Any]:
    """The chart's fields: the counts in batch order, the last
    ``BATCH_READS_CAP`` of them, and the window they cover."""
    raw = [_int_or_none(v) for v in (
        counts if isinstance(counts, (list, tuple)) else ())]
    total = _session_total(total_batches, len(raw))
    shown = raw[-BATCH_READS_CAP:] if raw else []
    if not shown:
        return dict(batch_reads=(), batch_reads_dropped=0, first_batch=0,
                    batch_reads_window="", batch_reads_note="")
    first = total - len(shown) + 1
    note = ""
    if len(raw) > BATCH_READS_CAP:
        note = f"At most {BATCH_READS_CAP:,} batches are drawn."
    elif len(raw) < total:
        note = ("The pipeline's statistics keep the estimated reads of the "
                f"last {len(raw):,} batches only.")
    return dict(batch_reads=tuple(shown), batch_reads_dropped=first - 1,
                first_batch=first,
                batch_reads_window=f"Batches {first:,} to {total:,} of {total:,}",
                batch_reads_note=note)


def alerts_hidden_note(count: int, unreadable: int = 0) -> str:
    """What the capped alert list says of the alerts it does not list, and
    of the entries of the alert file that are not alerts.
    (``viewmodels.alerts.overflow_sentence`` names watched organisms and the
    exported report, which lists none of these alerts.)"""
    parts = []
    if count == 1:
        parts.append("...and 1 more alert is not listed.")
    elif count > 1:
        parts.append(f"...and {count} more alerts are not listed.")
    if unreadable == 1:
        parts.append("1 entry of the pipeline's alert file could not be read.")
    elif unreadable > 1:
        parts.append(f"{unreadable} entries of the pipeline's alert file "
                     "could not be read.")
    return " ".join(parts)


def _perf_alerts(alerts: Any) -> Tuple[Tuple[PerfAlert, ...], int, int]:
    """(the first ``PERF_ALERT_CAP`` alerts, the number not listed, the
    number of entries that are not alerts)."""
    alerts = alerts or []
    entries = [a for a in alerts if isinstance(a, Mapping)]
    out = []
    for a in entries[:PERF_ALERT_CAP]:
        level = str(a.get("level", "info"))
        message = a.get("message", "")
        out.append(PerfAlert(level=level, level_label=level.upper(),
                             message="" if message is None else str(message)))
    return (tuple(out), max(0, len(entries) - PERF_ALERT_CAP),
            len(alerts) - len(entries))


def performance_view(stats: Optional[Mapping[str, Any]]) -> Optional[PerformanceView]:
    """The card from ``load_realtime_stats``'s dict; None in a batch run."""
    if not stats:
        return None
    perf = _mapping(stats.get("performance"))
    totals = _mapping(stats.get("totals"))
    session = _mapping(stats.get("session"))
    kpis = (
        _kpi("reads_per_second", "Est. reads/sec", perf.get("reads_per_second"),
             "/s", estimated=True),
        _kpi("files_per_second", "Files/sec", perf.get("files_per_second"), "/s"),
        _kpi("batches_per_minute", "Batches/min",
             perf.get("batches_per_minute"), "/min"),
        _kpi("estimated_reads", "Reads (estimated)",
             totals.get("total_estimated_reads"), nd=0, estimated=True),
        _kpi("batches", "Batches", session.get("total_batches"), nd=0),
    )
    chart = _batch_reads(_mapping(stats.get("trends")).get("batch_read_counts"),
                         session.get("total_batches"))
    alerts = stats.get("alerts")
    listed, hidden, unreadable = _perf_alerts(
        alerts if isinstance(alerts, list) else [])
    return PerformanceView(
        kpis=kpis, estimate_note=ESTIMATE_NOTE, **chart,
        batch_axis_label=BATCH_AXIS_LABEL, reads_axis_label=READS_AXIS_LABEL,
        alerts=listed, alerts_hidden=hidden, alerts_unreadable=unreadable,
        alerts_hidden_note=alerts_hidden_note(hidden, unreadable))


# --------------------------------------------------------------------------- #
# Standardized abundance
# --------------------------------------------------------------------------- #

def name_by_taxid(results_dir: Optional[str]) -> Dict[int, str]:
    """taxid -> name map from the Kraken2 data, to label taxpasta taxa (which
    carry no names). Best-effort: returns {} on any load problem."""
    try:
        from nanometa_live.core.utils.classification_loaders import load_kraken_data
        df = load_kraken_data(results_dir)
        if df is None or df.empty or "taxid" not in df or "name" not in df:
            return {}
        return {int(t): str(n).strip() for t, n in zip(df["taxid"], df["name"])}
    except Exception:
        logger.debug("name map for taxpasta failed", exc_info=True)
        return {}


def taxpasta_summary(n_taxa: int, n_samples: int) -> str:
    return f"top {n_taxa} taxa across {n_samples} sample(s)"


def taxpasta_view(rows: Sequence[Mapping[str, Any]],
                  names: Optional[Mapping[int, str]] = None,
                  top_n: int = TAXPASTA_TOP_N) -> Optional[TaxpastaView]:
    """Pivot ``{sample, taxid, count}`` rows to the top ``top_n`` taxa by
    total count; None without rows. A taxon without a name in ``names``
    reads "taxid N"."""
    if not rows:
        return None
    names = names or {}
    samples = sorted({str(r["sample"]) for r in rows})
    by_taxid: Dict[int, Dict[str, int]] = {}
    totals: Dict[int, int] = {}
    for r in rows:
        tid, s, c = r["taxid"], str(r["sample"]), r["count"]
        cells = by_taxid.setdefault(tid, {})
        cells[s] = cells.get(s, 0) + c
        totals[tid] = totals.get(tid, 0) + c
    top = sorted(totals, key=totals.get, reverse=True)[:top_n]
    taxa = tuple(
        TaxpastaRow(taxid=int(tid), name=names.get(tid) or f"taxid {tid}",
                    total=int(totals[tid]),
                    counts=tuple(int(by_taxid[tid].get(s, 0)) for s in samples))
        for tid in top)
    return TaxpastaView(samples=tuple(samples), taxa=taxa,
                        summary=taxpasta_summary(len(top), len(samples)))


# --------------------------------------------------------------------------- #
# Assembly
# --------------------------------------------------------------------------- #

def assembly_coverage(a: Mapping[str, Any]) -> Optional[float]:
    """Median per-contig coverage, the number that says whether the rest mean
    anything.

    Flye states its mean coverage plainly in its own log and
    ``assembly_to_canonical.py`` keeps it per contig, but the summary block
    carries only contigs/length/N50/L50/circular/GC -- so the KPI row, which
    renders exactly the summary, never showed it. Measured on a real run: 63
    contigs at an N50 of 12,368 looked like a draft genome and was built at a
    median coverage of 4 (assembly audit, 2026-09-03).
    """
    values = [c.get("coverage") for c in (a.get("contigs") or [])
              if isinstance(c, Mapping)
              and isinstance(c.get("coverage"), (int, float))]
    if not values:
        return None
    values.sort()
    mid = len(values) // 2
    return values[mid] if len(values) % 2 else (values[mid - 1] + values[mid]) / 2.0


def decision_target(d: Mapping[str, Any]) -> str:
    """How a target is named: "<sample>, taxid <N>" or "<sample>"."""
    sample = d.get("sample") or d.get("sample_id") or "?"
    taxid = d.get("taxid")
    return f"{sample}, taxid {taxid}" if taxid else str(sample)


def _taxid(value: Any) -> Optional[int]:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    text = str(value or "").strip()
    return int(text) if text.isdigit() else None


def depth_note(coverage: Optional[float]) -> str:
    """The caveat of an assembly built at low depth, or ""."""
    if coverage is None or coverage >= LOW_COVERAGE_ASSEMBLY:
        return ""
    return (f"Median contig depth {coverage:.0f}x. A usable draft of a "
            f"bacterial genome needs roughly {USABLE_ASSEMBLY_DEPTH:.0f}x, "
            "so these contigs are fragments rather than a genome.")


def declined_target(d: Mapping[str, Any]) -> DeclinedTarget:
    """One declined candidate: the reason and how far short it fell.

    The depth bar is the point. A bare "declined" is not actionable; "1.9x of
    the 30x needed" tells an operator to keep sequencing, and the shortfall in
    megabases tells them how much longer.
    """
    depth = quantity_value(d.get("estimated_depth"))
    required = quantity_value(d.get("required_depth"))
    percent = None
    if depth is not None and required:
        percent = max(0.0, min(100.0, 100.0 * depth / required))
    shortfall = d.get("shortfall_bases")
    detail = d.get("reason_text") or d.get("reason") or ""
    # The pipeline's own text usually states the shortfall; only add it
    # when the record does not, so the panel never says it twice.
    if (isinstance(shortfall, (int, float)) and shortfall > 0
            and "more" not in detail.lower()):
        detail += f" About {shortfall / 1e6:.0f} Mb more sequence is needed."
    reason = str(d.get("reason", "declined"))
    return DeclinedTarget(
        target=decision_target(d), sample=str(d.get("sample") or ""),
        taxid=_taxid(d.get("taxid")), reason=reason,
        reason_label=reason.replace("_", " "), detail=str(detail),
        depth=depth, required_depth=required,
        depth_percent=percent, shortfall_bases=_int_or_none(shortfall))


def failed_tasks_phrase(failed: Sequence[str]) -> str:
    """"N assembly task(s) (a, b, c +k more)"."""
    shown = ", ".join(failed[:FAILED_TASKS_NAMED])
    more = (f" +{len(failed) - FAILED_TASKS_NAMED} more"
            if len(failed) > FAILED_TASKS_NAMED else "")
    plural = "s" if len(failed) != 1 else ""
    return f"{len(failed)} assembly task{plural} ({shown}{more})"


def failed_alone_message(failed: Sequence[str]) -> str:
    """The failed card's sentence, when nothing was produced."""
    return (f"No assembly was produced. The pipeline isolated "
            f"{failed_tasks_phrase(failed)}, so the run continued without "
            "it. See the run log.")


def failed_beside_message(failed: Sequence[str]) -> str:
    """The sentence beside produced assemblies."""
    return f"{failed_tasks_phrase(failed)} produced no assembly. See the run log."


def declined_section_title(n: int) -> str:
    return f"Declined: not enough sequence ({n})"


def assembly_failed_tasks(results_dir: Optional[str]) -> List[str]:
    """Assembly tasks the pipeline isolated, from nanometanf's lost-input markers.

    nanometanf runs bin/nanometanf_lost_input_marker.sh as the afterScript of
    every isolated process, so an ignored FLYE or MINIASM exit leaves a marker
    under pipeline_info/lost_inputs/. Without this the Reports tab could not
    tell a failed assembly from one that was never enabled.
    """
    if not results_dir:
        return []
    try:
        from nanometa_live.core.export.run_status import read_lost_inputs
        return sorted({
            str(m.get("sample") or "?")
            for m in (read_lost_inputs(results_dir) or [])
            # read_lost_inputs returns the process as "stage"; matching a
            # "process" key found nothing and a failed FLYE was never named.
            if any(t in str(m.get("stage") or m.get("process") or "").upper()
                   for t in ("FLYE", "MINIASM", "MINIMAP2_AVA"))
        })
    except Exception:
        return []


def _attempt_number(d: Mapping[str, Any]) -> int:
    v = quantity_value(d.get("attempt"))
    return int(v) if v is not None else 0


def _override_notes(decisions: Sequence[Mapping[str, Any]]) -> Dict[Tuple[str, Optional[int]], str]:
    """(sample, taxid) -> the note of each target the override assembled.

    The stats artifact names no attempt, so the attempt behind a produced
    assembly cannot be identified; in real time each attempt writes its own
    record. The note is therefore kept when ANY record of the target
    carries the override (a later record that does not cannot remove it),
    with the text of the latest such attempt.
    """
    notes: Dict[Tuple[str, Optional[int]], Tuple[int, str]] = {}
    for d in decisions:
        if d.get("decision") != "attempt" or not (
                d.get("low_depth_override") is True
                or d.get("reason") == "low_depth_override"):
            continue
        text = str(d.get("reason_text") or "")
        key = (str(d.get("sample") or ""), _taxid(d.get("taxid")))
        note = text if "fragments" in text.lower() else OVERRIDE_NOTE
        attempt = _attempt_number(d)
        if key not in notes or attempt >= notes[key][0]:
            notes[key] = (attempt, note)
    return {key: note for key, (_attempt, note) in notes.items()}


def is_recognised_decision(d: Mapping[str, Any]) -> bool:
    """Whether a record's decision and reason are in the closed vocabulary."""
    decision, reason = d.get("decision"), d.get("reason")
    return ((decision == "declined" and reason in DECLINE_REASONS)
            or (decision == "attempt" and reason in ATTEMPT_REASONS))


def unrecognised_record(d: Mapping[str, Any]) -> UnrecognisedRecord:
    target = decision_target(d)
    decision = "" if d.get("decision") is None else str(d.get("decision"))
    reason = "" if d.get("reason") is None else str(d.get("reason"))
    text = (f"The assembly record for {target} is not recognised by this "
            f"version (decision \"{decision}\", reason \"{reason}\").")
    detail = str(d.get("reason_text") or "").strip()
    return UnrecognisedRecord(
        target=target, sample=str(d.get("sample") or ""),
        taxid=_taxid(d.get("taxid")),
        text=f"{text} {detail}" if detail else text)


def unrecognised_title(n: int) -> str:
    return f"Assembly records not recognised ({n})" if n else ""


def _contig_row(c: Mapping[str, Any]) -> ContigRow:
    depth = quantity_value(c.get("coverage"))
    return ContigRow(
        name=str(c.get("name", "")), length=_int_or_none(c.get("length")) or 0,
        depth=depth, depth_text=f"{depth:.1f}x" if depth else NO_VALUE_TEXT,
        circular=bool(c.get("is_circular")))


def assembly_block(a: Mapping[str, Any], override_note: str = "") -> AssemblyBlock:
    """One assembly: its tiles, depth caveat and longest contigs."""
    s = _mapping(a.get("summary"))
    coverage = assembly_coverage(a)
    kpis = (
        _kpi("contigs", "Contigs", s.get("total_contigs"), nd=0),
        _kpi("total_length", "Total bp", s.get("total_length"), nd=0),
        _kpi("largest_contig", "Largest bp", s.get("largest_contig"), nd=0),
        _kpi("n50", "N50", s.get("n50"), nd=0),
        _kpi("circular_contigs", "Circular", s.get("circular_contigs"), nd=0),
        Kpi(key="median_depth", label="Median depth",
            value=quantity_value(coverage),
            text=f"{coverage:.0f}x" if coverage is not None else NO_VALUE_TEXT),
    )
    contigs = [c for c in (a.get("contigs") or []) if isinstance(c, Mapping)]
    contigs = sorted(contigs, key=lambda c: quantity_value(c.get("length")) or 0,
                     reverse=True)[:CONTIG_CAP]
    return AssemblyBlock(
        target=decision_target(a) if a.get("taxid") else str(a.get("sample", "")),
        sample=str(a.get("sample", "")), taxid=_taxid(a.get("taxid")),
        kpis=kpis, median_depth=quantity_value(coverage),
        depth_note=depth_note(coverage),
        low_depth_override=bool(override_note), override_note=override_note,
        contigs=tuple(_contig_row(c) for c in contigs),
        contigs_note="" if contigs else NO_CONTIG_DETAIL)


def _assembly_absent(enabled: Optional[bool], failed: Tuple[str, ...],
                     declined: Tuple[DeclinedTarget, ...],
                     unrecognised: Tuple[UnrecognisedRecord, ...] = ()) -> AssemblyView:
    """Why there is no assembly, in words."""
    common = dict(assemblies=(), failed_tasks=failed, failed_title="",
                  failed_message="", unrecognised=unrecognised,
                  unrecognised_title=unrecognised_title(len(unrecognised)))
    if declined and not failed:
        # The pipeline measured and said no. That is a result, not an absence.
        return AssemblyView(state="declined", title=ASSEMBLY_DECLINED_TITLE,
                            message=ASSEMBLY_DECLINED_MESSAGE, declined=declined,
                            declined_title="", declined_message="", **common)
    if failed:
        # A recorded failure outranks "not enabled": the caller may not know
        # whether assembly was on, but a marker proves a task ran and failed.
        # Its declined targets stay: each is a measurement of its own.
        return AssemblyView(
            state="failed", title=ASSEMBLY_FAILED_TITLE,
            message=failed_alone_message(failed), declined=declined,
            declined_title=declined_section_title(len(declined)) if declined else "",
            declined_message=ASSEMBLY_DECLINED_MESSAGE if declined else "",
            **common)
    if enabled is False:
        state, title, message = "off", ASSEMBLY_OFF_TITLE, ""
    elif enabled:
        state, title, message = "awaiting", "", ASSEMBLY_AWAITING_MESSAGE
    else:
        state, title, message = "unknown", NOT_PRODUCED, ""
    return AssemblyView(state=state, title=title, message=message,
                        declined=(), declined_title="", declined_message="",
                        **common)


def assembly_view(main_dir: Optional[str], enabled: Optional[bool]) -> AssemblyView:
    """The assembly card of ``main_dir``; ``enabled`` None means the caller
    cannot tell whether assembly was enabled."""
    stats = load_assembly_stats(main_dir)
    decisions = load_assembly_decisions(main_dir)
    failed = tuple(assembly_failed_tasks(main_dir))
    declined = tuple(declined_target(d) for d in decisions
                     if is_recognised_decision(d) and d.get("decision") == "declined")
    unrecognised = tuple(unrecognised_record(d) for d in decisions
                         if not is_recognised_decision(d))
    if not stats:
        return _assembly_absent(enabled, failed, declined, unrecognised)
    notes = _override_notes(decisions)
    blocks = tuple(
        assembly_block(a, notes.get((str(a.get("sample", "")),
                                     _taxid(a.get("taxid"))), ""))
        for a in stats)
    return AssemblyView(
        state="produced", title="", message="", assemblies=blocks,
        declined=declined,
        declined_title=declined_section_title(len(declined)) if declined else "",
        declined_message="", failed_tasks=failed,
        failed_title=ASSEMBLY_FAILED_TITLE if failed else "",
        failed_message=failed_beside_message(failed) if failed else "",
        unrecognised=unrecognised,
        unrecognised_title=unrecognised_title(len(unrecognised)))


# --------------------------------------------------------------------------- #
# The page
# --------------------------------------------------------------------------- #

def pipeline_reports(main_dir: Optional[str]) -> Tuple[PipelineReport, ...]:
    """One entry per report of the fixed table, produced or not."""
    return tuple(
        PipelineReport(key=r["key"], label=r["label"], description=r["desc"],
                       produced=bool(r["exists"]),
                       label_not_produced=NOT_PRODUCED)
        for r in detect_reports(main_dir or None))


def gather_reports(*, config: Optional[Mapping[str, Any]],
                   main_dir: Optional[str]) -> ReportsView:
    """Build the Reports page of ``main_dir``, the caller's resolved results
    folder, taken as given (empty or None: there is none). ``config`` says
    whether assembly was enabled; an empty one does not say."""
    main_dir = main_dir or ""
    enabled = bool(config.get("enable_assembly")) if config else None
    taxpasta_rows = load_taxpasta_long(main_dir)
    names = name_by_taxid(main_dir) if taxpasta_rows else {}
    reports = pipeline_reports(main_dir)
    multiqc = next((r.key for r in reports
                    if r.key == "multiqc" and r.produced), None)
    return ReportsView(
        performance=performance_view(load_realtime_stats(main_dir)),
        taxpasta=taxpasta_view(taxpasta_rows, names),
        assembly=assembly_view(main_dir, enabled),
        pipeline_reports=reports,
        pipeline_reports_note="" if any(r.produced for r in reports)
        else NO_PIPELINE_REPORTS,
        multiqc_key=multiqc)
