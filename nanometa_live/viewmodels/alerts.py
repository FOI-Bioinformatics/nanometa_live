"""Alert panel view model.

The cards of the pathogen alert panel, built as data from the watchlist hits
above threshold. The Dash panel renders its components from an
``AlertPanel`` (``dashboard_helpers.render_alert_panel``) and the HTTP API
serialises the same object, so the two cannot state different things about
one run.

Import note: ``dashboard_helpers`` imports this module, so the names this
module needs from it are imported inside the functions that use them. A
module-level import would make the two modules import each other while the
first is only partly initialised.
"""
import logging
from dataclasses import dataclass, field, replace
from typing import (
    TYPE_CHECKING, Any, Dict, FrozenSet, List, Literal, Mapping,
    NamedTuple, Optional, Sequence, Set, Tuple,
)

from nanometa_live.app.utils import organisms_memo
from nanometa_live.core.config.threat_levels import THREAT_LEVELS
from nanometa_live.core.taxonomy import database_profile
from nanometa_live.core.taxonomy.validation_taxids import (
    entry_nodes, validation_taxids)
from nanometa_live.core.utils.attribution import samples_for_detection
from nanometa_live.core.watchlist.watchlist_manager import get_watchlist_manager
from nanometa_live.core.workflow.on_demand_helpers import (
    validation_minimum, validation_offered)

if TYPE_CHECKING:
    from nanometa_live.viewmodels.verdict import VerdictResult

logger = logging.getLogger(__name__)

Tier = Literal["critical", "high", "watched"]


@dataclass(frozen=True)
class AlertSample:
    """One sample that carries a hit, as the attribution build counted it."""
    sample: str
    reads: int
    abundance: float
    is_negative_control: bool


#: A watchlist entry's identity: (NCBI taxid, db_taxid), the pair the
#: manager stores entries under and its alert dedup keys on.
EntryIdentity = Tuple[Optional[int], Optional[int]]


@dataclass(frozen=True)
class AlertCard:
    """One alert card.

    ``samples`` are in the order the attribution build sorted them (reads,
    descending). ``attribution_taxid`` is the key the per-sample list is
    fetched by; it is None when the card has no samples or when an earlier
    card already uses the same key (two watchlist entries on one database
    node). ``validation`` is the cross-sample summary of
    ``_summarise_validation_for_taxid``, a "pending" summary when
    validation ran for other taxids only, or None when validation never ran.
    """
    tier: Tier
    name: str
    common_name: str
    taxid: Optional[int]
    reads: int
    abundance_pct: float
    confidence: Optional[str]
    recommendation: Optional[str]
    samples: Tuple[AlertSample, ...]
    attribution_taxid: Optional[int]
    validation: Optional[Dict[str, Any]]
    ambiguous_with: Tuple[str, ...]
    #: The watchlist entry the hit is of, as ``entry_identity`` keys it.
    identity: EntryIdentity = (None, None)
    #: The number the card's View Report carries, and the only field that
    #: click is matched against (``card_by_report_key``):
    #: its report taxid (``detected_taxid``), else its taxid, whichever no
    #: other shown card lists (``_with_report_keys``); unique across the
    #: panel and independent of the cards' order. None, and no control,
    #: when another card lists both.
    report_key: Optional[int] = None
    #: What the card states beside its reads when the row counted is not the
    #: whole of what contains it: "within Francisella tularensis: 1,200
    #: reads" for a watched subspecies whose species row holds more, or
    #: "counted at Francisella tularensis" where the entry's own row is
    #: below its threshold and the containing row raised the alert (owner
    #: question 2 of plan 4g). None when the row counted is the entry's own
    #: and nothing contains it.
    counted_note: Optional[str] = None


@dataclass(frozen=True)
class ActionHit:
    """One hit that puts the verdict in ACTION REQUIRED, shown on a card or
    hidden by the cap: what an acknowledgement is made of
    (``viewmodels/acknowledgements.py``)."""
    name: str
    identity: EntryIdentity
    threat_level: str
    reads: int


class SampleAlert(NamedTuple):
    """One hit in one sample. ``above_threshold``: this sample alone
    reaches the entry's alert threshold."""
    name: str
    tier: Tier
    reads: int
    above_threshold: bool


