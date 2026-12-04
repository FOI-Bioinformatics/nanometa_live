"""Dash's preparation actions on the stage entry points (plan 4e, Task 6).

Run Preparation, Scan Database, Download Missing, Build Search Index,
Regenerate mappings and the Deploy Offline wizard's steps 1 to 6 are stage
runs: a background worker takes the installation's preparation lock as
``dash`` (``preparation_lock``; a second start is refused at once with the
holder's sentence, never queued), calls ``MobileLabPreparer.run_stage`` or
``run_all`` and writes each record to the project's records file as it is
produced. The one-row genome download, the deletes, the Test Download and
the genome imports take the lock too (``locked``) and write no record.

The renderers turn records into Dash's alerts and badges: the colour
follows the record's level and the text is the record's sentence (D2, F7),
so a download with failures is never green.

A Dash Cancel ends the worker's process, so a stage interrupted by it writes
no record; the stages already finished have theirs.
"""

import contextlib
import logging
import threading
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Callable, Iterator, List, Optional, Sequence

import dash_bootstrap_components as dbc
from dash import html, set_props
from dash.exceptions import MissingCallbackContextException

from nanometa_live.core.utils.paths import NanometaPaths
from nanometa_live.core.workflow.preparation_records import (
    STAGE_LABELS, PrepStage, StageRecord, run_succeeded)
from nanometa_live.core.workflow.preparation_state import (
    PreparationBusy, preparation_lock, write_record)

logger = logging.getLogger(__name__)

HOLDER = "dash"

#: Alert colour of a record's level, and of a run (its worst level).
LEVEL_COLOURS = {"done": "success", "skipped": "success",
                 "warnings": "warning", "cancelled": "warning",
                 "failed": "danger"}
_RANK = {"success": 0, "warning": 1, "danger": 2}
_ICONS = {"success": "bi bi-check-circle", "warning":
          "bi bi-exclamation-triangle", "danger": "bi bi-x-circle"}


@dataclass
class StageRun:
    """The records of one Dash action, or the sentence that refused it."""
    records: List[StageRecord] = field(default_factory=list)
    busy: Optional[str] = None

    @property
    def colour(self) -> str:
        if self.busy:
            return "warning"
        return run_colour(self.records)


# -- the lock and the records ----------------------------------------------

_held = threading.local()


@contextlib.contextmanager
def dash_preparation(config, what: str) -> Iterator[None]:
    """Hold the installation's preparation lock as ``dash`` for the block.

    Re-entrant within one thread: the wizard's Run All holds it for the
    whole run, and each step it runs asks for it again (a second ``flock`` on
    a new descriptor would refuse this very process). Raises
    ``PreparationBusy`` at once when another process holds it."""
    if getattr(_held, "depth", 0):
        _held.depth += 1
        try:
            yield
        finally:
            _held.depth -= 1
        return
    data_dir = NanometaPaths.from_config(dict(config or {})).data_dir
    with preparation_lock(data_dir, HOLDER, what):
        _held.depth = 1
        try:
            yield
        finally:
            _held.depth = 0


def record_writer(config) -> Callable[[StageRecord], None]:
    """Write a record to the project's records file; a failed write is
    logged and does not end the action."""
    folder = NanometaPaths.from_config(dict(config or {})).project_state

    def write(record: StageRecord) -> None:
        try:
            write_record(folder, record)
        except OSError as exc:
            logger.warning("The %s record was not saved: %s", record.stage,
                           type(exc).__name__)
    return write


def _preparer(config, watchlist_entries, progress_callback):
    # Looked up on its module at call time, so a stand-in replaces it.
    from nanometa_live.core.workflow import mobile_lab_preparer
    return mobile_lab_preparer.MobileLabPreparer(
        config=dict(config or {}), progress_callback=progress_callback,
        watchlist_entries=watchlist_entries)


