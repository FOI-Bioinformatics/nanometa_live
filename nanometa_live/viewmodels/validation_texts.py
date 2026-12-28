"""Texts and groupings of the Validation view that the browser shows as
sent: the sentence of a selected sample without results (V5), a result
card's detail line, the per-read selector's sample sections, the one
coverage-class result per check (V13 of plan 3f), the text of
a result's mean alignment length (rulings T4-f(b), T4-f(c) of plan 3e),
the match-quality chart's choice of bars and its sentences (ruling T9-b),
and the summary's reads line (V10).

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


def coverage_rows(rows: Sequence[Any]) -> Tuple[Any, ...]:
    """One coverage-class result per (sample, taxid), in the order the
    checks first appear (V13 of plan 3f).

    The parser reads an aggregate "both" entry with minimap2 fields as two
    results of one check: a BLAST-class result and a separate minimap2
    record. The minimap2 record is the coverage measurement and stands for
    the check; a "both" result does so only when the check has no minimap2
    record."""
    chosen: "OrderedDict[Tuple[str, int], Any]" = OrderedDict()
    for r in rows:
        if r.method not in ("minimap2", "both"):
            continue
        pair = (r.sample_id, r.taxid)
        held = chosen.get(pair)
        if held is None or (held.method != "minimap2" and r.method == "minimap2"):
            chosen[pair] = r
    return tuple(chosen.values())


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
    """The card's detail line (dash: app/tabs/validation_render.py result_card)."""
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
    {class}"``, possibly followed by ``"#N"``; ``validation.build_rows``); None
    for any other value."""
    if not isinstance(key, str):
        return None
    parts = key.rsplit("|", 2)
    if len(parts) != 3 or not parts[1].isdigit():
        return None
    return parts[0], int(parts[1])


#: The chart's empty sentences: no bar although reads were examined, and
#: every BLAST check failed (none examined).
EXAMINED_NO_IDENTITY_TEXT = (
    "Reads were examined but no BLAST match reached a positive identity — see "
    "the result cards below for per-species status.")
ALL_FAILED_TEXT = "Every BLAST check failed; see the result cards below."

#: The most bars the match-quality chart draws (ruling T9-b of plan 3e): a
#: bar per result made the chart 27,488 elements at 129 organisms by 24
#: samples; the table lists every result.
CHART_CAP = 100


def chart_selection(rows: Sequence[Any]) -> Tuple[Tuple[str, ...], Optional[str]]:
    """(keys of the results the chart draws, the sentence on the rest).

    Every result whose mean identity was measured, in the results' order,
    up to ``CHART_CAP``; past it the ``CHART_CAP`` with the lowest mean
    identity (the ones that call for caution), ties by status rank and then
    key, still in the results' order, with a sentence that says how many of
    how many are drawn. None when every measured result is drawn."""
    measured = [r for r in rows if r.identity_mean is not None]
    if len(measured) <= CHART_CAP:
        return tuple(r.key for r in measured), None
    lowest = sorted(measured, key=lambda r: (r.identity_mean, r.status_rank, r.key))[:CHART_CAP]
    chosen = {r.key for r in lowest}
    return (tuple(r.key for r in measured if r.key in chosen),
            f"Showing the {CHART_CAP} results with the lowest mean identity of "
            f"{len(measured):,}; the table lists all.")


def chart_empty_text(blast: Sequence[Any]) -> Optional[str]:
    """Why the match-quality chart has no bar, None when it has one. A
    failed check examined nothing, so when every check failed the chart
    does not say that reads were examined."""
    if any(r.identity_mean is not None for r in blast):
        return None
    if all(r.status == "failed" for r in blast):
        return ALL_FAILED_TEXT
    return EXAMINED_NO_IDENTITY_TEXT


def summary_reads_text(rows: Sequence[Any]) -> str:
    """The summary's reads line over ``rows`` (``ValidationRow``). V10:
    checks whose total was not recorded are stated apart, never summed as a
    total of 0."""
    recorded = [r for r in rows if r.total_reads is not None]
    validated = sum(r.validated_reads for r in recorded)
    total = sum(r.total_reads for r in recorded)
    unrecorded = len(rows) - len(recorded)
    shown = (f"{validated:,} of {total:,} reads validated "
             f"({validated / total * 100:.1f}%)" if total > 0 else None)
    if not unrecorded:
        return shown or "Reads validated: -- (no validation data)"
    more = sum(r.validated_reads for r in rows if r.total_reads is None)
    checks = f"{unrecorded} check{'s' if unrecorded != 1 else ''}"
    if shown is None:
        n = validated + more
        return (f"{n:,} read{'s' if n != 1 else ''} validated; the total examined "
                f"was not recorded for {checks}.")
    return (f"{shown}; {more:,} more read{'s' if more != 1 else ''} validated in "
            f"{checks} whose total examined was not recorded.")
