"""Pathogen report view model.

What the Pathogen Report dialog states about one organism: its record (name,
threat level, biosafety level, recommended action, notes), the reads and
abundance in the selected sample, the read support those reads give, the
samples that carry it, its confirmatory validation, its name check and the
external references that point at its own record. The Dash dialog, the HTTP
API and the React dialog read the same ``PathogenReport``, so the three
cannot state different things about one organism. Every word is decided
here; integers are sent as numbers only.

The rules are those of ``handle_view_report`` (``app/tabs/dashboard_tab.py``)
and its builders in ``dashboard_helpers``: the record is resolved by
``_resolve_report_pathogen``; reads are ``cumul_reads`` of the first
candidate taxid in the selected sample's report; the samples are the
aggregate per-sample attribution, found through ``samples_for_detection``;
references follow ``build_reference_links`` (NCBI only for a real NCBI
taxid or a resolved link, GTDB only when resolved, the Federal Select Agent
Program always). Where the current alert panel has a card for the organism
the samples and the validation are the card's own, so the dialog and the
card cannot disagree.

Three differences from the Dash dialog are intended:

- The time is the moment the report was generated (``generated_at``). Dash
  labels the same moment "Reported", which reads as a detection time.
- Opened by a watched entry's database taxid (the Organisms page's watched
  cards carry it), the report is that entry's, as from its alert card. Dash
  kept the database taxid as the NCBI taxid when no taxid mapping was
  loaded, and so stated "Taxonomy ID 4005020" and linked NCBI Taxonomy to
  record 4005020 for *B. anthracis* on a flextaxd database. On a node two
  entries share, the report is that of the entry the alert card names;
  Dash opened the first entry with that database taxid.
- An organism on no watchlist links NCBI Taxonomy only when the loaded
  database's profile says its taxids are NCBI's. Dash linked every report
  taxid, so on a GTDB database the button opened an unrelated record. A
  grafted node of a flextaxd database (an NCBI backbone, so the profile
  says NCBI) is still linked: nothing the index records tells a grafted
  node from a backbone one.
"""
import logging
import time
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Dict, List, Mapping, Optional, Sequence, Set, Tuple

from nanometa_live.app.tabs.dashboard_helpers import (
    SELECT_AGENTS_URL,
    _load_validation_lookup,
    _report_taxid_candidates,
    _resolve_report_pathogen,
    augment_attribution_for_unresolved,
    compute_detection_confidence,
)
from nanometa_live.app.utils import organisms_memo
from nanometa_live.core.config.threat_levels import threat_level_info
from nanometa_live.core.taxonomy.pseudo_taxid import is_real_ncbi_taxid
from nanometa_live.core.utils import pathogen_database
from nanometa_live.core.utils.attribution import samples_for_detection
from nanometa_live.core.utils.classification_loaders import load_kraken_data
from nanometa_live.core.utils.read_support import read_support_level
from nanometa_live.core.utils.sample_labels import display_sample_name
from nanometa_live.core.watchlist.watchlist_manager import get_watchlist_manager
from nanometa_live.viewmodels.alerts import (
    EMPTY_ALERT_PANEL,
    AlertCard,
    AlertPanel,
    ValidationBadgeText,
    _validation,
    validation_badge_text,
)
from nanometa_live.viewmodels.organisms import (
    _ensure_watchlist_loaded,
    gather_organisms,
)

logger = logging.getLogger(__name__)