def run_stages(config, stages: Sequence[PrepStage], *, what: str,
               watchlist_entries=None, progress_callback=None,
               skip_existing: bool = False) -> StageRun:
    """Run ``stages`` in order under the lock; a failed or cancelled stage
    stops the rest. Each record is written as it is produced."""
    write = record_writer(config)
    try:
        with dash_preparation(config, what):
            preparer = _preparer(config, watchlist_entries, progress_callback)
            done: List[StageRecord] = []
            for stage in stages:
                record = preparer.run_stage(stage, skip_existing=skip_existing)
                write(record)
                done.append(record)
                if record.level in ("failed", "cancelled"):
                    break
            return StageRun(done)
    except PreparationBusy as busy:
        return StageRun(busy=busy.sentence)


def run_all_stages(config, *, what: str, skip_existing: bool,
                   watchlist_entries=None, progress_callback=None) -> StageRun:
    """``run_all`` under the lock, each record written as it is produced."""
    try:
        with dash_preparation(config, what):
            preparer = _preparer(config, watchlist_entries, progress_callback)
            return StageRun(preparer.run_all(skip_existing=skip_existing,
                                             on_record=record_writer(config)))
    except PreparationBusy as busy:
        return StageRun(busy=busy.sentence)


def locked(config, what: str, work: Callable[[], Any],
           on_busy: Callable[[str], Any]) -> Any:
    """``work()`` under the lock (an action that is not a stage), or
    ``on_busy(sentence)`` when another preparation runs."""
    try:
        with dash_preparation(config, what):
            return work()
    except PreparationBusy as busy:
        return on_busy(busy.sentence)


def announce_finished(what: str) -> None:
    """Tell the main process a preparation action ended: its follower runs
    ``after_preparation`` there. Outside a Dash callback there is no one to
    tell."""
    try:
        set_props("preparation-finished",
                  {"data": {"what": what, "at": datetime.now().isoformat()}})
    except (LookupError, MissingCallbackContextException):
        pass


# -- renderers --------------------------------------------------------------

def run_colour(ran: Sequence[StageRecord]) -> str:
    """The alert colour of a run: its worst record's."""
    colour = "success"
    for record in ran:
        level = LEVEL_COLOURS.get(record.level, "warning")
        if _RANK[level] > _RANK[colour]:
            colour = level
    return colour


def record_items(ran: Sequence[StageRecord]) -> html.Ul:
    """One line per record: the stage's name, its sentence, its details."""
    items = []
    for record in ran:
        label = STAGE_LABELS.get(PrepStage(record.stage), record.stage)
        children = [html.Strong(f"{label}: "), record.sentence]
        if record.details:
            children.append(html.Ul([html.Li(d, className="small")
                                     for d in record.details]))
        items.append(html.Li(children))
    return html.Ul(items, className="mb-2 mt-2")


def busy_alert(sentence: str, className: str = "mt-2 py-2") -> dbc.Alert:
    return dbc.Alert([html.I(className="bi bi-hourglass-split me-2"),
                      sentence], color="warning", className=className)


def stage_alert(run: StageRun, *, ok_tail: str = "",
                className: str = "mt-2 py-2") -> dbc.Alert:
    """A run as one alert: coloured by its worst record, listing every
    record. ``ok_tail`` follows the list when nothing warned or failed."""
    if run.busy:
        return busy_alert(run.busy, className)
    colour = run.colour
    children = [html.I(className=f"{_ICONS[colour]} me-2"),
                record_items(run.records)]
    if ok_tail and colour == "success":
        children.append(html.Div(ok_tail, className="small"))
    return dbc.Alert(children, color=colour, className=className)


def _ready_counts(ran: Sequence[StageRecord]) -> str:
    """Dash's counts line, from the genome and BLAST records' counts."""
    by_stage = {r.stage: r for r in ran}
    genomes = by_stage.get(PrepStage.DOWNLOAD_GENOMES.value)
    blast = by_stage.get(PrepStage.BUILD_BLAST_DBS.value)
    fetched = genomes.counts.get("fetched", 0) if genomes else 0
    built = blast.counts.get("built", 0) if blast else 0
    present = blast.counts.get("present", 0) if blast else 0
    counts = (f"{fetched} genomes downloaded, {built + present} BLAST DBs "
              "ready")
    if present:
        counts += f" ({built} built now, {present} already present)"
    failed = blast.counts.get("failed", 0) if blast else 0
    if failed:
        counts += f"; {failed} could not be built"
    return counts + "."