@dataclass(frozen=True)
class AlertPanel:
    """The cards shown and the counts of every hit, shown or not.

    At most ``ALERT_PANEL_CARD_CAP`` cards, in the threat order the hits
    arrived in. The counts cover every hit, and ``overflow_count`` with
    ``overflow_names`` (the first three hidden names) states what the cap
    hid. ``error`` is set when the panel could not be built in full.

    ``action_required`` holds the entry identities of every hit that puts
    the verdict in ACTION REQUIRED (``_classify_dangerous``'s critical and
    high hits, the split ``select_verdict`` makes), ``above_threshold`` those
    of every hit; both cover the hits the cap hides. The Pathogen Report's
    tone reads them (``viewmodels/pathogen_report.py``); the API's panel
    does not carry them. ``action_hits`` holds one ``ActionHit`` per identity
    in ``action_required``, in threat order. ``by_sample`` holds each
    sample's hits, most reads first, for every hit, shown or hidden
    (``viewmodels/sample_alerts.py``); the API's panel does not carry it.
    """
    cards: Tuple[AlertCard, ...]
    critical_count: int
    high_count: int
    watched_count: int
    overflow_count: int
    overflow_names: Tuple[str, ...]
    error: Optional[str] = None
    action_required: FrozenSet[EntryIdentity] = frozenset()
    above_threshold: FrozenSet[EntryIdentity] = frozenset()
    action_hits: Tuple[ActionHit, ...] = ()
    by_sample: Mapping[str, Tuple[SampleAlert, ...]] = field(
        default_factory=dict)

    @property
    def total(self) -> int:
        return self.critical_count + self.high_count + self.watched_count


@dataclass(frozen=True)
class ValidationBadgeText:
    """What a card's validation badge says: its label and its detail line."""
    label: str
    detail: str


# Validation status -> (badge label, first detail line). "validated" is the
# alias ValidationStatus.status_display produces for "confirmed".
_VALIDATION_BADGE_WORDS: Dict[str, Tuple[str, str]] = {
    "confirmed": ("Validated",
                  "Sequences confirmed by reference-genome comparison"),
    "validated": ("Validated",
                  "Sequences confirmed by reference-genome comparison"),
    "partial": ("Partial", "Some samples confirmed; review per-sample detail"),
    "uncertain": ("Partial",
                  "Mixed validation outcome; review per-sample detail"),
    "low": ("Not validated", "Below validation threshold; treat with caution"),
    "failed": ("Validation failed",
               "Validation pipeline error; check pipeline logs"),
    "pending": ("Pending", (
        "Validation has run for other detections in this run, but this one "
        "has not been confirmed yet.")),
}
#: Added to "pending" where the organism's card has the control.
_VALIDATE_ADVICE = " Click Validate on the Organisms tab to add it."

#: Statuses whose label may name the average identity.
_IDENTITY_STATUSES = ("confirmed", "validated", "partial", "uncertain")


def validation_badge_text(validation: Optional[Mapping[str, Any]], *,
                          show_identity: bool = True
                          ) -> Optional[ValidationBadgeText]:
    """The words of a card's validation badge, or None when it has none.

    ``validation`` is a summary from ``_summarise_validation_for_taxid`` (or
    the "pending" summary of ``_validation``). None, an empty summary and a
    status without a badge ("no_data", anything unknown) give None. The
    label names the identity for a confirmed or partial result when
    ``show_identity`` is set and an identity was measured, and the number of
    samples that reached the status shown when not all did. A pending
    organism's reader is sent to the Validate control only where
    ``can_validate`` says it is offered for the organism. The detail line
    joins the status's explanation, the count of samples with validation
    results and the method with " . ".
    """
    if not validation:
        return None
    status = validation.get("status", "no_data")
    words = _VALIDATION_BADGE_WORDS.get(status)
    if words is None:
        return None
    label, explanation = words
    if status == "pending" and validation.get("can_validate"):
        explanation += _VALIDATE_ADVICE
    if show_identity and status in _IDENTITY_STATUSES:
        identity = validation.get("identity") or 0.0
        if identity > 0:
            # Named: "Validated 97%" read as 97% of reads validated.
            label = f"{label} \u00b7 {identity:.0f}% identity"
    n_best, n_samples = validation.get("n_best"), validation.get("n_samples")
    if n_best and n_samples and n_best < n_samples:
        label = f"{label} (in {n_best} of {n_samples} samples)"

    n_validated = validation.get("n_validated", 0)
    n_samples = validation.get("n_samples", 0)
    method = validation.get("method", "")
    lines = [explanation]
    if n_samples > 0:
        if n_validated == n_samples:
            lines.append(
                f"{n_validated}/{n_samples} samples have validation results")
        else:
            lines.append(f"{n_validated} of {n_samples} samples have "
                         f"validation results")
    if method:
        lines.append(f"Method: {method}")
    return ValidationBadgeText(label=label,
                               detail=" . ".join(s for s in lines if s))


