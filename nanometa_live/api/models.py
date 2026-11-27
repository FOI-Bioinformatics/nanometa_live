"""Response models of the HTTP API (pydantic).

Only modules under ``nanometa_live.api`` import this one. The Dash app
imports ``nanometa_live.viewmodels``, which holds plain functions and
dataclasses, so the dashboard still imports and runs on the Werkzeug server
in an environment that lacks pydantic.
"""

from typing import List, Literal, Optional

from pydantic import BaseModel, ConfigDict

from nanometa_live.core.utils.attribution import _attribution_phrase
from nanometa_live.viewmodels.run import HeaderColor, HeaderStatus, RunStateView
from nanometa_live.viewmodels.verdict import (
    VERDICT_TONE, Tone, VerdictResult, VerdictState)


class Health(BaseModel):
    status: Literal["ok"]
    version: str
    api: Literal["v1"]


class RunStatus(BaseModel):
    """Backend status: the fields this API's consumers read are typed.

    Other backend keys pass through as extras and are typed when a
    consumer needs them.
    """
    model_config = ConfigDict(extra="allow")

    running: bool = False
    pipeline_status: str = "stopped"
    completed: bool = False
    stopped_run: bool = False
    stop_reason: Optional[str] = None
    errors: list[str] = []


class SampleView(BaseModel):
    name: str
    display_name: str
    has_output: bool
    negative_control: bool
    unreadable_reports: int = 0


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
    """
    state: VerdictState
    tone: Tone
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
            tone=VERDICT_TONE[d.state],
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


class HeaderStatusView(BaseModel):
    color: HeaderColor
    text: str
    details: str

    @classmethod
    def from_status(cls, h: HeaderStatus) -> "HeaderStatusView":
        return cls(color=h.color, text=h.text, details=h.details)


class RunStatusResponse(BaseModel):
    epoch: int
    run: RunStateView
    header: HeaderStatusView
    status: RunStatus


class VerdictResponse(BaseModel):
    epoch: int
    results_dir: str
    verdict: VerdictView


class SamplesResponse(BaseModel):
    epoch: int
    samples: list[SampleView]
