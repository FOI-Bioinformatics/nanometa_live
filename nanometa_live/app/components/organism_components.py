"""
Organism Display Components for Nanometa Live v2.0.

Visual, operator-friendly components for displaying organism information
in Main Results and Classification tabs.
"""

from typing import Dict, List, Mapping, Optional, Sequence
from dash import html, dcc
import dash_bootstrap_components as dbc
from nanometa_live.core.utils.read_support import READ_SUPPORT_TOOLTIP, read_support_label
import plotly.graph_objects as go
from nanometa_live.core.taxonomy.ranks import rank_plain_label
from nanometa_live.core.utils.validation_levels import (
    BLAST_LEVEL_LABELS,
    PARTIAL_RATE,
    VALIDATED_RATE,
    validation_level,
)


#: Colour and icon of each validation level, for both badge layouts.
_BADGE_STYLE = {
    'validated': {'color': 'success', 'icon': 'check-circle-fill'},
    'partial': {'color': 'warning', 'icon': 'exclamation-circle-fill'},
    'failed': {'color': 'danger', 'icon': 'x-circle-fill'},
    'no_data': {'color': 'secondary', 'icon': 'question-circle'},
}

def _blast_badge_div(level: str, label: str, detail: str) -> html.Div:
    """The BLAST-only badge: the level's word and the detail beside it."""
    style = _BADGE_STYLE.get(level, _BADGE_STYLE['no_data'])
    return html.Div([
        dbc.Badge([
            html.I(className=f"bi bi-{style['icon']} me-1"),
            label
        ],
            color=style['color'],
            className="me-2"
        ),
        html.Small(
            detail,
            className="text-muted",
            style={"fontSize": "12px"}
        )
    ], className="d-flex align-items-center mt-2")


def _method_badge_div(method: str, level: str, label: str,
                      detail: str) -> html.Div:
    """One method's badge beside another's: the method, its rate, the detail."""
    style = _BADGE_STYLE.get(level, _BADGE_STYLE['no_data'])
    return html.Div([
        dbc.Badge([
            html.I(className=f"bi bi-{style['icon']} me-1"),
            method
        ],
            color="info" if method == "minimap2" else "warning",
            className="me-1",
            style={"fontSize": "0.7rem"}
        ),
        dbc.Badge(
            label,
            color=style['color'],
            className="me-2",
            style={"fontSize": "0.7rem"}
        ),
        html.Small(
            detail,
            className="text-muted",
            style={"fontSize": "11px"}
        )
    ], className="d-flex align-items-center mt-1")


def ValidationBadges(badges: Sequence[Mapping]) -> Optional[html.Div]:
    """The validation badges of one organism, from the view's badge data.

    ``badges`` are ``ValidationBadge`` records of the Organisms view as
    mappings (``method``, ``level``, ``label``, ``detail``): one BLAST badge
    alone, or one badge per method beside each other. None when empty.
    """
    if not badges:
        return None
    if len(badges) == 1:
        b = badges[0]
        return _blast_badge_div(b['level'], b['label'], b['detail'])
    return html.Div([_method_badge_div(b['method'], b['level'], b['label'],
                                       b['detail']) for b in badges],
                    className="mt-2")


def BlastValidationBadge(
    validation_data: Optional[Dict] = None
) -> Optional[html.Div]:
    """
    Create a BLAST validation badge showing verification status.

    Color coding:
    - Green (success): at or above VALIDATED_RATE (80%) validated
    - Amber (warning): from PARTIAL_RATE (50%) up to VALIDATED_RATE
    - Red (danger): below PARTIAL_RATE
    - Gray: No validation data

    Args:
        validation_data: Dict with 'validated_reads', 'total_reads',
                        'validation_rate', and 'status' keys

    Returns:
        Badge component or None if no data
    """
    if validation_data is None:
        return None

    status = validation_data.get('status', 'no_data')
    validation_rate = validation_data.get('validation_rate', 0)
    validated_reads = validation_data.get('validated_reads', 0)
    total_reads = validation_data.get('total_reads', 0)
    level = status if status in _BADGE_STYLE else 'no_data'

    if status == 'no_data':
        detail_text = "BLAST validation not available"
    else:
        detail_text = f"{validation_rate:.0f}% verified ({validated_reads:,} of {total_reads:,} reads)"
    return _blast_badge_div(level, BLAST_LEVEL_LABELS[level], detail_text)