def entry_identity(taxid: Any, db_taxid: Any) -> EntryIdentity:
    """The identity of the entry with this NCBI taxid and database taxid
    (either None when it is not a number), as a hit dict or an entry
    carries them."""
    def number(value: Any) -> Optional[int]:
        try:
            return int(value)
        except (TypeError, ValueError):
            return None
    return number(taxid), number(db_taxid)


def _hit_identity(detection: Mapping[str, Any]) -> EntryIdentity:
    return entry_identity(detection.get("taxid"), detection.get("db_taxid"))


def raised_alerts(dangerous: Sequence[Mapping[str, Any]]) -> AlertPanel:
    """The entries behind the verdict's hits, as a panel without cards:
    ``action_required``, ``above_threshold`` and ``action_hits``. From the
    hit dicts alone, so nothing is read."""
    from nanometa_live.app.tabs.dashboard_helpers import _classify_dangerous
    hits = list(dangerous)
    critical, high_risk = _classify_dangerous(hits)
    return replace(
        EMPTY_ALERT_PANEL,
        action_required=frozenset(_hit_identity(d)
                                  for d in critical + high_risk),
        above_threshold=frozenset(_hit_identity(d) for d in hits),
        action_hits=_action_hits(critical + high_risk))


def _action_hits(detections: Sequence[Mapping[str, Any]]
                 ) -> Tuple[ActionHit, ...]:
    """The ACTION REQUIRED hits, the first one of each identity, in the order
    given."""
    hits: Dict[EntryIdentity, ActionHit] = {}
    for detection in detections:
        identity = _hit_identity(detection)
        hits.setdefault(identity, ActionHit(
            name=detection.get("name") or "Unknown organism",
            identity=identity,
            threat_level=str(detection.get("threat_level") or ""),
            reads=_int_or_none(detection.get("reads")) or 0))
    return tuple(hits.values())


EMPTY_ALERT_PANEL = AlertPanel(
    cards=(), critical_count=0, high_count=0, watched_count=0,
    overflow_count=0, overflow_names=())

#: Hidden organisms named in the overflow sentence.
OVERFLOW_NAMES_SHOWN = 3


def overflow_sentence(count: int, names: Sequence[str]) -> str:
    """What a capped list says of the watched organisms it hides: their
    count and the first ``OVERFLOW_NAMES_SHOWN`` names. The alert panel's
    overflow row and the general alerts' pathogen group both state it."""
    return (f"...and {count} more watched organisms above threshold "
            f"({', '.join(names)}, ...). The exported report lists every "
            f"detection.")


def _tier(detection: Mapping[str, Any]) -> Tier:
    level = detection.get("threat_level", "moderate")
    if level == "critical":
        return "critical"
    if level in ("high", "high_risk"):
        return "high"
    return "watched"


def _alert_samples(rows: List[Dict[str, Any]]) -> Tuple[AlertSample, ...]:
    return tuple(
        AlertSample(
            sample=str(row.get("sample", "")),
            reads=int(row.get("reads", 0) or 0),
            abundance=float(row.get("abundance", 0.0) or 0.0),
            is_negative_control=bool(row.get("is_negative_control", False)),
        )
        for row in rows
    )


def _hits_by_sample(detections: Sequence[Mapping[str, Any]],
                    taxid_to_samples: Mapping[int, List[Dict[str, Any]]]
                    ) -> Dict[str, Tuple[SampleAlert, ...]]:
    """Every hit by the samples that carry it, most reads first, a hit
    that reaches its threshold in the sample before one that does not."""
    found: Dict[str, List[SampleAlert]] = {}
    for detection in detections:
        name = detection.get("name") or "Unknown organism"
        tier = _tier(detection)
        try:
            threshold = int(detection.get("threshold") or 0)
        except (TypeError, ValueError):
            threshold = 0
        for row in samples_for_detection(detection, taxid_to_samples):
            reads = int(row.get("reads", 0) or 0)
            if row.get("sample") and reads > 0:
                found.setdefault(str(row["sample"]), []).append(
                    SampleAlert(name, tier, reads, reads >= threshold))
    return {sample: tuple(sorted(
        alerts, key=lambda a: (not a.above_threshold, -a.reads)))
        for sample, alerts in found.items()}


