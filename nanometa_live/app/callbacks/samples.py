"""Multi-sample / barcode selection and freshness callbacks."""

import hashlib
import json
import os
import logging
import threading
import time
from typing import Any, Dict, Optional, Tuple

import dash
from dash import ALL, Dash, Input, Output, State, callback, dcc, html, no_update
from dash.exceptions import PreventUpdate
import dash_bootstrap_components as dbc

from nanometa_live.core.workflow.backend_manager import BackendManager
from nanometa_live.core.utils.sample_detector import get_available_samples, get_sample_file_mapping
from nanometa_live.core.utils.loader_utils import check_data_freshness
from nanometa_live.app.utils.callback_helpers import log_callback_error
from nanometa_live.app.utils.outdir_resolution import resolve_outdir_for_fingerprint
from nanometa_live.app.utils.batch_progress import batch_progress
from nanometa_live.app.utils.debounce import (
    fp_to_store, interval_tick_is_redundant_store,
)
from nanometa_live.app.app import background_callback_manager
from nanometa_live.core.utils.sample_labels import display_sample_name




def slim_file_mapping(mapping) -> dict:
    """Presence-only form of the sample->files mapping for the browser Store.

    Consumers of ``sample-file-mapping`` read per-sample truthiness only
    (``_dataless_samples``); the full path lists grew unboundedly over a
    realtime run (S x batches strings, ~400 kB at 96 barcodes) and were
    re-uploaded from the browser on every tick (round-2 audit, 2026-08-22).
    Server-side callers keep using ``get_sample_file_mapping`` directly.
    """
    return {s: True for s, families in (mapping or {}).items() if families}


def _dataless_samples(available_samples, file_mapping, config) -> set:
    """Samples offered in the selector that produced no output.

    Two independent sources, deliberately unioned rather than one preferred:

    - Inferred from ``sample-file-mapping``, which is built from files on
      disk. Catches output that vanished after the run, which the manifest
      cannot know about. Guarded on the mapping being populated, because
      before the first scan it is empty and marking everything would be worse
      than marking nothing -- which leaves a window the second source covers.
    - Recorded by the pipeline in the manifest's ``failed_samples``. This is
      authoritative about the run itself and needs no guard, so it closes that
      window. ``null`` there means "could not determine" and yields nothing,
      so an undetermined run marks no samples rather than asserting a clean one.

    Marked, never hidden: dropping the sample would lose the fact that the
    barcode was attempted at all.
    """
    # Samples the manifest lists but which produced no files.
    #
    # bin/write_manifest.py does not discover outputs, it PREDICTS them --
    # <sample>.classification.json and <sample>.qc_stats.json for every
    # sample and active tool -- and cannot verify them, because
    # MANIFEST_WRITER runs in its own work directory. So a sample whose QC
    # failed (CHOPPER exit 1 on an unreadable FASTQ, absorbed by
    # conf/error_isolation.config) is listed exactly like a healthy one and
    # offered here identically. Selecting it shows an empty view, which
    # reads as "nothing detected" rather than "this was never processed".
    #
    # sample-file-mapping is built from files actually on disk, so a sample
    # present in available-samples but absent from it produced nothing. The
    # sample is still offered -- hiding it would lose the fact that the
    # barcode was attempted -- but it is marked.
    #
    # Guarded on the mapping being populated: before the first scan it is
    # empty, and marking every sample then would be worse than marking none.
    dataless = set()
    if isinstance(file_mapping, dict) and file_mapping:
        dataless = {
            s for s in available_samples
            if s != "All Samples" and not file_mapping.get(s)
        }

    # The pipeline's own record, used ALONGSIDE the inference above rather
    # than instead of it. The two cover different gaps: the manifest knows
    # what failed during the run but not what disappeared afterwards, and
    # the inference is the reverse. It is also unguarded, which matters --
    # the inference is deliberately disabled until the first file scan
    # populates the mapping, and in that window a failed barcode was
    # offered exactly like a healthy one.
    #
    # get_failed_samples returns an empty set when the pipeline recorded
    # null ("could not determine"), so an undetermined run marks nothing
    # here rather than asserting a clean one.
    from nanometa_live.core.utils.sample_detector import get_failed_samples

    main_dir = ""
    if isinstance(config, dict):
        main_dir = (resolve_outdir_for_fingerprint(config))
    try:
        dataless |= {
            s for s in get_failed_samples(main_dir)
            if s in available_samples
        } if main_dir else set()
    except Exception:  # never let the selector fail over this
        logging.debug("could not read failed_samples from manifest",
                      exc_info=True)

    return dataless


#: Coarse freshness bands used for the sample-selector option labels. The
#: precise age is a live-ticking number; embedding it in the options rewrote
#: the dropdown on every poll, which kept the component permanently pending
#: and starved every callback keyed on it -- including the dashboard metric
#: tiles, which read 0 for an entire run (2026-08-19 dilution exercise).
_FRESHNESS_BANDS = ((60.0, "now"), (300.0, "recent"), (3600.0, "idle"))


