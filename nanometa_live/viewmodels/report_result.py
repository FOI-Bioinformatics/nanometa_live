"""The result that a Pathogen Report's way to the Validation page selects
(plan 4g, Task 13; design decision 22).

``result_key`` is the row's key on that page (``validation.row_key``), in the
Genome Coverage section when ``method`` is ``minimap2``.
"""

from dataclasses import dataclass
from typing import Any, Mapping, Optional, Sequence, Tuple

from nanometa_live.app.tabs.dashboard_helpers import _VALIDATION_RANK
from nanometa_live.viewmodels.validation import row_key


@dataclass(frozen=True)
class ReportResult:
    """One result of the report's organism, as the Validation page lists it."""
    sample: str
    method: str
    result_key: str


def result_of(taxids: Sequence[int], samples: Sequence[str],
              lookup: Mapping[Tuple[str, int], Mapping[str, Any]]
              ) -> Optional[ReportResult]:
    """The result stated of ``samples`` for an organism whose results can
    stand under ``taxids``, chosen as its validation badge is: the first
    taxid with a result, and of its samples the best one. None without a
    result."""
    for taxid in taxids:
        found = [(name, lookup[(name, taxid)]) for name in samples
                 if (name, taxid) in lookup]
        if found:
            name, result = max(found, key=lambda pair: _VALIDATION_RANK.get(
                pair[1].get("status", "no_data"), 0))
            method = ("minimap2" if result.get("method") == "minimap2"
                      else "blast")
            return ReportResult(name, method, row_key(name, taxid, method))
    return None
