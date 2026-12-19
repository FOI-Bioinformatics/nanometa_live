"""Job responses (plan 4a): ``GET /jobs`` and ``GET /jobs/{id}``; the
refusal of ``POST /jobs/{id}/cancel`` (plan 4c).

``JobView`` is the job manager's own frozen dataclass (``api/jobs.py``),
served as it is, so the manager imports no pydantic.
"""

from typing import List, Literal

from pydantic import BaseModel

from nanometa_live.api.jobs import JobView


class JobsResponse(BaseModel):
    """The jobs of this process, newest first, at most 50."""
    jobs: List[JobView]


#: Why a cancel was refused: the job cannot be cancelled, or it has ended.
JobCancelRefusalCode = Literal["not_cancellable", "ended"]


class JobCancelRefusal(BaseModel):
    """The 409 answer of ``POST /jobs/{id}/cancel``."""
    code: JobCancelRefusalCode
    detail: str
