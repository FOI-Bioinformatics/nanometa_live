"""Dash's Run Preparation card states the last stage records and follows a
preparation change made elsewhere (plan 4e, Task 11b; ruling R14).

The records file ``<project state>/preparation_results.json`` holds each
stage's last record, whichever process wrote it: a Dash action, a ``/v2``
job or ``nanometa-prepare`` (design decision D2). The card's stage list is
rendered from that file whenever the tab renders and whenever
``genome-download-complete`` moves: each stage with its last level and
sentence, "Not run" without a record, in the colours of the Run Preparation
banner (``preparation_stage_runs.LEVEL_COLOURS``). While another process
holds the installation's preparation lock the card states the busy sentence
and the Start Preparation button reads that a preparation is running; the
lock's own refusal of a second start is unchanged.

A change made elsewhere reaches an open tab through a main-process gate on
the polling tick and on ``job-announced`` (written by ``sse_client.js`` when
a job ends). The gate compares the stamps (mtime_ns, size, inode) of the
records file and of the genome metadata file with the ones held in the
tab's ``preparation-seen`` Store (per tab, never a module variable),
which holds the stamps of the last change followed for this tab: the gate
writes them, and the renderer advances them only on a render brought by a
follow, never on a page load or a tab switch. When one moved, the main
process follows (``after_preparation``: the taxid mappings and the genome
list) and ``genome-download-complete`` is bumped, which the genome
statistics, the readiness gate and the stage list follow. A moved records
file also gives the tab's three mapping Stores the collection in use
(``live_mappings.live_store_payloads``): the load that made it live
answered another caller (the ``/v2`` job's follower, another tab), so this
tab's own polling load finds nothing changed. A quiet tick is two
``os.stat`` calls; the lock is read on a tick only while the card states a
running preparation, so that its end is followed.
"""

from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Tuple

import dash
import dash_bootstrap_components as dbc
from dash import Input, Output, State, html, no_update
from dash.exceptions import PreventUpdate

from nanometa_live.core.utils.paths import NanometaPaths
from nanometa_live.core.workflow import preparation_state
from nanometa_live.core.workflow.preparation_records import (
    STAGE_LABELS, PrepStage, StageRecord)
from nanometa_live.app.tabs.preparation_stage_runs import (
    LEVEL_COLOURS, busy_alert)
from nanometa_live.viewmodels.preparation_texts import level_label

#: The tab that holds the Run Preparation card.
WATCHLIST_TAB = "watchlist-tab"
#: Written by ``GenomeDownloadManager`` in its cache folder.
GENOME_METADATA_NAME = "genome_metadata.json"
#: The badge colour of a stage without a record.
NOT_RUN_COLOUR = "secondary"
#: Dash's words of the toast a refused start shows (``_busy_toast``).
RUNNING_LABEL = "Preparation running"
START_LABEL = "Start Preparation"

Stamp = Optional[List[int]]


# -- what is on disk ---------------------------------------------------------

def follow_config(tab_config: Optional[Mapping[str, Any]]) -> Dict[str, Any]:
    """The configuration service's configuration, which the process-wide
    state follows; this tab's copy only when no service is registered."""
    from nanometa_live.api.config_service import get_config_service

    service = get_config_service()
    config = service.config() if service is not None else tab_config
    return dict(config or {})


def records_path(config: Mapping[str, Any]) -> Path:
    return (NanometaPaths.from_config(config).project_state
            / preparation_state.RECORDS_NAME)


def genome_metadata_path(config: Mapping[str, Any]) -> Path:
    """The genome manager's metadata file, resolved as ``after_preparation``
    resolves the cache folder."""
    cache_dir = config.get("genome_cache_dir") or str(
        NanometaPaths.from_config(config).data_dir)
    return (Path(os.path.abspath(os.path.expanduser(str(cache_dir))))
            / GENOME_METADATA_NAME)


def _stamp(path: Path) -> Stamp:
    try:
        st = os.stat(path)
    except OSError:
        return None
    return [st.st_mtime_ns, st.st_size, st.st_ino]


def follow_stamps(config: Mapping[str, Any]) -> Dict[str, Stamp]:
    """The two stamps the gate compares: two ``os.stat`` calls."""
    return {"records": _stamp(records_path(config)),
            "genomes": _stamp(genome_metadata_path(config))}


def running_sentence(config: Mapping[str, Any]) -> Optional[str]:
    """The busy sentence while a preparation holds the lock, else None."""
    held = preparation_state.current_holder(
        NanometaPaths.from_config(config).data_dir)
    if held is None:
        return None
    return preparation_state.busy_sentence(*held)


# -- what the card shows -------------------------------------------------------

def _stage_item(stage: PrepStage, record: Optional[StageRecord]) -> html.Li:
    label = STAGE_LABELS[stage]
    item_id = {"type": "prep-last-record", "stage": stage.value}
    if record is None:
        return html.Li([label, " ", dbc.Badge(level_label(None),
                                               color=NOT_RUN_COLOUR,
                                               className="ms-1")],
                       id=item_id)
    children: List[Any] = [
        html.Strong(label), " ",
        dbc.Badge(level_label(record.level),
                  color=LEVEL_COLOURS.get(record.level, "warning"),
                  className="ms-1"),
        html.Div(record.sentence, className="small"),
    ]
    if record.details:
        children.append(html.Ul([html.Li(d, className="small")
                                 for d in record.details]))
    return html.Li(children, id=item_id)


