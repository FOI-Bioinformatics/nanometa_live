"""
Helper functions for the Dashboard tab.

Extracted from dashboard_tab.py to keep the callback registration file
focused on Dash callback definitions. These helpers are pure-ish data
transformations (status computation, banner content building, sample
data collection, alert generation, etc.) called from within the
register_dashboard_callbacks() block.
"""

import os
import glob
import threading
from collections import OrderedDict

import pandas as pd
from dataclasses import dataclass
from typing import Dict, Any, List, Tuple, Optional
from datetime import datetime
import logging

from dash import html
import dash_bootstrap_components as dbc

from nanometa_live.core.utils.sample_labels import display_sample_name
from nanometa_live.core.utils.classification_loaders import load_kraken_data
from nanometa_live.core.utils.qc_loaders import (
    get_qc_stats,
    load_nanoplot_stats,
    load_seqkit_stats,
    summarize_seqkit_rows,
)
from nanometa_live.core.utils.alert_engine import get_alert_engine
from nanometa_live.core.taxonomy.ranks import species_rank_mask, count_organisms_found
from nanometa_live.core.utils.attribution import (  # noqa: F401  (re-exported)
    PER_SAMPLE_DISCOVERY_FLOOR,
    PathogenAttribution,
    build_pathogen_attribution,
    format_attribution_text,
    is_negative_control,
    resolve_attribution_taxids,
    samples_for_detection,
)
from nanometa_live.core.utils.pathogen_database import check_for_dangerous_pathogens
from nanometa_live.core.watchlist.watchlist_manager import get_watchlist_manager
from nanometa_live.app.utils.callback_helpers import (
    safe_load_kraken_data,
    get_classification_stats,
    format_bp,
)
from nanometa_live.app.layouts.dashboard_layout import create_alerts_list
from nanometa_live.app.components.modern_components import (
    LastUpdatedBadge,
)
from nanometa_live.app.components.pathogen_alert import (
    CriticalPathogenAlert,
    HighRiskPathogenAlert,
    WatchedSpeciesAlert,
)

logger = logging.getLogger(__name__)


def _count_input_files(nanopore_dir: str) -> int:
    """
    Count input FASTQ files in the nanopore output directory.

    Supports both flat directories and barcoded subdirectories.

    Args:
        nanopore_dir: Path to nanopore output directory

    Returns:
        Total count of FASTQ files (.fastq, .fastq.gz, .fq, .fq.gz)
    """
    if not nanopore_dir or not os.path.exists(nanopore_dir):
        return 0

    count = 0
    extensions = ('.fastq', '.fastq.gz', '.fq', '.fq.gz')

    # Check for files in main directory
    for f in os.listdir(nanopore_dir):
        if f.lower().endswith(extensions):
            count += 1

    # Also check for barcoded subdirectories (barcode01, barcode02, etc.)
    for subdir in os.listdir(nanopore_dir):
        subdir_path = os.path.join(nanopore_dir, subdir)
        if os.path.isdir(subdir_path) and subdir.startswith('barcode'):
            for f in os.listdir(subdir_path):
                if f.lower().endswith(extensions):
                    count += 1

    return count


_ATTRIBUTION_STYLE = {
    "fontSize": "13px",
    "fontWeight": "500",
    "opacity": "0.85",
}


def _attribution_children(
    sub_color: str,
    *,
    triggering_samples: Optional[List[str]] = None,
    total_sample_count: Optional[int] = None,
    triggering_attribution: Optional[List["PathogenAttribution"]] = None,
    attribution_failed: bool = False,
    attribution_note: Optional[str] = None,
) -> List[Any]:
    """Build the "Triggered by" subhead lines for the verdict banner.

    Prefers the pathogen-to-sample pairing when the caller has it; falls back
    to the flat sample list. When attribution was attempted and did not
    resolve, an explicit note is rendered -- an unattributed positive must not
    look like a positive in one unnamed sample.
    """
    children: List[Any] = []

    def _line(text: str, extra_style: Optional[Dict[str, str]] = None) -> html.P:
        style = {"color": sub_color, **_ATTRIBUTION_STYLE, **(extra_style or {})}
        return html.P(
            text,
            className="dashboard-verdict-attribution mb-0 mt-1",
            style=style,
        )

    text = (
        format_attribution_text(triggering_attribution)
        if triggering_attribution else None
    )
    if text:
        children.append(_line(text))
    elif triggering_samples:
        shown = triggering_samples[:3]
        overflow = max(0, len(triggering_samples) - len(shown))
        names = ", ".join(shown)
        if overflow > 0:
            flat = f"Triggered by: {names} (+{overflow} more"
            if total_sample_count:
                flat += f" of {total_sample_count} samples"
            flat += ")"
        else:
            n_total = total_sample_count or len(triggering_samples)
            flat = (
                f"Triggered by: {names} ({len(triggering_samples)} of "
                f"{n_total} samples)"
            )
        children.append(_line(flat))

    if attribution_failed:
        children.append(
            _line(
                "Sample attribution unavailable — see the Organisms tab for "
                "per-sample counts.",
                {"fontStyle": "italic"},
            )
        )

    # A sample that could not be read is a hole in the screen, not a negative
    # result for that barcode. Realtime rewrites each sample's report every
    # batch and lists a sample as soon as its directory appears, so the
    # silence would otherwise read as "screened and clean".
    if attribution_note:
        children.append(_line(attribution_note, {"fontStyle": "italic"}))
    return children


def _make_banner_content(
    icon_name: str,
    icon_color: str,
    heading: str,
    sub: str,
    run_state: str,
    time_elapsed: str,
    sub_color: str = "inherit",
    show_icon_mobile: bool = False,
    last_updated_str: Optional[str] = None,
    icon_extra_class: str = "",
    triggering_samples: Optional[List[str]] = None,
    total_sample_count: Optional[int] = None,
    auto_stop_remaining_s: Optional[int] = None,
    triggering_pathogens: Optional[List[str]] = None,
    triggering_attribution: Optional[List[PathogenAttribution]] = None,
    attribution_failed: bool = False,
    attribution_note: Optional[str] = None,
) -> dbc.Row:
    """
    Build the inner content for the Zone 1 clinical verdict banner.

    Args:
        icon_name: Bootstrap icon name (without 'bi-' prefix, e.g. 'shield-check')
        icon_color: CSS hex color for the icon
        heading: H3 verdict text
        sub: Subtitle text below the heading
        run_state: Run state badge text (ACTIVE/STANDBY/COMPLETE)
        time_elapsed: Formatted elapsed time string
        sub_color: Explicit text color for subtitle (WCAG AA compliance)
        show_icon_mobile: If True, icon is always visible; if False, hidden below 768px
        last_updated_str: Formatted "Last updated HH:MM:SS" string for right column
        icon_extra_class: Extra CSS class(es) appended to icon element (e.g. 'spin')

    Returns:
        dbc.Row with left verdict column and right run-state column
    """
    run_state_color = (
        "success" if run_state == "ACTIVE"
        else "info" if run_state == "COMPLETE"
        else "warning" if run_state == "STOPPED"
        else "secondary"
    )
    # Icon visibility: ACTION REQUIRED always shows; others hide on mobile
    icon_visibility = "" if show_icon_mobile else "d-none d-sm-inline"
    icon_class = f"bi bi-{icon_name} {icon_visibility} {icon_extra_class}".strip()

    right_children = [
        dbc.Badge(run_state, color=run_state_color,
                  style={"borderRadius": "8px"}),
        html.Div(time_elapsed, className="small text-muted mt-1"),
    ]
    if last_updated_str:
        right_children.append(
            html.Div(last_updated_str,
                     style={"fontSize": "12px", "color": "#6c757d", "marginTop": "2px"})
        )

    # U3: realtime-timeout countdown. Only renders when the backend
    # surfaced a positive remaining-seconds value; class escalates as
    # the deadline approaches. No new colour tokens -- text utility
    # classes only.
    if auto_stop_remaining_s is not None and auto_stop_remaining_s > 0:
        from nanometa_live.app.utils.countdown import (
            countdown_classes,
            format_countdown,
        )
        text_class, icon_class = countdown_classes(auto_stop_remaining_s)
        formatted = format_countdown(auto_stop_remaining_s)
        right_children.append(
            html.Div(
                [
                    html.I(className=f"bi {icon_class} me-1"),
                    html.Span(f"Auto-stop in {formatted}"),
                ],
                className=f"small {text_class} mt-1",
                role="status",
                **{"aria-live": "polite"},
            )
        )

    # Triggering-sample attribution subhead (closes P0-T02 from
    # docs/audit-2026-04-28-throughput-ux.md). Only renders when the
    # caller passed a non-empty triggering_samples list, which is
    # restricted to ACTION REQUIRED today since that is the only state
    # where the operator needs to know which barcode is contaminated.
    verdict_text_children = [
        html.H3(heading, className="dashboard-verdict-h3 mb-0"),
        html.P(sub, className="dashboard-verdict-sub mb-0",
               style={"color": sub_color}),
    ]
    # Name the pathogens that crossed their alert threshold -- the operator's
    # first question on ACTION REQUIRED is "which ones?". Up to 5 inline, the
    # rest summarized; the full list is on the Organisms tab.
    if triggering_pathogens:
        shown_p = triggering_pathogens[:5]
        overflow_p = max(0, len(triggering_pathogens) - len(shown_p))
        listed = ", ".join(shown_p)
        if overflow_p > 0:
            listed += f" (+{overflow_p} more)"
        verdict_text_children.append(
            html.P(
                [html.Strong("Above threshold: "), listed],
                className="dashboard-verdict-pathogens mb-0 mt-1",
                style={"color": sub_color, "fontSize": "14px", "fontWeight": "600"},
            )
        )
    verdict_text_children.extend(
        _attribution_children(
            sub_color,
            triggering_samples=triggering_samples,
            total_sample_count=total_sample_count,
            triggering_attribution=triggering_attribution,
            attribution_failed=attribution_failed,
            attribution_note=attribution_note,
        )
    )

    return dbc.Row([
        dbc.Col([
            html.Div([
                html.I(
                    className=icon_class,
                    style={"fontSize": "40px", "color": icon_color, "flexShrink": "0"}
                ),
                html.Div(verdict_text_children, className="ms-0 ms-sm-3")
            ], className="d-flex align-items-center")
        ], md=9),
        dbc.Col([
            html.Div(right_children, className="text-end")
        ], md=3, className="d-flex align-items-center justify-content-end")
    ], className="align-items-center g-0")


def _verdict_banner_style(bg_color: str, border_color: str) -> dict:
    """
    Return inline style dict for the Zone 1 verdict banner container.

    Args:
        bg_color: Background color hex
        border_color: Border color hex

    Returns:
        CSS style dict
    """
    return {
        # CLAUDE.md Zone 1 spec: background colour is the answer, the
        # 6px LEFT border is the accent. A full border (every side)
        # competes with the bg colour for visual weight; the left-only
        # accent keeps the hero treatment on the colour while the
        # subtle 1px outline gives the card edge definition.
        "backgroundColor": bg_color,
        "borderLeft": f"6px solid {border_color}",
        "border": "1px solid rgba(0, 0, 0, 0.08)",
        "borderLeftWidth": "6px",
        "borderLeftColor": border_color,
        "borderRadius": "8px",
        "padding": "24px 32px",
        "minHeight": "120px",
    }


# ----------------------------------------------------------------------------
# Pathogen Report modal: reference links, confidence, and detection metadata.
#
# Kept as pure builders so the report's external links and derived fields can
# be unit-tested without a running app. The guiding rule is honesty: never
# render a link that resolves to a wrong or nonexistent record, and never imply
# a confidence the read support does not back.
# ----------------------------------------------------------------------------

# Federal Select Agent Program list -- the authoritative, maintained successor
# to CDC's retired bioterrorism A/B/C category page. The old CDC NIOSH
# chemical-agent URL was both dead (404) and topically wrong for a microbial
# tool.
SELECT_AGENTS_URL = "https://www.selectagents.gov/sat/list.htm"
_NCBI_TAX_URL = "https://www.ncbi.nlm.nih.gov/Taxonomy/Browser/wwwtax.cgi?id={taxid}"


def _ref_button(label: str, href: str) -> html.A:
    return html.A(
        [html.I(className="bi bi-box-arrow-up-right me-1"), label],
        href=href,
        target="_blank",
        rel="noopener noreferrer",
        className="btn btn-outline-secondary btn-sm me-2 mb-1",
    )


def build_reference_links(
    ncbi_taxid: Optional[int] = None,
    ncbi_link: Optional[str] = None,
    gtdb_link: Optional[str] = None,
) -> List[Any]:
    """Build the report's external-reference buttons, omitting any link that
    would send the operator to a wrong or nonexistent record.

    - NCBI Taxonomy: shown only when a resolved NCBI link is known, or the
      taxid is a real NCBI taxid (not a GTDB/custom pseudo-taxid). A link to
      the wrong taxon is worse than no link.
    - GTDB: shown only when a resolved GTDB link exists (from taxonomy-ID
      validation); never reconstructed from a name, to avoid inventing a dead
      link.
    - Select Agents (FSAP): always shown -- a live, authoritative reference.
    """
    from nanometa_live.core.utils.genome_manager import _is_real_ncbi_taxid

    buttons: List[Any] = []
    ncbi_href = ncbi_link or (
        _NCBI_TAX_URL.format(taxid=int(ncbi_taxid))
        if _is_real_ncbi_taxid(ncbi_taxid) else None
    )
    if ncbi_href:
        buttons.append(_ref_button("NCBI Taxonomy", ncbi_href))
    if gtdb_link:
        buttons.append(_ref_button("GTDB", gtdb_link))
    buttons.append(_ref_button("Select Agents (FSAP)", SELECT_AGENTS_URL))
    return [
        html.Label("References", className="text-muted small d-block mb-2"),
        html.Div(buttons),
    ]


