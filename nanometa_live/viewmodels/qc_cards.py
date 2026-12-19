"""The Quality Control tab's two quality cards as views.

The Base Quality card states the share of bases at Q20 and Q30 and the
bases processed; the Read Statistics card states the mean read length,
the N50 and the GC content. Each band's level and word are decided here,
for the Dash card and the API alike, from the measurements in
``QcInputs``.

The rules are those of today's ``BaseQualityCard`` and
``ReadStatisticsCard`` (``app/components/organism_components.py``) and
their callbacks in ``app/tabs/qc_tab.py``: fastp first, SeqKit when fastp
gives no bases (Base Quality) or no mean length (Read Statistics); the
bands relax in amplicon mode (``_is_amplicon_mode``, passed in as
``amplicon``). A rate that was not recorded is not measured, never 0.0%
Poor (audit 2026-08-17, finding Q2).

Three differences from Dash, each deliberate:

- C7: the N50 word ("Good", "Fair", "Short") follows the same band as its
  level. Dash took the word from the whole-genome bands in amplicon mode
  while its colour used the amplicon bands. Likewise the Base Quality
  card's accent is the worse of its Q20 and Q30 levels, each judged
  against its own mode's band; Dash judged the lower rate against fixed
  30/45 bands in both modes.
- C13: a card states one source. When fastp kept no bases (or no reads) and
  SeqKit is read instead, Dash still drew fastp's quality curve and
  compared SeqKit's mean length with fastp's raw mean; here the curve and
  the comparison come only from fastp.
- A value that was not measured reads ``NO_VALUE_TEXT`` where Dash showed
  an em dash or "N/A"; the word beside it is Dash's.
"""
import math
from dataclasses import dataclass
from typing import Any, Mapping, Optional, Sequence, Tuple

from nanometa_live.app.tabs.qc_tab_helpers import (
    aggregate_fastp_read_stats,
    fastp_quality_rates,
    read_set_note,
)
from nanometa_live.viewmodels.dashboard import NO_VALUE_TEXT
from nanometa_live.viewmodels.qc_inputs import QcInputs

LEVEL_GOOD = "good"
LEVEL_FAIR = "fair"
LEVEL_POOR = "poor"
LEVEL_NOT_MEASURED = "not_measured"

SOURCE_FASTP = "fastp"
SOURCE_SEQKIT = "seqkit"

#: (poor below, fair below) of each band, keyed by amplicon mode. A value
#: at or above "fair below" is good. Short amplicon reads carry
#: proportionally more low-quality read ends, so Q20/Q30 sit lower on good
#: amplicon data, and an N50 equal to the amplicon length is by design.
Q20_BANDS: Mapping[bool, Tuple[float, float]] = {
    False: (50.0, 65.0), True: (20.0, 40.0)}
Q30_BANDS: Mapping[bool, Tuple[float, float]] = {
    False: (25.0, 45.0), True: (10.0, 25.0)}
N50_BANDS: Mapping[bool, Tuple[float, float]] = {
    False: (1000.0, 2000.0), True: (100.0, 200.0)}
#: GC content (%): normal from 40 to 60, unusual to 35 and 65.
GC_NORMAL: Tuple[float, float] = (40.0, 60.0)
GC_UNUSUAL: Tuple[float, float] = (35.0, 65.0)

Q_LABELS = {LEVEL_GOOD: "Good", LEVEL_FAIR: "Fair", LEVEL_POOR: "Poor",
            LEVEL_NOT_MEASURED: "Not recorded"}
N50_LABELS = {LEVEL_GOOD: "Good", LEVEL_FAIR: "Fair", LEVEL_POOR: "Short",
              LEVEL_NOT_MEASURED: "Not measured for this selection"}
GC_LABELS = {LEVEL_GOOD: "Normal", LEVEL_FAIR: "Unusual",
             LEVEL_POOR: "Atypical", LEVEL_NOT_MEASURED: "N/A"}

SEQKIT_CURVE_NOTE = "Per-position quality curve not available (Chopper QC)"
#: Dash draws the per-position curve only above this many positions, and
#: at most ``CURVE_MAX_POSITIONS`` of them.
CURVE_MIN_POSITIONS = 10
CURVE_MAX_POSITIONS = 150


@dataclass(frozen=True)
class Banded:
    """A measured value with its band.

    ``value`` is None when not measured; ``text`` is the value as shown
    ("87.3%", "1,234 bp"), ``NO_VALUE_TEXT`` when None. ``level`` is
    ``good``, ``fair``, ``poor`` or ``not_measured``; ``label`` its word.
    """
    value: Optional[float]
    text: str
    level: str
    label: str


@dataclass(frozen=True)
class ReadSetNote:
    """The reads a SeqKit-fed card describes, and a mismatch with Kraken2."""
    caption: str
    mismatch: Optional[str]


