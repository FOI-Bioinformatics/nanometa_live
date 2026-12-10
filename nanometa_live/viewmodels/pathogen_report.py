"""Pathogen report view model.

What the Pathogen Report dialog states about one organism: its record (name,
threat level, biosafety level, recommended action, notes), the reads and
abundance in the selected sample, the read support those reads give, the
samples that carry it, its confirmatory validation, its name check and the
external references that point at its own record. The Dash dialog, the HTTP
API and the React dialog read the same ``PathogenReport``, so the three
cannot state different things about one organism. Every word is decided
here; integers are sent as numbers only.

The rules are those of Dash's earlier dialog builders in
``dashboard_helpers`` (``build_report_payload``, removed in plan 3b Task 11),
with the corrections below; since that task Dash's ``handle_view_report``
renders this view on every opening (``dashboard_render.report_dialog_outputs``),
and the differences below are differences from that earlier dialog.
What was opened (the watched entry, its card, the report taxid of its
reads) is decided in ``pathogen_report_opening`` from the taxid and the
control that opened the report. Reads are ``cumul_reads`` of that report
taxid in the selected sample's report; the samples are the aggregate
per-sample attribution, found through ``samples_for_detection``; references
follow ``build_reference_links`` (NCBI only for a real NCBI taxid or a
resolved link, GTDB only when resolved, the Federal Select Agent Program
always). Where the current alert panel has a card for the organism, and
the reads are read from the report taxid the card counts, the samples and
the validation are the card's own, so the dialog and the card cannot
disagree.

Differences from the Dash dialog, each intended:

- The time is the moment the report was generated (``generated_at``),
  labelled "Report generated". Dash labelled the same moment "Reported",
  which reads as a detection time.
- The report knows which control opened it. An Organisms card hands over a
  report row's taxid, a database taxid: on a database whose taxids are not
  NCBI's, row 1392 is not *Bacillus anthracis*, and Dash opened its report
  with the row's reads beside the card's samples. Such a row is its own
  unwatched report now; it is a watched entry's only as that entry's
  database taxid, or as its NCBI taxid when the profile says NCBI.
- The reads of an alert card's report are those the card counts (its
  report taxid); Dash tried the NCBI taxid first, so beside a colliding
  row the card said 640 reads and the dialog 40.
- Opened by a watched entry's database taxid (the Organisms page's watched
  cards carry it), the report is that entry's, as from its alert card. Dash
  kept the database taxid as the NCBI taxid when no taxid mapping was
  loaded, and so stated "Taxonomy ID 4005020" and linked NCBI Taxonomy to
  record 4005020 for *B. anthracis* on a flextaxd database. On a node two
  entries share, the report is that of the entry the alert card names;
  Dash opened the first entry with that database taxid.
- A watched entry decides its threat level, biosafety level, category,
  recommended action and notes, as its alert card does; the built-in
  pathogen record fills only what the entry does not state. Dash took them
  from the built-in record, so the dialog said CRITICAL beside a HIGH card
  for *B. anthracis* and HIGH beside a CRITICAL card for five shipped
  watchlist entries.
- The dialog's colour is ``tone``, decided here: "alarm" for an entry
  among the hits that put the verdict in ACTION REQUIRED (critical and
  high hits above their thresholds, over all samples), "warning" for any
  other watched detection, "neutral" otherwise. Dash coloured the banner by the threat
  level, so a critical entry with no reads, or the built-in record of an
  organism on no watchlist, read in the colour of a detection.
- An organism on no watchlist links NCBI Taxonomy only when the loaded
  database's profile says its taxids are NCBI's. Dash linked every report
  taxid, so on a GTDB database the button opened an unrelated record. A
  grafted node of a flextaxd database (an NCBI backbone, so the profile
  says NCBI) is still linked: nothing the index records tells a grafted
  node from a backbone one.
"""
import logging
import math
import time
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Dict, List, Mapping, Optional, Sequence, Set, Tuple

