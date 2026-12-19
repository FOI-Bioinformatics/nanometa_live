"""The Taxonomy page: its settings, the minimum-reads default and the view.

Plain functions and dataclasses with no web-framework imports, because the Dash app
imports this module. Settings arrive as text from a query string or as values
from a form, so every function here accepts malformed input and returns a
default instead of raising.

``gather_taxonomy`` loads one selection's Kraken2 report and builds the Sankey
or Sunburst with the applied settings (``build_sankey`` / ``build_sunburst``).
The figure is sent as plotly's JSON without its title and annotations; the
caption, legend and notes are fields, drawn by each interface (Dash through
``app/tabs/taxonomy_render.decorate_figure``). Every cause of an empty chart
is its own state or text (C1), a report the load could not read is stated
(C2), a failure is the ``error`` state, logged once per message (C3), and a
failure to identify watched organisms is stated (C4), as is every watched
organism whose rank the selected levels do not draw (ruling T8-a). The view is built
once per key in ``_view_memo`` (see ``gather_taxonomy``).
"""
from __future__ import annotations

import json
import logging
import os
import threading
from collections import OrderedDict
from dataclasses import dataclass
from typing import Any, Dict, Mapping, Optional, Sequence, Tuple

import plotly.io as pio

from nanometa_live.app.tabs.classification_helpers import (  # noqa: F401 (re-exported)
    ChartBuild,
    LegendItem,
    _domain_taxid_set,
    build_sankey,
    build_sunburst,
)
from nanometa_live.app.tabs.kraken2_helpers import (
    COLOR_SCHEMES,
    COLORS_TABLEAU,
    apply_authoritative_taxonomy,
    load_kraken2_taxonomy,
)
from nanometa_live.app.tabs.verdict_states import unreadable_reports_clause
from nanometa_live.app.tabs.watched_names import _gtdb_forms, _normalised_name
from nanometa_live.app.utils.outdir_resolution import resolve_outdir_for_fingerprint
from nanometa_live.core.taxonomy.database_profile import (
    loaded_database_flags, mapping_collection_signature, profile_flags)
from nanometa_live.core.taxonomy import taxid_mapping
from nanometa_live.core.taxonomy.ranks import SPECIES_RANKS
from nanometa_live.core.utils import loader_utils
from nanometa_live.core.utils.classification_loaders import (
    load_kraken_data,
    sample_has_report_file,
    unreadable_reports_of,
)
from nanometa_live.core.watchlist.watchlist_manager import get_watchlist_manager

logger = logging.getLogger(__name__)

#: Levels the charts can draw, broadest first. "S1" (subspecies / strain)
#: is offered by the level checklist and the Subspecies Focus preset.
CHART_LEVEL_ORDER: Tuple[str, ...] = ("D", "K", "P", "C", "O", "F", "G", "S", "S1")

#: Level sets of the presets. "custom" is not a preset: it takes the levels given.
TAXONOMY_PRESETS: Mapping[str, Tuple[str, ...]] = {
    "standard": ("P", "C", "O", "F", "G", "S"),
    "overview": ("D", "K", "P", "C"),
    "species_focus": ("F", "G", "S"),
    "clinical": ("F", "G", "S"),
    "full": ("D", "K", "P", "C", "O", "F", "G", "S"),
    # Subspecies below species, for databases that resolve them.
    "subspecies_focus": ("G", "S", "S1"),
}
PRESET_CHOICES: Tuple[str, ...] = tuple(TAXONOMY_PRESETS) + ("custom",)

VIEWS: Tuple[str, ...] = ("sankey", "sunburst")
COLOR_CHOICES: Tuple[str, ...] = ("lineage", "viridis", "tableau", "dark")
MAX_TAXA_CHOICES: Tuple[int, ...] = (5, 10, 15, 20, 30, 50, 0)
HEIGHT_CHOICES: Tuple[str, ...] = ("auto", "600", "800", "1000", "1200", "1500", "2000")
DOMAINS: Tuple[str, ...] = ("Bacteria", "Archaea", "Eukaryota", "Viruses")

