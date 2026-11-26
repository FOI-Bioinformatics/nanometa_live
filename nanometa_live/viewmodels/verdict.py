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
from dataclasses import dataclass
from typing import Any, Dict, List, Literal, Mapping, Optional

from pydantic import BaseModel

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
from nanometa_live.app.tabs.verdict_states import VerdictDescriptor
from nanometa_live.app.utils.batch_progress import batch_progress
from nanometa_live.app.utils.callback_helpers import (
    get_classification_stats,
    safe_load_kraken_data,
)
from nanometa_live.app.utils.organisms_memo import get_per_sample_organisms_cached
from nanometa_live.app.utils.outdir_resolution import resolve_outdir_for_fingerprint
from nanometa_live.core.utils.attribution import (
    PathogenAttribution,
    _attribution_phrase,
    build_pathogen_attribution,
)
from nanometa_live.core.parsers.blast_validation_parser import get_validation_parser
from nanometa_live.core.utils.classification_loaders import load_kraken_data
from nanometa_live.core.utils.staleness import stale_sample_count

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


def resolve_samples(main_dir: Optional[str],
                    available_samples: Optional[List[str]]) -> Optional[List[str]]:
    """Resolve available_samples, detecting directly if needed."""
    if not available_samples or available_samples == ["All Samples"]:
        from nanometa_live.core.utils.sample_detector import get_available_samples as detect_samples
        if main_dir and os.path.isdir(main_dir):
            return detect_samples(main_dir)
    return available_samples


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


def gather_verdict(*, config: Optional[Mapping[str, Any]],
                   status: Optional[Mapping[str, Any]],
                   dir_seen: bool,
                   validation_has_results: bool,
                   overall_status_starting: bool,
                   available_samples: Optional[List[str]]) -> VerdictResult:
    """Gather the decision inputs, select the verdict and attribute it.

    ``dir_seen`` says whether this session has already read data from the
    results directory, so its absence now is an event rather than a
    directory that was never created. Never raises: a loader failure
    becomes RESULTS UNREADABLE (``load_failed``/``load_error``) and an
    attribution failure sets ``attribution_failed``.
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
    try:
        failed_tasks = int((status or {}).get("processes_failed") or 0)
    except (TypeError, ValueError):
        failed_tasks = 0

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
    load_failed = False
    load_error: Optional[str] = None
    dangerous: List[Dict[str, Any]] = []
    subthreshold: List[Dict[str, Any]] = []
    n_watched = 0
    # None (not 0) means "depth unknown", which must not be treated as
    # "zero reads" -- the verdict keeps its previous behaviour then.
    total_reads: Optional[int] = None
    highest_alert_threshold: Optional[int] = None
    # Only touch disk when there is a configured, ready results directory
    # and we are not already short-circuiting on "starting" -- mirrors the
    # original control flow so no Kraken load runs in those states.
    if has_config and not overall_status_starting and main_dir_available:
        try:
            kraken_df = load_kraken_data(main_dir, "All Samples")
            if not kraken_df.empty:
                species_df = _species_discovery_df(kraken_df)
                detected_organisms = _species_df_to_organisms(species_df)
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
            logger.error(f"Error updating verdict banner: {e}", exc_info=True)
            # A load failure is its own state, RESULTS UNREADABLE: it
            # used to fall back to STANDBY, which rendered a running run
            # whose report could not be parsed as "nothing to do"
            # (field audit 2026-10-28, M1).
            load_failed = True
            load_error = f"{type(e).__name__}: {str(e)[:160]}"
            kraken_has_data = False
            dangerous = []
            subthreshold = []

    descriptor = select_verdict(
        has_config=has_config,
        pipeline_running=pipeline_running,
        overall_status_starting=overall_status_starting,
        main_dir_available=main_dir_available,
        kraken_has_data=kraken_has_data,
        dangerous=dangerous,
        subthreshold=subthreshold,
        n_watched=n_watched,
        validation_has_results=validation_has_results,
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
        run_stopped=run_stopped,
        stop_reason=stop_reason,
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
    )


VerdictState = Literal[
    "ACTION_REQUIRED", "MONITORING", "ALL_CLEAR", "INSUFFICIENT_READS",
    "NOT_SCREENED", "SCREENING", "STANDBY", "PIPELINE_ERROR",
    "RESULTS_UNAVAILABLE", "RESULTS_UNREADABLE"]


class PathogenAttributionView(BaseModel):
    """One detection and the samples that carry it, with Python's sentence."""
    pathogen: str
    samples: List[str]
    below_threshold_samples: List[str]
    top_reads: int
    negative_control_samples: List[str]
    negative_control_reads: int
    negative_control_fraction: Optional[float]
    resolved: bool
    phrase: Optional[str]


class VerdictView(BaseModel):
    """Serialisable form of ``VerdictResult``.

    Carries the state and the two sentences. Colour and icon are the
    frontend's concern and are not part of the view.
    """
    state: VerdictState
    title: str
    subtitle: str
    total_sample_count: Optional[int]
    triggering_pathogens: List[str]
    attribution: List[PathogenAttributionView]
    attribution_failed: bool
    attribution_note: Optional[str]

    @classmethod
    def from_result(cls, result: VerdictResult) -> "VerdictView":
        d = result.descriptor
        return cls(
            state=d.state,
            title=d.title,
            subtitle=d.subtitle,
            total_sample_count=result.total_sample_count,
            triggering_pathogens=list(result.triggering_pathogens or []),
            attribution=[
                PathogenAttributionView(
                    pathogen=a.pathogen,
                    samples=list(a.samples),
                    below_threshold_samples=list(a.below_threshold_samples),
                    top_reads=a.top_reads,
                    negative_control_samples=list(a.negative_control_samples),
                    negative_control_reads=a.negative_control_reads,
                    negative_control_fraction=a.negative_control_fraction,
                    resolved=a.resolved,
                    phrase=_attribution_phrase(a),
                )
                for a in (result.triggering_attribution or [])
            ],
            attribution_failed=result.attribution_failed,
            attribution_note=result.attribution_note,
        )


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


def overall_status_starting(main_dir: Optional[str],
                            status: Optional[Mapping[str, Any]]) -> bool:
    """True while the pipeline runs and no read has been counted yet.

    Mirrors the "starting" branch of the Dash status cache: the run is
    active and the All Samples total (classified plus unclassified) is zero.
    """
    if not (status and status.get("running")) or not main_dir:
        return False
    classified, unclassified, _rate = get_classification_stats(
        safe_load_kraken_data(main_dir, "All Samples")
    )
    return (classified + unclassified) == 0


def server_verdict(config: Optional[Mapping[str, Any]],
                   status: Optional[Mapping[str, Any]],
                   *, dir_seen: bool) -> VerdictResult:
    """The verdict with the two browser-store inputs computed on the server."""
    main_dir = resolve_outdir_for_fingerprint(config)
    starting = overall_status_starting(main_dir, status)
    has_validation = validation_has_results(main_dir)
    return gather_verdict(
        config=config, status=status, dir_seen=dir_seen,
        validation_has_results=has_validation,
        overall_status_starting=starting,
        available_samples=None,
    )