from nanometa_live.app.tabs.dashboard_helpers import (
    SELECT_AGENTS_URL,
    _load_validation_lookup,
    augment_attribution_for_unresolved,
    compute_detection_confidence,
)
from nanometa_live.app.utils import organisms_memo
from nanometa_live.core.config.threat_levels import threat_level_info
from nanometa_live.core.taxonomy.pseudo_taxid import is_real_ncbi_taxid
from nanometa_live.core.taxonomy.validation_taxids import validation_taxids
from nanometa_live.core.utils import pathogen_database
from nanometa_live.core.utils.attribution import samples_for_detection
from nanometa_live.core.utils.classification_loaders import load_kraken_data
from nanometa_live.core.utils.read_support import (
    READ_SUPPORT_TOOLTIP,
    read_support_level,
)
from nanometa_live.core.utils.sample_labels import display_sample_name
from nanometa_live.core.workflow.on_demand_helpers import (
    validation_minimum,
    validation_offered,
)
from nanometa_live.viewmodels.alerts import (
    EMPTY_ALERT_PANEL,
    AlertCard,
    AlertPanel,
    EntryIdentity,
    ValidationBadgeText,
    _validation,
    entry_identity,
    validation_badge_text,
    watched_nodes,
)
from nanometa_live.viewmodels.organisms import (
    _ensure_watchlist_loaded,
    gather_organisms,
)
from nanometa_live.viewmodels.pathogen_report_opening import (
    OPENED_FROM,
    OpenedFrom,
    Opening,
    open_from_alert,
    open_from_organism,
    open_from_watched,
    taxids_are_ncbi,
    with_counted_row,
)
from nanometa_live.viewmodels.report_result import ReportResult, result_of

logger = logging.getLogger(__name__)

__all__ = ["PathogenReport", "ReferenceLink", "ReportSample",
           "SELECT_AGENTS_URL", "error_report", "gather_pathogen_report",
           "reference_links"]

NCBI_TAXONOMY_URL = (
    "https://www.ncbi.nlm.nih.gov/Taxonomy/Browser/wwwtax.cgi?id={taxid}")
NCBI_LABEL = "NCBI Taxonomy"
GTDB_LABEL = "GTDB"
SELECT_AGENTS_LABEL = "Select Agents (FSAP)"

#: Samples named in ``detected_in_text`` before "+N more".
SAMPLES_NAMED = 5
#: The time format of ``generated_at_text``, to the minute as Dash shows it.
GENERATED_AT_FORMAT = "%Y-%m-%d %H:%M"

NOT_WATCHED_COMMON_NAME = "Not in pathogen watchlist"
NOT_WATCHED_ACTION = "Follow standard laboratory biosafety protocols"
NOT_WATCHED_NOTE = ("This organism is not in any active watchlist. Review "
                    "classification results for context.")
NOT_WATCHED_BANNER = "Not on watchlist"
NO_NOTES = "No additional notes available."
ERROR_ACTION = "Review classification results manually."
ERROR_BANNER = "Report unavailable"
#: The note of a report that could not be built; the reason follows.
ERROR_NOTE = "The full pathogen report could not be built: {reason}"
#: The note of a report whose per-sample counts could not be read (no
#: samples are listed, which must not read as "in no sample").
SAMPLES_UNREAD_NOTE = "The per-sample counts could not be read: {reason}"
#: The sentence of an opening whose number its control no longer shows,
#: by ``opened_from`` (the API's 404 detail; the Dash dialog states it).
NOT_SHOWN = {
    "alert": "No alert card or watched entry for taxid {key}.",
    "organism": "No organism with taxid {key} is shown.",
    "watched": "No watched entry with key {key} is shown.",
}
#: The dialog's colour (``PathogenReport.tone``).
TONE_ALARM = "alarm"
TONE_WARNING = "warning"
TONE_NEUTRAL = "neutral"
REPORT_TONES = (TONE_ALARM, TONE_WARNING, TONE_NEUTRAL)
NAME_FOUND = "Name found in NCBI/GTDB"
NAME_NOT_LOOKED_UP = "Not looked up"


@dataclass(frozen=True)
class ReferenceLink:
    """One external reference: its button label and the record it opens."""
    label: str
    url: str


