"""
HTML Report Generator for Nanometa Live.

Produces self-contained HTML reports with inline Plotly charts,
suitable for offline viewing, printing, and archival.
"""

import json
import logging
import os
import shutil
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

import pandas as pd

from nanometa_live.core.config.threat_levels import threat_legend
from nanometa_live.core.export.acknowledgement_section import (
    acknowledgement_section, summary_of,
)
from nanometa_live.core.export.dashboard_alerts import dashboard_alerts
from nanometa_live.core.export.run_status import (
    read_final_run_status, unreadable_report_rows,
)
from nanometa_live.core.utils.assembly_loader import (
    load_assembly_decisions, load_assembly_stats)
from nanometa_live.core.export.report_charts import build_charts
from nanometa_live.core.export.raw_copy import copy_raw_files
from nanometa_live.core.export.report_folder import new_report_folder
# Re-exported: callers import these from here (plan 4c, Task 2).
from nanometa_live.core.export.report_inputs import (  # noqa: F401
    NO_REPORT_READ,
    REQUEST_WITHOUT_WATCHLIST,
    SNAPSHOT_NOT_READ,
    ExportCancelled,
    WatchlistInput,
    not_screened_sentence,
    screen_failed_sentence,
    unscreened,
)
from nanometa_live.core.export.watchlist_screen import (
    EntryRowResolver, counted_rows, detection_counts, order_and_label_by_threat,
    resolve_mapping_collection, split_negative_controls)
from nanometa_live.core.utils.attribution import is_negative_control
from nanometa_live.core.utils.classification_loaders import load_kraken_data
from nanometa_live.core.utils.qc_loaders import get_qc_stats
from nanometa_live.core.utils.sample_detector import (
    get_available_samples,
    get_sample_file_mapping,
    resolve_analysis_directory,
)
from nanometa_live.app.tabs.dashboard_helpers import DEFAULT_LOW_READ_FLOOR
from nanometa_live.app.utils.callback_helpers import get_classification_stats

logger = logging.getLogger(__name__)

# Plotly CDN version to embed (minified JS is fetched at build time or bundled)
from nanometa_live.core.export.report_charts import find_local_plotly_js  # noqa: E402

_PLOTLY_CDN_URL = "https://cdn.plot.ly/plotly-2.35.2.min.js"

# The raw-copy constants live in raw_copy.py since plan 4c; re-exported so
# their old names keep working.
from nanometa_live.core.export.raw_copy import (  # noqa: E402,F401
    DEFAULT_MAX_RAW_BYTES as _DEFAULT_MAX_RAW_BYTES,
    IGNORE_SIDECARS as _IGNORE_SIDECARS,
    RAW_SUBDIRS as _RAW_SUBDIRS,
)


def _alert_threshold(entry: Any) -> int:
    """The entry's own alert threshold, defaulting to 1 read."""
    try:
        return int(getattr(entry, "alert_threshold", 1) or 1)
    except (TypeError, ValueError):
        return 1