def compute_detection_confidence(reads, abundance_pct=None) -> str:
    """Read support for the modal and the report: ``High`` / ``Moderate`` /
    ``Low``, or ``N/A`` without a read count. Not a statistical confidence
    interval; the bands are ``core.utils.read_support``'s, shared with every
    card so one detection carries one level everywhere.
    """
    from nanometa_live.core.utils.read_support import read_support_level

    return {"high": "High", "moderate": "Moderate", "low": "Low"}.get(
        read_support_level(reads), "N/A")


def _card_confidence(reads) -> str:
    """Alert-card confidence label: the modal's bands, in the card's case.

    One detection must carry one confidence on the card and in the Pathogen
    Report modal; the card used HIGH >= 100 else MODERATE, so 5 reads were
    MODERATE on the card and Low in the modal.
    """
    return compute_detection_confidence(reads).upper()


def _meta_row(label: str, value: Any, badge: Optional[str] = None) -> html.Div:
    val = (
        dbc.Badge(value, color=badge, className="ms-1")
        if badge else html.Span(value)
    )
    return html.Div(
        [html.Span(f"{label}: ", className="text-muted"), val],
        className="mb-1",
    )


def build_detection_meta(
    detected_at: Optional[str] = None,
    taxonomy_validated: bool = False,
    validation_date: Optional[str] = None,
    lineage: Optional[List[str]] = None,
    gtdb_taxonomy: Optional[str] = None,
    on_watchlist: bool = True,
    sample_breakdown: Optional[List[Dict[str, Any]]] = None,
) -> Any:
    """Compact detection-metadata block for the report modal.

    Covers the report's information gaps: a reported-at timestamp, the
    taxonomy-ID validation status (deliberately labelled "Taxonomy ID" so it
    is not confused with the confirmatory BLAST/minimap2 results on the
    Validation tab), and the organism lineage when known. Returns "" when
    there is nothing to show.
    """
    items: List[Any] = []
    if detected_at:
        items.append(_meta_row("Reported", detected_at))
    # Public-taxonomy name lookup. Neutral wording and a neutral badge: a
    # green "Validated" next to a detection reads as corroboration of the
    # detection, which this is not -- it records only that the organism's
    # NAME was found in NCBI/GTDB. Detection evidence is the read counts and
    # the Validation tab's BLAST/minimap2 results (2026-08-19 audit).
    if taxonomy_validated:
        txt = "Name found in NCBI/GTDB"
        if validation_date:
            txt += f" ({str(validation_date)[:10]})"
        items.append(_meta_row("Name check", txt, badge="secondary"))
    elif on_watchlist:
        items.append(_meta_row("Name check", "Not looked up", badge="secondary"))
    # Per-sample breakdown. The card that opens this modal is computed over
    # All Samples while the modal's read count follows the selected sample, so
    # without this the two can disagree with no explanation.
    if sample_breakdown:
        shown = sample_breakdown[:5]
        parts = [
            f"{display_sample_name(s['sample'])} ({int(s.get('reads', 0)):,} reads)"
            for s in shown
        ]
        overflow = len(sample_breakdown) - len(shown)
        if overflow > 0:
            parts.append(f"+{overflow} more")
        total = sum(int(s.get("reads", 0)) for s in sample_breakdown)
        items.append(_meta_row("Detected in", ", ".join(parts)))
        items.append(
            _meta_row(
                "Across samples",
                f"{total:,} reads in {len(sample_breakdown)} sample"
                f"{'s' if len(sample_breakdown) != 1 else ''}",
            )
        )
    if lineage:
        items.append(_meta_row("Lineage", " > ".join(lineage)))
    elif gtdb_taxonomy:
        items.append(_meta_row("GTDB lineage", gtdb_taxonomy))
    if not items:
        return ""
    return html.Div(items, className="small")


def _report_error_payload(taxid: Any, err: Exception) -> List[Any]:
    """Modal payload shown when the report body could not be assembled.

    The View Report modal must still open on a genuine click; a silent
    callback exception would leave the operator looking at an unchanged page,
    indistinguishable from a hung app. This returns an open modal that names
    the organism and states the failure instead of raising.
    """
    return [
        True,                                   # is_open
        f"TaxID {taxid}",                       # name
        "",                                     # common_name
        "",                                     # annotation
        "Unknown",                              # category
        "Unknown",                              # bsl
        "N/A",                                  # reads
        "N/A",                                  # abundance
        "Unknown",                              # confidence
        str(taxid),                             # taxid
        "Review classification results manually.",  # action
        "secondary",                            # alert color
        f"The full pathogen report could not be built: {err}",  # notes
        "",                                     # references
        html.Div([
            html.I(className="bi bi-exclamation-triangle me-2"),
            "Report unavailable",
        ], className="alert alert-warning text-center py-2"),    # threat banner
        "",                                     # detection meta
        {"taxid": taxid},                       # store data
    ]


def build_report_payload(taxid: Any, config: Dict[str, Any],
                         selected_sample: Optional[str]) -> List[Any]:
    """Assemble the 17 outputs for the pathogen View Report modal.

    Pure data/component assembly extracted from the ``handle_view_report``
    callback so the build path is unit-testable and wrapped in a single
    ``try/except``: a genuine click always opens the modal with either the
    full report or a legible error body, never a silent 500.
    """
    try:
        return _build_report_payload_inner(taxid, config, selected_sample)
    except Exception as err:  # noqa: BLE001 - last-resort UI guard
        logger.exception("build_report_payload failed for taxid %s", taxid)
        return _report_error_payload(taxid, err)


def _resolve_report_dir(config: Optional[Dict[str, Any]]) -> str:
    """Results directory for the report modal's lookups.

    Same override-aware resolution as the validation tab (ae63b3a): reading
    ``results_output_directory`` alone dead-ends on any config that has not
    been through Start yet.
    """
    if not config:
        return ""
    from nanometa_live.app.utils.outdir_resolution import (
        resolve_outdir_for_fingerprint,
    )
    return resolve_outdir_for_fingerprint(config) or ""


def _report_taxid_candidates(taxid: Any, wl_entry: Any) -> List[int]:
    """Every taxid the clicked organism may appear under in the Kraken2 report.

    The View Report button carries the WATCHLIST entry taxid (NCBI, or a
    pseudo-taxid for a name-only entry), while the report's ``taxid`` column
    holds the DATABASE taxid -- the two coincide only on an NCBI database.
    Looking up by the clicked taxid alone rendered the modal all-N/A on every
    GTDB/flextaxd field build (2026-08-19 bug report). Candidates, in order:
    the clicked taxid, the entry's ``db_taxid`` from the database scan, and
    the mapping collection's translation.
    """
    candidates: List[int] = []

    def _add(value: Any) -> None:
        try:
            iv = int(value)
        except (TypeError, ValueError):
            return
        if iv > 0 and iv not in candidates:
            candidates.append(iv)

    _add(taxid)
    _add(getattr(wl_entry, "db_taxid", None))
    try:
        from nanometa_live.core.taxonomy.taxid_mapping import get_mapping_collection
        collection = get_mapping_collection()
        if collection is not None:
            mapping = collection.mappings.get(int(taxid))
            if mapping is not None:
                _add(getattr(mapping, "db_taxid", None))
    except Exception as e:  # noqa: BLE001 - candidates are best-effort
        logger.debug("Mapping-collection candidate for taxid %s: %s", taxid, e)
    return candidates


def _lookup_organism_reads(taxids: Any, config: Dict[str, Any],
                           selected_sample: Optional[str]) -> Dict[str, Any]:
    """Read count / abundance / name / rank from Kraken2 data.

    ``taxids`` is a candidate list (see :func:`_report_taxid_candidates`);
    the first candidate present in the report wins. A single taxid is
    accepted for convenience.
    """
    out = {"reads": "N/A", "reads_int": None, "abundance": "N/A",
           "name": None, "rank": None}
    if not isinstance(taxids, (list, tuple)):
        taxids = [taxids] if taxids else []
    try:
        main_dir = _resolve_report_dir(config)
        if main_dir:
            kraken_df = load_kraken_data(main_dir, selected_sample)
            if not kraken_df.empty:
                for taxid in taxids:
                    match = kraken_df[kraken_df["taxid"] == int(taxid)]
                    if match.empty:
                        continue
                    row = match.iloc[0]
                    # Cumulative (clade) reads, as on the cards: a species
                    # whose reads all sit in its subspecies has 0 direct
                    # reads and the modal said "0 sequences detected".
                    out["reads_int"] = int(row.get('cumul_reads', row.get('reads', 0)) or 0)
                    out["reads"] = f"{out['reads_int']:,}"
                    out["abundance"] = f"{row.get('%', 0):.1f}%"
                    out["name"] = str(row.get("name", "")).strip()
                    out["rank"] = str(row.get("rank", ""))
                    break
    except Exception as e:
        logger.debug("Kraken2 lookup for taxids %s: %s", taxids, e)
    return out