@dataclass(frozen=True)
class ReportSample:
    """One sample that carries the organism, with its cumulative reads."""
    name: str
    display_name: str
    reads: int
    negative_control: bool


@dataclass(frozen=True)
class PathogenReport:
    """The Pathogen Report dialog for one organism.

    ``state`` is ``pathogen`` (a watchlist entry or a built-in pathogen
    record), ``not_watched`` (neither) or ``error`` (the report could not
    be built; ``notes`` says why). ``taxid`` is the taxid the report was
    asked for, None when it was opened from a watched card, whose number
    is the watchlist manager's key (``entry_key``); ``ncbi_taxid`` the NCBI
    taxid the record and the references use; ``shown_taxid`` the one the
    dialog states as "Taxonomy ID" (None in the error report of a watched
    card, which knows no taxid).

    ``reads`` and ``abundance`` (Kraken2's ``%``) are of the selected
    sample, None when the sample's report has no row for the organism;
    ``samples`` is the per-sample attribution over all samples, in the order
    of their reads. ``read_support`` is the band of ``reads``, not a
    statistical interval, and ``read_support_tooltip`` explains the bands
    (the title of the dialog's Read support label, the same words in every
    report). ``taxid_validation_label`` states the watchlist's
    name lookup in NCBI/GTDB (None when the organism is on no watchlist);
    ``validation`` holds the confirmatory BLAST/minimap2 badge, empty when
    validation never ran. ``tone`` is the dialog's colour (``_tone``):
    ``alarm``, ``warning`` or ``neutral``; the threat level is stated in
    words only. ``generated_at`` is when this report was built.
    ``identity`` is the watchlist entry the report is of, which an
    acknowledgement names (``viewmodels/acknowledgements.hit_of`` finds its
    alert); None for an organism on no watchlist and in the ``error`` state.
    ``result`` is the row of the Validation page that states the result in
    the sample in view, or for all samples the one the badge states; None
    without one.
    """
    state: str
    taxid: Optional[int]
    ncbi_taxid: Optional[int]
    shown_taxid: Optional[int]
    name: str
    common_name: str
    annotation: str
    category: str
    bsl: str
    threat_level: Optional[str]
    threat_label: str
    threat_meaning: str
    reads: Optional[int]
    abundance: Optional[float]
    abundance_text: str
    read_support: str
    read_support_label: str
    taxid_validation_label: Optional[str]
    action: Optional[str]
    action_level: str
    tone: str
    notes: Tuple[str, ...]
    references: Tuple[ReferenceLink, ...]
    samples: Tuple[ReportSample, ...]
    samples_total_reads: int
    detected_in_text: Optional[str]
    across_samples_text: Optional[str]
    lineage_text: Optional[str]
    gtdb_lineage_text: Optional[str]
    validation: Tuple[ValidationBadgeText, ...]
    generated_at: float
    generated_at_text: str
    entry_key: Optional[int] = None
    read_support_tooltip: str = READ_SUPPORT_TOOLTIP
    identity: Optional[EntryIdentity] = None
    result: Optional[ReportResult] = None


def reference_links(ncbi_taxid: Optional[int] = None,
                    ncbi_link: Optional[str] = None,
                    gtdb_link: Optional[str] = None
                    ) -> Tuple[ReferenceLink, ...]:
    """The references that point at this organism's own records.

    NCBI Taxonomy for a resolved NCBI link or a real NCBI taxid (never a
    pseudo-taxid); GTDB only for a resolved GTDB link, never built from a
    name; the Federal Select Agent Program list always.
    """
    links: List[ReferenceLink] = []
    ncbi_url = ncbi_link or (
        NCBI_TAXONOMY_URL.format(taxid=int(ncbi_taxid))
        if is_real_ncbi_taxid(ncbi_taxid) else None)
    if ncbi_url:
        links.append(ReferenceLink(NCBI_LABEL, ncbi_url))
    if gtdb_link:
        links.append(ReferenceLink(GTDB_LABEL, gtdb_link))
    links.append(ReferenceLink(SELECT_AGENTS_LABEL, SELECT_AGENTS_URL))
    return tuple(links)