def build_prep_result(ran: Sequence[StageRecord]) -> dbc.Alert:
    """The Run Preparation banner: red when a critical stage failed, amber
    when any stage warned, failed or was cancelled, green otherwise."""
    retry_btn = dbc.Button(
        [html.I(className="bi bi-arrow-clockwise me-2"), "Retry Preparation"],
        id="retry-preparation-btn", color="warning", size="sm",
    )
    if not run_succeeded(ran):
        return dbc.Alert([
            html.I(className="bi bi-x-circle me-2"),
            html.Strong("Preparation failed. "),
            record_items(ran), html.Hr(), retry_btn,
        ], color="danger")
    if run_colour(ran) == "success":
        return dbc.Alert([
            html.I(className="bi bi-check-circle me-2"),
            html.Strong("Preparation complete. "),
            f"{len(ran)} stages completed. {_ready_counts(ran)}",
            record_items(ran),
        ], color="success")
    return dbc.Alert([
        html.I(className="bi bi-exclamation-triangle me-2"),
        html.Strong("Preparation completed with warnings. "),
        f"{_ready_counts(ran)} ",
        "Some confirmation data may be incomplete -- review the items below "
        "and re-run the relevant Advanced stage if needed.",
        record_items(ran), retry_btn,
    ], color="warning")


def prep_progress_view(progress) -> html.Div:
    """Run Preparation's progress: stage, its detail and the two bars."""
    return html.Div([
        html.Div([
            html.Strong(progress.stage_label),
            html.Span(f" ({progress.stage_index + 1}/{progress.total_stages})",
                      className="text-muted ms-1"),
        ]),
        html.Div(progress.stage_detail, className="text-muted small"),
        dbc.Progress(value=progress.stage_progress, className="mb-1",
                     striped=True, animated=True, style={"height": "8px"}),
        html.Div("Overall", className="small text-muted mt-2"),
        dbc.Progress(value=progress.overall_progress, className="mb-1",
                     striped=True, animated=True),
    ])


# -- the progress dialogs of Download Missing and Build Search Index --------

_BADGE_WORDS = {"done": "Complete", "skipped": "Complete",
                "warnings": "Warnings", "cancelled": "Cancelled",
                "failed": "Failed"}


def log_lines(lines: Sequence[str], level: str = "info") -> List[html.Div]:
    """The dialog's log, as Dash draws it (the last 20 lines)."""
    css = {"info": "text-info", "success": "text-success",
           "warning": "text-warning", "error": "text-danger"}.get(level, "")
    stamp = datetime.now().strftime("%H:%M:%S")
    return [html.Div([html.Span(f"[{stamp}] ", className="text-muted"),
                      html.Span(line, className=css)])
            for line in lines][-20:]


def dialog_progress(progress) -> tuple:
    """A stage's progress as the dialog's five outputs."""
    return (int(progress.stage_progress), progress.stage_label,
            progress.stage_detail, [],
            dbc.Badge("Running", color="primary", className="me-2"))


def dialog_outcome(run: StageRun, *, offline: bool = False) -> tuple:
    """A run as the dialog's five outputs: bar, text, detail, log, badge.
    The badge follows the worst record (a failed fetch is never Complete)."""
    if run.busy:
        return (0, "Another preparation is running", run.busy,
                log_lines([run.busy], "warning"),
                dbc.Badge("Busy", color="warning", className="me-2"))
    worst = max(run.records, key=lambda r: _RANK[LEVEL_COLOURS[r.level]],
                default=None)
    level = worst.level if worst else "done"
    colour = LEVEL_COLOURS[level]
    failed = sum(r.counts.get("failed", 0) for r in run.records)
    if offline and level in ("done", "skipped"):
        words = "Offline"
    elif failed and level == "warnings":
        words = f"{failed} failed"
    else:
        words = _BADGE_WORDS[level]
    lines = []
    for record in run.records:
        lines.append(record.sentence)
        lines.extend(record.details)
    log_level = {"success": "success", "warning": "warning",
                 "danger": "error"}[colour]
    text = worst.sentence if worst else ""
    return (100, text, "Finished", log_lines(lines, log_level),
            dbc.Badge(words, color="secondary" if words == "Offline" else colour,
                      className="me-2"))


