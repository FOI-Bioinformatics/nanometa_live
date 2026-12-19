"""
Pathogen Alert Components for Nanometa Live.

Provides prominent, unmissable alert banners for dangerous pathogen detection.
Designed for non-expert operators who need immediate visual feedback on threats.
"""

from __future__ import annotations

import hashlib
from typing import TYPE_CHECKING, Optional, List, Dict, Any
from dash import html
import dash_bootstrap_components as dbc

from nanometa_live.core.utils.read_support import (
    READ_SUPPORT_TOOLTIP,
    read_support_label,
)


from nanometa_live.app.components.acknowledge import ack_button, ack_text
from nanometa_live.app.components.attribution import (  # noqa: F401
    _attribution_pill_id,
    _build_attribution_popover,
    _build_lazy_attribution_popover,
    _render_sample_attribution,
    attribution_popover_rows,
)

if TYPE_CHECKING:
    # Not at run time: viewmodels.alerts imports app.utils, whose package
    # import reaches this module through app.components.
    from nanometa_live.viewmodels.acknowledgements import AckState
    from nanometa_live.viewmodels.alerts import EntryIdentity

# Threat level definitions with visual specifications.
# Derived from the single threat-level definition in
# core/config/threat_levels.py (2026-08-17 reaudit: this was one of seven
# independent, mutually disagreeing maps). Labels use the shared alias set
# (CRITICAL / HIGH RISK / MODERATE / LOW -- the old WATCH/INFO card labels
# were a fourth vocabulary for the same field), text colors are the
# AA-tightened text_hex values, and the border carries the level's
# identity color.
from nanometa_live.core.config.threat_levels import (
    THREAT_LEVELS as _CORE_THREAT_LEVELS,
)

THREAT_LEVELS = {
    level: {
        "label": info["alias"],
        "color": info["text_hex"],
        "bg_color": info["bg_hex"],
        "border_color": info["hex"],
        "icon": info["icon"],
        "description": info["meaning"],
        "action": info["action"],
    }
    for level, info in _CORE_THREAT_LEVELS.items()
}


# Validation status -> badge appearance. The words (label and detail line)
# are decided by ``viewmodels.alerts.validation_badge_text``, which the HTTP
# API sends as well. Tokens align with the WCAG-AA palette tightened on
# 2026-04-29 (#155724 dark green, #664d03 dark amber, #721c24 dark red,
# #6c757d slate-grey for the pending state).
_VALIDATION_BADGE_STYLES = {
    "confirmed": {"icon": "bi-shield-check", "bg": "#d4edda", "fg": "#155724"},
    "validated": {"icon": "bi-shield-check", "bg": "#d4edda", "fg": "#155724"},
    "partial": {"icon": "bi-shield-exclamation", "bg": "#fff3cd", "fg": "#664d03"},
    "uncertain": {"icon": "bi-shield-exclamation", "bg": "#fff3cd", "fg": "#664d03"},
    "low": {"icon": "bi-shield-x", "bg": "#f8d7da", "fg": "#721c24"},
    "failed": {"icon": "bi-shield-slash", "bg": "#f8d7da", "fg": "#721c24"},
    "pending": {"icon": "bi-hourglass-split", "bg": "#e9ecef", "fg": "#495057"},
}


# The middle confidence band. The alert panel passes "MODERATE", the word the
# Pathogen Report modal uses (compute_detection_confidence); "MEDIUM" is kept
# for callers that still pass it. Testing only for "MEDIUM" drew a MODERATE
# card's certainty bar as the red 25% of LOW.
_MID_CONFIDENCE = ("MODERATE", "MEDIUM")


def _details_control(report_key: Optional[int]) -> List[Any]:
    """A watched card's Details control, only for a card with a key
    (``AlertCard.report_key``)."""
    if not report_key:
        return []
    return [dbc.Button(
        [html.I(className="bi bi-file-text me-1"), "Details"],
        color="info", outline=True, size="sm",
        id={"type": "pathogen-view-report", "taxid": report_key})]


