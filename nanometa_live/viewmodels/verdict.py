"""Verdict view model.

Gathers the inputs of the safety-critical verdict (ACTION REQUIRED, ALL
CLEAR, NOT SCREENED and the other states) from the configuration, the
backend status and the results tree, hands the state choice to the pure
``select_verdict`` and, for ACTION REQUIRED, attributes each detection to
the samples that carry it. The Dash verdict banner and the HTTP API call
this one function, so the two cannot disagree about the same run.
"""
import logging
import os
from collections import Counter
from dataclasses import dataclass, field
from typing import Any, Dict, List, Literal, Mapping, Optional, Tuple

from nanometa_live.app.tabs.dashboard_helpers import (
    DEFAULT_LOW_READ_FLOOR,
    _check_pathogens_both,
    _classify_dangerous,
    _get_active_watchlist_entries,
    _species_df_to_organisms,
    _species_discovery_df,
    augment_attribution_for_unresolved,
    select_verdict,
    unmeasured_samples,
)
from nanometa_live.app.tabs.screened_rows import above_species_organisms
from nanometa_live.app.tabs.verdict_states import VerdictDescriptor
from nanometa_live.app.utils.batch_progress import batch_progress
from nanometa_live.app.utils.callback_helpers import (
    get_classification_stats,
)
from nanometa_live.app.utils.organisms_memo import get_per_sample_organisms_cached
from nanometa_live.app.utils.outdir_resolution import resolve_outdir_for_fingerprint
from nanometa_live.core.export.run_status import split_failed_tasks
from nanometa_live.core.utils.attribution import (
    PathogenAttribution,
    build_pathogen_attribution,
)
from nanometa_live.core.parsers.blast_validation_parser import get_validation_parser
from nanometa_live.core.utils.classification_loaders import (
    load_kraken_data, unreadable_reports_of,
)
from nanometa_live.core.utils.staleness import stale_sample_count
from nanometa_live.core.workflow.confirmation_settings import confirmation_off

logger = logging.getLogger(__name__)


def batch_progress_verdict_clause(results_dir: Optional[str]) -> Optional[str]:
    """The verdict subtitle's own words for chunked batch progress, or None.

    A clause, not a state: a detection still renders ACTION REQUIRED while
    some barcodes have more chunks to come. Wrapped so a transient read
    never breaks the safety-critical banner (matches the header's guard).
    """
    if not results_dir:
        return None
    try:
        p = batch_progress(results_dir)
        if p.preliminary or p.pending:
            n = len(p.preliminary) + len(p.pending)
            if p.ended_early:
                # The run is over; nothing is classifying any more. The
                # stopped/error clause beside this one says why.
                return f"{n} of {len(p.planned)} barcodes not fully classified"
            return (
                f"preliminary: {n} of {len(p.planned)} barcodes still classifying"
            )
    except Exception:
        pass
    return None


def classified_before_stop(results_dir: Optional[str]) -> bool:
    """Whether a chunked batch run's plan shows every barcode classified.

    Read for a stopped run only: a Stop during confirmation testing leaves
    complete counts, and the verdict must not call them partial. A chunk
    whose reads QC removed writes no report, so such a run reads False,
    the cautious direction. False without a plan (real time, chunking off).
    """
    if not results_dir:
        return False
    try:
        p = batch_progress(results_dir)
        return bool(p.planned) and not p.preliminary and not p.pending
    except Exception:
        return False


def resolve_samples(main_dir: Optional[str],
                    available_samples: Optional[List[str]]) -> Optional[List[str]]:
    """Resolve available_samples, detecting directly if needed."""
    if not available_samples or available_samples == ["All Samples"]:
        from nanometa_live.core.utils.sample_detector import get_available_samples as detect_samples
        if main_dir and os.path.isdir(main_dir):
            return detect_samples(main_dir)
    return available_samples



#: What the banner says when per-sample attribution was attempted and did
#: not resolve: an unattributed positive must not read like a positive with
#: nothing to say about its samples. The Dash banner
#: (``dashboard_helpers._attribution_children``) and the API's
#: ``VerdictView.attribution_failed_note`` both use it.
ATTRIBUTION_FAILED_NOTE = (
    "Sample attribution unavailable \u2014 see the Organisms tab for "
    "per-sample counts.")