def ValidationBadge(
    validation_data: Optional[Dict] = None,
    method: str = "blast"
) -> Optional[html.Div]:
    """
    Create a validation badge showing verification status for BLAST or minimap2.

    Args:
        validation_data: Dict with validation stats
        method: 'blast' or 'minimap2'

    Returns:
        Badge component or None if no data
    """
    if validation_data is None:
        return None

    status = validation_data.get('status', 'no_data')
    validation_rate = validation_data.get('validation_rate', 0)
    validated_reads = validation_data.get('validated_reads', 0)
    total_reads = validation_data.get('total_reads', 0)
    avg_mapq = validation_data.get('avg_mapq', 0)

    method_label = "minimap2" if method == "minimap2" else "BLAST"

    if status == 'no_data':
        detail_text = f"{method_label} validation not available"
    else:
        detail_text = f"{validation_rate:.0f}% ({validated_reads:,}/{total_reads:,})"
        if method == "minimap2" and avg_mapq > 0:
            detail_text += f" MapQ:{avg_mapq:.0f}"

    return _method_badge_div(
        method_label, status,
        f"{validation_rate:.0f}%" if status != 'no_data' else "N/A",
        detail_text)


def DualValidationBadge(
    blast_data: Optional[Dict] = None,
    minimap2_data: Optional[Dict] = None
) -> Optional[html.Div]:
    """
    Create a compact dual validation badge showing both BLAST and minimap2 results.

    Args:
        blast_data: BLAST validation data
        minimap2_data: minimap2 validation data

    Returns:
        Badge component or None if no data
    """
    if blast_data is None and minimap2_data is None:
        return None

    badges = []
    if blast_data is not None:
        badges.append(ValidationBadge(blast_data, method="blast"))
    if minimap2_data is not None:
        badges.append(ValidationBadge(minimap2_data, method="minimap2"))

    if not badges:
        return None

    return html.Div(badges, className="mt-2")


def _render_validation_badges(validation_data: Optional[Dict] = None) -> Optional[html.Div]:
    """
    Render BLAST and/or minimap2 validation badges.

    If the validation data contains minimap2 fields, renders a dual badge.
    Otherwise falls back to the standard BLAST-only badge.

    Args:
        validation_data: Validation data dict, possibly containing minimap2_* keys

    Returns:
        Badge component(s) or None
    """
    if validation_data is None:
        return None

    has_minimap2 = validation_data.get('minimap2_validated_reads') is not None

    if has_minimap2:
        blast_data = validation_data
        mm2_data = {
            'status': validation_data.get('minimap2_status', 'no_data'),
            'validation_rate': validation_data.get('minimap2_validation_rate', 0),
            'validated_reads': validation_data.get('minimap2_validated_reads', 0),
            'total_reads': validation_data.get('total_reads', 0),
            'avg_mapq': validation_data.get('minimap2_avg_mapq', 0),
        }
        # Map status values
        if mm2_data['status'] == 'confirmed':
            mm2_data['status'] = 'validated'
        elif mm2_data['status'] == 'uncertain':
            mm2_data['status'] = 'partial'
        elif mm2_data['status'] == 'rejected':
            mm2_data['status'] = 'failed'

        return DualValidationBadge(blast_data=blast_data, minimap2_data=mm2_data)
    else:
        return BlastValidationBadge(validation_data)