def _int(value: Any) -> Optional[int]:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


# --------------------------------------------------------------------------- #
# Reads, samples, validation
# --------------------------------------------------------------------------- #

def _report_row(main_dir: str, sample: Optional[str],
                candidates: Sequence[int]) -> Dict[str, Any]:
    """Cumulative reads, ``%``, name and rank of the first candidate in the
    sample's report; empty when none is there or the load failed."""
    if not main_dir:
        return {}
    try:
        frame = load_kraken_data(main_dir, sample)
        if frame.empty:
            return {}
        for taxid in candidates:
            match = frame[frame["taxid"] == int(taxid)]
            if match.empty:
                continue
            row = match.iloc[0]
            abundance = float(row.get("%", 0) or 0.0)
            return {
                "reads": int(row.get("cumul_reads", row.get("reads", 0)) or 0),
                # A percentage that is not a finite number is not stated.
                "abundance": abundance if math.isfinite(abundance) else None,
                "name": str(row.get("name", "")).strip(),
                "rank": str(row.get("rank", "")),
            }
    except Exception as exc:
        logger.debug("Pathogen report: reads for %s: %s", candidates, exc)
    return {}


def _breakdown_rows(main_dir: str, config: Mapping[str, Any],
                    candidates: Sequence[int]
                    ) -> Tuple[List[Dict[str, Any]], Optional[str], Set[int]]:
    """Per-sample rows over all samples, with the second look the banner
    and the cards apply, None, and the report taxids found in the samples;
    ``([], reason, set())`` when the read failed (supplementary detail: the
    report still opens, and says so)."""
    from nanometa_live.core.utils.sample_detector import get_available_samples
    if not main_dir or not candidates:
        return [], None, set()
    try:
        samples = [s for s in get_available_samples(main_dir)
                   if s != "All Samples"]
        if not samples:
            return [], None, set()
        taxid_to_samples = organisms_memo.get_per_sample_organisms_cached(
            main_dir, samples, dict(config))
        detections = [{"detected_taxid": t} for t in candidates]
        taxid_to_samples = augment_attribution_for_unresolved(
            main_dir, samples, detections, taxid_to_samples, dict(config))
        for detection in detections:
            found = samples_for_detection(detection, taxid_to_samples)
            if found:
                return found, None, set(taxid_to_samples)
    except Exception as exc:
        logger.debug("Pathogen report: samples for %s: %s", candidates, exc)
        return [], f"{type(exc).__name__}: {str(exc)[:160]}", set()
    return [], None, set()


def _card_rows(card: AlertCard) -> List[Dict[str, Any]]:
    return [{"sample": s.sample, "reads": s.reads,
             "is_negative_control": s.is_negative_control}
            for s in card.samples]


def _report_samples(rows: Sequence[Mapping[str, Any]]
                    ) -> Tuple[ReportSample, ...]:
    return tuple(
        ReportSample(name=str(row.get("sample", "")),
                     display_name=display_sample_name(
                         str(row.get("sample", ""))),
                     reads=int(row.get("reads", 0) or 0),
                     negative_control=bool(
                         row.get("is_negative_control", False)))
        for row in rows)


def _sample_texts(samples: Sequence[ReportSample]
                  ) -> Tuple[Optional[str], Optional[str], int]:
    """"Detected in" and "Across samples" as Dash words them, and the total."""
    total = sum(s.reads for s in samples)
    if not samples:
        return None, None, total
    parts = [f"{s.display_name} ({s.reads:,} reads)"
             for s in samples[:SAMPLES_NAMED]]
    overflow = len(samples) - SAMPLES_NAMED
    if overflow > 0:
        parts.append(f"+{overflow} more")
    plural = "s" if len(samples) != 1 else ""
    return (", ".join(parts),
            f"{total:,} reads in {len(samples)} sample{plural}", total)


