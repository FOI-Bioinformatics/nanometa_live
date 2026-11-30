"""Texts and groupings of the Validation view that the browser shows as
sent: the sentence of a selected sample without results (V5), a result
card's detail line, the per-read selector's sample sections and the text of
a result's mean alignment length (rulings T4-f(b), T4-f(c) of plan 3e).

Plain functions and dataclasses with no web-framework imports, because the
Dash app imports the Validation view, which imports this module.
"""
from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass
from typing import Any, Mapping, Optional, Sequence, Tuple

#: The text of a value that was not measured.
NOT_MEASURED = "--"


@dataclass(frozen=True)
class ReadGroup:
    """One sample's section of the per-read selector: ``count`` distinct
    organisms among its BLAST results, ``header`` Dash's section label
    (drawn by app/tabs/validation_render.py ``detail_options``) and
    ``label`` the same words without the dashes, the option of React's
    sample select (ruling T9-a of plan 3e)."""
    sample: str
    count: int
    header: str
    label: str


def read_groups(rows: Sequence[Any]) -> Tuple[ReadGroup, ...]:
    """The selector's sections over ``rows``' BLAST-class results, samples
    in the order of the results."""
    organisms: "OrderedDict[str, set]" = OrderedDict()
    for r in rows:
        if r.method_class == "blast":
            organisms.setdefault(r.sample_id, set()).add(r.taxid)
    groups = []
    for sample, taxids in organisms.items():
        label = f"{sample} ({len(taxids)} species)"
        groups.append(ReadGroup(sample, len(taxids), f"-- {label} --", label))
    return tuple(groups)


def alignment_length_text(value: Optional[float]) -> str:
    """The mean alignment length in whole base pairs, as the card's detail
    line writes it ("Mean align 500 bp"); "--" when not measured."""
    return NOT_MEASURED if value is None else f"{value:.0f}"


def sample_without_results_text(sample: str, others: int, in_batch: bool = False) -> str:
    """V5: the sentence for a selected sample without results while
    ``others`` results exist for other samples (in the batch shown when
    ``in_batch``)."""
    text = f"No validation results for {sample}."
    where = " in this batch" if in_batch else ""
    if others == 1:
        return f"{text} 1 result exists for other samples{where}."
    if others > 1:
        return f"{text} {others} results exist for other samples{where}."
    return text


def detail_text(d: Mapping[str, Any]) -> str:
    """The card's detail line (dash: create_validation_result_card)."""
    bits = []
    lo, hi = d.get("percent_identity_min", 0.0) or 0.0, d.get("percent_identity_max", 0.0) or 0.0
    if hi > 0 and hi != lo:
        bits.append(f"Identity range {lo:.1f}-{hi:.1f}%")
    if (d.get("alignment_length_mean") or 0) > 0:
        bits.append(f"Mean align {d['alignment_length_mean']:.0f} bp")
    if (d.get("coverage_depth_mean") or 0) > 0:
        bits.append(f"Mean depth {d['coverage_depth_mean']:.1f}x")
    accession = d.get("reference_accession") or ""
    if accession:
        length = d.get("reference_length") or 0
        bits.append(f"Ref: {accession}" + (f" ({length / 1e6:.2f} Mbp)" if length > 0 else ""))
    return " | ".join(bits)


def row_key_parts(key: Any) -> Optional[Tuple[str, int]]:
    """(sample, taxid) of a Validation row's ``key`` (``"{sample}|{taxid}|
    {class}"``, possibly followed by ``"#N"``; ``validation._rows``); None
    for any other value."""
    if not isinstance(key, str):
        return None
    parts = key.rsplit("|", 2)
    if len(parts) != 3 or not parts[1].isdigit():
        return None
    return parts[0], int(parts[1])