@dataclass(frozen=True)
class VerdictResult:
    """The verdict and what the banner renders beside it.

    ``main_dir`` is the results directory the verdict was gathered from.
    The attribution fields are set only when the descriptor asks for
    attribution (ACTION REQUIRED).
    """
    descriptor: VerdictDescriptor
    main_dir: str
    total_sample_count: Optional[int] = None
    triggering_pathogens: Optional[List[str]] = None
    triggering_attribution: Optional[List[PathogenAttribution]] = None
    attribution_failed: bool = False
    attribution_note: Optional[str] = None
    #: Sequences analysed in the verdict's "All Samples" load (root plus
    #: unclassified); None when that load gave no rows or failed. The
    #: Organisms page of the API states it for all samples, so the page and
    #: the Dashboard state one figure.
    total_reads: Optional[int] = None
    #: Sample -> how many of its reports the verdict's load could not read.
    #: The sample list of the API takes it from here.
    unreadable_by_sample: Dict[str, int] = field(default_factory=dict)
    #: The watchlist hits above threshold the verdict was decided on,
    #: threat-sorted. The alert panel is built from these
    #: (``viewmodels.alerts.gather_alert_panel``) so the matching is not
    #: run a second time. Per-call copies of the matcher's memo; read-only
    #: for every consumer.
    dangerous: Tuple[Dict[str, Any], ...] = ()
    #: The hits below their entry's alert threshold from the same matching
    #: pass. The alert panel's attribution looks at these too, as the Dash
    #: panel does; no card is built from them. Read-only, as above.
    subthreshold: Tuple[Dict[str, Any], ...] = ()


def _unreadable_summary(entries) -> str:
    """One line naming the reports that could not be read, and why."""
    first = entries[0]
    if len(entries) == 1:
        return f"the report of {first.sample} {first.reason}"[:200]
    samples = sorted({e.sample for e in entries})
    names = ", ".join(samples[:3])
    if len(samples) > 3:
        names += f", +{len(samples) - 3} more"
    return (f"{len(entries)} reports of {names}; the first "
            f"{first.reason}")[:240]