def OrganismCard(
    name: str,
    abundance: float,
    read_count: int,
    confidence: str = "high",
    common_name: Optional[str] = None,
    taxid: Optional[int] = None,
    rank: str = "S",
    is_watched: bool = False,
    validation: Sequence[Mapping] = (),
    show_validate_button: bool = False,
    on_demand_validation: Optional[Dict] = None,
    annotation: Optional[str] = None,
    threat_level: Optional[str] = None,
    entry_key: Optional[int] = None,
) -> dbc.Card:
    """
    Create a visual card for displaying organism information.

    Args:
        name: Scientific name of organism
        abundance: Percentage abundance (0-100)
        read_count: Number of DNA sequences
        confidence: Confidence level ("high", "medium", "low")
        common_name: Optional common name
        taxid: Optional taxonomy ID
        rank: Taxonomic rank (default: "S" for species)
        is_watched: Whether this organism is in the watchlist
        validation: The organism's validation badges, as the Organisms
            view decides them (``ValidationBadge`` records as mappings with
            ``method``, ``level``, ``label`` and ``detail``); empty for none.
            Rendered by ``ValidationBadges``.
        show_validate_button: Show on-demand validation button (for unexpected organisms)
        on_demand_validation: Optional on-demand validation result data
        threat_level: Watchlist threat level (critical/high/moderate/low).
            Rendered as a badge on watched cards -- without it a select
            agent and a commensal looked identical here (2026-08-17
            reaudit). Hover shows the level's meaning.
        entry_key: The watchlist manager's key of a watched card's entry.
            When given, the card's pattern ids are keyed by the entry
            ("entry:<key>" as the ``taxid`` of the Details and badge ids),
            so no two watched cards share an id (entries without a taxid,
            and two entries on one database node, did), and its star is
            ``toggle-watch-entry``, which toggles that entry and never
            adds one.

    Returns:
        Organism card component

    Examples:
        >>> OrganismCard(
        ...     "Escherichia coli",
        ...     15.2,
        ...     12456,
        ...     confidence="high",
        ...     common_name="E. coli",
        ...     is_watched=True,
        ...     validation=[{'method': 'BLAST', 'level': 'validated',
        ...                  'label': 'BLAST Verified',
        ...                  'detail': '85% verified (85 of 100 reads)'}]
        ... )
    """
    # Pattern ids: a watched card is keyed by its entry, any other card by
    # its taxid (0 without one, as before).
    if entry_key is not None:
        id_taxid = f"entry:{entry_key}"
        star_id = {"type": "toggle-watch-entry", "key": entry_key}
    else:
        id_taxid = taxid or 0
        star_id = ({"type": "toggle-watch", "taxid": taxid} if taxid
                   else {"type": "toggle-watch", "name": name})

    # Read-support badge styling. Levels come from
    # core.utils.read_support; "medium" is the word older callers pass, and
    # "none" is a watchlist entry with 0 reads.
    confidence_colors = {
        "high": "success",
        "moderate": "warning",
        "medium": "warning",
        "low": "danger",
        "none": "secondary"  # Gray for undetected
    }
    confidence_icons = {
        "high": "check-circle-fill",
        "moderate": "dash-circle-fill",
        "medium": "dash-circle-fill",
        "low": "exclamation-triangle-fill",
        "none": "circle"  # Empty circle for undetected
    }

    level_word = str(confidence or "").lower()
    confidence_color = confidence_colors.get(level_word, "secondary")
    confidence_icon = confidence_icons.get(level_word, "question-circle")
    confidence_label = ("Not Detected" if level_word == "none"
                        else read_support_label(level_word))

    # Check if this is an undetected species
    is_undetected = confidence.lower() == "none"

    # Format read count with thousands separator
    read_count_formatted = f"{read_count:,}" if read_count > 0 else "0"

    # Create abundance bar (visual percentage)
    abundance_bar_width = min(100, abundance)  # Cap at 100%

    # Card styling based on watched status and detection
    card_style = {"boxShadow": "var(--shadow-md)"}
    card_class = "mb-3"

    if is_undetected:
        # Undetected species - gray/muted styling
        card_style["borderColor"] = "#dee2e6"  # Light gray border
        card_style["borderWidth"] = "1px"
        card_style["backgroundColor"] = "#f8f9fa"  # Very light gray background
        card_style["opacity"] = "0.75"
        card_class = "mb-3"
    elif is_watched:
        # Detected and watched - highlight styling
        card_style["borderColor"] = "var(--status-warning)"
        card_style["borderWidth"] = "2px"
        card_style["backgroundColor"] = "var(--status-warning-bg)"
        card_class = "mb-3 border-warning"

    # Header icon (star for watched, empty circle for undetected watched, microbe for others)
    if is_watched and is_undetected:
        # Watched but not detected - gray star
        header_icon = html.I(
            className="bi bi-star me-2",
            style={"color": "#adb5bd", "fontSize": "20px"}
        )
    elif is_watched:
        # Watched and detected - filled star
        header_icon = html.I(
            className="bi bi-star-fill me-2",
            style={"color": "var(--status-warning)", "fontSize": "20px"}
        )
    else:
        header_icon = html.Span("", style={"fontSize": "24px", "marginRight": "12px"})

    # Determine badge and text based on detection status
    threat_badge_el = None
    if is_watched and threat_level:
        from nanometa_live.app.utils.threat_display import threat_badge
        threat_badge_el = threat_badge(threat_level, className="ms-2")

    if is_undetected and is_watched:
        status_badge = dbc.Badge("NOT DETECTED", color="secondary", className="ms-2")
        read_count_text = html.Div([
            html.Span("Not detected in this sample", className="text-muted")
        ], className="mb-2", style={"fontSize": "14px"})
        abundance_text = "Not detected"
        abundance_bar_color = "#dee2e6"  # Gray
    elif is_watched:
        status_badge = dbc.Badge("DETECTED", color="danger", className="ms-2")
        read_count_text = html.Div([
            html.Strong(read_count_formatted),
            html.Span(" DNA sequences identified", className="text-muted")
        ], className="mb-2", style={"fontSize": "14px"})
        abundance_text = f"{abundance:.1f}% of all DNA sequences"
        abundance_bar_color = "var(--status-warning)"
    else:
        status_badge = None
        read_count_text = html.Div([
            html.Strong(read_count_formatted),
            html.Span(" DNA sequences identified", className="text-muted")
        ], className="mb-2", style={"fontSize": "14px"})
        abundance_text = f"{abundance:.1f}% of all DNA sequences"
        abundance_bar_color = "var(--primary)"

    return dbc.Card([
        dbc.CardBody([
            # Organism name and icon
            html.Div([
                header_icon,
                html.Div([
                    html.H5(
                        name,
                        className="mb-1",
                        style={
                            "display": "inline-block",
                            "color": "var(--text-muted-inline)" if is_undetected else "inherit"
                        }
                    ),
                    html.Small(
                        f" ({common_name})" if common_name else "",
                        className="text-muted"
                    ),
                    status_badge,
                    threat_badge_el if threat_badge_el is not None else "",
                    html.Small(
                        annotation,
                        className="text-info fst-italic d-block"
                    ) if annotation else "",
                ], style={"display": "inline-block", "verticalAlign": "middle"})
            ], className="mb-3 d-flex align-items-center"),

            # Abundance bar (shown even for undetected, but gray/empty)
            html.Div([
                html.Div(
                    style={
                        "width": f"{max(abundance_bar_width, 0)}%" if not is_undetected else "0%",
                        "height": "12px",
                        "backgroundColor": abundance_bar_color,
                        "borderRadius": "6px",
                        "transition": "width 0.3s ease"
                    }
                ),
                html.Small(
                    abundance_text,
                    className="text-muted",
                    style={"marginTop": "4px", "display": "block"}
                )
            ], style={
                "backgroundColor": "var(--light)",
                "borderRadius": "6px",
                "marginBottom": "12px",
                "padding": "2px"
            }),

            # Read count
            read_count_text,

            # Confidence badge. The explanation is a native title attribute,
            # not a dbc.Tooltip: each Tooltip is a react-popper instance
            # with its own DOM listeners, and one per card (129 on a large
            # watchlist) froze the browser (audit 2026-08-21).
            html.Div([
                html.Span(
                    dbc.Badge([
                        html.I(className=f"bi bi-{confidence_icon} me-1"),
                        confidence_label
                    ],
                        color=confidence_color,
                        className="me-2",
                        id={"type": "confidence-badge", "taxid": id_taxid},
                    ),
                    title=READ_SUPPORT_TOOLTIP,
                ),
                html.Small(
                    f"Identified at {_rank_to_plain_language(rank)} level",
                    className="text-muted"
                ) if rank and not is_undetected else None
            ], className="mb-2"),

            # Validation badge(s) for watched species
            ValidationBadges(validation) if validation else None,

            # Spacer before action buttons
            html.Div(className="mb-3"),

            # Action buttons
            dbc.ButtonGroup([
                dbc.Button([
                    html.I(className="bi bi-info-circle me-1"),
                    "Details"
                ],
                    # Opens the same pathogen-report modal as the Dashboard's
                    # alert cards, but under its OWN id type. Sharing the alert
                    # cards' type put two components with the SAME dict id in
                    # the layout whenever an organism appeared on both surfaces
                    # (every watched detection); duplicate ids tear the
                    # n_clicks bookkeeping, so a genuine click arrived with a
                    # None triggered value and the modal callback's
                    # spurious-reopen guard swallowed it (2026-08-19
                    # bug-report reproduction).
                    id={"type": "organism-view-report", "taxid": id_taxid},
                    color="primary",
                    outline=True,
                    size="sm"
                ),
                dbc.Button([
                    html.I(className="bi bi-star" if not is_watched else "bi bi-star-fill"),
                    " Watch" if not is_watched else " Watching"
                ],
                    id=star_id,
                    # The state a click asks for, never a flip of the held
                    # one (plan 4d, decision 3).
                    value="off" if is_watched else "on",
                    color="warning" if is_watched else "secondary",
                    outline=not is_watched,
                    size="sm"
                ),
                # On-demand validation button (for non-watched organisms with sufficient reads)
                dbc.Button([
                    html.I(className="bi bi-check2-square me-1"),
                    "Validate" if not on_demand_validation else f"{on_demand_validation.get('validation_rate', 0):.0f}%"
                ],
                    id={"type": "on-demand-validate", "taxid": taxid, "name": name} if taxid else None,
                    color="success" if on_demand_validation and validation_level(on_demand_validation.get('validation_rate', 0), True) == "validated" else "info",
                    outline=not on_demand_validation,
                    size="sm",
                    title="Run BLAST validation for this organism"
                ) if show_validate_button and taxid and not is_watched else None
            ], size="sm")
        ])
    ], className=card_class, style=card_style)


