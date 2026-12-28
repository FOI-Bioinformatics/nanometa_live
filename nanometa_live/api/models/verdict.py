"""The verdict response."""

from typing import List, Optional

from pydantic import BaseModel

from nanometa_live.core.utils.attribution import (
    ATTRIBUTION_LABEL, _attribution_phrase)
from nanometa_live.viewmodels.verdict import (
    ATTRIBUTION_FAILED_NOTE, VERDICT_TONE, Tone, VerdictResult, VerdictState)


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

    Carries the state, its tone and the two sentences. The tone says how
    the state is coloured; the icon is the frontend's concern.
    ``attribution_label`` is the label the banner writes before the
    attribution phrases ("Triggered by:"), set when any phrase is sent.
    ``attribution_failed_note`` is the sentence the banner shows when
    per-sample attribution did not resolve (set exactly when
    ``attribution_failed``); ``attribution_note`` names samples that could
    not be read this poll. A client shows each whenever it is set.
    """
    state: VerdictState
    tone: Tone
    title: str
    subtitle: str
    total_sample_count: Optional[int]
    triggering_pathogens: List[str]
    attribution: List[PathogenAttributionView]
    attribution_label: Optional[str]
    attribution_failed: bool
    attribution_failed_note: Optional[str]
    attribution_note: Optional[str]

    @classmethod
    def from_result(cls, result: VerdictResult) -> "VerdictView":
        d = result.descriptor
        attribution = [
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
        ]
        return cls(
            state=d.state,
            tone=VERDICT_TONE[d.state],
            title=d.title,
            subtitle=d.subtitle,
            total_sample_count=result.total_sample_count,
            triggering_pathogens=list(result.triggering_pathogens or []),
            attribution=attribution,
            attribution_label=(ATTRIBUTION_LABEL
                               if any(a.phrase for a in attribution) else None),
            attribution_failed=result.attribution_failed,
            attribution_failed_note=(ATTRIBUTION_FAILED_NOTE
                                     if result.attribution_failed else None),
            attribution_note=result.attribution_note,
        )


class VerdictResponse(BaseModel):
    """The verdict, and beside it the line on how many of its alerts are
    acknowledged: ``acknowledgements``, set under ACTION REQUIRED only. The
    verdict does not depend on it."""
    epoch: int
    results_dir: str
    verdict: VerdictView
    acknowledgements: Optional[str]
