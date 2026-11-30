"""
Pure helpers for the Validation tab.

Extracted from validation_tab.py so the registration function there stays focused
on Dash callback declarations. These filter/format/summarise validation result
lists and build the dropdown/pagination/placeholder components from plain data,
with no Dash ``app`` capture, so they are unit-testable in isolation.
validation_tab.py re-exports these names.
"""

import logging
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from dash import html
import dash_bootstrap_components as dbc
import plotly.graph_objects as go

from nanometa_live.core.parsers.paf_coverage_parser import (
    parse_paf_coverage,
    aggregate_contig_coverage,
    CoverageData,
)
from nanometa_live.app.layouts.validation_layout import create_validation_result_card
from nanometa_live.viewmodels.validation import (
    batch_state,
    enumerate_batch_ids,
    gather_validation,
)


def _result_card(result, *, show_coverage_button, default_method):
    """Build a validation result card from a result dict.

    Shared by the BLAST and coverage card callbacks (only the coverage button and
    default method differ), so the full kwarg mapping -- including the enriched
    detail fields (identity range, alignment length, reference accession/size) --
    lives in one place.
    """
    return create_validation_result_card(
        species=result.get("species", "Unknown"),
        taxid=result.get("taxid", 0),
        status=result.get("status", "no_data"),
        percent_validated=result.get("percent_validated", 0),
        percent_identity=result.get("percent_identity_mean", 0),
        total_reads=result.get("total_reads", 0),
        validated_reads=result.get("validated_reads", 0),
        coverage=result.get("coverage_breadth", 0),
        sample_id=result.get("sample_id", ""),
        validation_method=result.get("validation_method", default_method),
        avg_mapq=result.get("avg_mapq", 0.0),
        show_coverage_button=show_coverage_button,
        percent_identity_min=result.get("percent_identity_min", 0.0),
        percent_identity_max=result.get("percent_identity_max", 0.0),
        alignment_length_mean=result.get("alignment_length_mean", 0.0),
        coverage_depth_mean=result.get("coverage_depth_mean", 0.0),
        reference_accession=result.get("reference_accession", ""),
        reference_length=result.get("reference_length", 0),
    )

logger = logging.getLogger(__name__)


# Cards rendered before the "Show all N" expander kicks in.
_CARD_LIST_INITIAL_LIMIT = 30


# Severity order used to float matched/validated results to the top of every
# list and dropdown. Lower rank = stronger evidence = shown first. Mirrors the
# ValidationStatus enum string values in
# core/parsers/blast_validation_parser.py (``low_confidence`` is an accepted
# alias for ``low``); unknown statuses sort with NO_DATA.
_STATUS_RANK = {
    "confirmed": 0,
    "partial": 1,
    "low": 2,
    "low_confidence": 2,
    "uncertain": 3,
    "no_data": 4,
    "failed": 5,
}


def status_rank(status: Any) -> int:
    """Return the sort rank for a validation status string (lower = first)."""
    return _STATUS_RANK.get(str(status or "").lower(), _STATUS_RANK["no_data"])


def sort_results_validated_first(
    results: List[Dict[str, Any]],
    sort_key: str = "percent_validated",
) -> List[Dict[str, Any]]:
    """Order validation results so matched/validated ones come first.

    Primary key is the validation status severity (CONFIRMED first), so the
    operator sees confirmed detections at the top without scrolling. Within a
    status group the user-selected ``sort_key`` decides order: ``species`` sorts
    ascending by name, any other (numeric) key sorts descending. Returns a new
    list; the input is not mutated.
    """
    if not results:
        return []
    sort_key = sort_key or "percent_validated"

    if sort_key == "species":
        return sorted(
            results,
            key=lambda x: (status_rank(x.get("status")), str(x.get("species", "") or "")),
        )

    def _key(x: Dict[str, Any]):
        value = x.get(sort_key, 0) or 0
        try:
            value = float(value)
        except (TypeError, ValueError):
            value = 0.0
        return (status_rank(x.get("status")), -value)

    return sorted(results, key=_key)