def OrganismSummaryCard(
    total_organisms: int,
    total_reads: int,
    classification_rate: float,
    most_abundant: Optional[Dict[str, any]] = None
) -> dbc.Card:
    """
    Create summary card for organism overview.

    Args:
        total_organisms: Total number of unique organisms found
        total_reads: Total DNA sequences analyzed
        classification_rate: Percentage successfully classified
        most_abundant: Dict with "name" and "abundance" for top organism

    Returns:
        Summary card component
    """
    return dbc.Card([
        dbc.CardHeader(
            html.H4("Organism Analysis Summary", className="mb-0")
        ),
        dbc.CardBody([
            dbc.Row([
                dbc.Col([
                    html.Div([
                        html.H2(str(total_organisms), className="mb-0", style={"color": "var(--primary)"}),
                        html.P("Organisms Found", className="text-muted mb-0")
                    ], className="text-center")
                ], md=3),
                dbc.Col([
                    html.Div([
                        html.H2(f"{total_reads:,}", className="mb-0", style={"color": "var(--primary)"}),
                        html.P("DNA Sequences Analyzed", className="text-muted mb-0")
                    ], className="text-center")
                ], md=3),
                dbc.Col([
                    html.Div([
                        html.H2(f"{classification_rate:.1f}%", className="mb-0", style={"color": "var(--status-good)"}),
                        html.P("Sequences Identified", className="text-muted mb-0",
                               id="summary-classification-rate"),
                        dbc.Tooltip(
                            "Percentage of DNA sequences that could be matched to a known organism. "
                            "Higher is better. Values below 50% may indicate database limitations "
                            "or novel organisms.",
                            target="summary-classification-rate",
                            placement="bottom",
                        ),
                    ], className="text-center")
                ], md=3),
                dbc.Col([
                    html.Div([
                        html.H6("Most Abundant:", className="mb-1"),
                        html.P(
                            most_abundant.get("name", "N/A") if most_abundant else "N/A",
                            className="mb-0",
                            style={"fontSize": "14px"}
                        ),
                        html.Small(
                            f"({most_abundant.get('abundance', 0):.1f}%)" if most_abundant else "",
                            className="text-muted"
                        )
                    ])
                ], md=3)
            ])
        ])
    ], className="mb-4", style={"boxShadow": "var(--shadow-md)"})