DEFAULT_VIEW = "sankey"
DEFAULT_PRESET = "standard"
DEFAULT_MAX_TAXA = 10
DEFAULT_COLOR = "lineage"
DEFAULT_HEIGHT = "auto"
DEFAULT_MIN_READS = 10
DEFAULT_HIERARCHY: Tuple[str, ...] = ("D", "C", "G", "S")
#: Sample count from which an aggregate view raises the floor to 5 per sample.
AGGREGATE_SCALING_SAMPLES = 12


@dataclass(frozen=True)
class TaxonomySettings:
    """The settings applied to a Taxonomy view.

    ``max_taxa`` 0 means no cap; ``height`` is the text of the offered value.
    """

    view: str
    preset: str
    levels: Tuple[str, ...]
    domains: Tuple[str, ...]
    min_reads: int
    max_taxa: int
    color: str
    height: str


def min_reads_default(config: Optional[Mapping[str, Any]], n_samples: int,
                      aggregate: bool) -> Tuple[int, str]:
    """Return (value, hint) for the minimum-reads control.

    The value is the configured ``default_reads_per_level`` (at least 1; 10
    when unset or unreadable, an infinite or NaN value included). For an aggregate view of 12 or more samples it
    is raised to ``max(configured, 5 * n)``. The hint is independent of the
    view and states the floor recommended for the sample count.
    """
    try:
        configured = int((config or {}).get("default_reads_per_level") or DEFAULT_MIN_READS)
    except (TypeError, ValueError, AttributeError, OverflowError):
        configured = DEFAULT_MIN_READS
    configured = max(1, configured)
    n = max(0, int(n_samples or 0))
    scaled = n >= AGGREGATE_SCALING_SAMPLES
    floor = max(configured, 5 * n) if scaled else configured
    hint = (f"min reads ({floor} recommended at {n} samples)" if scaled
            else f"min reads ({configured} default)")
    value = floor if (aggregate and scaled) else configured
    return value, hint


def _texts(value: Any) -> Optional[list]:
    """Comma-separated pieces of a text or of a list of texts; None for anything else."""
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, (list, tuple)):
        return None
    pieces = []
    for item in value:
        if not isinstance(item, str):
            return None
        pieces.extend(p.strip() for p in item.split(",") if p.strip())
    return pieces


def _scalar(value: Any, allowed: Sequence[str], default: str) -> str:
    """A single text from ``allowed``; a list, a number or any other text is the default."""
    return value if isinstance(value, str) and value in allowed else default


def _ordered_levels(candidates: Any) -> Tuple[str, ...]:
    pieces = _texts(candidates) or []
    return tuple(level for level in CHART_LEVEL_ORDER if level in pieces)


def _int_text(value: Any) -> Optional[int]:
    if isinstance(value, bool) or not isinstance(value, str):
        return None
    text = value.strip()
    if len(text) > 9 or not text.isascii() or not text.isdigit():
        return None
    return int(text)


def normalise_taxonomy_settings(raw: Mapping[str, Any], *, config: Optional[Mapping[str, Any]],
                                n_samples: int, aggregate: bool) -> TaxonomySettings:
    """Apply the settings in ``raw``, replacing anything unknown or malformed by its default.

    Never raises. A repeated parameter (a list where one value is expected) is
    treated as malformed. A known preset other than ``custom`` decides the
    levels; under ``custom`` the ``levels`` value does, and an empty result
    takes the configuration's ``default_hierarchy_letters``.
    """
    if not isinstance(raw, Mapping):
        raw = {}
    view = _scalar(raw.get("view"), VIEWS, DEFAULT_VIEW)
    preset = _scalar(raw.get("preset"), PRESET_CHOICES, DEFAULT_PRESET)
    color = _scalar(raw.get("color"), COLOR_CHOICES, DEFAULT_COLOR)
    height = _scalar(raw.get("height"), HEIGHT_CHOICES, DEFAULT_HEIGHT)

    max_taxa = _int_text(raw.get("max_taxa"))
    if max_taxa not in MAX_TAXA_CHOICES:
        max_taxa = DEFAULT_MAX_TAXA

    min_reads = _int_text(raw.get("min_reads"))
    if min_reads is None or min_reads < 1:
        min_reads = min_reads_default(config, n_samples, aggregate)[0]

    if preset != "custom":
        levels = TAXONOMY_PRESETS[preset]
    else:
        levels = _ordered_levels(raw.get("levels"))
        if not levels:
            configured = (config or {}).get("default_hierarchy_letters") \
                if isinstance(config, Mapping) else None
            levels = (_ordered_levels(list(configured)) if isinstance(configured, (list, tuple))
                      else ()) or DEFAULT_HIERARCHY

    chosen = _texts(raw.get("domains")) or []
    domains = tuple(d for d in DOMAINS if d in chosen) or DOMAINS

    return TaxonomySettings(view=view, preset=preset, levels=tuple(levels), domains=domains,
                            min_reads=min_reads, max_taxa=max_taxa, color=color, height=height)


