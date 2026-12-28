"""The Validation page's Consensus section: selector, statistics, FASTA.

Plain functions and dataclasses with no web-framework imports, because the
Dash app imports this module. ``gather_consensus`` reads one selection's
consensus results through ``collect_consensus_results`` (the small
statistics files only, never a FASTA) and states what the Consensus sub-tab
shows: one row per (sample, taxid) with its label, statistics badges,
caption or "no consensus" warning, the selector's sample sections and its
default, and why there is nothing to show. ``fasta_for`` opens one FASTA for
download.

Corrections of plan 3f, which Dash takes too: V17 (an empty state names its
cause: the Validation view's diagnosis, or a consensus-specific sentence
when validation ran without consensus generation), V19 (the masked share
carries a level, caution above 10% of the consensus, and a sentence), V21
(the FASTA is opened only as a regular file inside ``validation/consensus/``
of the results folder, from a handle on that folder and without following
any link: ``reports_loader.open_file_beneath``, the Reports page's walk).
Names follow V7 (``validation.watchlist_names``).
"""
from __future__ import annotations

import logging
import os
import stat
import threading
from collections import OrderedDict
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Tuple

from nanometa_live.app.utils.outdir_resolution import resolve_outdir_for_fingerprint
from nanometa_live.core.parsers.consensus_parser import collect_consensus_results
from nanometa_live.core.taxonomy import taxid_mapping
from nanometa_live.core.taxonomy.database_profile import (
    loaded_database_flags,
    mapping_collection_signature,
    profile_flags,
)
from nanometa_live.core.utils import loader_utils, reports_loader
from nanometa_live.core.watchlist.watchlist_manager import get_watchlist_manager
from nanometa_live.viewmodels.validation import (
    ALL_SAMPLES,
    STATE_ERROR,
    STATE_OK,
    Diagnosis,
    enumerate_batch_ids,
    gather_validation,
    watchlist_names,
)
from nanometa_live.viewmodels.validation_coverage_detail import plain_file_part
from nanometa_live.viewmodels.validation_texts import ReadGroup

logger = logging.getLogger(__name__)

ERROR_PREFIX = "The consensus results could not be read: "
#: The consensus part's states (``consensus_state``).
CONSENSUS_STATES = ("results", "not_generated", "sample_without_results", "none")
#: Dash's empty state (dash: app/layouts/validation_layout.py
#: _create_consensus_tab), the title of every consensus empty state.
NO_CONSENSUS_TITLE = "No Consensus Sequences"
NOT_GENERATED_MESSAGE = (
    "No consensus sequences available. Enable consensus generation in the pipeline "
    "(generate_consensus) to build a per-organism consensus from the read mapping.")
#: S-M2 of the final review: the sentence when generation is already on.
NOT_YET_WRITTEN_MESSAGE = (
    "No consensus sequences available yet. Consensus generation is enabled; a "
    "consensus is written to validation/consensus/ after the read mapping of an "
    "organism, and none has been written so far.")
NEEDS_READ_MAPPING_MESSAGE = (
    "No consensus sequences available. Consensus generation is enabled, but a "
    "consensus is built from the read mapping, and the validation method is BLAST, "
    "which maps no reads. Choose minimap2 or both as the validation method to build "
    "one.")


def _not_generated_message(config: Optional[Mapping[str, Any]]) -> str:
    """The sentence of a run that validated and wrote no consensus, by its
    cause in ``config``: generation off (Dash's sentence), on with BLAST
    alone (no read mapping builds one), or on with a method that maps reads
    (none written yet)."""
    from nanometa_live.core.config.config_loader import default_config
    config = dict(config or {})
    enabled = config.get("generate_consensus", False)
    if isinstance(enabled, str):
        enabled = enabled.strip().lower() in ("true", "yes", "y", "1")
    if not enabled:
        return NOT_GENERATED_MESSAGE
    method = config.get("validation_method") or default_config()["validation_method"]
    if str(method) == "blast":
        return NEEDS_READ_MAPPING_MESSAGE
    return NOT_YET_WRITTEN_MESSAGE


#: Dash's warning for a result without a consensus
#: (dash: app/tabs/consensus_helpers.py consensus_stats).
NO_CONSENSUS_WARNING = (
    "No consensus could be built for this organism - the read depth did not reach "
    "the threshold over any region.")