def build_species_by_taxid(entries) -> Dict[Any, str]:
    """Map every taxid-ish key of a watchlist entry to its species name.

    Accepts the ``Dict[int, WatchlistEntry]`` returned by
    ``WatchlistManager.get_all_entries()`` (or an iterable of entries). Both the
    NCBI ``taxid`` and the database ``db_taxid`` are mapped (as int and str) so a
    validation result keyed by either resolves. Entries without a name are
    skipped. Pure -- no singleton access -- so it is unit-testable.
    """
    items = entries.values() if hasattr(entries, "values") else (entries or [])
    name_map: Dict[Any, str] = {}
    for entry in items:
        name = getattr(entry, "name", None)
        if not name:
            continue
        for tid in (getattr(entry, "taxid", None), getattr(entry, "db_taxid", None)):
            if tid in (None, "", 0):
                continue
            name_map[tid] = name
            name_map[str(tid)] = name
    return name_map


def watchlist_species_by_taxid() -> Dict[Any, str]:
    """Build a taxid->species-name map from the WatchlistManager singleton.

    Best-effort: returns an empty map if the watchlist cannot be read, so the
    dropdown still renders (falling back to a bare ``taxid N`` label). The
    caller runs in the main process, where the singleton is populated.
    """
    try:
        from nanometa_live.core.watchlist.watchlist_manager import get_watchlist_manager
        return build_species_by_taxid(get_watchlist_manager().get_all_entries())
    except Exception:
        logger.debug("Could not build watchlist taxid->name map", exc_info=True)
        return {}


def _build_coverage_selector_options(
    data: Optional[Dict[str, Any]],
    current_value: Optional[str],
    species_by_taxid: Optional[Dict[Any, str]] = None,
):
    """Group minimap2 validation results into per-sample sections.

    Closes P1-T06 from docs/audit-2026-04-28-throughput-ux.md: a
    24-barcode x 5-species run produces ~120 flat entries; grouping
    by sample turns the dropdown into 24 small sections separated by
    disabled header rows that the dcc.Dropdown's type-to-filter still
    matches against. ``__header__:`` sentinel values guard the
    selection logic from accidentally picking a header row.

    Returns:
        Tuple of (options list, default value or None).
    """
    if not data or not data.get("results"):
        return [], None

    name_map = species_by_taxid or {}
    per_sample: Dict[str, List[Dict[str, Any]]] = {}
    sample_order: List[str] = []
    seen = set()
    for r in data["results"]:
        method = r.get("validation_method", "blast")
        if method not in ("minimap2", "both"):
            continue
        sample_id = r.get("sample_id", "")
        taxid = r.get("taxid", "")
        key = f"{sample_id}_{taxid}"
        if key in seen:
            continue
        seen.add(key)
        # Always show a species name when one can be resolved -- from the
        # result itself, else the watchlist taxid->name map -- and never the
        # bare "Unknown" placeholder. A taxid with no resolvable name falls
        # back to "taxid N" only.
        species = (
            r.get("species")
            or name_map.get(taxid)
            or name_map.get(str(taxid))
        )
        label = f"{species} (taxid {taxid})" if species else f"taxid {taxid}"
        entry = {
            "label": label,
            "value": key,
            "_rank": status_rank(r.get("status")),
        }
        if sample_id not in per_sample:
            per_sample[sample_id] = []
            sample_order.append(sample_id)
        per_sample[sample_id].append(entry)

    options: List[Dict[str, Any]] = []
    for sample_id in sample_order:
        options.append({
            "label": f"-- {sample_id} ({len(per_sample[sample_id])} species) --",
            "value": f"__header__:{sample_id}",
            "disabled": True,
        })
        # Matched/validated species first within each sample section.
        entries = sorted(per_sample[sample_id], key=lambda e: e["_rank"])
        for e in entries:
            e.pop("_rank", None)
        options.extend(entries)

    valid_values = {o["value"] for o in options if not o.get("disabled")}
    if current_value and current_value in valid_values:
        return options, current_value

    first_value = next(
        (o["value"] for o in options if not o.get("disabled")),
        None,
    )
    return options, first_value