# --------------------------------------------------------------------------- #
# Watched organisms on the charts
# --------------------------------------------------------------------------- #

def _entry_indexes(entries, gtdb_on: bool):
    """(by database taxid, by NCBI taxid, by normalised name, by GTDB form).

    An entry's own name outranks another entry's alternative name, as in the
    verdict's matcher (exact tier before the alternative-name tier); the
    first entry listed wins a tie.
    """
    by_db, by_ncbi, by_name, by_gtdb = {}, {}, {}, {}
    for entry in entries:
        if entry.db_taxid:
            by_db.setdefault(int(entry.db_taxid), entry)
        by_ncbi.setdefault(entry.taxid, entry)
        by_name.setdefault(_normalised_name(entry.name), entry)
        if gtdb_on:
            for form in _gtdb_forms(entry.name or ""):
                by_gtdb.setdefault(form, entry)
    for entry in entries:
        for alt in getattr(entry, "names_alt", None) or ():
            by_name.setdefault(_normalised_name(alt), entry)
    by_name.pop("", None)
    return by_db, by_ncbi, by_name, by_gtdb


def watched_taxa(kraken_df, *, profile=None) -> Dict[int, str]:
    """{report taxid: 'name (threat level)'} for the watched organisms in the report.

    The rows are those the Organisms tab's watched list matches
    (``filter_detected_species``: database taxid mapping, name, and the
    report taxid on a database whose taxids are NCBI's). Each row is labelled
    by its own entry: its database node first (entries that share an NCBI
    taxid are told apart by it), then the NCBI taxid it was mapped to, then
    its name, then, only where ``profile`` says the database's taxids are
    NCBI's, its report taxid (C5: on another database report node 263 need
    not be *F. tularensis*). ``profile`` is ``loaded_database_flags``'s
    mapping; None reads this process's. Used to keep watched organisms on
    the charts and mark them. Raises when the matching fails;
    ``gather_taxonomy`` states that (C4).
    """
    from nanometa_live.app.tabs.main_tab_helpers import filter_detected_species

    detected = filter_detected_species(kraken_df, [], profile=profile)
    if not detected:
        return {}
    trust_raw, gtdb_on = profile_flags(profile)
    by_db, by_ncbi, by_name, by_gtdb = _entry_indexes(
        list(get_watchlist_manager().get_active_entries().values()), gtdb_on)
    out = {}
    for row in detected:
        taxid, ncbi = int(row["taxid"]), row.get("ncbi_taxid")
        name = str(row.get("name", "")).strip()
        entry = by_db.get(taxid)
        if entry is None and (trust_raw or ncbi != taxid):  # a mapped node
            entry = by_ncbi.get(ncbi)
        if entry is None:
            entry = by_name.get(_normalised_name(name)) or by_gtdb.get(name.lower())
        if entry is None and trust_raw:
            entry = by_ncbi.get(taxid)
        level = getattr(getattr(entry, "threat_level", None), "value", None)
        label = getattr(entry, "name", None) or name
        out[taxid] = f"{label} ({level})" if level else label
    return out


# --------------------------------------------------------------------------- #
# The view
# --------------------------------------------------------------------------- #

