"""The alert panel responses."""

from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, ConfigDict

from nanometa_live.api.models.acknowledgements import AckStateView, EntryRef
from nanometa_live.core.utils.read_support import (
    READ_SUPPORT_TOOLTIP, read_support_label)
from nanometa_live.core.utils.sample_labels import display_sample_name
from nanometa_live.core.workflow.acknowledgements import AckLog
from nanometa_live.viewmodels.alerts import (
    AlertCard, AlertPanel, AlertSample, Tier, validation_badge_text)


#: Sample rows an alert card carries inline; the rest are fetched from
#: ``GET /alerts/{taxid}/samples`` when the card is opened.
ALERT_CARD_SAMPLES_INLINE = 5


class AlertSampleView(BaseModel):
    """One sample of a card. ``sample`` is the folder name (the key);
    ``display_name`` is how the Dash card names it (``display_sample_name``)."""
    sample: str
    display_name: str
    reads: int
    abundance: float
    is_negative_control: bool

    @classmethod
    def from_sample(cls, s: AlertSample) -> "AlertSampleView":
        return cls(sample=s.sample, display_name=display_sample_name(s.sample),
                   reads=s.reads, abundance=s.abundance,
                   is_negative_control=s.is_negative_control)


class AlertValidationView(BaseModel):
    """A card's validation summary; further summary keys pass through.

    ``label`` is the badge text and ``detail`` its explanation line, worded
    by ``validation_badge_text`` as the Dash card's badge words them (every
    tier shows the identity).
    """
    model_config = ConfigDict(extra="allow")

    status: str
    identity: float
    method: str
    n_validated: int
    n_samples: int
    label: str
    detail: str

    @classmethod
    def from_summary(cls, summary: Optional[dict]
                     ) -> Optional["AlertValidationView"]:
        """None when the summary gives no badge (None, "no_data", unknown)."""
        words = validation_badge_text(summary, show_identity=True)
        if words is None:
            return None
        # Whether Validate is offered is said in the detail line.
        shown = {k: v for k, v in summary.items() if k != "can_validate"}
        return cls.model_validate(
            {**shown, "label": words.label, "detail": words.detail})


class AlertCardView(BaseModel):
    """One alert card.

    ``samples`` holds the first ``ALERT_CARD_SAMPLES_INLINE`` rows in the
    attribution order (reads, descending); ``sample_count`` counts all of
    them. ``attribution_taxid`` is the key of ``GET /alerts/{taxid}/samples``
    and is null when the card has no samples or shares its key with an
    earlier card. ``report_key`` is the number the card's report and its
    other controls are opened by (``GET /alerts/{taxid}/report``): unique
    across the panel and the only field that request matches a card by;
    null when the card offers no report control. ``validation`` is null
    when the card shows no validation
    badge: validation never ran, or its status has none ("no_data").
    ``confidence_label`` and ``confidence_detail`` are the read-support
    words of the Dash cards (``read_support_label`` and
    ``READ_SUPPORT_TOOLTIP``; the Dash high-risk card writes the label in
    lower case), null where ``confidence`` is null. ``entry`` names the
    card's watchlist entry to ``POST /alerts/acknowledge`` (with ``reads``);
    ``acknowledgement`` is what the card states of one, null on a card below
    ACTION REQUIRED, which offers none. ``counted_note`` is what the card
    states beside its reads about the report row counted, null when that row
    is the entry's own and nothing contains it (``counted_note``,
    owner question 2 of plan 4g).
    """
    tier: Tier
    name: str
    common_name: str
    taxid: Optional[int]
    reads: int
    abundance_pct: float
    confidence: Optional[str]
    confidence_label: Optional[str]
    confidence_detail: Optional[str]
    recommendation: Optional[str]
    samples: List[AlertSampleView]
    sample_count: int
    attribution_taxid: Optional[int]
    validation: Optional[AlertValidationView]
    ambiguous_with: List[str]
    report_key: Optional[int]
    entry: Optional[EntryRef]
    acknowledgement: Optional[AckStateView]
    counted_note: Optional[str]

    @classmethod
    def from_card(cls, c: AlertCard, acknowledgement: Optional[AckStateView]
                  ) -> "AlertCardView":
        return cls(
            tier=c.tier, name=c.name, common_name=c.common_name,
            taxid=c.taxid, reads=c.reads, abundance_pct=c.abundance_pct,
            confidence=c.confidence,
            confidence_label=(read_support_label(c.confidence)
                              if c.confidence is not None else None),
            confidence_detail=(READ_SUPPORT_TOOLTIP
                               if c.confidence is not None else None),
            recommendation=c.recommendation,
            samples=[AlertSampleView.from_sample(s)
                     for s in c.samples[:ALERT_CARD_SAMPLES_INLINE]],
            sample_count=len(c.samples),
            attribution_taxid=c.attribution_taxid,
            validation=AlertValidationView.from_summary(c.validation),
            ambiguous_with=list(c.ambiguous_with),
            report_key=c.report_key,
            entry=EntryRef.from_identity(c.identity),
            acknowledgement=acknowledgement,
            counted_note=c.counted_note,
        )


class AlertPanelView(BaseModel):
    """The cards shown and the counts of every hit, shown or not.

    ``overflow_count`` hits have no card (the display cap);
    ``overflow_names`` names the first three of them. ``error`` is set when
    the panel could not be built in full and, when the verdict is RESULTS
    UNREADABLE, carries the verdict's subtitle. An empty panel without an
    error does not say why it is empty; take the reason from the verdict.
    """
    cards: List[AlertCardView]
    total: int
    critical_count: int
    high_count: int
    watched_count: int
    overflow_count: int
    overflow_names: List[str]
    error: Optional[str]

    @classmethod
    def from_panel(cls, panel: AlertPanel, *, log: AckLog,
                   now: datetime) -> "AlertPanelView":
        """The panel with what the run's ``log`` says of each alert at
        ``now``."""
        return cls(
            cards=[AlertCardView.from_card(
                c, AckStateView.for_entry(panel, c.identity, log, now))
                for c in panel.cards],
            total=panel.total,
            critical_count=panel.critical_count,
            high_count=panel.high_count,
            watched_count=panel.watched_count,
            overflow_count=panel.overflow_count,
            overflow_names=list(panel.overflow_names),
            error=panel.error,
        )


class AlertsResponse(BaseModel):
    epoch: int
    results_dir: str
    panel: AlertPanelView


class AlertSamplesResponse(BaseModel):
    epoch: int
    taxid: int
    samples: List[AlertSampleView]