def _build_paginated_card_list(
    cards: List[Any],
    show_all: bool,
    show_all_button_id: str,
) -> html.Div:
    """Wrap a list of result cards with a "showing N of M" footer + button.

    When ``show_all`` is False, only the first ``_CARD_LIST_INITIAL_LIMIT``
    cards are rendered with a button below offering to expand. When True
    (or when the list fits under the cap), every card is rendered with
    just the count footer. Empty lists return an empty Div.
    """
    total = len(cards)
    if total == 0:
        return html.Div([])

    visible_cards = cards if show_all or total <= _CARD_LIST_INITIAL_LIMIT \
        else cards[:_CARD_LIST_INITIAL_LIMIT]
    truncated = total - len(visible_cards)

    footer = []
    if truncated > 0:
        footer.append(
            html.Div(
                [
                    html.Span(
                        f"Showing {len(visible_cards)} of {total} results.",
                        className="text-muted me-2",
                    ),
                    dbc.Button(
                        f"Show all {total}",
                        id=show_all_button_id,
                        color="link",
                        size="sm",
                        n_clicks=0,
                        className="p-0",
                    ),
                ],
                className="text-center small mt-3 pt-2 border-top",
            )
        )
    elif total > _CARD_LIST_INITIAL_LIMIT:
        footer.append(
            html.Div(
                f"Showing all {total} results.",
                className="text-center small text-muted mt-3 pt-2 border-top",
            )
        )

    return html.Div(visible_cards + footer)


def _filter_by_method(results, method):
    """Filter validation results by method.

    Args:
        results: List of result dicts from validation-data-store.
        method: 'blast' or 'minimap2'.

    Returns:
        Filtered list of result dicts.
    """
    if method == "blast":
        return [r for r in results if r.get("validation_method", "blast") != "minimap2"]
    else:  # minimap2
        return [r for r in results if r.get("validation_method") in ("minimap2", "both")]


def _format_scope_text(selected_sample):
    """Build the scope line for the validation tab's intro banner."""
    if selected_sample and selected_sample != "All Samples":
        return f"Currently showing: {selected_sample}"
    return (
        "Currently showing: all samples (use the sample selector at "
        "the top of the dashboard to narrow to one)."
    )


def _format_criteria_text(config):
    """Build the criteria line for the validation tab's intro banner.

    The hit-rate and identity cutoffs are NOT config-driven: the
    displayed status comes from ``ValidationResult.determine_status``,
    which applies fixed thresholds (``CONFIRMED_THRESHOLD`` = 80%,
    ``MIN_IDENTITY_THRESHOLD`` = 90%, ``PARTIAL_THRESHOLD`` = 50%, defined
    on ``ValidationParser``). The constants are quoted here so the banner
    text cannot drift from the verdict logic. Only the minimap2 MAPQ floor
    is a real pipeline knob (``minimap2_min_mapq``, default 10), so that
    part stays config-driven.
    """
    from nanometa_live.core.parsers.blast_validation_parser import ValidationParser

    cfg = config or {}
    mapq = cfg.get("minimap2_min_mapq", 10)
    try:
        mapq_str = str(int(mapq))
    except (TypeError, ValueError):
        mapq_str = "10"

    confirmed = f"{ValidationParser.CONFIRMED_THRESHOLD:.0f}%"
    identity = f"{ValidationParser.MIN_IDENTITY_THRESHOLD:.0f}%"
    partial = f"{ValidationParser.PARTIAL_THRESHOLD:.0f}%"

    from nanometa_live.core.parsers.blast_validation_parser import (
        MIN_BREADTH_FOR_CONFIRMED, MIN_READS_FOR_CONFIRMED,
    )
    # Every rule determine_status applies, so a Partial beside a high hit
    # rate has a stated reason; MAPQ is a counting filter in the pipeline,
    # not a status rule (an organism at average MAPQ 3 read as if it had to
    # clear it).
    return (
        f"Confirmed: hit rate >= {confirmed} of classified reads, "
        f"mean identity >= {identity} and at least "
        f"{MIN_READS_FOR_CONFIRMED} validated reads; coverage results must "
        f"also cover at least {MIN_BREADTH_FOR_CONFIRMED * 100:.0f}% of the "
        f"reference genome (focused, amplicon-like coverage excepted). "
        f"Partial: hit rate >= {partial}. "
        f"Low Confidence: below that. "
        f"Minimap2 alignments with MAPQ >= {mapq_str} are counted "
        f"(pipeline setting minimap2_min_mapq)."
    )