ALL_SAMPLES = "All Samples"
STATE_OK = "ok"
STATE_NO_RESULTS = "no_results"
STATE_NO_OUTPUT = "no_output"
STATE_NOT_MEASURED = "not_measured"
STATE_ERROR = "error"

NO_RESULTS_MESSAGE = ("There is no results folder to read yet. Start an analysis or "
                      "open a results folder to see how the reads are classified.")
NO_OUTPUT_MESSAGE = "This sample has produced no output."
NOT_MEASURED_MESSAGE = "No report could be read for this sample yet."
NOT_MEASURED_AGGREGATE_MESSAGE = "No report could be read yet."
ERROR_PREFIX = "The classification chart could not be built: "
#: C4: the watched organisms could not be identified; "{reason}" is why.
WATCHED_UNAVAILABLE = ("Watched organisms could not be identified ({reason}); they are "
                       "not marked and may be hidden by the minimum-reads filter or the cap.")


#: Subspecies ranks the charts can draw (CHART_LEVEL_ORDER below species).
_DRAWABLE_SUBSPECIES_RANKS = frozenset(
    r for r in CHART_LEVEL_ORDER if r in SPECIES_RANKS and r != "S")


def watched_subspecies_note(count: int, species_drawn: bool = True) -> Optional[str]:
    """Ruling T8-a: ``count`` watched subspecies are in the report and the
    selected levels do not draw their rank, so their reads are in an
    ancestor's node, which is not marked: their species when the levels
    draw species (``species_drawn``), else a broader rank. None for 0."""
    if count <= 0:
        return None
    if species_drawn:
        where = "its species" if count == 1 else "their species"
    else:
        where = "an ancestor the chart draws" if count == 1 else "ancestors the chart draws"
    if count == 1:
        return (f"1 watched subspecies is counted within {where}; choose "
                "Subspecies Focus to mark it.")
    return (f"{count} watched subspecies are counted within {where}; choose "
            "Subspecies Focus to mark them.")


def watched_undrawn_note(count: int) -> Optional[str]:
    """``count`` watched organisms whose rank the selected levels do not
    include, other than a drawable subspecies (``watched_subspecies_note``):
    S2 and S3, which no choice of levels draws, or a species under Overview.
    Their reads are in an ancestor's node, which is not marked. The note
    gives no advice, since none would hold for every rank. None for 0."""
    if count <= 0:
        return None
    if count == 1:
        return ("1 watched organism is counted within an ancestor the chart draws; "
                "the selected levels do not include its rank.")
    return (f"{count} watched organisms are counted within ancestors the chart draws; "
            "the selected levels do not include their ranks.")


def _undrawn_watched(frame, protected: Mapping[int, str], levels: Sequence[str],
                     domains: Sequence[str]) -> Tuple[int, int]:
    """(watched rows of a drawable subspecies rank the levels leave out,
    other watched rows whose rank the levels do not include). Each watched
    row is counted in one of the two at most. A row outside the selected
    ``domains`` is in neither: nothing of its lineage is drawn, so the notes'
    "counted within an ancestor the chart draws" would not hold."""
    if not protected:
        return 0, 0
    drawn = set(levels)
    ranks = dict(zip(frame["taxid"].astype(int), frame["rank"].astype(str).str.strip()))
    undrawn = [t for t in protected if ranks.get(int(t)) and ranks[int(t)] not in drawn]
    if undrawn and "parent_taxid" in frame.columns:
        # The charts' own domain rule (taxid subtree of the named domains).
        in_domains = _domain_taxid_set(frame, dict(zip(
            frame["taxid"].astype(int), frame["parent_taxid"].astype(int))), domains)
        undrawn = [t for t in undrawn if int(t) in in_domains]
    subspecies = other = 0
    for taxid in undrawn:
        rank = ranks[int(taxid)]
        if rank in _DRAWABLE_SUBSPECIES_RANKS:
            subspecies += 1
        else:
            other += 1
    return subspecies, other


