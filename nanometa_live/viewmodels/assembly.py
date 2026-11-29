"""Assembly view model: the Reports page's assembly card.

What the card states, decided once for Dash and the API (``AssemblyView``,
built by ``assembly_view`` from the loaders, or by ``assembly_view_of`` from
records already loaded). Moved with the Reports view from
``app/tabs/reports_helpers.py`` and ``app/tabs/reports_tab.py``, which render
it.

- An assembly below ``LOW_COVERAGE_ASSEMBLY`` median depth is a set of
  fragments, not a genome, and says so; one made with the low-depth
  override says so whatever its depth (CLAUDE.md "Assembly, Stage 2").
- Assembly off, failed, declined, awaiting, produced and unknown are
  different states with different words; none is an empty card.

Corrections of what the Dash tab stated before it rendered this view: the
low-depth override of a produced assembly is carried (Dash's block did not
read the decision records); the declined targets beside a failed assembly
are kept (Dash's failed card dropped them); a decision record outside the
closed vocabulary is stated as not recognised (Dash showed a raw reason word
or nothing); per target only the latest attempt's record is listed and a
produced target lists no decline (Dash listed every attempt). The decline
bar's tone is decided here (``depth_tone``); Dash draws it in its palette.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from nanometa_live.core.utils.assembly_loader import (
    load_assembly_decisions, load_assembly_stats,
)
from nanometa_live.viewmodels.report_tiles import (
    NO_VALUE_TEXT, NOT_PRODUCED, Kpi, as_mapping, int_or_none, kpi,
    quantity_value,
)

logger = logging.getLogger(__name__)

# A usable draft assembly of a bacterial genome needs roughly this depth;
# below LOW_COVERAGE_ASSEMBLY the contigs are fragments and the panel says so.
# Measured on the demo corpus: nothing in it reaches 2x (assembly audit,
# 2026-09-03), so this threshold is what makes the output honest rather than
# a tuning knob.
USABLE_ASSEMBLY_DEPTH = 30.0
LOW_COVERAGE_ASSEMBLY = 10.0

#: The number of contigs listed per assembly and of failed tasks named.
CONTIG_CAP = 10
FAILED_TASKS_NAMED = 3

#: The decision record's closed vocabulary (nanometanf
#: ``bin/assembly_depth_gate.py``, ``REASONS``): which reasons go with which
#: decision. A record outside it is stated as not recognised.
DECLINE_REASONS = ("insufficient_depth", "insufficient_bases", "no_reads",
                   "no_reference")
ATTEMPT_REASONS = ("attempt", "low_depth_override")

ASSEMBLY_OFF_TITLE = "Assembly not enabled"
ASSEMBLY_AWAITING_MESSAGE = "Assembly is enabled; no results yet."
ASSEMBLY_FAILED_TITLE = "Assembly failed"
ASSEMBLY_DECLINED_TITLE = "Not enough sequence to assemble"
ASSEMBLY_DECLINED_MESSAGE = (
    "The pipeline measured the reads available for each target and declined "
    "rather than publishing contigs that would read as a genome.")
NO_CONTIG_DETAIL = "No contig detail."
#: Used when an override record carries no text that says "fragments".
OVERRIDE_NOTE = ("Assembled with low-depth assembly allowed: the contigs are "
                 "fragments, not a genome.")


@dataclass(frozen=True)
class ContigRow:
    """One contig; ``depth`` None when the record states none."""
    name: str
    length: int
    depth: Optional[float]
    depth_text: str
    circular: bool


@dataclass(frozen=True)
class AssemblyBlock:
    """One produced assembly (a sample's metagenome, or one taxid in it).

    ``depth_note`` is "" unless the median depth is below
    ``LOW_COVERAGE_ASSEMBLY``; ``override_note`` is "" unless the pipeline's
    decision record says the low-depth override made it. At most
    ``CONTIG_CAP`` contigs, the longest first.
    """
    target: str
    sample: str
    taxid: Optional[int]
    kpis: Tuple[Kpi, ...]
    median_depth: Optional[float]
    depth_note: str
    low_depth_override: bool
    override_note: str
    contigs: Tuple[ContigRow, ...]
    contigs_note: str


@dataclass(frozen=True)
class DeclinedTarget:
    """A target the pipeline measured and declined to assemble.

    ``reason`` is the decision record's closed vocabulary, ``detail`` the
    pipeline's own text (with the shortfall when that text does not state
    it). ``depth_percent`` is the depth reached as a share of the depth
    needed (0 to 100), None when the record states neither. ``depth_tone``
    is how its bar is coloured: "caution" short of the depth needed,
    "neutral" at it (Dash draws that green, which is reserved for an earned
    ALL CLEAR), None without a bar.
    """
    target: str
    sample: str
    taxid: Optional[int]
    reason: str
    reason_label: str
    detail: str
    depth: Optional[float]
    required_depth: Optional[float]
    depth_percent: Optional[float]
    shortfall_bases: Optional[int]
    depth_tone: Optional[str]


@dataclass(frozen=True)
class UnrecognisedRecord:
    """A decision record outside the closed vocabulary, stated as such:
    ``text`` names the target and the record's words, then the pipeline's
    own text when it has one."""
    target: str
    sample: str
    taxid: Optional[int]
    text: str


@dataclass(frozen=True)
class AssemblyView:
    """The assembly card. Never without words.

    ``state``: ``off`` (not enabled), ``failed`` (a task failed and nothing
    was produced), ``declined`` (the pipeline declined every target),
    ``produced``, ``awaiting`` (enabled, no result yet) or ``unknown`` (the
    configuration does not say whether assembly was enabled, and nothing was
    produced). A recorded failure outranks "not enabled". Beside produced
    assemblies, ``declined_title``, ``failed_title`` and ``failed_message``
    state the declined targets and failed tasks ("" when there are none);
    in the failed state the declined targets are kept, introduced by
    ``declined_title`` and ``declined_message`` (a decline is a result; the
    Dash tab dropped them, a correction). ``unrecognised`` lists, in every
    state, the decision records outside the closed vocabulary, under
    ``unrecognised_title`` ("" when there are none).
    """
    state: str
    title: str
    message: str
    assemblies: Tuple[AssemblyBlock, ...]
    declined: Tuple[DeclinedTarget, ...]
    declined_title: str
    declined_message: str
    failed_tasks: Tuple[str, ...]
    failed_title: str
    failed_message: str
    unrecognised: Tuple[UnrecognisedRecord, ...]
    unrecognised_title: str


# --------------------------------------------------------------------------- #
# Assembly
# --------------------------------------------------------------------------- #

def assembly_coverage(a: Mapping[str, Any]) -> Optional[float]:
    """Median per-contig coverage, the number that says whether the rest mean
    anything.

    Flye states its mean coverage plainly in its own log and
    ``assembly_to_canonical.py`` keeps it per contig, but the summary block
    carries only contigs/length/N50/L50/circular/GC -- so the KPI row, which
    renders exactly the summary, never showed it. Measured on a real run: 63
    contigs at an N50 of 12,368 looked like a draft genome and was built at a
    median coverage of 4 (assembly audit, 2026-09-03).
    """
    values = [c.get("coverage") for c in (a.get("contigs") or [])
              if isinstance(c, Mapping)
              and isinstance(c.get("coverage"), (int, float))]
    if not values:
        return None
    values.sort()
    mid = len(values) // 2
    return values[mid] if len(values) % 2 else (values[mid - 1] + values[mid]) / 2.0


def decision_target(d: Mapping[str, Any]) -> str:
    """How a target is named: "<sample>, taxid <N>" or "<sample>"."""
    sample = d.get("sample") or d.get("sample_id") or "?"
    taxid = d.get("taxid")
    return f"{sample}, taxid {taxid}" if taxid else str(sample)


def _taxid(value: Any) -> Optional[int]:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    text = str(value or "").strip()
    return int(text) if text.isdigit() else None


def depth_note(coverage: Optional[float]) -> str:
    """The caveat of an assembly built at low depth, or ""."""
    if coverage is None or coverage >= LOW_COVERAGE_ASSEMBLY:
        return ""
    return (f"Median contig depth {coverage:.0f}x. A usable draft of a "
            f"bacterial genome needs roughly {USABLE_ASSEMBLY_DEPTH:.0f}x, "
            "so these contigs are fragments rather than a genome.")


def declined_target(d: Mapping[str, Any]) -> DeclinedTarget:
    """One declined candidate: the reason and how far short it fell.

    The depth bar is the point. A bare "declined" is not actionable; "1.9x of
    the 30x needed" tells an operator to keep sequencing, and the shortfall in
    megabases tells them how much longer.
    """
    depth = quantity_value(d.get("estimated_depth"))
    required = quantity_value(d.get("required_depth"))
    percent = None
    if depth is not None and required:
        percent = max(0.0, min(100.0, 100.0 * depth / required))
    shortfall = d.get("shortfall_bases")
    detail = d.get("reason_text") or d.get("reason") or ""
    # The pipeline's own text usually states the shortfall; only add it
    # when the record does not, so the panel never says it twice.
    if (isinstance(shortfall, (int, float)) and shortfall > 0
            and "more" not in detail.lower()):
        detail += f" About {shortfall / 1e6:.0f} Mb more sequence is needed."
    reason = str(d.get("reason", "declined"))
    return DeclinedTarget(
        target=decision_target(d), sample=str(d.get("sample") or ""),
        taxid=_taxid(d.get("taxid")), reason=reason,
        reason_label=reason.replace("_", " "), detail=str(detail),
        depth=depth, required_depth=required,
        depth_percent=percent, shortfall_bases=int_or_none(shortfall),
        depth_tone=None if percent is None
        else "caution" if percent < 100 else "neutral")


def failed_tasks_phrase(failed: Sequence[str]) -> str:
    """"N assembly task(s) (a, b, c +k more)"."""
    shown = ", ".join(failed[:FAILED_TASKS_NAMED])
    more = (f" +{len(failed) - FAILED_TASKS_NAMED} more"
            if len(failed) > FAILED_TASKS_NAMED else "")
    plural = "s" if len(failed) != 1 else ""
    return f"{len(failed)} assembly task{plural} ({shown}{more})"


def failed_alone_message(failed: Sequence[str]) -> str:
    """The failed card's sentence, when nothing was produced."""
    return (f"No assembly was produced. The pipeline isolated "
            f"{failed_tasks_phrase(failed)}, so the run continued without "
            "it. See the run log.")