def _lookup_sample_breakdown(taxids: Any,
                             config: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Per-sample read counts, highest first, by candidate taxid.

    The pathogen card is computed over All Samples while the modal's headline
    read count follows the selected sample; the breakdown makes the difference
    legible instead of leaving the operator with two numbers that disagree.
    Returns [] on any failure -- this is supplementary detail, never a reason
    for the modal not to open.
    """
    if not isinstance(taxids, (list, tuple)):
        taxids = [taxids] if taxids else []
    try:
        main_dir = _resolve_report_dir(config)
        if not main_dir or not taxids:
            return []
        from nanometa_live.core.utils.sample_detector import get_available_samples
        samples = [s for s in get_available_samples(main_dir) if s != "All Samples"]
        if not samples:
            return []
        from nanometa_live.app.utils.organisms_memo import (
            get_per_sample_organisms_cached,
        )
        taxid_to_samples = get_per_sample_organisms_cached(
            main_dir, samples, config)
        # The modal is where an operator drills into a detection, so it gets
        # the same second look as the banner and the cards: a taxon spread
        # below the discovery floor still has to name its barcodes here.
        taxid_to_samples = augment_attribution_for_unresolved(
            main_dir, samples,
            [{"detected_taxid": t} for t in taxids],
            taxid_to_samples, config,
        )
        for taxid in taxids:
            found = taxid_to_samples.get(int(taxid), [])
            if found:
                return found
        return []
    except Exception as e:
        logger.debug("Per-sample breakdown for taxids %s: %s", taxids, e)
        return []


def _resolve_report_pathogen(taxid: Any):
    """Resolve ``taxid`` to a pathogen record, NCBI taxid, and watchlist entry.

    Returns ``(pathogen, ncbi_taxid, wl_entry)``; ``pathogen`` may be a built-in
    record, a watchlist-derived pseudo-record, or None.
    """
    from nanometa_live.core.utils.pathogen_database import get_pathogen_by_taxid
    from nanometa_live.core.taxonomy.taxid_mapping import get_mapping_collection

    pathogen = get_pathogen_by_taxid(taxid) if taxid else None
    ncbi_taxid = taxid

    if not pathogen and taxid:
        mapping_collection = get_mapping_collection()
        if mapping_collection:
            for mapped_ncbi_taxid, mapping in mapping_collection.mappings.items():
                if mapping.db_taxid == taxid:
                    ncbi_taxid = mapped_ncbi_taxid
                    pathogen = get_pathogen_by_taxid(ncbi_taxid)
                    if pathogen:
                        break

    wl_entry = None
    try:
        active_entries = get_watchlist_manager().get_active_entries()
        wl_entry = active_entries.get(ncbi_taxid) or active_entries.get(taxid)
        if wl_entry is None and isinstance(taxid, int):
            for e in active_entries.values():
                if getattr(e, "db_taxid", None) == taxid:
                    wl_entry = e
                    break
    except Exception as e:
        logger.debug("Watchlist enrichment lookup failed: %s", e)

    if not pathogen and wl_entry is not None:
        from types import SimpleNamespace
        pathogen = SimpleNamespace(
            name=wl_entry.name,
            common_name=wl_entry.common_name or "",
            threat_level=wl_entry.threat_level,
            bsl=wl_entry.bsl_level,
            category=wl_entry.category or "Watchlist",
            notes=wl_entry.notes or "",
            action_required=wl_entry.action_required or "Follow laboratory protocols",
            organism_type=wl_entry.organism_type,
            annotation=wl_entry.annotation or "",
        )
    return pathogen, ncbi_taxid, wl_entry


def _unwatched_payload(taxid, ncbi_taxid, reads, detected_at,
                       sample_breakdown=None) -> List[Any]:
    """Modal payload for an organism that is not on any active watchlist."""
    display_name = reads["name"] or f"TaxID: {taxid}"
    return [
        True, display_name, "Not in pathogen watchlist", "",
        reads["rank"] or "Unknown", "Unknown", reads["reads"], reads["abundance"],
        compute_detection_confidence(reads["reads_int"]), str(taxid),
        "Follow standard laboratory biosafety protocols", "secondary",
        "This organism is not in any active watchlist. Review classification results for context.",
        build_reference_links(ncbi_taxid=ncbi_taxid),
        html.Div([
            html.I(className="bi bi-info-circle me-2"), "Not on watchlist",
        ], className="alert alert-secondary text-center py-2"),
        build_detection_meta(detected_at=detected_at, on_watchlist=False,
                             sample_breakdown=sample_breakdown),
        {"taxid": taxid, "ncbi_taxid": ncbi_taxid},
    ]


def _pathogen_payload(pathogen, taxid, ncbi_taxid, wl_entry, reads, detected_at,
                      sample_breakdown=None) -> List[Any]:
    """Modal payload for a watchlist/known pathogen, with threat styling."""
    threat_level = pathogen.threat_level
    if hasattr(threat_level, 'value'):
        threat_level = threat_level.value
    # Shared threat-level definition; the banner label uses the alias and
    # carries the plain-language meaning as hover text so the modal explains
    # what the level implies (2026-08-17 reaudit).
    from nanometa_live.core.config.threat_levels import threat_level_info
    info = threat_level_info(threat_level)
    icon_el = html.I(className=f"bi {info['icon']} me-2", style={"fontSize": "20px"})
    threat_banner = html.Div([
        icon_el,
        html.Strong(
            f"{info['alias']} THREAT LEVEL",
            style={"fontSize": "16px"},
            title=info["meaning"],
        ),
        html.Div(info["meaning"], className="small fw-normal mt-1"),
    ], className=f"alert alert-{info['bootstrap']} text-center py-2 mb-0",
       style={"borderLeft": f"5px solid {info['hex']}"})

    bsl_val = pathogen.bsl
    if hasattr(bsl_val, 'value'):
        bsl_val = bsl_val.value
    bsl_text = f"BSL-{bsl_val}" if bsl_val else "BSL Unknown"

    references = build_reference_links(
        ncbi_taxid=ncbi_taxid,
        ncbi_link=getattr(wl_entry, "ncbi_link", None),
        gtdb_link=getattr(wl_entry, "gtdb_link", None),
    )
    detection_meta = build_detection_meta(
        detected_at=detected_at,
        taxonomy_validated=bool(getattr(wl_entry, "validated", False)),
        validation_date=getattr(wl_entry, "validation_date", None),
        lineage=getattr(wl_entry, "lineage", None),
        gtdb_taxonomy=getattr(wl_entry, "gtdb_taxonomy", None),
        on_watchlist=wl_entry is not None,
        sample_breakdown=sample_breakdown,
    )
    annotation = (getattr(wl_entry, "annotation", "")
                  or getattr(pathogen, "annotation", "") or "")
    return [
        True, pathogen.name, pathogen.common_name or "No common name",
        annotation,
        pathogen.category or "Uncategorized", bsl_text, reads["reads"],
        reads["abundance"], compute_detection_confidence(reads["reads_int"]),
        str(ncbi_taxid), pathogen.action_required, info["bootstrap"],
        pathogen.notes or "No additional notes available.", references,
        threat_banner, detection_meta,
        {"taxid": taxid, "name": pathogen.name, "threat_level": threat_level},
    ]


def _build_report_payload_inner(taxid: Any, config: Dict[str, Any],
                                selected_sample: Optional[str]) -> List[Any]:
    """Inner builder for :func:`build_report_payload` (may raise).

    The watchlist entry is resolved BEFORE the Kraken2 lookups so its
    ``db_taxid`` can join the candidate list -- the clicked taxid alone
    matches nothing on a GTDB/flextaxd database (all-N/A modal, 2026-08-19).
    """
    pathogen, ncbi_taxid, wl_entry = _resolve_report_pathogen(taxid)
    candidates = _report_taxid_candidates(taxid, wl_entry)
    reads = _lookup_organism_reads(candidates, config, selected_sample)
    breakdown = _lookup_sample_breakdown(candidates, config)
    detected_at = datetime.now().strftime("%Y-%m-%d %H:%M")
    if not pathogen:
        return _unwatched_payload(taxid, ncbi_taxid, reads, detected_at,
                                  breakdown)
    return _pathogen_payload(pathogen, taxid, ncbi_taxid, wl_entry, reads,
                             detected_at, breakdown)


# ----------------------------------------------------------------------------
# Clinical verdict-banner decision logic (Zone 1).
#
# The state machine below is the safety-critical core of the dashboard: it
# decides whether the operator sees ACTION REQUIRED, MONITORING, ALL CLEAR,
# SCREENING IN PROGRESS, or STANDBY. It is kept as a pure function so the
# decision can be unit-tested exhaustively in isolation from the Dash callback,
# the file I/O (Kraken load, per-sample attribution), and the component build.
# The callback computes the input booleans and the `dangerous` hit list, calls
# select_verdict(), then renders the returned descriptor.
# ----------------------------------------------------------------------------


# The descriptor dataclass and the round-3 failure states (PIPELINE_ERROR,
# RESULTS_UNAVAILABLE, the stale/error subtitle clauses) live in
# verdict_states.py; re-exported here so existing imports keep working.
from nanometa_live.app.tabs.verdict_states import (  # noqa: F401
    VerdictDescriptor,
    pipeline_error_descriptor as _pipeline_error_descriptor,
    results_unavailable_descriptor as _results_unavailable_descriptor,
    results_unreadable_descriptor as _results_unreadable_descriptor,
    with_failure_clauses as _with_failure_clauses,
)


def _screening_descriptor() -> VerdictDescriptor:
    """SCREENING IN PROGRESS: pipeline running, first results pending."""
    return VerdictDescriptor(
        state="SCREENING",
        icon="arrow-repeat", icon_color="#084298",
        title="SCREENING IN PROGRESS", subtitle="First results pending",
        sub_color="#084298", bg_color="#cfe2ff", border_color="#0d6efd",
        icon_extra_class="spin",
    )


def _standby_descriptor() -> VerdictDescriptor:
    """STANDBY: no analysis active and no data to summarise."""
    return VerdictDescriptor(
        state="STANDBY",
        icon="pause-circle", icon_color="#6c757d",
        title="STANDBY", subtitle="Start an analysis to begin",
        sub_color="#6c757d", bg_color="#f8f9fa", border_color="#6c757d",
    )


def _not_screened_descriptor() -> VerdictDescriptor:
    """NOT SCREENED: results exist but no watchlist is active.

    Distinct from ALL CLEAR on purpose. An empty hit list means one of two
    opposite things -- every watched organism was screened and none crossed its
    threshold, or nothing was screened at all -- and rendering both as a green
    all-clear asserts a negative result that was never produced. Amber rather
    than green: the run is fine, the screening is simply absent.
    """
    return VerdictDescriptor(
        state="NOT_SCREENED",
        icon="shield-slash", icon_color="#fd7e14",
        title="NOT SCREENED",
        subtitle="No watchlist active - results are not screened for pathogens",
        sub_color="#664d03", bg_color="#fff3cd", border_color="#fd7e14",
    )


#: Read count below which a negative screening result carries little weight.
#: Anchored to ``min_reads_for_validation`` (default 10), the depth the
#: pipeline already treats as the floor for confirming an organism: if a
#: detection needs that many reads to be worth validating, an absence
#: measured over fewer is not worth reporting as a clear result either.
#: This is only the FALLBACK -- every caller should pass the operator's
#: configured value, as ``update_verdict_banner`` does, so the banner, the
#: Organisms caveat and the exported report cannot describe the same depth
#: three different ways (2026-08-19).
DEFAULT_LOW_READ_FLOOR = 10


def _insufficient_reads_descriptor(
    total_reads: int, n_watched: int, highest_threshold: Optional[int] = None
) -> VerdictDescriptor:
    """A negative measured over too few reads is not a negative.

    Distinct from ALL CLEAR because the operator needs to know the result is
    thin, and distinct from NOT SCREENED because screening did run -- there was
    simply almost nothing to screen. Amber, not green: the run is fine, the
    evidence is not.

    The subtitle states the actual depth, because "too few" is only actionable
    if the operator can see how few and judge it against their own sample.
    """
    if total_reads <= 0:
        detail = (
            f"No reads were analysed, so the {n_watched} watched "
            f"organism{'s' if n_watched != 1 else ''} could not be screened"
        )
    else:
        detail = (
            f"Only {total_reads:,} read{'s' if total_reads != 1 else ''} "
            f"analysed - too few for a reliable negative across "
            f"{n_watched} watched organism{'s' if n_watched != 1 else ''}"
        )
        if highest_threshold and total_reads < highest_threshold:
            # Mathematically decisive, and worth saying: even if every read in
            # the sample were one organism, it could not reach that organism's
            # alert threshold.
            detail += (
                f"; the highest alert threshold is {highest_threshold}, "
                f"which this depth cannot reach"
            )

    return VerdictDescriptor(
        state="INSUFFICIENT_READS",
        icon="exclamation-circle", icon_color="#fd7e14",
        title="INSUFFICIENT READS",
        subtitle=detail,
        sub_color="#664d03", bg_color="#fff3cd", border_color="#fd7e14",
    )


def _all_clear_descriptor(
    n_watched: int, total_reads: Optional[int] = None
) -> VerdictDescriptor:
    """ALL CLEAR: organisms were screened at adequate depth and none was found.

    States the depth it is based on, so a negative over 34,000 reads cannot be
    confused at a glance with one over 60. The shallow and zero-read cases are
    handled by :func:`_insufficient_reads_descriptor` before reaching here.
    """
    depth = f" across {total_reads:,} reads" if total_reads else ""
    return VerdictDescriptor(
        state="ALL_CLEAR",
        icon="shield-check", icon_color="#28a745",
        title="ALL CLEAR",
        subtitle=(
            f"0 of {n_watched} watched pathogens above alert threshold{depth}"
        ),
        sub_color="#155724", bg_color="#d4edda", border_color="#28a745",
    )


def _classify_dangerous(dangerous: List[Dict[str, Any]]) -> Tuple[list, list]:
    """Split watchlist hits into (critical, high_risk) buckets.

    ``high`` and ``high_risk`` are treated as the same escalation tier; both,
    along with ``critical``, drive the ACTION REQUIRED verdict.
    """
    critical = [d for d in dangerous if d.get("threat_level") == "critical"]
    high_risk = [d for d in dangerous
                 if d.get("threat_level") in ("high", "high_risk")]
    return critical, high_risk


def _shallow_depth_clause(
    total_reads: Optional[int], low_read_floor: int
) -> str:
    """" — on only N reads total" when a detection rests on almost nothing.

    A detection always outranks depth, so this never changes the verdict; it
    only says what the verdict is standing on. ALL CLEAR already states its
    depth for exactly this reason ("so a negative over 34,000 reads cannot be
    confused at a glance with one over 60") and the detection path had no
    equivalent.

    The case that prompted it: a real negative control carrying 6 Francisella
    tularensis reads out of 11 total read as ACTION REQUIRED in wording
    identical to the same run's genuine 34,096-read detection.

    ``total_reads=None`` means undetermined and adds nothing -- an unknown
    depth must not be presented as a shallow one.
    """
    if total_reads is None or total_reads >= low_read_floor:
        return ""
    return f" — on only {total_reads:,} read{'s' if total_reads != 1 else ''} total"


def _action_required_subtitle(n_found: int, n_watched: int,
                              validation_has_results: bool,
                              depth_clause: str = "",
                              n_moderate: int = 0) -> str:
    """Subtitle for ACTION REQUIRED.

    n_found counts only entries above each pathogen's alert_threshold; the
    Organisms tab lists every watchlist hit without that gate, so the two
    counters legitimately differ. The wording makes the threshold gate
    explicit, states the depth when it is too low to stand on its own, and
    flags when confirmatory validation has not yet run.

    ``n_found`` counts the critical and high hits -- exactly those the banner
    names under "Above threshold:". Moderate hits above threshold are stated
    separately; counting them in ``n_found`` put a larger number above a
    shorter list.
    """
    sub = f"{n_found} of {n_watched} watched pathogens above alert threshold"
    if n_moderate:
        sub += f", plus {n_moderate} moderate-risk"
    sub += depth_clause
    if not validation_has_results:
        sub += " — pending confirmatory validation"
    return sub


def _detection_descriptor(
    dangerous: List[Dict[str, Any]],
    n_watched: int,
    validation_has_results: bool,
    total_reads: Optional[int],
    low_read_floor: int,
) -> VerdictDescriptor:
    """The verdict for a run that found something on the watchlist.

    A detection outranks shallow depth and always will -- suppressing an alarm
    because the run was thin is the one thing this must not do. But the banner
    should say what it is standing on: a real negative control carrying 6
    Francisella tularensis reads out of 11 total read exactly like the same
    run's genuine 34,096-read detection.
    """
    depth_clause = _shallow_depth_clause(total_reads, low_read_floor)
    critical, high_risk = _classify_dangerous(dangerous)
    if critical or high_risk:
        return VerdictDescriptor(
            state="ACTION_REQUIRED",
            icon="exclamation-octagon-fill", icon_color="#8b0000",
            title="ACTION REQUIRED",
            subtitle=_action_required_subtitle(
                len(critical) + len(high_risk), n_watched,
                validation_has_results, depth_clause,
                n_moderate=len(dangerous) - len(critical) - len(high_risk)),
            sub_color="#721c24", bg_color="#f8d7da",
            border_color="#8b0000",
            show_icon_mobile=True, needs_attribution=True,
        )
    return VerdictDescriptor(
        state="MONITORING",
        icon="eye-fill", icon_color="#fd7e14",
        title="MONITORING",
        subtitle="Moderate-risk species found" + depth_clause,
        sub_color="#664d03", bg_color="#fff3cd", border_color="#fd7e14",
    )



def _subthreshold_descriptor(
    subthreshold: List[Dict[str, Any]], n_watched: int,
    total_reads: Optional[int] = None,
) -> VerdictDescriptor:
    """Watchlist organisms found, all below their own alert thresholds.

    Amber, never green. The threshold an operator sets decides whether a hit
    raises an ALARM; it does not decide whether the hit EXISTS. Reporting
    "ALL CLEAR" over 8 reads of a Tier-1 select agent -- while the Organisms
    tab and the exported report both marked it DETECTED -- was the sharpest
    cross-surface disagreement in the tool (measured on the 2026-08-19
    dilution run, barcode03). Green is now reserved for a screen that found
    nothing at all.

    Names the organisms, because a verdict that will not say what it saw
    sends the operator hunting across tabs for it.
    """
    names = []
    for hit in subthreshold:
        name = str(hit.get("name") or "").strip()
        if name and name not in names:
            names.append(name)
    shown = ", ".join(names[:3])
    if len(names) > 3:
        shown += f" (+{len(names) - 3} more)"
    n = len(subthreshold)
    depth = f", across {total_reads:,} reads" if total_reads else ""
    return VerdictDescriptor(
        state="MONITORING",
        icon="eye-fill", icon_color="#fd7e14",
        title="BELOW ALERT THRESHOLD",
        subtitle=(
            f"{n} watched organism{'s' if n != 1 else ''} detected below "
            f"the alert threshold{depth}: {shown}. Not an alarm -- but not a "
            "clear screen either."
        ),
        sub_color="#664d03", bg_color="#fff3cd", border_color="#fd7e14",
    )


def _starting_verdict(pipeline_error, detail) -> VerdictDescriptor:
    """The overall_status == "starting" branch of select_verdict (pure).

    Reached only with no data in hand (see ``_starting_applies``).
    """
    if pipeline_error:
        return _pipeline_error_descriptor(detail, has_partial_data=False)
    return _screening_descriptor()


def _data_verdict(
    *,
    dangerous,
    subthreshold,
    n_watched,
    validation_has_results,
    total_reads,
    low_read_floor,
    highest_alert_threshold,
    pipeline_error,
    pipeline_error_detail,
    stale_samples,
    run_stopped=False,
    stop_reason=None,
    failed_tasks=0,
    input_layout_mismatch=None,
    batch_progress_clause=None,
    disk_low=None,
    unreadable_samples=0,
) -> VerdictDescriptor:
    """The data-available branch of select_verdict (extracted, still pure).

    Precedence: detection > run health > not-screened > depth >
    sub-threshold > all-clear. A hit outranks run health -- a verdict never
    suppresses a hit -- but run health outranks every non-detection state.
    """
    health = dict(stale_samples=stale_samples, run_stopped=run_stopped,
                  stop_reason=stop_reason, failed_tasks=failed_tasks,
                  input_layout_mismatch=input_layout_mismatch,
                  batch_progress_clause=batch_progress_clause,
                  disk_low=disk_low, unreadable_samples=unreadable_samples)
    if dangerous:
        return _with_failure_clauses(
            _detection_descriptor(
                dangerous, n_watched, validation_has_results,
                total_reads, low_read_floor,
            ),
            pipeline_error=pipeline_error,
            pipeline_error_detail=pipeline_error_detail,
            **health,
        )
    if pipeline_error:
        if subthreshold:
            return _with_failure_clauses(
                _subthreshold_descriptor(subthreshold, n_watched, total_reads),
                pipeline_error=True,
                pipeline_error_detail=pipeline_error_detail,
                **health,
            )
        return _pipeline_error_descriptor(
            pipeline_error_detail, has_partial_data=True)
    # No hits. Whether that is reassuring depends entirely on whether
    # anything was screened -- see _not_screened_descriptor.
    if not n_watched:
        return _not_screened_descriptor()

    # An absence measured over almost no reads is not evidence of absence.
    # Only applied when the caller supplies a depth: passing None keeps the
    # previous behaviour for callers that cannot determine it, rather than
    # silently treating "unknown" as "zero".
    if total_reads is not None and total_reads < low_read_floor:
        return _insufficient_reads_descriptor(
            total_reads, n_watched, highest_alert_threshold
        )

    # Found something, just not loudly enough to alarm. Shown here so a
    # sub-threshold detection can never hide behind a green banner
    # (2026-08-19 operator decision).
    if subthreshold:
        return _with_failure_clauses(
            _subthreshold_descriptor(subthreshold, n_watched, total_reads),
            **health,
        )

    return _with_failure_clauses(
        _all_clear_descriptor(n_watched, total_reads),
        **health,
    )


def _run_health(stale_samples, run_stopped, stop_reason, failed_tasks,
                input_layout_mismatch, batch_progress_clause=None,
                disk_low=None, unreadable_samples=0):
    """The run-health inputs a data-state verdict carries into its subtitle."""
    return dict(stale_samples=stale_samples, run_stopped=run_stopped,
                stop_reason=stop_reason, failed_tasks=failed_tasks,
                input_layout_mismatch=input_layout_mismatch,
                batch_progress_clause=batch_progress_clause,
                disk_low=disk_low, unreadable_samples=unreadable_samples)


def _starting_applies(overall_status_starting: bool, results_dir_lost: bool,
                      main_dir_available: bool, load_failed: bool,
                      has_data: bool) -> bool:
    """Whether the transitional starting state may be shown (select_verdict).

    "Starting" means the run is active and a read of the results gave zero
    reads. The flag comes from a status cache that may be one render behind;
    data read for this verdict outranks it and goes to the data branch, where
    a detection wins and a pipeline error is noted beside it. Two other
    conditions read as zero reads and must not be shown as SCREENING, so each
    falls through to the no-data tail instead:

    - a results directory that existed and is gone. With the starting branch
      checked first, a run whose results folder disappeared kept reading
      SCREENING (found 2026-11-26); the tail reports the lost directory
      before anything else. A directory that was never created is not lost
      (``results_dir_lost`` is False for it), so the first seconds of a run
      in a new folder still read SCREENING.
    - a read that failed. The tail reports RESULTS UNREADABLE, after a lost
      directory and a pipeline error (found by the review of 2026-11-26).
    """
    if not overall_status_starting or load_failed or has_data:
        return False
    return not (results_dir_lost and not main_dir_available)


def select_verdict(
    *,
    has_config: bool,
    pipeline_running: bool,
    overall_status_starting: bool,
    main_dir_available: bool,
    kraken_has_data: bool,
    dangerous: List[Dict[str, Any]],
    subthreshold: Optional[List[Dict[str, Any]]] = None,
    n_watched: int,
    validation_has_results: bool,
    total_reads: Optional[int] = None,
    low_read_floor: int = DEFAULT_LOW_READ_FLOOR,
    highest_alert_threshold: Optional[int] = None,
    pipeline_error: bool = False,
    pipeline_error_detail: Optional[str] = None,
    results_dir_lost: bool = False,
    stale_samples: int = 0,
    run_stopped: bool = False,
    stop_reason: Optional[str] = None,
    failed_tasks: int = 0,
    input_layout_mismatch: Optional[str] = None,
    batch_progress_clause: Optional[str] = None,
    disk_low: Optional[str] = None,
    load_failed: bool = False,
    load_error: Optional[str] = None,
    unreadable_samples: int = 0,
) -> VerdictDescriptor:
    """Pure decision: pick the verdict banner state from the analysis inputs.

    Precedence: no config -> SCREENING/STANDBY; starting -> SCREENING (a
    dead pipeline outranks it, and so does a results directory that existed
    and is gone); data present -> ``_data_verdict`` (a hit
    always wins, ``pipeline_error`` outranks every non-hit state); no data
    -> ``_no_data_verdict`` (RESULTS UNAVAILABLE, PIPELINE ERROR, RESULTS
    UNREADABLE, SCREENING while running, else STANDBY). The run-health
    inputs become subtitle clauses on the data states so frozen or partial
    numbers cannot present as live, complete ones.
    """
    if not has_config:
        return _screening_descriptor() if pipeline_running else _standby_descriptor()

    has_data = bool(main_dir_available and kraken_has_data)
    if _starting_applies(overall_status_starting, results_dir_lost,
                         main_dir_available, load_failed, has_data):
        # A dead pipeline outranks the transitional starting state
        # (live drill 2026-08-24: a crash during startup rendered
        # eternal SCREENING).
        return _starting_verdict(pipeline_error, pipeline_error_detail)

    if has_data:
        return _data_verdict(
            dangerous=dangerous, subthreshold=subthreshold,
            n_watched=n_watched,
            validation_has_results=validation_has_results,
            total_reads=total_reads, low_read_floor=low_read_floor,
            highest_alert_threshold=highest_alert_threshold,
            pipeline_error=pipeline_error,
            pipeline_error_detail=pipeline_error_detail,
            **_run_health(stale_samples, run_stopped, stop_reason,
                          failed_tasks, input_layout_mismatch,
                          batch_progress_clause, disk_low, unreadable_samples),
        )

    return _no_data_verdict(
        results_dir_lost=results_dir_lost,
        main_dir_available=main_dir_available,
        pipeline_error=pipeline_error,
        pipeline_error_detail=pipeline_error_detail,
        pipeline_running=pipeline_running,
        load_failed=load_failed,
        load_error=load_error,
    )


def _no_data_verdict(
    *, results_dir_lost, main_dir_available, pipeline_error,
    pipeline_error_detail, pipeline_running, load_failed=False,
    load_error=None,
) -> VerdictDescriptor:
    """The no-Kraken-data tail of select_verdict (pure)."""
    # A directory that held data earlier and is now unreadable is an event
    # (unmounted volume, deleted folder), not idleness -- and a crashed run
    # with no output is a failure, not standby.
    if results_dir_lost and not main_dir_available:
        return _results_unavailable_descriptor()
    if pipeline_error:
        return _pipeline_error_descriptor(
            pipeline_error_detail, has_partial_data=False)
    # The loader raised: "we could not read" is not "nothing to read"
    # (field audit 2026-10-28, M1).
    if load_failed:
        return _results_unreadable_descriptor(load_error)

    # Results directory present but no rows yet, pipeline still producing them.
    if main_dir_available and pipeline_running:
        return _screening_descriptor()

    return _standby_descriptor()


def _fingerprint_marks_dir_seen(fingerprint: Any) -> bool:
    """Has the results-fingerprint Store ever seen the results directory?

    The RESULTS UNAVAILABLE state is for a directory that held data and is
    now unreadable. The fingerprint string is never empty (it hashes the
    path), so a truthiness test rendered a never-created directory as lost
    before every Start (round-4 audit, H23). The Store now carries a sticky
    ``dir_seen``; a bare string or a dict without the key keeps the previous
    meaning so older Stores render as before.
    """
    if not fingerprint:
        return False
    if isinstance(fingerprint, dict):
        return bool(fingerprint.get("dir_seen", True))
    return True


def _get_idle_alerts() -> Tuple:
    """Return idle state for the alerts callback (D3d, 3 outputs)."""
    empty_alerts = html.Div([
        html.I(className="bi bi-check-circle text-success", style={"fontSize": "48px"}),
        html.H5("No Active Alerts", className="mt-3 mb-2"),
        html.P("System is operating normally", className="text-muted mb-0")
    ], className="text-center py-4")
    return (empty_alerts, "0", "secondary")


def _get_error_alerts(error_msg: str) -> Tuple:
    """Return error state for the alerts callback (D3d, 3 outputs)."""
    error_alert = [{
        "message": f"Error loading dashboard data: {error_msg}",
        "severity": "danger",
        "timestamp": "Just now"
    }]
    return (create_alerts_list(error_alert), "1", "danger")


def _calculate_overall_status(
    main_dir: str,
    config: Dict[str, Any],
    available_samples: List[str],
    pipeline_running: bool = False
) -> Dict[str, Any]:
    """
    Calculate overall analysis status from available data.

    Args:
        main_dir: Main analysis directory
        config: Application configuration
        available_samples: List of sample names
        pipeline_running: Whether the pipeline is actively running

    Returns:
        Dict with overall status metrics
    """
    visualization_only = config.get("visualization_only", False)

    # Filter out "All Samples" pseudo-sample
    real_samples = [s for s in available_samples if s != "All Samples"]
    total_samples = len(real_samples)

    # Load Kraken data for all samples (with safe error handling)
    kraken_df = safe_load_kraken_data(main_dir, "All Samples")

    # Calculate metrics. Use root.cumul_reads + unclassified.cumul_reads
    # (i.e. the total number of reads classified plus those rejected),
    # not sum(reads) which only counts per-rank assignments and
    # collapses to 0 when every read is parked at root level (the
    # degenerate-input case caught by the 2026-05-06 audit).
    classified, unclassified, _ = get_classification_stats(kraken_df)
    total_reads = classified + unclassified

    # Estimate quality score from data (simplified)
    quality_score = _estimate_quality_score(main_dir, kraken_df)

    # Count organisms by the Organisms tab's rule (species with reads plus
    # genus-only identifications, cumulative reads); direct reads put the
    # Dashboard at 1 against the Organisms tab's 2 for one sample.
    organisms_detected = count_organisms_found(kraken_df)

    # Determine overall status
    if visualization_only and not pipeline_running:
        overall_status = "viewing"
    elif pipeline_running and total_reads == 0:
        overall_status = "starting"  # Pipeline running but no data processed yet
    elif quality_score is not None and quality_score < 60:
        overall_status = "warning"
    elif organisms_detected > 100:
        overall_status = "warning"  # Too many species might indicate contamination
    else:
        overall_status = "success"

    # Count samples processed (have Kraken output)
    samples_processed = _count_processed_samples(main_dir, real_samples)

    return {
        "status": overall_status,
        "total_reads": total_reads,
        "quality_score": quality_score,
        "organisms_detected": organisms_detected,
        "samples_processed": samples_processed,
        "total_samples": total_samples
    }


def run_status_for_alerts(backend_status: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """The run-state keys ``_generate_alerts`` reads, from the backend status.

    ``_generate_alerts`` took these keys from the overall-status dict, which
    ``_calculate_overall_status`` never wrote, so the engine saw a run that
    was never running, never completed, had no errors and no files: its
    completion alert and its error alert could not fire (bug audit
    2026-11-06, item 37). ``compute_overall_status_cache`` now merges this
    dict into the cache from the backend status it already holds.

    Translates the BackendManager status names (``files_processed``,
    ``files_waiting``, the ``errors`` list) to the alert engine's
    (``processed_files``, ``pending_files`` = waiting minus processed,
    ``error_count``) and carries
    ``running`` / ``completed`` through. Every value is a plain bool or int,
    so the result can ride the ``dashboard-overall-status-cache`` Store.
    """
    status = backend_status or {}
    waiting = int(status.get("files_waiting") or 0)
    processed = int(status.get("files_processed") or 0)
    return {
        "running": bool(status.get("running", False)),
        "completed": bool(status.get("completed", False)),
        "error_count": len(status.get("errors") or []),
        # files_waiting counts every read file in the watched folder,
        # processed or not; passed through as pending, a mostly classified
        # 400-file real-time folder raised "High number of pending files:
        # 400" (threshold 50). Pending is the part not yet processed.
        "pending_files": max(0, waiting - processed),
        "processed_files": processed,
    }


def _estimate_quality_score(main_dir: str, kraken_df: pd.DataFrame) -> Optional[int]:
    """
    Estimate a simplified 0-100 quality score for nanopore data.

    Uses appropriate scaling for nanopore sequencing where Q10-15 is typical.
    Prioritizes seqkit Q20% metric when available as it's more meaningful.

    Args:
        main_dir: Main analysis directory
        kraken_df: Kraken classification dataframe

    Returns:
        Quality score 0-100, or None if cannot be calculated
    """
    try:
        score = None

        # Try seqkit first - Q20% is a meaningful quality metric
        qc_stats = get_qc_stats(main_dir)
        if qc_stats.get('source') == 'seqkit':
            q20_pct = qc_stats.get('q20_percent', 0)
            if q20_pct > 0:
                # Q20% directly maps to quality score (66% Q20 = 66 score)
                score = int(q20_pct)
                logger.debug(f"Quality score from seqkit Q20%: {score}")

        # Fallback to NanoPlot if seqkit not available
        if score is None:
            nanoplot_stats = load_nanoplot_stats(main_dir)
            if nanoplot_stats.get('mean_read_quality', 0) > 0:
                # For nanopore, Q10 is passing, Q15 is good, Q20+ is excellent
                # Scale: Q10 = 70%, Q15 = 85%, Q20 = 100%
                q_score = nanoplot_stats['mean_read_quality']
                if q_score >= 20:
                    score = 100
                elif q_score >= 15:
                    score = 85 + int((q_score - 15) * 3)  # 85-100 for Q15-20
                elif q_score >= 10:
                    score = 70 + int((q_score - 10) * 3)  # 70-85 for Q10-15
                else:
                    score = max(30, int(q_score * 7))  # Below Q10 is concerning
                logger.debug(f"Quality score from NanoPlot Q{q_score}: {score}")

        # No measured quality: no score. A read-length proxy (under 1 kb ->
        # 50) used to fill the gap, and the alert panel reported it as
        # "Overall quality is 50.0%" beside a "--" quality tile.
        if score is None:
            return None

        # Adjust based on N50 (bonus for good read lengths)
        nanoplot_stats = load_nanoplot_stats(main_dir)
        # An unknown N50 (None, or 0 when absent) is not a short-read N50:
        # pooled seqkit rows report None, and penalising it as "very short
        # reads" lowered the score for missing data.
        n50 = nanoplot_stats.get('read_length_n50') or 0
        if n50 > 5000:
            score = min(100, score + 5)  # Bonus for long reads
        elif 0 < n50 < 1000:
            score -= 10  # Penalty for very short reads

        # Minor adjustment for classification rate (but don't over-penalize)
        if not kraken_df.empty and "reads" in kraken_df.columns:
            total_reads = kraken_df["reads"].sum()
            if total_reads > 0:
                unclassified = kraken_df[kraken_df["name"].str.contains("unclassified", case=False, na=False)]
                if not unclassified.empty:
                    unclassified_pct = (unclassified["reads"].sum() / total_reads) * 100
                    # Only penalize extremely high unclassified rates
                    if unclassified_pct > 70:
                        score -= 10
                    elif unclassified_pct > 50:
                        score -= 5

        return max(0, min(100, score))

    except Exception as e:
        logger.warning(f"Error estimating quality score: {e}")
        return None


def _count_processed_samples(main_dir: str, samples: List[str]) -> int:
    """Count how many samples have been processed (have Kraken output).

    One directory scan answers for every sample; the previous per-sample
    ``glob.glob`` was S full-directory pattern matches per tick to derive
    a single integer (round-2 audit, 2026-08-22). Semantics unchanged:
    a sample counts when any top-level ``kraken2/*.txt`` filename contains
    its name.
    """
    kraken_dir = os.path.join(main_dir, "kraken2")
    if not os.path.exists(kraken_dir):
        return 0

    try:
        with os.scandir(kraken_dir) as it:
            txt_names = [
                e.name for e in it
                if e.name.endswith(".txt") and e.is_file(follow_symlinks=False)
            ]
    except OSError:
        return 0

    return sum(
        1 for sample in samples
        if any(sample in name for name in txt_names)
    )


def _generate_status_display(status: str) -> Tuple[Dict, str, str, str, str, str, str]:
    """
    Generate status indicator style, icon, text, subtitle, label text, label icon, and CSS class.

    Args:
        status: "starting", "success", "viewing", "warning", or "danger"

    Returns:
        Tuple of (style_dict, icon_class, status_text, subtitle_text,
                  label_text, label_icon, css_class)
    """
    status_config = {
        "starting": {
            "color": "#0d6efd",  # Blue
            "icon": "bi bi-hourglass-split",
            "text": "ACTIVE - Waiting for first results",
            "subtitle": "Pipeline is running, waiting for first results...",
            "label": "ACTIVE",
            "label_icon": "bi bi-hourglass-split ms-1",
            "css_class": "status-running"
        },
        "success": {
            "color": "#28a745",  # Green
            "icon": "bi bi-check-circle",
            "text": "ACTIVE - Analyzing samples",
            "subtitle": "All systems operating normally",
            "label": "ACTIVE",
            "label_icon": "bi bi-check-circle-fill ms-1",
            "css_class": "status-good"
        },
        "viewing": {
            "color": "#17a2b8",  # Teal/Info
            "icon": "bi bi-eye",
            "text": "COMPLETE - Results available",
            "subtitle": "Viewing existing results",
            "label": "COMPLETE",
            "label_icon": "bi bi-eye-fill ms-1",
            "css_class": "status-good"
        },
        "warning": {
            "color": "#ffc107",  # Amber
            "icon": "bi bi-exclamation-circle",
            "text": "ACTIVE - Review alerts below",
            "subtitle": "Review alerts below",
            "label": "ATTENTION",
            "label_icon": "bi bi-exclamation-triangle-fill ms-1",
            "css_class": "status-warning"
        },
        "danger": {
            "color": "#dc3545",  # Red
            "icon": "bi bi-x-circle",
            "text": "ERROR - Check setup",
            "subtitle": "Immediate action required - check settings",
            "label": "ERROR",
            "label_icon": "bi bi-x-circle-fill ms-1",
            "css_class": "status-danger"
        }
    }

    config = status_config.get(status, status_config["success"])

    # Background color is handled by CSS classes (status-good, status-warning, etc.)
    # Only set layout properties here to avoid inline vs CSS conflicts
    style = {
        "width": "80px",
        "height": "80px",
        "borderRadius": "50%",
        "display": "flex",
        "alignItems": "center",
        "justifyContent": "center",
    }

    return (
        style,
        config["icon"],
        config["text"],
        config["subtitle"],
        config["label"],
        config["label_icon"],
        config["css_class"]
    )


def _format_time_elapsed(start_time: Optional[str],
                         ended_at: Optional[str] = None) -> str:
    """
    Format elapsed time since analysis start.

    Args:
        start_time: ISO format timestamp string
        ended_at: ISO timestamp the run ended, for a finished run. The clock
            stops there; without it a re-render after the run showed the
            wall-clock time since Start.

    Returns:
        Formatted time string (HH:MM:SS)
    """
    if not start_time:
        return "00:00:00"

    try:
        start_dt = datetime.fromisoformat(start_time)
        end_dt = datetime.fromisoformat(ended_at) if ended_at else datetime.now()
        elapsed = end_dt - start_dt
        hours, remainder = divmod(int(elapsed.total_seconds()), 3600)
        minutes, seconds = divmod(remainder, 60)
        return f"{hours:02d}:{minutes:02d}:{seconds:02d}"
    except (ValueError, TypeError):
        return "00:00:00"


def _collect_samples_data(main_dir: str, available_samples: List[str]) -> List[Dict[str, Any]]:
    """
    Collect detailed sample data from analysis results.

    Args:
        main_dir: Main data directory
        available_samples: List of available sample names

    Returns:
        List of dictionaries containing sample information with enhanced columns
    """
    # Filter out "All Samples"
    real_samples = [s for s in available_samples if s != "All Samples"]

    if not real_samples:
        return []

    samples_data = []
    for sample in real_samples:
        try:
            # Load sample-specific Kraken data
            kraken_df = load_kraken_data(main_dir, sample)

            # Initialize default values
            reads = 0
            organisms = 0
            quality = "Pending"
            status = "Processing"
            total_bases = 0
            mean_q = 0.0
            n50 = 0
            class_rate: Optional[float] = None
            pass_rate = 100.0

            if not kraken_df.empty:
                # Same definition as the Dashboard tile: root + unclassified
                # cumulative reads (never kraken_df["reads"].sum()).
                classified_reads, unclassified_reads, rate = get_classification_stats(kraken_df)
                reads = classified_reads + unclassified_reads
                organisms = count_organisms_found(kraken_df)

                if reads == 0:
                    # A report with no reads (nanometanf's placeholder for a
                    # sample that produced nothing) is not a result: it must
                    # not be graded, least of all as the best grade.
                    quality = "No reads"
                    status = "No reads"
                else:
                    class_rate = rate
                    unclassified_pct = 100.0 - rate
                    if unclassified_pct < 30:
                        quality = "Good"
                        status = "Complete"
                    elif unclassified_pct < 50:
                        quality = "Fair"
                        status = "Needs Review"
                    else:
                        quality = "Poor"
                        status = "Issue Detected"

            # Try seqkit stats FIRST (per-sample data from chopper QC)
            seqkit_df = load_seqkit_stats(main_dir, sample)
            if not seqkit_df.empty:
                # seqkit provides per-sample stats: sum_len, N50, AvgQual
                total_bases = int(seqkit_df['sum_len'].sum()) if 'sum_len' in seqkit_df.columns else 0
                # None (unknown) for a sum of batches; rendered as "--".
                n50 = summarize_seqkit_rows(seqkit_df)["n50"] or 0
                mean_q = float(seqkit_df['AvgQual'].iloc[0]) if 'AvgQual' in seqkit_df.columns and len(seqkit_df) > 0 else 0.0
                logger.debug(f"Sample {sample}: Using seqkit stats - bases={total_bases}, n50={n50}, mean_q={mean_q}")
            else:
                # Fall back to NanoPlot stats (may be per-sample or aggregated)
                nanoplot_stats = load_nanoplot_stats(main_dir, sample) if sample else {}
                if nanoplot_stats and nanoplot_stats.get("number_of_reads", 0) > 0:
                    total_bases = nanoplot_stats.get("total_bases", 0)
                    mean_q = nanoplot_stats.get("mean_read_quality", 0.0)
                    n50 = nanoplot_stats.get("read_length_n50") or 0
                    logger.debug(f"Sample {sample}: Using NanoPlot stats - bases={total_bases}, n50={n50}, mean_q={mean_q}")

            # Format bases for display
            if total_bases >= 1_000_000_000:
                bases_str = f"{total_bases / 1_000_000_000:.1f} Gb"
            elif total_bases >= 1_000_000:
                bases_str = f"{total_bases / 1_000_000:.1f} Mb"
            elif total_bases >= 1_000:
                bases_str = f"{total_bases / 1_000:.1f} kb"
            elif total_bases > 0:
                bases_str = f"{total_bases} bp"
            else:
                bases_str = "--"

            # Format N50 for display
            if n50 >= 1_000:
                n50_str = f"{n50 / 1_000:.1f}k"
            elif n50 > 0:
                n50_str = str(n50)
            else:
                n50_str = "--"

            samples_data.append({
                "sample": sample,
                "status": status,
                "quality": quality,
                "organisms": organisms,
                "reads": f"{reads:,}",
                "bases": bases_str,
                "mean_q": f"{mean_q:.1f}" if mean_q > 0 else "--",
                "n50": n50_str,
                # A measured 0.0% is shown as such; "--" means not measured.
                "class_rate": f"{class_rate:.1f}%" if class_rate is not None else "--",
                "pass_rate": f"{pass_rate:.1f}%",
            })

        except Exception as e:
            logger.error(f"Error processing sample {sample}: {e}")
            samples_data.append({
                "sample": sample,
                "status": "Error",
                "quality": "Error",
                "organisms": 0,
                "reads": "0",
                "bases": "--",
                "mean_q": "--",
                "n50": "--",
                "class_rate": "--",
                "pass_rate": "--",
            })

    return samples_data


def _generate_alerts(
    overall_status: Dict[str, Any],
    main_dir: str,
    config: Dict[str, Any],
    samples_data: List[Dict[str, Any]],
    taxid_to_samples: Optional[Dict[int, List[Dict[str, Any]]]] = None
) -> List[Dict[str, Any]]:
    """
    Generate alerts using the AlertEngine.

    Args:
        overall_status: Overall system status
        main_dir: Main data directory
        config: Application configuration
        samples_data: List of sample information
        taxid_to_samples: Optional pre-built per-taxid attribution. Built here
            from ``samples_data`` when omitted so pathogen alerts name their
            samples; the per-sample loads share the loader cache with the
            other callbacks on the same tick.

    Returns:
        List of alert dictionaries
    """
    # Get global alert engine instance
    alert_engine = get_alert_engine()

    # Prepare status dictionary for alert engine. The cache carries these
    # keys from the backend status (run_status_for_alerts).
    status = {
        "running": overall_status.get("running", False),
        "completed": overall_status.get("completed", False),
        "error_count": overall_status.get("error_count", 0),
        "pending_files": overall_status.get("pending_files", 0),
        "processed_files": overall_status.get("processed_files", 0)
    }

    # Prepare samples list for alert engine
    samples = []
    for sample in samples_data:
        # Convert sample data to format expected by alert engine
        reads_str = sample.get("reads", "0")
        reads = int(reads_str.replace(",", "")) if isinstance(reads_str, str) else reads_str

        # Estimate pass rate from quality label (e.g. "Good", "Fair")
        quality = sample.get("quality", "--")
        if "Excellent" in quality:
            pass_rate = 95
        elif "Good" in quality:
            pass_rate = 80
        elif "Fair" in quality:
            pass_rate = 65
        elif "Poor" in quality:
            pass_rate = 40
        else:
            pass_rate = 100  # Unknown, assume ok

        samples.append({
            "name": sample.get("sample", "Unknown"),
            "reads": reads,
            "pass_rate": pass_rate,
            "status": sample.get("status", "unknown")
        })

    # Prepare QC stats - use actual classification data from Kraken2
    # instead of the crude heuristic _estimate_classified_rate. None means
    # "not measured" (no report, or a report with no reads): the engine
    # skips the check rather than reading 0.0 as a measured rate.
    actual_classified_rate: Optional[float] = None
    try:
        kraken_df = load_kraken_data(main_dir, "All Samples")
        if not kraken_df.empty:
            classified_reads, unclassified_reads, _ = get_classification_stats(kraken_df)
            total_kr = classified_reads + unclassified_reads
            if total_kr > 0:
                actual_classified_rate = (classified_reads / total_kr) * 100
    except Exception:
        # Falling back to an organism-count estimator means the operator
        # sees a plausible but synthetic Zone 3 number. Log the fallback
        # so it surfaces in the terminal; the dashboard itself remains
        # responsive rather than crashing on a transient kraken read.
        logger.warning(
            "compute_qc_stats_for_zone3: kraken load failed; using estimator",
            exc_info=True,
        )
        actual_classified_rate = _estimate_classified_rate(overall_status.get("organisms_detected", 0))

    qc_stats = {
        "total_reads": overall_status.get("total_reads", 0),
        "pass_rate": _estimate_pass_rate_from_quality(overall_status.get("quality_score")),
        "classified_rate": actual_classified_rate
    }

    # Load detected organisms for pathogen checking
    detected_organisms = []
    # Get only ENABLED watchlist entries for alerting
    species_of_interest = _get_active_watchlist_entries(config)

    try:
        kraken_df = load_kraken_data(main_dir, "All Samples")
        if not kraken_df.empty:
            # Filter to species level with meaningful read counts (vectorized)
            species_df = _species_discovery_df(kraken_df)
            detected_organisms = _species_df_to_organisms(species_df)
    except Exception as e:
        logger.error(f"Error loading organisms for pathogen check: {e}")

    if taxid_to_samples is None:
        sample_names = [s["name"] for s in samples if s.get("name")]
        try:
            from nanometa_live.app.utils.organisms_memo import (
                get_per_sample_organisms_cached,
            )
            taxid_to_samples = get_per_sample_organisms_cached(
                main_dir, sample_names, config
            )
        except Exception as e:
            logger.debug(f"Per-sample attribution unavailable for alerts: {e}")
            taxid_to_samples = {}

    # Generate alerts using alert engine (now includes pathogen detection)
    alerts = alert_engine.generate_alerts(
        status,
        samples,
        qc_stats,
        detected_organisms=detected_organisms,
        watched_species=species_of_interest,
        taxid_to_samples=taxid_to_samples
    )

    return alerts


def _estimate_pass_rate_from_quality(quality_score: Optional[int]) -> float:
    """
    Map quality score to pass rate for alerts.

    The quality_score is now already a meaningful 0-100 value based on
    nanopore-appropriate metrics (Q20% from seqkit or scaled Q-score).

    Args:
        quality_score: Quality score from _estimate_quality_score (0-100)

    Returns:
        Pass rate percentage for alert thresholds
    """
    if quality_score is None:
        return 100.0
    # Quality score is already a 0-100 value, use directly
    return float(max(0, min(100, quality_score)))


def _estimate_classified_rate(organisms: int) -> float:
    """Estimate classification rate from organism count."""
    if organisms == 0:
        return 0.0
    # Rough heuristic: more organisms = better classification
    # This is simplified - real calculation needs actual classified/unclassified counts
    return min(100, 30 + (organisms * 0.5))


def _get_alerts_badge_color(alerts_data: List[Dict[str, Any]]) -> str:
    """Determine badge color based on highest alert severity."""
    if not alerts_data:
        return "secondary"

    severities = [alert.get("severity", "info") for alert in alerts_data]

    if "critical" in severities or "danger" in severities:
        return "danger"
    elif "warning" in severities:
        return "warning"
    elif "info" in severities:
        return "info"
    else:
        return "success"


def _create_pathogen_alert_panel(
    detected_organisms: List[Dict[str, Any]],
    watched_species: Optional[List[Dict[str, Any]]] = None,
    config: Optional[Dict[str, Any]] = None,
    taxid_to_samples: Optional[Dict[int, List[Dict[str, Any]]]] = None,
    main_dir: Optional[str] = None,
) -> Tuple[html.Div, Dict[str, str]]:
    """
    Create pathogen alert panel based on detected dangerous organisms.

    Args:
        detected_organisms: List of organisms from Kraken2 classification
        watched_species: Optional user-configured watchlist (legacy, kept for compatibility)
        config: Application configuration dict (used for taxid mapping)
        taxid_to_samples: Per-taxid sample attribution dict built by
            _load_per_sample_organisms (keyed by Kraken2 db taxid)
        main_dir: Pipeline results directory; used to load
            ``validation_results.json`` so each pathogen-alert card can
            render a "Validated 95%" / "Partial" / "Not validated" /
            "Pending" badge. Falls through to no badge when main_dir
            is empty or no validation entry exists for the
            (sample, taxid) pair (the case for runs where validation
            has not been enabled).

    Returns:
        Tuple of (alert_panel_component, container_style)
    """
    if not detected_organisms:
        return html.Div(), {"display": "none"}

    taxid_to_samples = taxid_to_samples or {}
    # Load validation lookup once per call. Cheap (single JSON read +
    # in-memory dict build) and avoids re-parsing inside the per-detection
    # loop below. Returns {} when validation has not run.
    validation_lookup = _load_validation_lookup(main_dir or "")

    try:
        # Check for dangerous pathogens using proper taxid mapping
        # This handles GTDB databases where Kraken2 taxids differ from NCBI taxids
        dangerous_detections = _check_pathogens_with_mapping(detected_organisms, config)

        if not dangerous_detections:
            return html.Div(), {"display": "none"}

        # Build alert components
        alert_components = []
        watch_components = []
        critical_count = 0
        high_count = 0
        watch_count = 0

        # Display cap: every hit is still counted (tier counts + the
        # overflow row state the total), but only the first
        # ALERT_PANEL_CARD_CAP cards are built. Detections arrive
        # threat-sorted, so the cap can never hide the worst hits, and the
        # verdict banner remains the uncapped alarm surface. Uncapped, 129
        # hits x per-sample popovers were 17.8k-55k components per tick
        # (round-2 audit, 2026-08-22).
        overflow_detections = dangerous_detections[ALERT_PANEL_CARD_CAP:]
        # One lazy popover per resolved attribution key: two entries can
        # legitimately share a database node (GTDB folds B. mallei into
        # pseudomallei), and duplicate dict ids tear Dash's bookkeeping --
        # the second card falls back to the eager popover.
        used_attribution_keys: set = set()

        for detection in dangerous_detections:
            threat_level = detection.get("threat_level", "moderate")
            pathogen_name = detection.get("name", "Unknown organism")
            common_name = detection.get("common_name", "")
            reads = detection.get("reads", 0)
            abundance = detection.get("abundance", 0.0)
            action = detection.get("action_required", "Follow biosafety protocols")
            taxid = detection.get("taxid")

            # Resolve per-sample attribution: prefer the Kraken2 db taxid used
            # during detection, fall back to the NCBI taxid stored on the
            # watchlist entry. Shared with the verdict banner so the two
            # cannot drift.
            detection_samples = samples_for_detection(detection, taxid_to_samples)

            # Cross-sample validation summary for this watchlist hit. Returns
            # None when no sample in the detection has a validation entry --
            # the alert components treat None as "validation not run" and
            # render "Pending" only when validation_lookup is non-empty (i.e.
            # validation has run for OTHER taxids), suppressing the badge
            # entirely otherwise.
            validation = _summarise_validation_for_taxid(
                detection_samples, taxid, validation_lookup
            )
            if validation is None and validation_lookup:
                # Validation has run elsewhere but produced no result for
                # this (sample, taxid). Surface as "Pending" so the operator
                # sees the gap rather than a silent omission.
                validation = {
                    "status": "pending",
                    "identity": 0.0,
                    "method": "",
                    "n_validated": 0,
                    "n_samples": len(detection_samples),
                }

            # The resolved attribution key: the same lookup order
            # samples_for_detection uses, so the on-open popover reads the
            # exact list this card's chips summarise.
            attribution_taxid = None
            if detection_samples:
                detected = detection.get("detected_taxid")
                key = (detected if detected is not None
                       and detected in (taxid_to_samples or {}) else taxid)
                try:
                    key = int(key)
                except (TypeError, ValueError):
                    key = None
                if key is not None and key not in used_attribution_keys:
                    used_attribution_keys.add(key)
                    attribution_taxid = key

            card_capped = (critical_count + high_count + watch_count
                           >= ALERT_PANEL_CARD_CAP)

            if threat_level == "critical":
                critical_count += 1
                if not card_capped:
                    alert_components.append(
                        CriticalPathogenAlert(
                            pathogen_name=pathogen_name,
                            common_name=common_name,
                            read_count=reads,
                            abundance_pct=abundance,
                            confidence=_card_confidence(reads),
                            taxid=taxid,
                            recommendation=action,
                            samples=detection_samples,
                            validation=validation,
                            attribution_taxid=attribution_taxid,
                        )
                    )
            elif threat_level in ["high", "high_risk"]:
                high_count += 1
                if not card_capped:
                    alert_components.append(
                        HighRiskPathogenAlert(
                            pathogen_name=pathogen_name,
                            common_name=common_name,
                            read_count=reads,
                            abundance_pct=abundance,
                            taxid=taxid,
                            recommendation=action,
                            samples=detection_samples,
                            validation=validation,
                            attribution_taxid=attribution_taxid,
                        )
                    )
            else:
                # Moderate / watched species
                watch_count += 1
                if not card_capped:
                    watch_components.append(
                        WatchedSpeciesAlert(
                            pathogen_name=pathogen_name,
                            read_count=reads,
                            abundance_pct=abundance,
                            taxid=taxid,
                            samples=detection_samples,
                            validation=validation,
                            attribution_taxid=attribution_taxid,
                        )
                    )

        if not alert_components and not watch_components:
            return html.Div(), {"display": "none"}

        # State the hidden count explicitly -- caps hide cards, never state.
        if overflow_detections:
            names = ", ".join(
                d.get("name", "?") for d in overflow_detections[:3])
            alert_components.append(dbc.Alert(
                f"...and {len(overflow_detections)} more watched organisms "
                f"above threshold ({names}, ...). The exported report "
                f"lists every detection.",
                color="warning", className="py-2 mb-2",
            ))

        # Create summary header if multiple threats
        total_count = critical_count + high_count + watch_count
        header = None
        if total_count > 1:
            header = html.Div([
                html.H4([
                    html.I(className="bi bi-exclamation-triangle-fill me-2"),
                    f"{total_count} WATCHED ORGANISMS DETECTED"
                ], className="text-danger mb-0 fw-bold")
            ], className="mb-3")

        # Add watched species section with header if present
        if watch_components:
            alert_components.append(
                html.Div([
                    html.H6([
                        html.I(className="bi bi-eye me-2"),
                        f"Watched Species ({watch_count})"
                    ], className="text-muted mb-2 mt-3")
                ])
            )
            alert_components.extend(watch_components)

        # Combine into panel
        panel = html.Div([
            header,
            *alert_components
        ] if header else alert_components)

        return panel, {"display": "block"}

    except Exception as e:
        logger.error(f"Error creating pathogen alert panel: {e}")
        return html.Div(), {"display": "none"}


def _species_discovery_df(
    kraken_df: pd.DataFrame, floor: int = PER_SAMPLE_DISCOVERY_FLOOR
) -> pd.DataFrame:
    """Species-level rows at or above the discovery floor.

    Gates on ``cumul_reads`` when present (falling back to ``reads``) -- the
    SAME column ``_species_df_to_organisms`` reports. Gating on the per-rank
    ``reads`` column while displaying ``cumul_reads`` let a species whose
    reads sit on its subspecies children (0-4 direct against thousands
    cumulative on a subspecies-resolving database) be dropped before watchlist
    matching ever saw it, so the verdict banner rendered ALL CLEAR over a
    real detection. All discovery-floor consumers must filter through this
    helper so the gate and the displayed count cannot disagree.
    """
    floor_col = "cumul_reads" if "cumul_reads" in kraken_df.columns else "reads"
    return kraken_df[species_rank_mask(kraken_df) & (kraken_df[floor_col] >= floor)]


def _species_df_to_organisms(species_df: pd.DataFrame) -> List[Dict[str, Any]]:
    """
    Convert species DataFrame to list of organism dicts (vectorized).

    Args:
        species_df: DataFrame with species-level classifications

    Returns:
        List of organism dicts with taxid, name, reads, abundance
    """
    if species_df.empty:
        return []

    # Vectorized extraction - much faster than iterrows
    # Use '%' column if available (kraken report standard), otherwise try 'fraction_total_reads'
    if '%' in species_df.columns:
        abundance_col = species_df['%'].fillna(0).astype(float)
    elif 'fraction_total_reads' in species_df.columns:
        abundance_col = species_df['fraction_total_reads'].fillna(0).astype(float) * 100
    else:
        abundance_col = pd.Series([0.0] * len(species_df))

    # cumul_reads, not the per-rank reads column. At species rank the
    # difference is everything assigned to subspecies below -- the same
    # organism. This reported the per-rank count while the Organisms tab uses
    # cumul_reads "for consistency with the organism cards", so a real run
    # showed 29,721 reads here and 34,096 there for one detection, the 4,375
    # difference sitting at F. tularensis holarctica.
    #
    # It also decided visibility: the filter in _load_per_sample_organisms
    # compares against PER_SAMPLE_DISCOVERY_FLOOR, and that run's negative
    # control had 4 direct against 6 cumulative, so it fell below a floor of
    # 5 and never appeared at all.
    #
    # Falls back where the column is absent so partial frames still work.
    reads_col = (
        species_df['cumul_reads'] if 'cumul_reads' in species_df.columns
        else species_df['reads']
    )

    result_df = pd.DataFrame({
        'taxid': species_df['taxid'].fillna(0).astype(int),
        'name': species_df['name'].fillna('Unknown'),
        'reads': reads_col.fillna(0).astype(int),
        'abundance': abundance_col
    })
    return result_df.to_dict('records')

# Samples whose per-sample report could not be read on the most recent
# attribution build, keyed by (main_dir, sample tuple). Realtime detects a
# sample as soon as its output directory appears -- before its first report
# lands -- and rewrites each sample's cumulative report on every batch
# thereafter. A poll landing in either window gets an empty frame. Dropping
# the sample silently makes a missing measurement indistinguishable from a
# negative result, which is the distinction the verdict guards exist to
# preserve.
_unmeasured_lock = threading.Lock()
# key -> (unreadable sample names, number of samples that did parse)
_unmeasured: "OrderedDict[tuple, Tuple[List[str], int]]" = OrderedDict()
_UNMEASURED_MAX = 8


def unmeasured_samples(
    main_dir: str,
    available_samples: List[str],
    config: Optional[Dict[str, Any]] = None,
) -> List[str]:
    """Samples that produced no readable report while others did.

    Reports a PARTIAL gap only. When no sample at all was readable there is
    nothing to be inconsistent about -- the verdict's own no-data states
    (STANDBY, SCREENING, RESULTS UNAVAILABLE) already say the run has not
    produced results, and repeating it here would fire the note on every
    poll of a run that has not started writing yet. The case worth naming is
    the mixed one: some barcodes screened, one not, and nothing on screen
    distinguishing the two.

    Runs the build if it has not run for this key, so a caller never has to
    order itself after the attribution pass. When the build has already run
    this is a dict lookup and costs no file I/O, which is what keeps the
    per-tick call count flat.
    """
    key = (main_dir, tuple(s for s in available_samples if s != "All Samples"))
    with _unmeasured_lock:
        entry = _unmeasured.get(key)
    if entry is None:
        _load_per_sample_organisms(main_dir, available_samples, config)
        with _unmeasured_lock:
            entry = _unmeasured.get(key)
    if entry is None:
        return []
    unreadable, n_readable = entry
    return list(unreadable) if n_readable else []


def resolve_below_floor_samples(
    main_dir: str,
    available_samples: List[str],
    taxids: "set",
    config: Optional[Dict[str, Any]] = None,
) -> Dict[int, List[Dict[str, Any]]]:
    """Per-sample rows for named taxids, ignoring the discovery floor.

    ``PER_SAMPLE_DISCOVERY_FLOOR`` is right for the general attribution
    build, which runs across every taxon in every sample and would otherwise
    carry thousands of one-read rows. It is wrong for a taxon the aggregate
    has already called above its alert threshold, because the aggregate
    reaches that threshold by summing exactly the small per-sample counts the
    floor discards.

    Measured live on 2026-09-01 (realtime, Bioshield demo): Bacillus
    anthracis at 3 reads in barcode05, 4 in barcode07 and 3 in barcode08.
    The sum met the entry's alert threshold of 10 and raised ACTION REQUIRED
    for a select agent, while every row sat under the floor, so the banner
    said "Sample attribution unavailable" for the organism where the barcode
    matters most.

    Called only for detections the floored build resolved nothing for, so it
    runs rarely and reads frames the loader cache already holds. Returns the
    same row shape as ``_load_per_sample_organisms``, sorted descending by
    reads.
    """
    if not taxids:
        return {}
    real_samples = [s for s in available_samples if s != "All Samples"]
    if not real_samples:
        return {}

    wanted = {int(t) for t in taxids}
    found: Dict[int, List[Dict[str, Any]]] = {}

    for sample in real_samples:
        is_nc = is_negative_control(sample, config)
        try:
            kraken_df = load_kraken_data(main_dir, sample)
            if kraken_df.empty:
                continue
            species_df = kraken_df[species_rank_mask(kraken_df)]
            if species_df.empty:
                continue
            for org in _species_df_to_organisms(species_df):
                taxid = int(org["taxid"])
                if taxid not in wanted or org["reads"] <= 0:
                    continue
                found.setdefault(taxid, []).append({
                    "sample": sample,
                    "reads": org["reads"],
                    "abundance": org["abundance"],
                    "is_negative_control": is_nc,
                    # Marks a row the general build would have filtered out,
                    # so a consumer can say so rather than presenting it as
                    # an ordinary per-sample count.
                    "below_discovery_floor": org["reads"] < PER_SAMPLE_DISCOVERY_FLOOR,
                })
        except Exception as exc:
            logger.debug(
                "Below-floor lookup failed for %s: %s", sample, exc
            )

    for taxid in found:
        found[taxid].sort(key=lambda x: x["reads"], reverse=True)
    return found


def augment_attribution_for_unresolved(
    main_dir: str,
    available_samples: List[str],
    detections: List[Dict[str, Any]],
    taxid_to_samples: Dict[int, List[Dict[str, Any]]],
    config: Optional[Dict[str, Any]] = None,
) -> Dict[int, List[Dict[str, Any]]]:
    """Fill in per-sample rows for detections the floored build missed.

    One shared entry point so the verdict banner, the alert cards and the
    pathogen modal cannot disagree about which barcodes carry a detection.
    Before this existed the banner named the barcodes for a spread-thin
    select agent while its own alert card showed no "DETECTED IN" row at all.

    Returns ``taxid_to_samples`` unchanged when nothing needs filling in.
    Otherwise returns a COPY with the extra rows merged: the input is the
    shared per-tick memo and must never be mutated.
    """
    if not detections or not main_dir:
        return taxid_to_samples

    taxid_to_samples = taxid_to_samples or {}
    unresolved = {
        t
        for detection in detections
        # The same predicate build_pathogen_attribution applies. Do NOT pair
        # detections against built attributions by position: the builder
        # deduplicates by label and sorts by read count, so the Nth
        # attribution is not the Nth detection.
        if not samples_for_detection(detection, taxid_to_samples)
        for t in resolve_attribution_taxids(detection)
    }
    if not unresolved:
        return taxid_to_samples

    extra = resolve_below_floor_samples(
        main_dir, available_samples, unresolved, config
    )
    if not extra:
        return taxid_to_samples

    merged = dict(taxid_to_samples)
    merged.update(extra)
    return merged


def _load_per_sample_organisms(
    main_dir: str,
    available_samples: List[str],
    config: Optional[Dict[str, Any]] = None,
) -> Dict[int, List[Dict[str, Any]]]:
    """
    Load species-level organisms from each sample and return a per-taxid attribution dict.

    Keyed by the Kraken2 database taxid (as it appears in reports), each value is a
    list of sample-level dicts sorted descending by reads. Negative controls are
    identified by ``is_negative_control`` — the config's
    ``negative_control_samples`` list when the operator declared one, otherwise
    the documented name patterns.

    The ``reads >= PER_SAMPLE_DISCOVERY_FLOOR`` filter is a discovery floor
    only: it decides whether a taxon is present in a sample at all, not
    whether that sample is above any pathogen's alert threshold. That second
    gate lives in ``build_pathogen_attribution``, which knows the per-entry
    threshold.

    Args:
        main_dir: Results output directory
        available_samples: All sample names including "All Samples"
        config: Application configuration dict (for declared negative controls)

    Returns:
        Dict[int, List[{sample, reads, abundance, is_negative_control}]]
    """
    real_samples = [s for s in available_samples if s != "All Samples"]
    if not real_samples:
        return {}

    taxid_to_samples: Dict[int, List[Dict[str, Any]]] = {}
    unreadable: List[str] = []

    for sample in real_samples:
        organisms = _sample_organisms_above_floor(main_dir, sample)
        if organisms is None:
            unreadable.append(sample)
            continue
        is_nc = is_negative_control(sample, config)
        for org in organisms:
            taxid_to_samples.setdefault(org["taxid"], []).append({
                "sample": sample,
                "reads": org["reads"],
                "abundance": org["abundance"],
                "is_negative_control": is_nc,
            })

    # Sort each sample list descending by reads
    for taxid in taxid_to_samples:
        taxid_to_samples[taxid].sort(key=lambda x: x["reads"], reverse=True)

    _record_unmeasured(main_dir, real_samples, unreadable)
    return taxid_to_samples


def _sample_organisms_above_floor(
    main_dir: str, sample: str
) -> Optional[List[Dict[str, Any]]]:
    """Species rows for one sample above the discovery floor.

    Returns ``None`` when the sample could NOT be measured -- no report on
    disk yet, a report mid-rewrite when this poll landed, or a load error --
    and an empty list when it was measured and carries nothing above the
    floor. Collapsing those two into one value is what made an unscreened
    barcode look like a clean one (audit 2026-09-01).
    """
    try:
        kraken_df = load_kraken_data(main_dir, sample)
        if kraken_df.empty:
            return None
        # Gate on the same column the organisms are reported with, or the
        # floor and the displayed count disagree: a real negative control
        # had 4 direct reads against 6 cumulative and was dropped by a
        # floor of 5, so its contamination never reached the display.
        species_df = _species_discovery_df(kraken_df)
        if species_df.empty:
            return []
        return _species_df_to_organisms(species_df)
    except Exception as exc:
        logger.debug(f"Per-sample organism load failed for {sample}: {exc}")
        return None


def _record_unmeasured(
    main_dir: str, real_samples: List[str], unreadable: List[str]
) -> None:
    """Store this build's measurement gap for ``unmeasured_samples``."""
    key = (main_dir, tuple(real_samples))
    n_readable = len(real_samples) - len(unreadable)
    with _unmeasured_lock:
        _unmeasured[key] = (unreadable, n_readable)
        _unmeasured.move_to_end(key)
        while len(_unmeasured) > _UNMEASURED_MAX:
            _unmeasured.popitem(last=False)

def _get_active_watchlist_entries(config: Dict[str, Any]) -> List[Dict[str, Any]]:
    """
    Get only ENABLED watchlist entries for alerting.

    Returns active entries from WatchlistManager.

    Args:
        config: Application configuration dict

    Returns:
        List of enabled watchlist entries with 'enabled': True
    """
    active_entries = []

    # Get active entries from WatchlistManager
    try:
        manager = get_watchlist_manager()
        # Load watchlist manager if not already loaded
        if not manager._loaded and config:
            manager.load_config(config)
            logger.debug(f"Dashboard: Loaded WatchlistManager with {len(manager.get_active_entries())} active entries")
        if manager._loaded:
            for entry in manager.get_active_entries().values():
                active_entries.append({
                    "name": entry.name,
                    "taxid": entry.taxid,  # WatchlistEntry uses 'taxid', not 'taxid_ncbi'
                    # Explicit GTDB/custom DB taxid (when set) so detection can
                    # match the report's DB taxid exactly.
                    "db_taxid": entry.db_taxid,
                    "common_name": entry.common_name,
                    "threat_level": entry.threat_level.value if entry.threat_level else "moderate",
                    "alert_threshold": entry.alert_threshold,
                    "enabled": True,  # Already filtered to active
                })
    except Exception as e:
        logger.debug(f"Could not get WatchlistManager entries: {e}")

    # Also include legacy species_of_interest (but only enabled ones)
    legacy_species = config.get("species_of_interest", [])
    for species in legacy_species:
        if species.get("enabled", True):  # Default to enabled if not specified
            # Avoid duplicates by taxid
            taxid = species.get("taxid")
            if taxid and any(e.get("taxid") == taxid for e in active_entries):
                continue
            active_entries.append({
                **species,
                "enabled": True,
            })

    return active_entries

# Alert cards rendered before the "...and N more" overflow row. Display
# only: tier counts and the overflow row carry the full totals, and the
# verdict banner remains the uncapped alarm surface.
ALERT_PANEL_CARD_CAP = 30

# Memo for _check_pathogens_both, keyed on (organisms digest, watchlist
# signature, mapping signature). The dashboard runs the same matching pass
# 3-4 times per interval tick (verdict banner, alert panel, dashboard
# alerts); at 129 watchlist entries x thousands of report rows that was
# seconds of identical recomputation per tick. Content-keyed, so watchlist
# edits and new results invalidate by construction. Two keys retained:
# the ticking callbacks share one, and one edit-in-flight can coexist.
_pathogen_check_memo: "OrderedDict[tuple, tuple]" = OrderedDict()
_PATHOGEN_CHECK_MEMO_KEYS = 2


def _copy_alerts(alerts: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Per-call copies of memoized alerts.

    The validation-overlay helpers below attach summaries onto alert dicts
    in place; handing out the cached dicts would leak one tick's mutations
    into the next.
    """
    return [
        dict(a, ambiguous_with=list(a.get("ambiguous_with", ())))
        for a in alerts
    ]


def _pathogen_check_memo_key(
    detected_organisms: List[Dict[str, Any]],
    manager,
    mapping_collection,
) -> tuple:
    organisms_digest = hash(tuple(
        (o.get("taxid"), o.get("name"), o.get("reads"), o.get("abundance"))
        for o in detected_organisms
    ))
    mapping_sig = (
        (id(mapping_collection), len(mapping_collection.mappings))
        if mapping_collection else None
    )
    return (organisms_digest, manager.watchlist_signature(), mapping_sig)


def _check_pathogens_both(
    detected_organisms: List[Dict[str, Any]],
    config: Optional[Dict[str, Any]] = None,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """One matching pass returning (dangerous, subthreshold), memoized.

    Same resolution order as the former ``_check_pathogens_with_mapping``:
    the mapping-aware check when a mapping collection exists, the standard
    check otherwise, and the legacy ``check_for_dangerous_pathogens`` on
    error (which has no sub-threshold notion, so that side stays empty).
    """
    if not detected_organisms:
        return [], []

    try:
        manager = get_watchlist_manager()
        if not manager._loaded and config:
            manager.load_config(config)

        from nanometa_live.core.taxonomy.taxid_mapping import get_mapping_collection
        mapping_collection = get_mapping_collection()

        key = None
        if manager._loaded:
            key = _pathogen_check_memo_key(
                detected_organisms, manager, mapping_collection)
            cached = _pathogen_check_memo.get(key)
            if cached is not None:
                return _copy_alerts(cached[0]), _copy_alerts(cached[1])

        if mapping_collection:
            dangerous, subthreshold = manager.check_organisms_with_mapping_split(
                detected_organisms, mapping_collection)
        else:
            logger.debug(
                "No taxid mapping available, falling back to standard organism check")
            dangerous, subthreshold = manager.check_organisms_split(
                detected_organisms)

        if key is not None:
            _pathogen_check_memo[key] = (dangerous, subthreshold)
            while len(_pathogen_check_memo) > _PATHOGEN_CHECK_MEMO_KEYS:
                _pathogen_check_memo.popitem(last=False)
        return _copy_alerts(dangerous), _copy_alerts(subthreshold)

    except Exception as e:
        logger.warning(f"Error in pathogen check with mapping: {e}")
        watched_species = _get_active_watchlist_entries(config) if config else []
        return check_for_dangerous_pathogens(detected_organisms, watched_species), []


def _check_pathogens_with_mapping(
    detected_organisms: List[Dict[str, Any]],
    config: Optional[Dict[str, Any]] = None,
    below_threshold: bool = False,
) -> List[Dict[str, Any]]:
    """
    Check detected organisms against pathogen database using proper taxid mapping.

    This function uses the WatchlistManager's check_organisms_with_mapping() method
    which properly handles GTDB and custom Kraken2 databases where taxids differ
    from NCBI taxids.

    Args:
        detected_organisms: List of dicts with 'taxid', 'name', 'reads', 'abundance'
        config: Optional config dict (for loading watchlist if needed)
        below_threshold: return the matches sitting UNDER their entry's alert
            threshold instead of those above it. Those are still evidence and
            the Dashboard shows them, so a quiet detection cannot hide behind
            a green ALL CLEAR (2026-08-19).

    Returns:
        List of detected dangerous pathogens with full information
    """
    dangerous, subthreshold = _check_pathogens_both(detected_organisms, config)
    return subthreshold if below_threshold else dangerous


# ---------------------------------------------------------------------------
# Validation overlay for pathogen alert cards (2026-05-01)
# ---------------------------------------------------------------------------
#
# When the operator has enabled validation, every (sample, taxid) pair that
# was classified above the read-count floor should have a corresponding
# validation_results.json entry. The helpers below load that file once per
# alerts-callback tick and summarise validation across the samples a
# single watchlist hit was detected in. The summary is then attached to
# each alert dict so the pathogen-alert components (CriticalPathogenAlert,
# HighRiskPathogenAlert, WatchedSpeciesAlert) can render a small badge:
#
#   green  "Validated 95.2%"   -- all samples confirmed; high confidence
#   amber  "Partial 78.4%"     -- some samples partial / mixed
#   red    "Not validated"     -- no sample reached confirmed status
#   grey   "Pending"           -- validation enabled but no result for this
#                                 (sample, taxid) yet
#
# The intent is to let operators distinguish a real ACTION REQUIRED detection
# from a Kraken2 false-positive that validation already rejected -- the
# original feature ask was "to avoid false alarms".


def _load_validation_lookup(main_dir: str) -> Dict[Tuple[str, int], Dict[str, Any]]:
    """Build a per-(sample, taxid) validation-status lookup.

    Reads ``<main_dir>/validation/validation_results.json`` via the canonical
    ``BlastValidationParser``. Returns an empty dict when validation has not
    run, the file is missing, or any parse error occurs -- the caller treats
    "no entry" as "not validated yet" rather than "rejected".

    Args:
        main_dir: Pipeline results directory.

    Returns:
        ``{(sample_id, taxid): {"status": str, "identity": float,
                                "method": str, "validated_reads": int,
                                "total_reads": int}}``
    """
    if not main_dir:
        return {}
    try:
        from nanometa_live.core.parsers.blast_validation_parser import (
            get_validation_parser,
        )
        # Shared instance so the mtime-keyed results cache survives across
        # ticks; a fresh instance per call kept it permanently cold.
        parser = get_validation_parser(main_dir)
        if not parser.has_validation_data():
            return {}
        results = parser.get_validation_results()
    except Exception as e:
        logger.debug(f"Could not load validation_results.json: {e}")
        return {}

    lookup: Dict[Tuple[str, int], Dict[str, Any]] = {}
    for r in results:
        try:
            sample_id = getattr(r, "sample_id", "")
            raw_taxid = getattr(r, "taxid", None)
            if not sample_id or raw_taxid is None:
                continue
            taxid = int(raw_taxid)
            # status_display normalises ValidationStatus.UNCERTAIN to "low" and
            # ValidationStatus.CONFIRMED to "validated"; fall back to .status.value
            # if the parser version still returns the enum directly.
            status_attr = getattr(r, "status_display", None) or getattr(r, "status", None)
            if hasattr(status_attr, "value"):
                status = str(status_attr.value)
            else:
                status = str(status_attr) if status_attr is not None else "no_data"
            method = str(getattr(r, "validation_method", "blast") or "blast")
            # BLAST and minimap2 report the same pair; the last one read
            # used to win. BLAST (read-level confirmation) is kept.
            existing = lookup.get((sample_id, taxid))
            if existing is not None and existing["method"] == "blast" and method != "blast":
                continue
            lookup[(sample_id, taxid)] = {
                "status": status,
                "identity": float(getattr(r, "percent_identity_mean", 0.0) or 0.0),
                "method": str(getattr(r, "validation_method", "blast") or "blast"),
                "validated_reads": int(getattr(r, "validated_reads", 0) or 0),
                "total_reads": int(getattr(r, "total_reads", 0) or 0),
                "percent_validated": float(getattr(r, "percent_validated", 0.0) or 0.0),
            }
        except (AttributeError, ValueError, TypeError) as exc:
            logger.debug(f"Skipping malformed validation result: {exc}")
            continue
    return lookup


# Status priority for cross-sample summary. Higher value = stronger signal.
# We pick the BEST status across samples so a pathogen confirmed in one
# sample is not under-reported as "partial" on the dashboard just because
# another sample has fewer reads.
_VALIDATION_RANK = {
    "confirmed": 4,
    "validated": 4,
    "partial": 3,
    "uncertain": 2,
    "low": 1,
    "no_data": 0,
    "failed": 0,
}


def _summarise_validation_for_taxid(
    samples: List[Dict[str, Any]],
    taxid: Optional[int],
    lookup: Dict[Tuple[str, int], Dict[str, Any]],
) -> Optional[Dict[str, Any]]:
    """Summarise validation status across a list of samples for one taxid.

    Args:
        samples: Per-sample attribution list (dicts with at least ``sample``).
        taxid: NCBI / Kraken2 db taxid for the watchlist hit.
        lookup: Output of ``_load_validation_lookup``.

    Returns:
        ``{"status", "identity", "method", "n_validated", "n_samples"}`` or
        ``None`` when no sample in this detection has a validation entry.
    """
    if not lookup or taxid is None or not samples:
        return None
    try:
        taxid_int = int(taxid)
    except (TypeError, ValueError):
        return None

    rows = []
    for s in samples:
        sample_id = s.get("sample") if isinstance(s, dict) else None
        if not sample_id:
            continue
        entry = lookup.get((sample_id, taxid_int))
        if entry is not None:
            rows.append(entry)

    if not rows:
        return None

    best = max(rows, key=lambda e: _VALIDATION_RANK.get(e.get("status", "no_data"), 0))
    best_rank = _VALIDATION_RANK.get(best.get("status", "no_data"), 0)
    # Identity weighted by validated reads, over samples that measured one:
    # a plain mean let a failed sample's 0 pull two 97% samples to 65%.
    measured = [r for r in rows if (r.get("identity") or 0) > 0]
    weight = sum(max(1, int(r.get("validated_reads", 0) or 0)) for r in measured)
    identity = (sum(r["identity"] * max(1, int(r.get("validated_reads", 0) or 0))
                    for r in measured) / weight) if measured else 0.0
    method = best.get("method", "blast")
    return {
        "status": best.get("status", "no_data"),
        "identity": identity,
        "method": method,
        "n_validated": len(rows),
        "n_samples": len(samples),
        # Samples that reached the status shown: the badge states it when
        # not all did (one confirmed of three read as "Validated").
        "n_best": sum(1 for r in rows
                      if _VALIDATION_RANK.get(r.get("status", "no_data"), 0) == best_rank),
    }