def not_measured_message(aggregate: bool, unreadable: int) -> str:
    """Why nothing was loaded: no report readable yet, or reports the load
    listed as unreadable (C2), which waiting does not mend."""
    if not unreadable:
        return NOT_MEASURED_AGGREGATE_MESSAGE if aggregate else NOT_MEASURED_MESSAGE
    subject = "No report" if aggregate else "No report of this sample"
    reports = "1 report is" if unreadable == 1 else f"{unreadable} reports are"
    return f"{subject} could be read: {reports} unreadable."


def all_unclassified_text(reads: int) -> str:
    """The text of a report with no classified read (C1)."""
    if reads == 0:
        return "The report counts no reads, so there is nothing to draw."
    if reads == 1:
        return "The one read is unclassified, so there is no classified taxon to draw."
    return f"All {reads:,} reads are unclassified, so there is no classified taxon to draw."


@dataclass(frozen=True)
class TaxonomyView:
    """The Taxonomy page of one selection with the applied settings.

    ``state``: ok | no_results | no_output | not_measured | error, with
    ``message`` (empty when ok). ``figure`` is plotly's JSON without title
    and annotations, None when nothing is drawn; ``empty_text`` then says why
    when the state is ok. ``notes`` state what the chart leaves out (C2, C4,
    and each watched organism whose rank the levels do not draw, ruling T8-a).
    """
    state: str
    message: str
    sample: str
    settings: TaxonomySettings
    presets: Mapping[str, Tuple[str, ...]]
    min_reads_hint: str
    figure: Optional[Dict[str, Any]] = None
    empty_text: Optional[str] = None
    caption: str = ""
    legend_title: str = ""
    legend: Tuple[LegendItem, ...] = ()
    notes: Tuple[str, ...] = ()
    node_count: int = 0


#: Messages already logged (C3, C4): each is logged once at WARNING.
_logged_messages: "OrderedDict[str, None]" = OrderedDict()
_LOGGED_MAX = 64


def _log_once(message: str, exc: Optional[BaseException] = None) -> None:
    """WARNING once per distinct message; the traceback at DEBUG."""
    logger.debug("Taxonomy: %s", message, exc_info=exc)
    with _view_lock:
        if message in _logged_messages:
            return
        _logged_messages[message] = None
        while len(_logged_messages) > _LOGGED_MAX:
            _logged_messages.popitem(last=False)
    logger.warning("Taxonomy: %s", message)


def _reason(exc: BaseException) -> str:
    return str(exc) or type(exc).__name__


def _has_classified_reads(frame) -> bool:
    column = "cumul_reads" if "cumul_reads" in frame.columns else "reads"
    return bool(((frame["rank"].astype(str).str.strip() != "U")
                 & (frame[column].fillna(0) > 0)).any())


def _protected(frame, flags, load_failure: Optional[str]):
    """(watched taxa, None) or ({}, the C4 note)."""
    if load_failure:
        reason = f"the watchlist could not be loaded: {load_failure}"
    else:
        try:
            return watched_taxa(frame, profile=flags), None
        except Exception as exc:  # stated in the view's notes (C4)
            reason = _reason(exc)
    _log_once(WATCHED_UNAVAILABLE.format(reason=reason))
    return {}, WATCHED_UNAVAILABLE.format(reason=reason)


def _chart(frame, settings: TaxonomySettings, config, protected) -> ChartBuild:
    color_mode = "lineage" if settings.color == "lineage" else "rank"
    palette = COLOR_SCHEMES.get(settings.color, COLORS_TABLEAU)
    kraken_db = config.get("kraken_db") or ""
    if kraken_db:
        # Authoritative parents from the database's inspect.txt; an unset,
        # moved or bare database leaves the report's own parents.
        taxonomy = load_kraken2_taxonomy(kraken_db)
        if taxonomy:
            frame = apply_authoritative_taxonomy(frame, taxonomy)
    levels, domains = list(settings.levels), list(settings.domains)
    if settings.view == "sunburst":
        return build_sunburst(frame, domains, levels, settings.min_reads, config, palette,
                              max_taxa_per_level=settings.max_taxa,
                              chart_height=settings.height, color_mode=color_mode,
                              protected_taxa=protected)
    return build_sankey(frame, domains, levels, settings.min_reads, settings.max_taxa,
                        settings.height, palette, color_mode=color_mode,
                        protected_taxa=protected)