def _result_taxids(opening: Opening, seen: Set[int]) -> Tuple[int, ...]:
    """The taxids the organism's results can stand under; ``seen`` are the
    report taxids of the samples."""
    return validation_taxids(
        counted=opening.reads_taxids[0] if opening.reads_taxids else None,
        db_taxid=getattr(opening.entry, "db_taxid", None),
        ncbi=opening.ncbi_taxid, taxids_are_ncbi=taxids_are_ncbi(),
        others=watched_nodes() | seen)


def _validation_badges(card: Optional[AlertCard],
                       rows: List[Dict[str, Any]], opening: Opening,
                       row: Mapping[str, Any], taxids: Tuple[int, ...],
                       lookup: Mapping[Any, Any], config: Mapping[str, Any]
                       ) -> Tuple[ValidationBadgeText, ...]:
    """The card's validation badge, or the one its card would show. ``row``
    is the organism's report row in the sample in view, which decides
    whether its card there offers Validate."""
    if card is not None:
        summary = card.validation
    else:
        summary = _validation(
            rows, taxids, lookup,
            validation_offered(
                validation_minimum(config), row.get("reads") or 0,
                rank=row.get("rank", ""), watched=opening.entry is not None))
    badge = validation_badge_text(summary)
    return (badge,) if badge else ()


# --------------------------------------------------------------------------- #
# The record
# --------------------------------------------------------------------------- #

def _enum_value(value: Any) -> Any:
    return value.value if hasattr(value, "value") else value


def _name_check(entry: Any) -> Optional[str]:
    if entry is None:
        return None
    if getattr(entry, "validated", False):
        date = getattr(entry, "validation_date", None)
        return f"{NAME_FOUND} ({str(date)[:10]})" if date else NAME_FOUND
    return NAME_NOT_LOOKED_UP


def _record_fields(*, ncbi_taxid: int, entry: Any, name: str,
                   common_name: Optional[str], annotation: str,
                   category: Optional[str], bsl: Any, level: Any,
                   action: Optional[str], notes: str) -> Dict[str, Any]:
    """The words of a pathogen record (a watched entry or a built-in one)."""
    level = _enum_value(level)
    info = threat_level_info(level)
    bsl = _enum_value(bsl)
    lineage = getattr(entry, "lineage", None)
    return dict(
        state="pathogen", ncbi_taxid=ncbi_taxid, shown_taxid=ncbi_taxid,
        name=name, common_name=common_name or "No common name",
        annotation=annotation or "", category=category or "Uncategorized",
        bsl=f"BSL-{bsl}" if bsl else "BSL Unknown",
        threat_level=level, threat_label=f"{info['alias']} THREAT LEVEL",
        threat_meaning=info["meaning"],
        taxid_validation_label=_name_check(entry),
        action=action, action_level=info["bootstrap"],
        notes=(notes or NO_NOTES,),
        references=reference_links(
            ncbi_taxid, ncbi_link=getattr(entry, "ncbi_link", None),
            gtdb_link=getattr(entry, "gtdb_link", None)),
        lineage_text=" > ".join(lineage) if lineage else None,
        gtdb_lineage_text=(None if lineage
                           else getattr(entry, "gtdb_taxonomy", None) or None),
    )


def _builtin_record(ncbi_taxid: Any) -> Any:
    """The built-in pathogen record of an NCBI taxid, or None."""
    if not is_real_ncbi_taxid(ncbi_taxid):
        return None
    return pathogen_database.get_pathogen_by_taxid(int(ncbi_taxid))


def _watched_fields(entry: Any, ncbi_taxid: int) -> Dict[str, Any]:
    """A watched entry's record. The entry decides the threat level, the
    biosafety level, the category, the recommended action and the notes,
    as its alert card does; the built-in record of its NCBI taxid fills
    only what the entry does not state, and names the organism as Dash
    does."""
    builtin = _builtin_record(ncbi_taxid)
    return _record_fields(
        ncbi_taxid=ncbi_taxid, entry=entry,
        name=builtin.name if builtin else entry.name,
        common_name=(builtin.common_name if builtin
                     else entry.common_name),
        annotation=(getattr(entry, "annotation", "")
                    or getattr(builtin, "annotation", "") or ""),
        category=(entry.category or getattr(builtin, "category", None)
                  or "Watchlist"),
        bsl=entry.bsl_level or getattr(builtin, "bsl", None),
        level=entry.threat_level,
        # The entry's action, as its alert card states it (a defaulted
        # action included): the dialog and the card say the same.
        action=(entry.action_required
                or getattr(builtin, "action_required", None)
                or "Follow laboratory protocols"),
        notes=entry.notes or getattr(builtin, "notes", "") or "")