def _rank_to_plain_language(rank: str) -> str:
    """Convert taxonomic rank code to plain language."""
    return rank_plain_label(rank)


# --------------------------------------------------------------------------- #
# The Quality Control tab's two cards, rendered from their views
# --------------------------------------------------------------------------- #

#: Colour and icon of each level of ``viewmodels/qc_cards.py`` (good, fair,
#: poor, not_measured); the levels are decided there, the colours here.
_GREY = "#6c757d"
_LEVEL_STYLES = {
    "poor": {"bg": "#dc3545", "icon": "x-circle-fill"},
    "fair": {"bg": "#ffc107", "icon": "exclamation-triangle-fill"},
    "good": {"bg": "#28a745", "icon": "check-circle-fill"},
    "not_measured": {"bg": _GREY, "icon": "dash-circle"},
}
#: The Base Quality card's left accent by its level (C7: the worse of its
#: Q20 and Q30 levels, each against its own mode's band).
_ACCENTS = {"poor": "#721c24", "fair": "#664d03", "good": "#155724",
            "not_measured": _GREY}
#: The Read Statistics card states no severity: its accent is the
#: Dashboard's info blue.
_INFO_ACCENT = "#084298"

_CARD_STYLE = {"backgroundColor": "#ffffff", "borderRadius": "8px",
               "padding": "16px 20px", "border": "1px solid #e9ecef"}