CAPTION = ("Aligned to {ref}. The consensus is trimmed to the covered span; interior "
           "positions below the depth threshold are masked N.")
NO_SEQUENCE_SUFFIX = " - no consensus"
#: Dash's sentence for a result whose FASTA is not on disk
#: (dash: app/tabs/validation_tab.py download_consensus_fasta).
NO_FASTA_NOTE = "This organism has no consensus sequence on disk."
#: V19: the badge levels, and the masked share above which it is a caution.
LEVEL_NEUTRAL = "neutral"
LEVEL_CAUTION = "caution"
MASKED_CAUTION_PERCENT = 10.0
MASKED_LABEL = "Masked (N)"
CAUTION_TEXT = ("Caution: {pct:.1f}% of the consensus is masked N (more than 10%); "
                "the read depth was below the threshold at those positions.")
#: F-4 of the final review: the horizon of the consensus when the page asks
#: for the single-batch view.
RUN_SO_FAR_NOTE = ("The consensus covers the run so far: the single batch chosen applies to "
                   "the sequence matching and Genome Coverage sub-tabs only.")
#: The diagnosis title of the sequence-matching tab, in consensus terms.
_BLAST_TITLE = "No Validation Results"


@dataclass(frozen=True)
class ConsensusRow:
    """One consensus result of a (sample, taxid).

    ``key`` is ``"{sample_id}|{taxid}"``. ``species`` is the statistics'
    name, else the watchlist's (V7), else "taxid N"; ``label`` is the
    selector's entry, with " - no consensus" when no sequence was emitted.
    ``warning`` is Dash's sentence for a result whose covered span is empty
    (then no badge and no caption). ``badges`` are (label, text, level) in
    Dash's order; the level is neutral or caution (V19), and
    ``caution_text`` states a caution. ``fasta_available`` says that a
    sequence was emitted and its FASTA is a regular file in the consensus
    folder reached without a symbolic link, the file ``fasta_for`` serves
    (the download is offered only then); ``fasta_note`` is Dash's sentence for a sequence whose FASTA
    is not on disk, else None. ``fasta_name`` is the FASTA's file name in
    the consensus folder, None when none is on disk; it is not sent by the
    API (the FASTA route opens it)."""
    key: str
    sample_id: str
    taxid: int
    species: str
    label: str
    has_sequence: bool
    warning: Optional[str]
    badges: Tuple[Tuple[str, str, str], ...]
    caption: str
    caution_text: Optional[str]
    fasta_available: bool = False
    fasta_note: Optional[str] = None
    fasta_name: Optional[str] = field(default=None, repr=False)


@dataclass(frozen=True)
class ConsensusView:
    """The Consensus section of one selection.

    ``state``: ok | diagnostic | error, the Validation view's (``diagnosis``
    is its diagnosis) or this view's error; ``message`` the sentence of a
    state other than ok, else "". ``consensus_state``: results |
    not_generated | sample_without_results | none, with ``consensus_title``
    and ``consensus_message`` when there is no row (None with rows).
    ``rows`` are in the order of the statistics files, each sample's
    together; ``groups`` are the selector's sample sections and
    ``default_key`` the first row with a sequence, else the first row.
    ``scope_text`` and ``criteria_text`` are the Validation view's banner
    lines ("" in this view's own error state). ``horizon_note`` is
    ``RUN_SO_FAR_NOTE`` when the single-batch view was asked for and applies
    (per-batch outputs exist), else None: the consensus is of the run so
    far in either view."""
    state: str
    message: str
    diagnosis: Optional[Diagnosis]
    sample: str
    consensus_state: str
    consensus_title: Optional[str]
    consensus_message: Optional[str]
    rows: Tuple[ConsensusRow, ...]
    groups: Tuple[ReadGroup, ...]
    default_key: Optional[str]
    scope_text: str = ""
    criteria_text: str = ""
    horizon_note: Optional[str] = None


# --------------------------------------------------------------------------- #
# Rows
# --------------------------------------------------------------------------- #

def masked_level(n_count: int, consensus_length: int) -> str:
    """V19: caution when more than 10% of the consensus is masked N."""
    if consensus_length <= 0:
        return LEVEL_NEUTRAL
    pct = n_count / consensus_length * 100
    return LEVEL_CAUTION if pct > MASKED_CAUTION_PERCENT else LEVEL_NEUTRAL