def failed_beside_message(failed: Sequence[str]) -> str:
    """The sentence beside produced assemblies."""
    return f"{failed_tasks_phrase(failed)} produced no assembly. See the run log."


def declined_section_title(n: int) -> str:
    return f"Declined: not enough sequence ({n})"


def assembly_failed_tasks(results_dir: Optional[str]) -> List[str]:
    """Assembly tasks the pipeline isolated, from nanometanf's lost-input markers.

    nanometanf runs bin/nanometanf_lost_input_marker.sh as the afterScript of
    every isolated process, so an ignored FLYE or MINIASM exit leaves a marker
    under pipeline_info/lost_inputs/. Without this the Reports tab could not
    tell a failed assembly from one that was never enabled.
    """
    if not results_dir:
        return []
    try:
        from nanometa_live.core.export.run_status import read_lost_inputs
        return sorted({
            str(m.get("sample") or "?")
            for m in (read_lost_inputs(results_dir) or [])
            # read_lost_inputs returns the process as "stage"; matching a
            # "process" key found nothing and a failed FLYE was never named.
            if any(t in str(m.get("stage") or m.get("process") or "").upper()
                   for t in ("FLYE", "MINIASM", "MINIMAP2_AVA"))
        })
    except Exception:
        return []


def _attempt_number(d: Mapping[str, Any]) -> int:
    v = quantity_value(d.get("attempt"))
    return int(v) if v is not None else 0


