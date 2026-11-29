"""Reports view model.

What the Reports page states about a run: the live performance figures of a
real-time run, the standardized abundance table (taxpasta), the assembly
card (``viewmodels.assembly``), the list of pipeline reports and which of
them is embedded. The HTTP API serialises these objects and the Dash Reports
tab renders them (``reports_helpers.render_reports``), so the two cannot
state different things. The words, constants and decisions here were moved
from ``app/tabs/reports_helpers.py`` and ``app/tabs/reports_tab.py``.

Two distinctions are kept here:

- The reads figures of the performance card are the pipeline's estimate
  from file size, not counts (``ESTIMATE_NOTE``; ``Kpi.estimated``).
- A pipeline report is named by a key from the fixed table
  ``reports_loader.REPORT_SPECS`` (``PIPELINE_REPORT_KEYS``), never by a
  path; the file route maps a key to a file under the session's folder.

Corrections of what the Dash tab stated before it rendered this view: the
performance alerts it does not list are counted and stated (Dash dropped
them without saying so), and the chart's batches are numbered from the
session's count (the pipeline keeps the last 100; Dash numbered them from
1). The assembly card's corrections are
listed in ``viewmodels.assembly``.
No cache of its own: every load is the loaders' own.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Dict, Mapping, Optional, Sequence, Tuple

from nanometa_live.core.utils.realtime_stats_loader import load_realtime_stats
from nanometa_live.core.utils.reports_loader import REPORT_SPECS, detect_reports
from nanometa_live.core.utils.taxpasta_loader import (
    TaxpastaTable, load_taxpasta_table, pivot_taxpasta,
)
from nanometa_live.viewmodels.assembly import AssemblyView, assembly_view
from nanometa_live.viewmodels.report_tiles import (
    NOT_PRODUCED, Kpi, as_mapping, int_or_none, kpi, quantity_value,
)

logger = logging.getLogger(__name__)

# nanometanf estimates a batch's reads from its file size; the panel must not
# present that figure as a count (Barcelona exercise feedback, 2026-11-24).
ESTIMATE_NOTE = (
    "Estimated by the pipeline from file size, not counted. "
    "Counted reads are on the Quality Control tab."
)

#: The caps of what the page lists. Batch reads beyond the cap are not
#: drawn and the number left out is stated (``batch_reads_note``).
PERF_ALERT_CAP = 25
BATCH_READS_CAP = 2000
TAXPASTA_TOP_N = 25

#: The axes of the reads-per-batch chart.
BATCH_AXIS_LABEL = "Batch"
READS_AXIS_LABEL = "Reads (estimated)"

#: The keys of the pipeline reports, in the order the page lists them: the
#: one table is ``reports_loader.REPORT_SPECS``.
PIPELINE_REPORT_KEYS: Tuple[str, ...] = tuple(s["key"] for s in REPORT_SPECS)

NO_PIPELINE_REPORTS = (
    "No pipeline reports found in this results directory. MultiQC and the "
    "Nextflow execution report appear here after a run completes.")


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
class PipelineReport:
    """One report of the fixed table; ``key`` names it for the file route.
    ``content_stamp`` identifies the produced file's content (its mtime in
    ns, size and inode; ``reports_loader.content_stamp``), None when it was
    not produced: the embedded MultiQC frame is loaded again when it moves,
    and only then, since the epoch does not follow ``multiqc/``."""
    key: str
    label: str
    description: str
    produced: bool
    label_not_produced: str
    content_stamp: Optional[str] = None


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
    raw = [int_or_none(v) for v in (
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
    perf = as_mapping(stats.get("performance"))
    totals = as_mapping(stats.get("totals"))
    session = as_mapping(stats.get("session"))
    kpis = (
        kpi("reads_per_second", "Est. reads/sec", perf.get("reads_per_second"),
             "/s", estimated=True),
        kpi("files_per_second", "Files/sec", perf.get("files_per_second"), "/s"),
        kpi("batches_per_minute", "Batches/min",
             perf.get("batches_per_minute"), "/min"),
        kpi("estimated_reads", "Reads (estimated)",
             totals.get("total_estimated_reads"), nd=0, estimated=True),
        kpi("batches", "Batches", session.get("total_batches"), nd=0),
    )
    chart = _batch_reads(as_mapping(stats.get("trends")).get("batch_read_counts"),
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


def taxpasta_view_of(table: Optional[TaxpastaTable],
                     names: Optional[Mapping[int, str]] = None
                     ) -> Optional[TaxpastaView]:
    """The card of a computed table (``taxpasta_loader.load_taxpasta_table``);
    None without one. A taxon without a name in ``names`` reads "taxid N"."""
    if table is None:
        return None
    names = names or {}
    taxa = tuple(
        TaxpastaRow(taxid=t.taxid, name=names.get(t.taxid) or f"taxid {t.taxid}",
                    total=t.total, counts=t.counts)
        for t in table.taxa)
    return TaxpastaView(samples=table.samples, taxa=taxa,
                        summary=taxpasta_summary(len(taxa), len(table.samples)))


def taxpasta_view(rows: Sequence[Mapping[str, Any]],
                  names: Optional[Mapping[int, str]] = None,
                  top_n: int = TAXPASTA_TOP_N) -> Optional[TaxpastaView]:
    """Pivot ``{sample, taxid, count}`` rows to the top ``top_n`` taxa by
    total count (``taxpasta_loader.pivot_taxpasta``, the one pivot); None
    without rows."""
    return taxpasta_view_of(pivot_taxpasta(rows, top_n), names)


# --------------------------------------------------------------------------- #
# The page
# --------------------------------------------------------------------------- #

def pipeline_reports_of(detected: Sequence[Mapping[str, Any]]
                        ) -> Tuple[PipelineReport, ...]:
    """The entries of ``reports_loader.detect_reports``'s list."""
    return tuple(
        PipelineReport(key=r["key"], label=r["label"], description=r["desc"],
                       produced=bool(r["exists"]),
                       label_not_produced=NOT_PRODUCED,
                       content_stamp=r.get("stamp") if r["exists"] else None)
        for r in detected)