def _badges(r) -> Tuple[Tuple[Tuple[str, str, str], ...], Optional[str]]:
    length = int(r.consensus_length or 0)
    pct = (int(r.n_count or 0) / length * 100) if length else 0.0
    level = masked_level(int(r.n_count or 0), length)
    badges = (
        ("Consensus length", f"{length:,} bp", LEVEL_NEUTRAL),
        ("Covered region", f"{int(r.covered_start or 0):,}-{int(r.covered_end or 0):,}",
         LEVEL_NEUTRAL),
        ("Mean depth", f"{float(r.mean_depth or 0.0):.0f}x", LEVEL_NEUTRAL),
        (MASKED_LABEL, f"{pct:.1f}%", level),
        ("Mapped reads", f"{int(r.mapped_reads or 0):,}", LEVEL_NEUTRAL),
    )
    return badges, (CAUTION_TEXT.format(pct=pct) if level == LEVEL_CAUTION else None)


def _fasta_name(r, cdir: Path) -> Optional[str]:
    """The FASTA's file name when the parser found it in ``cdir``."""
    path = Path(r.fasta_path) if r.fasta_path else None
    if path is None or path.parent != cdir:
        return None
    return path.name


def _served(cdir: Path, name: Optional[str]) -> bool:
    """Whether ``fasta_for`` can serve ``name``: a regular file in ``cdir``
    reached without a symbolic link (``validation/``, ``consensus/`` and the
    file itself are each read with ``lstat``, as ``open_file_beneath`` walks
    them)."""
    if not plain_file_part(name):
        return False
    try:
        if any(stat.S_ISLNK(os.lstat(folder).st_mode) for folder in (cdir.parent, cdir)):
            return False
        return stat.S_ISREG(os.lstat(cdir / name).st_mode)
    except OSError:
        return False


def _row(r, names: Mapping[int, str], cdir: Path) -> ConsensusRow:
    taxid = int(r.taxid)
    species = r.species or names.get(taxid) or f"taxid {taxid}"
    label = species if species == f"taxid {taxid}" else f"{species} (taxid {taxid})"
    has_sequence = bool(r.has_sequence)
    if not has_sequence:
        label += NO_SEQUENCE_SUFFIX
    empty = int(r.span or 0) <= 0
    badges, caution = ((), None) if empty else _badges(r)
    fasta_name = _fasta_name(r, cdir)
    available = has_sequence and _served(cdir, fasta_name)
    return ConsensusRow(
        key=f"{r.sample_id}|{taxid}", sample_id=r.sample_id, taxid=taxid, species=species,
        label=label, has_sequence=has_sequence,
        warning=NO_CONSENSUS_WARNING if empty else None, badges=badges,
        caption="" if empty else CAPTION.format(ref=r.ref_name or "reference"),
        caution_text=caution, fasta_available=available,
        fasta_note=NO_FASTA_NOTE if has_sequence and not available else None,
        fasta_name=fasta_name)


def _rows_by_sample(results, names, cdir: Path) -> List[ConsensusRow]:
    """One row per (sample, taxid), the first statistics file kept, each
    sample's rows together in the order its samples first appear."""
    per_sample: "OrderedDict[str, List[ConsensusRow]]" = OrderedDict()
    seen = set()
    for r in results:
        row = _row(r, names, cdir)
        if row.key in seen:
            continue
        seen.add(row.key)
        per_sample.setdefault(row.sample_id, []).append(row)
    return [row for rows in per_sample.values() for row in rows]


def _groups(rows) -> Tuple[ReadGroup, ...]:
    counts: "OrderedDict[str, int]" = OrderedDict()
    for row in rows:
        counts[row.sample_id] = counts.get(row.sample_id, 0) + 1
    groups = []
    for sample, count in counts.items():
        label = f"{sample} ({count} species)"
        groups.append(ReadGroup(sample, count, f"-- {label} --", label))
    return tuple(groups)


def _default_key(rows) -> Optional[str]:
    first = next((r.key for r in rows if r.has_sequence), None)
    return first if first is not None else (rows[0].key if rows else None)


# --------------------------------------------------------------------------- #
# The view
# --------------------------------------------------------------------------- #