@dataclass(frozen=True)
class BaseQualityView:
    """The Base Quality card.

    ``accent`` is the level of the card's accent: the worse of the Q20 and
    Q30 levels, ``not_measured`` only when neither was measured. ``curve`` holds the mean
    quality per position of the first fastp report that has one (at most
    150 positions), empty unless the source is fastp and the curve is long
    enough to draw; ``curve_note`` says why a SeqKit card has none.
    ``read_set`` is set for a SeqKit card only.
    """
    source: str
    q20: Banded
    q30: Banded
    accent: str
    total_bases: int
    total_bases_text: str
    total_bases_detail: str
    curve: Tuple[float, ...]
    curve_note: Optional[str]
    read_set: Optional[ReadSetNote]


@dataclass(frozen=True)
class ReadStatisticsView:
    """The Read Statistics card.

    ``length_change_pct`` is the signed change of the mean length against
    fastp's raw mean, in percent; it and its text are None when there is
    no raw mean or the change is at most 1 bp, where Dash shows the exact
    mean (``mean_length_detail``) instead.
    """
    source: str
    mean_length: float
    mean_length_text: str
    mean_length_detail: str
    length_change_pct: Optional[float]
    length_change_text: Optional[str]
    n50: Banded
    gc: Banded
    read_set: Optional[ReadSetNote]


def _level(value: float, bands: Tuple[float, float]) -> str:
    poor_below, fair_below = bands
    if value < poor_below:
        return LEVEL_POOR
    if value < fair_below:
        return LEVEL_FAIR
    return LEVEL_GOOD


def _measured(value: Any) -> Optional[float]:
    """``value`` as a float, None when absent or not a finite number."""
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _banded(value: Any, bands: Tuple[float, float], labels: Mapping[str, str],
            text_of) -> Banded:
    number = _measured(value)
    if number is None:
        return Banded(value=None, text=NO_VALUE_TEXT,
                      level=LEVEL_NOT_MEASURED, label=labels[LEVEL_NOT_MEASURED])
    level = _level(number, bands)
    return Banded(value=number, text=text_of(number), level=level,
                  label=labels[level])


def _percent_text(value: float) -> str:
    return f"{value:.1f}%"


def format_read_length(length: float) -> str:
    """A read length as the cards show it: "12.3K" from 10 kb, else "1,234"."""
    if length >= 10000:
        return f"{length / 1000:.1f}K"
    return f"{length:,.0f}"


def _length_text(value: float) -> str:
    return f"{format_read_length(value)} bp"


def format_bases(bases: int) -> str:
    """A base count with its unit (Gb, Mb, Kb or bp), as the card shows it."""
    if bases >= 1_000_000_000:
        return f"{bases / 1_000_000_000:.2f} Gb"
    if bases >= 1_000_000:
        return f"{bases / 1_000_000:.1f} Mb"
    if bases >= 1_000:
        return f"{bases / 1_000:.1f} Kb"
    return f"{bases} bp"


def q20_band(value: Any, amplicon: bool) -> Banded:
    """The Q20 rate (%) with its band."""
    return _banded(value, Q20_BANDS[bool(amplicon)], Q_LABELS, _percent_text)


def q30_band(value: Any, amplicon: bool) -> Banded:
    """The Q30 rate (%) with its band."""
    return _banded(value, Q30_BANDS[bool(amplicon)], Q_LABELS, _percent_text)


def n50_band(value: Any, amplicon: bool) -> Banded:
    """The N50 (bp) with its band; the word follows the same band (C7)."""
    return _banded(value, N50_BANDS[bool(amplicon)], N50_LABELS, _length_text)


def gc_band(value: Any) -> Banded:
    """The GC content (%) with its band; the same in both modes."""
    number = _measured(value)
    if number is None:
        return _banded(None, GC_NORMAL, GC_LABELS, _percent_text)
    if GC_NORMAL[0] <= number <= GC_NORMAL[1]:
        level = LEVEL_GOOD
    elif GC_UNUSUAL[0] <= number <= GC_UNUSUAL[1]:
        level = LEVEL_FAIR
    else:
        level = LEVEL_POOR
    return Banded(value=number, text=_percent_text(number), level=level,
                  label=GC_LABELS[level])


#: Levels from worst to best, for the accent's "worse of the two".
_LEVEL_ORDER = (LEVEL_POOR, LEVEL_FAIR, LEVEL_GOOD)


def _accent(q20: Banded, q30: Banded) -> str:
    """The worse of the two measured levels (C7); not measured without one."""
    known = [b.level for b in (q20, q30) if b.level != LEVEL_NOT_MEASURED]
    if not known:
        return LEVEL_NOT_MEASURED
    return min(known, key=_LEVEL_ORDER.index)