def _build_view(main_dir: str, label: str, settings: TaxonomySettings,
                config: Mapping[str, Any], has_output: bool, flags: Mapping[str, Any],
                hint: str, load_failure: Optional[str]) -> Tuple[TaxonomyView, bool]:
    """(the view of ``label`` in ``main_dir``, uncached; whether the memo may keep it).

    Not kept: the error state; ``not_measured`` (a report can become
    readable without moving the epoch, e.g. by a change of permissions,
    which moves its ctime and not its mtime); and a view built while
    ``watched_taxa`` raised (C4), whose cause can clear without moving the
    epoch either. A view built while the watchlist could not be loaded is
    kept: ``load_failure`` is part of the key and the load is retried on
    every request, so a recovered load asks for a new key.
    """
    base = dict(sample=label, settings=settings, presets=TAXONOMY_PRESETS,
                min_reads_hint=hint)
    notes = []
    try:
        frame = load_kraken_data(main_dir, label)
        issues = unreadable_reports_of(frame)
        if issues:
            notes.append(unreadable_reports_clause(len(issues)))
        if frame is None or frame.empty:
            if not has_output and not sample_has_report_file(main_dir, label):
                return TaxonomyView(STATE_NO_OUTPUT, NO_OUTPUT_MESSAGE, notes=tuple(notes),
                                    **base), True
            return TaxonomyView(STATE_NOT_MEASURED,
                                not_measured_message(label == ALL_SAMPLES, len(issues)),
                                notes=tuple(notes), **base), False
        if not _has_classified_reads(frame):
            column = "cumul_reads" if "cumul_reads" in frame.columns else "reads"
            total = int(frame[column].fillna(0).sum())
            return TaxonomyView(STATE_OK, "", empty_text=all_unclassified_text(total),
                                notes=tuple(notes), **base), True
        protected, watched_note = _protected(frame, flags, load_failure)
        if watched_note:
            notes.append(watched_note)
        subspecies, other = _undrawn_watched(frame, protected, settings.levels,
                                             settings.domains)
        for note in (watched_subspecies_note(subspecies, "S" in settings.levels),
                     watched_undrawn_note(other)):
            if note:
                notes.append(note)
        build = _chart(frame, settings, config, protected)
        figure = (json.loads(pio.to_json(build.figure, engine="json"))
                  if build.figure is not None else None)
    except Exception as exc:  # the error state, never an exception (C3)
        message = ERROR_PREFIX + _reason(exc)
        _log_once(message, exc)
        return TaxonomyView(STATE_ERROR, message, notes=tuple(notes), **base), False
    return TaxonomyView(STATE_OK, "", figure=figure, empty_text=build.empty_text,
                        caption=build.caption, legend_title=build.legend_title,
                        legend=build.legend, notes=tuple(notes),
                        node_count=build.node_count, **base), (
                            watched_note is None or load_failure is not None)


# --------------------------------------------------------------------------- #
# The view, once per key
# --------------------------------------------------------------------------- #

#: Views kept, least recently used evicted first.
_VIEW_MEMO_MAX = 32
_view_memo: "OrderedDict[tuple, TaxonomyView]" = OrderedDict()
#: Locks of the builds in flight, by key; an entry lives as long as its build.
_view_computing: Dict[tuple, threading.Lock] = {}
_view_lock = threading.Lock()


def _memoised(key: tuple, args: tuple) -> TaxonomyView:
    with _view_lock:
        cached = _view_memo.get(key)
        if cached is not None:
            _view_memo.move_to_end(key)
            return cached
        key_lock = _view_computing.setdefault(key, threading.Lock())
    with key_lock:
        try:
            with _view_lock:
                cached = _view_memo.get(key)
            if cached is not None:
                return cached
            view, keep = _build_view(*args)
            if keep:
                with _view_lock:
                    # A view of an earlier epoch of this folder is never
                    # asked for again (the epoch only moves forward).
                    folder, epoch = key[0], key[1]
                    for old in [k for k in _view_memo if k[0] == folder and k[1] < epoch]:
                        del _view_memo[old]
                    _view_memo[key] = view
                    while len(_view_memo) > _VIEW_MEMO_MAX:
                        _view_memo.popitem(last=False)
            return view
        finally:
            with _view_lock:
                if _view_computing.get(key) is key_lock:
                    del _view_computing[key]