def _freshness_bucket(age_seconds):
    """Coarse band for an age in seconds: now / recent / idle / stale / --."""
    if age_seconds is None or age_seconds < 0:
        return "--"
    for limit, label in _FRESHNESS_BANDS:
        if age_seconds < limit:
            return label
    return "stale"


def _sample_state_badges(sample, dataless, progress):
    """The badges that qualify one selector entry: no data, or preliminary.

    "no data" is distinct from the freshness pill's muted "--", which means
    "age unknown" and is also shown for samples that do have data. The
    preliminary badge marks a chunked-batch sample whose counts will still
    grow (Task 4); ``progress`` is the per-tick ``BatchProgress`` or None.
    """
    badges = []
    if sample in dataless:
        badges.append(
            dbc.Badge("no data", color="warning", className="ms-2",
                      title=(f"{sample} produced no output files. It was "
                             f"listed by the pipeline manifest but nothing "
                             f"was written -- most often its reads failed "
                             f"QC. An empty view of it is not a negative "
                             f"result."))
        )
    if progress and sample in progress.preliminary:
        badges.append(
            dbc.Badge(
                f"preliminary {progress.done[sample]} of {progress.planned[sample]}",
                color="info", className="ms-2",
                title=(
                    "The run ended before every chunk of this barcode "
                    "was classified; the counts are partial."
                    if progress.ended_early else
                    "More chunks of this barcode are still "
                    "classifying; the counts will grow."
                ),
            )
        )
    return badges


def _selector_signature(available_samples, freshness, dataless, progress=None):
    """What the selector's options actually depend on.

    Two renders with the same signature would produce interchangeable
    options, so the callback can short-circuit and let the component settle.

    ``progress`` (a ``BatchProgress`` or None) folds in each sample's
    done/planned chunk counts. Without this a preliminary sample's badge
    could advance ("2 of 4" -> "3 of 4") or a sample could complete while
    its freshness bucket stayed in the same band across polls, and the
    unchanged signature raised PreventUpdate before the render caught up.
    """
    freshness = freshness or {}
    done = getattr(progress, "done", None) or {}
    planned = getattr(progress, "planned", None) or {}
    return tuple(
        (
            sample,
            _freshness_bucket(freshness.get(sample)),
            sample in (dataless or set()),
            done.get(sample),
            planned.get(sample),
        )
        for sample in (available_samples or [])
    )