def last_records_view(records: Mapping[str, StageRecord],
                      busy: Optional[str]) -> List[Any]:
    """The card's stage list: each stage with its last record, and the busy
    sentence above it while a preparation runs."""
    out: List[Any] = []
    if busy:
        out.append(busy_alert(busy, "mb-2 py-2"))
    out.append(html.Ol([_stage_item(stage, records.get(stage.value))
                        for stage in PrepStage],
                       className="small mb-3"))
    return out


def start_button_view(busy: Optional[str]) -> Tuple[List[Any], Optional[str]]:
    """The Start Preparation button's children and title."""
    if busy:
        return ([html.I(className="bi bi-hourglass-split me-2"),
                 RUNNING_LABEL], busy)
    return [html.I(className="bi bi-play-circle me-2"), START_LABEL], None


def _triggered_id() -> Optional[str]:
    try:
        return dash.ctx.triggered_id
    except Exception:  # noqa: BLE001 -- outside a callback: a render
        return None


# -- the callbacks -------------------------------------------------------------

def register_preparation_follow(app) -> None:
    """The stage list's renderer and the follow gate (both main process)."""

    @app.callback(
        Output("prep-last-records", "children"),
        Output("start-prep-btn", "children"),
        Output("start-prep-btn", "title"),
        Output("preparation-seen", "data"),
        Input("genome-download-complete", "data"),
        Input("tabs", "active_tab"),
        State("app-config", "data"),
        State("preparation-seen", "data"),
        prevent_initial_call=False,
    )
    def render_last_records(_complete, active_tab, tab_config, seen=None):
        """The stage list from the records file and the busy sentence. A
        switch to another tab renders nothing; a follow renders whatever tab
        is shown.

        ``preparation-seen`` holds the stamps of the last change the process
        followed for this tab, and only a render brought by a follow
        (``genome-download-complete``: every writer of it has just run
        ``after_preparation``) advances them. A first render or a tab switch
        keeps them as they were (none on a page load), so a change made
        elsewhere is still followed by the next tick of the gate."""
        trigger = _triggered_id()
        if trigger == "tabs" and active_tab != WATCHLIST_TAB:
            raise PreventUpdate
        config = follow_config(tab_config)
        held = dict(seen) if isinstance(seen, dict) else {}
        if trigger == "genome-download-complete":
            # Stamps first: a write between them and the read shows the new
            # records under the old stamp, which the next tick follows again.
            held.update(follow_stamps(config))
        busy = running_sentence(config)
        records = preparation_state.read_records(
            NanometaPaths.from_config(config).project_state)
        children, title = start_button_view(busy)
        return (last_records_view(records, busy), children, title,
                {**held, "busy": busy})

    @app.callback(
        Output("preparation-seen", "data", allow_duplicate=True),
        Output("genome-download-complete", "data", allow_duplicate=True),
        Output("taxmap-collection", "data", allow_duplicate=True),
        Output("taxmap-database-info", "data", allow_duplicate=True),
        Output("taxmap-rescan-complete", "data", allow_duplicate=True),
        Input("update-interval", "n_intervals"),
        Input("job-announced", "data"),
        State("preparation-seen", "data"),
        State("app-config", "data"),
        State("taxmap-database-info", "data"),
        prevent_initial_call=True,
    )
    def follow_preparation_elsewhere(_n, _announced, seen, tab_config,
                                     db_info=None):
        """Follow a preparation change this tab did not make: a moved records
        or genome metadata file makes the main process follow
        (``after_preparation``) and bumps ``genome-download-complete``; a
        moved records file also gives this tab's mapping Stores the
        collection in use; the end of a running preparation this tab states
        bumps ``genome-download-complete`` too."""
        config = follow_config(tab_config)
        stamps = follow_stamps(config)
        seen = seen if isinstance(seen, dict) else {}
        records_moved = not seen or stamps["records"] != seen.get("records")
        moved = records_moved or stamps["genomes"] != seen.get("genomes")
        shown = seen.get("busy")
        mappings = (no_update,) * 3
        if not moved:
            if not shown or running_sentence(config) == shown:
                raise PreventUpdate
        else:
            from nanometa_live.core.taxonomy import live_mappings

            live_mappings.after_preparation(config)
            if records_moved:
                mappings = tab_mappings(config, db_info)
        return ({**stamps, "busy": shown}, datetime.now().isoformat(),
                *mappings)


def tab_mappings(config: Mapping[str, Any], db_info) -> tuple:
    """This tab's three mapping Store payloads from the collection in use
    (a stage run elsewhere may have built the index or the mappings: the
    load that made them live answered another caller, so this tab's polling
    tick finds nothing changed). Unchanged when nothing is known."""
    from nanometa_live.core.taxonomy import live_mappings

    kraken_db = config.get("kraken_db")
    if not (isinstance(kraken_db, str) and kraken_db
            and os.path.isdir(kraken_db)):
        return (no_update,) * 3
    try:
        payload = live_mappings.live_store_payloads(kraken_db, db_info)
    except Exception:  # noqa: BLE001 -- the polling tick tries again
        payload = None
    return tuple(payload) if payload is not None else (no_update,) * 3
