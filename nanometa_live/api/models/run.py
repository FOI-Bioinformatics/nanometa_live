"""Run status, health and sample list responses."""

from dataclasses import asdict
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict

from nanometa_live.api.models.run_control import RunControlsView
from nanometa_live.viewmodels.run import HeaderColor, HeaderStatus, RunStateView
from nanometa_live.viewmodels.throughput import ThroughputView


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
    #: Seconds since the epoch of the sample's newest output file, or null
    #: when it has none. Added by ``GET /samples``; the hub does not hold it.
    last_data_at: Optional[float] = None
    #: How many watched organisms reach their alert threshold in this sample
    #: alone, and the most severe of them. 0 is not a negative result: the
    #: sample table says whether the sample was screened. Added by
    #: ``GET /samples`` from the alert panel of the same snapshot.
    alert_count: int = 0
    alert_tone: Literal["danger", "caution", "neutral"] = "neutral"


class HeaderStatusView(BaseModel):
    color: HeaderColor
    text: str
    details: str

    @classmethod
    def from_status(cls, h: HeaderStatus) -> "HeaderStatusView":
        return cls(color=h.color, text=h.text, details=h.details)


class ThroughputViewModel(BaseModel):
    """The header throughput tile. Rates are per minute over the buffer's
    window, whatever the hub's tick spacing; each is sent as a number and
    as its text."""
    state: Literal["idle", "normal", "stalled"]
    text: str
    reads_per_min: Optional[float]
    reads_text: str
    files_per_min: Optional[float]
    files_text: str
    last_data_age_s: Optional[float]
    last_data_text: Optional[str]
    #: When reads last advanced (epoch seconds, server clock); set when
    #: stalled, so a client can age the stall after the response.
    last_data_at: Optional[float]

    @classmethod
    def from_view(cls, v: ThroughputView) -> "ThroughputViewModel":
        return cls(**asdict(v))


class RunStatusResponse(BaseModel):
    epoch: int
    run: RunStateView
    header: HeaderStatusView
    status: RunStatus
    throughput: ThroughputViewModel
    #: The server's clock when the response was built, so a client can age
    #: the run's times and the stall without trusting its own clock.
    server_time: float
    #: Whether Start and Stop are available, and why Start is not.
    controls: RunControlsView
    #: Whether offline mode is on (the header's switch; plan 4b, ruling 8).
    offline: bool = False


class SamplesResponse(BaseModel):
    epoch: int
    samples: list[SampleView]
    #: The server's clock when the response was built, so a client can age
    #: ``last_data_at`` without trusting its own clock.
    server_time: float