def _empty(state: str, message: str, diagnosis, label: str, consensus_state: str,
           title: Optional[str], sentence: Optional[str]) -> ConsensusView:
    return ConsensusView(
        state=state, message=message, diagnosis=diagnosis, sample=label,
        consensus_state=consensus_state, consensus_title=title,
        consensus_message=sentence, rows=(), groups=(), default_key=None)


def error_consensus(sample: Optional[str], message: str) -> ConsensusView:
    """The error state of ``sample`` (None: all samples) with ``message``."""
    label = ALL_SAMPLES if sample in (None, "", ALL_SAMPLES) else str(sample)
    return _empty(STATE_ERROR, message, None, label, "none", NO_CONSENSUS_TITLE, message)


def _others_text(sample: str, others: int) -> str:
    text = f"No consensus sequences for {sample}."
    if others == 1:
        return f"{text} 1 consensus result exists for other samples."
    return f"{text} {others} consensus results exist for other samples."


def _build(main_dir: str, label: str, trust_raw: bool, scope_text: str = "",
           criteria_text: str = "",
           not_generated: str = NOT_GENERATED_MESSAGE) -> ConsensusView:
    """The view of ``label`` from the statistics files under ``main_dir``,
    uncached, with the Validation view's banner lines and ``not_generated``
    the sentence when no statistics file exists (``_not_generated_message``);
    raises on a failure (``gather_consensus`` states it)."""
    lines = {"scope_text": scope_text, "criteria_text": criteria_text}
    cdir = Path(main_dir) / "validation" / "consensus"
    results = collect_consensus_results(Path(main_dir))
    names = watchlist_names(trust_raw)
    every = _rows_by_sample(results, names, cdir)
    rows = every if label == ALL_SAMPLES else [r for r in every if r.sample_id == label]
    if not rows:
        if every:
            return replace(_empty(STATE_OK, "", None, label, "sample_without_results",
                                  NO_CONSENSUS_TITLE, _others_text(label, len(every))),
                           **lines)
        return replace(_empty(STATE_OK, "", None, label, "not_generated",
                              NO_CONSENSUS_TITLE, not_generated), **lines)
    return ConsensusView(
        state=STATE_OK, message="", diagnosis=None, sample=label,
        consensus_state="results", consensus_title=None, consensus_message=None,
        rows=tuple(rows), groups=_groups(rows), default_key=_default_key(rows), **lines)


_VIEW_MEMO_MAX = 16
#: Views by (results folder realpath, loader epoch, sample, watchlist
#: signature, taxid mappings' signature, database flags, scope line,
#: criteria line, not-generated sentence); only ok views.
_view_memo: "OrderedDict[tuple, ConsensusView]" = OrderedDict()
#: Locks of the builds in flight, by key; an entry lives as long as its build.
_view_computing: Dict[tuple, threading.Lock] = {}
_view_lock = threading.Lock()
#: Messages already logged: each is logged once at WARNING.
_logged_messages: "OrderedDict[str, None]" = OrderedDict()
_LOGGED_MAX = 64


def _log_once(message: str, exc: Optional[BaseException] = None) -> None:
    """WARNING once per message and exception text; the traceback at DEBUG."""
    logger.debug("Consensus: %s", message, exc_info=exc)
    text = f"{message} ({exc})" if exc is not None and str(exc) else message
    with _view_lock:
        if text in _logged_messages:
            return
        _logged_messages[text] = None
        while len(_logged_messages) > _LOGGED_MAX:
            _logged_messages.popitem(last=False)
    logger.warning("Consensus: %s", text)


def _memoised(key: tuple, args: tuple) -> ConsensusView:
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
            view = _build(*args)
            if view.state == STATE_OK:
                with _view_lock:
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


def _diagnosed(view, label: str) -> ConsensusView:
    """A Validation view without results, in consensus terms (V17)."""
    title = view.diagnosis.title if view.diagnosis is not None else NO_CONSENSUS_TITLE
    title = NO_CONSENSUS_TITLE if title == _BLAST_TITLE else title
    return _empty(view.state, view.message, view.diagnosis, label, "none", title,
                  view.message)


