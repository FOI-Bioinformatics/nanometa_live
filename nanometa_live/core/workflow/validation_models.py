"""What an on-demand validation is asked for and what it answers.

Plain data, imported by the engine (``on_demand_validator``), by the genome
lookup (``on_demand_genomes``) and by both interfaces. No sentence names a
path: an outcome can be read from another computer.
"""

from dataclasses import dataclass
from typing import Any, Literal, Mapping, Optional, Tuple

Method = Literal["blast", "minimap2", "both"]


@dataclass(frozen=True)
class ValidationTarget:
    """The organism to validate.

    ``taxid`` is the taxid its reads are counted under, which on a database
    with numbers of its own is not an NCBI taxid. ``entry`` is the watchlist
    entry the row is (its snapshot), None for an organism that is not
    watched. ``sample`` is the sample in view; a validation covers every
    sample whatever it says.
    """
    taxid: int
    name: str
    method: Method
    sample: Optional[str] = None
    entry: Optional[Mapping[str, Any]] = None


@dataclass(frozen=True)
class ResultLine:
    """One sample's result of one method, as the Validation page reads it.
    ``total`` and ``identity`` are None when the files did not carry them."""
    sample: str
    method: str
    status: str
    validated: int
    total: Optional[int]
    identity: Optional[float]


@dataclass(frozen=True)
class FailedPart:
    """One sample's check by one method ("blast" or "minimap2") that the
    pipeline failed and went on without."""
    sample: str
    method: str


@dataclass(frozen=True)
class ValidationOutcome:
    """A validation that ran to its end. ``results`` is empty when the
    pipeline gave no result for the organism. A pair in ``failed`` has no
    line in ``results``: what is on disk for it is an earlier check's."""
    taxid: int
    name: str
    method: str
    results: Tuple[ResultLine, ...]
    failed: Tuple[FailedPart, ...] = ()


class ValidationCancelled(Exception):
    """The validation stopped because a cancel was asked for."""


class ValidationFailed(Exception):
    """The validation could not be done; ``sentence`` says why and names no
    path."""

    def __init__(self, sentence: str) -> None:
        self.sentence = sentence
        super().__init__(sentence)