def _target_key(d: Mapping[str, Any]) -> Tuple[str, Optional[int]]:
    """A record's or an assembly's target: (sample, taxid or None for the
    sample's metagenome)."""
    return (str(d.get("sample") or ""), _taxid(d.get("taxid")))


def latest_records(decisions: Sequence[Mapping[str, Any]],
                   produced: Sequence[Tuple[str, Optional[int]]] = ()
                   ) -> List[Mapping[str, Any]]:
    """The records to list: per target, only the latest attempt's.

    In real time each attempt writes its own record and is built from a
    superset of the reads of the last, so the newest result supersedes the
    earlier ones (CLAUDE.md "Assembly in real time (Stage 3)"). A record
    without an attempt number cannot be ordered and is always kept. A
    target in ``produced`` (it has an assembly) lists no decline. Batch
    mode writes one record per target, which is kept.
    """
    latest: Dict[Tuple[str, Optional[int]], int] = {}
    for d in decisions:
        if quantity_value(d.get("attempt")) is not None:
            key = _target_key(d)
            latest[key] = max(latest.get(key, _attempt_number(d)), _attempt_number(d))
    produced_keys = set(produced)
    out = []
    for d in decisions:
        key = _target_key(d)
        if quantity_value(d.get("attempt")) is not None \
                and _attempt_number(d) != latest[key]:
            continue
        if key in produced_keys and d.get("decision") == "declined":
            continue
        out.append(d)
    return out