def gather_consensus(*, config: Optional[Mapping[str, Any]], backend_status,
                     sample: Optional[str], main_dir: Optional[str],
                     profile=None, view_mode: str = "cumulative") -> ConsensusView:
    """The Consensus view of ``sample`` (None or "All Samples": every sample).

    ``view_mode`` is the page's view (``normalise_validation_query``): the
    rows are the run so far in either, and an ok view asked for under the
    single-batch view, where per-batch outputs exist, carries
    ``RUN_SO_FAR_NOTE`` (not part of the memo's key).

    A Validation view (``gather_validation``, cumulative) that is not ok
    gives its state and diagnosis (V17). ``main_dir`` None resolves the
    results folder from ``config``; ``profile`` is the database flags (None
    reads this process's). Runs in the caller's thread and never raises.

    Built once per (results folder realpath, loader freshness epoch, sample,
    watchlist signature, taxid mappings' signature, database flags, the
    Validation view's scope and criteria lines, which follow the
    configuration, and the not-generated sentence, which follows
    ``generate_consensus`` and ``validation_method``) in
    ``_view_memo``: at most 16 views, least recently used evicted first; a
    new epoch's view drops the views of earlier epochs of the same folder;
    epoch 0 bypasses it; only an ok view is kept; one lock per key. The
    statistics files lie under ``validation/``, which the epoch follows.
    """
    label = ALL_SAMPLES if sample in (None, "", ALL_SAMPLES) else str(sample)
    try:
        view = gather_validation(config=config, backend_status=backend_status,
                                 sample=sample, main_dir=main_dir, profile=profile)
        lines = {"scope_text": view.scope_text, "criteria_text": view.criteria_text}
        if view.state != STATE_OK:
            return replace(_diagnosed(view, label), **lines)
        if main_dir is None:
            main_dir = resolve_outdir_for_fingerprint(dict(config or {}))
        flags = dict(profile) if profile is not None else loaded_database_flags()
        trust_raw = profile_flags(flags)[0]
        not_generated = _not_generated_message(config)
        args = (main_dir, label, trust_raw, view.scope_text, view.criteria_text,
                not_generated)
        epoch = loader_utils._freshness_epoch
        if epoch == 0:
            return _with_horizon(_build(*args), main_dir, view_mode)
        manager = get_watchlist_manager()
        key = (os.path.realpath(main_dir), epoch, label,
               manager.watchlist_signature(manager.get_all_entries()),
               mapping_collection_signature(taxid_mapping.get_mapping_collection()),
               tuple(sorted(flags.items())), view.scope_text, view.criteria_text,
               not_generated)
        return _with_horizon(_memoised(key, args), main_dir, view_mode)
    except Exception as exc:  # the error state, never an exception
        message = ERROR_PREFIX + type(exc).__name__ + "."
        _log_once(message, exc)
        return error_consensus(label, message)


def _with_horizon(view: ConsensusView, main_dir: str, view_mode: str) -> ConsensusView:
    """``view`` with ``RUN_SO_FAR_NOTE`` when it is ok and the single-batch
    view applies (per-batch outputs exist, ``validation.batch_state``)."""
    if view_mode != "batch" or view.state != STATE_OK or not enumerate_batch_ids(main_dir):
        return view
    return replace(view, horizon_note=RUN_SO_FAR_NOTE)


def clear_consensus_memo() -> None:
    """Forget every built view and the warnings given (run boundaries, perf
    cold cells)."""
    with _view_lock:
        _view_memo.clear()
        _logged_messages.clear()


# --------------------------------------------------------------------------- #
# The FASTA (V21)
# --------------------------------------------------------------------------- #

def fasta_refused(sample: str, taxid: Any) -> str:
    """The sentence of a FASTA that is not served, whatever the reason (no
    sequence, missing, a link, not a regular file), so a refusal does not
    describe the folder."""
    return (f"The consensus FASTA of taxid {taxid} in sample \"{sample}\" is not "
            "available: only a regular file in validation/consensus/ of the current "
            "results folder is served.")


def fasta_for(main_dir: Optional[str], row: ConsensusRow):
    """The FASTA of ``row`` opened for streaming (a
    ``reports_loader.OpenedReport``; the caller closes it), or None.

    Only a regular file named by the row inside ``validation/consensus/``
    of the real results folder is opened, component by component from a
    handle on that folder, following no symbolic link (the folder's own
    path aside, which is resolved once)."""
    if not row.has_sequence or not plain_file_part(row.fasta_name):
        return None
    base = reports_loader.real_folder(main_dir)
    if base is None:
        return None
    return reports_loader.open_file_beneath(
        base, ("validation", "consensus", row.fasta_name), key="consensus_fasta",
        media_type="text/plain")