def _first_curve(payloads: Sequence[Mapping[str, Any]]) -> Tuple[float, ...]:
    """The first fastp mean-quality curve that Dash would draw.

    The search ends at the first payload with a non-empty curve, as in
    Dash: when that curve has 10 positions or fewer the answer is ``()``,
    even if a later payload holds a longer one.
    """
    for payload in payloads:
        after = (payload or {}).get("read1_after_filtering", {}) or {}
        values = (after.get("quality_curves", {}) or {}).get("mean", []) or []
        if values:
            if len(values) <= CURVE_MIN_POSITIONS:
                return ()
            points = [_measured(v) for v in values[:CURVE_MAX_POSITIONS]]
            return tuple(p for p in points if p is not None)
    return ()


def _kraken_total(inputs: QcInputs) -> Optional[int]:
    """Reads Kraken2 processed; None unless both counts were measured."""
    if inputs.classified is None or inputs.unclassified is None:
        return None
    return int(inputs.classified) + int(inputs.unclassified)


def _read_set(inputs: QcInputs, seqkit_reads: int) -> Optional[ReadSetNote]:
    if not seqkit_reads:
        return None
    caption, mismatch = read_set_note(seqkit_reads, _kraken_total(inputs))
    return ReadSetNote(caption=caption, mismatch=mismatch)


def base_quality_view(inputs: QcInputs, *, amplicon: bool
                      ) -> Optional[BaseQualityView]:
    """The Base Quality card, or None for its empty state ("No Quality Data")."""
    source, q20, q30, total_bases, curve = None, None, None, 0, ()
    seqkit_reads = 0
    if inputs.fastp_payloads:
        source = SOURCE_FASTP
        rates = fastp_quality_rates(inputs.fastp_payloads)
        total_bases, q20, q30 = rates["total_bases"], rates["q20"], rates["q30"]
        curve = _first_curve(inputs.fastp_payloads)
    if total_bases == 0 and inputs.seqkit is not None:
        source, curve = SOURCE_SEQKIT, ()
        total_bases = int(inputs.seqkit.get("total_bases") or 0)
        seqkit_reads = int(inputs.seqkit.get("total_reads") or 0)
        q20 = inputs.seqkit.get("q20_percent")
        q30 = inputs.seqkit.get("q30_percent")
    if total_bases == 0:
        return None
    q20_b, q30_b = q20_band(q20, amplicon), q30_band(q30, amplicon)
    return BaseQualityView(
        source=source, q20=q20_b, q30=q30_b, accent=_accent(q20_b, q30_b),
        total_bases=total_bases, total_bases_text=format_bases(total_bases),
        total_bases_detail=f"{total_bases:,} bp",
        curve=curve,
        curve_note=SEQKIT_CURVE_NOTE if source == SOURCE_SEQKIT else None,
        read_set=_read_set(inputs, seqkit_reads) if source == SOURCE_SEQKIT else None,
    )


def _length_change(mean_length: float, before: Optional[float]
                   ) -> Tuple[Optional[float], Optional[str]]:
    """(signed % change, text) against the raw mean, as Dash shows it."""
    if before is None or before <= 0:
        return None, None
    change = mean_length - before
    if abs(change) <= 1:
        return None, None
    pct = change / before * 100
    return pct, f"{abs(pct):.1f}% vs raw"


def read_statistics_view(inputs: QcInputs, *, amplicon: bool
                         ) -> Optional[ReadStatisticsView]:
    """The Read Statistics card, or None for its empty state."""
    source, mean_length, before, n50, gc = None, 0.0, None, None, None
    seqkit_reads = 0
    if inputs.fastp_payloads:
        source = SOURCE_FASTP
        stats = aggregate_fastp_read_stats(
            [(p or {}).get("summary", {}) for p in inputs.fastp_payloads])
        mean_length = stats["mean_length"]
        before, gc = stats["mean_length_before"], stats["gc_content"]
    if mean_length == 0 and inputs.seqkit is not None:
        source, before = SOURCE_SEQKIT, None
        mean_length = float(inputs.seqkit.get("mean_length") or 0.0)
        n50, gc = inputs.seqkit.get("n50"), inputs.seqkit.get("gc_percent")
        seqkit_reads = int(inputs.seqkit.get("total_reads") or 0)
    if mean_length == 0:
        return None
    pct, change_text = _length_change(mean_length, before)
    return ReadStatisticsView(
        source=source, mean_length=float(mean_length),
        mean_length_text=_length_text(mean_length),
        mean_length_detail=f"{mean_length:,.0f} bp",
        length_change_pct=pct, length_change_text=change_text,
        n50=n50_band(n50, amplicon), gc=gc_band(gc),
        read_set=_read_set(inputs, seqkit_reads) if source == SOURCE_SEQKIT else None,
    )