def pipeline_reports(main_dir: Optional[str]) -> Tuple[PipelineReport, ...]:
    """One entry per report of the fixed table, produced or not."""
    return pipeline_reports_of(detect_reports(main_dir or None))


def pipeline_reports_note(reports: Sequence[PipelineReport]) -> str:
    """"" when any report exists, else why none is listed as produced."""
    return "" if any(r.produced for r in reports) else NO_PIPELINE_REPORTS


def multiqc_key_of(reports: Sequence[PipelineReport]) -> Optional[str]:
    """The MultiQC report's key when it exists, for the embed."""
    return next((r.key for r in reports
                 if r.key == "multiqc" and r.produced), None)


def gather_reports(*, config: Optional[Mapping[str, Any]],
                   main_dir: Optional[str]) -> ReportsView:
    """Build the Reports page of ``main_dir``, the caller's resolved results
    folder, taken as given (empty or None: there is none). ``config`` says
    whether assembly was enabled; an empty one does not say."""
    main_dir = main_dir or ""
    enabled = bool(config.get("enable_assembly")) if config else None
    # The computed table is memoised on the profiles' keys (no re-read and no
    # re-pivot per request); the names follow the Kraken2 data, whose loader
    # caches it.
    table = load_taxpasta_table(main_dir, TAXPASTA_TOP_N)
    names = name_by_taxid(main_dir) if table is not None else {}
    reports = pipeline_reports(main_dir)
    return ReportsView(
        performance=performance_view(load_realtime_stats(main_dir)),
        taxpasta=taxpasta_view_of(table, names),
        assembly=assembly_view(main_dir, enabled),
        pipeline_reports=reports,
        pipeline_reports_note=pipeline_reports_note(reports),
        multiqc_key=multiqc_key_of(reports))