def _validation_badge(
    validation: Optional[Dict[str, Any]],
    *,
    show_identity: bool = True,
    badge_id: Optional[str] = None,
) -> html.Span:
    """Build a small validation badge for a pathogen-alert card.

    Returns ``html.Span()`` (an empty span) when ``validation`` is None,
    so callers can drop the result into their layout unconditionally
    without checking.

    Args:
        validation: Output of ``_summarise_validation_for_taxid`` -- or
            ``None`` to render nothing.
        show_identity: When True (default) and the badge is "Validated"
            or "Partial", append the average identity (e.g. "Validated
            95%"). The "Not validated" / "Pending" / "Failed" badges
            never show an identity number.
        badge_id: Optional component id for the wrapping span; useful
            for testing.

    Returns:
        html.Span containing an icon + status label, or an empty span.
    """
    # Imported here: viewmodels.alerts imports app.utils, whose package
    # import reaches this module through app.components.
    from nanometa_live.viewmodels.alerts import validation_badge_text
    words = validation_badge_text(validation, show_identity=show_identity)
    if words is None:
        return html.Span()
    style = _VALIDATION_BADGE_STYLES[validation["status"]]
    label, tooltip_text = words.label, words.detail

    span_id = badge_id or f"validation-badge-{abs(hash(tooltip_text)) & 0xffff:x}"
    span = html.Span(
        [
            html.I(className=f"bi {style['icon']} me-1"),
            label,
        ],
        id=span_id,
        title=tooltip_text,
        style={
            "backgroundColor": style["bg"],
            "color": style["fg"],
            "padding": "2px 8px",
            "borderRadius": "4px",
            "fontSize": "0.75rem",
            "fontWeight": 600,
            "marginLeft": "8px",
            "verticalAlign": "middle",
            "display": "inline-block",
        },
    )
    return span


def CriticalPathogenAlert(
    pathogen_name: str,
    common_name: Optional[str] = None,
    counted_note: Optional[str] = None,
    read_count: int = 0,
    abundance_pct: float = 0.0,
    confidence: str = "HIGH",
    blast_verified: bool = False,
    taxid: Optional[int] = None,
    recommendation: Optional[str] = None,
    samples: Optional[List[Dict[str, Any]]] = None,
    validation: Optional[Dict[str, Any]] = None,
    attribution_taxid: Optional[int] = None,
    report_key: Optional[int] = None,
    acknowledgement: Optional[AckState] = None,
    identity: EntryIdentity = (None, None),
) -> html.Div:
    """
    Full-width critical pathogen alert banner.

    Designed to be unmissable with:
    - Large biohazard icon in circular container
    - Prominent pathogen name (scientific + common)
    - Key metrics (reads, abundance, confidence)
    - Clear action recommendation
    - Acknowledgment button

    Args:
        pathogen_name: Scientific name of the pathogen
        common_name: Common name (e.g., "Anthrax")
        read_count: Number of reads classified to this organism
        abundance_pct: Relative abundance as percentage
        confidence: Confidence level (HIGH, MEDIUM, LOW)
        blast_verified: Whether BLAST validation confirmed identity
        taxid: NCBI taxonomy ID
        recommendation: Custom action recommendation
        acknowledgement: What the card states of its acknowledgement and
            whether it offers the button; None below ACTION REQUIRED
        identity: The watchlist entry's two taxids, which the button names

    Returns:
        Dash HTML Div containing the alert banner
    """
    threat = THREAT_LEVELS["critical"]

    # Build pathogen name display
    name_display = [
        html.Span(
            pathogen_name,
            className="pathogen-name",
            style={"fontStyle": "italic", "fontWeight": "bold"}
        )
    ]
    if common_name:
        name_display.append(
            html.Span(
                f" ({common_name})",
                className="pathogen-common-name",
                style={"fontStyle": "normal", "color": "#6c757d"}
            )
        )

    # Build metric badges
    metrics = [
        dbc.Badge(
            f"{read_count:,} DNA matches",
            color="light",
            text_color="dark",
            className="me-2"
        ),
        dbc.Badge(
            f"{abundance_pct:.2f}% of sample",
            color="light",
            text_color="dark",
            className="me-2"
        ),
    ] + ([dbc.Badge(counted_note, color="light", text_color="dark",
                    className="me-2")] if counted_note else []) + [
        html.Span(dbc.Badge(
            read_support_label(confidence),
            color="success" if confidence == "HIGH" else "warning",
            className="me-2"
        ), title=READ_SUPPORT_TOOLTIP)
    ]

    if blast_verified:
        metrics.append(
            dbc.Badge(
                [html.I(className="bi bi-check-circle me-1"), "BLAST Verified"],
                color="success",
                className="me-2"
            )
        )

    # Validation badge built from cumulative validation_results.json --
    # operators see at a glance whether this critical alert was confirmed
    # or rejected by the BLAST/minimap2 validation flow. Empty span when
    # validation has not run for this run.
    validation_badge = _validation_badge(validation)

    if taxid:
        metrics.append(
            dbc.Badge(
                f"TaxID: {taxid}",
                color="secondary",
                className="me-2"
            )
        )

    # Default recommendation if not provided
    action_text = recommendation or threat["action"]

    return html.Div([
        html.Div([
            # Icon section
            html.Div([
                html.Span(
                    threat["icon"],
                    style={
                        "fontSize": "48px",
                        "color": "white"
                    }
                ) if not threat["icon"].startswith("bi-") else html.I(
                    className=f"bi {threat['icon']}",
                    style={
                        "fontSize": "48px",
                        "color": "white"
                    }
                )
            ], className="pathogen-alert-icon-container"),

            # Content section
            html.Div([
                # Severity label
                html.Div([
                    html.Span(
                        threat["label"],
                        title=threat["description"],
                        className="text-uppercase fw-bold",
                        style={
                            "color": threat["color"],
                            "fontSize": "12px",
                            "letterSpacing": "0.1em"
                        }
                    ),
                    html.Span(
                        " - PATHOGEN DETECTED",
                        className="text-uppercase",
                        style={
                            "color": "#6c757d",
                            "fontSize": "12px",
                            "letterSpacing": "0.05em"
                        }
                    ),
                    validation_badge,
                ], className="mb-1"),

                # Pathogen name
                html.H4(
                    name_display,
                    className="mb-2",
                    style={"fontSize": "22px", "fontWeight": "600",
                           "marginBottom": "0.5rem"}
                ),

                # Metrics
                html.Div(metrics, className="mb-3"),

                # Per-sample attribution row (always visible for critical tier)
                *([attr_row] if (attr_row := _render_sample_attribution(samples or [], "critical", attribution_taxid=attribution_taxid)) else []),

                # Confidence bar
                html.Div([
                    html.Small("Read support", className="text-muted me-2"),
                    dbc.Progress(
                        value=100 if confidence == "HIGH" else 60 if confidence in _MID_CONFIDENCE else 25,
                        color="success" if confidence == "HIGH" else "warning" if confidence in _MID_CONFIDENCE else "danger",
                        style={"height": "6px", "flex": "1"},
                        className="my-1"
                    ),
                    html.Small(confidence, className="ms-2 fw-semibold")
                ], className="d-flex align-items-center mb-3", style={"maxWidth": "300px"},
                    title=READ_SUPPORT_TOOLTIP),

                # Recommendation
                html.Div([
                    html.I(className="bi bi-exclamation-diamond me-2"),
                    html.Strong("Recommended Action: "),
                    html.Span(action_text)
                ], className="alert-recommendation", style={"fontSize": "14px"}),
                *ack_text(acknowledgement, identity),

            ], className="flex-grow-1 ps-4"),

            # View Report only for a card with a key (AlertCard.report_key);
            # Acknowledge names the entry and needs none.
            html.Div([
                *([dbc.Button(
                    [html.I(className="bi bi-file-medical me-2"), "View Report"],
                    color="danger",
                    className="mb-2 w-100",
                    size="lg",
                    style={"padding": "10px 24px", "fontWeight": "bold"},
                    id={"type": "pathogen-view-report", "taxid": report_key}
                )] if report_key else []),
                *ack_button(acknowledgement, identity, read_count,
                            color="danger", outline=True, className="w-100"),
            ], style={"minWidth": "150px"})

        ], className="pathogen-alert-critical d-flex align-items-start gap-3 p-4")
    ], className="mb-4", role="alert", **{"aria-live": "assertive"})