class ReportGenerator:
    """Generate self-contained HTML reports from nanometanf results."""

    def __init__(self, results_dir: str, config: Dict[str, Any]):
        self.results_dir = resolve_analysis_directory(results_dir)
        # The session's folder as it is: its alerts are acknowledged there.
        self._session_dir = results_dir
        self.config = config
        self._plotly_js: Optional[str] = None
        # Set by generate(); None until then, which _screen_watchlist reads
        # as "no watchlist was handed in" (never a reason to load one).
        self._watchlist: Optional[WatchlistInput] = None
        self._progress_cb: Optional[Callable[[int, str], Any]] = None
        self.watchlist_screen_error: Optional[str] = None
        # The taxid mappings the screen resolved its rows by.
        self._mappings: Optional[Any] = None
        # Set by the screen when watched entries were active and no Kraken2
        # report was read (S-I1 of the final review of plan 4c).
        self._no_report_read = False

    @property
    def unscreened(self) -> Tuple[Optional[str], Optional[str]]:
        """``(cause, note)`` of the last ``generate`` that screened nothing
        for a reason (``report_inputs.unscreened``), else ``(None, None)``.
        Every caller states the note as the report does."""
        load_error = self._watchlist.load_error if self._watchlist else None
        return unscreened(load_error, self.watchlist_screen_error,
                          self._no_report_read)

    def generate(
        self, output_dir: str, *,
        watchlist: WatchlistInput,
        samples: Optional[List[str]] = None,
        include_raw: bool = True,
        progress_cb: Optional[Callable[[int, str], Any]] = None,
        new_subfolder: bool = True,
    ) -> Path:
        """
        Generate complete export: HTML report + raw files + metadata.

        Args:
            output_dir: The folder the operator chose. Each export writes a
                new subfolder of it, ``nanometa_report_<stamp>`` (with
                ``_2``, ``_3``, ... when taken), so an earlier export is never
                overwritten (plan 4c, decision 1).
            watchlist: The watchlist to screen, handed in by the caller
                (``WatchlistInput.from_manager`` in the main process,
                ``from_snapshot`` in a Dash worker). A ``load_error`` makes
                the report read NOT SCREENED and state the reason.
            samples: Specific samples to include, or None for all.
            include_raw: Whether to copy raw result files.
            progress_cb: Optional ``cb(percent, label)`` at stage
                boundaries, once per raw subfolder copied and at most every
                ``_COPY_PROGRESS_INTERVAL_S`` while files are copied. Raising
                ``ExportCancelled`` from it cancels the export; any other
                failure of the callback never fails the export.
            new_subfolder: False writes into ``output_dir`` itself; used by
                the automatic run-end report and the CLI, whose
                ``<results>/report/report.html`` the Reports page lists.

        Returns:
            Path to the generated report.html file.

        A cancelled or failed export removes the subfolder it created and
        re-raises.
        """
        self._watchlist = watchlist
        self._progress_cb = progress_cb

        if new_subfolder:
            output_path = new_report_folder(Path(output_dir), datetime.now())
        else:
            output_path = Path(output_dir)
            output_path.mkdir(parents=True, exist_ok=True)
        try:
            return self._generate_into(
                output_path, samples=samples, include_raw=include_raw)
        except BaseException:
            if new_subfolder:
                shutil.rmtree(output_path, ignore_errors=True)
            raise
        finally:
            self._progress_cb = None

    def _report(self, percent: int, label: str) -> None:
        """Call the progress callback; only ``ExportCancelled`` escapes."""
        cb = getattr(self, "_progress_cb", None)
        if cb is None:
            return
        try:
            cb(percent, label)
        except ExportCancelled:
            raise
        except Exception:
            logger.debug("export progress callback failed", exc_info=True)

    def _generate_into(
        self, output_path: Path, *, samples: Optional[List[str]],
        include_raw: bool,
    ) -> Path:
        _report = self._report

        # Discover samples
        _report(5, "Discovering samples...")
        all_samples = get_available_samples(self.results_dir)
        if samples:
            selected_samples = [s for s in samples if s in all_samples and s != "All Samples"]
        else:
            selected_samples = [s for s in all_samples if s != "All Samples"]

        if not selected_samples:
            selected_samples = [None]  # Aggregated view only

        # Raw files are copied BEFORE the Pipeline Reports links below are
        # built, and the links are derived from what actually landed under
        # raw/ rather than from a bare include_raw bool. Previously the
        # links were built first (in _collect_data) and the copy ran
        # afterward: a size-cap skip or a partial subdir failure left
        # "Pipeline Reports" hrefs pointing at a raw/ tree that was never
        # created (or missing that one subdir), with nothing in the HTML to
        # explain the 404s. See _copy_raw_files_verbose / raw_skip_reason.
        raw_files_included: List[str] = []
        raw_skip_reason: Optional[str] = None
        if include_raw:
            _report(10, "Copying raw result files (the long stage; up to "
                        "the configured size cap)...")
            raw_files_included, raw_skip_reason = self._copy_raw_files_verbose(
                str(output_path)
            )

        _report(60, "Collecting classification, QC and watchlist data...")
        report_data = self._collect_data(
            selected_samples,
            include_raw=include_raw,
            copied_raw_subdirs=raw_files_included,
            raw_skip_reason=raw_skip_reason,
        )
        report_data["raw_files_included"] = raw_files_included

        # Build HTML
        _report(85, "Building the HTML report...")
        html_content = self._build_html_report(report_data)
        _report(95, "Writing report and metadata...")
        report_file = output_path / "report.html"
        report_file.write_text(html_content, encoding="utf-8")
        logger.info("Report written to %s", report_file)

        # Write metadata
        self._write_metadata(str(output_path), report_data)
        _report(100, "Done.")

        return report_file

    def _collect_data(
        self,
        samples: List[Optional[str]],
        include_raw: bool = True,
        copied_raw_subdirs: Optional[List[str]] = None,
        raw_skip_reason: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Collect all data needed for the report."""
        # Aggregated data. get_qc_stats already abstracts fastp/seqkit (the two
        # are mutually exclusive), so a separate fastp-only summary is dropped.
        kraken_all = load_kraken_data(self.results_dir, None)
        qc_all = get_qc_stats(self.results_dir, None)

        # Classification summary from aggregated kraken
        classified, unclassified = self._get_classification_counts(kraken_all)

        # Per-sample kraken frames are loaded up front so the watchlist screen
        # can attribute each hit to the samples it came from. An aggregate-only
        # screen tells the operator a pathogen is present but not where.
        sample_frames = {
            sample: load_kraken_data(self.results_dir, sample)
            for sample in samples if sample is not None
        }

        # Watchlist screening, severity-ordered with shared labels attached.
        watched_results = self._screen_watchlist(kraken_all, sample_frames)
        order_and_label_by_threat(watched_results)

        # Alerts (pathogen + QC) from the post-run watchlist screen and QC stats.
        alerts = self._collect_alerts(qc_stats=qc_all, watched_results=watched_results)

        pipeline_reports = self._pipeline_report_links(
            include_raw, copied_raw_subdirs)

        per_sample = self._per_sample_data(samples, sample_frames)

        return {
            # Timezone-aware local timestamp (carries the UTC offset) so an
            # archived report is unambiguous about when it was generated.
            "generated_at": datetime.now().astimezone().isoformat(),
            "results_dir": self.results_dir,
            "config": {
                k: v for k, v in self.config.items()
                if isinstance(v, (str, int, float, bool, type(None)))
            },
            "sample_count": len([s for s in samples if s is not None]),
            "samples": [s for s in samples if s is not None],
            "classified_total": classified,
            "unclassified_total": unclassified,
            # Read depth for the decision banner's INSUFFICIENT READS gate.
            # The floor is anchored to min_reads_for_validation so the report
            # and the dashboard agree on what counts as too shallow to call a
            # negative; see dashboard_helpers.select_verdict.
            "total_reads": classified + unclassified,
            "low_read_floor": self._low_read_floor(),
            "qc_summary": qc_all,
            "watched_results": watched_results,
            "detection_counts": detection_counts(watched_results),
            "acknowledgements": self._acknowledgements(
                kraken_all, watched_results),
            "threat_legend": threat_legend(),
            "alerts": alerts,
            "per_sample": per_sample,
            "pipeline_reports": pipeline_reports,
            "unreadable_reports": unreadable_report_rows(kraken_all),
            "raw_skip_reason": raw_skip_reason,
            # Why nothing was screened, when the watchlist could not be read
            # or the screen itself failed (plan 4c, E1). The template states
            # it beside NOT SCREENED, summary.json carries it.
            "watchlist_load_error": (self._watchlist.load_error
                                     if self._watchlist else None),
            "watchlist_screen_error": self.watchlist_screen_error,
            "not_screened_note": self.unscreened[1],
            **self._assembly_data(),
            # Run health (round 3): every verdict surface says the same
            # thing -- see core/export/run_status.py.
            **read_final_run_status(self.results_dir),
        }

    def _acknowledgements(self, kraken_all, watched_results):
        """The section, with the alerts the Dashboard has on this data."""
        alerts = dashboard_alerts(
            getattr(self._watchlist, "entries", None), kraken_all,
            self._mappings) if watched_results else ()
        return acknowledgement_section(
            self._session_dir, watched_results, alerts=alerts,
            now=datetime.now())

    def _pipeline_report_links(
        self, include_raw: bool, copied_raw_subdirs: Optional[List[str]],
    ) -> List[Dict[str, str]]:
        """Pipeline reports (MultiQC, Nextflow) -- linked only for subdirs
        that were ACTUALLY copied under raw/ (copied_raw_subdirs), not merely
        "include_raw was requested". A report whose top-level subdir (e.g.
        multiqc/, pipeline_info/) was skipped by the size cap or failed to
        copy would otherwise get a link that 404s with no explanation."""
        if not include_raw:
            return []
        from nanometa_live.core.utils.reports_loader import export_report_links
        copied_set = set(copied_raw_subdirs or [])
        return [
            {"label": r["label"], "href": f"raw/{r['relpath']}"}
            for r in export_report_links(self.results_dir)
            if r["relpath"].split("/", 1)[0] in copied_set
        ]

    def _assembly_data(self) -> Dict[str, Any]:
        """What assembly produced, and what it declined and why.

        Absent from this report entirely until the 2026-09-03 assembly audit,
        so an exported run said nothing about a step the operator switched on.
        """
        return {
            "assembly": load_assembly_stats(self.results_dir),
            "assembly_decisions": load_assembly_decisions(self.results_dir),
        }

    def _low_read_floor(self) -> int:
        """Reads below which a negative result has not been earned.

        Anchored to ``min_reads_for_validation`` so the report and the
        dashboard agree on what counts as too shallow to call an absence; see
        dashboard_helpers.select_verdict.
        """
        return int(
            self.config.get("min_reads_for_validation") or DEFAULT_LOW_READ_FLOOR
        )

    def _get_classification_counts(self, df: pd.DataFrame):
        """Classified/unclassified read counts via the canonical helper.

        Delegates to ``get_classification_stats`` (root.cumul_reads +
        unclassified.cumul_reads) rather than re-deriving the counts. The old
        local fallback summed the per-rank ``reads`` column, which collapses to
        zero in the degenerate single-read case where every read is parked at
        root -- the exact pattern CLAUDE.md warns against.
        """
        classified, unclassified, _rate = get_classification_stats(df)
        return classified, unclassified

    def _per_sample_data(self, samples, sample_frames) -> Dict[str, Any]:
        """Per-sample classification counts, QC, organisms and subspecies.

        Subspecies are collected into their OWN list rather than merged into
        ``organisms``: ranking a species against its own children reads as
        double counting even though each row's percentage is correct alone.
        The list is empty on databases that do not resolve below species, and
        the template omits the section entirely in that case.
        """
        # ``_manifest.json`` PREDICTS output files from the sample list and
        # active tools; it does not verify them (bin/write_manifest.py runs
        # in its own work dir and cannot see the publishDir). A sample whose
        # QC/Kraken2 stage failed -- absorbed by conf/error_isolation.config
        # -- is listed exactly like a healthy one. The dashboard's sample
        # selector compensates by comparing available-samples against the
        # on-disk file mapping; the export had no equivalent, so a failed
        # barcode rendered as an ordinary "clean" sample (0 reads, 0
        # organisms) in the archived artifact with nothing to distinguish it
        # from a genuine negative.
        file_mapping = get_sample_file_mapping(self.results_dir)

        per_sample: Dict[str, Any] = {}
        for sample in samples:
            if sample is None:
                continue
            sample_kraken = sample_frames[sample]
            sample_qc = get_qc_stats(self.results_dir, sample)
            s_classified, s_unclassified = self._get_classification_counts(
                sample_kraken
            )
            per_sample[sample] = {
                "classified": s_classified,
                "unclassified": s_unclassified,
                "qc": sample_qc,
                "organisms": self._extract_organisms(sample_kraken)[:20],
                "subspecies": self._extract_organisms(
                    sample_kraken, ranks=("S1", "S2", "S3"),
                )[:20],
                "attempted_no_output": not file_mapping.get(sample),
            }
        return per_sample

    def _extract_organisms(
        self, df: pd.DataFrame, max_n: int = 20, ranks: tuple = ("S",),
    ) -> List[Dict[str, Any]]:
        """Extract the top organisms at the given rank(s).

        Species rank (``S``) only by default: the previous S+G filter
        double-counted, since a genus row's reads already include its species'
        reads. Abundance is read from Kraken2's own ``%`` column (the
        authoritative per-clade fraction of total reads) -- the prior
        reads/sum(reads) used the per-rank ``reads`` column as denominator,
        which over-states abundance and can push the listed values past 100%.

        ``ranks`` exists so subspecies can be listed in their OWN table.
        Mixing them into this one would rank a species against its own
        children -- F. tularensis at 99.87% beside F. t. holarctica at 64% --
        which reads as double counting even though each row's percentage is
        correct on its own.
        """
        if df.empty or "rank" not in df.columns:
            return []
        wanted = {str(r).strip() for r in ranks}
        species = df[df["rank"].astype(str).str.strip().isin(wanted)].copy()
        if species.empty:
            return []
        # Sorted on the CLADE count, which is what the shown abundance
        # measures: sorting on the per-rank ``reads`` column put
        # *F. tularensis* at 60% of the run below *E. coli* at 2%, and off
        # the end of head(20) (audit 2026-11-06, finding 21).
        sort_col = "cumul_reads" if "cumul_reads" in species.columns else "reads"
        species = species.sort_values(sort_col, ascending=False).head(max_n)

        if "%" in species.columns:
            abundance = species["%"].fillna(0).astype(float)
        elif "fraction_total_reads" in species.columns:
            abundance = species["fraction_total_reads"].fillna(0).astype(float) * 100
        else:
            # Last resort: fraction of total (classified + unclassified) reads.
            classified, unclassified, _rate = get_classification_stats(df)
            total = classified + unclassified
            abundance = (species["reads"].astype(float) / total * 100) if total > 0 else 0.0
        species["_abundance"] = abundance

        results = []
        for _, row in species.iterrows():
            results.append({
                "name": str(row["name"]).strip(),
                "taxid": int(row["taxid"]),
                "reads": int(row["reads"]),
                "rank": str(row["rank"]).strip(),
                "abundance": round(float(row["_abundance"]), 2),
            })
        return results

    def _attribute_entry_to_samples(
        self,
        sample_frames: Dict[str, pd.DataFrame],
        resolver: EntryRowResolver,
        entry: Any,
    ) -> List[Dict[str, Any]]:
        """Per-sample read counts for one watchlist entry, highest first.

        Each row carries ``is_negative_control`` so ``_screen_watchlist`` can
        split declared controls out of the triggering-sample list without a
        second pass over the frames -- see the "Negative controls" contract
        in CLAUDE.md, mirrored here from ``core.utils.attribution`` (the same
        resolver the dashboard's verdict banner uses).
        """
        rows: List[Dict[str, Any]] = []
        for sample, df in (sample_frames or {}).items():
            if df is None or df.empty:
                continue
            matched = resolver.rows_for(df, entry)
            if matched.empty:
                continue
            read_col = "cumul_reads" if "cumul_reads" in df.columns else "reads"
            reads = int(matched[read_col].sum())
            if reads <= 0:
                continue
            classified, unclassified, _rate = get_classification_stats(df)
            total = classified + unclassified
            rows.append({
                "sample": sample,
                "reads": reads,
                "abundance": round((reads / total * 100) if total > 0 else 0, 3),
                "is_negative_control": is_negative_control(sample, self.config),
            })
        rows.sort(key=lambda r: r["reads"], reverse=True)
        return rows

    def _screen_watchlist(
        self,
        kraken_df: pd.DataFrame,
        sample_frames: Optional[Dict[str, pd.DataFrame]] = None,
    ) -> List[Dict[str, Any]]:
        """Screen kraken results against the watchlist handed to ``generate``.

        Emits one row per active entry (detected and not) so the report's
        Watched Organisms table and decision banner reflect the full screen.
        Each detected row carries a ``samples`` breakdown so the archived
        artifact says which barcode a hit came from, not just that the run
        contained it.

        The entries are ``self._watchlist.entries`` (``Dict[key,
        WatchlistEntry]``). This method never reads the process's
        ``WatchlistManager``: the caller decides which watchlist the report
        screens, the one the Dashboard's verdict screens (plan 4c, decision
        8). A ``load_error`` returns no rows, and ``_collect_data`` states
        the reason. A failure of the screen itself is recorded in
        ``watchlist_screen_error`` and stated the same way, rather than
        leaving an unexplained NOT SCREENED.
        """
        results: List[Dict[str, Any]] = []
        self.watchlist_screen_error = None
        self._no_report_read = False
        watchlist = self._watchlist
        if watchlist is None or watchlist.load_error or not watchlist.entries:
            return results
        try:
            active_entries = watchlist.entries

            if kraken_df.empty:
                # Entries were active and nothing was read: the template's
                # NOT SCREENED says so through not_screened_note, not as
                # "no watchlist was active".
                self._no_report_read = True
                return results

            # Denominator is total reads (classified + unclassified), matching
            # the dashboard tiles -- not the per-rank reads column.
            classified, unclassified, _rate = get_classification_stats(kraken_df)
            total = classified + unclassified
            read_col = "cumul_reads" if "cumul_reads" in kraken_df.columns else "reads"

            # One resolver per screen: it carries the taxid mapping and a
            # prebuilt matcher index (see core/export/watchlist_screen.py).
            entries = list(active_entries.values())
            self._mappings = resolve_mapping_collection(self.config)
            resolver = EntryRowResolver(
                entries,
                [kraken_df, *(sample_frames or {}).values()],
                self._mappings,
            )

            for entry in entries:
                row = self._screen_watchlist_entry(
                    entry, kraken_df, sample_frames, read_col, total,
                    resolver,
                )
                if row is not None:
                    results.append(row)

        except Exception as e:
            logger.exception("Could not screen watchlist: %s", e)
            self.watchlist_screen_error = f"{type(e).__name__}: {e}"
            return []

        return results

    def _screen_watchlist_entry(
        self,
        entry: Any,
        kraken_df: pd.DataFrame,
        sample_frames: Optional[Dict[str, pd.DataFrame]],
        read_col: str,
        total: int,
        resolver: EntryRowResolver,
    ) -> Optional[Dict[str, Any]]:
        """Screen ONE watchlist entry against ``kraken_df``; return its report
        row, or ``None`` on failure.

        Isolated per entry on purpose: one malformed entry (missing field,
        bad type, a pandas error on its rows) must cost only that entry, not
        abort ``_screen_watchlist``'s loop. With the whole loop in one try, a
        single bad entry blanked the screen for every organism and the
        report rendered a false "NOT SCREENED" -- while a true positive
        later in iteration order was dropped.
        """
        try:
            threat = entry.threat_level
            threat_level = threat.value if hasattr(threat, "value") else str(threat)
            threshold = _alert_threshold(entry)

            matched = resolver.rows_for(kraken_df, entry)

            reads = int(matched[read_col].sum()) if not matched.empty else 0
            abundance = (reads / total * 100) if total > 0 else 0
            per_sample = (
                self._attribute_entry_to_samples(
                    sample_frames, resolver, entry
                ) if reads > 0 else []
            )

            return {
                "name": entry.name,
                "taxid": entry.taxid,
                "db_taxid": entry.db_taxid,
                "threat_level": threat_level,
                # The entry's operational guidance, as the dashboard's
                # pathogen modal shows it (2026-08-17 storage audit).
                "action_required": getattr(entry, "action_required", "") or "",
                "reads": reads,
                "counted_rows": counted_rows(matched),
                "abundance": round(abundance, 3),
                "detected": reads > 0,
                # Clears the ENTRY's own alert threshold, which is what
                # decides ACTION REQUIRED on the dashboard; the banner
                # alarmed on one read where the dashboard said MONITORING
                # (finding 36). A below-threshold hit is still reported.
                "above_threshold": reads >= threshold,
                "alert_threshold": threshold,
                "samples": per_sample,
                **split_negative_controls(per_sample),
            }
        except Exception:
            logger.exception(
                "Could not screen watchlist entry %r; the remaining "
                "entries are still screened",
                getattr(entry, "name", entry),
            )
            return None

    def _collect_alerts(self, qc_stats=None, watched_results=None) -> List[Dict[str, Any]]:
        """Generate the report's alerts from the post-run state.

        Previously called a non-existent ``get_alert_engine().get_active_alerts()``
        -- the AttributeError was swallowed, so every exported report had an empty
        Alerts section. Use the real ``generate_alerts(status, samples, ...)`` API
        with the data the report already has: QC stats and the watchlist screen
        (so pathogen + QC alerts surface). An export has no live backend status or
        per-sample stream, so those are passed empty. Degrades to [] on any
        problem -- alerts are a secondary section.
        """
        try:
            from nanometa_live.core.utils.alert_engine import get_alert_engine
            engine = get_alert_engine()
            watched_results = watched_results or []
            detected = [
                {"name": w.get("name"), "taxid": w.get("taxid"), "reads": w.get("reads", 0)}
                for w in watched_results if w.get("detected")
            ]
            watched_species = [
                {"name": w.get("name"), "taxid": w.get("taxid"),
                 "threat_level": w.get("threat_level")}
                for w in watched_results
            ]
            return engine.generate_alerts(
                {}, [], qc_stats=qc_stats,
                detected_organisms=detected, watched_species=watched_species,
            )
        except Exception as e:  # noqa: BLE001 -- alerts are best-effort
            logger.debug("Could not generate alerts for report: %s", e, exc_info=True)
            return []

    def _get_plotly_js(self) -> str:
        """Get Plotly.js source for inline embedding (see report_charts)."""
        if self._plotly_js is None:
            self._plotly_js = find_local_plotly_js(
                offline_mode=bool(self.config.get("offline_mode")))
        return self._plotly_js

    def _build_html_report(self, data: Dict[str, Any]) -> str:
        """Build self-contained HTML string from collected data."""
        from jinja2 import Environment, FileSystemLoader

        template_dir = os.path.join(os.path.dirname(__file__), "templates")
        env = Environment(
            loader=FileSystemLoader(template_dir),
            autoescape=True,
        )
        env.filters["format_number"] = lambda v: f"{v:,}" if isinstance(v, (int, float)) else str(v)
        env.filters["format_pct"] = lambda v: f"{v:.1f}%" if isinstance(v, (int, float)) else str(v)
        from nanometa_live.core.utils.sample_labels import display_sample_name
        env.filters["sample_label"] = lambda v: display_sample_name(str(v))

        template = env.get_template("report.html")

        # Build Plotly figures as JSON
        charts = self._build_charts(data)

        # Get plotly.js for embedding. Only reference the CDN when a local
        # bundle is unavailable AND we are not offline -- an offline report
        # that points at a CDN just fails to load with a dangling request.
        plotly_js = self._get_plotly_js()
        use_cdn = (not plotly_js) and not self.config.get("offline_mode")

        # Serialize charts dict to JSON for embedding in template script.
        # The template embeds this with ``| safe`` inside a <script> element,
        # and json.dumps does not escape "/": a string in the chart payload
        # containing the literal "</script>" (a sample or organism name --
        # watchlist YAML upload is an external-input path) terminates the
        # script element at the HTML-parser level and any following markup
        # executes in the reader's browser. Escaping "</" as "<\/" is a
        # JSON-transparent HTML-breakout guard: identical data, no parseable
        # close tag.
        charts_json = json.dumps(charts).replace("</", "<\\/")

        return template.render(
            data=data,
            charts=charts_json,
            plotly_js_inline=plotly_js,
            plotly_cdn_url=_PLOTLY_CDN_URL if use_cdn else "",
            generated_at=data["generated_at"],
            app_name="Nanometa Live",
        )

    def _build_charts(self, data: Dict[str, Any]) -> Dict[str, str]:
        """Build all Plotly charts and serialize to JSON.

        Delegates to ``report_charts.build_charts`` -- a pure function with
        no instance state -- split out during the 2026-08-16 code-size
        remediation. Kept as an instance method (rather than calling the
        module function directly from ``_build_html_report``) so existing
        callers can still monkeypatch it per-instance, as
        ``TestChartJsonCannotBreakOutOfScript`` does.
        """
        return build_charts(data)

    def _copy_raw_files_verbose(self, output_dir: str) -> Tuple[List[str], Optional[str]]:
        """Copy raw result subdirs into ``output_dir/raw/``; see
        ``raw_copy.copy_raw_files``. Returns ``(copied, skip_reason)``."""
        return copy_raw_files(
            self.results_dir, self.config, output_dir, self._report)

    def _copy_raw_files(self, output_dir: str) -> List[str]:
        """Copy raw result subdirs into ``output_dir/raw/``.

        Returns the list of subdirs actually copied. Thin wrapper over
        ``_copy_raw_files_verbose`` for callers (and existing tests) that
        only need the copied list, not the skip reason.
        """
        return self._copy_raw_files_verbose(output_dir)[0]
    def _write_metadata(self, output_dir: str, data: Dict[str, Any]):
        """Write summary.json and metadata.json."""
        # summary.json - machine-readable results summary
        summary = {
            "generated_at": data["generated_at"],
            "sample_count": data["sample_count"],
            "samples": data["samples"],
            "classified_reads": data["classified_total"],
            "unclassified_reads": data["unclassified_total"],
            "total_reads": data["classified_total"] + data["unclassified_total"],
            "classification_rate": (
                round(data["classified_total"] / max(1, data["classified_total"] + data["unclassified_total"]) * 100, 2)
            ),
            "watched_species_detected": [
                w for w in data.get("watched_results", []) if w.get("detected")
            ],
            "alert_acknowledgements": summary_of(data.get("acknowledgements")),
            "alert_count": len(data.get("alerts", [])),
            "qc_source": data.get("qc_summary", {}).get("source", "none"),
            # Why the watchlist was not screened, or None (plan 4c, E1).
            "watchlist_load_error": data.get("watchlist_load_error"),
            "watchlist_screen_error": data.get("watchlist_screen_error"),
        }

        summary_path = os.path.join(output_dir, "summary.json")
        with open(summary_path, "w", encoding="utf-8") as f:
            json.dump(summary, f, indent=2, default=str)

        # metadata.json - run configuration and provenance
        metadata = {
            "generated_at": data["generated_at"],
            "generator": "Nanometa Live Report Generator",
            "results_directory": data["results_dir"],
            "config": data.get("config", {}),
            "qc_summary": {
                k: v for k, v in data.get("qc_summary", {}).items()
                if isinstance(v, (str, int, float, bool, type(None)))
            },
            "watchlist_entries": len(data.get("watched_results", [])),
            "watchlist_load_error": data.get("watchlist_load_error"),
            "watchlist_screen_error": data.get("watchlist_screen_error"),
            "alerts": data.get("alerts", []),
            "raw_files_included": data.get("raw_files_included", []),
            # Explicit record of a size-cap or partial-copy skip so a reader
            # of this sidecar (not just the HTML) can tell "raw/ is missing
            # on purpose, here's why" apart from "the export is broken".
            "raw_skip_reason": data.get("raw_skip_reason"),
        }

        metadata_path = os.path.join(output_dir, "metadata.json")
        with open(metadata_path, "w", encoding="utf-8") as f:
            json.dump(metadata, f, indent=2, default=str)

        logger.info("Metadata written to %s", output_dir)