def _override_notes(decisions: Sequence[Mapping[str, Any]]) -> Dict[Tuple[str, Optional[int]], str]:
    """(sample, taxid) -> the note of each target the override assembled.

    The stats artifact names no attempt, so the attempt behind a produced
    assembly cannot be identified; in real time each attempt writes its own
    record. The note is therefore kept when ANY record of the target
    carries the override (a later record that does not cannot remove it),
    with the text of the latest such attempt.
    """
    notes: Dict[Tuple[str, Optional[int]], Tuple[int, str]] = {}
    for d in decisions:
        if d.get("decision") != "attempt" or not (
                d.get("low_depth_override") is True
                or d.get("reason") == "low_depth_override"):
            continue
        text = str(d.get("reason_text") or "")
        key = _target_key(d)
        note = text if "fragments" in text.lower() else OVERRIDE_NOTE
        attempt = _attempt_number(d)
        if key not in notes or attempt >= notes[key][0]:
            notes[key] = (attempt, note)
    return {key: note for key, (_attempt, note) in notes.items()}


def is_recognised_decision(d: Mapping[str, Any]) -> bool:
    """Whether a record's decision and reason are in the closed vocabulary."""
    decision, reason = d.get("decision"), d.get("reason")
    return ((decision == "declined" and reason in DECLINE_REASONS)
            or (decision == "attempt" and reason in ATTEMPT_REASONS))


def unrecognised_record(d: Mapping[str, Any]) -> UnrecognisedRecord:
    target = decision_target(d)
    decision = "" if d.get("decision") is None else str(d.get("decision"))
    reason = "" if d.get("reason") is None else str(d.get("reason"))
    text = (f"The assembly record for {target} is not recognised by this "
            f"version (decision \"{decision}\", reason \"{reason}\").")
    detail = str(d.get("reason_text") or "").strip()
    return UnrecognisedRecord(
        target=target, sample=str(d.get("sample") or ""),
        taxid=_taxid(d.get("taxid")),
        text=f"{text} {detail}" if detail else text)


def unrecognised_title(n: int) -> str:
    return f"Assembly records not recognised ({n})" if n else ""


def _contig_row(c: Mapping[str, Any]) -> ContigRow:
    depth = quantity_value(c.get("coverage"))
    return ContigRow(
        name=str(c.get("name", "")), length=int_or_none(c.get("length")) or 0,
        depth=depth, depth_text=f"{depth:.1f}x" if depth else NO_VALUE_TEXT,
        circular=bool(c.get("is_circular")))


def assembly_block(a: Mapping[str, Any], override_note: str = "") -> AssemblyBlock:
    """One assembly: its tiles, depth caveat and longest contigs."""
    s = as_mapping(a.get("summary"))
    coverage = assembly_coverage(a)
    kpis = (
        kpi("contigs", "Contigs", s.get("total_contigs"), nd=0),
        kpi("total_length", "Total bp", s.get("total_length"), nd=0),
        kpi("largest_contig", "Largest bp", s.get("largest_contig"), nd=0),
        kpi("n50", "N50", s.get("n50"), nd=0),
        kpi("circular_contigs", "Circular", s.get("circular_contigs"), nd=0),
        Kpi(key="median_depth", label="Median depth",
            value=quantity_value(coverage),
            text=f"{coverage:.0f}x" if coverage is not None else NO_VALUE_TEXT),
    )
    contigs = [c for c in (a.get("contigs") or []) if isinstance(c, Mapping)]
    contigs = sorted(contigs, key=lambda c: quantity_value(c.get("length")) or 0,
                     reverse=True)[:CONTIG_CAP]
    return AssemblyBlock(
        target=decision_target(a) if a.get("taxid") else str(a.get("sample", "")),
        sample=str(a.get("sample", "")), taxid=_taxid(a.get("taxid")),
        kpis=kpis, median_depth=quantity_value(coverage),
        depth_note=depth_note(coverage),
        low_depth_override=bool(override_note), override_note=override_note,
        contigs=tuple(_contig_row(c) for c in contigs),
        contigs_note="" if contigs else NO_CONTIG_DETAIL)