def _compute_summary(results):
    """Compute summary stats from a validation result list.

    Returns the four per-status species counts AND the aggregate
    read totals across all results so the Validation Summary card
    can show "X of Y reads validated" in addition to the species
    bucket counts.

    Returns:
        ``{
            "confirmed": int,
            "partial": int,
            "low_confidence": int,
            "no_data": int,
            "failed": int,
            "reads_validated": int,
            "reads_total": int,
        }``
    """
    counts = {
        "confirmed": 0,
        "partial": 0,
        "low_confidence": 0,
        "no_data": 0,
        "failed": 0,
        "reads_validated": 0,
        "reads_total": 0,
    }
    for r in results:
        status = r.get("status", "no_data")
        if status == "confirmed":
            counts["confirmed"] += 1
        elif status == "partial":
            counts["partial"] += 1
        elif status in ("low", "uncertain", "rejected"):
            counts["low_confidence"] += 1
        elif status == "failed":
            # The validation process failed (tool crash, unreadable output):
            # not the same as "not checked", which is what No Data says.
            counts["failed"] += 1
        else:
            counts["no_data"] += 1
        try:
            counts["reads_validated"] += int(r.get("validated_reads", 0) or 0)
            counts["reads_total"] += int(r.get("total_reads", 0) or 0)
        except (TypeError, ValueError):
            continue
    return counts


def build_validation_store(config, backend_status, selected_sample, batch_id):
    """The Store payload of the Validation view of ``selected_sample``
    (``gather_validation``; the batch view when ``batch_id`` is set), as
    ``validation_render.view_store`` writes it: the rows' slim result dicts
    under ``results`` for the Genome Coverage callbacks, and the view under
    ``view`` for the sequence-matching ones. The results folder is resolved
    from ``config`` as everywhere in the app, so an override-only config
    reaches its results before the first Start (2026-08-18 realtime audit).
    """
    from nanometa_live.app.tabs.validation_render import view_store
    view = gather_validation(
        config=config, backend_status=backend_status, sample=selected_sample,
        main_dir=None, view_mode="batch" if batch_id else "cumulative",
        batch=batch_id)
    return view_store(view, selected_sample)


def _slim_result_dict(d: dict) -> dict:
    """Drop empty fields from a store-bound result dict (round 3).

    None, empty-list and empty-string values carry no information across
    the wire; every store consumer reads with ``.get()``. Numeric zeros
    are kept -- 0.0 is a real measurement, not an absence.
    """
    return {k: v for k, v in d.items() if v is not None and v != [] and v != ""}