def gather_verdict(*, config: Optional[Mapping[str, Any]],
                   status: Optional[Mapping[str, Any]],
                   dir_seen: bool,
                   validation_has_results: bool,
                   available_samples: Optional[List[str]],
                   load_error_log_level: int = logging.ERROR) -> VerdictResult:
    """Gather the decision inputs, select the verdict and attribute it.

    ``dir_seen`` says whether this session has already read data from the
    results directory, so its absence now is an event rather than a
    directory that was never created. Never raises: a loader failure
    becomes RESULTS UNREADABLE (``load_failed``/``load_error``) and an
    attribution failure sets ``attribution_failed``. The loader failure is
    logged, with its traceback, at ``load_error_log_level``; the state hub,
    which retries every tick and logs a repeated failure once itself, passes
    DEBUG.
    """
    pipeline_running = status.get("running", False) if status else False

    # Run health, from the same backend-status the header pill reads.
    # A user-initiated Stop clears pipeline_status/errors in the
    # backend, so a deliberate stop can never trip the error state.
    pipeline_error = bool(
        status and status.get("pipeline_status") == "error"
    )
    pipeline_errors = (status or {}).get("errors") or []
    pipeline_error_detail = (
        str(pipeline_errors[-1]) if pipeline_errors else None
    )

    # A stopped run (operator Stop or the inactivity backstop) is
    # neither idle nor complete; round-4 H2 found it wearing the badge of
    # a run that never started.
    run_stopped = bool(status and status.get("stopped_run"))
    stop_reason = (status or {}).get("stop_reason")
    # Isolated task failures (errorStrategy ignore) drop their reads
    # from every count without stopping the run; say so (round-4 H20).
    # A failed confirmation check drops none.
    failed_tasks = split_failed_tasks(status or {}).losing_reads

    # ----------------------------------------------------------------
    # Gather the decision inputs (file I/O isolated to this block), then
    # delegate the safety-critical state choice to the pure
    # select_verdict() helper so the verdict logic stays unit-testable.
    # ----------------------------------------------------------------
    has_config = bool(config)
    main_dir = resolve_outdir_for_fingerprint(config)
    main_dir_available = bool(main_dir and os.path.isdir(main_dir))
    # A non-empty results fingerprint proves this session already read
    # data from the results dir; its absence NOW is an event (unmounted
    # volume, deleted folder), not idleness. Without the fingerprint
    # guard a never-created dir would false-positive on every boot.
    results_dir_lost = bool(
        main_dir and not main_dir_available
        and dir_seen
    )

    kraken_has_data = False
    unreadable: tuple = ()
    load_failed = False
    load_error: Optional[str] = None
    dangerous: List[Dict[str, Any]] = []
    subthreshold: List[Dict[str, Any]] = []
    n_watched = 0
    # None (not 0) means "depth unknown", which must not be treated as
    # "zero reads" -- the verdict keeps its previous behaviour then.
    total_reads: Optional[int] = None
    highest_alert_threshold: Optional[int] = None
    # Only touch disk when there is a configured, ready results directory.
    # The load also runs while the run is "starting": that state claims a
    # read of the results gave zero reads. Reading here is what tells an
    # unreadable report from an empty one (it used to be skipped, and an
    # unreadable report was shown as SCREENING IN PROGRESS).
    if has_config and main_dir_available:
        try:
            kraken_df = load_kraken_data(main_dir, "All Samples")
            # Reports that load wanted to use and could not open or parse.
            # The list comes with the frame, so it covers exactly the files
            # these counts are built from.
            unreadable = unreadable_reports_of(kraken_df)
            if not kraken_df.empty:
                species_df = _species_discovery_df(kraken_df)
                # The species rows, then the rows above species rank that a
                # watched family or genus counts (design of 2026-12-11).
                detected_organisms = (_species_df_to_organisms(species_df)
                                      + above_species_organisms(kraken_df))
                watched_species = _get_active_watchlist_entries(config)
                n_watched = len(watched_species)
                # Depth actually screened. A negative measured over almost
                # no reads is not a negative, and the verdict cannot tell
                # without being told: kraken_has_data only means the report
                # had rows.
                classified, unclassified, _rate = get_classification_stats(
                    kraken_df
                )
                total_reads = classified + unclassified
                # Self-calibrating to the operator's own watchlist: if the
                # sample is shallower than the highest threshold in play,
                # that organism could not have been called even if every
                # read were it.
                thresholds = [
                    int(w.get("alert_threshold") or 0)
                    for w in watched_species
                    if isinstance(w, dict)
                ]
                highest_alert_threshold = max(thresholds) if thresholds else None
                # One matching pass yields both sides. Sub-threshold hits
                # are shown rather than dropped: the threshold decides
                # whether a hit alarms, not whether it exists, and a green
                # banner over one is the worst answer available.
                dangerous, subthreshold = _check_pathogens_both(
                    detected_organisms, config
                )
                kraken_has_data = True
        except Exception as e:
            logger.log(load_error_log_level,
                       f"Error updating verdict banner: {e}", exc_info=True)
            # A load failure is its own state, RESULTS UNREADABLE: it
            # used to fall back to STANDBY, which rendered a running run
            # whose report could not be parsed as "nothing to do"
            # (field audit 2026-10-28, M1).
            load_failed = True
            load_error = f"{type(e).__name__}: {str(e)[:160]}"
            kraken_has_data = False
            dangerous = []
            subthreshold = []
            unreadable = ()

    # With nothing else readable an unreadable report is RESULTS UNREADABLE,
    # not "nothing classified yet"; with other reports readable the verdict
    # stands and says how many are missing from its counts.
    if unreadable and not kraken_has_data:
        load_failed = True
        load_error = _unreadable_summary(unreadable)

    # "Starting": the run is active and the read above counted nothing. It
    # is decided here, from that read, for every caller. The banner used to
    # take it from the dashboard's status cache, which a callback fired by
    # the same run-state change computes, so at a Start it could hold the
    # value from before the Start: with a results folder that did not exist
    # yet the banner then read STANDBY under a RUNNING header until
    # something else fired it (35 s, 2026-11-27) while the API, which
    # computed the flag itself, read SCREENING IN PROGRESS.
    starting = bool(pipeline_running and main_dir and not total_reads)

    descriptor = select_verdict(
        has_config=has_config,
        pipeline_running=pipeline_running,
        overall_status_starting=starting,
        main_dir_available=main_dir_available,
        kraken_has_data=kraken_has_data,
        dangerous=dangerous,
        subthreshold=subthreshold,
        n_watched=n_watched,
        validation_has_results=validation_has_results,
        confirmation_off=bool(
            main_dir and not validation_has_results
            and confirmation_off(main_dir, config or {})),
        total_reads=total_reads,
        highest_alert_threshold=highest_alert_threshold,
        # The operator's own "too thin to trust" figure. The Organisms
        # caveat and the exported report already read it; the banner used
        # to apply the module fallback, so lowering the config value made
        # the three disagree about the same run.
        low_read_floor=int(
            (config or {}).get("min_reads_for_validation")
            or DEFAULT_LOW_READ_FLOOR
        ),
        pipeline_error=pipeline_error,
        pipeline_error_detail=pipeline_error_detail,
        results_dir_lost=results_dir_lost,
        stale_samples=stale_sample_count(main_dir),
        unreadable_reports=len(unreadable),
        run_stopped=run_stopped,
        stop_reason=stop_reason,
        stopped_after_classification=(
            run_stopped and classified_before_stop(main_dir)),
        failed_tasks=failed_tasks,
        # What arrived versus what was declared (round-5 drills, C13):
        # the verdict's attribution names the pipeline's grouping.
        input_layout_mismatch=(status or {}).get("input_layout_mismatch"),
        batch_progress_clause=batch_progress_verdict_clause(main_dir),
        # Free space on the results volume, polled by the backend each
        # tick (field audit 2026-10-28, M3).
        disk_low=(status or {}).get("disk_low"),
        load_failed=load_failed,
        load_error=load_error,
    )

    # Per-sample attribution for the ACTION REQUIRED subhead (closes
    # P0-T02 from docs/audit-2026-04-28-throughput-ux.md). The per-sample
    # IO is shared via the loader cache + per-key parse lock, so this adds
    # minimal cost on top of the main aggregation above. Only ACTION
    # REQUIRED needs it -- the operator must know which barcode is hot.
    total_real_samples: Optional[int] = None
    triggering_pathogens: Optional[List[str]] = None
    triggering_attribution = None
    attribution_failed = False
    attribution_note: Optional[str] = None
    if descriptor.needs_attribution:
        critical, high_risk = _classify_dangerous(dangerous)
        # Name the pathogens above threshold (critical first), deduped.
        # In-memory only -- independent of the per-sample disk I/O below,
        # so the names render even if that attribution fails.
        seen_names: set = set()
        pathogen_names: List[str] = []
        for d in critical + high_risk:
            nm = d.get("name") or d.get("common_name")
            if nm and nm not in seen_names:
                seen_names.add(nm)
                annotation = d.get("annotation")
                label = f"{nm} ({annotation})" if annotation else nm
                # The database cannot separate these organisms, so the
                # banner must not name one as though it could. On a
                # biothreat panel the two can be different diseases --
                # GTDB merges Burkholderia mallei into pseudomallei, so
                # melioidosis would otherwise be announced as glanders.
                ambiguous = [a for a in (d.get("ambiguous_with") or []) if a]
                if ambiguous:
                    label += " or " + " or ".join(ambiguous)
                pathogen_names.append(label)
        triggering_pathogens = pathogen_names or None
        total_count = 0
        try:
            resolved_samples = resolve_samples(
                main_dir, available_samples or []
            )
            total_count = len(
                [s for s in resolved_samples if s != "All Samples"]
            )
            taxid_to_samples = get_per_sample_organisms_cached(
                main_dir, resolved_samples, config
            )
            # Keep each pathogen paired with its own samples: two
            # organisms in two different barcodes must not collapse into
            # one undifferentiated list.
            detections = critical + high_risk
            triggering_attribution = build_pathogen_attribution(
                detections, taxid_to_samples
            )

            # Second look for anything that resolved nothing. The
            # aggregate reaches an alert threshold by summing per-sample
            # counts that are individually under the discovery floor, so
            # a spread-thin select agent resolved no samples at all --
            # B. anthracis at 3/4/3 reads across three barcodes, called
            # ACTION REQUIRED and attributed to nobody (live realtime run,
            # 2026-09-01).
            augmented = augment_attribution_for_unresolved(
                main_dir, resolved_samples, detections,
                taxid_to_samples, config,
            )
            if augmented is not taxid_to_samples:
                triggering_attribution = build_pathogen_attribution(
                    detections, augmented
                )

            attribution_failed = not all(
                a.resolved for a in triggering_attribution
            )
            # A sample the loader could not read this poll is a gap in
            # the screen, not a clean barcode. Realtime detects a sample
            # as soon as its directory appears and rewrites its report
            # every batch, so the silence used to read as a negative.
            unread = unmeasured_samples(main_dir, resolved_samples, config)
            if unread:
                shown = ", ".join(unread[:3])
                if len(unread) > 3:
                    shown += f", +{len(unread) - 3} more"
                attribution_note = (
                    f"{len(unread)} sample"
                    f"{'s' if len(unread) != 1 else ''} not readable this "
                    f"poll, so not screened: {shown}."
                )
        except Exception as exc:
            logger.warning(
                "Verdict-banner attribution unavailable: %s",
                exc,
                exc_info=True,
            )
            attribution_failed = True
        total_real_samples = total_count or None

    return VerdictResult(
        descriptor=descriptor,
        main_dir=main_dir,
        total_sample_count=total_real_samples,
        triggering_pathogens=triggering_pathogens,
        triggering_attribution=triggering_attribution,
        attribution_failed=attribution_failed,
        attribution_note=attribution_note,
        unreadable_by_sample=dict(Counter(i.sample for i in unreadable)),
        total_reads=total_reads,
        dangerous=tuple(dangerous),
        subthreshold=tuple(subthreshold),
    )