_TITLE_STYLE = {"fontWeight": "600", "fontSize": "12px",
                "color": "var(--text-label)"}
_QUALIFIER_STYLE = {"fontSize": "10px", "color": "var(--text-muted-inline)",
                    "fontWeight": "400"}
_FIGURE_STYLE = {"fontSize": "28px", "fontWeight": "700",
                 "letterSpacing": "-0.01em"}
_UNIT_STYLE = {"fontSize": "12px", "color": "var(--text-muted-inline)"}
_DIVIDER = {"width": "1px", "backgroundColor": "#dee2e6", "margin": "0 12px",
            "alignSelf": "stretch"}


def _card_header(icon: str, title: str, question: str) -> html.Div:
    return html.Div([
        html.I(className=f"bi bi-{icon} me-2", style={"color": "var(--text-label)"}),
        html.Span(title, style={"fontWeight": "600", "fontSize": "14px"}),
        html.Small(question, className="text-muted",
                   style={"fontSize": "11px", "fontWeight": "400"}),
    ], className="mb-3")


def _metric_title(title: str, qualifier: Optional[str] = None) -> html.Div:
    parts = [html.Span(title, style=_TITLE_STYLE)]
    if qualifier:
        parts.append(html.Span(qualifier, style=_QUALIFIER_STYLE))
    return html.Div(parts)


def _split_unit(text: str):
    """("1,234", " bp") from "1,234 bp"; a text without a unit stays whole."""
    number, sep, unit = text.rpartition(" ")
    return (number, f" {unit}") if sep and unit == "bp" else (text, None)