def register_samples(app, backend_manager):
    @app.callback(
        [
            Output("available-samples", "data"),
            Output("sample-file-mapping", "data"),
            Output("samples-rendered-fp", "data"),
        ],
        Input("results-fingerprint", "data"),
        Input("update-interval", "n_intervals"),
        State("app-config", "data"),
        State("available-samples", "data"),
        State("sample-file-mapping", "data"),
        State("samples-rendered-fp", "data"),
    )
    def update_available_samples(fingerprint, n_intervals, config, prev_samples,
                                 prev_mapping, rendered_fp=None):
        """
        Detect and update available samples from nanometanf output.

        Scans the output directory for Kraken2, FASTP, and BLAST files
        to automatically detect all available samples/barcodes.

        Driven primarily by ``results-fingerprint`` so the filesystem scan
        (70+ scandir calls at 24-barcode scale) only runs when the outdir
        actually changed. ``update-interval`` is kept as a backstop -- a tab
        visited on a quiet outdir after the first fingerprint tick still
        needs one refresh -- but interval ticks are debounced so they are a
        microsecond short-circuit rather than a full scan.

        Leaves the two Stores as they are when the detected sample list and
        file mapping have not changed since the previous tick, so identical
        content never re-renders downstream subscribers.
        """
        # An interval tick with nothing new since this tab last scanned. The
        # fingerprint scanned is kept in the tab's own Store, written with
        # the answer, so a lost answer is scanned again at the next tick.
        if interval_tick_is_redundant_store(dash.ctx, rendered_fp, fingerprint):
            raise PreventUpdate

        if not config:
            new_samples, new_mapping = ["All Samples"], {}
        else:
            try:
                # Use results_output_directory for pipeline output (where kraken2/, fastp/ are)
                main_dir = resolve_outdir_for_fingerprint(config)

                if not main_dir or not os.path.exists(main_dir):
                    new_samples, new_mapping = ["All Samples"], {}
                else:
                    # Get available samples from output files
                    new_samples = get_available_samples(main_dir)
                    new_mapping = slim_file_mapping(
                        get_sample_file_mapping(main_dir))
                    logging.debug(f"Detected {len(new_samples)-1} samples: {new_samples}")
            except Exception as e:
                log_callback_error("update_available_samples", e, level=logging.WARNING)
                new_samples, new_mapping = ["All Samples"], {}

        # Skip the store overwrite when nothing meaningful changed. The
        # comparison is intentionally on the wire-format dicts/lists Dash
        # sees; identical content means subscribers will not re-render.
        if new_samples == (prev_samples or []) and new_mapping == (prev_mapping or {}):
            return no_update, no_update, fp_to_store(fingerprint)

        return new_samples, new_mapping, fp_to_store(fingerprint)

    @app.callback(
        [
            Output("sample-selector", "options"),
            Output("sample-selector", "value"),
            Output("sample-selector-signature", "data"),
        ],
        Input("available-samples", "data"),
        Input("sample-freshness", "data"),
        State("sample-selector", "value"),
        State("sample-file-mapping", "data"),
        # State, not Input: needed only to locate the results directory so the
        # manifest's failed_samples can be read. It must not re-trigger the
        # selector on every config write.
        State("app-config", "data"),
        State("sample-selector-signature", "data"),
    )
    def update_sample_selector_options(available_samples, freshness, current_value,
                                       file_mapping, config=None,
                                       rendered_signature=None):
        """
        Update sample selector dropdown options.

        Converts the list of available samples into Dash dropdown options
        and renders a per-barcode freshness pill (U2) next to each
        non-aggregated sample. Resets the selected value to 'All Samples'
        if the current selection is no longer available.
        """
        from nanometa_live.app.components.freshness_pill import freshness_pill
        from nanometa_live.app.utils.freshness import age_seconds_for

        if not available_samples:
            available_samples = ["All Samples"]
        freshness = freshness or {}
        now = time.time()

        dataless = _dataless_samples(available_samples, file_mapping, config)

        # Chunked batch mode (Task 4) classifies a sample's chunks
        # incrementally; a preliminary sample's counts will still grow, so it
        # is badged distinctly from one whose chunks are all in. Computed
        # once per callback invocation, not per option, and memoised on
        # directory mtimes inside batch_progress so the three per-tick callers
        # share one read (tests/test_tick_call_counts.py budget).
        try:
            results_dir = resolve_outdir_for_fingerprint(config)
            progress = batch_progress(results_dir) if results_dir else None
        except Exception:
            progress = None

        # Rebuild the options only when the signature differs from the one
        # this tab last rendered (its own sample-selector-signature Store; a
        # closure value served every tab of the process and left the others
        # on their old options, 2026-11-28). A dropdown rewritten on every
        # poll stays pending, and Dash defers every callback keyed on a
        # pending component: the selected-sample store and the dashboard
        # metric tiles were starved for whole runs (2026-08-19).
        #
        # The freshness column of the signature is constant: it is given the
        # map's epoch timestamps, which _freshness_bucket reads as ages, so
        # every sample with data reads "stale" there and a change of band
        # alone does not rebuild the options (the label's band lags until
        # another change). Kept on purpose: following the bands rebuilds the
        # options on about every tick at 24 and 96 barcodes. Do not change it
        # without measuring the rebuild rate in a browser; pinned by
        # tests/test_sample_selector_per_tab.py.
        signature = [list(row) for row in _selector_signature(
            available_samples, freshness, dataless, progress)]
        if signature == rendered_signature:
            raise PreventUpdate

        options = []
        for sample in available_samples:
            if sample == "All Samples":
                options.append({"label": "All Samples (Aggregated)", "value": sample})
                continue
            last_ts = freshness.get(sample)
            age = age_seconds_for(last_ts, now)
            # Band, not seconds: the exact age is shown by the per-sample
            # freshness pills elsewhere; here it only has to stay stable.
            parts = [html.Span(display_sample_name(sample), className="text-truncate"),
                     freshness_pill(sample, age, class_name="ms-2",
                                    label_override=_freshness_bucket(age))]
            parts.extend(_sample_state_badges(sample, dataless, progress))
            label = html.Span(
                parts, className="d-inline-flex align-items-center",
            )
            options.append({"label": label, "value": sample})

        # Reset to 'All Samples' if current selection is no longer valid
        if current_value and current_value not in available_samples:
            return options, "All Samples", signature

        return options, no_update, signature

    @app.callback(
        Output("sample-freshness", "data"),
        Input("results-fingerprint", "data"),
        Input("update-interval", "n_intervals"),
        State("available-samples", "data"),
        State("app-config", "data"),
    )
    def update_sample_freshness(_fp, _n, available_samples, config):
        """Refresh the per-sample last_data_ts map.

        Driven by ``results-fingerprint`` so the map advances when new
        files land on disk; the interval input is a backstop to keep the
        age field current even on quiet outdirs.
        """
        from nanometa_live.app.utils.freshness import (
            freshness_map_for_fingerprint,
        )

        if not config or not available_samples:
            return {}
        main_dir = (
            resolve_outdir_for_fingerprint(config)
        )
        if not main_dir or not os.path.isdir(main_dir):
            return {}
        try:
            # Reused while the fingerprint is unchanged: the callback still
            # fires every tick (the pills' ages count from it), but a quiet
            # tick no longer re-scans every batch_reports/ directory.
            return freshness_map_for_fingerprint(main_dir, available_samples, _fp)
        except Exception as exc:
            log_callback_error("update_sample_freshness", exc, level=logging.WARNING)
            return {}

    @app.callback(
        Output("selected-sample", "data"),
        Input("sample-selector", "value"),
    )
    def update_selected_sample(selected_value):
        """
        Update the selected-sample store when user changes selection.

        This store is used by all tabs to filter data by sample.
        """
        return selected_value if selected_value else "All Samples"

    # ========================================================================
    # Live Indicator Callbacks (Real-time Status Display)
    # ========================================================================
