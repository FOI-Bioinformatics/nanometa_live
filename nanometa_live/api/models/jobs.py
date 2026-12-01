"""Job responses (plan 4a): ``GET /jobs`` and ``GET /jobs/{id}``.

``JobView`` is the job manager's own frozen dataclass (``api/jobs.py``),
served as it is, so the manager imports no pydantic.
"""

from typing import List

from pydantic import BaseModel

from nanometa_live.api.jobs import JobView


class JobsResponse(BaseModel):
    """The jobs of this process, newest first, at most 50."""
    jobs: List[JobView]