def _load_real_coverage(
    selected_key: str,
    config: Optional[dict],
    min_mapq: int,
    batch_id: Optional[str] = None,
) -> Tuple[Optional[CoverageData], str]:
    """Load coverage from a real PAF file.

    ``batch_id`` selects which PAF to read:

    - ``None`` (default, "cumulative" view) -> the canonical flat PAF
      ``validation/minimap2/<sample>_taxid<tid>.paf``, which the realtime
      cumulative aggregator keeps current (falling back to the on-demand PAF).
    - a batch id -> the preserved per-batch PAF
      ``validation/minimap2/batch/<sample>_taxid<tid>_<batch_id>.paf``.

    Returns ``(coverage, state)``. ``state`` distinguishes the None cases so
    the caller can render an accurate message: ``"ok"``, ``"no_config"``,
    ``"bad_key"``, ``"no_paf"`` (no file on disk), or ``"filtered"`` (a PAF
    exists but no alignment passes ``min_mapq`` -- the fix is the on-screen
    confidence filter, not the pipeline).
    """
    if not config:
        return None, "no_config"

    from nanometa_live.app.utils.outdir_resolution import resolve_outdir_for_fingerprint
    results_dir = resolve_outdir_for_fingerprint(config)
    if not results_dir:
        return None, "no_config"

    # selected_key format: "{sample_id}_{taxid}" where taxid is numeric
    parts = selected_key.rsplit("_", 1)
    if len(parts) != 2:
        return None, "bad_key"
    sample_id, taxid_str = parts

    mm2 = Path(results_dir) / "validation" / "minimap2"
    if batch_id:
        candidates = [mm2 / "batch" / f"{sample_id}_taxid{taxid_str}_{batch_id}.paf"]
    else:
        candidates = [
            mm2 / f"{sample_id}_taxid{taxid_str}.paf",
            Path(results_dir) / "on_demand_validation" / f"{sample_id}_{taxid_str}_ondemand.paf",
        ]

    for paf_path in candidates:
        if paf_path.exists():
            cov_dict = parse_paf_coverage(paf_path, min_mapq=min_mapq)
            if cov_dict:
                return aggregate_contig_coverage(cov_dict), "ok"
            logger.info(
                "PAF file found but has no alignments passing min_mapq=%d: %s",
                min_mapq, paf_path,
            )
            return None, "filtered"

    return None, "no_paf"


def _batch_selector_state(config: Optional[dict], view_mode: Optional[str],
                          current_value: Optional[str]):
    """``(controls_style, col_style, options, value)`` of the view-mode row
    from the view's batch choice (``batch_state``): the row is hidden
    without per-batch outputs (a batch-mode run), the batch dropdown shows
    only in the single-batch view, and the overflow sentence is a disabled
    option."""
    hidden = {"display": "none"}
    batch_ids: Tuple[str, ...] = ()
    if config:
        from nanometa_live.app.utils.outdir_resolution import resolve_outdir_for_fingerprint
        batch_ids = enumerate_batch_ids(resolve_outdir_for_fingerprint(config))
    state = batch_state(batch_ids, "batch", current_value)
    if not state.available:
        return hidden, hidden, [], None
    options = [{"label": label, "value": value} for label, value in state.options]
    if state.overflow_text:
        options.append({"label": state.overflow_text, "value": "__overflow__",
                        "disabled": True})
    col_style = {} if view_mode == "batch" else hidden
    return {}, col_style, options, state.batch


def _create_empty_identity_plot(message: str = "No identity data available") -> go.Figure:
    """Create an empty placeholder identity plot.

    ``message`` lets the caller distinguish "no BLAST results at all" from
    "results examined but none reached a positive identity" so a tab full of
    rejected/low-confidence cards does not sit beside a plot that merely says
    "no data".
    """
    fig = go.Figure()
    fig.add_annotation(
        text=message,
        xref="paper",
        yref="paper",
        x=0.5,
        y=0.5,
        showarrow=False,
        font=dict(size=14, color="#9CA3AF"),
    )
    fig.update_layout(
        title=dict(
            text="Match Quality by Species",
            font=dict(size=14, color="#374151"),
        ),
        xaxis_title="Species",
        yaxis_title="Match Quality (%)",
        template="plotly_white",
        height=350,
        margin=dict(l=50, r=30, t=50, b=60),
        font=dict(family="Arial, sans-serif", size=12),
    )
    return fig