__all__ = ["PathogenReport", "ReferenceLink", "ReportSample",
           "SELECT_AGENTS_URL", "gather_pathogen_report", "reference_links"]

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
    asked for; ``ncbi_taxid`` the NCBI taxid the record and the references
    use; ``shown_taxid`` the one the dialog states as "Taxonomy ID".

    ``reads`` and ``abundance`` (Kraken2's ``%``) are of the selected
    sample, None when the sample's report has no row for the organism;
    ``samples`` is the per-sample attribution over all samples, in the order
    of their reads. ``read_support`` is the band of ``reads``, not a
    statistical interval. ``taxid_validation_label`` states the watchlist's
    name lookup in NCBI/GTDB (None when the organism is on no watchlist);
    ``validation`` holds the confirmatory BLAST/minimap2 badge, empty when
    validation never ran. ``generated_at`` is when this report was built.
    """
    state: str
    taxid: int
    ncbi_taxid: int
    shown_taxid: int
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


def _taxids_are_ncbi() -> bool:
    """Whether the loaded database's taxids are NCBI's
    (``DatabaseProfile.taxids_are_ncbi`` of the mapping collection, as the
    alert path reads it); False when that cannot be established."""
    return pathogen_database._database_taxids_are_ncbi()


# --------------------------------------------------------------------------- #
# Which taxids have a report
# --------------------------------------------------------------------------- #

def _int(value: Any) -> Optional[int]:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _watched_taxids() -> Set[int]:
    """Every taxid a watched entry answers to: its key, its NCBI taxid and
    its database taxid."""
    out: Set[int] = set()
    for key, entry in get_watchlist_manager().get_active_entries().items():
        for value in (key, getattr(entry, "taxid", None),
                      getattr(entry, "db_taxid", None)):
            value = _int(value)
            if value and value > 0:
                out.add(value)
    return out


def _card_taxids(panel: AlertPanel) -> Set[int]:
    return {t for card in panel.cards
            for t in (card.taxid, card.attribution_taxid) if t}


def _organisms_page_taxids(config: Mapping[str, Any], main_dir: str,
                           sample: Optional[str]) -> Set[int]:
    """The taxids the Organisms page of ``sample`` opens the dialog with:
    every row any of its filters can show and every watched card."""
    view = gather_organisms(config=config, sample=sample, main_dir=main_dir)
    return ({row.taxid for row in view.rows}
            | {row.taxid for row in view.watched if row.taxid})


def _is_offered(taxid: int, config: Mapping[str, Any], main_dir: str,
                sample: Optional[str], panel: AlertPanel) -> bool:
    """True when a Dash control opens the dialog for ``taxid``: a card of
    the panel, a watched entry, or a card of the sample's Organisms page.
    The page is read last, as only an unwatched organism needs it."""
    if taxid <= 0:
        return False
    if taxid in _card_taxids(panel):
        return True
    _ensure_watchlist_loaded(config, None)
    if taxid in _watched_taxids():
        return True
    return taxid in _organisms_page_taxids(config, main_dir, sample)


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
            return {
                "reads": int(row.get("cumul_reads", row.get("reads", 0)) or 0),
                "abundance": float(row.get("%", 0) or 0.0),
                "name": str(row.get("name", "")).strip(),
                "rank": str(row.get("rank", "")),
            }
    except Exception as exc:
        logger.debug("Pathogen report: reads for %s: %s", candidates, exc)
    return {}


def _breakdown_rows(main_dir: str, config: Mapping[str, Any],
                    candidates: Sequence[int]) -> List[Dict[str, Any]]:
    """Per-sample rows over all samples, with the second look the banner
    and the cards apply; [] on any failure (supplementary detail)."""
    from nanometa_live.core.utils.sample_detector import get_available_samples
    if not main_dir or not candidates:
        return []
    try:
        samples = [s for s in get_available_samples(main_dir)
                   if s != "All Samples"]
        if not samples:
            return []
        taxid_to_samples = organisms_memo.get_per_sample_organisms_cached(
            main_dir, samples, dict(config))
        detections = [{"detected_taxid": t} for t in candidates]
        taxid_to_samples = augment_attribution_for_unresolved(
            main_dir, samples, detections, taxid_to_samples, dict(config))
        for detection in detections:
            found = samples_for_detection(detection, taxid_to_samples)
            if found:
                return found
    except Exception as exc:
        logger.debug("Pathogen report: samples for %s: %s", candidates, exc)
    return []


def _card_rows(card: AlertCard) -> List[Dict[str, Any]]:
    return [{"sample": s.sample, "reads": s.reads,
             "is_negative_control": s.is_negative_control}
            for s in card.samples]


def _card_for(panel: AlertPanel, taxid: int) -> Optional[AlertCard]:
    """The panel's card for ``taxid``: by the card's taxid (the entry's),
    else by the report taxid its samples were found under.

    The second is how the Organisms page's watched card, which carries the
    database taxid, finds its alert card; on a node two entries share it is
    the entry the matcher chose (the other is the card's ``ambiguous_with``),
    where the first entry with that database taxid would be arbitrary."""
    for card in panel.cards:
        if card.taxid == taxid:
            return card
    for card in panel.cards:
        if card.attribution_taxid == taxid:
            return card
    return None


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


def _validation_badges(card: Optional[AlertCard],
                       rows: List[Dict[str, Any]], ncbi_taxid: int,
                       main_dir: str) -> Tuple[ValidationBadgeText, ...]:
    """The card's validation badge, or the one its card would show."""
    if card is not None:
        summary = card.validation
    else:
        summary = _validation(rows, ncbi_taxid,
                              _load_validation_lookup(main_dir))
    badge = validation_badge_text(summary)
    return (badge,) if badge else ()


# --------------------------------------------------------------------------- #
# The record
# --------------------------------------------------------------------------- #

def _resolve(taxid: int):
    """``_resolve_report_pathogen`` for ``taxid``, and the taxid the reads
    are looked up by first.

    A watched entry's database taxid is resolved as the entry's own taxid,
    so the report is the one its alert card opens."""
    pathogen, ncbi_taxid, entry = _resolve_report_pathogen(taxid)
    entry_taxid = _int(getattr(entry, "taxid", None))
    if (entry is not None and entry_taxid and entry_taxid != ncbi_taxid
            and _int(getattr(entry, "db_taxid", None)) == taxid):
        return (*_resolve_report_pathogen(entry_taxid), entry_taxid)
    return pathogen, ncbi_taxid, entry, taxid


def _enum_value(value: Any) -> Any:
    return value.value if hasattr(value, "value") else value


def _name_check(entry: Any) -> Optional[str]:
    if entry is None:
        return None
    if getattr(entry, "validated", False):
        date = getattr(entry, "validation_date", None)
        return f"{NAME_FOUND} ({str(date)[:10]})" if date else NAME_FOUND
    return NAME_NOT_LOOKED_UP


def _pathogen_fields(pathogen: Any, ncbi_taxid: int,
                     entry: Any) -> Dict[str, Any]:
    level = _enum_value(pathogen.threat_level)
    info = threat_level_info(level)
    bsl = _enum_value(pathogen.bsl)
    lineage = getattr(entry, "lineage", None)
    return dict(
        state="pathogen", ncbi_taxid=ncbi_taxid, shown_taxid=ncbi_taxid,
        name=pathogen.name,
        common_name=pathogen.common_name or "No common name",
        annotation=(getattr(entry, "annotation", "")
                    or getattr(pathogen, "annotation", "") or ""),
        category=pathogen.category or "Uncategorized",
        bsl=f"BSL-{bsl}" if bsl else "BSL Unknown",
        threat_level=level, threat_label=f"{info['alias']} THREAT LEVEL",
        threat_meaning=info["meaning"],
        taxid_validation_label=_name_check(entry),
        action=pathogen.action_required, action_level=info["bootstrap"],
        notes=(pathogen.notes or NO_NOTES,),
        references=reference_links(
            ncbi_taxid, ncbi_link=getattr(entry, "ncbi_link", None),
            gtdb_link=getattr(entry, "gtdb_link", None)),
        lineage_text=" > ".join(lineage) if lineage else None,
        gtdb_lineage_text=(None if lineage
                           else getattr(entry, "gtdb_taxonomy", None) or None),
    )


def _not_watched_fields(taxid: int, ncbi_taxid: int,
                        row: Mapping[str, Any]) -> Dict[str, Any]:
    """The record of an organism on no watchlist and in no built-in record.

    Its NCBI Taxonomy link is shown only when the loaded database's profile
    says its taxids are NCBI's (``_taxids_are_ncbi``). Recorded limit: a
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
            ncbi_taxid if _taxids_are_ncbi() else None),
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


def _build_report(config: Mapping[str, Any], main_dir: str, taxid: int,
                  sample: Optional[str], panel: AlertPanel,
                  generated_at: float) -> PathogenReport:
    """The report of ``taxid`` (may raise)."""
    card = _card_for(panel, taxid)
    pathogen, ncbi_taxid, entry, lookup_taxid = _resolve(
        card.taxid if card is not None and card.taxid else taxid)
    candidates = _report_taxid_candidates(lookup_taxid, entry)
    row = _report_row(main_dir, sample, candidates)
    if card is None:
        card = _card_for(panel, ncbi_taxid)
    rows = (_card_rows(card) if card is not None
            else _breakdown_rows(main_dir, config, candidates))
    samples = _report_samples(rows)
    detected_in, across, total = _sample_texts(samples)
    record = (_pathogen_fields(pathogen, ncbi_taxid, entry) if pathogen
              else _not_watched_fields(taxid, ncbi_taxid, row))
    return PathogenReport(
        taxid=taxid, **record, **_measured_fields(row),
        samples=samples, samples_total_reads=total,
        detected_in_text=detected_in, across_samples_text=across,
        validation=_validation_badges(card, rows, ncbi_taxid, main_dir),
        generated_at=generated_at,
        generated_at_text=datetime.fromtimestamp(generated_at).strftime(
            GENERATED_AT_FORMAT))


def _error_report(taxid: int, reason: str,
                  generated_at: float) -> PathogenReport:
    """The report of a build that raised: it names the organism and says
    why, as Dash's dialog does."""
    return PathogenReport(
        state="error", taxid=taxid, ncbi_taxid=taxid, shown_taxid=taxid,
        name=f"TaxID {taxid}", common_name="", annotation="",
        category="Unknown", bsl="Unknown", threat_level=None,
        threat_label=ERROR_BANNER, threat_meaning="", reads=None,
        abundance=None, abundance_text="N/A", read_support="none",
        read_support_label="Unknown", taxid_validation_label=None,
        action=ERROR_ACTION, action_level="secondary",
        notes=(ERROR_NOTE.format(reason=reason),), references=(),
        samples=(), samples_total_reads=0, detected_in_text=None,
        across_samples_text=None, lineage_text=None, gtdb_lineage_text=None,
        validation=(), generated_at=generated_at,
        generated_at_text=datetime.fromtimestamp(generated_at).strftime(
            GENERATED_AT_FORMAT))


def gather_pathogen_report(*, config: Optional[Mapping[str, Any]],
                           main_dir: Optional[str], taxid: Any,
                           sample: Optional[str],
                           snapshot_alerts: Optional[AlertPanel]
                           ) -> Optional[PathogenReport]:
    """The report of ``taxid`` in ``sample`` (None or "All Samples": the
    aggregate), read from ``main_dir`` as given.

    Returns None when no control of the dashboard opens the dialog for
    ``taxid``: it is neither a card of ``snapshot_alerts`` (the hub's
    current panel), nor a watched entry's taxid, nor a card of the
    sample's Organisms page. Otherwise never raises: a build that fails is
    the ``error`` state with the reason in its notes. Holds no cache of its
    own; the loaders' caches serve a repeat.
    """
    config = dict(config or {})
    main_dir = main_dir or ""
    panel = (snapshot_alerts if snapshot_alerts is not None
             else EMPTY_ALERT_PANEL)
    taxid = _int(taxid)
    if taxid is None or not _is_offered(taxid, config, main_dir, sample,
                                        panel):
        return None
    generated_at = time.time()
    try:
        return _build_report(config, main_dir, taxid, sample, panel,
                             generated_at)
    except Exception as exc:
        logger.exception("Pathogen report for taxid %s failed", taxid)
        return _error_report(taxid, str(exc), generated_at)