def _builtin_fields(builtin: Any, taxid: int) -> Dict[str, Any]:
    """An unwatched report row that is a built-in pathogen's NCBI taxid."""
    return _record_fields(
        ncbi_taxid=taxid, entry=None, name=builtin.name,
        common_name=builtin.common_name,
        annotation=getattr(builtin, "annotation", "") or "",
        category=builtin.category, bsl=builtin.bsl,
        level=builtin.threat_level, action=builtin.action_required,
        notes=builtin.notes or "")


def _record(opening: Opening, row: Mapping[str, Any]) -> Dict[str, Any]:
    """The record of the opened organism: its watched entry's; else, on a
    database whose taxids are NCBI's, a built-in pathogen record of the
    row's taxid; else the row's own."""
    if opening.entry is not None:
        return _watched_fields(opening.entry, opening.ncbi_taxid)
    builtin = _builtin_record(opening.taxid) if taxids_are_ncbi() else None
    if builtin is not None:
        return _builtin_fields(builtin, opening.taxid)
    return _not_watched_fields(opening.taxid, opening.taxid, row)


def _not_watched_fields(taxid: int, ncbi_taxid: int,
                        row: Mapping[str, Any]) -> Dict[str, Any]:
    """The record of an organism on no watchlist and in no built-in record.

    Its NCBI Taxonomy link is shown only when the loaded database's profile
    says its taxids are NCBI's (``taxids_are_ncbi``). Recorded limit: a
    grafted node of a flextaxd database (an NCBI backbone, so the profile
    reads NCBI) is still linked to whatever NCBI record carries its number,
    because nothing the database index records tells a grafted node from a
    backbone one.
    """
    return dict(
        state="not_watched", ncbi_taxid=ncbi_taxid, shown_taxid=taxid,
        name=row.get("name") or f"TaxID: {taxid}",
        common_name=NOT_WATCHED_COMMON_NAME, annotation="",
        category=row.get("rank") or "Unknown", bsl="Unknown",
        threat_level=None, threat_label=NOT_WATCHED_BANNER, threat_meaning="",
        taxid_validation_label=None, action=NOT_WATCHED_ACTION,
        action_level="secondary", notes=(NOT_WATCHED_NOTE,),
        # A report taxid names an NCBI record only on a database whose
        # taxids are NCBI's; elsewhere it would open an unrelated organism.
        references=reference_links(
            ncbi_taxid if taxids_are_ncbi() else None),
        lineage_text=None, gtdb_lineage_text=None,
    )


def _measured_fields(row: Mapping[str, Any]) -> Dict[str, Any]:
    reads = row.get("reads")
    abundance = row.get("abundance")
    return dict(
        reads=reads, abundance=abundance,
        abundance_text="N/A" if abundance is None else f"{abundance:.1f}%",
        read_support=read_support_level(reads),
        read_support_label=compute_detection_confidence(reads),
    )


def _opened_identity(opening: Opening) -> Optional[EntryIdentity]:
    """The watchlist entry the report is of: the opening's entry, else the
    entry its alert card was built for (an entry the manager no longer
    holds); None for an organism on no watchlist."""
    if opening.entry is not None:
        return entry_identity(getattr(opening.entry, "taxid", None),
                              getattr(opening.entry, "db_taxid", None))
    if opening.card is not None:
        return opening.card.identity
    return None