def _attribution_key(detection: Mapping[str, Any],
                     taxid_to_samples: Mapping[int, Any]) -> Optional[int]:
    """The key the card's samples were found under.

    The same lookup order ``samples_for_detection`` uses, so the on-open
    popover reads the exact list the card's chips summarise.
    """
    detected = detection.get("detected_taxid")
    key = (detected if detected is not None and detected in taxid_to_samples
           else detection.get("taxid"))
    try:
        return int(key)
    except (TypeError, ValueError):
        return None


def _validation(rows: List[Dict[str, Any]], taxids: Sequence[int],
                lookup: Mapping[Any, Any],
                can_validate: Optional[bool] = None
                ) -> Optional[Dict[str, Any]]:
    """The card's validation summary; "pending" when validation ran elsewhere.

    ``taxids`` are the ones the organism's result can stand under
    (``validation_taxids``). A hit with no validation entry while validation
    has run for other taxids is shown as pending, so the operator sees the
    gap rather than nothing; ``can_validate``, when known, says whether its
    card offers Validate.
    """
    from nanometa_live.app.tabs.dashboard_helpers import (
        _summarise_validation_for_taxid,
    )
    summary = _summarise_validation_for_taxid(rows, taxids, lookup)
    if summary is None and lookup:
        summary = {
            "status": "pending",
            "identity": 0.0,
            "method": "",
            "n_validated": 0,
            "n_samples": len(rows),
        }
        if can_validate is not None:
            summary["can_validate"] = can_validate
    return summary


def watched_nodes() -> FrozenSet[int]:
    """The active watched entries' own nodes in the loaded database."""
    return entry_nodes(get_watchlist_manager().get_active_entries().values())