def _banded_figure(band, *, with_unit: bool = False) -> html.Div:
    """A band's figure in its level's colour, with the level's icon when
    measured; the figure of a value not measured is grey and has none."""
    style = _LEVEL_STYLES[band.level]
    measured = band.level != "not_measured"
    number, unit = _split_unit(band.text) if with_unit else (band.text, None)
    value = [number] + ([html.Span(unit, style=_UNIT_STYLE)] if unit else [])
    icon = (html.I(className=f"bi bi-{style['icon']} me-1",
                   style={"color": style["bg"], "fontSize": "12px"})
            if measured else None)
    return html.Div([icon, html.Span(
        value, className="qc-metric-value",
        style={**_FIGURE_STYLE, "color": style["bg"]})])


def _q_column(name: str, title: str, accuracy: str, band) -> html.Div:
    colour = _LEVEL_STYLES[band.level]["bg"]
    width = min(100, max(0, band.value or 0))
    return html.Div([
        _metric_title(title, accuracy),
        _banded_figure(band),
        html.Div([html.Div(style={"width": f"{width}%", "height": "6px",
                                  "backgroundColor": colour,
                                  "borderRadius": "3px"})],
                 style={"backgroundColor": "#e9ecef", "borderRadius": "3px",
                        "height": "6px", "marginTop": "4px"}),
        html.Small(band.label, className="qc-metric-label",
                   style={"fontSize": "10px", "fontWeight": "600",
                          "color": colour}),
    ], className=f"text-center qc-metric-{name}", style={"flex": "1"})


def _quality_sparkline(curve) -> html.Div:
    """The mean quality per position, with the Q20 and Q30 reference lines."""
    fig = go.Figure()
    fig.add_trace(go.Scatter(
        x=list(range(len(curve))), y=list(curve), mode='lines',
        line=dict(color='#007bff', width=1.5), fill='tozeroy',
        fillcolor='rgba(0, 123, 255, 0.1)',
        hovertemplate='Position %{x}: Q%{y:.1f}<extra></extra>'))
    fig.add_hline(y=20, line_dash="dash", line_color="#ffc107", line_width=1,
                  annotation_text="Q20", annotation_position="right")
    fig.add_hline(y=30, line_dash="dash", line_color="#28a745", line_width=1,
                  annotation_text="Q30", annotation_position="right")
    fig.update_layout(
        height=60, margin=dict(l=0, r=30, t=0, b=0),
        paper_bgcolor='rgba(0,0,0,0)', plot_bgcolor='rgba(0,0,0,0)',
        font=dict(family="Arial, sans-serif"), showlegend=False,
        xaxis=dict(showticklabels=False, showgrid=False, zeroline=False),
        yaxis=dict(showticklabels=False, showgrid=False, zeroline=False,
                   range=[0, 45]),
        hovermode="x")
    return html.Div([
        html.Div(style={"height": "1px", "backgroundColor": "#dee2e6",
                        "margin": "12px 0"}),
        html.Small("Per-Position Quality", className="text-muted d-block mb-1",
                   style={"fontSize": "10px", "textTransform": "uppercase",
                          "letterSpacing": "0.5px"}),
        dcc.Graph(figure=fig, config={'displayModeBar': False},
                  style={'height': '60px'}),
    ])


def _curve_note(note: str) -> html.Div:
    return html.Div([
        html.Div(style={"height": "1px", "backgroundColor": "#dee2e6",
                        "margin": "12px 0"}),
        html.Div([
            html.I(className="bi bi-info-circle me-1",
                   style={"color": "var(--text-muted-inline)"}),
            html.Small(note, className="text-muted qc-curve-note",
                       style={"fontSize": "11px"}),
        ], className="text-center py-2"),
    ])