def _tone(opening: Opening, panel: AlertPanel, reads: Optional[int],
          samples_total: int) -> str:
    """"alarm" for an entry among the hits that put the verdict in ACTION
    REQUIRED (``AlertPanel.action_required``: every such hit, the cap
    notwithstanding, decided over all samples, whichever sample the
    report is of); "warning" for any other watched detection (a hit above
    threshold at a tier that gives MONITORING, or reads in the sample or
    in any sample's breakdown); "neutral" for anything else (an entry
    with no reads, an organism on no watchlist, a built-in record of
    one)."""
    identity = _opened_identity(opening)
    if identity is None:
        return TONE_NEUTRAL
    if identity in panel.action_required:
        return TONE_ALARM
    if (identity in panel.above_threshold or (reads or 0) > 0
            or samples_total > 0):
        return TONE_WARNING
    return TONE_NEUTRAL


def _build_report(config: Mapping[str, Any], main_dir: str,
                  opening: Opening, sample: Optional[str],
                  generated_at: float, panel: AlertPanel,
                  entry_key: Optional[int] = None) -> PathogenReport:
    """The report of ``opening`` (may raise)."""
    row = _report_row(main_dir, sample, opening.reads_taxids)
    card = opening.card if opening.card_samples else None
    rows, unread, seen = _breakdown_rows(
        main_dir, config, opening.reads_taxids)
    if card is not None:
        rows, unread = _card_rows(card), None
    taxids = _result_taxids(opening, seen)
    lookup = _load_validation_lookup(main_dir)
    samples = _report_samples(rows)
    in_view = ([s.name for s in samples] if sample in (None, "", "All Samples")
               else [sample])
    detected_in, across, total = _sample_texts(samples)
    record = _record(opening, row)
    if unread is not None:
        # An empty sample list would otherwise read as "in no sample".
        notes = tuple(n for n in record["notes"] if n != NO_NOTES)
        record["notes"] = (*notes, SAMPLES_UNREAD_NOTE.format(reason=unread))
    return PathogenReport(
        taxid=None if entry_key is not None else opening.taxid,
        entry_key=entry_key, **record, **_measured_fields(row),
        tone=_tone(opening, panel, row.get("reads"), total),
        samples=samples, samples_total_reads=total,
        detected_in_text=detected_in, across_samples_text=across,
        validation=_validation_badges(card, rows, opening, row, taxids,
                                      lookup, config),
        result=result_of(taxids, in_view, lookup),
        generated_at=generated_at,
        generated_at_text=datetime.fromtimestamp(generated_at).strftime(
            GENERATED_AT_FORMAT),
        identity=_opened_identity(opening))


def _error_report(taxid: Optional[int], reason: str, generated_at: float,
                  entry_key: Optional[int] = None) -> PathogenReport:
    """The report of a build that raised: it names the organism and says
    why, as Dash's dialog does. Opened from a watched card (``entry_key``)
    it knows no taxid and names the watched entry."""
    if entry_key is not None:
        taxid, name = None, f"Watched entry {entry_key}"
    else:
        name = f"TaxID {taxid}"
    return PathogenReport(
        state="error", taxid=taxid, ncbi_taxid=taxid, shown_taxid=taxid,
        entry_key=entry_key, name=name, common_name="", annotation="",
        category="Unknown", bsl="Unknown", threat_level=None,
        threat_label=ERROR_BANNER, threat_meaning="", reads=None,
        abundance=None, abundance_text="N/A", read_support="none",
        read_support_label="Unknown", taxid_validation_label=None,
        action=ERROR_ACTION, action_level="secondary", tone=TONE_NEUTRAL,
        notes=(ERROR_NOTE.format(reason=reason),), references=(),
        samples=(), samples_total_reads=0, detected_in_text=None,
        across_samples_text=None, lineage_text=None, gtdb_lineage_text=None,
        validation=(), generated_at=generated_at,
        generated_at_text=datetime.fromtimestamp(generated_at).strftime(
            GENERATED_AT_FORMAT))


def error_report(taxid: Optional[int], reason: str, *,
                 entry_key: Optional[int] = None) -> PathogenReport:
    """The ``error`` report, generated now, for a caller's guard (a failure
    outside ``gather_pathogen_report``'s own); ``entry_key`` for a report
    opened from a watched card, whose number is not a taxid."""
    return _error_report(taxid, reason, time.time(), entry_key)