def _sample_label(sample: Optional[str]) -> str:
    return ALL_SAMPLES if sample in (None, "", ALL_SAMPLES) else str(sample)


def _sample_count(main_dir: str) -> int:
    from nanometa_live.core.utils.sample_detector import get_available_samples
    return len([s for s in get_available_samples(main_dir) if s != ALL_SAMPLES])


def gather_taxonomy(*, config: Optional[Mapping[str, Any]], sample: Optional[str],
                    main_dir: Optional[str], settings: TaxonomySettings,
                    has_output: bool = True, profile=None,
                    n_samples: Optional[int] = None) -> TaxonomyView:
    """The Taxonomy view of ``sample`` (None or "All Samples": the aggregate).

    ``main_dir`` None resolves the results folder from ``config``; the API
    passes its snapshot's folder. ``has_output`` words an empty load
    (plan 3a's rule: always load; ``no_output`` only when nothing loaded,
    ``has_output`` is false and no report is on disk). ``profile`` is the
    database flags (``loaded_database_flags``); None reads this process's.
    ``n_samples`` (default: the samples found in the folder) sets the
    minimum-reads hint. Runs in the caller's thread and never raises.

    Built once per (results folder realpath, loader freshness epoch, sample,
    settings, active watchlist signature, ``kraken_db``, database flags, taxid
    mappings (``mapping_collection_signature``), ``has_output``, hint) in
    ``_view_memo``: at most 32 views, least recently
    used evicted first, and a new epoch's view drops the views of earlier
    epochs of the same folder; epoch 0 (the freshness check never ran
    here) bypasses it; a view in the error or not_measured state, or built
    while ``watched_taxa`` raised (C4), is not kept (one built while the
    watchlist could not be loaded is: the failure is in the key). Each key
    has its own lock, so readers of one key build once and a hit never waits behind
    another key's build. Treat the view as read-only.
    """
    config = dict(config or {})
    label = _sample_label(sample)
    hint = min_reads_default(config, 0, False)[1]
    try:
        if main_dir is None:
            main_dir = resolve_outdir_for_fingerprint(config)
        if not main_dir or not os.path.isdir(main_dir):
            return TaxonomyView(STATE_NO_RESULTS, NO_RESULTS_MESSAGE, sample=label,
                                settings=settings, presets=TAXONOMY_PRESETS,
                                min_reads_hint=hint)
        from nanometa_live.viewmodels.organisms import _ensure_watchlist_loaded
        load_failure = _ensure_watchlist_loaded(config, None)
        flags = dict(profile) if profile is not None else loaded_database_flags()
        count = _sample_count(main_dir) if n_samples is None else n_samples
        hint = min_reads_default(config, count, label == ALL_SAMPLES)[1]
        args = (main_dir, label, settings, config, has_output, flags, hint, load_failure)
        epoch = loader_utils._freshness_epoch
        if epoch == 0:
            return _build_view(*args)[0]
        key = (os.path.realpath(main_dir), epoch, label, settings,
               get_watchlist_manager().watchlist_signature(), config.get("kraken_db") or "",
               tuple(sorted(flags.items())),
               mapping_collection_signature(taxid_mapping.get_mapping_collection()),
               bool(has_output), hint, load_failure)
        return _memoised(key, args)
    except Exception as exc:  # the error state, never an exception (C3)
        message = ERROR_PREFIX + _reason(exc)
        _log_once(message, exc)
        return TaxonomyView(STATE_ERROR, message, sample=label, settings=settings,
                            presets=TAXONOMY_PRESETS, min_reads_hint=hint)


def clear_taxonomy_memo() -> None:
    """Forget every built view (run boundaries, perf cold cells)."""
    with _view_lock:
        _view_memo.clear()
        _logged_messages.clear()