# -- Scan Database's outputs --------------------------------------------------

def _coverage_info(coverage) -> dict:
    """The coverage block of ``taxmap-database-info`` (G10): entry names
    only, JSON-serialisable."""
    return {
        "summary": coverage.summary(),
        "warnings": coverage.warnings(),
        "absent": list(coverage.absent),
        "genus_only": [f"{entry} (genus {genus})"
                       for entry, genus in coverage.genus_only],
        "ambiguous": {str(node): [str(x) for x in entries]
                      for node, entries in coverage.ambiguous.items()},
    }


def scan_outputs(kraken_db: str, current_refresh) -> Optional[tuple]:
    """Scan Database's eight outputs from the index and mappings the stages
    wrote, or None when the database cannot be loaded.

    The stages run on their own mapper; this worker's mapper loads what they
    wrote (the cached index and mapping files) to build the Stores, the
    database information and the coverage statement."""
    from nanometa_live.core.taxonomy.coverage import analyse_coverage
    from nanometa_live.core.taxonomy.db_info import build_db_info
    from nanometa_live.core.taxonomy.taxid_mapping import (
        get_mapping_collection, get_taxid_mapper, slim_mapping_store_payload)

    mapper = get_taxid_mapper()
    if mapper.load_database(kraken_db) is False:
        return None
    collection = get_mapping_collection()
    collection_data = (slim_mapping_store_payload(collection.to_dict())
                       if collection else None)
    index = mapper._index
    stats = mapper.get_statistics()
    # Shared builder: the Store's key set must match the startup and
    # override-editor writers (G7).
    db_info = build_db_info(
        index.profile if index else None,
        db_hash=collection.database_hash if collection else "",
        path=kraken_db, stats=stats)
    mapped = (stats.get("mapped_exact", 0) + stats.get("mapped_fuzzy", 0)
              + stats.get("mapped_manual", 0) + stats.get("mapped_partial", 0))
    unmapped = stats.get("unmapped", 0)
    # What the watchlist can be screened for against THIS database: on a
    # minimized field database an ALL CLEAR for a pruned organism is no
    # result, not a negative one.
    try:
        coverage = analyse_coverage(collection, index)
        status = coverage.summary()
        for warning in coverage.warnings():
            logger.warning("Watchlist coverage: %s", warning)
        db_info["coverage"] = _coverage_info(coverage)
    except Exception as exc:  # noqa: BLE001 -- the counts are stated instead
        logger.warning("Coverage analysis failed: %s", exc)
        total = stats.get("total_entries", 0)
        status = (f"Mapped {mapped}/{total} entries ({unmapped} not in "
                  "database)" if unmapped else f"Mapped {mapped} entries")
    label = (f"Completed: {mapped} mapped, {unmapped} not in database"
             if unmapped else f"Completed: {mapped} mappings")
    return (collection_data, db_info, datetime.now().isoformat(),
            (current_refresh or 0) + 1, status, {"display": "none"}, 100,
            label)


#: Build Search Index with no genome to build from: not a prepared system.
NO_GENOMES_LINE = (
    "No reference genomes of the switched-on watchlist are present, so there "
    "is nothing to build BLAST databases from. This is not a prepared "
    "system: download genomes first.")


def blast_dialog_outcome(run: StageRun) -> tuple:
    """Build Search Index's dialog. "Every genome has a database" is
    vacuously true with no genome at all and must not read as Complete."""
    record = run.records[-1] if run.records else None
    if (record is not None and record.level == "done"
            and not record.counts.get("built", 0)
            and not record.counts.get("present", 0)):
        return (100, "No genomes to build databases from",
                "Download reference genomes first",
                log_lines([NO_GENOMES_LINE], "warning"),
                dbc.Badge("No genomes", color="warning", className="me-2"))
    return dialog_outcome(run)
