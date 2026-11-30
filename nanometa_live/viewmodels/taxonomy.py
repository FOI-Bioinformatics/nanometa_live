"""Taxonomy page settings and the minimum-reads default.

Plain functions and dataclasses with no web-framework imports, because the Dash app
imports this module. Settings arrive as text from a query string or as values
from a form, so every function here accepts malformed input and returns a
default instead of raising.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Optional, Sequence, Tuple

#: Levels the charts can draw, broadest first. "S1" (subspecies / strain)
#: is offered by the level checklist and the Subspecies Focus preset.
CHART_LEVEL_ORDER: Tuple[str, ...] = ("D", "K", "P", "C", "O", "F", "G", "S", "S1")

#: Level sets of the presets. "custom" is not a preset: it takes the levels given.
TAXONOMY_PRESETS: Mapping[str, Tuple[str, ...]] = {
    "standard": ("P", "C", "O", "F", "G", "S"),
    "overview": ("D", "K", "P", "C"),
    "species_focus": ("F", "G", "S"),
    "clinical": ("F", "G", "S"),
    "full": ("D", "K", "P", "C", "O", "F", "G", "S"),
    # Subspecies below species, for databases that resolve them.
    "subspecies_focus": ("G", "S", "S1"),
}
PRESET_CHOICES: Tuple[str, ...] = tuple(TAXONOMY_PRESETS) + ("custom",)

VIEWS: Tuple[str, ...] = ("sankey", "sunburst")
COLOR_CHOICES: Tuple[str, ...] = ("lineage", "viridis", "tableau", "dark")
MAX_TAXA_CHOICES: Tuple[int, ...] = (5, 10, 15, 20, 30, 50, 0)
HEIGHT_CHOICES: Tuple[str, ...] = ("auto", "600", "800", "1000", "1200", "1500", "2000")
DOMAINS: Tuple[str, ...] = ("Bacteria", "Archaea", "Eukaryota", "Viruses")

DEFAULT_VIEW = "sankey"
DEFAULT_PRESET = "standard"
DEFAULT_MAX_TAXA = 10
DEFAULT_COLOR = "lineage"
DEFAULT_HEIGHT = "auto"
DEFAULT_MIN_READS = 10
DEFAULT_HIERARCHY: Tuple[str, ...] = ("D", "C", "G", "S")
#: Sample count from which an aggregate view raises the floor to 5 per sample.
AGGREGATE_SCALING_SAMPLES = 12


@dataclass(frozen=True)
class TaxonomySettings:
    """The settings applied to a Taxonomy view.

    ``max_taxa`` 0 means no cap; ``height`` is the text of the offered value.
    """

    view: str
    preset: str
    levels: Tuple[str, ...]
    domains: Tuple[str, ...]
    min_reads: int
    max_taxa: int
    color: str
    height: str


def min_reads_default(config: Optional[Mapping[str, Any]], n_samples: int,
                      aggregate: bool) -> Tuple[int, str]:
    """Return (value, hint) for the minimum-reads control.

    The value is the configured ``default_reads_per_level`` (at least 1; 10
    when unset or unreadable). For an aggregate view of 12 or more samples it
    is raised to ``max(configured, 5 * n)``. The hint is independent of the
    view and states the floor recommended for the sample count.
    """
    try:
        configured = int((config or {}).get("default_reads_per_level") or DEFAULT_MIN_READS)
    except (TypeError, ValueError, AttributeError):
        configured = DEFAULT_MIN_READS
    configured = max(1, configured)
    n = max(0, int(n_samples or 0))
    scaled = n >= AGGREGATE_SCALING_SAMPLES
    floor = max(configured, 5 * n) if scaled else configured
    hint = (f"min reads ({floor} recommended at {n} samples)" if scaled
            else f"min reads ({configured} default)")
    value = floor if (aggregate and scaled) else configured
    return value, hint


def _texts(value: Any) -> Optional[list]:
    """Comma-separated pieces of a text or of a list of texts; None for anything else."""
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, (list, tuple)):
        return None
    pieces = []
    for item in value:
        if not isinstance(item, str):
            return None
        pieces.extend(p.strip() for p in item.split(",") if p.strip())
    return pieces


def _scalar(value: Any, allowed: Sequence[str], default: str) -> str:
    """A single text from ``allowed``; a list, a number or any other text is the default."""
    return value if isinstance(value, str) and value in allowed else default


def _ordered_levels(candidates: Any) -> Tuple[str, ...]:
    pieces = _texts(candidates) or []
    return tuple(level for level in CHART_LEVEL_ORDER if level in pieces)


def _int_text(value: Any) -> Optional[int]:
    if isinstance(value, bool) or not isinstance(value, str):
        return None
    text = value.strip()
    if len(text) > 9 or not text.isascii() or not text.isdigit():
        return None
    return int(text)


def normalise_taxonomy_settings(raw: Mapping[str, Any], *, config: Optional[Mapping[str, Any]],
                                n_samples: int, aggregate: bool) -> TaxonomySettings:
    """Apply the settings in ``raw``, replacing anything unknown or malformed by its default.

    Never raises. A repeated parameter (a list where one value is expected) is
    treated as malformed. A known preset other than ``custom`` decides the
    levels; under ``custom`` the ``levels`` value does, and an empty result
    takes the configuration's ``default_hierarchy_letters``.
    """
    if not isinstance(raw, Mapping):
        raw = {}
    view = _scalar(raw.get("view"), VIEWS, DEFAULT_VIEW)
    preset = _scalar(raw.get("preset"), PRESET_CHOICES, DEFAULT_PRESET)
    color = _scalar(raw.get("color"), COLOR_CHOICES, DEFAULT_COLOR)
    height = _scalar(raw.get("height"), HEIGHT_CHOICES, DEFAULT_HEIGHT)

    max_taxa = _int_text(raw.get("max_taxa"))
    if max_taxa not in MAX_TAXA_CHOICES:
        max_taxa = DEFAULT_MAX_TAXA

    min_reads = _int_text(raw.get("min_reads"))
    if min_reads is None or min_reads < 1:
        min_reads = min_reads_default(config, n_samples, aggregate)[0]

    if preset != "custom":
        levels = TAXONOMY_PRESETS[preset]
    else:
        levels = _ordered_levels(raw.get("levels"))
        if not levels:
            configured = (config or {}).get("default_hierarchy_letters") \
                if isinstance(config, Mapping) else None
            levels = (_ordered_levels(list(configured)) if isinstance(configured, (list, tuple))
                      else ()) or DEFAULT_HIERARCHY

    chosen = _texts(raw.get("domains")) or []
    domains = tuple(d for d in DOMAINS if d in chosen) or DOMAINS

    return TaxonomySettings(view=view, preset=preset, levels=tuple(levels), domains=domains,
                            min_reads=min_reads, max_taxa=max_taxa, color=color, height=height)