def _assembly_absent(enabled: Optional[bool], failed: Tuple[str, ...],
                     declined: Tuple[DeclinedTarget, ...],
                     unrecognised: Tuple[UnrecognisedRecord, ...] = ()) -> AssemblyView:
    """Why there is no assembly, in words."""
    common = dict(assemblies=(), failed_tasks=failed, failed_title="",
                  failed_message="", unrecognised=unrecognised,
                  unrecognised_title=unrecognised_title(len(unrecognised)))
    if declined and not failed:
        # The pipeline measured and said no. That is a result, not an absence.
        return AssemblyView(state="declined", title=ASSEMBLY_DECLINED_TITLE,
                            message=ASSEMBLY_DECLINED_MESSAGE, declined=declined,
                            declined_title="", declined_message="", **common)
    if failed:
        # A recorded failure outranks "not enabled": the caller may not know
        # whether assembly was on, but a marker proves a task ran and failed.
        # Its declined targets stay: each is a measurement of its own.
        return AssemblyView(
            state="failed", title=ASSEMBLY_FAILED_TITLE,
            message=failed_alone_message(failed), declined=declined,
            declined_title=declined_section_title(len(declined)) if declined else "",
            declined_message=ASSEMBLY_DECLINED_MESSAGE if declined else "",
            **common)
    if enabled is False:
        state, title, message = "off", ASSEMBLY_OFF_TITLE, ""
    elif enabled:
        state, title, message = "awaiting", "", ASSEMBLY_AWAITING_MESSAGE
    else:
        state, title, message = "unknown", NOT_PRODUCED, ""
    return AssemblyView(state=state, title=title, message=message,
                        declined=(), declined_title="", declined_message="",
                        **common)


def assembly_view_of(stats: Sequence[Mapping[str, Any]],
                     decisions: Sequence[Mapping[str, Any]],
                     failed: Sequence[str],
                     enabled: Optional[bool]) -> AssemblyView:
    """The assembly card of loaded records: the assembly statistics, the
    decision records and the tasks the lost-input markers name (as
    ``load_assembly_stats``, ``load_assembly_decisions`` and
    ``assembly_failed_tasks`` return them)."""
    stats = [a for a in (stats or ()) if isinstance(a, Mapping)]
    decisions = [d for d in (decisions or ()) if isinstance(d, Mapping)]
    failed = tuple(str(x) for x in (failed or ()))
    listed = latest_records(decisions, [_target_key(a) for a in stats])
    declined = tuple(declined_target(d) for d in listed
                     if is_recognised_decision(d) and d.get("decision") == "declined")
    unrecognised = tuple(unrecognised_record(d) for d in listed
                         if not is_recognised_decision(d))
    if not stats:
        return _assembly_absent(enabled, failed, declined, unrecognised)
    notes = _override_notes(decisions)
    blocks = tuple(assembly_block(a, notes.get(_target_key(a), ""))
                   for a in stats)
    return AssemblyView(
        state="produced", title="", message="", assemblies=blocks,
        declined=declined,
        declined_title=declined_section_title(len(declined)) if declined else "",
        declined_message="", failed_tasks=failed,
        failed_title=ASSEMBLY_FAILED_TITLE if failed else "",
        failed_message=failed_beside_message(failed) if failed else "",
        unrecognised=unrecognised,
        unrecognised_title=unrecognised_title(len(unrecognised)))


def assembly_view(main_dir: Optional[str], enabled: Optional[bool]) -> AssemblyView:
    """The assembly card of ``main_dir``; ``enabled`` None means the caller
    cannot tell whether assembly was enabled."""
    return assembly_view_of(load_assembly_stats(main_dir),
                            load_assembly_decisions(main_dir),
                            assembly_failed_tasks(main_dir), enabled)