def BaseQualityCard(view) -> html.Div:
    """The Base Quality card of a ``BaseQualityView``
    (``viewmodels/qc_cards.py``): the Q20+ and Q30+ rates with their band
    word and a bar, the bases processed, and the per-position quality curve
    when the view holds one (fastp) or the note that says why not (SeqKit).
    Every text, word and level is the view's; the card gives each level its
    colour."""
    bases = html.Div([
        _metric_title("Total Bases"),
        html.Div([html.Span(view.total_bases_text, className="qc-metric-value",
                            style={**_FIGURE_STYLE, "color": "var(--text-strong)"})]),
        html.Small(view.total_bases_detail, className="text-muted qc-metric-label",
                   style={"fontSize": "10px"}),
    ], className="text-center qc-metric-bases", style={"flex": "1"})
    metrics = html.Div([
        _q_column("q20", "Q20+", " (99% accurate)", view.q20),
        html.Div(style=_DIVIDER),
        _q_column("q30", "Q30+", " (99.9% accurate)", view.q30),
        html.Div(style=_DIVIDER),
        bases,
    ], className="d-flex align-items-stretch")
    if view.curve:
        curve = _quality_sparkline(view.curve)
    elif view.curve_note:
        curve = _curve_note(view.curve_note)
    else:
        curve = None
    return html.Div([
        _card_header("speedometer2", "Base Quality",
                     " - How accurate is each letter of the DNA sequence?"),
        metrics, curve,
    ], className="base-quality-card",
        style={**_CARD_STYLE, "borderLeft": f"6px solid {_ACCENTS[view.accent]}"})


def _mean_length_column(view) -> html.Div:
    number, unit = _split_unit(view.mean_length_text)
    if view.length_change_text is not None:
        longer = view.length_change_pct > 0
        colour = "#28a745" if longer else "#dc3545"
        under = html.Div([
            html.I(className=f"bi bi-arrow-{'up' if longer else 'down'}",
                   style={"color": colour, "fontSize": "10px"}),
            html.Small(f" {view.length_change_text}",
                       style={"color": colour, "fontSize": "10px"}),
        ], className="mt-1 qc-metric-change")
    else:
        under = html.Small(view.mean_length_detail,
                           className="text-muted qc-metric-detail",
                           style={"fontSize": "10px"})
    return html.Div([
        _metric_title("Mean Length"),
        html.Div([html.Span(number, style={**_FIGURE_STYLE,
                                           "color": "var(--text-strong)"}),
                  html.Span(unit or "", style=_UNIT_STYLE)],
                 className="qc-metric-value"),
        under,
    ], className="text-center qc-metric-mean", style={"flex": "1"})


def _read_band_column(name: str, title: str, qualifier: Optional[str], band,
                      *, with_unit: bool, coloured_label: bool) -> html.Div:
    """A Read Statistics figure with its word under it: the N50's word in
    its level's colour (bold when measured), the GC word muted."""
    if coloured_label:
        measured = band.level != "not_measured"
        label = html.Small(band.label, className="qc-metric-label", style={
            "fontSize": "10px", "fontWeight": "600" if measured else "400",
            "color": _LEVEL_STYLES[band.level]["bg"]})
    else:
        label = html.Small(band.label, className="text-muted qc-metric-label",
                           style={"fontSize": "10px"})
    return html.Div([
        _metric_title(title, qualifier),
        _banded_figure(band, with_unit=with_unit),
        label,
    ], className=f"text-center qc-metric-{name}", style={"flex": "1"})


def ReadStatisticsCard(view) -> html.Div:
    """The Read Statistics card of a ``ReadStatisticsView``
    (``viewmodels/qc_cards.py``): the mean read length (with its change
    against the raw reads when fastp measured both), the N50 and the GC
    content. Every text, word and level is the view's; the card gives each
    level its colour and keeps a fixed informational accent."""
    metrics = html.Div([
        _mean_length_column(view),
        html.Div(style=_DIVIDER),
        _read_band_column("n50", "N50", " (length metric)", view.n50,
                          with_unit=True, coloured_label=True),
        html.Div(style=_DIVIDER),
        _read_band_column("gc", "GC Content", None, view.gc,
                          with_unit=False, coloured_label=False),
    ], className="d-flex align-items-stretch")
    return html.Div([
        _card_header("rulers", "Read Statistics",
                     " - How long are the DNA sequences?"),
        metrics,
    ], className="read-statistics-card",
        style={**_CARD_STYLE, "borderLeft": f"6px solid {_INFO_ACCENT}"})