def HighRiskPathogenAlert(
    pathogen_name: str,
    common_name: Optional[str] = None,
    counted_note: Optional[str] = None,
    read_count: int = 0,
    abundance_pct: float = 0.0,
    confidence: str = "HIGH",
    taxid: Optional[int] = None,
    recommendation: Optional[str] = None,
    samples: Optional[List[Dict[str, Any]]] = None,
    validation: Optional[Dict[str, Any]] = None,
    attribution_taxid: Optional[int] = None,
    report_key: Optional[int] = None,
    acknowledgement: Optional[AckState] = None,
    identity: EntryIdentity = (None, None),
) -> html.Div:
    """
    High-risk pathogen alert (less severe than critical).

    Orange/amber styling with attention-grabbing but less alarming appearance.

    Args:
        pathogen_name: Scientific name of the pathogen
        common_name: Common name if available
        read_count: Number of reads detected
        abundance_pct: Abundance percentage
        confidence: Confidence level of detection
        taxid: NCBI taxonomy ID
        recommendation: Action recommendation for operator
        samples: Per-sample attribution list (sorted descending by reads)
        acknowledgement, identity: As for ``CriticalPathogenAlert``
    """
    threat = THREAT_LEVELS["high"]
    action_text = recommendation or threat["action"]

    name_display = pathogen_name
    if common_name:
        name_display = f"{pathogen_name} ({common_name})"

    attr_row = _render_sample_attribution(samples or [], "high", attribution_taxid=attribution_taxid)

    return html.Div([
        html.Div([
            # Icon
            html.Div([
                html.I(
                    className=f"bi {threat['icon']}",
                    style={"fontSize": "32px", "color": threat["color"]}
                )
            ], className="me-3"),

            # Content
            html.Div([
                html.Div([
                    html.Span(
                        threat["label"],
                        title=threat["description"],
                        className="fw-bold me-2",
                        style={"color": threat["color"]}
                    ),
                    html.Span(
                        name_display,
                        style={"fontStyle": "italic"}
                    ),
                    _validation_badge(validation),
                ]),
                html.Small([
                    f"{read_count:,} DNA matches | ",
                    f"{abundance_pct:.2f}% of sample | ",
                    html.Span(read_support_label(confidence).lower(),
                              title=READ_SUPPORT_TOOLTIP),
                ] + ([f" | {counted_note}"] if counted_note else []),
                    className="text-muted"),
                # Per-sample attribution row (always visible for high-risk tier)
                *([attr_row] if attr_row else []),
                *ack_text(acknowledgement, identity),
            ], className="flex-grow-1"),

            # The same two controls as on a critical card.
            html.Div([
                *([dbc.Button(
                    [html.I(className="bi bi-file-medical me-1"), "Report"],
                    color="warning",
                    outline=True,
                    size="sm",
                    className="me-2",
                    id={"type": "pathogen-view-report", "taxid": report_key}
                )] if report_key else []),
                *ack_button(acknowledgement, identity, read_count,
                            color="secondary", outline=True, size="sm"),
            ], className="d-flex align-items-center")

        ], className="d-flex align-items-center p-3",
           style={
               "backgroundColor": threat["bg_color"],
               # 6px left-border + 8px radius matches the verdict
               # banner and OrganismCard treatment so the dashboard
               # speaks one visual dialect for all primary cards.
               "borderLeft": f"6px solid {threat['border_color']}",
               "borderRadius": "8px"
           })
    # Light card background in both themes: dark ink in dark mode.
    ], className="mb-3 on-light-surface", role="alert")