def not_shown_report(key: int, opened_from: OpenedFrom) -> PathogenReport:
    """The ``error`` report of a click whose number its control no longer
    shows (``gather_pathogen_report`` returned None): it states
    ``NOT_SHOWN``. From a watched card ``key`` is the entry key."""
    watched = opened_from == "watched"
    return error_report(None if watched else key,
                        NOT_SHOWN[opened_from].format(key=key),
                        entry_key=key if watched else None)


def _opening(config: Dict[str, Any], main_dir: str, taxid: int,
             sample: Optional[str], panel: AlertPanel,
             opened_from: OpenedFrom) -> Optional[Opening]:
    _ensure_watchlist_loaded(config, None)
    if opened_from == "alert":
        opening = open_from_alert(taxid, panel)
        if opening is None or opening.reads_taxids is not None:
            return opening
        # The gate is passed; the entry's counted row is the Organisms
        # view's decision for the selected sample.
        view = gather_organisms(config=config, sample=sample,
                                main_dir=main_dir)
        return with_counted_row(opening, panel, view)
    view = gather_organisms(config=config, sample=sample, main_dir=main_dir)
    if opened_from == "watched":
        return open_from_watched(taxid, panel, view)
    return open_from_organism(taxid, panel, view)


def gather_pathogen_report(*, config: Optional[Mapping[str, Any]],
                           main_dir: Optional[str], taxid: Any,
                           sample: Optional[str],
                           snapshot_alerts: Optional[AlertPanel],
                           opened_from: OpenedFrom
                           ) -> Optional[PathogenReport]:
    """The report of ``taxid`` in ``sample`` (None or "All Samples": the
    aggregate), read from ``main_dir`` as given.

    ``opened_from`` says which control opened it, because the controls
    hand over different numbers (``pathogen_report_opening``). From
    ``"alert"`` (an alert card's View Report) ``taxid`` is a card of
    ``snapshot_alerts`` (the hub's current panel) or a watched entry's,
    and the gate reads only the panel and the watchlist manager, no
    loader. From ``"watched"`` (a watched card's Details) ``taxid`` is the
    entry's key, ``WatchedRow.entry_key``. From ``"organism"`` (an
    organism row's card) it is a report row's taxid, or the taxid a
    watched card shows. Those two gates read the sample's Organisms view
    from the loaders' caches.

    Returns None when that control shows no card with ``taxid``; from an
    alert card while the panel holds an ``error`` (it could not be built)
    that is the ``error`` report naming the failure instead. Raises
    ValueError for an ``opened_from`` that is none of the three. Otherwise never
    raises: a gate or a build that fails is the ``error`` state with the
    reason in its notes. Holds no cache of its own.
    """
    if opened_from not in OPENED_FROM:
        raise ValueError(f"opened_from must be one of {OPENED_FROM}")
    config = dict(config or {})
    main_dir = main_dir or ""
    panel = (snapshot_alerts if snapshot_alerts is not None
             else EMPTY_ALERT_PANEL)
    taxid = _int(taxid)
    if taxid is None or taxid <= 0:
        return None
    generated_at = time.time()
    # A watched card's number is the manager's key, not a taxid.
    entry_key = taxid if opened_from == "watched" else None
    try:
        opening = _opening(config, main_dir, taxid, sample, panel,
                           opened_from)
        if opening is None and opened_from == "alert" and panel.error:
            # The panel the click is read against could not be built, so
            # "no card shows this number" would be false: the card may be
            # on screen from an earlier build. The report says why.
            return _error_report(taxid, panel.error, generated_at)
        if opening is None:
            return None
        return _build_report(config, main_dir, opening, sample,
                             generated_at, panel, entry_key)
    except Exception as exc:
        logger.exception("Pathogen report for %s %s failed",
                         "entry" if entry_key else "taxid", taxid)
        return _error_report(None if entry_key else taxid, str(exc),
                             generated_at, entry_key)
