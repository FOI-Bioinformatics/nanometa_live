"""Which samples carry the organisms the alerts are about.

The Dashboard's sample table and the sample selector state, per sample, the
watched organisms the verdict found above their threshold in the run. Until
2026-12-24 only the alert cards named samples: a barcode with 4,429 reads of
*Francisella tularensis* read "Complete / Good" in the table.

The rows are the alert panel's (``AlertPanel.by_sample``, built from the
attribution its cards show, the hits its cap hides included), so the table
cannot disagree with a card. An organism is an alert OF A SAMPLE when that
sample alone reaches the entry's alert threshold, the rule the verdict names
samples by (``build_pathogen_attribution``); fewer reads are stated as below
the threshold. A sample is said to carry none only when its reads were
counted and screened.
"""
from dataclasses import dataclass
from typing import Literal, Optional, Sequence, Tuple

from nanometa_live.viewmodels.alerts import AlertPanel, SampleAlert

#: Verdict states reached by screening the results against the watchlist.
SCREENED_STATES = frozenset({
    "ACTION_REQUIRED", "MONITORING", "ALL_CLEAR", "INSUFFICIENT_READS"})

NONE = "None"
NOT_KNOWN = "--"
TOO_FEW = "Too few reads"
BELOW = "Below threshold: "
NOT_SCREENED_DETAIL = "These results were not screened against a watchlist."
NOT_COUNTED_DETAIL = "This sample's reads were not all counted."
SAMPLES_UNREAD_DETAIL = "The per-sample counts could not be read."
#: Organisms the detail names; the rest are counted.
DETAIL_NAMES = 3

SampleAlertTone = Literal["danger", "caution", "neutral"]


@dataclass(frozen=True)
class SampleAlertsCell:
    """What the sample table states of one sample. ``count`` is the watched
    organisms above their threshold in this sample alone; None: not known."""
    count: Optional[int]
    text: str
    detail: Optional[str]
    tone: SampleAlertTone


def alert_count_and_tone(alerts: Sequence[SampleAlert]
                         ) -> Tuple[int, SampleAlertTone]:
    above = [a for a in alerts if a.above_threshold]
    if not above:
        return 0, "neutral"
    return len(above), ("caution" if all(a.tier == "watched" for a in above)
                        else "danger")


def _named(alert: SampleAlert) -> str:
    return f"{alert.name} ({alert.reads:,} reads)"


def _cell_text(alerts: Sequence[SampleAlert]) -> str:
    more = f" +{len(alerts) - 1} more" if len(alerts) > 1 else ""
    return _named(alerts[0]) + more


def _detail(above: Sequence[SampleAlert],
            below: Sequence[SampleAlert]) -> str:
    def names(alerts):
        rest = len(alerts) - DETAIL_NAMES
        return "; ".join(map(_named, alerts[:DETAIL_NAMES])) + (
            f"; and {rest} more" if rest > 0 else "")
    parts = [names(above)] if above else []
    if below:
        parts.append(BELOW + names(below))
    return ". ".join(parts)


def _unknown(detail: str) -> SampleAlertsCell:
    return SampleAlertsCell(None, NOT_KNOWN, detail, "neutral")


def sample_alerts_cell(sample: str, *, panel: AlertPanel, verdict_state: str,
                       reads: Optional[int], unreadable_reports: int,
                       low_read_floor: int) -> SampleAlertsCell:
    """The cell of one sample; ``reads`` None: not measured."""
    alerts: Tuple[SampleAlert, ...] = panel.by_sample.get(sample, ())
    if alerts:
        above = [a for a in alerts if a.above_threshold]
        below = [a for a in alerts if not a.above_threshold]
        count, tone = alert_count_and_tone(alerts)
        return SampleAlertsCell(
            count, _cell_text(above) if above else BELOW + _cell_text(below),
            _detail(above, below), tone)
    if verdict_state not in SCREENED_STATES:
        return _unknown(NOT_SCREENED_DETAIL)
    if panel.error is not None:
        return _unknown(SAMPLES_UNREAD_DETAIL)
    if reads is None or unreadable_reports > 0:
        return _unknown(NOT_COUNTED_DETAIL)
    if reads < low_read_floor:
        return SampleAlertsCell(0, TOO_FEW, None, "neutral")
    return SampleAlertsCell(0, NONE, None, "neutral")