def WatchedSpeciesAlert(
    pathogen_name: str,
    counted_note: Optional[str] = None,
    read_count: int = 0,
    abundance_pct: float = 0.0,
    taxid: Optional[int] = None,
    samples: Optional[List[Dict[str, Any]]] = None,
    validation: Optional[Dict[str, Any]] = None,
    attribution_taxid: Optional[int] = None,
    report_key: Optional[int] = None,
) -> html.Div:
    """
    Alert for monitored/watched species (informational level).

    Blue styling for species that are being tracked but not immediately dangerous.

    Attribution display rules for watched tier (per design spec):
    - 2+ samples: row suppressed (too wide for the compact card).
    - Exactly 1 sample: single chip shown inline after a pipe divider.

    Args:
        pathogen_name: Scientific name of the organism
        read_count: Number of reads detected
        abundance_pct: Abundance percentage
        taxid: NCBI taxonomy ID
        samples: Per-sample attribution list (sorted descending by reads)
    """
    threat = THREAT_LEVELS["moderate"]

    # Attribution: suppressed for multi-sample by _render_sample_attribution;
    # for exactly 1 sample it returns the row which we render below the main line.
    attr_row = _render_sample_attribution(samples or [], "watched", attribution_taxid=attribution_taxid)

    main_row_children = [
        html.Div([
            html.I(
                className=f"bi {threat['icon']} me-2",
                style={"color": threat["color"]}
            ),
            html.Span(
                threat["label"],
                title=threat["description"],
                className="fw-semibold me-2",
                style={"color": threat["color"]}
            ),
            html.Span(pathogen_name, style={"fontStyle": "italic"}),
            html.Span(f" - {read_count:,} matches", className="text-muted ms-2"),
            *([html.Span(f" ({counted_note})", className="text-muted ms-1")]
              if counted_note else []),
            _validation_badge(validation),
        ], className="flex-grow-1"),
    ] + _details_control(report_key)

    inner_children = [
        html.Div(main_row_children, className="d-flex align-items-center"),
        *([attr_row] if attr_row else []),
    ]

    return html.Div([
        html.Div(
            inner_children,
            className="p-2 on-light-surface",
            style={
                "backgroundColor": threat["bg_color"],
                # 6px left-border + 8px radius matches the
                # CriticalPathogenAlert and HighRiskPathogenAlert
                # treatment. Watched species is a smaller card but
                # uses the same accent thickness so all three pathogen
                # tiers share the same visual language.
                "borderLeft": f"6px solid {threat['border_color']}",
                "borderRadius": "8px",
                "fontSize": "14px"
            }
        )
    ], className="mb-2")