def _int_or_none(value: Any) -> Optional[int]:
    try:
        return int(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def _key_candidates(card: AlertCard,
                    detection: Mapping[str, Any]) -> Tuple[int, ...]:
    """A card's own stable numbers, in order: its report taxid
    (``detected_taxid``), then its taxid."""
    out = []
    for value in (detection.get("detected_taxid"), card.taxid):
        number = _int_or_none(value)
        if number is not None and number > 0 and number not in out:
            out.append(number)
    return tuple(out)


def _with_report_keys(cards: List[AlertCard],
                      detections: Sequence[Mapping[str, Any]]
                      ) -> List[AlertCard]:
    """Each card with its ``report_key``: its first candidate
    (``_key_candidates``) that no other shown card lists among its own,
    else None (the card then offers no report control). The key depends on
    the card's own numbers and the set of shown cards, not on their order,
    so a re-sort as reads grow never moves a number to another card; and a
    number is never matched against a second field, so a GTDB node equal
    to another card's NCBI taxid names neither card."""
    candidates = [_key_candidates(c, d) for c, d in zip(cards, detections)]
    out = []
    for i, card in enumerate(cards):
        others = {n for j, own in enumerate(candidates) if j != i
                  for n in own}
        key = next((n for n in candidates[i] if n not in others), None)
        out.append(replace(card, report_key=key))
    return out


def card_by_report_key(panel: "AlertPanel", key: Any) -> Optional[AlertCard]:
    """The shown card a control's number names: the card whose
    ``report_key`` it is, else None. No other field is compared."""
    key = _int_or_none(key)
    if key is None:
        return None
    return next((c for c in panel.cards if c.report_key == key), None)


#: Beside a card's reads: the row that contains the one counted.
WITHIN_ROW = "within {name}: {reads:,} reads"
#: Beside a card's reads: the row counted is not the entry's own.
COUNTED_AT = "counted at {name}"


def counted_note(detection: Mapping[str, Any]) -> Optional[str]:
    """What the card states beside its reads about the row counted.

    One entry keeps one report row, its own where it has one (owner question
    2 of plan 4g). Two cases are worth stating: a containing row holds more
    reads than the row counted, and the row counted is not the entry's own at
    all, which happens where the entry's own row is below its threshold while
    the containing row raised the alert. Decided here, for both interfaces.
    """
    within = str(detection.get("within_name") or "").strip()
    if within:
        return WITHIN_ROW.format(name=within,
                                 reads=int(detection.get("within_reads") or 0))
    counted = str(detection.get("detected_name") or "").strip()
    name = str(detection.get("name") or "").strip()
    if counted and name and counted != name:
        return COUNTED_AT.format(name=counted)
    return None


def _card(detection: Mapping[str, Any], rows: List[Dict[str, Any]],
          attribution_taxid: Optional[int],
          validation: Optional[Dict[str, Any]]) -> AlertCard:
    from nanometa_live.app.tabs.dashboard_helpers import _card_confidence
    tier = _tier(detection)
    reads = int(detection.get("reads", 0) or 0)
    recommendation = None
    if tier != "watched":
        # The card shows the threat level's own action when the entry
        # names none; carrying that text lets every client show it as is.
        recommendation = (
            detection.get("action_required", "Follow biosafety protocols")
            or THREAT_LEVELS[tier]["action"])
    return AlertCard(
        tier=tier,
        name=detection.get("name") or "Unknown organism",
        common_name=detection.get("common_name") or "",
        taxid=detection.get("taxid"),
        reads=reads,
        abundance_pct=float(detection.get("abundance", 0.0) or 0.0),
        # Read support for the two tiers whose cards state it; the watched
        # card shows none.
        confidence=(_card_confidence(reads)
                    if tier in ("critical", "high") else None),
        recommendation=recommendation,
        samples=_alert_samples(rows),
        attribution_taxid=attribution_taxid,
        validation=validation,
        ambiguous_with=tuple(
            str(a) for a in (detection.get("ambiguous_with") or ()) if a),
        identity=_hit_identity(detection),
        counted_note=counted_note(detection),
    )


def build_alert_panel(dangerous: Sequence[Mapping[str, Any]],
                      taxid_to_samples: Mapping[int, List[Dict[str, Any]]],
                      main_dir: Optional[str],
                      config: Optional[Mapping[str, Any]] = None
                      ) -> AlertPanel:
    """Build the alert panel from the hits above threshold.

    ``dangerous`` arrives threat-sorted and keeps its order, so the display
    cap can never hide the worst hits. Every hit is counted; cards are built
    for the first ``ALERT_PANEL_CARD_CAP`` only (129 hits with per-sample
    popovers were 17.8k to 55k Dash components per tick, round-2 audit,
    2026-08-22). ``main_dir`` locates ``validation_results.json`` for the
    validation summaries; ``config`` decides whether a pending card sends
    its reader to the Validate control (None: not known, and it does not).
    No argument is modified.
    """
    from nanometa_live.app.tabs.dashboard_helpers import (
        ALERT_PANEL_CARD_CAP,
        _classify_dangerous,
        _load_validation_lookup,
    )
    if not dangerous:
        return EMPTY_ALERT_PANEL
    critical, high_risk = _classify_dangerous(list(dangerous))
    taxid_to_samples = taxid_to_samples or {}
    counts = {"critical": 0, "high": 0, "watched": 0}
    for detection in dangerous:
        counts[_tier(detection)] += 1

    shown = dangerous[:ALERT_PANEL_CARD_CAP]
    hidden = dangerous[ALERT_PANEL_CARD_CAP:]
    validation_lookup = _load_validation_lookup(main_dir or "")
    taxids_are_ncbi = database_profile.loaded_database_taxids_are_ncbi()
    others = watched_nodes() | taxid_to_samples.keys()
    minimum = validation_minimum(config)
    # One attribution key per card: two entries can share a database node
    # (GTDB folds B. mallei into pseudomallei), and a duplicate key would
    # give two Dash popovers one id.
    used_keys: Set[int] = set()
    cards = []
    for detection in shown:
        rows = samples_for_detection(detection, taxid_to_samples)
        attribution_taxid = None
        if rows:
            key = _attribution_key(detection, taxid_to_samples)
            if key is not None and key not in used_keys:
                used_keys.add(key)
                attribution_taxid = key
        can_validate = None if config is None else validation_offered(
            minimum, int(detection.get("reads", 0) or 0), rank="S",
            watched=True)
        validation = _validation(rows, validation_taxids(
            counted=detection.get("detected_taxid"),
            db_taxid=detection.get("db_taxid"),
            ncbi=detection.get("taxid"), taxids_are_ncbi=taxids_are_ncbi,
            others=others), validation_lookup, can_validate)
        cards.append(_card(detection, rows, attribution_taxid, validation))
    cards = _with_report_keys(cards, shown)

    return AlertPanel(
        cards=tuple(cards),
        critical_count=counts["critical"],
        high_count=counts["high"],
        watched_count=counts["watched"],
        overflow_count=len(hidden),
        overflow_names=tuple(d.get("name") or "?"
                             for d in hidden[:OVERFLOW_NAMES_SHOWN]),
        action_required=frozenset(_hit_identity(d)
                                  for d in critical + high_risk),
        above_threshold=frozenset(_hit_identity(d) for d in dangerous),
        action_hits=_action_hits(critical + high_risk),
        by_sample=_hits_by_sample(dangerous, taxid_to_samples),
    )


def attribution_failure_text(exc: BaseException) -> str:
    """The panel's ``error`` when the per-sample attribution raised: the
    cards are built without samples."""
    return (f"Sample attribution unavailable: "
            f"{type(exc).__name__}: {str(exc)[:160]}")


def build_failure_text(exc: BaseException) -> str:
    """The panel's ``error`` when the card build raised
    (``failed_alert_panel``)."""
    return (f"Alert panel could not be built: "
            f"{type(exc).__name__}: {str(exc)[:160]}")


def failed_alert_panel(dangerous: Sequence[Mapping[str, Any]],
                       error: str) -> AlertPanel:
    """The panel of a build that failed: no cards, ``error``, and the entry
    identities of the verdict's hits (``action_required``,
    ``above_threshold``), which the Pathogen Report's tone reads, with the
    ``action_hits`` an acknowledgement names.

    Without the identities the dialog of an entry the verdict calls ACTION
    REQUIRED read amber or grey while the panel could not be built. They
    come from ``_classify_dangerous`` on the hit dicts alone, so they hold
    whenever the verdict's hits are known; if even that fails the panel
    carries the error only.
    """
    try:
        return replace(raised_alerts(dangerous), error=error)
    except Exception:  # noqa: BLE001 - the error is what the panel says
        logger.debug("Alert panel identities unavailable", exc_info=True)
        return replace(EMPTY_ALERT_PANEL, error=error)


def _attribution_for_hits(main_dir: str,
                          available_samples: Optional[List[str]],
                          config: Optional[Mapping[str, Any]],
                          hits: List[Dict[str, Any]]
                          ) -> Dict[int, List[Dict[str, Any]]]:
    """Per-sample rows for the hits, with the banner's second look applied.

    ``hits`` are the hits above and below threshold, as the Dash panel's
    attribution takes them: rows the second look adds for a sub-threshold
    hit can be the first rows an above-threshold card finds.
    """
    from nanometa_live.app.tabs.dashboard_helpers import (
        augment_attribution_for_unresolved,
    )
    from nanometa_live.viewmodels.verdict import resolve_samples
    samples = resolve_samples(main_dir, available_samples or []) or []
    taxid_to_samples = organisms_memo.get_per_sample_organisms_cached(
        main_dir, samples, config)
    return augment_attribution_for_unresolved(
        main_dir, samples, hits, taxid_to_samples, config)


def gather_alert_panel(result: "VerdictResult",
                       config: Optional[Mapping[str, Any]],
                       available_samples: Optional[List[str]] = None,
                       *, error_log_level: int = logging.WARNING
                       ) -> AlertPanel:
    """The alert panel for the hits the verdict decided on.

    Cards come from ``result.dangerous``; the per-sample attribution looks
    at ``result.subthreshold`` too, as the Dash panel's does, so a card
    shows the same sample rows on both. Never loads the aggregate report
    again. With no hit it returns ``EMPTY_ALERT_PANEL`` without touching the
    disk. Never raises: when the per-sample attribution fails the cards are
    built without samples, and when the build itself fails the panel has
    no cards but keeps the hits' identity sets (``failed_alert_panel``);
    either way ``error`` says why and one message is logged at
    ``error_log_level``. The state hub passes DEBUG and logs the error
    itself once per distinct message, because it builds the panel again on
    every tick while the error lasts.
    """
    dangerous = list(result.dangerous)
    if not dangerous:
        return EMPTY_ALERT_PANEL
    main_dir = result.main_dir
    error = None
    try:
        taxid_to_samples = _attribution_for_hits(
            main_dir, available_samples, config,
            dangerous + list(result.subthreshold))
    except Exception as exc:
        error = attribution_failure_text(exc)
        logger.log(error_log_level, "Alert panel: %s", error)
        logger.debug("Alert panel attribution failed", exc_info=True)
        taxid_to_samples = {}
    try:
        panel = build_alert_panel(dangerous, taxid_to_samples, main_dir,
                                  config or {})
    except Exception as exc:
        error = build_failure_text(exc)
        logger.log(error_log_level, "Alert panel: %s", error)
        logger.debug("Alert panel build failed", exc_info=True)
        return failed_alert_panel(dangerous, error)
    return replace(panel, error=error) if error else panel