VerdictState = Literal[
    "ACTION_REQUIRED", "MONITORING", "ALL_CLEAR", "INSUFFICIENT_READS",
    "NOT_SCREENED", "SCREENING", "STANDBY", "PIPELINE_ERROR",
    "RESULTS_UNAVAILABLE", "RESULTS_UNREADABLE"]

#: How a client colours a verdict. Only a completed screening with nothing
#: found is "ok"; a state that did not measure is never "ok".
Tone = Literal["danger", "caution", "ok", "info", "neutral"]

VERDICT_TONE: Dict[str, Tone] = {
    "ACTION_REQUIRED": "danger",
    "MONITORING": "caution", "NOT_SCREENED": "caution",
    "INSUFFICIENT_READS": "caution", "PIPELINE_ERROR": "caution",
    "RESULTS_UNAVAILABLE": "caution", "RESULTS_UNREADABLE": "caution",
    "ALL_CLEAR": "ok", "SCREENING": "info", "STANDBY": "neutral",
}


def validation_has_results(main_dir: Optional[str]) -> bool:
    """Whether any validation result exists under ``main_dir``.

    False for a missing directory or when the parser raises.
    """
    if not main_dir or not os.path.isdir(main_dir):
        return False
    try:
        return bool(get_validation_parser(main_dir).get_validation_results())
    except Exception:
        logger.debug("validation_has_results failed for %s", main_dir,
                     exc_info=True)
        return False


def server_verdict(config: Optional[Mapping[str, Any]],
                   status: Optional[Mapping[str, Any]],
                   *, dir_seen: bool) -> VerdictResult:
    """The verdict with the browser-store input computed on the server.

    A loader failure is logged at DEBUG here; the state hub logs it once
    per distinct message.
    """
    main_dir = resolve_outdir_for_fingerprint(config)
    has_validation = validation_has_results(main_dir)
    return gather_verdict(
        config=config, status=status, dir_seen=dir_seen,
        validation_has_results=has_validation,
        available_samples=None,
        load_error_log_level=logging.DEBUG,
    )
